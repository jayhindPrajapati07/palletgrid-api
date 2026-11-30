import hashlib
import secrets

from django.contrib.auth.models import AbstractUser, UserManager as DjangoUserManager
from django.db import models
from django.utils import timezone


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


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode()).hexdigest()


class AuthToken(models.Model):
    """One login session.

    Each login creates its own token, so logging out on one device does not log
    out the others (the three demo accounts are shared by several reviewers).
    Only the SHA-256 hash is stored: a leaked database cannot be replayed as
    working tokens.
    """

    key_hash = models.CharField(max_length=64, unique=True)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="auth_tokens")
    created_at = models.DateTimeField(default=timezone.now)

    @classmethod
    def issue(cls, user) -> str:
        """Create a session and return the raw token (shown to the client once)."""
        raw_token = secrets.token_urlsafe(32)
        cls.objects.create(key_hash=hash_token(raw_token), user=user)
        return raw_token
