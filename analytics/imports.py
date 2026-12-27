"""Bring old records in from CSV: upload, check every row, save, and undo a whole file if needed."""
import csv
import hashlib
import io
import json
import re
from datetime import datetime

from django import forms
from django.contrib import messages
from django.contrib.admin.models import LogEntry
from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from core.audit import log
from core.models import Store
from sales.models import Order
from .finance import identity
from .founder import founder
from .models import CashOpening, Entry, ImportBatch

MAX_ROWS = 3000
COLUMNS = {'date': ('date', 'tanggal'), 'category': ('category', 'kategori'), 'name': ('description', 'deskripsi', 'keterangan'),
           'amount': ('amount', 'nominal', 'jumlah'), 'store': ('store', 'outlet', 'cabang')}
GUESSES = [('salary', ('salary', 'gaji', 'wage', 'bonus')), ('rent', ('rent', 'sewa')), ('power', ('electric', 'listrik', 'utilit')),
           ('water', ('water', 'galon')), ('delivery', ('delivery', 'ongkir', 'shipping')),
           ('stock', ('ingredient', 'suppl', 'stock', 'stok', 'bahan', 'fruit', 'buah'))]
OUT = {k: v for k, v in Entry.CATEGORIES['out'].items() if k != 'tips'}


class BadFile(Exception):
    pass


def read_amount(text):
    """Rp5,000,000 / 5.000.000 / 5000000 → 5000000. None when it is not a whole positive amount."""
    value = re.sub(r'(?i)rp|idr|\s', '', str(text or ''))
    if re.fullmatch(r'\d{1,3}([.,])\d{3}(\1\d{3})*([.,]\d{1,2})?', value):
        value = re.sub(r'[.,]\d{1,2}$', '', value)
        value = re.sub(r'[.,]', '', value)
    elif re.fullmatch(r'\d+([.,]0{1,2})?', value):
        value = re.split(r'[.,]', value)[0]
    else:
        return None
    return int(value) if 0 < int(value) <= 999999999999 else None


def read_date(text):
    text = str(text or '').strip()
    for pattern in ('%m/%d/%Y', '%Y-%m-%d', '%m/%d/%y'):
        try:
            value = datetime.strptime(text, pattern).date()
        except ValueError:
            continue
        return value if 2000 <= value.year and value <= timezone.localdate() else None
    return None


def read_table(data):
    for encoding in ('utf-8-sig', 'cp1252'):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise BadFile('File tidak bisa dibaca. Unduh ulang sebagai CSV dari Google Sheet.')
    if '\x00' in text:
        raise BadFile('Ini bukan file CSV. Di Google Sheet pilih File → Download → CSV.')
    first = text.split('\n', 1)[0]
    table = [[cell.strip() for cell in row] for row in csv.reader(
        io.StringIO(text), delimiter=';' if first.count(';') > first.count(',') else ',')]
    return [row for row in table if any(row)]


def find_columns(table):
    """The header may sit below a title, so look for the first row that names a date and an amount."""
    for index, row in enumerate(table[:15]):
        found = {}
        for key, words in COLUMNS.items():
            for position, cell in enumerate(row):
                if position not in found.values() and any(cell.casefold().startswith(word) for word in words):
                    found[key] = position
                    break
        if 'date' in found and 'amount' in found:
            return index, found
    raise BadFile('Kolom Date dan Amount tidak ditemukan. Pastikan baris judul kolomnya ikut diunduh.')


def build_rows(table, income):
    index, columns = find_columns(table)
    stores = {}
    for store in Store.all_objects.all():
        for label in {store.name, store.member_name}:
            stores.setdefault(label.casefold(), store.pk)
    rows = []
    for number, cells in enumerate(table[index + 1:], index + 2):
        get = lambda key: cells[columns[key]] if key in columns and columns[key] < len(cells) else ''
        if not any(get(key) for key in columns):
            continue
        source = get('category')
        day, amount = read_date(get('date')), read_amount(get('amount'))
        guess = next((k for k, words in GUESSES if any(w in source.casefold() for w in words)), 'operation')
        rows.append(dict(line=number, date=day.isoformat() if day else '', raw_date=get('date')[:40], name=get('name')[:140],
                         amount=amount, raw_amount=get('amount')[:40], source=source[:140],
                         category='history' if income else guess, store=stores.get(get('store').casefold()),
                         raw_store=get('store')[:60], keep=True))
    if not rows:
        raise BadFile('Tidak ada baris data di file ini.')
    if len(rows) > MAX_ROWS:
        raise BadFile(f'Maksimal {MAX_ROWS} baris per file. Bagi filenya per tahun.')
    if income:
        days = [r['date'] for r in rows if r['date']]
        sold = {d.isoformat() for d in Order.objects.exclude(member_checkout__is_simulated=True).filter(
            created_at__date__gte=min(days, default='2000-01-01')).dates('created_at', 'day')}
        for row in rows:
            row['sold'] = row['date'] in sold
            row['keep'] = not row['sold']
    return rows


@founder
@never_cache
def upload(request):
    if request.method == 'POST':
        file = request.FILES.get('file')
        income = request.POST.get('kind') == 'in'
        try:
            if not file:
                raise BadFile('Pilih file CSV dulu.')
            if file.size > 2 * 1024 * 1024:
                raise BadFile('Ukuran file maksimal 2 MB.')
            data = file.read()
            mark = hashlib.sha256(data).hexdigest()
            before = ImportBatch.objects.filter(digest=mark).first()
            if before and before.saved_at:
                raise BadFile(f'File ini sudah diimpor pada {timezone.localtime(before.saved_at):%d/%m/%Y}. Batalkan impor itu dulu kalau mau mengulang.')
            rows = build_rows(read_table(data), income)
            batch, _ = ImportBatch.objects.update_or_create(digest=mark, defaults=dict(
                name=file.name[:140], income=income, rows=rows, created_by=request.user))
            return redirect('import_draft', pk=batch.pk)
        except (BadFile, csv.Error) as error:
            messages.error(request, str(error))
        return redirect('finance_import')
    batches = ImportBatch.objects.exclude(saved_at=None).order_by('-saved_at')
    return render(request, 'founder/import.html', {
        'drafts': ImportBatch.objects.filter(saved_at=None).order_by('-created_at'),
        'batches': [(b, b.entries.filter(voided_at=None).count(), b.undone_at) for b in batches],
        'todo': [e for e in Entry.objects.filter(voided_at=None, batch__isnull=False).defer('receipt').order_by('-date') if e.incomplete][:100],
        'opening': CashOpening.objects.first(),
    })


def check(row, opening, income, stores):
    """Turn one edited row into entry values, or say what still has to be fixed."""
    if not isinstance(row, dict):
        return None, 'Baris tidak dikenali.'
    day, amount = read_date(row.get('date')), read_amount(row.get('amount'))
    if not day:
        return None, 'Tanggal kosong atau salah.'
    if not amount:
        return None, 'Nominal kosong atau salah.'
    if opening and day >= opening.date:
        return None, f'Tanggalnya sudah masuk sistem baru (mulai {opening.date:%d/%m/%Y}).'
    category = 'history' if income else row.get('category')
    if category != 'history' and category not in OUT:
        return None, 'Pilih kategori.'
    store = str(row.get('store') or '')
    if store and store not in stores:
        return None, 'Outlet tidak dikenali.'
    return dict(date=day, amount=amount, category=category, store_id=int(store) if store else None,
                name=str(row.get('name') or '').strip()[:140] or Entry.NO_NAME,
                source=str(row.get('source') or '')[:140]), ''


@founder
@never_cache
@transaction.atomic
def draft(request, pk):
    batches = ImportBatch.objects.filter(saved_at=None)
    batch = get_object_or_404(batches.select_for_update() if request.method == 'POST' else batches, pk=pk)
    opening = CashOpening.objects.first()
    if request.method == 'POST':
        if request.POST.get('action') == 'discard':
            batch.delete()
            messages.success(request, 'Impor dibatalkan. Tidak ada yang tersimpan.')
            return redirect('finance_import')
        try:
            rows = json.loads(request.POST.get('rows', ''))
            assert isinstance(rows, list) and len(rows) <= MAX_ROWS
        except (ValueError, AssertionError):
            messages.error(request, 'Data tidak terbaca. Muat ulang halaman ini.')
            return redirect('import_draft', pk=pk)
        stores = {str(s) for s in Store.all_objects.values_list('pk', flat=True)}
        values, bad = [], 0
        for row in rows:
            if isinstance(row, dict) and row.get('keep'):
                value, row['error'] = check(row, opening, batch.income, stores)
                bad += bool(row['error'])
                values.append(value)
        if bad or not values:
            batch.rows = [r for r in rows if isinstance(r, dict)]
            batch.save(update_fields=['rows'])
            messages.error(request, f'{bad} baris perlu diperbaiki dulu.' if bad else 'Belum ada baris yang dipilih.')
            return redirect('import_draft', pk=pk)
        pic = identity(request.user) or request.user.username
        Entry.objects.bulk_create([Entry(batch=batch, pic=pic, created_by=request.user, **v) for v in values], batch_size=500)
        batch.saved_at, batch.rows = timezone.now(), []
        batch.save(update_fields=['saved_at', 'rows'])
        log(request.user, batch, f'{len(values)} baris diimpor')
        messages.success(request, f'{len(values)} baris tersimpan. Saldo kas tidak berubah.')
        return redirect('finance_import')
    return render(request, 'founder/import_draft.html', {
        'batch': batch, 'rows': batch.rows, 'opening': opening.date.isoformat() if opening else '', 'categories': OUT,
        'stores': [dict(id=s.pk, name=s.member_name) for s in Store.all_objects.order_by('name')],
        'sources': sorted({r.get('source') or '' for r in batch.rows}) if not batch.income else [],
    })


@founder
@require_POST
@transaction.atomic
def undo(request, pk):
    batch = get_object_or_404(ImportBatch.objects.select_for_update().exclude(saved_at=None), pk=pk, undone_at=None)
    now = timezone.now()
    count = batch.entries.filter(voided_at=None).update(voided_at=now, voided_by=request.user)
    batch.undone_at, batch.undone_by, batch.digest = now, request.user, None  # The same file may come in again.
    batch.save(update_fields=['undone_at', 'undone_by', 'digest'])
    log(request.user, batch, f'Impor dibatalkan, {count} baris')
    messages.success(request, f'Impor dibatalkan. {count} baris tidak lagi dihitung.')
    return redirect('finance_import')


class RowForm(forms.ModelForm):
    amount = forms.IntegerField(label='Nominal (Rp)', min_value=1, max_value=999999999999,
                                widget=forms.NumberInput(attrs={'inputmode': 'numeric'}))

    class Meta:
        model = Entry
        fields = ('date', 'name', 'amount', 'category', 'store')
        labels = {'date': 'Tanggal', 'name': 'Keterangan', 'category': 'Kategori', 'store': 'Outlet'}
        widgets = {'date': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['store'].queryset = Store.all_objects.order_by('name')
        self.fields['store'].required = False
        self.fields['category'].choices = [('history', Entry.CATEGORIES['in']['history'])] if self.instance.kind == 'in' else list(OUT.items())

    def clean_date(self):
        value, opening = self.cleaned_data['date'], CashOpening.objects.first()
        if value > timezone.localdate() or opening and value >= opening.date:
            raise forms.ValidationError('Catatan lama harus sebelum tanggal pindah ke sistem baru.')
        return value


@founder
@never_cache
@transaction.atomic
def row(request, pk):
    """Imported rows may be corrected by every founder. The old and new values stay in the history."""
    entry = get_object_or_404(Entry.objects.defer('receipt').filter(batch__isnull=False, voided_at=None), pk=pk)
    form = RowForm(request.POST if request.method == 'POST' else None, instance=entry)
    if request.method == 'POST' and request.POST.get('action') == 'void':
        Entry.objects.filter(pk=pk).update(voided_at=timezone.now(), voided_by=request.user)
        log(request.user, entry, 'Baris impor dibatalkan')
        messages.success(request, 'Baris tidak lagi dihitung.')
        return redirect('finance_import')
    if request.method == 'POST' and form.is_valid():
        changes = ', '.join(f'{form.fields[n].label} dari “{form.initial.get(n) or "kosong"}” menjadi “{form.cleaned_data[n] or "kosong"}”'
                            for n in form.changed_data)
        form.save()
        if changes:
            log(request.user, entry, 'Diubah: ' + changes)
        messages.success(request, 'Perubahan tersimpan.')
        return redirect('finance_import')
    return render(request, 'founder/import_row.html', {
        'form': form, 'entry': entry, 'history': LogEntry.objects.filter(
            content_type=ContentType.objects.get_for_model(Entry), object_id=str(entry.pk)).select_related('user'),
    })
