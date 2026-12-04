import uuid

from django.conf import settings
from django.db import models
from inventory.models import SmoothieMenu
from django.utils import timezone
from customers.models import Customer
from core.models import Store


class PaymentMethod(models.Model):
    name = models.CharField(max_length=50, unique=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.name

class Order(models.Model):

    # PAYMENT_METHOD_CHOICES = [
    #     ('cash', 'Cash'),
    #     ('qris', 'QRIS'),
    #     # Add more if needed
    # ]
    store = models.ForeignKey(Store, on_delete=models.CASCADE, related_name='orders', null=True, blank=True)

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

    def mark_ready(self):
        self.is_ready = True
        self.ready_at = timezone.now()
        self.save()

    def mark_served(self):
        self.is_served = True
        self.served_at = timezone.now()
        self.save()

class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE)
    smoothie = models.ForeignKey(SmoothieMenu, on_delete=models.CASCADE)
    quantity = models.PositiveIntegerField(default=1)


class OrderItemAddOn(models.Model):
    order_item = models.ForeignKey(OrderItem, on_delete=models.CASCADE, related_name='addons')
    addon = models.ForeignKey('inventory.AddOn', on_delete=models.CASCADE)

    def __str__(self):
        return f"{self.addon.name} for {self.order_item}"


class MemberCheckout(models.Model):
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
        if self.pickup_expired:
            return 'Waktu pengambilan lewat'
        if self.payment_needs_correction:
            return 'Perlu koreksi pembayaran'
        return 'Menunggu verifikasi' if self.payment_reference else 'Menunggu pembayaran'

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

