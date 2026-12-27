"""DOKU payments that arrived but could not become an order (wrong amount, late or cancelled)."""
from django.contrib import messages
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.decorators import management_required
from .models import MemberCheckout


def gateway_followups(user):
    checkouts = MemberCheckout.objects.filter(order__isnull=True, gateway_paid_at__isnull=False,
                                              gateway_resolved_at__isnull=True)
    if user.role == 'manager':
        checkouts = checkouts.filter(store=user.store)
    return checkouts


@management_required
def queue(request):
    followups = gateway_followups(request.user).select_related('member', 'store').order_by('gateway_paid_at')
    return render(request, 'sales/member_payments.html', {'followups': followups, 'role': request.user.role})


@management_required
@require_POST
def resolve_gateway(request, checkout_id):
    gateway_followups(request.user).filter(pk=checkout_id).update(
        gateway_resolved_at=timezone.now(), verified_by=request.user)
    messages.success(request, 'Pembayaran DOKU ditandai sudah ditindaklanjuti.')
    return redirect('member_payment_queue')
