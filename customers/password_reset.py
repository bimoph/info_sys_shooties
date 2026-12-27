"""Forgotten member passwords: the member sends a ready-made WhatsApp message from their own number."""
import re
import secrets
from datetime import timedelta

from django import forms
from django.conf import settings
from django.contrib.auth import login
from django.contrib.auth.forms import SetPasswordForm
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone, translation
from django.utils.crypto import salted_hmac
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters

from .models import Customer, PasswordReset
from .utils import find_customer_by_phone, normalize_phone

VALID_FOR = timedelta(minutes=15)
MAX_REQUESTS = 5
ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
CODE = re.compile(r'\bSHOOTIES-([A-HJ-NP-Z2-9]{8})\b')
SESSION_KEY = 'password_reset'


def enabled():
    return bool(settings.WHATSAPP_NUMBER and settings.WHATSAPP_PHONE_NUMBER_ID
                and settings.WHATSAPP_APP_SECRET and settings.WHATSAPP_VERIFY_TOKEN)


def demo(request):
    """Local previews only: skip WhatsApp. Never available away from this computer."""
    return (settings.DEBUG and settings.WHATSAPP_DEMO and not enabled()
            and request.META.get('REMOTE_ADDR') in ('127.0.0.1', '::1'))


def international(phone):
    """0812…, 62812… and +62 812-… are the same Indonesian number."""
    digits = normalize_phone(phone)
    if digits.startswith('0'):
        return '62' + digits[1:]
    return '62' + digits if digits.startswith('8') else digits


def digest(code):
    return salted_hmac('member-password-reset', code, algorithm='sha256').hexdigest()


def find_member(phone):
    """The account that signs in with this number, or None. Staff and founders are never returned."""
    def account(customer):
        user = customer.user if customer else None
        return user if user and user.role == 'member' and user.is_active else None

    exact = account(find_customer_by_phone(phone))
    if exact:
        return exact
    matches = [user for customer in Customer.objects.filter(user__isnull=False).select_related('user')
               if international(customer.phone) == international(phone) and (user := account(customer))]
    return matches[0] if len(matches) == 1 else None


def start(phone):
    """Create a request and return (reset, code), or None after too many requests for this number."""
    now = timezone.now()
    PasswordReset.objects.filter(created_at__lt=now - timedelta(days=1)).delete()
    recent = PasswordReset.objects.filter(phone=international(phone), created_at__gt=now - VALID_FOR)
    if recent.count() >= MAX_REQUESTS:
        return None
    code = ''.join(secrets.choice(ALPHABET) for _ in range(8))
    reset = PasswordReset.objects.create(phone=international(phone), code_digest=digest(code),
                                         expires_at=now + VALID_FOR)
    return reset, code


def message_text(code):
    return (f'Halo Shooties, saya mau reset password akun saya. Kode: SHOOTIES-{code}\n\n'
            'Jangan kirim pesan ini kalau bukan kamu yang memintanya.')


def confirm_message(sender, text):
    """Accept a code only when it comes from the number that asked for it."""
    found = CODE.search(text.upper())
    if not found:
        return False
    now = timezone.now()
    reset = PasswordReset.objects.filter(code_digest=digest(found[1]), verified_at__isnull=True,
                                         used_at__isnull=True, expires_at__gt=now).first()
    if not reset or reset.phone != international(sender):
        return False
    return bool(PasswordReset.objects.filter(pk=reset.pk, verified_at__isnull=True).update(
        verified_at=now, expires_at=now + VALID_FOR))


class PhoneForm(forms.Form):
    phone = forms.CharField(label='Nomor telepon', max_length=20, widget=forms.TextInput(
        attrs={'autocomplete': 'tel', 'inputmode': 'tel'}))

    def clean_phone(self):
        phone = self.cleaned_data['phone'].strip()
        if not re.fullmatch(r'[\d\s()+.-]+', phone) or not 7 <= len(normalize_phone(phone)) <= 15:
            raise forms.ValidationError('Masukkan nomor telepon yang benar.')
        return phone


def current(request):
    """The unfinished request started in this browser, with the saved code and number as typed."""
    saved = request.session.get(SESSION_KEY) or {}
    reset = PasswordReset.objects.filter(pk=saved.get('id'), used_at__isnull=True,
                                         expires_at__gt=timezone.now()).first() if saved else None
    return reset, saved


def page(request, step, status=200, **context):
    # Django's own password hints follow the active language.
    with translation.override('id'):
        return render(request, 'members/password_reset.html', {'step': step, **context}, status=status)


@never_cache
def request_reset(request):
    if not (enabled() or demo(request)):
        return page(request, 'unavailable')
    form = PhoneForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        started = start(form.cleaned_data['phone'])
        if started:
            reset, code = started
            request.session[SESSION_KEY] = {'id': str(reset.pk), 'code': code,
                                            'phone': form.cleaned_data['phone']}
            return redirect('member_reset_send')
        form.add_error(None, 'Terlalu banyak permintaan. Coba lagi 15 menit lagi.')
    return page(request, 'phone', form=form, expired=request.GET.get('kedaluwarsa') == '1')


@never_cache
def send_code(request):
    from .whatsapp import chat_link

    reset, saved = current(request)
    if request.GET.get('status') == '1':
        return JsonResponse({'status': 'expired' if not reset else 'verified' if reset.verified_at else 'waiting'})
    if not reset:
        return expired(request)
    text = message_text(saved['code'])
    if request.method == 'POST' and demo(request):
        confirm_message(reset.phone, text)
        return redirect('member_reset_password')
    if reset.verified_at:
        return redirect('member_reset_password')
    return page(request, 'send', phone=saved['phone'], text=text, demo=demo(request),
                link=chat_link(text) if enabled() else '')


def expired(request):
    request.session.pop(SESSION_KEY, None)
    response = redirect('member_reset')
    response['Location'] += '?kedaluwarsa=1'
    return response


@never_cache
@sensitive_post_parameters()
def new_password(request):
    reset, saved = current(request)
    if not reset:
        return expired(request)
    if not reset.verified_at:
        return redirect('member_reset_send')
    user = find_member(saved['phone'])
    if not user:
        # Only the proven owner of the number gets this far, so this reveals nothing to strangers.
        return page(request, 'no_account')
    form = SetPasswordForm(user, request.POST if request.method == 'POST' else None)
    form.fields['new_password1'].label = 'Password baru'
    form.fields['new_password2'].label = 'Ulangi password baru'
    with translation.override('id'):
        valid = request.method == 'POST' and form.is_valid()
    if valid:
        with transaction.atomic():
            if not PasswordReset.objects.filter(pk=reset.pk, used_at__isnull=True).update(used_at=timezone.now()):
                return expired(request)
            form.save()  # A new password also signs out every other session.
            # Codes requested earlier for this number must not work afterwards.
            PasswordReset.objects.filter(phone=reset.phone, used_at__isnull=True).update(used_at=timezone.now())
        request.session.pop(SESSION_KEY, None)
        login(request, user)
        from .member_views import resume_cart
        if not request.session.get('smoothie_cart'):
            request.session['password_changed'] = True
        return resume_cart(request, redirect('member_account'))
    return page(request, 'password', form=form)
