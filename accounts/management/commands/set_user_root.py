from django.core.management.base import BaseCommand, CommandError
from django.contrib.auth import get_user_model


class Command(BaseCommand):
    help = "Set an existing account as Root and remove its desk assignment."

    def add_arguments(self, parser):
        parser.add_argument("username", type=str)

    def handle(self, *args, **options):
        User = get_user_model()
        username = options["username"]

        try:
            user = User.objects.get(username=username)
        except User.DoesNotExist:
            raise CommandError(f"Akun '{username}' tidak ditemukan.")

        user.role = User.ROOT
        user.assigned_desk = None
        user.is_staff = True
        # This project uses the application role for Root privileges.
        # Do not enable Django's unrestricted is_superuser flag.
        user.is_superuser = False
        user.save(update_fields=[
            "role", "assigned_desk", "is_staff", "is_superuser"
        ])

        self.stdout.write(self.style.SUCCESS(
            f"Akun '{username}' sekarang memiliki role Root dan tidak ditugaskan ke loket."
        ))
