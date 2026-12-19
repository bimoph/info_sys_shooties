from django.db import transaction
from analytics.costing import record_costs
from django.db.models import F
from django.utils import timezone

from inventory.models import Ingredient, SmoothieIngredient, StockEntry
from customers.models import Customer, Passport
from django.core.exceptions import ValidationError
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
def complete_member_checkout(checkout, *, reviewer=None, simulated=False, redeem=False, gateway=False):
    # The conditional write serializes retries before any order or stock is changed.
    claimed = MemberCheckout.objects.filter(pk=checkout.pk, order__isnull=True, verified_at__isnull=True)
    if reviewer:
        claimed = claimed.filter(payment_reference=checkout.payment_reference, payment_needs_correction=False)
    if not claimed.update(verified_at=timezone.now(), verified_by=reviewer):
        return MemberCheckout.objects.get(pk=checkout.pk).order
    checkout.refresh_from_db()
    if checkout.closed or checkout.waiting_qris:
        raise PickupExpired
    if redeem != bool(checkout.passport_id) or (redeem and (reviewer or simulated or gateway)):
        raise ValidationError('Metode pembayaran tidak sesuai.')
    customer = Customer.objects.select_for_update().get(user=checkout.member)
    method = PaymentMethod.objects.get(name__iexact='Shooties Passport' if redeem else 'QRIS', is_active=True)
    items = list(checkout.items.select_related('smoothie'))
    if redeem:
        passport = Passport.objects.select_for_update().filter(pk=checkout.passport_id, customer=customer).first()
        if not passport or not passport.can_claim:
            raise ValidationError('Hadiah Passport tidak tersedia lagi. Batalkan pesanan ini untuk memesan ulang.')
        if (checkout.tip or checkout.total_price != 20000 or len(items) != 1
                or items[0].quantity != 1 or items[0].unit_price != 20000):
            raise ValidationError('Passport hanya untuk 1 cup Rp20.000 tanpa tip.')
    order = Order.objects.create(
        customer=customer, store=checkout.store, name=customer.name[:20],
        total_price=checkout.subtotal, payment_method=method,
    )
    OrderItem.objects.bulk_create([
        OrderItem(order=order, smoothie=item.smoothie, quantity=item.quantity) for item in items
    ])
    record_costs(order)
    for item in items:
        deduct_recipe_stock(item.smoothie, item.quantity)
    if redeem:
        passport.redeem(order)
        checkout.payment_reference = f'PASSPORT-{checkout.pk}'
    else:
        customer.add_stamps(sum(item.quantity for item in items))
    checkout.order = order
    checkout.is_simulated = simulated
    if gateway:
        checkout.payment_reference = f'DOKU-{checkout.gateway_invoice}'
    elif simulated:
        checkout.payment_reference = f'DEMO-{checkout.pk}'
    checkout.save(update_fields=['order', 'is_simulated', 'payment_reference'])
    return order


def settle_gateway_payment(invoice, amount, paid_at):
    """Record a successful DOKU payment and create the POS order when it still fits the checkout.

    Safe to call repeatedly (webhook retries, status checks). Returns the checkout or None.
    """
    from . import doku
    with transaction.atomic():
        checkout = MemberCheckout.objects.select_for_update().filter(gateway_invoice=invoice).first()
        if checkout is None or not invoice:
            return None
        if not checkout.gateway_paid_at:
            checkout.gateway_paid_at = paid_at or timezone.now()
            checkout.gateway_amount = amount
            checkout.save(update_fields=['gateway_paid_at', 'gateway_amount'])
    if checkout.order_id or checkout.passport_id or amount != checkout.total_price:
        return checkout
    try:
        with transaction.atomic():
            complete_member_checkout(checkout, gateway=True, simulated=doku.is_sandbox())
    except (PickupExpired, ValidationError):
        # Paid late or after cancelling: the payment stays recorded for staff follow-up.
        pass
    checkout.refresh_from_db()
    return checkout
