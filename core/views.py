from django.shortcuts import render
from core import founder_updates
from core.decorators import STAFF_ROLES, staff_required
from django.contrib.auth.forms import AuthenticationForm


class StaffAuthenticationForm(AuthenticationForm):
    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if user.role not in STAFF_ROLES:
            raise self.get_invalid_login_error()

@staff_required
def home(request):
    user_role = request.user.role
    if user_role == 'admin':
        return founder_updates.home(request)
    return render(request, 'core/home.html', {'role': user_role})

def no_permission(request):
    return render(request, 'core/no_permission.html', status=403)
