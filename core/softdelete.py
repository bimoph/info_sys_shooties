"""Soft delete: rows leave daily use but stay in the database, so history and reports keep working."""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


class SoftDeleteQuerySet(models.QuerySet):
    def delete(self):
        # Also covers bulk deletes from Django Admin.
        count = self.filter(deleted_at__isnull=True).update(deleted_at=timezone.now())
        return count, {self.model._meta.label: count}


class ActiveManager(models.Manager.from_queryset(SoftDeleteQuerySet)):
    def get_queryset(self):
        return super().get_queryset().filter(deleted_at__isnull=True)


class SoftDeleteModel(models.Model):
    deleted_at = models.DateTimeField(null=True, blank=True, editable=False)
    deleted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, editable=False,
                                   on_delete=models.SET_NULL, related_name='+')

    objects = ActiveManager()
    all_objects = models.Manager.from_queryset(SoftDeleteQuerySet)()

    class Meta:
        abstract = True

    def delete(self, using=None, keep_parents=False, *, by=None):
        self.deleted_at = timezone.now()
        self.deleted_by = by
        self.save(update_fields=['deleted_at', 'deleted_by'])
        return 1, {self._meta.label: 1}

    def validate_unique(self, exclude=None):
        """Deleted rows still hold their unique values, so say where the clash comes from."""
        super().validate_unique(exclude)
        for field in self._meta.fields:
            if field.unique and not field.primary_key and not field.is_relation and field.name not in (exclude or ()):
                clash = type(self).all_objects.filter(**{field.name: getattr(self, field.attname)}, deleted_at__isnull=False)
                if clash.exclude(pk=self.pk).exists():
                    raise ValidationError({field.name: 'Sudah dipakai data yang dihapus. Founder bisa memulihkannya di Manage.'})

    def restore(self):
        self.deleted_at = self.deleted_by = None
        self.save(update_fields=['deleted_at', 'deleted_by'])
