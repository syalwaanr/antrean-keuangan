from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [('queues', '0002_desk_active_operator')]
    operations = [
        migrations.AddField(model_name='ticket', name='queue_position',
            field=models.PositiveIntegerField(blank=True, null=True, db_index=True)),
        migrations.AddField(model_name='ticket', name='skip_count',
            field=models.PositiveSmallIntegerField(default=0)),
    ]
