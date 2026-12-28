"""Closing stock: once a day staff write down what is left, and that becomes the balance."""
import re
from math import isfinite

from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from core.branches import branch_filter, holds_all, in_branch, picked_branch
from core.decorators import outlet_scope, staff_required
from core.models import Store
from .models import Ingredient, StockCount, StockEntry

# Names used in the staff's WhatsApp note, next to the names in the app.
SAME = [{'stroberi', 'strawberry', 'strawberi', 'stroberry'}, {'es batu', 'es', 'ice', 'ice cube', 'ice cubes'},
        {'pisang', 'banana'}, {'mangga', 'mango'}, {'coklat', 'cokelat', 'chocolate'}, {'gula', 'sugar'},
        {'air', 'water', 'galon', 'air galon'}, {'oat', 'oats'}, {'yogurt', 'yoghurt'}, {'vanilla', 'vanila'},
        {'packaging', 'cup', 'gelas'}, {'sedotan', 'straw'}, {'creamer', 'krimer'}]
BASE = {'gram': 'g', 'gr': 'g', 'g': 'g', 'ml': 'ml', 'pcs': 'pcs', 'pc': 'pcs', 'pieces': 'pcs'}
UNITS = {'kg': ('g', 1000), 'kilo': ('g', 1000), 'g': ('g', 1), 'gr': ('g', 1), 'gram': ('g', 1),
         'l': ('ml', 1000), 'liter': ('ml', 1000), 'ltr': ('ml', 1000), 'ml': ('ml', 1),
         'pcs': ('pcs', 1), 'pc': ('pcs', 1), 'pieces': ('pcs', 1)}
PACKS = {'cup', 'pack', 'pak', 'bks', 'bungkus', 'botol', 'galon', 'pouch', 'dus', 'plastik'}
PACK_SIZE = {'air': 19000, 'es batu': 25000}  # One gallon and one bag of ice. Everything else comes per 1000.
LINE = re.compile(r'^[\s.\-•*]*(?P<name>[^\W\d][^:=]*?)\s*[:=]\s*(?P<value>\S.*)$')
PLAIN = re.compile(r'^[\s.\-•*]*(?P<name>[^\W\d][^\d:=]*?)\s+(?P<value>\d.*)$')
SIZE = re.compile(r'(\d+(?:[.,]\d+)?)\s*(kg|gram|gr|g|liter|ltr|ml|l)\b', re.I)
VALUE = re.compile(r'^(?:(\d+)\s+)?(?:(\d+)/(\d+)|(\d[\d.,]*))\s*([a-z]*)\.?$', re.I)


def number(text, big):
    """5.300 is five thousand three hundred, except before kg or liter, where it is 5.3."""
    if not big and re.fullmatch(r'\d{1,3}([.,]\d{3})+', text):
        return float(re.sub(r'[.,]', '', text))
    text = text.replace(',', '.')
    return float(text) if re.fullmatch(r'\d+(\.\d+)?', text) else None


def read_amount(text, base, size, pack=1000):
    """What a note's value means in the ingredient's own unit, or None when that is unclear."""
    match = VALUE.match(text.strip())
    if not match:
        return None
    whole, top, bottom, plain, unit = match.groups()
    unit = unit.lower()
    if unit and unit not in UNITS and unit not in PACKS:
        return None
    if top:
        if not int(bottom):
            return None
        value = int(whole or 0) + int(top) / int(bottom)
    else:
        value = None if whole else number(plain, unit in UNITS and UNITS[unit][1] == 1000)
    if value is None:
        return None
    if unit in UNITS:
        kind, times = UNITS[unit]
        return value * times if kind == base else None
    if size:
        return value * size
    # Without a unit a small number counts packs, and a large one is already in gram or ml.
    if base == 'pcs' or not unit and value >= 100:
        return value
    return value * pack


def group(name):
    name = ' '.join(name.casefold().split())
    return next((i for i, words in enumerate(SAME) if name in words), name)


def pack_size(ingredient):
    return next((size for name, size in PACK_SIZE.items() if group(ingredient.name) == group(name)), 1000)


def read_note(text, ingredients):
    """({ingredient pk: (amount, [lines])}, [lines that were not understood])"""
    known = {}
    for ingredient in ingredients:
        known.setdefault(group(ingredient.name), ingredient)
    found, unread = {}, []
    for line in text.splitlines():
        line = line.strip()
        if re.search(r'\buang\b', line, re.I):  # The same note also carries the cash of the week.
            continue
        match = LINE.match(line) or PLAIN.match(line)
        if not match:
            if re.search(r'[^\W\d]', line) and re.search(r'\d', line):
                unread.append(line)
            continue
        name, size = match['name'], None
        ingredient = known.get(group(SIZE.sub('', name)))
        base = BASE.get(ingredient.unit.strip().lower()) if ingredient else None
        pack = SIZE.search(name)
        if pack and base:
            kind, times = UNITS[pack[2].lower()]
            size = float(pack[1].replace(',', '.')) * times if kind == base else None
        amount = read_amount(match['value'], base, size, pack_size(ingredient)) if base else None
        if amount is None or pack and not size:
            unread.append(line)
            continue
        before, lines = found.get(ingredient.pk, (0, []))
        found[ingredient.pk] = before + amount, lines + [line]
    return found, unread


def plain(value):
    value = round(value, 3)
    return str(int(value)) if value == int(value) else str(value)


@staff_required
def stock_count(request):
    founder = holds_all(request.user)
    branch = picked_branch(request) or (Store.objects.order_by('name').first() if founder else None)
    if not branch:
        return redirect('no_permission')
    ingredients = list(Ingredient.objects.filter(store=branch).order_by('name'))
    note, unread, typed, lines, errors = request.POST.get('note', '')[:5000], [], {}, {}, {}
    if request.method == 'POST' and request.POST.get('action') == 'read':
        found, unread = read_note(note, ingredients)
        typed = {pk: plain(amount) for pk, (amount, _) in found.items()}
        lines = {pk: ', '.join(source) for pk, (_, source) in found.items()}
        if not found:
            messages.error(request, 'Belum ada bahan yang terbaca. Tulis satu bahan per baris, misalnya "Pisang: 5,3 kg".')
    elif request.method == 'POST':
        typed = {i.pk: request.POST.get(f'left_{i.pk}', '').strip() for i in ingredients}
        left = {}
        for pk, text in typed.items():
            if not text:
                continue
            try:
                left[pk] = float(text.replace(',', '.'))
            except ValueError:
                left[pk] = -1
            if not isfinite(left[pk]) or not 0 <= left[pk] <= 10**9:
                errors[pk] = 'Isi angka 0 atau lebih.'
        if not left:
            messages.error(request, 'Isi sisa minimal satu bahan.')
        elif not errors:
            save_count(request.user, branch, left)
            messages.success(request, f'Stok {branch.member_name} diperbarui, {len(left)} bahan.')
            return redirect(reverse('inventory_dashboard') + (f'?branch={branch.pk}' if founder else ''))
    return render(request, 'inventory/stock_count.html', {
        'rows': [dict(item=i, left=typed.get(i.pk, ''), line=lines.get(i.pk, ''), error=errors.get(i.pk, '')) for i in ingredients],
        'note': note, 'unread': unread, 'was_read': bool(lines), 'store': branch, 'role': request.user.role,
        'choices': Store.objects.order_by('name') if founder else [],
    })


@transaction.atomic
def save_count(user, store, left):
    """Sales may land while someone is counting, so the difference is taken from the locked balance."""
    rows = []
    for ingredient in Ingredient.objects.select_for_update().filter(store=store, pk__in=left).order_by('pk'):
        before, now = ingredient.quantity_in_stock, left[ingredient.pk]
        rows.append(dict(name=ingredient.name, unit=ingredient.unit, before=round(before, 3), left=now))
        if now != before:
            StockEntry.objects.create(ingredient=ingredient, quantity=now - before, reason='stock_count')
            ingredient.quantity_in_stock = now
            ingredient.save(update_fields=['quantity_in_stock'])
    return StockCount.objects.create(store=store, created_by=user, rows=sorted(rows, key=lambda r: r['name'].casefold()))


def daily_counts(request):
    """One row per branch and day. The last update of the day is the one that counts."""
    counts = in_branch(StockCount.objects.select_related('store', 'created_by').defer('rows'), request)
    days = {}
    for count in counts.order_by('-created_at'):
        days.setdefault((timezone.localdate(count.created_at), count.store_id), count)
    return Paginator(list(days.values()), 30).get_page(request.GET.get('p'))


@staff_required
def stock_count_detail(request, pk):
    counts = outlet_scope(StockCount.objects.select_related('store', 'created_by'), request.user)
    count = get_object_or_404(counts, pk=pk)
    updates = list(counts.filter(store=count.store, created_at__date=timezone.localdate(count.created_at)).order_by('created_at'))
    left = {}
    for update in updates:
        left.update({row['name']: row for row in update.rows})
    return render(request, 'inventory/stock_count_detail.html', {
        'count': count, 'updates': updates, 'rows': sorted(left.values(), key=lambda r: r['name'].casefold()), 'role': request.user.role})
