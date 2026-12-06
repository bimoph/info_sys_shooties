from django.db import models

# Create your models here.
from django.contrib.auth.models import AbstractUser
from django.db import models

class Store(models.Model):
    name = models.CharField(max_length=150)
    display_name = models.CharField(max_length=150, blank=True, default='', help_text='Nama outlet yang ditampilkan kepada Tim Shooties.')
    address = models.TextField(blank=True)
    type = models.CharField(max_length=30, blank=True)
    qris_image_url = models.URLField(blank=True, help_text='URL gambar QRIS resmi outlet untuk checkout member.')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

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

class FounderPost(models.Model):
    title = models.CharField(max_length=120)
    body = models.TextField(max_length=4000)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('-created_at', '-pk')

    def __str__(self):
        return self.title
