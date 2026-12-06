from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('core', '0003_store_display_name')]

    operations = [
        migrations.CreateModel(
            name='FounderPost',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('title', models.CharField(max_length=120)),
                ('body', models.TextField(max_length=4000)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={'ordering': ('-created_at', '-pk')},
        ),
    ]
