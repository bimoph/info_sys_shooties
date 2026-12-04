from django.shortcuts import render, redirect, get_object_or_404
from core.decorators import staff_required
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.http import JsonResponse
from django.http import HttpResponse
from customers.models import Customer  # import at the top
from django.db import transaction
import pytz
from datetime import datetime, time
from django.db.models import Q, Sum

from django.utils.dateparse import parse_date



import json
from inventory.models import SmoothieMenu, SmoothieIngredient, StockEntry, AddOn
from .forms import OrderForm
from .models import Order, OrderItem, OrderItemAddOn
from .services import deduct_recipe_stock
from analytics.costing import record_costs

from customers.utils import find_customer_by_phone, normalize_phone  # import helper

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
    if request.user.role != 'admin':
        board_orders = board_orders.filter(store=request.user.store)

    _board_prefetch = ('member_checkout', 'orderitem_set__smoothie', 'orderitem_set__addons__addon')

    pending_orders = board_orders.filter(
        is_ready=False,
        is_served=False,
    ).order_by('created_at').prefetch_related(*_board_prefetch)

    ready_orders = board_orders.filter(
        is_ready=True,
        is_served=False,
    ).order_by('ready_at').prefetch_related(*_board_prefetch)

    served_orders = board_orders.filter(
        is_served=True,
    ).order_by('served_at').prefetch_related(*_board_prefetch)
    # --- New: Aggregate pending quantities per menu ---
    pending_items_summary = (
        OrderItem.objects
        .filter(order__in=pending_orders)
        .values('smoothie__name')
        .annotate(pending_qty=Sum('quantity'))
        .order_by('-pending_qty')
    )

    return render(request, 'sales/orders.html', {
        'pending_orders': pending_orders,
        'ready_orders': ready_orders,
        'served_orders': served_orders,
        'role': request.user.role,
        'pending_items_summary' : pending_items_summary,
    })


def order_for_status_update(request, order_id):
    orders = Order.objects.all()
    if request.user.role != 'admin':
        orders = orders.filter(Q(member_checkout__isnull=True) | Q(store=request.user.store))
    return get_object_or_404(orders, id=order_id)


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
    order.served_at = None
    order.save()
    return HttpResponse(status=204)

@staff_required
def order_list(request):
    # Get filter params from GET
    start_date_str = request.GET.get('start_date')
    end_date_str = request.GET.get('end_date')

    orders = Order.objects.filter(store=request.user.store)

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
        orders.values('payment_method')
        .annotate(total_amount=Sum('total_price'))
        .order_by('payment_method')
    )

    context = {
        'orders': orders.order_by('-created_at'),
        'payment_totals': payment_totals,
        'start_date': start_date_str or '',
        'end_date': end_date_str or '',
        'role': request.user.role,
    }
    return render(request, 'sales/order_list.html', context)

@require_POST
@staff_required
def delete_order(request, order_id):
    order = get_object_or_404(Order, id=order_id)
    if hasattr(order, 'member_checkout'):
        return HttpResponse('Order member yang sudah dibayar tidak dapat dihapus dari POS.', status=409)

    with transaction.atomic():
        for item in order.orderitem_set.all():
            smoothie = item.smoothie
            qty = item.quantity
            smoothie_ingredients = SmoothieIngredient.objects.filter(smoothie=smoothie)

            for si in smoothie_ingredients:
                total_restore = qty * si.amount
                si.ingredient.quantity_in_stock += total_restore
                si.ingredient.save()

                StockEntry.objects.create(
                    ingredient=si.ingredient,
                    quantity=total_restore,
                    reason='sale_cancellation'
                )

        order.delete()

    return HttpResponse(status=204)


@staff_required
@transaction.atomic
def create_order(request):
    smoothies = SmoothieMenu.objects.filter(stores=request.user.store)
    if request.method == 'POST':
        form = OrderForm(request.POST)
        print("POST received:", request.POST)
        print("Form errors:", form.errors)
        if form.is_valid():
            print('order valid')
            order = form.save(commit=False)

            customer_id = request.POST.get('selected_customer_id', '').strip()
            new_phone = request.POST.get('new_phone', '').strip()
            new_name = form.cleaned_data.get('name', '').strip()

            # 1) If customer_id provided -> use it
            selected_customer = None
            if customer_id:
                try:
                    selected_customer = Customer.objects.get(pk=customer_id)
                except Customer.DoesNotExist:
                    selected_customer = None

            # 2) else if new_phone provided -> find existing by normalized phone; if not found create new
            elif new_phone:
                existing = find_customer_by_phone(new_phone)
                if existing:
                    selected_customer = existing
                else:
                    # create new safely
                    selected_customer = Customer.objects.create(name=new_name or new_phone, phone=new_phone)

            # 3) else -> guest (no customer)
            if selected_customer:
                order.customer = selected_customer
                order.name = selected_customer.name
            else:
                order.customer = None
                order.name = new_name or 'Guest'

            # Parse cart entries from JSON (new add-on aware cart payload)
            try:
                cart_entries = json.loads(request.POST.get('cart_json', '[]'))
            except (json.JSONDecodeError, TypeError):
                cart_entries = []

            # Total number of cups across all cart entries
            total_cups = 0
            for entry in cart_entries:
                try:
                    total_cups += int(entry.get('qty', 0))
                except (TypeError, ValueError):
                    continue

            # Guard: a Shooties Passport order may contain exactly 1 cup.
            pm_name_check = (order.payment_method.name if order.payment_method else '').strip().lower()
            if pm_name_check == 'shooties passport' and total_cups != 1:
                return render(request, 'sales/create_order.html', {
                    'form': form,
                    'smoothies': smoothies,
                    'customers': Customer.objects.all(),
                    'role': request.user.role,
                    'error': 'A Shooties Passport order must contain exactly 1 cup.',
                })

            if pm_name_check == 'shooties passport' and request.POST.get('passport_claim_uuid'):
                from customers.models import Passport
                reward = Passport.objects.select_for_update().filter(
                    customer=selected_customer, claim_uuid=request.POST['passport_claim_uuid']).first()
                if not reward or not reward.can_claim:
                    return render(request, 'sales/create_order.html', {
                        'form': form, 'smoothies': smoothies, 'customers': Customer.objects.all(),
                        'role': request.user.role, 'error': 'Hadiah Passport tidak tersedia lagi.',
                    })
            jakarta_tz = pytz.timezone("Asia/Jakarta")
            order.created_at = timezone.now().astimezone(jakarta_tz)
            order.store = request.user.store
            order.total_price = 0
            order.save()

            total_price = 0
            for entry in cart_entries:
                try:
                    smoothie_id = int(entry.get('smoothie_id', 0))
                    qty = int(entry.get('qty', 0))
                except (TypeError, ValueError):
                    continue
                if qty <= 0:
                    continue
                try:
                    smoothie = SmoothieMenu.objects.get(pk=smoothie_id, stores=request.user.store)
                except SmoothieMenu.DoesNotExist:
                    continue

                order_item = OrderItem.objects.create(order=order, smoothie=smoothie, quantity=qty)
                total_price += qty * float(smoothie.price)

                # Add-ons for this cart entry
                addon_ids = entry.get('addon_ids', [])
                for addon_id in addon_ids:
                    try:
                        addon = AddOn.objects.get(pk=int(addon_id), menus=smoothie, is_active=True)
                        OrderItemAddOn.objects.create(order_item=order_item, addon=addon)
                        total_price += qty * float(addon.price)
                    except (AddOn.DoesNotExist, TypeError, ValueError):
                        pass

                deduct_recipe_stock(smoothie, qty)

            # ── Shooties Passport handling ──────────────────────────────
            pm_name = (order.payment_method.name if order.payment_method else '')
            is_passport_payment = pm_name.strip().lower() == 'shooties passport'

            if is_passport_payment:
                # The redeemed free cup earns no stamp, but its nominal price is
                # still recorded as revenue (the free cup is booked as promotion cost).
                claim_uuid = request.POST.get('passport_claim_uuid', '').strip()
                if claim_uuid and selected_customer:
                    from customers.models import Passport
                    passport = Passport.objects.filter(
                        claim_uuid=claim_uuid,
                        customer=selected_customer,
                        free_claimed=False,
                    ).first()
                    if passport and passport.can_claim:
                        passport.redeem(order)
            elif selected_customer and total_cups > 0:
                # Paid cups (QRIS / Cash) earn one stamp each.
                selected_customer.add_stamps(total_cups)

            order.total_price = total_price
            order.save()
            record_costs(order)
            print('ok order masuk')
            return redirect('view_order')
    else:
        print('order invalidd')
        form = OrderForm()

    customers = Customer.objects.all()
    return render(request, 'sales/create_order.html', {
        'form': form,
        'smoothies': smoothies,
        'customers': customers,
        'role': request.user.role,
    })
