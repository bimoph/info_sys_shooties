from django.conf import settings
from datetime import time
from django.db import models
from django.utils import timezone
from core.models import Store
from core.softdelete import SoftDeleteModel

class Ingredient(SoftDeleteModel):
    store = models.ForeignKey(Store, on_delete=models.PROTECT, related_name='ingredients', blank=True, null=True)

    name = models.CharField(max_length=100)
    unit = models.CharField(max_length=50, default='ml')  # could be ml, gram, pcs, etc.
    quantity_in_stock = models.FloatField(default=0)  # current stock
    low_stock_threshold = models.FloatField(default=10)  # for alerts

    def __str__(self):
        return f"{self.name} ({self.quantity_in_stock} {self.unit})"
   

class StockEntry(models.Model):
    MANUAL_REASONS = ('manual_add', 'manual_deduct')

    @property
    def is_manual(self):
        return self.reason in self.MANUAL_REASONS

    # store = models.ForeignKey(Store, on_delete=models.CASCADE, related_name='stock_entries', blank=True, null=True)

    ingredient = models.ForeignKey(Ingredient, on_delete=models.PROTECT)
    # Links sale movements to their order, so a cancellation returns exactly what was taken.
    order = models.ForeignKey('sales.Order', null=True, blank=True, editable=False, on_delete=models.SET_NULL, related_name='stock_entries')
    quantity = models.FloatField()
    timestamp = models.DateTimeField(auto_now_add=True)
    reason = models.CharField(max_length=100, choices=[
        ('manual_add', 'Manual Addition'),
        ('manual_deduct', 'Manual Deduction'),
        ('sale_deduct', 'Sale Deduction'),
        ('sale_cancellation', 'Sale Cancellation'),
        ('stock_count', 'Stock Update'),
    ])

    def __str__(self):
        return f"{self.ingredient.name}: {self.quantity} ({self.reason})"


class StockCount(models.Model):
    """One closing count. `rows` keeps the names and numbers as they were at that moment."""
    store = models.ForeignKey(Store, on_delete=models.PROTECT, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    rows = models.JSONField()  # [{name, unit, before, left}]
    # Set when an earlier day was corrected. created_at then holds the time of the count it corrects.
    corrected_at = models.DateTimeField(null=True, editable=False)

    @property
    def has_time(self):
        """Paper notes entered afterwards carry a date only and are stored at midnight."""
        return timezone.localtime(self.created_at).time() != time(0)

    def __str__(self):
        return f'{self.store} · {self.created_at:%d/%m/%Y %H:%M}'

class SmoothieMenu(SoftDeleteModel):
    stores = models.ManyToManyField(Store, related_name='smoothie_menus')
    picture = models.ImageField(upload_to='smoothies/', blank=True, default='',
                                help_text='Opsional. Gunakan foto persegi. Kosongkan untuk memakai gambar bawaan.')

    name = models.CharField(max_length=100)
    price = models.DecimalField(max_digits=8, decimal_places=2)

    def __str__(self):
        return self.name

    def get_active_addons(self):
        return self.addons.filter(is_active=True)

class AddOn(SoftDeleteModel):
    # An add-on (e.g. "Protein", "Extra shot") can be offered on many menus.
    menus = models.ManyToManyField(SmoothieMenu, related_name='addons', blank=True)
    name = models.CharField(max_length=100)
    price = models.DecimalField(max_digits=8, decimal_places=2)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.name} (+Rp {int(self.price):,})"


class SmoothieIngredient(models.Model):
    # store = models.ForeignKey(Store, on_delete=models.CASCADE, related_name='smoothie_ingredients', blank=True, null=True)

    smoothie = models.ForeignKey(SmoothieMenu, on_delete=models.CASCADE)
    ingredient = models.ForeignKey(Ingredient, on_delete=models.CASCADE)
    amount = models.FloatField()  # how much of the ingredient is used per order

    class Meta:
        unique_together = ('smoothie', 'ingredient')

    def __str__(self):
        return f"{self.amount} {self.ingredient.unit} of {self.ingredient.name} in {self.smoothie.name}"

