from django.db import models

# Create your models here.
from django.contrib.auth.models import AbstractUser
from django.utils import timezone

from .softdelete import SoftDeleteModel

class Store(SoftDeleteModel):
    name = models.CharField(max_length=150)
    display_name = models.CharField(max_length=150, blank=True, default='', help_text='Nama outlet yang ditampilkan kepada Tim Shooties.')
    address = models.TextField(blank=True)
    type = models.CharField(max_length=30, blank=True)
    qris_image_url = models.URLField(blank=True, help_text='URL gambar QRIS resmi outlet untuk checkout member.')
    created_at = models.DateTimeField(auto_now_add=True)
    # Blendists may pause member orders while the outlet is busy. It reopens by itself the next day.
    online_closed_at = models.DateTimeField(null=True, blank=True, editable=False)

    def __str__(self):
        return self.name

    @property
    def online_closed(self):
        return bool(self.online_closed_at
                    and timezone.localdate(self.online_closed_at) == timezone.localdate())

    @property
    def member_name(self):
        return self.display_name.strip() or self.name


class User(AbstractUser):
    store = models.ForeignKey(Store, on_delete=models.SET_NULL, null=True, blank=True, related_name='users')


    ROLE_CHOICES = (
        ('admin', 'Admin'),
        ('cashier', 'Cashier'),
        ('manager', 'Manager'),
        ('member', 'Member'),
    )
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='cashier')

    def __str__(self):
        return f"{self.username} ({self.role})"

class ResetLink(models.Model):
    """A founder-made link so the account owner can set their own password. Only its digest is stored."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='reset_links')
    digest = models.CharField(max_length=64, unique=True)
    created_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name='+')
    created_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True)
    revoked_at = models.DateTimeField(null=True)


class FounderPost(models.Model):
    title = models.CharField(max_length=120)
    body = models.TextField(max_length=4000)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('-created_at', '-pk')

    def __str__(self):
        return self.title


class GalleryPhoto(SoftDeleteModel):
    """Founder Home gallery. Kept in the database like receipts, because server disks do not keep uploads."""
    image = models.BinaryField()
    created_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-created_at', '-pk')

    def __str__(self):
        return f'Foto galeri {self.pk}'
