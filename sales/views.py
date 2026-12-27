from django.shortcuts import render, redirect, get_object_or_404
from core.branches import branch_filter, in_branch, picked_branch
from core.decorators import management_required, outlet_scope, staff_required
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.http import HttpResponse
from customers.models import Customer  # import at the top
from django.db import transaction
import pytz
from datetime import timedelta
from django.db.models import Q, Sum

from django.utils.dateparse import parse_date



import json
from uuid import UUID

from core.audit import log
from customers.models import Passport
from django.utils.text import slugify
from inventory.catalog import SIGNATURES
from inventory.models import SmoothieMenu
from .forms import OrderForm
from .models import Order, OrderItem, OrderItemAddOn
from .services import CannotCancel, cancel_order, deduct_recipe_stock, record_stamps
from analytics.costing import record_costs

from customers.utils import find_customer_by_phone

@staff_required
def view_order(request):
    # Today's date in the project timezone (Asia/Jakarta).
    # Using __date with timezone.localdate() avoids the pytz LMT-offset bug that
    # datetime.replace(tzinfo=pytz_zone) introduces (it yields +07:07, not +07:00),
    # which was hiding orders created near midnight.
    today = timezone.localdate()

    # Paid member orders remain on the board until served, including after midnight.
    board_date = Q(created_at__date=today) | Q(member_checkout__isnull=False, is_served=False)
    board_orders = Order.objects.filter(board_date).select_related('payment_method')
    board_orders = in_branch(outlet_scope(board_orders, request.user), request)

    _board_prefetch = ('member_checkout', 'orderitem_set__smoothie', 'orderitem_set__addons__addon')

    pending_orders = list(board_orders.filter(
        is_ready=False,
        is_served=False,
    ).select_related('store', 'member_checkout').prefetch_related(*_board_prefetch))
    # Member orders are due 10 minutes before pickup, so the next drink to make is always on top.
    pending_orders.sort(key=lambda o: o.member_checkout.pickup_at - timedelta(minutes=10)
                        if hasattr(o, 'member_checkout') and o.member_checkout.pickup_at else o.created_at)

    ready_orders = board_orders.filter(
        is_ready=True,
        is_served=False,
    ).order_by('ready_at').prefetch_related(*_board_prefetch)

    served_orders = board_orders.filter(
        is_served=True,
    ).order_by('-served_at').prefetch_related(*_board_prefetch)
    # --- New: Aggregate pending quantities per menu ---
    pending_items_summary = (
        OrderItem.objects
        .filter(order__in=pending_orders)
        .values('smoothie__name')
        .annotate(pending_qty=Sum('quantity'))
        .order_by('-pending_qty')
    )

    store = picked_branch(request)
    closed_for = int((timezone.now() - store.online_closed_at).total_seconds()) if store and store.online_closed else None
    # One card per menu of this outlet, in a fixed order. Founder sees every outlet, so only menus that are waiting.
    waiting = {row['smoothie__name']: row['pending_qty'] for row in pending_items_summary}
    menus = SmoothieMenu.objects.filter(stores=store) if store else SmoothieMenu.objects.none()
    names = list(dict.fromkeys([*menus.order_by('pk').values_list('name', flat=True), *sorted(waiting)]))
    template = 'sales/partials/board.html' if request.GET.get('board') else 'sales/orders.html'
    return render(request, template, {
        'store': store, 'closed_for': closed_for, 'can_manage': request.user.role != 'cashier',
        'pending_orders': pending_orders,
        'ready_orders': ready_orders,
        'served_orders': served_orders,
        'role': request.user.role,
        'pending_items_summary' : pending_items_summary,
        'to_make': [(name, waiting.get(name, 0)) for name in names],
        **branch_filter(request),
    })


def order_for_status_update(request, order_id):
    return get_object_or_404(outlet_scope(Order.objects.all(), request.user), id=order_id)


@require_POST
@staff_required
def mark_ready(request, order_id):
    order = order_for_status_update(request, order_id)
    order.mark_ready()
    return HttpResponse(status=204)

@require_POST
@staff_required
def mark_served(request, order_id):
    order = order_for_status_update(request, order_id)
    order.mark_served()
    return HttpResponse(status=204)

@require_POST
@staff_required
def move_to_pending(request, order_id):
    order = order_for_status_update(request, order_id)
    order.is_ready = False
    order.is_served = False
    order.ready_at = None
    order.served_at = None
    order.save()
    return HttpResponse(status=204)

@require_POST
@staff_required
def move_to_ready(request, order_id):
    order = order_for_status_update(request, order_id)
    jakarta_tz = pytz.timezone("Asia/Jakarta")
    # now_jakarta = timezone.now().astimezone(jakarta_tz)
    order.is_ready = True
    order.is_served = False
    order.ready_at = timezone.now().astimezone(jakarta_tz)
    order.first_ready_at = order.first_ready_at or order.ready_at
    order.served_at = None
    order.save()
    return HttpResponse(status=204)

@management_required
def order_list(request):
    # Get filter params from GET
    start_date_str = request.GET.get('start_date')
    end_date_str = request.GET.get('end_date')

    orders = in_branch(Order.all_objects.select_related('store'), request)

    if start_date_str:
        start_date = parse_date(start_date_str)
        if start_date:
            orders = orders.filter(created_at__date__gte=start_date)

    if end_date_str:
        end_date = parse_date(end_date_str)
        if end_date:
            orders = orders.filter(created_at__date__lte=end_date)

    # Calculate total price by payment method in filtered orders
    payment_totals = (
        orders.filter(cancelled_at=None).values('payment_method__name')
        .annotate(total_amount=Sum('total_price'))
        .order_by('payment_method__name')
    )

    context = {
        'orders': orders.select_related('payment_method', 'cancelled_by').order_by('-created_at'),
        'payment_totals': payment_totals,
        'start_date': start_date_str or '',
        'end_date': end_date_str or '',
        'role': request.user.role,
        **branch_filter(request),
    }
    return render(request, 'sales/order_list.html', context)

@require_POST
@staff_required
def cancel(request, order_id):
    order = order_for_status_update(request, order_id)
    try:
        cancel_order(order, request.user, request.POST.get('reason', ''))
    except CannotCancel as error:
        return HttpResponse(str(error), status=409, content_type='text/plain; charset=utf-8')
    return HttpResponse(status=204)


@require_POST
@staff_required
def toggle_online(request):
    """Pause or reopen member orders for the Blendist's own outlet."""
    store = picked_branch(request)
    if not store:
        return HttpResponse('Akun ini belum terhubung ke outlet.', status=409, content_type='text/plain; charset=utf-8')
    closing = request.POST.get('state') == 'closed'
    if closing != store.online_closed:
        store.online_closed_at = timezone.now() if closing else None
        store.save(update_fields=['online_closed_at'])
        log(request.user, store, 'Pesanan online ditutup' if closing else 'Pesanan online dibuka')
    return HttpResponse(status=204)


def cart_lines(payload, store):
    """Turn the posted cart into sellable lines. Unknown menus, add-ons and quantities are left out."""
    try:
        entries = json.loads(payload or '[]')
    except (json.JSONDecodeError, TypeError):
        entries = []
    if not store:
        return []
    menus = {menu.pk: menu for menu in SmoothieMenu.objects.filter(stores=store).prefetch_related('addons')}
    lines = []
    for entry in entries if isinstance(entries, list) else []:
        try:
            menu, quantity = menus.get(int(entry.get('smoothie_id', 0))), int(entry.get('qty', 0))
            wanted = {int(pk) for pk in entry.get('addon_ids') or []}
        except (AttributeError, TypeError, ValueError):
            continue
        if menu and quantity > 0:
            lines.append((menu, quantity, [a for a in menu.addons.all() if a.is_active and a.pk in wanted]))
    return lines


@staff_required
@transaction.atomic
def create_order(request):
    store = picked_branch(request)
    smoothies = SmoothieMenu.objects.filter(stores=store)
    form = OrderForm(request.POST if request.method == 'POST' else None)

    def page(error=None):
        for menu in smoothies:
            key = slugify(menu.name)
            menu.photo = f'menu/{key}.jpg' if key in SIGNATURES else None
        return render(request, 'sales/create_order.html', {
            'form': form, 'smoothies': smoothies, 'customers': Customer.objects.all(),
            'role': request.user.role, 'error': error, 'no_branch': not store, **branch_filter(request),
        })

    if request.method != 'POST' or not form.is_valid():
        return page()
    lines = cart_lines(request.POST.get('cart_json'), store)
    cups = sum(quantity for _, quantity, _ in lines)
    if not lines:
        return page('Pilih minimal satu menu dulu.')

    order = form.save(commit=False)
    customer = None
    customer_id = request.POST.get('selected_customer_id', '').strip()
    phone = request.POST.get('new_phone', '').strip()
    name = form.cleaned_data.get('name', '').strip()
    if customer_id.isdigit():
        customer = Customer.objects.filter(pk=customer_id).first()
    elif phone:
        customer = find_customer_by_phone(phone)

    paying_with_passport = (order.payment_method.name if order.payment_method else '').strip().lower() == 'shooties passport'
    passport = None
    if paying_with_passport:
        if cups != 1:
            return page('A Shooties Passport order must contain exactly 1 cup.')
        try:
            claim = UUID(request.POST.get('passport_claim_uuid', '').strip())
        except ValueError:
            return page('Scan kode klaim Passport pelanggan dulu.')
        passport = Passport.objects.select_for_update().filter(customer=customer, claim_uuid=claim).first() if customer else None
        if not passport or not passport.can_claim:
            return page('Hadiah Passport tidak tersedia lagi.')

    if phone and not customer and not customer_id:
        if Customer.all_objects.filter(phone=phone).exists():
            return page('Nomor ini milik pelanggan yang dihapus. Minta founder memulihkannya di Manage.')
        customer = Customer.objects.create(name=name or phone, phone=phone)
    order.customer = customer
    order.name = customer.name[:20] if customer else name or 'Guest'
    order.store = store
    order.total_price = sum(quantity * (int(menu.price) + sum(int(a.price) for a in addons)) for menu, quantity, addons in lines)
    order.save()
    for menu, quantity, addons in lines:
        item = OrderItem.objects.create(order=order, smoothie=menu, quantity=quantity, unit_price=int(menu.price))
        OrderItemAddOn.objects.bulk_create([
            OrderItemAddOn(order_item=item, addon=addon, unit_price=int(addon.price)) for addon in addons])
        deduct_recipe_stock(menu, quantity, order)
    if passport:
        # The free cup earns no stamp. Its nominal price stays on the order as promotion value.
        passport.redeem(order)
    elif customer:
        record_stamps(order, customer, cups)
    record_costs(order)
    return redirect('view_order')
