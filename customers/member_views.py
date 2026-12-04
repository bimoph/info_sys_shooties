from django import forms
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

from core.decorators import member_required
from core.models import Store
from inventory.catalog import menu_cards
from sales.models import MemberCheckout, MemberCheckoutItem, PaymentMethod
from .forms import MemberSignupForm
from .models import Customer
from sales.services import complete_member_checkout


class MemberLoginView(LoginView):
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


def branches():
    return Store.objects.filter(smoothie_menus__price__gt=0).distinct().order_by('name')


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
    return render(request, 'members/orders.html', {
        'checkouts': request.user.checkouts.select_related('store', 'order').prefetch_related('items__smoothie').order_by('-created_at'),
    })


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
    if request.method == 'POST' and form.is_valid():
        items = [MemberCheckoutItem(smoothie=menu, unit_price=int(menu.price), quantity=form.cleaned_data[f'menu_{menu.pk}'])
                 for menu in menus if form.cleaned_data[f'menu_{menu.pk}']]
        prices = {str(item.smoothie_id): item.unit_price for item in items}
        if cart and prices != cart['prices']:
            form.add_error(None, 'Menu atau harga berubah. Periksa pilihanmu sebelum melanjutkan.')
        elif not PaymentMethod.objects.filter(name__iexact='QRIS', is_active=True).exists():
            form.add_error(None, 'Pembayaran QRIS sedang tidak tersedia.')
        elif not items:
            form.add_error(None, 'Pilih minimal satu cup.')
        elif not request.user.is_authenticated:
            request.session['smoothie_cart'] = {
                'store': store_id, 'quantities': form.cleaned_data,
                'prices': prices, 'id': str(uuid4()),
            }
            return redirect('member_login')
        elif request.user.role != 'member' or not hasattr(request.user, 'member_profile'):
            form.add_error(None, 'Gunakan akun Tim Shooties yang terhubung ke Passport untuk memesan.')
        else:
            with transaction.atomic():
                checkout, created = MemberCheckout.objects.get_or_create(
                    pk=cart['id'] if cart else uuid4(), member=request.user,
                    defaults={'store': store, 'total_price': sum(item.subtotal for item in items)},
                )
                if created:
                    for item in items:
                        item.checkout = checkout
                    MemberCheckoutItem.objects.bulk_create(items)
            request.session.pop('smoothie_cart', None)
            return redirect('member_checkout', checkout_id=checkout.pk)
    return render(request, 'members/menu.html', {
        'store': store, 'stores': branches(), 'form': form, 'menu_fields': menu_cards(menus, form),
    })


@member_required
@never_cache
def checkout_detail(request, checkout_id):
    checkout = get_object_or_404(MemberCheckout.objects.select_related('store', 'order'), pk=checkout_id, member=request.user)
    if request.method == 'GET' and request.GET.get('status') == '1':
        return JsonResponse({'status': checkout.member_status})
    placeholder = settings.DEBUG and settings.MEMBER_PAYMENT_PLACEHOLDER
    payment_error = ''
    if placeholder and request.method == 'POST' and request.POST.get('action') == 'check_payment':
        try:
            complete_member_checkout(checkout, simulated=True)
        except (IntegrityError, Customer.DoesNotExist, PaymentMethod.DoesNotExist, PaymentMethod.MultipleObjectsReturned):
            payment_error = 'Pesanan belum berhasil dibuat. Coba lagi atau hubungi tim outlet.'
        else:
            return redirect('member_checkout', checkout_id=checkout.pk)
    can_submit = checkout.order_id is None and (not checkout.payment_reference or checkout.payment_needs_correction)
    form = forms.Form(request.POST if request.method == 'POST' else None)
    form.fields['reference'] = forms.CharField(max_length=80, label='Nomor referensi QRIS')
    if not placeholder and request.method == 'POST' and can_submit and form.is_valid():
        reference = ''.join(form.cleaned_data['reference'].split()).upper()
        if len(reference) > 80:
            form.add_error('reference', 'Nomor referensi maksimal 80 karakter.')
        else:
            MemberCheckout.objects.filter(
                pk=checkout.pk, order__isnull=True, payment_reference=checkout.payment_reference,
                payment_needs_correction=checkout.payment_needs_correction,
            ).update(payment_reference=reference, payment_needs_correction=False)
            return redirect('member_checkout', checkout_id=checkout.pk)
    return render(request, 'members/checkout.html', {
        'checkout': checkout, 'items': checkout.items.select_related('smoothie'),
        'form': form, 'can_submit': can_submit,
        'placeholder_payment': placeholder, 'payment_error': payment_error,
    })
