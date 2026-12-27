"""Attendance screens. A Blendist only ever sees and changes their own days."""
from datetime import datetime, timedelta

from django.contrib import messages
from django.db import transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from core.audit import log
from core.decorators import MANAGEMENT_ROLES, management_required, outlet_scope, staff_required
from core.models import Store
from .days import month_days
from .forms import AttendanceCheckInForm, AttendanceCheckOutForm
from .models import Attendance, Employee, LeaveRequest
from .workforce import month_bounds


def linked_employee(user):
    return Employee.objects.filter(user=user).first()


def visible_attendance(user):
    if user.role in MANAGEMENT_ROLES:
        return outlet_scope(Attendance.objects.all(), user)
    return Attendance.objects.filter(employee__user=user)


def summary_url(day):
    return f"{reverse('attendance_list')}?tab=ringkasan&month={day:%Y-%m}#d{day:%d}"


@staff_required
@never_cache
def attendance_list(request):
    if request.user.role in MANAGEMENT_ROLES:
        return redirect('payroll_list') if request.method == 'POST' else management_list(request)
    if request.method == 'POST':
        return redirect('no_permission')
    employee = linked_employee(request.user)
    today = timezone.localdate()
    tab = 'ringkasan' if request.GET.get('tab') == 'ringkasan' else 'absen'
    context = {'employee': employee, 'tab': tab, 'today': today, 'role': request.user.role}
    if employee and tab == 'absen':
        shift = Attendance.objects.filter(employee=employee, check_in__date=today).select_related('store').first()
        context.update(shift=shift, forgotten=Attendance.objects.filter(
            employee=employee, check_out=None, check_in__date__lt=today, payroll=None).order_by('-check_in')[:3])
    elif employee:
        month, end = month_bounds(request.GET.get('month'))
        days = month_days([employee], month, end)[employee.pk]
        worked = [d for d in days if d['shifts']]
        paid = [d for d in worked if d['default'] and not d['locked']]
        saved = [d['saved'] for d in days if d['saved']]
        leaves = LeaveRequest.objects.filter(requester=request.user, start_date__lt=end, end_date__gte=month)
        by_date = {d['date']: d for d in days}
        dates = [month + timedelta(days=n) for n in range((end - month).days)]
        context.update(
            month=month, previous=month - timedelta(days=1), next=end if end <= today else None,
            days=worked[::-1], leaves=leaves.order_by('start_date'),
            blanks=range(month.weekday()),
            calendar=[dict(date=x, day=by_date.get(x), leave=next(
                (l for l in leaves if l.start_date <= x <= l.end_date), None)) for x in dates],
            total_days=len(worked), hours=sum(d['hours'] for d in worked),
            bonus=sum(d['bonus'] for d in paid) + sum(s.bonus for s in saved),
            pay=sum(employee.daily_salary + d['bonus'] for d in paid) + sum(s.salary + s.bonus for s in saved),
            estimate=bool(paid) or not saved,
            waiting_off=[d for d in worked if d['off'] and not d['locked']],
        )
    return render(request, 'employee/me.html', context)


def management_list(request):
    records = outlet_scope(Attendance.objects.select_related('employee', 'store'), request.user).order_by('-check_in')
    filters = {'employee': 'employee_id', 'store': 'store_id'}
    for name, field in filters.items():
        value = request.GET.get(name, '')
        if value.isascii() and value.isdigit():
            records = records.filter(**{field: value})
    for name, lookup in (('start_date', 'check_in__date__gte'), ('end_date', 'check_in__date__lte')):
        try:
            records = records.filter(**{lookup: datetime.strptime(request.GET.get(name, ''), '%Y-%m-%d').date()})
        except ValueError:
            pass
    return render(request, 'employee/attendance_list.html', {
        'records': records[:200], 'employees': Employee.objects.order_by('name'),
        'stores': outlet_scope(Store.objects.all(), request.user, 'pk'), 'role': request.user.role,
        'today': timezone.localdate(),
    })


@staff_required
def check_in(request):
    if not request.user.store_id:
        return redirect('no_permission')
    managing = request.user.role in MANAGEMENT_ROLES
    own = linked_employee(request.user)
    form = AttendanceCheckInForm(request.POST or None, request.FILES or None)
    if managing:
        form.fields['employee'].queryset = Employee.objects.order_by('name')
        form.fields['employee'].initial = own
    else:
        if not own:
            return redirect('attendance_list')
        del form.fields['employee']
    if request.method == 'POST' and form.is_valid():
        employee = form.cleaned_data['employee'] if managing else own
        with transaction.atomic():
            # Locking the person makes two quick taps count once.
            Employee.objects.select_for_update().get(pk=employee.pk)
            if Attendance.objects.filter(employee=employee, check_in__date=timezone.localdate()).exists():
                messages.error(request, f'{employee.name} sudah absen masuk hari ini. Satu orang hanya satu shift per hari.')
            else:
                attendance = form.save(commit=False)
                attendance.employee, attendance.store = employee, request.user.store
                attendance.check_in = timezone.now()
                attendance.save()
                messages.success(request, f'Absen masuk {employee.name} tersimpan pukul {timezone.localtime():%H.%M}.')
        return redirect('attendance_list')
    return render(request, 'employee/check_in.html', {'form': form, 'managing': managing, 'role': request.user.role})


@staff_required
@transaction.atomic
def check_out(request, attendance_id):
    attendance = get_object_or_404(visible_attendance(request.user).select_for_update(of=('self',)), pk=attendance_id)
    if attendance.check_out:
        messages.error(request, f'Sudah absen pulang pukul {timezone.localtime(attendance.check_out):%H.%M}.')
        return redirect('attendance_list')
    if attendance.day != timezone.localdate():
        messages.error(request, 'Hari itu sudah lewat. Tulis notes lupa absen pulang di harinya.')
        return redirect('attendance_list')
    form = AttendanceCheckOutForm(request.POST or None, request.FILES or None, instance=attendance)
    if request.method == 'POST' and form.is_valid():
        attendance = form.save(commit=False)
        attendance.check_out = timezone.now()
        attendance.save()
        messages.success(request, f'Absen pulang tersimpan pukul {timezone.localtime():%H.%M}.')
        return redirect('attendance_list')
    return render(request, 'employee/check_out.html', {'form': form, 'attendance': attendance, 'role': request.user.role})


def time_on(day, value, after):
    """Read HH:MM on the shift's own day. None when it is not after check-in or still in the future."""
    try:
        moment = timezone.make_aware(datetime.combine(day, datetime.strptime(value, '%H:%M').time()))
    except (TypeError, ValueError):
        return None
    return moment if after < moment <= timezone.now() else None


@staff_required
@require_POST
@transaction.atomic
def forgot_check_out(request, pk):
    shift = get_object_or_404(Attendance.objects.select_for_update(of=('self',)), pk=pk, employee__user=request.user)
    reason = request.POST.get('reason', '').strip()[:300]
    out = time_on(shift.day, request.POST.get('time'), shift.check_in)
    if shift.check_out or shift.payroll_id or shift.day >= timezone.localdate():
        messages.error(request, 'Hari ini tidak bisa diberi notes lupa absen pulang.')
    elif not reason or not out:
        messages.error(request, 'Isi alasan dan jam pulang yang lebih malam dari jam masuk.')
    else:
        shift.note, shift.note_out, shift.note_at = reason, out, timezone.now()
        shift.note_status, shift.check_out = Attendance.Note.PENDING, out
        shift.save()
        log(request.user, shift, f'Lupa absen pulang. Jam pulang ditulis {request.POST["time"]}. Alasan: {reason}')
        messages.success(request, 'Notes tersimpan. Founder akan mengeceknya saat payroll.')
    return redirect(summary_url(shift.day))


@management_required
@require_POST
@transaction.atomic
def review_note(request, pk):
    shift = get_object_or_404(visible_attendance(request.user).select_for_update(of=('self',)), pk=pk)
    back = redirect(f"{reverse('prepare_payroll', args=[shift.employee_id])}?month={shift.day:%Y-%m}#d{shift.day:%d}")
    if shift.payroll_id or not shift.note_status:
        messages.error(request, 'Notes ini sudah masuk payroll tersimpan.')
        return back
    old = timezone.localtime(shift.check_out).strftime('%H:%M')
    if request.POST.get('decision') == 'accepted':
        shift.note_status, shift.check_out = Attendance.Note.ACCEPTED, shift.note_out
        text = f'Notes lupa absen pulang diterima. Jam pulang {timezone.localtime(shift.note_out):%H:%M}'
    else:
        reason = request.POST.get('reason', '').strip()[:300]
        out = time_on(shift.day, request.POST.get('time'), shift.check_in)
        if not reason or not out:
            messages.error(request, 'Untuk mencabut, isi jam pulang yang benar dan alasannya.')
            return back
        shift.note_status, shift.check_out = Attendance.Note.REVOKED, out
        text = f'Notes lupa absen pulang dicabut. Jam pulang {old} menjadi {request.POST["time"]}. Alasan: {reason}'
    shift.note_reviewed_by, shift.note_reviewed_at = request.user, timezone.now()
    shift.save()
    log(request.user, shift, text)
    messages.success(request, 'Keputusan notes tersimpan.')
    return back


@staff_required
def attendance_detail(request, pk):
    attendance = get_object_or_404(visible_attendance(request.user), pk=pk)
    return render(request, 'employee/attendance_detail.html', {'attendance': attendance, 'role': request.user.role})


@staff_required
@never_cache
def photo(request, pk, side):
    """Proof photos are personal, so they pass the same access check as the attendance itself."""
    shift = get_object_or_404(visible_attendance(request.user), pk=pk)
    image = shift.check_in_photo if side == 'in' else shift.check_out_photo
    try:
        return FileResponse(image.open('rb'))
    except (ValueError, OSError):
        raise Http404
