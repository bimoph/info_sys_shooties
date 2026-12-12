from django import forms
from django.contrib import messages
from django.db import IntegrityError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.decorators import role_required
from customers.models import Customer
from .models import MemberCheckout, PaymentMethod
from .services import complete_member_checkout
from .pickup import PickupExpired


payment_reviewer_required = role_required(('admin', 'manager'))


def pending_checkouts(user):
    checkouts = MemberCheckout.objects.filter(order__isnull=True, cancelled_at__isnull=True,
        passport__isnull=True, payment_needs_correction=False).exclude(payment_reference='')
    if user.role == 'manager':
        checkouts = checkouts.filter(store=user.store)
    return checkouts


def gateway_followups(user):
    checkouts = MemberCheckout.objects.filter(order__isnull=True, gateway_paid_at__isnull=False,
                                              gateway_resolved_at__isnull=True)
    if user.role == 'manager':
        checkouts = checkouts.filter(store=user.store)
    return checkouts


@payment_reviewer_required
def queue(request):
    checkouts = pending_checkouts(request.user).select_related('member', 'store').order_by('created_at')
    followups = gateway_followups(request.user).select_related('member', 'store').order_by('gateway_paid_at')
    return render(request, 'sales/member_payments.html', {
        'checkouts': checkouts, 'followups': followups, 'role': request.user.role,
    })


@payment_reviewer_required
@require_POST
def resolve_gateway(request, checkout_id):
    gateway_followups(request.user).filter(pk=checkout_id).update(
        gateway_resolved_at=timezone.now(), verified_by=request.user)
    messages.success(request, 'Pembayaran DOKU ditandai sudah ditindaklanjuti.')
    return redirect('member_payment_queue')


class PaymentReviewForm(forms.Form):
    decision = forms.ChoiceField(choices=(('approve', 'Setujui'), ('reject', 'Minta koreksi')))
    reference = forms.CharField(max_length=80)
    amount = forms.IntegerField(min_value=1, required=False)


@payment_reviewer_required
@require_POST
def review(request, checkout_id):
    checkout = get_object_or_404(pending_checkouts(request.user), pk=checkout_id)
    form = PaymentReviewForm(request.POST)
    if not form.is_valid() or form.cleaned_data['reference'] != checkout.payment_reference:
        messages.error(request, 'Data verifikasi sudah berubah atau tidak lengkap. Cek lagi transaksi QRIS.')
        return redirect('member_payment_queue')

    submitted = pending_checkouts(request.user).filter(pk=checkout.pk, payment_reference=checkout.payment_reference)
    if form.cleaned_data['decision'] == 'reject':
        submitted.update(payment_needs_correction=True)
        return redirect('member_payment_queue')
    if form.cleaned_data['amount'] != checkout.total_price:
        messages.error(request, 'Nominal yang diterima harus sama dengan total pesanan.')
        return redirect('member_payment_queue')

    try:
        complete_member_checkout(checkout, reviewer=request.user)
    except PickupExpired:
        messages.error(request, 'Jadwal sudah lewat. Hubungi pelanggan untuk menyelesaikan pembayaran secara manual.')
    except (Customer.DoesNotExist, PaymentMethod.DoesNotExist, PaymentMethod.MultipleObjectsReturned):
        messages.error(request, 'Profil pelanggan atau metode QRIS belum siap. Tidak ada order yang dibuat.')
    except IntegrityError:
        messages.error(request, 'Pembayaran tidak disetujui. Cek apakah nomor referensi sudah dipakai di outlet ini.')
    else:
        messages.success(request, 'Pembayaran terverifikasi. Pesanan sudah masuk antrean POS.')
    return redirect('member_payment_queue')
