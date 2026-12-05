import uuid
from django.conf import settings
from django.db import models
from django.utils import timezone


class Bill(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=140)
    total = models.PositiveBigIntegerField()
    paid_on = models.DateField(null=True)
    receipt = models.BinaryField()
    receipt_type = models.CharField(max_length=20)
    proof = models.BinaryField(null=True)
    proof_type = models.CharField(max_length=20, blank=True)
    digest = models.CharField(max_length=64, unique=True, null=True)


class FounderSeat(models.Model):
    name = models.CharField(max_length=10,primary_key=True)
    user = models.OneToOneField(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)


class Talangin(models.Model):
    name = models.CharField(max_length=100)
    total = models.PositiveBigIntegerField()
    start = models.DateField()
    end = models.DateField()
    transferred = models.DateField()
    by = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    recorded = models.DateTimeField(auto_now_add=True)


class TipShare(models.Model):
    day = models.DateField()
    store = models.ForeignKey('core.Store',on_delete=models.PROTECT)
    employee = models.ForeignKey('employee.Employee',on_delete=models.PROTECT)
    amount = models.PositiveBigIntegerField()
    transferred = models.DateField(null=True)
    by = models.ForeignKey(settings.AUTH_USER_MODEL,null=True,on_delete=models.PROTECT)
    batch = models.UUIDField(null=True)

    class Meta:
        unique_together = ('day','store','employee')


class Entry(models.Model):
    transfer = models.ForeignKey(Talangin,null=True,on_delete=models.PROTECT)
    replaces = models.ForeignKey('self',null=True,on_delete=models.PROTECT)
    bill = models.ForeignKey(Bill, null=True, on_delete=models.PROTECT)
    CATEGORIES = {
        'in': {'income':'Pendapatan lain', 'capital':'Setoran modal', 'loan':'Pinjaman masuk'},
        'out': {'stock':'Pembelian stok', 'delivery':'Ongkir / delivery fee', 'salary':'Gaji & bonus', 'rent':'Sewa',
                'power':'Listrik / utilitas', 'water':'Air', 'operation':'Operasional lain', 'tips':'Penyaluran tip',
                'draw':'Penarikan modal', 'debt':'Pelunasan pokok pinjaman'},
        'usage': {'cogs':'Bahan terpakai (COGS)'},
    }
    COSTS = {'salary', 'rent', 'power', 'water', 'operation', 'cogs', 'delivery'}
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    store = models.ForeignKey('core.Store', on_delete=models.PROTECT)
    date = models.DateField(default=timezone.localdate, db_index=True)
    name = models.CharField(max_length=140)
    category = models.CharField(max_length=16, choices=[
        item for group in CATEGORIES.values() for item in group.items()])
    amount = models.PositiveBigIntegerField()
    ingredient = models.ForeignKey('inventory.Ingredient', null=True, blank=True, on_delete=models.PROTECT)
    purchased_qty = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    purchased_unit = models.CharField(max_length=50, blank=True, default='')
    pic = models.CharField(max_length=100)
    advanced = models.BooleanField(default=False)
    settled = models.DateField(null=True, db_index=True)
    settled_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name='+')
    receipt = models.BinaryField(null=True)
    receipt_type = models.CharField(max_length=20, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    voided_at = models.DateTimeField(null=True)
    voided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name='+')

    @property
    def kind(self):
        return next(k for k,v in self.CATEGORIES.items() if self.category in v)
