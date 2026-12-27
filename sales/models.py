import uuid
import json
from decimal import Decimal

from django.conf import settings
from django.db import models
from inventory.models import SmoothieMenu
from django.utils import timezone
from customers.models import Customer
from core.models import Store
from core.softdelete import SoftDeleteModel


class PaymentMethod(SoftDeleteModel):
    name = models.CharField(max_length=50, unique=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.name

class ActiveOrderManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(cancelled_at__isnull=True)


class Order(models.Model):
    # Cancelled orders are kept, but never count as sales, cups, bonus or HPP.
    objects = ActiveOrderManager()
    all_objects = models.Manager()

    # PAYMENT_METHOD_CHOICES = [
    #     ('cash', 'Cash'),
    #     ('qris', 'QRIS'),
    #     # Add more if needed
    # ]
    store = models.ForeignKey(Store, on_delete=models.PROTECT, related_name='orders', null=True, blank=True)

    name = models.CharField(max_length=20)
    customer = models.ForeignKey(Customer, on_delete=models.SET_NULL, null=True, blank=True)

    total_price = models.IntegerField()
    # payment_method = models.CharField(max_length=10, choices=PAYMENT_METHOD_CHOICES, default='qris')
    payment_method = models.ForeignKey(
        PaymentMethod, 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=False     ,
    )
    is_ready = models.BooleanField(default=False)
    is_served = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)
    ready_at = models.DateTimeField(null=True, blank=True)
    served_at = models.DateTimeField(null=True, blank=True)

    list_menu = models.ManyToManyField(SmoothieMenu, through='OrderItem')

    # Kept even when an order moves back to pending: from then on only management may cancel.
    first_ready_at = models.DateTimeField(null=True, blank=True, editable=False)
    cancelled_at = models.DateTimeField(null=True, blank=True, editable=False)
    cancelled_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, editable=False,
                                     on_delete=models.PROTECT, related_name='+')
    cancel_reason = models.CharField(max_length=200, blank=True, editable=False)
    # Stamps this order really added, and to which passport. Empty on orders made before this existed.
    stamps_added = models.PositiveIntegerField(null=True, editable=False)
    stamp_passport = models.ForeignKey('customers.Passport', null=True, blank=True, editable=False,
                                       on_delete=models.SET_NULL, related_name='+')

    @property
    def gross_profit(self):
        items = list(self.orderitem_set.all())
        if not items or any(i.unit_cost is None for i in items):
            return None
        gift = (self.payment_method and self.payment_method.name.strip().lower() == 'shooties passport'
                or getattr(getattr(self, 'member_checkout', None), 'passport_id', None))
        return (0 if gift else self.total_price) - sum(i.unit_cost*i.quantity for i in items)

    def mark_ready(self):
        self.is_ready = True
        self.ready_at = timezone.now()
        self.first_ready_at = self.first_ready_at or self.ready_at
        self.save()

    def mark_served(self):
        self.is_served = True
        self.served_at = timezone.now()
        self.first_ready_at = self.first_ready_at or self.served_at
        self.save()

class OrderItem(models.Model):
    @property
    def cost_details(self):
        for line in json.loads(self.cost_snapshot or '[]'):
            if line['rate'] is not None:
                line['rate'] = Decimal(line['rate'])
            yield line

    unit_cost = models.PositiveBigIntegerField(null=True, editable=False)
    cost_snapshot = models.TextField(null=True, editable=False)
    order = models.ForeignKey(Order, on_delete=models.CASCADE)
    smoothie = models.ForeignKey(SmoothieMenu, on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField(default=1)
    # Selling price when ordered. Empty on orders made before it was recorded.
    unit_price = models.PositiveIntegerField(null=True, editable=False)


class OrderItemAddOn(models.Model):
    order_item = models.ForeignKey(OrderItem, on_delete=models.CASCADE, related_name='addons')
    addon = models.ForeignKey('inventory.AddOn', on_delete=models.PROTECT)
    unit_price = models.PositiveIntegerField(null=True, editable=False)
    # True when the price was unknown and filled with the price at migration time.
    price_estimated = models.BooleanField(default=False, editable=False)

    def __str__(self):
        return f"{self.addon.name} for {self.order_item}"


class MemberCheckout(models.Model):
    waiting_qris = models.BooleanField(default=False)
    passport = models.ForeignKey('customers.Passport', null=True, blank=True, on_delete=models.PROTECT)
    payment_deadline = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)

    # DOKU Checkout. The only way members pay with QRIS.
    gateway_invoice = models.CharField(max_length=64, blank=True, db_index=True)
    gateway_url = models.URLField(max_length=500, blank=True)
    gateway_paid_at = models.DateTimeField(null=True, blank=True)
    gateway_amount = models.PositiveIntegerField(null=True, blank=True)
    gateway_resolved_at = models.DateTimeField(null=True, blank=True)

    @property
    def awaiting_review(self):
        """Old checkouts from before DOKU that sent a manual reference. No new ones are made."""
        return bool(self.payment_reference and not self.payment_needs_correction and not self.order_id)

    @property
    def paid_in_time(self):
        return bool(self.gateway_paid_at and (not self.payment_deadline or self.gateway_paid_at <= self.payment_deadline))

    @property
    def gateway_followup(self):
        """Paid through DOKU, but no order could be created (late, cancelled or wrong amount)."""
        return bool(self.gateway_paid_at and not self.order_id)

    @property
    def payment_expired(self):
        return bool(not self.order_id and not self.awaiting_review and not self.paid_in_time
                    and self.payment_deadline and timezone.now() >= self.payment_deadline)

    @property
    def closed(self):
        return bool(self.cancelled_at or self.payment_expired or self.pickup_expired)

    @property
    def amount_due(self):
        return 0 if self.passport_id else self.total_price

    pickup_at = models.DateTimeField(null=True, blank=True)
    tip = models.PositiveIntegerField(default=0)

    @property
    def subtotal(self):
        return self.total_price - self.tip

    @property
    def pickup_expired(self):
        from .pickup import now
        return bool(not self.order_id and self.pickup_at and now() > self.pickup_at)

    @property
    def member_status(self):
        if self.order_id:
            if self.order.is_served:
                return 'Sudah diambil'
            return 'Siap diambil' if self.order.is_ready else 'Sedang disiapkan'
        if self.gateway_paid_at:
            return 'Pembayaran diterima · Hubungi outlet'
        if self.cancelled_at:
            return 'Pesanan dibatalkan'
        if self.payment_expired:
            return 'Waktu pembayaran habis · Otomatis dibatalkan'
        if self.pickup_expired:
            return 'Belum dibayar · Jadwal lewat'
        if self.waiting_qris:
            return 'Menyiapkan QRIS'
        return 'Hubungi outlet' if self.payment_reference else 'Menunggu pembayaran'

    @property
    def status_color(self):
        """Colour class for member_status in the member's order history."""
        return {
            'Sudah diambil': 'done', 'Siap diambil': 'pick-up', 'Sedang disiapkan': 'making',
            'Pesanan dibatalkan': 'missed', 'Belum dibayar · Jadwal lewat': 'missed',
            'Waktu pembayaran habis · Otomatis dibatalkan': 'expired',
            'Menyiapkan QRIS': 'waiting', 'Menunggu pembayaran': 'waiting',
        }.get(self.member_status, 'contact')

    is_simulated = models.BooleanField(default=False)
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    member = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='checkouts')
    store = models.ForeignKey(Store, on_delete=models.PROTECT)
    order = models.OneToOneField(Order, null=True, blank=True, on_delete=models.PROTECT, related_name='member_checkout')
    total_price = models.PositiveIntegerField()
    payment_reference = models.CharField(max_length=80, blank=True)
    payment_needs_correction = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name='+')

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=['store', 'payment_reference'], condition=models.Q(order__isnull=False),
            name='unique_verified_member_payment',
        )]


class MemberCheckoutItem(models.Model):
    checkout = models.ForeignKey(MemberCheckout, on_delete=models.CASCADE, related_name='items')
    smoothie = models.ForeignKey(SmoothieMenu, on_delete=models.PROTECT)
    unit_price = models.PositiveIntegerField()
    quantity = models.PositiveIntegerField()

    @property
    def subtotal(self):
        return self.unit_price * self.quantity

