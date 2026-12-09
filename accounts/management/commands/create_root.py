from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

class Command(BaseCommand):
    help = 'Membuat akun Root / Super Admin pertama.'
    def handle(self, *args, **options):
        User = get_user_model()
        if User.objects.filter(role=User.ROOT).exists():
            self.stdout.write(self.style.WARNING('Akun Root sudah tersedia.'))
            return
        username = input('Username Root: ').strip()
        full_name = input('Nama Root: ').strip()
        import getpass
        password = getpass.getpass('Password Root (minimal 8 karakter): ')
        if not username or not full_name or not password:
            self.stderr.write(self.style.ERROR('Semua data wajib diisi.'))
            return
        user = User(username=username, full_name=full_name, role=User.ROOT, is_active=True)
        try:
            validate_password(password, user)
        except ValidationError as exc:
            self.stderr.write(self.style.ERROR('; '.join(exc.messages)))
            return
        user.set_password(password)
        user.save()
        self.stdout.write(self.style.SUCCESS(f'Akun Root {username} berhasil dibuat.'))
