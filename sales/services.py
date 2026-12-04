from django.db import transaction
from django.db.models import F
from django.utils import timezone

from inventory.models import Ingredient, SmoothieIngredient, StockEntry
from customers.models import Customer
from .models import MemberCheckout, Order, OrderItem, PaymentMethod
from .pickup import PickupExpired


def deduct_recipe_stock(smoothie, quantity):
    for recipe in SmoothieIngredient.objects.filter(smoothie=smoothie):
        deduction = quantity * recipe.amount
        Ingredient.objects.filter(pk=recipe.ingredient_id).update(
            quantity_in_stock=F('quantity_in_stock') - deduction,
        )
        StockEntry.objects.create(ingredient_id=recipe.ingredient_id, quantity=-deduction, reason='sale_deduct')


@transaction.atomic
def complete_member_checkout(checkout, *, reviewer=None, simulated=False):
    # The conditional write serializes retries before any order or stock is changed.
    claimed = MemberCheckout.objects.filter(pk=checkout.pk, order__isnull=True, verified_at__isnull=True)
    if reviewer:
        claimed = claimed.filter(payment_reference=checkout.payment_reference, payment_needs_correction=False)
    if not claimed.update(verified_at=timezone.now(), verified_by=reviewer):
        return MemberCheckout.objects.get(pk=checkout.pk).order
    checkout.refresh_from_db()
    if checkout.pickup_expired:
        raise PickupExpired
    customer = Customer.objects.select_for_update().get(user=checkout.member)
    qris = PaymentMethod.objects.get(name__iexact='QRIS', is_active=True)
    order = Order.objects.create(
        customer=customer, store=checkout.store, name=customer.name[:20],
        total_price=checkout.subtotal, payment_method=qris,
    )
    items = list(checkout.items.select_related('smoothie'))
    OrderItem.objects.bulk_create([
        OrderItem(order=order, smoothie=item.smoothie, quantity=item.quantity) for item in items
    ])
    for item in items:
        deduct_recipe_stock(item.smoothie, item.quantity)
    customer.add_stamps(sum(item.quantity for item in items))
    checkout.order = order
    checkout.is_simulated = simulated
    if simulated:
        checkout.payment_reference = f'DEMO-{checkout.pk}'
    checkout.save(update_fields=['order', 'is_simulated', 'payment_reference'])
    return order
