from django.shortcuts import render
from core import founder_updates
from core.decorators import STAFF_ROLES, staff_required
from django.contrib.auth.forms import AuthenticationForm
from django.db.models import F, Q
from django.utils import timezone
from django.views.decorators.cache import never_cache

from employee.models import Attendance, Employee, LeaveRequest
from inventory.models import Ingredient
from sales.models import Order


class StaffAuthenticationForm(AuthenticationForm):
    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if user.role not in STAFF_ROLES:
            raise self.get_invalid_login_error()

@never_cache  # The clock starts from the time in this page.
@staff_required
def home(request):
    user_role = request.user.role
    if user_role == 'admin':
        return founder_updates.home(request)
    store, today = request.user.store, timezone.localdate()
    employee = Employee.objects.filter(user=request.user).first()
    return render(request, 'core/staff_home.html', {
        'now': timezone.now(),
        'role': user_role, 'store': store, 'today': today, 'employee': employee,
        'pending': Order.objects.filter(store=store, is_ready=False, is_served=False).filter(
            Q(created_at__date=today) | Q(member_checkout__isnull=False)).count() if store else 0,
        'low': Ingredient.objects.filter(store=store, quantity_in_stock__lte=F('low_stock_threshold')).order_by('name') if store else [],
        'leave_waiting': LeaveRequest.objects.filter(store=store, status=LeaveRequest.Status.PENDING).exclude(requester=request.user).count() if store and user_role == 'manager' else 0,
        'shift': Attendance.objects.filter(employee=employee, check_in__date=today).first() if employee else None,
    })

def no_permission(request):
    return render(request, 'core/no_permission.html', status=403)
