from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):
    dependencies = [('queues', '0004_announcement_pdf_file')]

    operations = [
        migrations.RemoveConstraint(
            model_name='ticket',
            name='unique_active_student_ticket',
        ),
        migrations.AddConstraint(
            model_name='ticket',
            constraint=models.UniqueConstraint(
                fields=('service_date', 'nim'),
                condition=Q(nim__isnull=False, status__in=['menunggu', 'dipanggil']),
                name='unique_active_student_ticket_per_day',
            ),
        ),
    ]
