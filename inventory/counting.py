"""Closing stock: once a day staff write down what is left, and that becomes the balance."""
import re
from datetime import date, timedelta
from math import isfinite

from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import F
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from core.branches import branch_filter, holds_all, in_branch, picked_branch
from core.decorators import outlet_scope, staff_required
from core.models import Store
from .models import Ingredient, StockCount, StockEntry
from .units import BASE, shown_number, shown_unit

# Names used in the staff's WhatsApp note, next to the names in the app.
SAME = [{'stroberi', 'strawberry', 'strawberi', 'stroberry'}, {'es batu', 'es', 'ice', 'ice cube', 'ice cubes'},
        {'pisang', 'banana'}, {'mangga', 'mango'}, {'coklat', 'cokelat', 'chocolate'}, {'gula', 'sugar'},
        {'air', 'water', 'galon', 'air galon'}, {'oat', 'oats'}, {'yogurt', 'yoghurt'}, {'vanilla', 'vanila'},
        {'packaging', 'cup', 'gelas'}, {'sedotan', 'straw'}, {'creamer', 'krimer'}]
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


# The order people count in, agreed with Faris. Anything not listed comes last.
PARTS = [('Buah', ('mangga', 'stroberi', 'pisang')), ('Bubuk', ('coklat', 'creamer', 'vanilla', 'oat', 'protein', 'gula')),
         ('Cairan', ('yogurt', 'air', 'es batu')), ('Kemasan', ('packaging', 'sedotan'))]
PLACE = {group(name): (n, m) for n, (_, names) in enumerate(PARTS) for m, name in enumerate(names)}


def in_parts(rows, name):
    """[(part, rows)] in counting order. `name` gives a row's ingredient name."""
    found = {}
    for row in sorted(rows, key=lambda r: (PLACE.get(group(name(r)), (len(PARTS), 0)), name(r).casefold())):
        found.setdefault(PLACE.get(group(name(row)), (len(PARTS), 0))[0], []).append(row)
    return [(PARTS[n][0] if n < len(PARTS) else 'Lainnya', group_rows) for n, group_rows in found.items()]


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


CORRECT_DAYS = 7


def can_correct(day):
    return timedelta(0) <= timezone.localdate() - day <= timedelta(days=CORRECT_DAYS)


def day_counts(store, day):
    """The day's updates, oldest first. A correction follows the update it corrects."""
    return list(StockCount.objects.filter(store=store, created_at__date=day).select_related('created_by').order_by('created_at', 'pk'))


def day_amounts(counts):
    left = {}
    for count in counts:
        left.update({row['name']: row for row in count.rows})
    return left


@staff_required
def stock_count(request):
    founder = holds_all(request.user)
    branch = picked_branch(request) or (Store.objects.order_by('name').first() if founder else None)
    if not branch:
        return redirect('no_permission')
    ingredients = list(Ingredient.objects.filter(store=branch).order_by('name'))
    day, recorded = request.GET.get('day'), {}
    if day:
        # Correcting an earlier day: only what was counted then can be changed.
        try:
            day = date.fromisoformat(day)
        except ValueError:
            raise Http404
        recorded = day_amounts(day_counts(branch, day)) if can_correct(day) else {}
        if not recorded or day == timezone.localdate():
            return redirect(reverse('stock_count') + f'?branch={branch.pk}')
        ingredients = [i for i in ingredients if i.name in recorded]
    note, unread, typed, lines, errors = request.POST.get('note', '')[:5000], [], {}, {}, {}
    if request.method == 'POST' and request.POST.get('action') == 'read' and not day:
        found, unread = read_note(note, ingredients)
        typed = {i.pk: shown_number(found[i.pk][0], i.unit, thousands=False) for i in ingredients if i.pk in found}
        lines = {pk: ', '.join(source) for pk, (_, source) in found.items()}
        if not found:
            messages.error(request, 'Belum ada bahan yang terbaca. Tulis satu bahan per baris, misalnya "Pisang: 5,3 kg".')
    elif request.method == 'POST':
        typed = {i.pk: request.POST.get(f'left_{i.pk}', '').strip() for i in ingredients}
        left, units = {}, {i.pk: shown_unit(i.unit) for i in ingredients}
        for pk, text in typed.items():
            if not text:
                continue
            try:
                left[pk] = float(text.replace(',', '.'))
            except ValueError:
                left[pk] = -1
            if not isfinite(left[pk]) or not 0 <= left[pk] <= 10**9:
                errors[pk] = 'Isi angka 0 atau lebih.'
            elif units[pk][1] > 1 and left[pk] >= 500:
                errors[pk] = f'Angkanya terlalu besar. Isi dalam {units[pk][0]}, misalnya 5,3.'
            else:
                left[pk] = round(left[pk] * units[pk][1], 3)
        if not left:
            messages.error(request, 'Isi sisa minimal satu bahan.')
        elif not errors and day:
            correct_day(request.user, branch, day, left)
            messages.success(request, f'Stok {day:%d/%m/%Y} dibetulkan, {len(left)} bahan.')
            return redirect('stock_count_detail', pk=day_counts(branch, day)[0].pk)
        elif not errors:
            save_count(request.user, branch, left)
            messages.success(request, f'Stok {branch.member_name} diperbarui, {len(left)} bahan.')
            return redirect(reverse('inventory_dashboard') + (f'?branch={branch.pk}' if founder else ''))
    rows = [dict(item=i, now=recorded[i.name]['left'] if day else i.quantity_in_stock, left=typed.get(i.pk, ''), line=lines.get(i.pk, ''), error=errors.get(i.pk, '')) for i in ingredients]
    return render(request, 'inventory/stock_count.html', {
        'parts': in_parts(rows, lambda r: r['item'].name),
        'day': day, 'today': next(reversed(day_counts(branch, timezone.localdate())), None),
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


@transaction.atomic
def correct_day(user, store, day, left):
    """Fix an earlier day. Today's balance follows only when nobody counted the ingredient after that day."""
    items = list(Ingredient.objects.select_for_update().filter(store=store, pk__in=left).order_by('pk'))
    counts = day_counts(store, day)
    recorded, moment, rows = day_amounts(counts), counts[-1].created_at, []
    later = [c for c in StockCount.objects.filter(store=store, created_at__gt=moment).order_by('created_at', 'pk')
             if timezone.localdate(c.created_at) > day]
    for ingredient in items:
        before, now = recorded[ingredient.name]['left'], left[ingredient.pk]
        change = round(now - before, 3)
        if not change:
            continue
        rows.append(dict(name=ingredient.name, unit=ingredient.unit, before=before, left=now))
        entries = [(moment, change)]
        recount = next((c for c in later if any(r['name'] == ingredient.name for r in c.rows)), None)
        if recount:
            entries.append((recount.created_at, -change))
        else:
            Ingredient.objects.filter(pk=ingredient.pk).update(quantity_in_stock=F('quantity_in_stock') + change)
        for when, quantity in entries:
            entry = StockEntry.objects.create(ingredient=ingredient, quantity=quantity, reason='stock_count')
            StockEntry.objects.filter(pk=entry.pk).update(timestamp=when)
    if rows:
        fix = StockCount.objects.create(store=store, created_by=user, rows=rows, corrected_at=timezone.now())
        StockCount.objects.filter(pk=fix.pk).update(created_at=moment)


def daily_counts(request):
    """One row per branch and day. The last update of the day is the one that counts."""
    counts = in_branch(StockCount.objects.filter(corrected_at=None).select_related('store', 'created_by').defer('rows'), request)
    days = {}
    for count in counts.order_by('-created_at'):
        days.setdefault((timezone.localdate(count.created_at), count.store_id), count)
    return Paginator(list(days.values()), 30).get_page(request.GET.get('p'))


@staff_required
def stock_count_detail(request, pk):
    counts = outlet_scope(StockCount.objects.select_related('store', 'created_by'), request.user)
    count = get_object_or_404(counts, pk=pk)
    day = timezone.localdate(count.created_at)
    updates = day_counts(count.store, day)
    return render(request, 'inventory/stock_count_detail.html', {
        'count': count, 'day': day, 'can_correct': can_correct(day), 'updates': updates, 'parts': in_parts(day_amounts(updates).values(), lambda r: r['name']), 'role': request.user.role})
