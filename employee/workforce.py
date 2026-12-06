from datetime import date, timedelta
from pytz import timezone as ZoneInfo

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.decorators import MANAGEMENT_ROLES, management_required, outlet_scope, staff_required
from .forms import LeaveRequestForm
from .models import Attendance, LeaveRequest, Payroll

JAKARTA = ZoneInfo("Asia/Jakarta")


def work_day(shift):
    return timezone.localtime(shift.check_in, JAKARTA).date()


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


def outstanding(user, start, end):
    return outlet_scope(Attendance.objects.filter(
        payroll__isnull=True, check_out__isnull=False,
        check_in__date__gte=start, check_in__date__lt=end,
    ), user)


@management_required
def payroll_dashboard(request):
    from .views import payroll_scope

    month, next_month = month_bounds(request.GET.get("month"))
    batches = payroll_scope(request.user).filter(
        period_end__gte=month, period_end__lt=next_month,
    ).select_related("employee").prefetch_related("attendances").order_by("pk")
    rows = {}
    def row(employee):
        return rows.setdefault(employee.pk, {
            "employee": employee, "batches": [], "unbatched": 0, "days": set(), "missing_days": False,
            "total": 0, "bonus": 0, "unknown_bonus": False, "unpaid": 0, "pending_ids": [],
        })

    for batch in batches:
        entry = row(batch.employee)
        entry["batches"].append(batch)
        shifts = list(batch.attendances.all())
        entry["days"].update(work_day(shift) for shift in shifts)
        entry["missing_days"] |= not shifts
        entry["total"] += batch.total_paid or 0
        entry["bonus"] += batch.total_bonus or 0
        entry["unknown_bonus"] |= batch.total_bonus is None
        if not batch.is_paid:
            entry["unpaid"] += batch.total_paid or 0
            entry["pending_ids"].append(batch.pk)

    for shift in outstanding(request.user, month, next_month).select_related("employee"):
        entry = row(shift.employee)
        entry["unbatched"] += 1

    for entry in rows.values():
        entry["day_count"] = len(entry["days"])
        entry["has_both"] = bool(entry["pending_ids"]) and any(batch.is_paid for batch in entry["batches"])

    return render(request, "employee/payroll_list.html", {
        "rows": sorted(rows.values(), key=lambda entry: (entry["employee"].name.casefold(), entry["employee"].pk)),
        "month": month, "role": request.user.role,
    })


def create_payroll_for_shifts(shifts):
    days = [work_day(shift) for shift in shifts]
    earnings = [shift.salary_breakdown() for shift in shifts]
    payroll = Payroll.objects.create(
        employee=shifts[0].employee, period_start=min(days), period_end=max(days),
        total_paid=sum(base + bonus for base, bonus in earnings),
        total_bonus=sum(bonus for base, bonus in earnings),
    )
    Attendance.objects.filter(pk__in=[shift.pk for shift in shifts]).update(payroll=payroll)
    return payroll


@management_required
@require_POST
@transaction.atomic
def prepare_payroll(request, employee_id):
    month, next_month = month_bounds(request.POST.get("month"))
    shifts = list(outstanding(request.user, month, next_month).filter(
        employee_id=employee_id,
    ).select_for_update().order_by("pk"))
    if shifts:
        create_payroll_for_shifts(shifts)
        messages.success(request, "Rekap gaji disiapkan. Belum ada pembayaran yang dicatat.")
    else:
        messages.info(request, "Tidak ada shift selesai yang belum masuk rekap.")
    return month_redirect(month)


@management_required
@require_POST
@transaction.atomic
def mark_employee_paid(request, employee_id):
    from .views import payroll_scope

    month, next_month = month_bounds(request.POST.get("month"))
    ids = set()
    try:
        ids = {int(value) for value in request.POST.getlist("payroll_ids")}
    except ValueError:
        pass
    payables = payroll_scope(request.user).filter(
        employee_id=employee_id, period_end__gte=month, period_end__lt=next_month,
        pk__in=ids,
    ).select_for_update().order_by("pk")
    batches = list(payables)
    if not ids or len(batches) != len(ids):
        messages.error(request, "Rekap berubah atau tidak dapat diakses. Coba cek lagi.")
    else:
        marked = Payroll.objects.filter(pk__in=ids, is_paid=False).update(is_paid=True, paid_at=timezone.now())
        if marked:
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
    entries = outlet_scope(LeaveRequest.objects.all(), request.user)
    status = request.GET.get("status", LeaveRequest.Status.PENDING)
    if status in LeaveRequest.Status.values:
        entries = entries.filter(status=status)
    return render(request, "employee/leave_dashboard.html", {
        "entries": entries.select_related("requester", "store", "reviewed_by").order_by("-created_at")[:100],
        "statuses": LeaveRequest.Status.choices, "status": status, "role": request.user.role,
    })


@management_required
@require_POST
def review_leave(request, pk):
    entries = outlet_scope(LeaveRequest.objects.all(), request.user)
    leave = get_object_or_404(entries, pk=pk)
    action = request.POST.get("decision")
    if action not in (LeaveRequest.Status.APPROVED, LeaveRequest.Status.REJECTED):
        messages.error(request, "Keputusan izin tidak valid.")
    elif leave.requester_id == request.user.pk:
        messages.error(request, "Pengajuan sendiri harus ditinjau manajer lain atau founder.")
    elif entries.filter(pk=pk, status=LeaveRequest.Status.PENDING).update(
        status=action, reviewed_by=request.user, reviewed_at=timezone.now(),
    ):
        messages.success(request, "Keputusan izin disimpan.")
    else:
        messages.info(request, "Izin ini sudah ditinjau.")
    return redirect("leave_dashboard")
