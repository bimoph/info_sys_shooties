"""Manage: founders keep the shop's data here without Django Admin. Deleting always means hiding."""
import hashlib
import secrets
from datetime import timedelta
from urllib.parse import quote

from django import forms
from django.contrib import messages
from django.contrib.admin.models import ADDITION, CHANGE, DELETION, LogEntry
from django.contrib.contenttypes.models import ContentType
from django.contrib.auth.forms import SetPasswordForm
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_POST

from customers.forms import CustomerForm
from customers.models import Customer
from customers.utils import normalize_phone
from employee.models import Employee, SpecialDay
from inventory.models import AddOn, Ingredient, SmoothieMenu
from sales.models import PaymentMethod
from .audit import log
from .founder_tools import founder_only, normalized_photo
from .models import ResetLink, Store, User

ROLES = {'cashier': 'Blendist', 'manager': 'Manager', 'admin': 'Founder', 'member': 'Member'}
LINK_HOURS = 24
DATE = forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'})


class AccountEditor(forms.ModelForm):
    role = forms.ChoiceField(label='Peran', choices=[(k, v) for k, v in ROLES.items() if k != 'member'])

    class Meta:
        model = User
        fields = ('username', 'first_name', 'role', 'store')
        labels = {'first_name': 'Nama tampilan', 'store': 'Outlet'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['store'].required = False
        if self.instance.role == 'member' and self.instance.pk:
            for name in ('role', 'store', 'username'):
                del self.fields[name]

    def clean(self):
        data = super().clean()
        if data.get('role') in ('cashier', 'manager') and not data.get('store'):
            self.add_error('store', 'Pilih outlet untuk Blendist atau Manager.')
        return data

    def save(self, commit=True):
        if not self.instance.pk:
            self.instance.set_unusable_password()
        return super().save(commit)


class EmployeeEditor(forms.ModelForm):
    new_username = forms.CharField(
        label='Atau buat login baru', max_length=150, required=False,
        help_text='Isi username baru untuk Blendist ini. Password dibuat sendiri lewat reset link.')
    new_store = forms.ModelChoiceField(Store.objects.all(), label='Outlet login baru', required=False)

    class Meta:
        model = Employee
        fields = ('name', 'daily_salary', 'photo', 'user')
        labels = {'name': 'Nama karyawan', 'daily_salary': 'Gaji harian (Rp)', 'photo': 'Foto karyawan',
                  'user': 'Akun login untuk absen'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        taken = Employee.all_objects.exclude(pk=self.instance.pk).exclude(user=None).values('user')
        self.fields['user'].queryset = User.objects.exclude(role='member').exclude(pk__in=taken).order_by('username')
        self.fields['user'].required = False
        if self.instance.user_id:
            del self.fields['new_username'], self.fields['new_store']

    def clean_photo(self):
        return normalized_photo(self.cleaned_data['photo'])

    def clean(self):
        data = super().clean()
        username = data.get('new_username')
        if username:
            if data.get('user'):
                self.add_error('new_username', 'Pilih akun yang ada atau buat yang baru, jangan keduanya.')
            elif User.objects.filter(username__iexact=username).exists():
                self.add_error('new_username', 'Username ini sudah dipakai.')
            else:
                try:
                    User._meta.get_field('username').run_validators(username)
                except forms.ValidationError as error:
                    self.add_error('new_username', error)
            if not data.get('new_store'):
                self.add_error('new_store', 'Pilih outlet untuk login baru.')
        return data

    def save(self, commit=True):
        if self.cleaned_data.get('new_username'):
            user = User(username=self.cleaned_data['new_username'], role='cashier', store=self.cleaned_data['new_store'],
                        first_name=self.cleaned_data['name'][:150])
            user.set_unusable_password()
            user.save()
            self.instance.user = user
        return super().save(commit)


class MenuEditor(forms.ModelForm):
    class Meta:
        model=SmoothieMenu
        fields=("name","price","picture","stores")
        labels={"name":"Nama menu","price":"Harga (Rp)","picture":"Foto menu","stores":"Outlet yang menjual menu"}
        help_texts={"stores":"Kosongkan pilihan outlet untuk menghentikan penjualan tanpa menghapus riwayat."}
        widgets={"stores":forms.CheckboxSelectMultiple}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["stores"].required = False

    def clean_picture(self):
        return normalized_photo(self.cleaned_data["picture"])

    def clean_price(self):
        price=self.cleaned_data["price"]
        if price <= 0:
            raise forms.ValidationError("Harga harus lebih dari nol.")
        return price


class AddOnEditor(forms.ModelForm):
    class Meta:
        model = AddOn
        fields = ('name', 'price', 'is_active', 'menus')
        labels = {'name': 'Nama add-on', 'price': 'Harga (Rp)', 'is_active': 'Bisa dijual', 'menus': 'Menu yang memakainya'}
        widgets = {'menus': forms.CheckboxSelectMultiple}

    def clean_price(self):
        price = self.cleaned_data['price']
        if price < 0:
            raise forms.ValidationError('Harga tidak boleh negatif.')
        return price


class HolidayEditor(forms.ModelForm):
    day_off = forms.TypedChoiceField(label='Aturan', coerce=lambda v: v == 'True', choices=[
        ('True', 'Libur, tidak dicentang otomatis di payroll'), ('False', 'Hari kerja biasa, walau hari Minggu')])

    class Meta:
        model = SpecialDay
        fields = ('date', 'name', 'day_off')
        labels = {'date': 'Tanggal', 'name': 'Nama hari'}
        widgets = {'date': DATE}


class BranchEditor(forms.ModelForm):
    class Meta:
        model = Store
        fields = ('name', 'display_name', 'address')
        labels = {'name': 'Nama singkat', 'display_name': 'Nama untuk member', 'address': 'Alamat'}
        help_texts = {'display_name': ''}


class PaymentEditor(forms.ModelForm):
    class Meta:
        model = PaymentMethod
        fields = ('name', 'is_active')
        labels = {'name': 'Nama metode', 'is_active': 'Bisa dipakai'}
        help_texts = {'name': 'Hanya untuk pencatatan kasir. Tidak menyambungkan pembayaran baru.'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if locked_method(self.instance):
            self.fields['name'].disabled = True
            self.fields['name'].help_text = 'Nama ini dikunci karena dipakai checkout member dan laporan kas.'


def locked_method(method):
    return bool(method.pk) and method.name.strip().casefold() in ('qris', 'shooties passport')


def money(value):
    return 'Rp ' + f'{int(value):,}'.replace(',', '.')


class Section:
    def __init__(self, title, one, model, form, search, about, detail, order=('name',), verb='Delete'):
        self.title, self.one, self.model, self.form, self.search = title, one, model, form, search
        self.about, self.detail, self.order, self.verb = about, detail, order, verb

    def rows(self, deleted=False):
        if self.model is User:
            rows = User.objects.filter(is_active=not deleted)
        elif self.model is SpecialDay:
            rows = SpecialDay.objects.none() if deleted else SpecialDay.objects.all()
        else:
            rows = self.model.all_objects.filter(deleted_at__isnull=not deleted)
        return rows.order_by(*self.order)


SECTIONS = {
    'accounts': Section('Accounts', 'account', User, AccountEditor, ('username', 'first_name', 'member_profile__name'),
        'Login Blendist, manager, founder, dan member. Pemilik akun membuat password-nya sendiri.',
        lambda u: ROLES[u.role] + (f' · {u.store.member_name}' if u.store_id else ''), ('role', 'username'), 'Deactivate'),
    'employees': Section('Employees', 'employee', Employee, EmployeeEditor, ('name',),
        'Data gaji dan akun yang dipakai untuk absen.',
        lambda e: money(e.daily_salary) + ' per hari · ' + (f'login {e.user.username}' if e.user_id else 'belum punya login')),
    'customers': Section('Customers', 'customer', Customer, CustomerForm, ('name', 'phone'),
        'Pelanggan dan member Passport.', lambda c: c.phone + (' · punya akun' if c.user_id else '')),
    'menu': Section('Menu', 'menu', SmoothieMenu, MenuEditor, ('name',), 'Harga, foto, dan outlet yang menjual menu.',
        lambda m: money(m.price) + ' · ' + (', '.join(s.member_name for s in m.stores.all()) or 'tidak dijual')),
    'addons': Section('Add-ons', 'add-on', AddOn, AddOnEditor, ('name',),
        'Tambahan yang bisa dipilih di kasir. Harga baru hanya berlaku untuk pesanan berikutnya.',
        lambda a: money(a.price) + ('' if a.is_active else ' · nonaktif')),
    'holidays': Section('Holidays', 'holiday', SpecialDay, HolidayEditor, ('name',),
        'Hari Minggu sudah otomatis libur. Tambahkan tanggal merah, atau hari Minggu yang tetap masuk.',
        lambda d: 'Libur' if d.day_off else 'Hari kerja', ('-date',)),
    'branches': Section('Branches', 'branch', Store, BranchEditor, ('name', 'display_name'),
        'Cabang yang ditutup hilang dari kasir dan halaman member. Riwayatnya tetap ada.',
        lambda s: s.address or 'Alamat belum diisi', verb='Close'),
    'payments': Section('Payment Methods', 'payment method', PaymentMethod, PaymentEditor, ('name',),
        'Metode bayar yang muncul di kasir.', lambda p: 'Aktif' if p.is_active else 'Nonaktif'),
}


def get_section(key):
    if key not in SECTIONS:
        raise Http404
    return SECTIONS[key]


def protected(actor, obj):
    """Only a superuser may touch a superuser's account."""
    return isinstance(obj, User) and obj.is_superuser and not actor.is_superuser


def undeletable(actor, obj):
    if isinstance(obj, User) and obj == actor:
        return 'Akunmu sendiri tidak bisa dinonaktifkan dari sini.'
    if isinstance(obj, PaymentMethod) and locked_method(obj):
        return f'{obj.name} dipakai checkout member, jadi tidak bisa dihapus. Kamu bisa menonaktifkannya.'
    return ''


def find(section, pk):
    manager = section.model.objects if section.model in (User, SpecialDay) else section.model.all_objects
    return get_object_or_404(manager, pk=pk)


def is_deleted(obj):
    return not obj.is_active if isinstance(obj, User) else bool(getattr(obj, 'deleted_at', None))


@founder_only
@never_cache
def index(request):
    cards = []
    for key, s in SECTIONS.items():
        cards.append((key, reverse('manage_list', args=[key]), s.title, s.about, s.rows().count()))
        if key == 'menu':
            cards.append(('recipes', reverse('smoothie_menu_list'), 'Recipes', 'Bahan dan takaran per cup untuk tiap menu.', ''))
    return render(request, 'founder/manage.html', {'page': 'manage', 'cards': cards})


@founder_only
@never_cache
def listing(request, section):
    s = get_section(section)
    deleted, query = request.GET.get('show') == 'deleted', request.GET.get('q', '').strip()
    rows = s.rows(deleted)
    if query:
        match = Q()
        for field in s.search:
            match |= Q(**{f'{field}__icontains': query})
        rows = rows.filter(match)
    if s.model is User:
        rows = rows.select_related('store', 'member_profile')
        if request.GET.get('role') in ROLES:
            rows = rows.filter(role=request.GET['role'])
    elif s.model is SmoothieMenu:
        rows = rows.prefetch_related('stores')
    elif s.model is Employee:
        rows = rows.select_related('user')
    total = rows.count()
    names = {User: lambda u: u.first_name or getattr(getattr(u, 'member_profile', None), 'name', '') or u.username,
             SpecialDay: lambda d: f'{d.date:%d/%m/%Y} · {d.name}', Store: lambda x: x.member_name}
    name = names.get(s.model, lambda x: x.name)
    return render(request, 'founder/manage_list.html', {
        'page': 'manage', 's': s, 'key': section, 'deleted': deleted, 'q': query, 'total': total,
        'rows': [(row, name(row), s.detail(row)) for row in rows[:200]],
        'gone': s.rows(True).count(), 'roles': ROLES.items() if s.model is User else None,
    })


@founder_only
@never_cache
@transaction.atomic
def edit(request, section, pk=None):
    s = get_section(section)
    obj = find(s, pk) if pk is not None else None
    blocked = bool(obj) and protected(request.user, obj)
    form = s.form(request.POST if request.method == 'POST' else None,
                  request.FILES if request.method == 'POST' else None, instance=obj) \
        if s.form is not CustomerForm else CustomerForm(request.POST if request.method == 'POST' else None, instance=obj)
    if request.method == 'POST' and not blocked and form.is_valid():
        before = {name: form.initial.get(name) for name in form.changed_data}
        saved = form.save()
        if obj is None:
            log(request.user, saved, f'{s.title}: dibuat', ADDITION)
        elif form.changed_data:
            secret = ('photo', 'picture', 'menus', 'stores')
            log(request.user, saved, 'Diubah: ' + ', '.join(
                name if name in secret else f'{name} dari “{before[name]}” menjadi “{form.cleaned_data[name]}”'
                for name in form.changed_data))
        messages.success(request, 'Tersimpan.')
        if isinstance(saved, User) and obj is None:
            return redirect('manage_edit', section='accounts', pk=saved.pk)
        if isinstance(saved, Employee) and form.cleaned_data.get('new_username'):
            messages.info(request, 'Login baru dibuat. Tekan Create reset link supaya Blendist membuat password-nya.')
            return redirect('manage_edit', section='accounts', pk=saved.user_id)
        return redirect('manage_list', section=section)
    links = history = None
    if obj:
        history = LogEntry.objects.filter(
            content_type=ContentType.objects.get_for_model(s.model), object_id=str(obj.pk)).select_related('user')[:20]
    if isinstance(obj, User):
        links = obj.reset_links.select_related('created_by').order_by('-created_at')[:5]
    return render(request, 'founder/manage_edit.html', {
        'page': 'manage', 's': s, 'key': section, 'form': form, 'obj': obj, 'blocked': blocked,
        'deleted': bool(obj) and is_deleted(obj), 'reason': undeletable(request.user, obj) if obj else '',
        'history': history, 'links': links, 'is_account': isinstance(obj, User), 'now': timezone.now(),
    })


@founder_only
@require_POST
@transaction.atomic
def state(request, section, pk):
    """Delete or restore. Nothing leaves the database, except a holiday, which is only a setting."""
    s = get_section(section)
    obj = find(s, pk)
    back = redirect('manage_list', section=section)
    restoring = request.POST.get('action') == 'restore'
    problem = 'Akun superuser hanya bisa diubah superuser.' if protected(request.user, obj) else \
        '' if restoring else undeletable(request.user, obj)
    if problem:
        messages.error(request, problem)
        return back
    if restoring == is_deleted(obj):
        if isinstance(obj, User):
            obj.is_active = restoring
            obj.save(update_fields=['is_active'])
        elif restoring:
            obj.restore()
        elif isinstance(obj, SpecialDay):
            log(request.user, obj, f'Dihapus: {obj}', DELETION)
            obj.delete()
        else:
            obj.delete(by=request.user)
        if obj.pk:
            log(request.user, obj, 'Dipulihkan' if restoring else 'Dihapus atau ditutup', CHANGE if restoring else DELETION)
        messages.success(request, 'Dipulihkan.' if restoring else 'Dihapus dari daftar.' if isinstance(obj, SpecialDay)
                         else 'Dihapus dari daftar. Riwayatnya tetap ada dan bisa dipulihkan.')
    return back


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


@founder_only
@never_cache
@require_POST
@transaction.atomic
def create_reset_link(request, pk):
    user = get_object_or_404(User.objects.select_for_update(of=('self',)), pk=pk)
    if protected(request.user, user) or not user.is_active:
        messages.error(request, 'Akun superuser hanya bisa direset superuser.' if user.is_active else 'Akun ini nonaktif. Pulihkan dulu.')
        return redirect('manage_edit', section='accounts', pk=pk)
    now, token = timezone.now(), secrets.token_urlsafe(32)
    user.reset_links.filter(used_at=None, revoked_at=None).update(revoked_at=now)
    ResetLink.objects.create(user=user, digest=digest(token), created_by=request.user, created_at=now,
                             expires_at=now + timedelta(hours=LINK_HOURS))
    log(request.user, user, 'Reset link dibuat, berlaku 24 jam')
    url = request.build_absolute_uri(reverse('reset_link', args=[token]))
    customer = getattr(user, 'member_profile', None)
    phone = normalize_phone(customer.phone) if customer else ''
    if phone.startswith('0'):
        phone = '62' + phone[1:]
    text = f'Buka tautan ini untuk membuat password baru akun Shooties {user.username if not customer else ""}'.rstrip() + \
        f'. Berlaku 24 jam dan sekali pakai: {url}'
    return render(request, 'founder/reset_link.html', {
        'page': 'manage', 'account': user, 'url': url, 'customer': customer,
        'whatsapp': f'https://wa.me/{phone}?text={quote(text)}',
    })


@never_cache
@sensitive_post_parameters()
@transaction.atomic
def use_reset_link(request, token):
    links = ResetLink.objects.select_related('user')
    if request.method == 'POST':
        links = links.select_for_update(of=('self',))
    link = links.filter(digest=digest(token), used_at=None, revoked_at=None, expires_at__gt=timezone.now(),
                        user__is_active=True).first()
    form = SetPasswordForm(link.user, request.POST if request.method == 'POST' else None) if link else None
    done = False
    if form and request.method == 'POST' and form.is_valid():
        form.save()  # A new password also signs out every open session.
        link.used_at, done = timezone.now(), True
        link.save(update_fields=['used_at'])
        log(link.user, link.user, 'Password baru dibuat lewat reset link')
    response = render(request, 'members/reset_link.html', {
        'form': form, 'done': done, 'account': link.user if link else None,
        'login_url': reverse('member_login' if link and link.user.role == 'member' else 'login'),
    }, status=200 if link else 410)
    # 'no-referrer' makes browsers send "Origin: null", and Django then refuses the form.
    # 'same-origin' still keeps the link from reaching other sites.
    response['Referrer-Policy'] = 'same-origin'
    return response
