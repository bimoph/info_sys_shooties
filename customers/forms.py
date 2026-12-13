from .models import Customer
from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.contrib.auth import authenticate
import uuid

from core.models import User
from .utils import find_customer_by_phone, normalize_phone


def clean_phone_number(phone):
    phone = (phone or '').strip()
    if any(ch.isalpha() for ch in phone):
        raise forms.ValidationError('Phone number must contain digits only (no letters).')
    if len(normalize_phone(phone)) < 7:
        raise forms.ValidationError('Please enter a valid phone number.')
    return phone


class CustomerForm(forms.ModelForm):
    class Meta:
        model = Customer
        fields = ['name', 'phone']

    def clean_phone(self):
        return clean_phone_number(self.cleaned_data.get('phone'))


class MemberAuthenticationForm(AuthenticationForm):
    username = forms.CharField(label='Nomor telepon', widget=forms.TextInput(attrs={'autocomplete': 'tel', 'inputmode': 'tel'}))

    def clean(self):
        phone = self.cleaned_data.get('username')
        password = self.cleaned_data.get('password')
        if phone and password:
            customer = find_customer_by_phone(phone)
            username = customer.user.username if customer and customer.user_id else ''
            self.user_cache = authenticate(self.request, username=username, password=password)
            if self.user_cache is None:
                raise self.get_invalid_login_error()
            self.confirm_login_allowed(self.user_cache)
        return self.cleaned_data

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if user.role != 'member':
            raise self.get_invalid_login_error()


class MemberSignupForm(UserCreationForm):
    name = forms.CharField(max_length=100, label='Nama')
    phone = forms.CharField(max_length=15, label='Nomor telepon')

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ('name', 'phone')

    def __init__(self, *args, customer=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.customer = customer
        if customer:
            for field in ('name', 'phone'):
                self.fields[field].initial = getattr(customer, field)
                self.fields[field].disabled = True

    def save(self, commit=True):
        user = super().save(commit=False)
        user.username = 'member_' + uuid.uuid4().hex
        if commit:
            user.save()
        return user

    def clean_phone(self):
        phone = normalize_phone(clean_phone_number(self.cleaned_data['phone']))
        existing = find_customer_by_phone(phone)
        if existing and (not self.customer or existing.pk != self.customer.pk or existing.user_id):
            raise forms.ValidationError('Nomor sudah terdaftar. Masuk atau daftar melalui halaman Passport milikmu.')
        return phone
