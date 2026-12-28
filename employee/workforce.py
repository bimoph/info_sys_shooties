from datetime import date, timedelta
from pytz import timezone as ZoneInfo

from collections import defaultdict

from django.contrib import messages
from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.audit import log
from core.decorators import management_required, outlet_scope, staff_required
from .forms import LeaveRequestForm
from .days import month_days, open_days, stamp
from .models import Attendance, Employee, LeaveRequest, Payroll, PayrollDay

JAKARTA = ZoneInfo("Asia/Jakarta")


def month_bounds(value):
    try:
        month = date.fromisoformat(f"{value}-01")
        if not 1900 <= month.year <= 2200:
            raise ValueError("Year out of bounds")
    except (ValueError, OverflowError):
        month = timezone.localdate(timezone=JAKARTA).replace(day=1)
    return month, (month.replace(day=28) + timedelta(days=4)).replace(day=1)


def month_redirect(month):
    return redirect(f"{reverse('payroll_list')}?month={month:%Y-%m}")


def payroll_scope(user):
    payrolls = Payroll.objects.all()
    if user.role == 'admin':
        return payrolls
    if not user.store_id:
        return payrolls.none()
    shifts = Attendance.objects.filter(payroll_id=OuterRef('pk'))
    return payrolls.filter(
        Q(Exists(shifts.filter(store_id=user.store_id))) | Q(saved_by=user),
        ~Exists(shifts.exclude(store_id=user.store_id)),
    )


def payable_employees(user, start, end):
    """Founders prepare payroll for everyone, managers for people who worked at their own outlet."""
    people = Employee.all_objects.order_by('name')
    worked = Q(pk__in=outlet_scope(Attendance.objects.filter(
        check_in__date__gte=start, check_in__date__lt=end), user).values('employee'))
    # Someone who already left is still paid for the days they worked.
    return people.filter(worked | Q(deleted_at=None) if user.role == 'admin' else worked)


def decidable(user, days):
    """A manager never decides a day worked at another outlet."""
    return [d for d in open_days(days) if user.role == 'admin' or all(s.store_id == user.store_id for s in d['shifts'])]


def month_rows(user, month, end, people, batches, calendar):
    """One row per employee for one month."""
    rows = []
    for person in people:
        mine = batches[person.pk]
        todo = decidable(user, [d for d in calendar[person.pk] if month <= d["date"] < end])
        worked = [d for d in todo if d["shifts"]]
        unpaid = [b for b in mine if not b.is_paid]
        rows.append({
            "month": month, "employee": person, "batches": mine, "todo": len(worked),
            "check": sum(d["missing_out"] or any(s.note_waiting for s in d["notes"]) for d in todo),
            "day_count": len([d for b in mine for d in b.days.all() if d.paid] or
                             {s.day for d in calendar[person.pk] if month <= d["date"] < end for s in d["shifts"] if s.payroll_id}),
            "bonus": sum(b.total_bonus or 0 for b in mine), "unknown_bonus": any(b.total_bonus is None for b in mine),
            "total": sum(b.total_paid or 0 for b in mine), "unpaid": sum(b.total_paid or 0 for b in unpaid),
            "pending_ids": [b.pk for b in unpaid], "has_both": bool(unpaid) and len(unpaid) < len(mine),
        })
    return rows


@management_required
def payroll_dashboard(request):
    """?month=2026-12 is one month. Without it, or with ?month=2026, every month of that year from January."""
    today = timezone.localdate(timezone=JAKARTA)
    picked = request.GET.get("month", "")
    oldest = Attendance.objects.order_by("check_in").values_list("check_in__year", flat=True).first() or today.year
    years = range(today.year, min(oldest, today.year) - 1, -1)
    if "-" in picked:
        single = month_bounds(picked)[0]
        months = [single]
    else:
        single = None
        year = int(picked) if picked.isascii() and picked.isdigit() and int(picked) in years else today.year
        months = [date(year, n, 1) for n in range(today.month if year == today.year else 12, 0, -1)]
    spans = [(m, month_bounds(f"{m:%Y-%m}")[1]) for m in months]
    batches = defaultdict(lambda: defaultdict(list))
    for batch in payroll_scope(request.user).filter(
            period_end__gte=spans[-1][0], period_end__lt=spans[0][1]).select_related("employee").prefetch_related("days").order_by("pk"):
        batches[batch.period_end.replace(day=1)][batch.employee_id].append(batch)
    people = {}
    for month, end in spans:
        people[month] = list(payable_employees(request.user, month, end))
        people[month] += {b.employee for mine in batches[month].values() for b in mine} - set(people[month])
    everyone = {p.pk: p for group in people.values() for p in group}
    calendar = month_days(list(everyone.values()), spans[-1][0], spans[0][1])
    rows = [row for month, end in spans for row in month_rows(request.user, month, end, people[month], batches[month], calendar)]
    return render(request, "employee/payroll_list.html", {
        "rows": rows, "month": single, "year": months[0].year, "role": request.user.role,
        "choices": [(y, [date(y, n, 1) for n in range(today.month if y == today.year else 12, 0, -1)]) for y in years],
        "total": sum(r["total"] for r in rows), "unpaid": sum(r["unpaid"] for r in rows),
    })


@management_required
@transaction.atomic
def prepare_payroll(request, employee_id):
    month, end = month_bounds(request.POST.get("month") or request.GET.get("month"))
    people = payable_employees(request.user, month, end)
    if request.method == "POST":
        people = people.select_for_update(of=("self",))
    employee = get_object_or_404(people, pk=employee_id)
    days = month_days([employee], month, end)[employee.pk]
    todo = decidable(request.user, days)
    mark = stamp(employee, todo)
    if request.method == "POST":
        picked = set(request.POST.getlist("paid"))
        if request.POST.get("stamp") != mark or not todo:
            messages.error(request, "Data absen berubah sejak halaman ini dibuka. Cek lagi sebelum menyimpan.")
            return redirect(f"{request.path}?month={month:%Y-%m}")
        payroll = Payroll.objects.create(
            employee=employee, period_start=todo[0]["date"], period_end=todo[-1]["date"],
            saved_by=request.user, saved_at=timezone.now())
        rows = []
        for day in todo:
            paid = day["date"].isoformat() in picked
            rows.append(PayrollDay(
                payroll=payroll, date=day["date"], store=day["store"], paid=paid,
                salary=employee.daily_salary if paid else 0, bonus=day["bonus"] if paid else 0))
            if paid != day["default"]:
                log(request.user, payroll, f"{day['date']:%d/%m/%Y} diubah menjadi {'dibayar' if paid else 'tidak dibayar'}")
        PayrollDay.objects.bulk_create(rows)
        payroll.total_bonus = sum(r.bonus for r in rows)
        payroll.total_paid = sum(r.salary for r in rows) + payroll.total_bonus
        payroll.save(update_fields=["total_bonus", "total_paid"])
        shifts = Attendance.objects.filter(pk__in=[s.pk for d in todo for s in d["shifts"]])
        shifts.filter(note_status=Attendance.Note.PENDING).update(
            note_status=Attendance.Note.ACCEPTED, note_reviewed_by=request.user, note_reviewed_at=timezone.now())
        shifts.update(payroll=payroll)
        log(request.user, payroll, f"Payroll disimpan. Total Rp{payroll.total_paid:,}".replace(",", "."))
        messages.success(request, "Payroll disimpan dan dikunci. Belum ada pembayaran yang dicatat.")
        return redirect("payroll_detail", pk=payroll.pk)
    return render(request, "employee/payroll_prepare.html", {
        "employee": employee, "days": todo, "month": month, "stamp": mark, "role": request.user.role,
        "locked": sum(d["locked"] for d in days), "elsewhere": len(open_days(days)) - len(todo),
        "check": sum(d["missing_out"] or any(s.note_waiting for s in d["notes"]) for d in todo),
    })


@management_required
def payroll_detail(request, pk):
    payroll = get_object_or_404(payroll_scope(request.user).select_related("employee", "saved_by", "paid_by"), pk=pk)
    return render(request, "employee/payroll_detail.html", {
        "payroll": payroll, "days": payroll.days.select_related("store"),
        "attendances": payroll.attendances.select_related("store").order_by("check_in"),
        "history": LogEntry.objects.filter(content_type=ContentType.objects.get_for_model(Payroll),
                                           object_id=str(payroll.pk)).select_related("user"),
        "role": request.user.role,
    })


def mark_paid(payrolls, user, recorded=False):
    """Record a manual transfer once per payroll. `recorded` means the expense is already in Finance."""
    from analytics.finance import record_salary
    marked = [p for p in payrolls if not p.is_paid]
    for payroll in marked:
        payroll.is_paid, payroll.paid_at, payroll.paid_by = True, timezone.now(), user
        payroll.save(update_fields=["is_paid", "paid_at", "paid_by"])
        if not recorded:
            record_salary(payroll, user)
        log(user, payroll, "Pembayaran dicatat" + (", pengeluaran sudah dicatat manual" if recorded else " dan masuk Finance"))
    return len(marked)


@management_required
@require_POST
@transaction.atomic
def pay_salary(request, pk):
    get_object_or_404(payroll_scope(request.user), pk=pk)
    mark_paid(Payroll.objects.select_for_update(of=("self",)).filter(pk=pk), request.user, bool(request.POST.get("recorded")))
    return redirect("payroll_detail", pk=pk)


@management_required
@require_POST
@transaction.atomic
def mark_employee_paid(request, employee_id):
    month, end = month_bounds(request.POST.get("month"))
    ids = {int(value) for value in request.POST.getlist("payroll_ids") if value.isascii() and value.isdigit()}
    allowed = payroll_scope(request.user).filter(
        employee_id=employee_id, period_end__gte=month, period_end__lt=end, pk__in=ids).values("pk")
    batches = list(Payroll.objects.select_for_update(of=("self",)).filter(pk__in=allowed).order_by("pk"))
    if not ids or len(batches) != len(ids):
        messages.error(request, "Rekap berubah atau tidak dapat diakses. Coba cek lagi.")
    elif mark_paid(batches, request.user, bool(request.POST.get("recorded"))):
        messages.success(request, "Pembayaran manual dicatat. Tidak ada uang yang ditransfer.")
    return month_redirect(month)


@staff_required
def leave_requests(request):
    user = request.user
    can_submit = bool(user.store_id)
    form = LeaveRequestForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and not can_submit:
        return redirect("no_permission")
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            get_user_model().objects.select_for_update().get(pk=user.pk)
            start, end = form.cleaned_data["start_date"], form.cleaned_data["end_date"]
            if LeaveRequest.objects.filter(
                requester=user, start_date__lte=end, end_date__gte=start,
                status__in=(LeaveRequest.Status.PENDING, LeaveRequest.Status.APPROVED),
            ).exists():
                form.add_error(None, "Rentang ini bertabrakan dengan pengajuan aktifmu.")
            else:
                leave = form.save(commit=False)
                leave.requester = user
                leave.store_id = user.store_id
                leave.save()
                messages.success(request, "Izin diajukan.")
                return redirect("leave_requests")
    return render(request, "employee/leave_requests.html", {
        "form": form, "can_submit": can_submit, "role": user.role,
        "requests": LeaveRequest.objects.filter(requester=user).order_by("-created_at")[:100],
    })


@management_required
def leave_dashboard(request):
    entries = outlet_scope(LeaveRequest.objects.all(), request.user).select_related("requester", "store", "reviewed_by")
    reviewed = entries.exclude(status=LeaveRequest.Status.PENDING).order_by("-reviewed_at", "-pk")
    # Web V1 keeps its old single list with a status filter.
    status = request.GET.get("status", LeaveRequest.Status.PENDING)
    old_list = entries.filter(status=status) if status in LeaveRequest.Status.values else entries
    return render(request, "employee/leave_dashboard.html", {
        "entries": old_list.order_by("-created_at")[:100], "statuses": LeaveRequest.Status.choices, "status": status,
        "waiting": entries.filter(status=LeaveRequest.Status.PENDING).order_by("start_date", "pk"),
        "history": Paginator(reviewed, 20).get_page(request.GET.get("page")), "role": request.user.role,
    })


@management_required
@require_POST
def review_leave(request, pk):
    entries = outlet_scope(LeaveRequest.objects.all(), request.user)
    leave = get_object_or_404(entries, pk=pk)
    action = request.POST.get("decision")
    if action not in LeaveRequest.Status.values:
        messages.error(request, "Keputusan izin tidak valid.")
    elif leave.requester_id == request.user.pk:
        messages.error(request, "Pengajuan sendiri harus ditinjau manajer lain atau founder.")
    elif action == LeaveRequest.Status.PENDING:
        # Undo: the request waits again. Who decided before stays in the log.
        if entries.filter(pk=pk).exclude(status=action).update(status=action, reviewed_by=None, reviewed_at=None):
            log(request.user, leave, f"Keputusan izin ({leave.get_status_display()}) dibatalkan")
            messages.success(request, "Keputusan dibatalkan. Izin kembali ke daftar menunggu.")
    elif entries.filter(pk=pk, status=LeaveRequest.Status.PENDING).update(
        status=action, reviewed_by=request.user, reviewed_at=timezone.now(),
    ):
        messages.success(request, "Keputusan izin disimpan.")
    else:
        messages.info(request, "Izin ini sudah ditinjau.")
    return redirect("leave_dashboard")
