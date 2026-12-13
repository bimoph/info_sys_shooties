from django.db import migrations, models


def populate_ui_display_name(apps, schema_editor):
    Store = apps.get_model('core', 'Store')
    Store.objects.using(schema_editor.connection.alias).filter(
        name='UI', display_name='',
    ).update(display_name='Kantin FMIPA UI (Dallas)')


class Migration(migrations.Migration):
    dependencies = [('core', '0002_store_qris_image_url_alter_user_role')]

    operations = [
        migrations.AddField(
            model_name='store', name='display_name',
            field=models.CharField(
                max_length=150, blank=True, default='',
                help_text='Nama outlet yang ditampilkan kepada Tim Shooties.',
            ),
        ),
        migrations.RunPython(populate_ui_display_name, migrations.RunPython.noop),
    ]
