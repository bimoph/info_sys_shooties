from calendar import monthrange
from .costing import catalog
from collections import Counter
from datetime import date
from statistics import median

from django.core.paginator import Paginator
from django.db.models import Count, F, Q, Sum
from django.db.models.functions import TruncDate
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from core.decorators import role_required
from core.models import Store
from inventory.counting import in_parts
from sales.models import Order, OrderItem
from .forms import EntryForm
from .models import Entry, Bill
from django.db import transaction

founder = role_required(['admin'])
MONTHS = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()


def ranking(counts):
    total = sum(counts.values())
    return [(key,value,round(value*100/total) if total else 0) for key,value in counts.most_common()]


def report(period, branch, whole_year=False):
    year, month = period.year, period.month
    today = timezone.localdate()
    orders = Order.objects.exclude(member_checkout__is_simulated=True).filter(
        created_at__year=year, created_at__date__lte=today)
    entries = Entry.objects.filter(Q(date__year=year) | Q(settled__year=year) | Q(bill__paid_on__year=year)).select_related(
        'store','ingredient','bill').defer('receipt','bill__receipt','bill__proof')
    if branch:
        orders = orders.filter(store=branch)
        entries = entries.filter(store=branch)
    months = [dict(label=label, period=date(year,n,1), sales=0, income=0, cost=0, tips=0,
                   inflow=0, outflow=0, count=0, cogs=0, auto=0, unknown=0, gifts=0, pending=0, active=False)
              for n,label in enumerate(MONTHS,1)]
    daily, methods, costs = Counter(), Counter(), Counter()
    groups = orders.order_by().annotate(day=TruncDate('created_at')).values(
        'day','store_id','payment_method__name','member_checkout__passport_id'
    ).annotate(n=Count('pk'), amount=Sum('total_price'), tips=Sum('member_checkout__tip'))
    for row in groups:
        day = row['day']
        m = months[day.month-1]
        method = row['payment_method__name'] or 'Not recorded'
        gift = method.strip().lower() == 'shooties passport' or row['member_checkout__passport_id']
        sale = 0 if gift else row['amount']
        tips = row['tips'] or 0
        m['active'] = True
        m['count'] += row['n']
        m['gifts'] += row['n'] if gift else 0
        m['sales'] += sale
        m['tips'] += tips
        m['inflow'] += sale
        if whole_year or day.month == month:
            daily[day.month if whole_year else day.day] += sale
            methods['Shooties Passport' if gift else method] += row['n']

    # Aggregate items separately so a multi-menu order never multiplies sales or tips.
    totals = OrderItem.objects.filter(order__in=orders).order_by().values(
        'order__created_at__month').annotate(
        value=Sum(F('unit_cost')*F('quantity')),
        unknown=Sum('quantity',filter=Q(unit_cost__isnull=True)))
    for row in totals:
        m = months[row['order__created_at__month']-1]
        m['auto'] = m['cost'] = int(row['value'] or 0)
        m['unknown'] = row['unknown'] or 0
    auto = sum(m['auto'] for m in (months if whole_year else months[month-1:month]))
    if auto:
        costs['Automatic HPP from Sales'] = auto
    records = []
    bills = {}
    for entry in entries.order_by('-date','-created_at'):
        booked = entry.date.replace(day=1)
        paid = entry.settled if entry.advanced else (entry.bill.paid_on if entry.bill_id else entry.date)
        if booked == period or (paid and paid.replace(day=1) == period):
            if not entry.bill_id:
                records.append(entry)
            else:
                if entry.bill_id not in bills:
                    records.append(entry)
                    entry.parts = []
                    bills[entry.bill_id] = entry.parts
                bills[entry.bill_id].append(entry)
        if entry.voided_at:
            continue
        if booked.year == year:
            m = months[booked.month-1]
            m['active'] = True
            if entry.category == 'income':
                m['income'] += entry.amount
            elif entry.category == 'history':
                m['sales'] += entry.amount
                if whole_year or booked == period:
                    daily[entry.date.month if whole_year else entry.date.day] += entry.amount
            # Old months have no automatic HPP, so their stock purchases stand in for it.
            if entry.category in Entry.COSTS or (entry.batch_id and entry.category == 'stock'):
                m['cost'] += entry.amount
                if whole_year or booked == period:
                    costs['Manual COGS' if entry.category == 'cogs' else entry.get_category_display()] += entry.amount
            if entry.category == 'cogs':
                m['cogs'] += entry.amount
            if entry.advanced and not paid:
                m['pending'] += entry.amount
        if paid and paid.year == year and entry.kind != 'usage' and entry.category!='tips':
            m = months[paid.month-1]
            m['active'] = True
            m['inflow' if entry.kind == 'in' else 'outflow'] += entry.amount

    missing = []
    for m in months:
        m['revenue'] = m['sales'] + m['income']
        m['profit'] = m['revenue'] - m['cost']
        m['net'] = m['inflow'] - m['outflow']
        if m['unknown']:
            missing.append(m['label'])
    scale = max(abs(m['profit']) for m in months) or 1
    for m in months:
        m['height'] = round(48*abs(m['profit'])/scale)
    if whole_year:
        selected = {k: sum(m[k] for m in months) for k, v in months[0].items() if type(v) is int}
        days = today.month if year == today.year else 12
        chosen = orders
    else:
        selected = months[month-1]
        days = min(monthrange(year,month)[1], max(0,(today-period).days+1))
        chosen = orders.filter(created_at__month=month)
    name = (lambda n: MONTHS[n-1]) if whole_year else (lambda n: f'{n} {MONTHS[month-1]}')
    values = [daily[i+1] for i in range(days)]
    peak = max(values, default=0)
    open_days = [v for v in values if v]  # days without sales do not pull the average down
    menus = OrderItem.objects.filter(order__in=chosen).order_by().values(
        'smoothie__name').annotate(cups=Sum('quantity'))
    return dict(months=months, selected=selected, missing=', '.join(missing), records=records,
        sales_orders=chosen.select_related('payment_method','store','member_checkout')
            .prefetch_related('orderitem_set__smoothie').order_by('-created_at','-pk'),
        annual={k:sum(m[k] for m in months) for k in ('profit','revenue','cost')},
        scale=scale, has_data=any(m['active'] for m in months),
        daily=[(name(i+1),v,round(100*v/peak) if peak else 0) for i,v in enumerate(values)],
        average=round(sum(open_days)/len(open_days)) if open_days else 0, median=median(open_days) if open_days else 0,
        peak=peak, peak_day=name(values.index(peak)+1) if peak else None,
        costs=ranking(costs), methods=ranking(methods),
        menus=ranking(Counter({r['smoothie__name']:r['cups'] for r in menus})))


@founder
@never_cache
def dashboard(request, page='analytics'):
    today = timezone.localdate()
    try:
        # ?year=2026&month= is the whole year; ?period=2026-12 is one month.
        whole_year = 'year' in request.GET and not request.GET.get('month')
        if 'year' in request.GET:
            period = date(int(request.GET['year']), int(request.GET.get('month') or 1), 1)
        else:
            period = date.fromisoformat(request.GET.get('period',today.strftime('%Y-%m'))+'-01')
        if not 2000 <= period.year <= today.year:
            raise ValueError
        branch_id = int(request.GET['branch']) if request.GET.get('branch') else None
    except ValueError:
        return HttpResponseBadRequest('Periksa periode dan cabang.')
    branch = get_object_or_404(Store,pk=branch_id) if branch_id is not None else None
    context = dict(page=page, today=today, period=period, branch=branch, stores=Store.objects.order_by('name'))
    first = Order.objects.order_by('created_at').values_list('created_at__year', flat=True).first() or today.year
    oldest = Entry.objects.order_by('date').values_list('date__year', flat=True).first() or today.year
    context.update(whole_year=whole_year, years=range(today.year, min(first, oldest, period.year)-1, -1),
                   month_names=list(enumerate(MONTHS,1)))
    context.update(report(period,branch,whole_year))
    if page == 'analytics':
        context['sales_orders'] = Paginator(context['sales_orders'],20).get_page(request.GET.get('orders'))
    context['records'] = Paginator(context['records'],30).get_page(request.GET.get('p'))
    return render(request,'founder/'+page+'.html',context)


@founder
@require_POST
@transaction.atomic
def change(request,pk):
    from .finance import retire
    if request.POST.get('action') != 'void':
        return HttpResponse(status=403)
    retire(request.user,pk)
    return redirect('finance_cash')


@founder
@never_cache
def hpp(request):
    stores = Store.objects.order_by('name')
    key = request.GET.get('branch')
    if key and not key.isdecimal():
        return HttpResponseBadRequest()
    branch = get_object_or_404(stores,pk=key) if key else request.user.store or stores.first()
    prices, recipes = {}, []
    if branch:
        prices, recipes = catalog(branch, timezone.now(), branch.smoothie_menus.order_by('name'))
    name = lambda row: row['ingredient'].name
    for recipe in recipes:
        recipe['lines'] = [line for _, lines in in_parts(recipe['lines'],name) for line in lines]
    return render(request,'founder/hpp.html',dict(page='hpp',stores=stores,branch=branch,
                  parts=in_parts(prices.values(),name) if prices else [],recipes=recipes))


@founder
@never_cache
def receipt(request,pk):
    entry = get_object_or_404(Entry,pk=pk,receipt__isnull=False)
    return HttpResponse(bytes(entry.receipt),content_type=entry.receipt_type,
                        headers={'X-Content-Type-Options':'nosniff'})
