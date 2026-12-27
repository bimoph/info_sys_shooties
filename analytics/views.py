# analytics/views.py
from collections import defaultdict
import json
from datetime import datetime, date, time, timedelta
import pytz

from django.shortcuts import redirect, render
from django.db.models import Sum, F, DecimalField
from core.models import Store
from sales.models import Order, OrderItem, OrderItemAddOn
from inventory.models import SmoothieMenu, Ingredient, StockEntry
from core.web_v1 import active as web_v1_active
from core.decorators import role_required, outlet_scope
from django.contrib.auth.decorators import login_required


@login_required
@role_required(['admin', 'manager'])
def analytics_dashboard(request):
    if not web_v1_active.get():
        if request.resolver_match.url_name == 'legacy_analytics':
            from .sales_report import sales
            return sales(request)
        if request.user.role != 'admin':  # profit is for founders
            return redirect('legacy_analytics')
        from .founder import dashboard
        return dashboard(request)
    # Everything below is the Sales Analytics page of Web V1.
    jakarta = pytz.timezone("Asia/Jakarta")

    # --- Filters from request ---
    start_date = request.GET.get('start_date')  # YYYY-MM-DD or None
    end_date = request.GET.get('end_date')
    menu_ids = request.GET.getlist('menu')  # list of ids as strings
    time_division = request.GET.get('time_division')  # morning/lunch/after_lunch/afternoon
    store_id = request.GET.get('store')  # store id or None


    # --- Base queryset filtered by date & menu (DB-level) ---
    orders_qs = outlet_scope(Order.objects.all(), request.user)

    if store_id:                     # if user selects a store
        orders_qs = orders_qs.filter(store_id=store_id)

    if start_date:
        orders_qs = orders_qs.filter(created_at__date__gte=start_date)
    if end_date:
        orders_qs = orders_qs.filter(created_at__date__lte=end_date)
    if menu_ids:
        orders_qs = orders_qs.filter(list_menu__id__in=menu_ids).distinct()

    # Evaluate queryset into list so we can do timezone-aware time filtering in Python
    orders_list = list(orders_qs)

    # --- Time division filter (apply in Python using Jakarta local time) ---
    if time_division:
        time_ranges = {
            'morning': (time(9, 0), time(11, 0)),
            'lunch': (time(11, 0), time(13, 0)),
            'after_lunch': (time(13, 0), time(15, 0)),
            'afternoon': (time(15, 0), time(18, 0)),
        }
        if time_division in time_ranges:
            start_t, end_t = time_ranges[time_division]
            filtered = []
            for o in orders_list:
                # created_at may be timezone-aware; astimezone handles naive vs aware safely
                local_dt = o.created_at.astimezone(jakarta)
                if start_t <= local_dt.time() < end_t:
                    filtered.append(o)
            orders_list = filtered

    order_ids = [o.id for o in orders_list]

    # --- Fetch related order items for these orders ---
    order_items_qs = OrderItem.objects.filter(order_id__in=order_ids).select_related('order', 'smoothie')

    # --- Daily sales (Rp) and daily cups (grouped by Jakarta local date) ---
    sales_by_date = defaultdict(int)
    cups_by_date = defaultdict(int)

    for o in orders_list:
        local_date = o.created_at.astimezone(jakarta).date()
        sales_by_date[local_date] += o.total_price

    for item in order_items_qs:
        local_date = item.order.created_at.astimezone(jakarta).date()
        cups_by_date[local_date] += item.quantity

    # union of dates, sorted
    all_dates = sorted(set(list(sales_by_date.keys()) + list(cups_by_date.keys())))
    sales_labels = [d.strftime('%Y-%m-%d') for d in all_dates]
    sales_data_rp = [sales_by_date.get(d, 0) for d in all_dates]
    cups_data = [cups_by_date.get(d, 0) for d in all_dates]

    # --- Menu sales percentage (pie) ---
    menu_agg = (
        order_items_qs
        .values('smoothie__name')
        .annotate(total=Sum('quantity'))
        .order_by('-total')
    )
    menu_labels = [m['smoothie__name'] for m in menu_agg]
    menu_cups = [m['total'] for m in menu_agg]

    # --- Payment method breakdown (sum of total_price per method) ---
    payment_agg = (
        Order.objects
        .filter(id__in=order_ids)
        .values('payment_method__name')
        .annotate(total=Sum('total_price'))
    )
    payment_labels = [p['payment_method__name'] for p in payment_agg]
    payment_totals = [p['total'] for p in payment_agg]

    # --- Cups sold by time division (use Jakarta local times) ---
    divisions = {
        'Morning (09-11)': (time(9, 0), time(11, 0)),
        'Lunch (11-13)': (time(11, 0), time(13, 0)),
        'After Lunch (13-15)': (time(13, 0), time(15, 0)),
        'Afternoon (15-18)': (time(15, 0), time(18, 0)),
    }
    division_labels = list(divisions.keys())
    division_cups = []
    for start_t, end_t in divisions.values():
        count = 0
        for item in order_items_qs:
            local_time = item.order.created_at.astimezone(jakarta).time()
            if start_t <= local_time < end_t:
                count += item.quantity
        division_cups.append(count)

    # --- Average daily sales and cups ---
    num_days = len(all_dates) if all_dates else 1  # avoid division by zero
    average_daily_sales = sum(sales_data_rp) / num_days
    total_sales =  sum(sales_data_rp)
    average_daily_cups = sum(cups_data) / num_days
    total_cups = sum(cups_data)
    
    # --- Menu ranking with percentage contribution ---
    menu_total_cups = sum([m['total'] for m in menu_agg]) or 1  # avoid zero division
    menu_ranking = []
    for i, m in enumerate(menu_agg, start=1):
        pct = (m['total'] / menu_total_cups) * 100
        menu_ranking.append({
            'rank': i,
            'name': m['smoothie__name'],
            'quantity': m['total'],
            'percentage': round(pct, 1)  # one decimal place
        })

    # --- Payment ranking with percentage contribution ---
    payment_total_tx = sum([p['total'] for p in payment_agg]) or 1
    payment_ranking = []
    for i, p in enumerate(payment_agg, start=1):
        pct = (p['total'] / payment_total_tx) * 100
        payment_ranking.append({
            'rank': i,
            'name': p['payment_method__name'],
            'total': p['total'],
            'percentage': round(pct, 1)
        })


    # --- Add-on ranking (units sold & revenue) ---
    addon_agg = (
        OrderItemAddOn.objects
        .filter(order_item__order_id__in=order_ids)
        .values('addon__name')
        .annotate(
            units=Sum('order_item__quantity'),
            revenue=Sum(
                F('order_item__quantity') * F('unit_price'),
                output_field=DecimalField(max_digits=12, decimal_places=2),
            ),
        )
        .order_by('-units')
    )
    addon_total_units = sum((a['units'] or 0) for a in addon_agg) or 1
    addon_ranking = []
    for i, a in enumerate(addon_agg, start=1):
        units = a['units'] or 0
        pct = (units / addon_total_units) * 100
        addon_ranking.append({
            'rank': i,
            'name': a['addon__name'],
            'units': units,
            'revenue': a['revenue'] or 0,
            'percentage': round(pct, 1),
        })
    total_addon_revenue = sum(a['revenue'] for a in addon_ranking)

    # --- JSON-encode lists for Chart.js usage in template ---
    ctx = {
        'menus': outlet_scope(SmoothieMenu.objects.all(), request.user, 'stores__pk'),
        'selected_menus': menu_ids,
        'sales_labels': json.dumps(sales_labels),
        'sales_data_rp': json.dumps(sales_data_rp),
        'cups_data': json.dumps(cups_data),
        'menu_labels': json.dumps(menu_labels),
        'menu_cups': json.dumps(menu_cups),
        'payment_labels': json.dumps(payment_labels),
        'payment_totals': json.dumps(payment_totals),
        'division_labels': json.dumps(division_labels),
        'division_cups': json.dumps(division_cups),
        'time_division_selected': time_division or "",
        'start_date': start_date or "",
        'end_date': end_date or "",
        'stores': outlet_scope(Store.objects.all(), request.user, 'pk'),
        'average_daily_sales': average_daily_sales,
        'average_daily_cups': average_daily_cups,
        'total_sales' : total_sales,
        'total_cups' : total_cups,
        'menu_ranking': menu_ranking,
        'payment_ranking': payment_ranking,
        'addon_ranking': addon_ranking,
        'total_addon_revenue': total_addon_revenue,
    }
    return render(request, 'analytics/dashboard.html', ctx)








## Operations dashboard:
JKT = pytz.timezone("Asia/Jakarta")


def duration_label(minutes):
    """4.2 min, 3.5 hours or 2.1 days, whichever reads best."""
    if minutes < 60:
        return f'{minutes:.1f} min' if minutes else ''
    if minutes < 1440:
        return f'{minutes / 60:.1f} hours'
    return f'{minutes / 1440:.1f} days'


def parse_date_param(s):
    """Return date object or None."""
    if not s:
        return None
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except Exception:
        return None

@login_required
@role_required(['admin', 'manager'])
def operations_dashboard(request):
    """
    Operations dashboard:
    - Filters for orders: start_date, end_date, menu (list), time_division
    - Independent stock snapshot date: stock_date (used only for stock cards, snapshot at 23:00 Jakarta)
    """

    # --- Parse filter inputs ---
    start_date = parse_date_param(request.GET.get('start_date'))
    end_date = parse_date_param(request.GET.get('end_date'))
    menu_ids = request.GET.getlist('menu')               # list of strings
    time_division = request.GET.get('time_division')    # morning/lunch/after_lunch/afternoon
    store_id = request.GET.get('store')  # store id or None

    # Stock snapshot date (independent)
    stock_date = parse_date_param(request.GET.get('stock_date'))
    if stock_date is None:
        stock_date = datetime.now(JKT).date()

    # --- Build base orders queryset based on DB filters (date & menu) ---
     # --- Base queryset filtered by date & menu (DB-level) ---
    orders_qs = outlet_scope(Order.objects.all(), request.user)

    if store_id:                     # if user selects a store
        orders_qs = orders_qs.filter(store_id=store_id)
    if start_date:
        orders_qs = orders_qs.filter(created_at__date__gte=start_date)
    if end_date:
        orders_qs = orders_qs.filter(created_at__date__lte=end_date)
    if menu_ids:
        orders_qs = orders_qs.filter(list_menu__id__in=menu_ids).distinct()

    # evaluate to list for accurate Jakarta-local time filtering
    orders_list = list(orders_qs.select_related('customer'))

    # --- Apply time division filter in Python using Jakarta local time ---
    if time_division:
        time_ranges = {
            'morning': (time(9, 0), time(11, 0)),
            'lunch': (time(11, 0), time(13, 0)),
            'after_lunch': (time(13, 0), time(15, 0)),
            'afternoon': (time(15, 0), time(18, 0)),
        }
        if time_division in time_ranges:
            start_t, end_t = time_ranges[time_division]
            filtered = []
            for o in orders_list:
                try:
                    local_dt = o.created_at.astimezone(JKT)
                except Exception:
                    # fallback: assume naive created_at is already Jakarta local
                    local_dt = JKT.localize(o.created_at) if o.created_at.tzinfo is None else o.created_at
                if start_t <= local_dt.time() < end_t:
                    filtered.append(o)
            orders_list = filtered

    order_ids = [o.id for o in orders_list]

    # --- KPI calculations (Jakarta local times) ---
    ready_durations = []           # seconds: ready_at - created_at
    served_from_ready = []         # seconds: served_at - ready_at
    served_from_created = []       # seconds: served_at - created_at

    for o in orders_list:
        try:
            created_local = o.created_at.astimezone(JKT)
        except Exception:
            created_local = JKT.localize(o.created_at) if o.created_at.tzinfo is None else o.created_at

        if o.ready_at:
            try:
                ready_local = o.ready_at.astimezone(JKT)
            except Exception:
                ready_local = JKT.localize(o.ready_at) if o.ready_at.tzinfo is None else o.ready_at
            ready_durations.append((ready_local - created_local).total_seconds())

        if o.ready_at and o.served_at:
            try:
                ready_local = o.ready_at.astimezone(JKT)
                served_local = o.served_at.astimezone(JKT)
            except Exception:
                ready_local = JKT.localize(o.ready_at) if o.ready_at.tzinfo is None else o.ready_at
                served_local = JKT.localize(o.served_at) if o.served_at.tzinfo is None else o.served_at
            served_from_ready.append((served_local - ready_local).total_seconds())

        if o.served_at:
            try:
                served_local = o.served_at.astimezone(JKT)
            except Exception:
                served_local = JKT.localize(o.served_at) if o.served_at.tzinfo is None else o.served_at
            served_from_created.append((served_local - created_local).total_seconds())

    def avg_seconds(lst):
        return (sum(lst) / len(lst)) if lst else 0

    avg_ready_sec = avg_seconds(ready_durations)
    avg_served_from_ready_sec = avg_seconds(served_from_ready)
    avg_served_from_created_sec = avg_seconds(served_from_created)

    def sec_to_minutes_display(sec):
        if not sec:
            return "—"
        return f"{(sec / 60.0):.2f} min"

    avg_ready_display = sec_to_minutes_display(avg_ready_sec)
    avg_served_from_ready_display = sec_to_minutes_display(avg_served_from_ready_sec)
    avg_served_from_created_display = sec_to_minutes_display(avg_served_from_created_sec)

    # numeric values in minutes for chart
    duration_chart_labels = ["Ready from Created", "Served from Ready", "Served from Created"]
    duration_chart_values = [
        round(avg_ready_sec / 60.0, 2),
        round(avg_served_from_ready_sec / 60.0, 2),
        round(avg_served_from_created_sec / 60.0, 2),
    ]

    # --- Stock snapshot at stock_date 23:00 Jakarta (independent of order filters) ---
    # compute snapshot datetime in Jakarta tz
    snapshot_dt_naive = datetime.combine(stock_date, time(23, 0))
    # make timezone-aware in JKT
    try:
        snapshot_dt = JKT.localize(snapshot_dt_naive)
    except Exception:
        snapshot_dt = snapshot_dt_naive.replace(tzinfo=JKT)

    # We'll compute stock at snapshot by taking current ingredient.quantity_in_stock
    # and subtract net of entries that occurred AFTER snapshot (i.e., future changes).
    # This assumes StockEntry.quantity is always positive and reason determines sign.
    add_reasons = {'manual_add', 'sale_cancellation'}
    deduct_reasons = {'manual_deduct', 'sale_deduct'}

    ingredient_cards = []
    # Web V1 keeps showing the account's own outlet. The new page follows the chosen branch.
    if web_v1_active.get():
        stock = Ingredient.objects.filter(store=request.user.store)
    else:
        stock = outlet_scope(Ingredient.objects.select_related('store'), request.user)
        if store_id:
            stock = stock.filter(store_id=store_id)
    for ing in stock.order_by('name'):
        future_entries = StockEntry.objects.filter(ingredient=ing, timestamp__gt=snapshot_dt)
        future_net = 0.0
        for e in future_entries:
            q = e.quantity or 0.0
            if e.reason in add_reasons:
                future_net += q
            elif e.reason in deduct_reasons:
                future_net -= q
            else:
                future_net += q  # default: treat as addition if unknown

        # current stock minus future net changes gives stock at snapshot
        stock_at_snapshot = ing.quantity_in_stock - future_net
        ingredient_cards.append({
            'id': ing.id,
            'name': ing.name,
            'unit': ing.unit,
            'store': ing.store,
            'stock_at_snapshot': round(stock_at_snapshot, 3),
        })

    longest = max(duration_chart_values) or 1
    # --- Context for template ---
    context = {
        'durations': [(label, duration_label(value), round(100 * value / longest)) for label, value in zip(
            ('Order to served', 'Order to ready', 'Ready to served'),
            (duration_chart_values[2], duration_chart_values[0], duration_chart_values[1]))],
        'order_count': len(orders_list),
        'store_selected': store_id or '',
        'times': [('morning', 'Morning (09–11)'), ('lunch', 'Lunch (11–13)'),
                  ('after_lunch', 'After lunch (13–15)'), ('afternoon', 'Afternoon (15–18)')],
        'stores': outlet_scope(Store.objects.all(), request.user, 'pk'),
        'menus': outlet_scope(SmoothieMenu.objects.all(), request.user, 'stores__pk'),
        'selected_menus': menu_ids,
        'start_date': start_date.isoformat() if start_date else "",
        'end_date': end_date.isoformat() if end_date else "",
        'time_division_selected': time_division or "",
        'stock_date': stock_date.isoformat(),
        # KPI displays
        'avg_ready_display': avg_ready_display,
        'avg_served_from_ready_display': avg_served_from_ready_display,
        'avg_served_from_created_display': avg_served_from_created_display,
        # chart data (JSON-encoded)
        'duration_chart_labels': json.dumps(duration_chart_labels),
        'duration_chart_values': json.dumps(duration_chart_values),
        # stock cards
        'ingredient_cards': ingredient_cards,
    }

    return render(request, 'analytics/operations_dashboard.html', context)
