from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [('queues', '0003_ticket_queue_position_skip_count')]
    operations = [
        migrations.AddField(
            model_name='announcement',
            name='pdf_file',
            field=models.FileField(blank=True, null=True, upload_to='announcements/%Y/%m/'),
        ),
        migrations.AlterField(
            model_name='announcement',
            name='body',
            field=models.TextField(blank=True),
        ),
    ]
