from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.contenttypes.models import ContentType


def log(user, obj, message, flag=CHANGE):
    """Keep who did what and when. Visible in Django Admin and in Manage."""
    return LogEntry.objects.log_action(
        user_id=user.pk, content_type_id=ContentType.objects.get_for_model(obj).pk,
        object_id=obj.pk, object_repr=str(obj)[:200], action_flag=flag, change_message=message)
