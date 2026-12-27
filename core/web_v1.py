"""Web V1: the old web, kept as it was, under /pos/legacy/web/.

The pages run today's views with the original templates in templates/legacy/v1/.
Do not restyle those files. A redesign belongs in templates/, which Web V1 never reads first.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps

from django.http import Http404
from django.shortcuts import redirect
from django.template.loaders import cached, filesystem
from django.urls import Resolver404, get_script_prefix, resolve, set_script_prefix
from django.utils import translation
from django.views.decorators.cache import never_cache

from core.decorators import role_required
from core import founder_tools

PREFIX = '/pos/legacy/web/'
# Anything else (payroll, Manage, login) opens in the current system.
PAGES = ('inventory/', 'customers/', 'sales/', 'employee/attendance/', 'employee/check-in/', 'employee/check-out/',
         'employee/leave/', 'analytics/')
active = ContextVar('web_v1', default=False)


class OldTemplates(filesystem.Loader):
    def get_template_sources(self, template_name):
        return super().get_template_sources(template_name) if active.get() else ()


class Loader(cached.Loader):
    """Old and new templates share names, so they are cached apart."""
    def cache_key(self, template_name, skip=None):
        return f"{'v1' if active.get() else 'now'}:{super().cache_key(template_name, skip)}"


@contextmanager
def old_web():
    before, token = get_script_prefix(), active.set(True)
    set_script_prefix(PREFIX)  # every {% url %} and redirect stays inside Web V1
    try:
        with translation.override('en-us'):  # the old web showed English dates and 20,000
            yield
    finally:
        set_script_prefix(before)
        active.reset(token)


def old_look(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        with old_web():
            return view(request, *args, **kwargs)
    return wrapped


@role_required('admin')
@never_cache
def page(request, path=''):
    if path == 'employee/payrolls/':
        return redirect('legacy_founder_payroll')
    if path not in ('', 'pos/') and not path.startswith(PAGES):
        return redirect(f'/{path}')
    with old_web():
        if path in ('', 'pos/'):
            return founder_tools.legacy_home(request)
        try:
            match = resolve(f'/{path}')
        except Resolver404 as error:
            raise Http404 from error
        return match.func(request, *match.args, **match.kwargs)
