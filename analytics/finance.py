import csv
import hashlib
import uuid
from collections import defaultdict
from datetime import date

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q, Sum
from django.db.models.functions import TruncDate
from django.http import HttpResponseBadRequest, HttpResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache

from employee.models import Attendance, Employee
from core.audit import log
from core.models import Store
from sales.models import Order
from .founder import founder, report
from .models import CashOpening, Entry, Bill, Talangin, TipShare, FounderSeat
from .forms import EntryForm


def identity(user):
    return FounderSeat.objects.filter(user=user).values_list('name',flat=True).first()


def defaults(user):
    seat = identity(user)
    last = Entry.objects.filter(created_by=user,batch=None,store__deleted_at=None).exclude(store=None).order_by('-created_at').first()
    return dict(pic=seat or user.get_full_name() or user.username,advanced=seat in ('Faris','Dije'),
                store=last.store_id if last else getattr(Store.objects.order_by('pk').first(),'pk',None))


def categories():
    return {k:{c:n for c,n in v.items() if c not in ('tips','history')} for k,v in Entry.CATEGORIES.items()}


def entries():
    return Entry.objects.defer('receipt').order_by('pk')


def pending():
    return entries().filter(advanced=True,settled=None,voided_at=None)


def fingerprint(values):
    return hashlib.sha256(repr(values).encode()).hexdigest()


def advances(lock=False):
    groups = defaultdict(list)
    for e in pending().select_for_update() if lock else pending():
        groups[e.pic.strip().casefold()].append(e)
    return [dict(name=rows[0].pic,rows=rows,total=sum(e.amount for e in rows),
                 start=min(e.date for e in rows),end=max(e.date for e in rows),
                 stamp=fingerprint([(e.pk,e.pic,e.amount,e.date) for e in rows]))
            for rows in groups.values()]


def retire(user,pk):
    e = get_object_or_404(entries(),pk=pk,created_by=user)
    if e.payroll_id or e.batch_id:
        raise PermissionDenied
    rows = entries().filter(bill_id=e.bill_id) if e.bill_id else entries().filter(pk=pk)
    if any(x.settled or x.voided_at for x in rows.select_for_update()):
        raise PermissionDenied
    rows.update(voided_at=timezone.now(),voided_by=user)
    if e.bill_id:
        Bill.objects.filter(pk=e.bill_id).update(digest=None)
    return e


def recent(user):
    seen = set()
    for e in entries().filter(created_by=user,voided_at=None,batch=None).select_related('bill').defer(
            'bill__receipt','bill__proof').order_by('-created_at')[:500]:
        key = e.bill_id or e.pk
        if key not in seen:
            seen.add(key)
            yield e
            if len(seen)==5:
                break


@founder
@never_cache
@transaction.atomic
def home(request):
    """The form without a photo. Without ?new or ?edit there is nothing to fill in, so Cash flow opens."""
    if request.method!='POST' and not request.GET.get('new') and not request.GET.get('edit'):
        query = request.GET.urlencode()
        return redirect(reverse('finance_cash')+(f'?{query}' if query else ''))
    initial = defaults(request.user)
    initial['store'] = request.GET.get('branch') or initial['store']
    old = None
    if request.GET.get('edit'):
        old = get_object_or_404(Entry,pk=request.GET['edit'],created_by=request.user,
                                settled=None,voided_at=None,bill=None)
        initial = {k:getattr(old,k) for k in ('store','name','date','amount','pic','advanced',
                                               'category','ingredient','purchased_qty','kind')}
        initial.update(price_source=bool(old.ingredient_id),supplemental=old.kind=='usage')
    form = EntryForm(request.POST if request.method=='POST' else None,request.FILES or None,initial=initial)
    if form.is_valid():
        d = form.cleaned_data
        if d['category']=='tips':
            return HttpResponseBadRequest()
        values = {k:d[k] for k in ('store','name','date','amount','pic','advanced','category')}
        if d['price_source']:
            values.update(ingredient=d['ingredient'],purchased_qty=d['purchased_qty'],purchased_unit=d['ingredient'].unit)
        if old:
            values.update(replaces=old,receipt=old.receipt,receipt_type=old.receipt_type)
        if d['photo']:
            values.update(receipt=d['photo'].read(),receipt_type=d['photo'].content_type)
        _,created = Entry.objects.get_or_create(pk=d['token'],defaults=dict(created_by=request.user,**values))
        if created and old:
            retire(request.user,old.pk)
        return redirect(f"{reverse('finance_cash')}?saved=1&period={d['date']:%Y-%m}")
    return render(request,'founder/finance.html',dict(page='finance',form=form,categories=categories()))


def tip_plan():
    today = timezone.localdate()
    pools = Order.objects.filter(member_checkout__is_simulated=False,member_checkout__tip__gt=0,
        created_at__date__lte=today).annotate(day=TruncDate('created_at')).values(
        'day','store_id').annotate(total=Sum('member_checkout__tip')).order_by('day','store_id')
    frozen = defaultdict(list)
    for s in TipShare.objects.order_by('employee_id'):
        frozen[s.day,s.store_id].append(s)
    groups, missing, extras = defaultdict(list), [], defaultdict(int)
    stores = Store.all_objects.in_bulk()
    people = Employee.all_objects.in_bulk()
    for pool in pools:
        day,branch,total = pool['day'],pool['store_id'],int(pool['total'])
        month = day.replace(day=1)
        shares = frozen.pop((day,branch),[])
        if not shares:
            ids = set(Attendance.objects.filter(check_in__date=day,store_id=branch).values_list('employee_id',flat=True))
            if not ids or not branch:
                missing.append((day,stores.get(branch),total,'Cek kehadiran'))
                continue
            base,remainder = divmod(total,len(ids))
            ids = sorted(ids,key=lambda i:(extras[month,i],i))
            shares = [TipShare(day=day,store_id=branch,employee_id=i,amount=base+(n<remainder))
                      for n,i in enumerate(ids)]
        elif sum(s.amount for s in shares)!=total:
            missing.append((day,stores.get(branch),total,'Total berubah setelah pembagian. Rekonsiliasi dulu.'))
            continue
        shares.sort(key=lambda s:s.employee_id)
        for s in shares:
            extras[month,s.employee_id] += s.amount-total//len(shares)
            s.store = stores[branch]
            if not s.transferred and s.amount:
                groups[month,s.employee_id].append((s,shares))
    for (day,branch),shares in frozen.items():
        missing.append((day,stores.get(branch),sum(s.amount for s in shares),'Order sumber berubah. Cek Sales.'))
    result = []
    for (month,i),pairs in groups.items():
        rows = [s for s,_ in pairs]
        stamp = fingerprint((i,[(s.day,s.store_id,[(x.employee_id,x.amount) for x in all_rows])
                                for s,all_rows in pairs]))
        result.append(dict(name=people[i].name,month=month,rows=rows,total=sum(s.amount for s in rows),
            due=month<today.replace(day=1),stamp=stamp,pairs=pairs))
    return result,missing


@founder
@never_cache
@transaction.atomic
def transfers(request):
    post = request.method=='POST'
    today = timezone.localdate()
    bimo = identity(request.user)=='Bimo'
    if post:
        if not bimo:
            raise PermissionDenied
        FounderSeat.objects.select_for_update().get(name='Bimo',user=request.user)
        try:
            paid = date.fromisoformat(request.POST.get('paid',''))
            if paid>today:
                raise ValueError()
        except ValueError:
            return HttpResponseBadRequest('Periksa tanggal transfer.')
    groups = advances(post)
    tips,missing = tip_plan()
    if post:
        stamp = request.POST.get('stamp')
        for g in groups:
            if stamp==g['stamp'] and paid>=g['end']:
                batch = Talangin.objects.create(by=request.user,transferred=paid,
                    **{k:g[k] for k in ('name','total','start','end')})
                ids = [e.pk for e in g['rows']]
                pending().filter(pk__in=ids).update(transfer=batch,settled=paid,settled_by=request.user)
                return redirect('/finance/transfer/?saved=1')
        for g in tips:
            if stamp==g['stamp'] and paid.replace(day=1)>g['month']:
                batch = uuid.uuid4()
                for share,shares in g['pairs']:
                    if not share.pk:
                        for s in shares:
                            s.save(force_insert=True)
                    share.transferred,share.by,share.batch = paid,request.user,batch
                    share.save()
                return redirect('/finance/transfer/?saved=1')
        return HttpResponse('Rincian berubah atau tanggal terlalu awal. Muat ulang dan cocokkan dengan transfer.',status=409)
    history = TipShare.objects.exclude(batch=None).values('batch','employee__name','transferred').annotate(
        total=Sum('amount')).order_by('-transferred')
    return render(request,'founder/transfers.html',dict(page='finance',today=today,bimo=bimo,
        advances=groups,tips=tips,missing=missing,history=Talangin.objects.order_by('-recorded'),
        tip_history=history,legacy=Entry.objects.filter(category='tips',voided_at=None).exists()))


def balance():
    """Money Shooties holds now: the counted opening plus every cash movement since. No tips, simulations or old imports."""
    opening = CashOpening.objects.first()
    if not opening:
        return None
    today = timezone.localdate()
    since = lambda field: Q(**{f'{field}__gte':opening.date,f'{field}__lte':today})
    moved = Entry.objects.filter(voided_at=None,batch=None).exclude(category='tips').filter(
        Q(advanced=True) & since('settled') | Q(advanced=False,bill=None) & since('date') |
        Q(advanced=False) & since('bill__paid_on')).order_by().values('category').annotate(total=Sum('amount'))
    total = opening.amount
    for row in moved:
        kind = next(k for k,v in Entry.CATEGORIES.items() if row['category'] in v)
        total += {'in':1,'out':-1,'usage':0}[kind]*row['total']
    sales = Order.objects.filter(created_at__date__gte=opening.date,created_at__date__lte=today).exclude(
        member_checkout__is_simulated=True).exclude(member_checkout__passport__isnull=False).exclude(
        payment_method__name__iexact='shooties passport')
    return total+int(sales.aggregate(total=Sum('total_price'))['total'] or 0)


def download(rows,period):
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="shooties-cash-flow-{period:%Y-%m}.csv"'
    response.write('\ufeff')  # Excel needs this to read UTF-8.
    # A leading quote stops spreadsheets from running text as a formula.
    safe = lambda v: "'"+v if v[:1] in ('=','+','-','@','\t','\r') else v
    out = csv.writer(response)
    out.writerow(['Date','Description','Category','Store','PIC','Status','Cash flow','Amount (IDR)'])
    for r in rows:
        out.writerow([r['day'].isoformat(),safe(r['name']),r['category'],safe(str(r['store'] or '')),safe(r['pic']),r['status'],
                      {'in':'In','out':'Out'}.get(r['flow'],'No cash'),int(r['amount'])])
    return response


def record_salary(payroll,user):
    """A paid payroll becomes one salary expense, split over the outlets where the days were worked."""
    if Entry.objects.filter(payroll=payroll).exists() or not payroll.total_paid:
        return
    shares = defaultdict(int)
    for day in payroll.days.all():
        shares[day.store_id] += day.salary+day.bonus
    if not shares:
        shift = payroll.attendances.exclude(store=None).first()
        shares[shift.store_id if shift else None] = payroll.total_paid
    loose = shares.pop(None,0)
    if loose:
        # Paid days without attendance follow the outlet worked most, or the employee's login.
        home = max(shares,key=shares.get) if shares else getattr(payroll.employee.user,'store_id',None)
        shares[home] += loose
    name = f'Gaji {payroll.employee.name} {payroll.period_start:%d/%m} – {payroll.period_end:%d/%m/%Y}'[:140]
    Entry.objects.bulk_create([Entry(payroll=payroll,store_id=store,date=timezone.localdate(),name=name,category='salary',
        amount=amount,pic=identity(user) or user.username,created_by=user) for store,amount in shares.items() if amount])


@founder
@never_cache
def cash(request):
    q = request.GET
    bimo = identity(request.user)=='Bimo'
    if request.method=='POST':
        if not bimo:
            raise PermissionDenied
        try:
            amount,day = int(request.POST['amount']),date.fromisoformat(request.POST['date'])
            if day>timezone.localdate() or abs(amount)>10**12:
                raise ValueError()
        except (KeyError,ValueError):
            messages.error(request,'Periksa saldo dan tanggalnya. Saldo ditulis angka bulat tanpa titik.')
        else:
            opening = CashOpening.objects.first() or CashOpening()
            opening.amount,opening.date,opening.by = amount,day,request.user
            opening.save()
            log(request.user,opening,f'Saldo awal diisi {amount} per {day:%d/%m/%Y}')
            messages.success(request,'Saldo awal tersimpan.')
        return redirect('finance_cash')
    try:
        period = date.fromisoformat((q.get('period') or timezone.localdate().strftime('%Y-%m'))+'-01')
        branch = get_object_or_404(Store,pk=int(q['branch'])) if q.get('branch') else None
        if not 2000<=period.year<=timezone.localdate().year:
            raise ValueError()
    except ValueError:
        return HttpResponseBadRequest()
    data = report(period,branch)
    rows = []
    for first in data['records']:
        for e in getattr(first,'parts',[first]):
            paid = e.settled if e.advanced else e.bill.paid_on if e.bill_id else e.date
            status = 'Voided' if e.voided_at else 'Not reimbursed' if not paid else 'Reimbursed' if e.advanced else 'Recorded'
            flow = e.kind if paid and paid.replace(day=1)==period and not e.voided_at and e.category!='tips' else 'usage'
            rows.append(dict(day=paid if flow!='usage' else e.date,name=e.name,entry=e,amount=e.amount,
                pic=e.pic,status=status,category=e.get_category_display(),store=e.store,flow=flow))
    for o in data['sales_orders']:
        if getattr(getattr(o,'member_checkout',None),'passport_id',None) or (
                o.payment_method and o.payment_method.name.strip().lower()=='shooties passport'):
            continue
        rows.append(dict(day=timezone.localdate(o.created_at),name=f'#{o.pk} · {o.name}',pic='Sales',
            status='Recorded',category='Sales',store=o.store,amount=o.total_price,flow='in'))
    filters = {k:sorted({r[k] for r in rows}) for k in ('category','pic','status')}
    def matches(r):
        bill = r['entry'].bill if 'entry' in r else None
        text = ' '.join([r['name'],r['pic'],r['category'],str(r['amount']),bill.name if bill else ''])
        return q.get('q','').casefold() in text.casefold() and all(
            not q.get(k) or q[k]==r[k] for k in (*filters,'flow'))
    rows = sorted(filter(matches,rows),key=lambda r:r['day'],reverse=True)
    incoming,outgoing = [sum(r['amount'] for r in rows if r['flow']==kind) for kind in ('in','out')]
    if q.get('download'):
        return download(rows,period)
    params = q.copy()
    if 'p' in params:
        del params['p']
    net,cash_now = incoming-outgoing,balance()
    return render(request,'founder/cash.html',dict(page='finance',opening=CashOpening.objects.first(),balance=cash_now,bimo=bimo,
        balance_size=abs(cash_now or 0),net_size=abs(net),narrowed=any(q.get(k) for k in ('flow',*filters)),
        today=timezone.localdate(),month=period,branch=branch,stores=Store.all_objects.order_by('name'),
        filters=[(k,label,filters[k],q.get(k)) for k,label in zip(filters,['Category','PIC','Status'])],
        incoming=incoming,outgoing=outgoing,net=net,params=params.urlencode(),
        rows=Paginator(rows,25).get_page(q.get('p'))))
