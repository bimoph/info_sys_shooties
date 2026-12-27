"""Sales page in Analytics: how much was sold, when, and of what. Costs and profit stay on the Profit page.

Sales are counted like in analytics.founder.report, so both pages show the same total.
"""
from calendar import monthrange
from collections import Counter
from datetime import date
from math import cos, log10, pi, sin

from django.db.models import Count, F, Q, Sum
from django.db.models.functions import ExtractHour, TruncDate
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from core.decorators import management_required, outlet_scope
from core.models import Store
from inventory.models import SmoothieMenu
from sales.models import Order, OrderItem, OrderItemAddOn, PaymentMethod
from .founder import MONTHS
from .models import Entry

TIMES = [('morning', 'Morning', '09–11', 9, 11), ('lunch', 'Lunch', '11–13', 11, 13),
         ('after_lunch', 'After lunch', '13–15', 13, 15), ('afternoon', 'Afternoon', '15–18', 15, 18)]
# Checked for colour blindness. Every slice also has its name and number beside the pie.
COLORS = ['#f28f3b', '#2a78d6', '#1baf7a', '#4a3aa7', '#e34948']
OTHER = '#a3a39d'


def rupiah(value):
    return f'Rp {int(value):,}'.replace(',', '.')


def cups_text(value):
    return f'{value} cup' + ('' if value == 1 else 's')


def average(counts, digits):
    """Days without sales are left out, like on the Profit page."""
    days = [value for value in counts.values() if value]
    return round(sum(days) / len(days), digits) if days else 0


def bars(rows, text, every=1):
    """Rows of (axis label, full label, value). The axis ends at a round number above the highest bar."""
    peak = max((value for _, _, value in rows), default=0)
    step = 10 ** int(log10(peak)) if peak else 1
    top = next(step * n for n in (1, 2, 4, 5, 6, 8, 10) if step * n >= peak) if peak else 0
    top = max(top, 2) if peak else 0
    short = lambda v: f'{v / 1_000_000:g}M' if v >= 1_000_000 else f'{v / 1000:g}k' if v >= 1000 else f'{v:g}'
    return {
        'peak': peak, 'crowded': every == 1 and len(rows) > 8, 'top': short(top), 'middle': short(top / 2),
        'rows': [{'label': label if i % every == 0 else '', 'tip': f'{full}: {text(value)}',
                  'height': round(100 * value / top, 1) if top else 0} for i, (label, full, value) in enumerate(rows)],
    }


def pie(counts, order, text):
    """Five biggest slices plus Other. A name keeps its colour when the filter changes, unless two would clash."""
    ranked = [(name, value) for name, value in counts.most_common() if value > 0]
    rest = sum(value for _, value in ranked[5:])
    total, used, slices, angle = sum(value for _, value in ranked), set(), [], 0.0
    for name, value in ranked[:5] + ([('Other', rest)] if rest else []):
        if name == 'Other' and rest:
            color = OTHER
        else:
            slot = order.index(name) % 5 if name in order else 0
            while slot in used:
                slot = (slot + 1) % 5
            used.add(slot)
            color = COLORS[slot]
        share = value / total
        turn = angle + share * 2 * pi
        point = lambda a: f'{50 + 48 * sin(a):.3f} {50 - 48 * cos(a):.3f}'
        slices.append({'name': name, 'value': text(value), 'share': f'{100 * share:.1f}'.replace('.', ',') + '%', 'color': color,
                       'path': '' if share > .9999 else f'M50 50L{point(angle)}A48 48 0 {int(share > .5)} 1 {point(turn)}Z'})
        angle = turn
    return slices


@management_required
def sales(request):
    today = timezone.localdate()
    stores = outlet_scope(Store.objects.order_by('name'), request.user, 'pk')
    get = request.GET
    try:
        whole_year = 'year' in get and not get.get('month')
        period = date(int(get.get('year') or today.year), int(get.get('month') or (1 if whole_year else today.month)), 1)
        branch_id = int(get['branch']) if get.get('branch') else None
        menu_ids = {int(value) for value in get.getlist('menu')}
        if not 2000 <= period.year <= today.year:
            raise ValueError
    except ValueError:
        return HttpResponseBadRequest('Periksa periode dan cabang.')
    branch = get_object_or_404(stores, pk=branch_id) if branch_id is not None else None
    time = next((t for t in TIMES if t[0] == get.get('time')), None)

    in_scope = outlet_scope(Order.objects.exclude(member_checkout__is_simulated=True), request.user)
    history = outlet_scope(Entry.objects.filter(category='history', voided_at=None), request.user)
    if branch:
        in_scope, history = in_scope.filter(store=branch), history.filter(store=branch)
    first = in_scope.order_by('created_at').values_list('created_at', flat=True).first()
    oldest = history.order_by('date').values_list('date__year', flat=True).first()
    first_year = min(timezone.localtime(first).year if first else today.year, oldest or today.year, period.year)
    orders = in_scope.filter(created_at__year=period.year, created_at__date__lte=today)
    history = history.filter(date__year=period.year)
    if not whole_year:
        orders, history = orders.filter(created_at__month=period.month), history.filter(date__month=period.month)
    if time:
        orders = orders.filter(created_at__hour__gte=time[3], created_at__hour__lt=time[4])
    if menu_ids:
        orders = orders.filter(pk__in=OrderItem.objects.filter(smoothie__in=menu_ids).values('order'))

    unit = (lambda day: day.month) if whole_year else (lambda day: day.day)
    sold, cups, count, methods, menus, hours = Counter(), Counter(), Counter(), Counter(), Counter(), Counter()
    for row in orders.order_by().annotate(day=TruncDate('created_at')).values(
            'day', 'payment_method__name', 'member_checkout__passport_id').annotate(n=Count('pk'), amount=Sum('total_price')):
        method = row['payment_method__name'] or 'Not recorded'
        gift = method.strip().lower() == 'shooties passport' or row['member_checkout__passport_id']
        amount = 0 if gift else row['amount']
        sold[unit(row['day'])] += amount
        count[unit(row['day'])] += row['n']
        methods[method] += amount
    items = OrderItem.objects.filter(order__in=orders)
    for row in items.order_by().annotate(day=TruncDate('order__created_at'), hour=ExtractHour('order__created_at')).values(
            'day', 'hour', 'smoothie__name').annotate(n=Sum('quantity')):
        cups[unit(row['day'])] += row['n']
        menus[row['smoothie__name']] += row['n']
        hours[next((t[1] for t in TIMES if t[3] <= row['hour'] < t[4]), 'Other hours')] += row['n']
    if not time and not menu_ids:  # imported totals have no hour or menu
        for entry in history:
            sold[unit(entry.date)] += entry.amount
            methods['Imported sales'] += entry.amount

    if whole_year:
        slots = [(n, MONTHS[n - 1], f'{MONTHS[n - 1]} {period.year}')
                 for n in range(1, (today.month if period.year == today.year else 12) + 1)]
    else:
        last = min(monthrange(period.year, period.month)[1], max(0, (today - period).days + 1))
        slots = [(n, str(n), f'{n} {MONTHS[period.month - 1]} {period.year}') for n in range(1, last + 1)]
    every = 1 if len(slots) <= 12 else 3
    totals = {'sales': sum(sold.values()), 'cups': sum(cups.values()), 'orders': sum(count.values())}
    addons = OrderItemAddOn.objects.filter(order_item__order__in=orders).order_by().values('addon__name').annotate(
        n=Sum('order_item__quantity'), revenue=Sum(F('order_item__quantity') * F('unit_price'))).order_by('-n')
    menu_list = outlet_scope(SmoothieMenu.objects.order_by('name'), request.user, 'stores__pk')
    shown_hours = [(label, f'{label} ({span})', hours[label]) for _, label, span, *_ in TIMES]
    if hours['Other hours']:
        shown_hours.append(('Other', 'Other hours', hours['Other hours']))
    return render(request, 'analytics/sales.html', {
        'page': 'sales', 'period': period, 'today': today, 'whole_year': whole_year, 'branch': branch, 'stores': stores,
        'years': range(today.year, first_year - 1, -1), 'month_names': list(enumerate(MONTHS, 1)),
        'time': time[0] if time else '', 'times': [(key, f'{label} ({span})') for key, label, span, *_ in TIMES],
        'menus': menu_list, 'menu_ids': menu_ids,
        'title': f'{period.year}' if whole_year else f'{MONTHS[period.month - 1]} {period.year}',
        'totals': totals,
        'average_sales': average(sold, 0),
        'average_cups': average(cups, 1),
        'sales_chart': bars([(label, full, sold[n]) for n, label, full in slots], rupiah, every),
        'cups_chart': bars([(label, full, cups[n]) for n, label, full in slots], cups_text, every),
        'hour_chart': bars(shown_hours, cups_text),
        'menu_pie': pie(menus, list(SmoothieMenu.objects.order_by('pk').values_list('name', flat=True)), cups_text),
        'payment_pie': pie(methods, list(PaymentMethod.objects.order_by('pk').values_list('name', flat=True)), rupiah),
        'addons': addons, 'addon_revenue': sum(a['revenue'] or 0 for a in addons),
        'table': [{'day': full, 'orders': count[n], 'cups': cups[n], 'sales': sold[n]}
                  for n, _, full in reversed(slots) if count[n] or sold[n]],
    })
