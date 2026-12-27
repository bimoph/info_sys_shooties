from django.db import transaction
from analytics.costing import record_costs
from django.db.models import F, Q, Sum
from django.utils import timezone

from inventory.models import Ingredient, SmoothieIngredient, StockEntry
from customers.models import Customer, Passport
from django.core.exceptions import ValidationError
from .models import MemberCheckout, Order, OrderItem, PaymentMethod
from .pickup import PickupExpired


class CannotCancel(Exception):
    pass


def branch_recipe(smoothie, store):
    """A menu may hold recipes for several outlets. A sale only touches its own outlet's ingredients."""
    return SmoothieIngredient.objects.filter(
        Q(ingredient__store=store) | Q(ingredient__store=None), smoothie=smoothie, ingredient__deleted_at=None)


def deduct_recipe_stock(smoothie, quantity, order):
    for recipe in branch_recipe(smoothie, order.store):
        deduction = quantity * recipe.amount
        Ingredient.objects.filter(pk=recipe.ingredient_id).update(
            quantity_in_stock=F('quantity_in_stock') - deduction,
        )
        StockEntry.objects.create(ingredient_id=recipe.ingredient_id, quantity=-deduction, reason='sale_deduct', order=order)


def record_stamps(order, customer, cups):
    passport = customer.add_stamps(cups)
    if passport:
        Order.objects.filter(pk=order.pk).update(stamps_added=passport.added, stamp_passport=passport)
        order.stamps_added, order.stamp_passport = passport.added, passport


@transaction.atomic
def cancel_order(order, user, reason):
    """Keep the order, return its stock and stamps once, and leave it out of every report."""
    reason = reason.strip()[:200]
    if not reason:
        raise CannotCancel('Tulis alasan pembatalan dulu.')
    order = Order.objects.select_for_update().filter(pk=order.pk).first()
    if order is None:
        raise CannotCancel('Pesanan ini sudah dibatalkan.')
    if MemberCheckout.objects.filter(order=order).exists():
        raise CannotCancel('Pesanan online yang sudah dibayar tidak bisa dibatalkan.')
    if (order.is_ready or order.is_served or order.first_ready_at) and user.role not in ('admin', 'manager'):
        raise CannotCancel('Pesanan sudah Ready. Hanya manager atau founder yang bisa membatalkan.')

    taken = StockEntry.objects.filter(order=order, reason='sale_deduct').values('ingredient').annotate(total=Sum('quantity'))
    returns = {row['ingredient']: -row['total'] for row in taken}
    if not returns:  # Orders made before stock entries were linked to them.
        for item in order.orderitem_set.select_related('smoothie'):
            for recipe in branch_recipe(item.smoothie, order.store):
                returns[recipe.ingredient_id] = returns.get(recipe.ingredient_id, 0) + item.quantity * recipe.amount
    for ingredient, quantity in returns.items():
        Ingredient.all_objects.filter(pk=ingredient).update(quantity_in_stock=F('quantity_in_stock') + quantity)
        StockEntry.objects.create(ingredient_id=ingredient, quantity=quantity, reason='sale_cancellation', order=order)

    redeemed = Passport.objects.select_for_update().filter(claim_order=order).first()
    if redeemed:
        # Give the reward back, and drop the empty card that was opened after redeeming.
        redeemed.customer.passports.filter(free_claimed=False, stamps=0, claim_uuid=None).delete()
        redeemed.free_claimed, redeemed.claimed_at, redeemed.claim_order = False, None, None
        redeemed.save(update_fields=['free_claimed', 'claimed_at', 'claim_order'])
    elif order.stamps_added and order.stamp_passport_id:
        # A card that already became a free cup stays as it is.
        card = Passport.objects.select_for_update().filter(pk=order.stamp_passport_id, free_claimed=False).first()
        if card:
            card.stamps = max(0, card.stamps - order.stamps_added)
            card.save(update_fields=['stamps'])

    order.cancelled_at, order.cancelled_by, order.cancel_reason = timezone.now(), user, reason
    order.save(update_fields=['cancelled_at', 'cancelled_by', 'cancel_reason'])
    return order


@transaction.atomic
def complete_member_checkout(checkout, *, simulated=False, redeem=False, gateway=False):
    # The conditional write serializes retries before any order or stock is changed.
    claimed = MemberCheckout.objects.filter(pk=checkout.pk, order__isnull=True, verified_at__isnull=True)
    if not claimed.update(verified_at=timezone.now()):
        return MemberCheckout.objects.get(pk=checkout.pk).order
    checkout.refresh_from_db()
    if checkout.closed or checkout.waiting_qris:
        raise PickupExpired
    if redeem != bool(checkout.passport_id) or (redeem and (simulated or gateway)):
        raise ValidationError('Metode pembayaran tidak sesuai.')
    customer = Customer.all_objects.select_for_update().get(user=checkout.member)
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
        OrderItem(order=order, smoothie=item.smoothie, quantity=item.quantity, unit_price=item.unit_price) for item in items
    ])
    record_costs(order)
    for item in items:
        deduct_recipe_stock(item.smoothie, item.quantity, order)
    if redeem:
        passport.redeem(order)
        checkout.payment_reference = f'PASSPORT-{checkout.pk}'
    else:
        record_stamps(order, customer, sum(item.quantity for item in items))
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
