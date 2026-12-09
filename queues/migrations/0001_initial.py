import uuid
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models
from django.db.models import Q
import django.db.models.deletion

class Migration(migrations.Migration):
    initial = True
    dependencies = [('accounts', '0001_initial')]
    operations = [
        migrations.CreateModel(
            name='DailyCounter',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('date', models.DateField(unique=True)),
                ('last_number', models.PositiveIntegerField(default=0)),
            ],
        ),
        migrations.CreateModel(
            name='Desk',
            fields=[
                ('number', models.PositiveSmallIntegerField(primary_key=True, serialize=False)),
                ('name', models.CharField(max_length=30)),
                ('status', models.CharField(choices=[('buka', 'Buka'), ('istirahat', 'Istirahat'), ('tutup', 'Tutup')], default='buka', max_length=12)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={'ordering': ['number']},
        ),
        migrations.CreateModel(
            name='ServiceControl',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('mode', models.CharField(choices=[('auto', 'Otomatis sesuai jadwal'), ('open', 'Buka manual'), ('closed', 'Tutup manual')], default='auto', max_length=10)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('updated_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.CreateModel(
            name='Announcement',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('title', models.CharField(max_length=150)),
                ('body', models.TextField()),
                ('is_active', models.BooleanField(default=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
            options={'ordering': ['-created_at']},
        ),
        migrations.CreateModel(
            name='Ticket',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('public_token', models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
                ('service_date', models.DateField(db_index=True, default=django.utils.timezone.localdate)),
                ('daily_number', models.PositiveIntegerField()),
                ('ticket_number', models.CharField(max_length=12)),
                ('category', models.CharField(choices=[('mahasiswa', 'Mahasiswa'), ('umum', 'Umum')], default='mahasiswa', max_length=12)),
                ('visitor_name', models.CharField(max_length=120)),
                ('nim', models.CharField(blank=True, db_index=True, max_length=13, null=True)),
                ('registered_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('service_started_at', models.DateTimeField(blank=True, null=True)),
                ('last_called_at', models.DateTimeField(blank=True, null=True)),
                ('completed_at', models.DateTimeField(blank=True, null=True)),
                ('status', models.CharField(choices=[('menunggu', 'Menunggu'), ('dipanggil', 'Dipanggil'), ('selesai', 'Selesai'), ('terlewat', 'Terlewat'), ('dibatalkan', 'Dibatalkan')], db_index=True, default='menunggu', max_length=12)),
                ('call_count', models.PositiveSmallIntegerField(default=0)),
                ('note', models.CharField(blank=True, max_length=255)),
                ('assigned_desk', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='tickets', to='queues.desk')),
                ('handled_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='handled_tickets', to=settings.AUTH_USER_MODEL)),
            ],
            options={'ordering': ['registered_at', 'id']},
        ),
        migrations.AddConstraint(
            model_name='ticket',
            constraint=models.UniqueConstraint(fields=('service_date', 'daily_number'), name='unique_daily_ticket_sequence'),
        ),
        migrations.AddConstraint(
            model_name='ticket',
            constraint=models.UniqueConstraint(condition=Q(nim__isnull=False, status__in=['menunggu', 'dipanggil']), fields=('nim',), name='unique_active_student_ticket'),
        ),
    ]
