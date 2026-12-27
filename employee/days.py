"""One list of days per employee, shared by the Blendist summary and the payroll page."""
import hashlib
from collections import defaultdict
from datetime import timedelta

from django.db.models import Q, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

from sales.models import OrderItem
from .models import FULL_DAY_HOURS, Attendance, LeaveRequest, PayrollDay, SpecialDay, cup_bonus


def duration_label(hours):
    minutes = round(hours * 60)
    parts = [f'{minutes // 60} jam'] if minutes >= 60 or not minutes else []
    if minutes % 60:
        parts.append(f'{minutes % 60} menit')
    return ' '.join(parts)


def bonuses(stores, start, end):
    """{(store, date): bonus} from cups served between start and end (end not included)."""
    rows = OrderItem.objects.filter(
        order__store__in=stores, order__cancelled_at=None,
        order__served_at__date__gte=start, order__served_at__date__lt=end,
    ).annotate(day=TruncDate('order__served_at')).values('order__store', 'day').annotate(cups=Sum('quantity')).order_by()
    return {(r['order__store'], r['day']): cup_bonus(r['cups']) for r in rows}


def month_days(employees, start, end, today=None):
    """{employee.pk: [day, …]} for every date from start up to end (not included), never past today."""
    today = today or timezone.localdate()
    end = min(end, today + timedelta(days=1))
    dates = [start + timedelta(days=n) for n in range(max(0, (end - start).days))]
    shifts, stores = defaultdict(list), set()
    for shift in Attendance.objects.filter(employee__in=employees, check_in__date__gte=start, check_in__date__lt=end
                                           ).select_related('store', 'note_reviewed_by').order_by('check_in'):
        shifts[shift.employee_id, shift.day].append(shift)
        stores.add(shift.store_id)
    saved = {(d.payroll.employee_id, d.date): d for d in PayrollDay.objects.filter(
        payroll__employee__in=employees, date__gte=start, date__lt=end).select_related('payroll', 'store')}
    leaves = defaultdict(list)
    for leave in LeaveRequest.objects.filter(
            Q(start_date__lt=end), end_date__gte=start, requester__in=[e.user_id for e in employees if e.user_id]):
        leaves[leave.requester_id].append(leave)
    special = {d.date: d for d in SpecialDay.objects.filter(date__gte=start, date__lt=end)}
    bonus = bonuses(stores - {None}, start, end) if stores - {None} else {}

    result = {}
    for employee in employees:
        days = result[employee.pk] = []
        for date in dates:
            work = shifts.get((employee.pk, date), [])
            decided = saved.get((employee.pk, date))
            rule = special.get(date)
            off = rule.name if rule and rule.day_off else 'Minggu' if date.weekday() == 6 and not rule else ''
            hours = sum(s.duration_in_hours() for s in work)
            missing_out = any(not s.check_out for s in work)
            day = dict(
                date=date, shifts=work, off=off, hours=hours, saved=decided,
                # Payrolls made before days were stored only lock their shifts.
                locked=bool(decided) or any(s.payroll_id for s in work),
                leaves=[l for l in leaves.get(employee.user_id, []) if l.start_date <= date <= l.end_date],
                hours_label=f'{duration_label(hours)} / {FULL_DAY_HOURS} jam' if work and not missing_out else '',
                working=bool(work) and missing_out and date == today,
                missing_out=missing_out and date < today,
                notes=[s for s in work if s.note_status],
                bonus=sum(bonus.get((store, date), 0) for store in {s.store_id for s in work}),
                default=bool(work) and not off,
            )
            day['store'] = work[0].store if work else None
            days.append(day)
    return result


def open_days(days, today=None):
    """Days a new payroll may still decide: everything unsaved, except a today that is not finished."""
    today = today or timezone.localdate()
    return [d for d in days if not d['locked'] and not d['working'] and (d['date'] < today or d['shifts'])]


def stamp(employee, days):
    facts = [(d['date'], d['bonus'], [(s.pk, s.check_in, s.check_out, s.note_status) for s in d['shifts']]) for d in days]
    return hashlib.sha256(repr((employee.pk, employee.daily_salary, facts)).encode()).hexdigest()
