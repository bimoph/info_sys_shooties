from django.contrib import admin

# Register your models here.
from .models import Order, OrderItem, PaymentMethod

admin.site.register(PaymentMethod)
class KeptAdmin(admin.ModelAdmin):
    """Orders are cancelled from the queue, never deleted."""
    def has_delete_permission(self, request, obj=None):
        return False


admin.site.register(Order, KeptAdmin)
admin.site.register(OrderItem, KeptAdmin)
