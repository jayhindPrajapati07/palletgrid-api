from django.contrib.auth.models import AbstractUser, UserManager as DjangoUserManager
from django.db import models


class Role(models.TextChoices):
    ADMIN = "admin", "Admin"
    AUDITOR = "auditor", "Auditor"
    TECHNICIAN = "technician", "Technician"


class UserManager(DjangoUserManager):
    def create_superuser(self, username, email=None, password=None, **extra_fields):
        # A Django superuser created from the command line is an application admin.
        extra_fields.setdefault("role", Role.ADMIN)
        return super().create_superuser(username, email, password, **extra_fields)


class User(AbstractUser):
    """Application user. Exactly one role; `is_active=False` means access removed."""

    role = models.CharField(max_length=16, choices=Role.choices, default=Role.TECHNICIAN)

    objects = UserManager()

    def __str__(self):
        return f"{self.username} ({self.role})"
