"""Which branch a page shows. Founder holds every branch, everyone else works in their own."""
from core.models import Store
from core.web_v1 import active as web_v1


def holds_all(user):
    """Web V1 keeps showing the account's own outlet, as it always did."""
    return user.role == 'admin' and not web_v1.get()


def picked_branch(request):
    """The branch chosen in the filter, or None while founder looks at all of them."""
    if not holds_all(request.user):
        return request.user.store
    pk = request.GET.get('branch', '')
    return Store.objects.filter(pk=pk).first() if pk.isdigit() else None


def in_branch(queryset, request, field='store'):
    branch = picked_branch(request)
    if branch is None and holds_all(request.user):
        return queryset
    return queryset.filter(**{field: branch})


def branch_filter(request):
    """Context for templates/branch_filter.html."""
    founder = holds_all(request.user)
    return {'branch': picked_branch(request) if founder else None, 'branches': Store.objects.order_by('name') if founder else []}
