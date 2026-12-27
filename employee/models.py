from django.db import models
from django.conf import settings
from django.utils import timezone
from core.models import Store
from core.softdelete import SoftDeleteModel
from sales.models import Order, OrderItem
from django.db.models import Sum

FULL_DAY_HOURS = 9


def cup_bonus(cups):
    return 30000 + (cups - 80) * 1000 if cups > 80 else 0


class Employee(SoftDeleteModel):
    name = models.CharField(max_length=100)
    photo = models.ImageField(upload_to='employee_photos/', blank=True, null=True)
    daily_salary = models.PositiveIntegerField()
    # The login that checks in as this person.
    user = models.OneToOneField(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='employee')

    # stores = models.ManyToManyField(Store, related_name='employees', blank=True)

    # current_balance = models.PositiveIntegerField(default=0

    def __str__(self):
        return self.name


class Attendance(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT)
    store = models.ForeignKey(Store, on_delete=models.PROTECT, null=True, blank=True)
    check_in = models.DateTimeField()
    check_out = models.DateTimeField(null=True, blank=True)

    check_in_photo = models.ImageField(upload_to='checkin_photos/', null=True, blank=True)
    check_out_photo = models.ImageField(upload_to='checkout_photos/', null=True, blank=True)
    payroll = models.ForeignKey('Payroll', on_delete=models.SET_NULL, null=True, blank=True, related_name='attendances')

    class Note(models.TextChoices):
        PENDING = 'pending', 'Belum dicek'
        ACCEPTED = 'accepted', 'Diterima'
        REVOKED = 'revoked', 'Dicabut'

    # Forgotten check-out: the Blendist's own claim. It stays here even when management revokes it.
    note = models.CharField(max_length=300, blank=True, editable=False)
    note_out = models.DateTimeField(null=True, editable=False)
    note_at = models.DateTimeField(null=True, editable=False)
    note_status = models.CharField(max_length=10, choices=Note.choices, blank=True, editable=False)
    note_reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, editable=False, on_delete=models.PROTECT, related_name='+')
    note_reviewed_at = models.DateTimeField(null=True, editable=False)




    def duration_in_hours(self):
        if self.check_out:
            delta = self.check_out - self.check_in
            return delta.total_seconds() / 3600
        return 0

    @property
    def day(self):
        return timezone.localdate(self.check_in)

    @property
    def note_waiting(self):
        return self.note_status == self.Note.PENDING

    def salary_breakdown(self):
        """A paid day earns the full daily salary, whatever its hours. The cup bonus depends on the outlet's day."""
        cups = OrderItem.objects.filter(
            order__in=Order.objects.filter(store=self.store, served_at__date=self.day)
        ).aggregate(total=Sum('quantity'))['total'] or 0
        return self.employee.daily_salary, cup_bonus(cups)

    def __str__(self):
        return f"{self.employee.name} - {self.check_in.date()}"

class Payroll(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT)
    period_start = models.DateField(blank=True, null=True)
    period_end = models.DateField(blank=True, null=True)
    total_paid = models.IntegerField(blank=True, null=True)
    total_bonus = models.PositiveIntegerField(blank=True, null=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    is_paid = models.BooleanField(default=False)
    saved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, editable=False, on_delete=models.PROTECT, related_name='+')
    saved_at = models.DateTimeField(null=True, editable=False)
    paid_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, editable=False, on_delete=models.PROTECT, related_name='+')


    def __str__(self):
        return f"{self.employee.name} - {self.period_start} to {self.period_end}"

class PayrollDay(models.Model):
    """What was decided for one day when a payroll was saved. Never recalculated."""
    payroll = models.ForeignKey(Payroll, on_delete=models.PROTECT, related_name='days')
    date = models.DateField()
    store = models.ForeignKey(Store, null=True, on_delete=models.PROTECT, related_name='+')
    paid = models.BooleanField()
    salary = models.PositiveIntegerField(default=0)
    bonus = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['date']
        constraints = [models.UniqueConstraint(fields=['payroll', 'date'], name='payroll_day_once')]


class SpecialDay(models.Model):
    """A public holiday, or a Sunday that counts as a normal work day."""
    date = models.DateField(unique=True)
    name = models.CharField(max_length=80)
    day_off = models.BooleanField(default=True)

    class Meta:
        ordering = ['date']

    def __str__(self):
        return f"{self.date:%d/%m/%Y} {self.name}"


class LeaveRequest(models.Model):
    class Kind(models.TextChoices):
        SICK = "sick", "Sakit"
        OTHER = "other", "Izin lainnya"

    class Status(models.TextChoices):
        PENDING = "pending", "Menunggu"
        APPROVED = "approved", "Disetujui"
        REJECTED = "rejected", "Ditolak"

    requester = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="leave_requests")
    store = models.ForeignKey(Store, on_delete=models.PROTECT, related_name="leave_requests")
    kind = models.CharField(max_length=12, choices=Kind.choices)
    start_date = models.DateField()
    end_date = models.DateField()
    reason = models.CharField(max_length=500, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="reviewed_leaves")

    class Meta:
        constraints = [models.CheckConstraint(check=models.Q(end_date__gte=models.F("start_date")), name="leave_valid_date_range")]
        indexes = [models.Index(fields=["store", "status", "-created_at"], name="leave_store_status_idx")]
