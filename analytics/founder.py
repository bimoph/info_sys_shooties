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
from sales.models import Order, OrderItem
from .forms import EntryForm
from .models import Entry, Bill
from django.db import transaction

founder = role_required(['admin'])
MONTHS = 'Jan Feb Mar Apr Mei Jun Jul Agu Sep Okt Nov Des'.split()


def ranking(counts):
    total = sum(counts.values())
    return [(key,value,round(value*100/total) if total else 0) for key,value in counts.most_common()]


def report(period, branch):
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
        method = row['payment_method__name'] or 'Tidak tercatat'
        gift = method.strip().lower() == 'shooties passport' or row['member_checkout__passport_id']
        sale = 0 if gift else row['amount']
        tips = row['tips'] or 0
        m['active'] = True
        m['count'] += row['n']
        m['gifts'] += row['n'] if gift else 0
        m['sales'] += sale
        m['tips'] += tips
        m['inflow'] += sale + tips
        if day.month == month:
            daily[day.day] += sale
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
    if months[month-1]['auto']:
        costs['HPP otomatis dari Sales'] = months[month-1]['auto']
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
            if entry.category in Entry.COSTS:
                m['cost'] += entry.amount
                if booked == period:
                    costs['COGS manual' if entry.category == 'cogs' else entry.get_category_display()] += entry.amount
            if entry.category == 'cogs':
                m['cogs'] += entry.amount
            if entry.advanced and not paid:
                m['pending'] += entry.amount
        if paid and paid.year == year and entry.kind != 'usage':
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
    selected = months[month-1]
    days = min(monthrange(year,month)[1], max(0,(today-period).days+1))
    values = [daily[i+1] for i in range(days)]
    peak = max(values, default=0)
    menus = OrderItem.objects.filter(order__in=orders.filter(created_at__month=month)).order_by().values(
        'smoothie__name').annotate(cups=Sum('quantity'))
    return dict(months=months, selected=selected, missing=', '.join(missing), records=records,
        sales_orders=orders.filter(created_at__month=month).select_related('payment_method','store','member_checkout')
            .prefetch_related('orderitem_set__smoothie').order_by('-created_at','-pk'),
        annual={k:sum(m[k] for m in months) for k in ('profit','revenue','cost')},
        scale=scale, has_data=any(m['active'] for m in months),
        daily=[(i+1,v,round(100*v/peak) if peak else 0) for i,v in enumerate(values)],
        average=round(sum(values)/days) if days else 0, median=median(values) if days else 0,
        peak=peak, peak_day=values.index(peak)+1 if peak else None,
        costs=ranking(costs), methods=ranking(methods),
        menus=ranking(Counter({r['smoothie__name']:r['cups'] for r in menus})))


@founder
@never_cache
def dashboard(request, page='analytics'):
    today = timezone.localdate()
    try:
        period = date.fromisoformat(request.GET.get('period',today.strftime('%Y-%m'))+'-01')
        if not 2000 <= period.year <= today.year:
            raise ValueError
        branch_id = int(request.GET['branch']) if request.GET.get('branch') else None
    except ValueError:
        return HttpResponseBadRequest('Periksa periode dan cabang.')
    branch = get_object_or_404(Store,pk=branch_id) if branch_id is not None else None
    context = dict(page=page, today=today, period=period, branch=branch, stores=Store.objects.order_by('name'))
    if page == 'finance':
        form = EntryForm(request.POST if request.method=='POST' else None, request.FILES or None,
            initial={'pic':request.user.get_full_name() or request.user.username,'store':branch})
        if form.is_bound and form.is_valid():
            data = form.cleaned_data
            photo = data['photo']
            fields = {key:data[key] for key in ('store','date','name','amount','pic','advanced','category')}
            if data['price_source']:
                fields.update(ingredient=data['ingredient'], purchased_qty=data['purchased_qty'],
                              purchased_unit=data['ingredient'].unit)
            if photo:
                fields.update(receipt=photo.read(),receipt_type=photo.content_type)
            entry, _ = Entry.objects.get_or_create(pk=data['token'],defaults=dict(created_by=request.user,**fields))
            return redirect(reverse('finance')+f'?period={entry.date:%Y-%m}&branch={entry.store_id}&saved=1')
        context.update(form=form, categories=Entry.CATEGORIES)
    context.update(report(period,branch))
    if page == 'analytics':
        context['sales_orders'] = Paginator(context['sales_orders'],20).get_page(request.GET.get('orders'))
    context['records'] = Paginator(context['records'],30).get_page(request.GET.get('p'))
    return render(request,'founder/'+page+'.html',context)


@founder
@require_POST
@transaction.atomic
def change(request,pk):
    entry = get_object_or_404(Entry.objects.defer('receipt'),pk=pk)
    active = Entry.objects.filter(pk=pk,voided_at__isnull=True)
    if entry.bill_id:
        active = Entry.objects.filter(bill_id=entry.bill_id,voided_at__isnull=True)
    if request.POST.get('action') == 'settle':
        active.filter(advanced=True,settled__isnull=True).update(settled=timezone.localdate(),settled_by=request.user)
    elif request.POST.get('action') == 'void':
        active.update(voided_at=timezone.now(),voided_by=request.user)
        if entry.bill_id:
            Bill.objects.filter(pk=entry.bill_id).update(digest=None)
    else:
        return HttpResponseBadRequest()
    return redirect(reverse('finance')+f'?period={entry.date:%Y-%m}&branch={entry.store_id}')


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
    return render(request,'founder/hpp.html',dict(page='hpp',stores=stores,branch=branch,
                  prices=prices.values(),recipes=recipes))


@founder
@never_cache
def receipt(request,pk):
    entry = get_object_or_404(Entry,pk=pk,receipt__isnull=False)
    return HttpResponse(bytes(entry.receipt),content_type=entry.receipt_type,
                        headers={'X-Content-Type-Options':'nosniff'})
