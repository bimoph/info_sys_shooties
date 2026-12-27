from django import forms
from datetime import timedelta
from django.core.paginator import Paginator
from django.utils import timezone
from django.core.exceptions import ValidationError
from django.conf import settings
from django.contrib.auth import login, update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET
from django.contrib.auth.views import LoginView
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from uuid import uuid4
from django.core import signing
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from core.decorators import member_required
from core.models import Store
from inventory.catalog import menu_cards
from sales.models import MemberCheckout, MemberCheckoutItem, PaymentMethod
from .forms import MemberSignupForm
from .models import Customer
from sales.services import complete_member_checkout, settle_gateway_payment
from sales import doku, pickup


class MemberLoginView(LoginView):
    def get(self, request, *args, **kwargs):
        # Set once by the forgotten-password flow: the number that just got a new password.
        self.reset_phone = request.session.pop('reset_done', '')
        return super().get(request, *args, **kwargs)

    def get_initial(self):
        return {**super().get_initial(), 'username': getattr(self, 'reset_phone', '')}

    def get_context_data(self, **kwargs):
        return super().get_context_data(reset_done=bool(getattr(self, 'reset_phone', '')), **kwargs)

    def form_valid(self, form):
        response = super().form_valid(form)
        return resume_cart(self.request, response)


def resume_cart(request, fallback):
    cart = request.session.get('smoothie_cart')
    if not cart:
        return fallback
    return create_checkout(request, cart['store'], cart=cart)


def signup(request):
    token = request.GET.get('profile', '')
    customer = None
    if token:
        try:
            customer_id = signing.loads(token, salt='member-signup', max_age=3600)
        except signing.BadSignature:
            return render(request, 'members/account.html', {
                'title': 'Daftar Tim Shooties', 'link_error': 'Tautan sudah kedaluwarsa. Buka kembali profil Passport untuk daftar.',
            }, status=400)
        customer = get_object_or_404(Customer, pk=customer_id, user__isnull=True)
    form = MemberSignupForm(request.POST if request.method == 'POST' else None, customer=customer)
    if request.method == 'POST' and form.is_valid():
        try:
            with transaction.atomic():
                user = form.save(commit=False)
                user.role = 'member'
                user.save()
                if customer:
                    linked = Customer.objects.filter(pk=customer.pk, user__isnull=True).update(user=user)
                    if not linked:
                        raise IntegrityError('Profil sudah terhubung.')
                else:
                    Customer.objects.create(user=user, name=form.cleaned_data['name'], phone=form.cleaned_data['phone'])
        except IntegrityError:
            form.add_error(None, 'Nomor sudah terdaftar atau profil sudah terhubung. Silakan masuk.')
        else:
            login(request, user)
            return resume_cart(request, redirect('member_orders'))
    return render(request, 'members/account.html', {'form': form, 'title': 'Daftar Tim Shooties'})


ONLINE_CLOSED = 'Lagi ramai pesanan nih, jadi pesanan online tutup sebentar. Coba lagi sekitar 10 menit lagi.'


def branches():
    return Store.objects.filter(smoothie_menus__price__gt=0).distinct().order_by('name')


@require_GET
def online_status(request, store_id):
    """Lets an open menu page unlock itself once the outlet reopens."""
    return JsonResponse({'closed': get_object_or_404(Store, pk=store_id).online_closed})


@require_GET
def home(request):
    stores = list(branches())
    if not stores:
        return render(request, 'members/menu.html', {'menu_fields': menu_cards([], None)})
    selected = request.GET.get('branch', request.session.get('member_branch'))
    store = next((s for s in stores if str(s.pk) == str(selected)), stores[0])
    return create_checkout(request, store.pk)


@member_required
@never_cache
def orders(request):
    checkouts = request.user.checkouts.select_related('store', 'order').prefetch_related('items__smoothie').order_by('-created_at')
    return render(request, 'members/orders.html', {'checkouts': Paginator(checkouts, 10).get_page(request.GET.get('page'))})


@member_required
@never_cache
@sensitive_post_parameters()
def profile(request):
    form = PasswordChangeForm(request.user, request.POST if request.method == 'POST' else None)
    for field, label in zip(form.fields.values(), ('Password saat ini', 'Password baru', 'Ulangi password baru')):
        field.label = label
    if form.is_bound and form.is_valid():
        update_session_auth_hash(request, form.save())
        request.session['password_changed'] = True
        return redirect('member_account')
    return render(request, 'members/profile.html', {
        'form': form, 'changed': request.session.pop('password_changed', False),
    })


def create_checkout(request, store_id, cart=None):
    store = get_object_or_404(Store, pk=store_id)
    if request.session.get('member_branch') != store_id:
        request.session['member_branch'] = store_id
    menus = [menu for menu in store.smoothie_menus.filter(price__gt=0).order_by('name')
             if menu.price == menu.price.to_integral_value()]
    saved = request.session.get('smoothie_cart', {})
    initial = saved.get('quantities') if saved.get('store') == store_id else None
    data = cart['quantities'] if cart else request.POST
    form = forms.Form(data if request.method == 'POST' else None, initial=initial)
    for menu in menus:
        form.fields[f'menu_{menu.pk}'] = forms.IntegerField(
            required=False, min_value=0, max_value=30, initial=0, label=menu.name,
        )
    current = pickup.now()
    day = current.date().isoformat()
    times = {t.strftime('%H:%M'): t for t in pickup.slots(current)}
    form.fields['pickup_time'] = forms.ChoiceField(
        required=False, choices=[('', 'Paling cepat · ' + next(iter(times), '—') + ' WIB')]
        + [(t, t + ' WIB') for t in times],
        error_messages={'invalid_choice': 'Jam ini tidak tersedia lagi. Pilih waktu baru.'},
    )
    if request.method == 'POST' and form.is_valid():
        items = [MemberCheckoutItem(smoothie=menu, unit_price=int(menu.price), quantity=form.cleaned_data[f'menu_{menu.pk}'])
                 for menu in menus if form.cleaned_data[f'menu_{menu.pk}']]
        prices = {str(item.smoothie_id): item.unit_price for item in items}
        if store.online_closed:
            form.add_error(None, ONLINE_CLOSED)
        elif not times:
            form.add_error(None, 'Pemesanan hari ini sudah ditutup.')
        elif data.get('pickup_day', day) != day:
            form.add_error(None, 'Hari sudah berganti. Konfirmasi ulang waktu pengambilan hari ini.')
        elif cart and prices != cart['prices']:
            form.add_error(None, 'Menu atau harga berubah. Periksa pilihanmu sebelum melanjutkan.')
        elif not items:
            form.add_error(None, 'Pilih minimal satu cup.')
        elif request.user.is_authenticated and (request.user.role != 'member' or not hasattr(request.user, 'member_profile')):
            form.add_error(None, 'Gunakan akun Tim Shooties yang terhubung ke Passport untuk memesan.')
        else:
            draft = {
                'store': store_id, 'quantities': dict(form.cleaned_data, pickup_day=day),
                'prices': prices, 'id': str(uuid4()),
                'time': form.cleaned_data['pickup_time'] or next(iter(times)),
            }
            request.session['smoothie_cart'] = draft
            if not request.user.is_authenticated:
                return redirect('member_login')
            return redirect('member_review', draft_id=draft['id'])
    return render(request, 'members/menu.html', {
        'store': store, 'stores': branches(), 'form': form, 'menu_fields': menu_cards(menus, form),
        'pickup_day': day, 'has_slots': bool(times), 'has_menus': bool(menus),
        'server_time': current.isoformat(),
        'editing': bool(initial),
        'online_closed': store.online_closed,
        'closed_for': int((timezone.now() - store.online_closed_at).total_seconds()) if store.online_closed else 0,
    })


@member_required
@never_cache
def review_cart(request, draft_id):
    if MemberCheckout.objects.filter(pk=draft_id, member=request.user).exists():
        return redirect('member_checkout', checkout_id=draft_id)
    draft = request.session.get('smoothie_cart')
    if not draft or draft['id'] != str(draft_id):
        return render(request, 'members/review.html', {'stale':'Pilihan sudah berubah. Periksa menu lagi.'})
    store = get_object_or_404(Store, pk=draft['store'])
    menus = list(store.smoothie_menus.filter(pk__in=draft['prices']).order_by('name'))
    current = pickup.now()
    slot = next((t for t in pickup.slots(current) if t.strftime('%H:%M') == draft['time']), None)
    stale = ''
    if {str(m.pk): m.price for m in menus} != draft['prices']:
        stale = 'Menu atau harga berubah. Periksa pilihanmu lagi.'
    elif not slot or current.date().isoformat() != draft['quantities']['pickup_day']:
        stale = 'Jadwal tidak tersedia lagi. Pilih waktu baru.'
    if stale:
        return render(request, 'members/review.html', {'stale':stale, 'branch':store})

    items = [MemberCheckoutItem(smoothie=m, unit_price=int(m.price),
             quantity=draft['quantities'][f'menu_{m.pk}']) for m in menus]
    subtotal = sum(i.subtotal for i in items)
    cups = sum(i.quantity for i in items)
    customer = get_object_or_404(Customer, user=request.user)
    reward = customer.passports.filter(free_claimed=False).order_by('created_at').first()
    passport_active = PaymentMethod.objects.filter(name__iexact='Shooties Passport', is_active=True).exists()
    passport_eligible = bool(passport_active and reward and reward.can_claim and cups == 1 and subtotal == 20000)
    form = forms.Form(request.POST if request.method == 'POST' else None)
    form.fields['method'] = forms.ChoiceField(choices=[('QRIS','QRIS'), ('Shooties Passport','Shooties Passport')])
    form.fields['tip'] = forms.IntegerField(
        required=False, min_value=0, max_value=2147483647,
        widget=forms.NumberInput(attrs={'inputmode': 'numeric', 'placeholder': '0'}),
        error_messages={'invalid': 'Masukkan rupiah bulat tanpa pemisah.', 'min_value': 'Tip tidak boleh negatif.',
                        'max_value': 'Nominal tip terlalu besar.'},
    )
    if form.is_bound and form.is_valid():
        method = form.cleaned_data['method']
        redeem = method == 'Shooties Passport'
        tip = form.cleaned_data['tip'] or 0
        if store.online_closed:
            form.add_error(None, ONLINE_CLOSED)
        elif len(request.POST.getlist('method')) != 1:
            form.add_error('method', 'Pilih satu metode pembayaran.')
        elif not PaymentMethod.objects.filter(name__iexact=method, is_active=True).exists():
            form.add_error('method', f'{method} sedang tidak tersedia.')
        elif redeem and (tip or not passport_eligible):
            form.add_error('method', 'Perlu 5 stamp dan tepat 1 cup Rp20.000 tanpa tip.')
        elif subtotal + tip > 2147483647:
            form.add_error(None, 'Total terlalu besar. Kurangi tip atau jumlah cup.')
        else:
            try:
                with transaction.atomic():
                    checkout, created = MemberCheckout.objects.get_or_create(
                        pk=draft_id, member=request.user,
                        defaults={'store':store, 'pickup_at':slot, 'total_price':subtotal + tip,
                                  'tip':tip, 'passport':reward if redeem else None, 'waiting_qris':not redeem})
                    if created:
                        for item in items:
                            item.checkout = checkout
                        MemberCheckoutItem.objects.bulk_create(items)
                        if redeem:
                            complete_member_checkout(checkout, redeem=True)
            except (ValidationError, IntegrityError, pickup.PickupExpired, PaymentMethod.DoesNotExist, PaymentMethod.MultipleObjectsReturned):
                form.add_error(None, 'Konfirmasi gagal. Periksa jadwal, metode dan stamp sebelum mencoba lagi.')
            else:
                request.session.pop('smoothie_cart', None)
                return redirect('member_checkout', checkout_id=draft_id)
    return render(request, 'members/review.html', {
        'branch':store, 'slot':slot, 'items':items, 'subtotal':subtotal, 'cups':cups,
        'passport_active':passport_active, 'passport_eligible':passport_eligible,
        'form':form, 'online_closed':store.online_closed, 'reward':reward, 'demo':settings.DEBUG and settings.MEMBER_PAYMENT_PLACEHOLDER,
    })


def sync_gateway(checkout):
    """Ask DOKU whether the checkout's invoice is paid and settle it. Raises doku.DokuError."""
    payment = doku.check_status(checkout.gateway_invoice)
    if not payment or payment['status'] != 'SUCCESS':
        return False
    settle_gateway_payment(checkout.gateway_invoice, payment['amount'], payment['paid_at'])
    return True


@member_required
@never_cache
@transaction.atomic
def checkout_detail(request, checkout_id):
    if request.method == 'POST':
        get_object_or_404(MemberCheckout.objects.select_for_update(), pk=checkout_id, member=request.user)
    checkout = get_object_or_404(MemberCheckout.objects.select_related('store', 'order'), pk=checkout_id, member=request.user)
    if request.method == 'GET' and request.GET.get('status') == '1':
        return JsonResponse({'status': checkout.member_status})
    gateway_available = doku.enabled() and not checkout.passport_id
    placeholder = (settings.DEBUG and settings.MEMBER_PAYMENT_PLACEHOLDER and not gateway_available
                   and not checkout.gateway_invoice and not checkout.passport_id and not checkout.awaiting_review)
    payment_error = ''
    action = request.POST.get('action')
    # A member who paid before the deadline may still ask DOKU after the page shows the time is up.
    gateway_unsettled = bool(checkout.gateway_invoice and not checkout.gateway_paid_at and not checkout.order_id)
    late_check = action == 'check_payment' and gateway_unsettled and not checkout.cancelled_at
    if (checkout.closed or checkout.order_id) and request.method == 'POST' and not late_check:
        return redirect('member_checkout', checkout_id=checkout.pk)
    if request.method == 'POST' and action in ('cancel', 'check_payment') and gateway_unsettled:
        try:
            paid = sync_gateway(checkout) if doku.enabled() else False
        except doku.DokuError:
            payment_error = 'Belum bisa memastikan status pembayaran di DOKU. Coba lagi sebentar.'
        else:
            if paid or action == 'check_payment':
                if not paid:
                    request.session['payment_notice'] = 'Pembayaran belum diterima. Selesaikan di halaman DOKU, lalu cek lagi.'
                return redirect('member_checkout', checkout_id=checkout.pk)
    if request.method == 'POST' and action == 'cancel' and not payment_error:
        if not checkout.payment_reference:
            checkout.cancelled_at = timezone.now()
            checkout.save(update_fields=['cancelled_at'])
        return redirect('member_checkout', checkout_id=checkout.pk)
    if checkout.waiting_qris and request.method == 'POST' and action == 'qris_ready' and gateway_available:
        invoice = doku.new_invoice()
        try:
            url = doku.create_payment(checkout, request.build_absolute_uri(
                reverse('member_checkout', args=[checkout.pk])), invoice)
        except doku.DokuError:
            payment_error = 'Halaman pembayaran DOKU belum bisa dibuka. Coba lagi.'
        else:
            checkout.waiting_qris = False
            checkout.gateway_invoice = invoice
            checkout.gateway_url = url
            checkout.payment_deadline = timezone.now() + timedelta(minutes=settings.DOKU_PAYMENT_MINUTES)
            checkout.save(update_fields=['waiting_qris', 'gateway_invoice', 'gateway_url', 'payment_deadline'])
            return redirect(url)
    elif checkout.waiting_qris and request.method == 'POST':
        if action == 'qris_ready' and placeholder:
            checkout.waiting_qris = False
            checkout.payment_deadline = timezone.now() + timedelta(minutes=5)
            checkout.save(update_fields=['waiting_qris', 'payment_deadline'])
        return redirect('member_checkout', checkout_id=checkout.pk)
    if action == 'qris_ready' and not payment_error:
        return redirect('member_checkout', checkout_id=checkout.pk)
    if request.method == 'POST' and ((placeholder and action == 'check_payment') or
                                     (checkout.passport_id and action == 'redeem')):
        try:
            complete_member_checkout(checkout, simulated=placeholder, redeem=bool(checkout.passport_id))
        except ValidationError as error:
            payment_error = error.messages[0]
        except pickup.PickupExpired:
            return redirect('member_checkout', checkout_id=checkout.pk)
        except (IntegrityError, Customer.DoesNotExist, PaymentMethod.DoesNotExist, PaymentMethod.MultipleObjectsReturned):
            payment_error = 'Pesanan belum berhasil dibuat. Coba lagi atau hubungi tim outlet.'
        else:
            return redirect('member_checkout', checkout_id=checkout.pk)
    can_submit = not checkout.order_id and not checkout.closed and not checkout.awaiting_review
    return render(request, 'members/checkout.html', {
        'checkout': checkout, 'items': checkout.items.select_related('smoothie'),
        'can_submit': can_submit,
        'placeholder_payment': placeholder,
        'payment_error': payment_error or request.session.pop('payment_notice', ''),
        'gateway_available': gateway_available,
        'doku_minutes': settings.DOKU_PAYMENT_MINUTES,
        'remaining_ms': max(0, int((checkout.payment_deadline-timezone.now()).total_seconds()*1000))
                        if checkout.payment_deadline else None,
    })
