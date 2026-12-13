from django.shortcuts import redirect
from functools import wraps
from django.contrib.auth.decorators import login_required


STAFF_ROLES = ('admin', 'manager', 'cashier')

def role_required(allowed_roles, *, login_url='login'):
    def decorator(view_func):
        @login_required(login_url=login_url)
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            # allowed_roles can be a string or list/tuple
            roles = allowed_roles if isinstance(allowed_roles, (list, tuple)) else [allowed_roles]

            if request.user.role not in roles:
                return redirect('no_permission')  # your custom no permission URL name

            return view_func(request, *args, **kwargs)
        return _wrapped_view
    return decorator


staff_required = role_required(STAFF_ROLES)
member_required = role_required('member', login_url='member_login')
