from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ('accounts', '0002_user_show_name_on_display'),
        ('queues', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='desk',
            name='active_operator',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='active_desks', to=settings.AUTH_USER_MODEL),
        ),
    ]
