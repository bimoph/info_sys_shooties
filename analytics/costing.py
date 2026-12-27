import json
from decimal import Decimal, ROUND_HALF_UP
from django.db.models import OuterRef, Q, Subquery
from django.utils import timezone
from inventory.models import Ingredient, SmoothieMenu
from .models import Entry


def catalog(branch, at, menus):
    """Same recipe and price rules for live estimates and order-time snapshots."""
    prices, recipes = {}, []
    purchases = Entry.objects.filter(store=branch, category='stock', ingredient_id=OuterRef('pk'),
        purchased_qty__gt=0, date__lte=timezone.localdate(at), created_at__lte=at).filter(
        Q(voided_at__isnull=True) | Q(voided_at__gt=at)).order_by('-date','-created_at','-pk')
    ingredients = list(Ingredient.objects.filter(Q(store=branch)|Q(store=None)).annotate(
        latest=Subquery(purchases.values('pk')[:1])).order_by('name'))
    latest = Entry.objects.defer('receipt').in_bulk([i.latest for i in ingredients if i.latest])
    for i in ingredients:
        e = latest.get(i.latest)
        rate = Decimal(e.amount)/e.purchased_qty if e and e.purchased_unit == i.unit else None
        prices[i.pk] = dict(ingredient=i,entry=e,rate=rate)
        if rate is not None and i.unit.strip().lower() in ('gram','g','gr'):
            prices[i.pk].update(kg=e.purchased_qty/1000,per_kg=rate*1000)
    for menu in menus.prefetch_related('smoothieingredient_set__ingredient'):
        lines = []
        for part in menu.smoothieingredient_set.all():
            if not part.amount or part.ingredient.deleted_at or part.ingredient.store_id not in (None, branch.pk if branch else None):
                continue
            rate = prices.get(part.ingredient_id,{}).get('rate')
            qty = Decimal(str(part.amount))
            cost = rate*qty if rate is not None and qty > 0 else None
            lines.append(dict(ingredient=part.ingredient,qty=qty,rate=rate,cost=cost))
        complete = lines and all(line['cost'] is not None for line in lines)
        total = sum(line['cost'] for line in lines) if complete else None
        margin = (menu.price-total)*100/menu.price if complete and menu.price > 0 else None
        recipes.append(dict(menu=menu,lines=lines,total=total,margin=margin))
    return prices, recipes


def record_costs(order):
    """Called inside the sale transaction. Never recalculate a recorded item."""
    items = list(order.orderitem_set.filter(cost_snapshot__isnull=True))
    menus = SmoothieMenu.all_objects.filter(pk__in={i.smoothie_id for i in items})
    prices, recipes = catalog(order.store, order.created_at, menus)
    by_menu = {r['menu'].pk:r for r in recipes}
    for item in items:
        recipe = by_menu[item.smoothie_id]
        details = []
        for line in recipe['lines']:
            ingredient = line['ingredient']
            purchase = prices.get(ingredient.pk,{}).get('entry')
            details.append(dict(name=ingredient.name, unit=ingredient.unit, qty=str(line['qty']),
                rate=str(line['rate']) if line['rate'] is not None else None,
                date=purchase.date.isoformat() if purchase else None,
                entry=str(purchase.pk) if purchase else None))
        item.cost_snapshot = json.dumps(details, ensure_ascii=False)
        if recipe['total'] is not None:
            item.unit_cost = int(recipe['total'].quantize(Decimal(1),rounding=ROUND_HALF_UP))
    order.orderitem_set.bulk_update(items,['unit_cost','cost_snapshot'])
