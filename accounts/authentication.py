from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from rest_framework.authentication import TokenAuthentication
from rest_framework.exceptions import AuthenticationFailed

from .models import AuthToken, hash_token


class SessionTokenAuthentication(TokenAuthentication):
    """Authenticate `Authorization: Token <key>` against our AuthToken table.

    Reuses DRF's header parsing and replaces only the lookup, adding three
    rules: tokens are matched by hash, they expire, and a deactivated user is
    rejected immediately.
    """

    def authenticate_credentials(self, key):
        token = AuthToken.objects.select_related("user").filter(key_hash=hash_token(key)).first()
        if token is None:
            raise AuthenticationFailed("Invalid token.")
        if token.created_at < timezone.now() - timedelta(hours=settings.AUTH_TOKEN_LIFETIME_HOURS):
            token.delete()
            raise AuthenticationFailed("Session expired. Please sign in again.")
        if not token.user.is_active:
            raise AuthenticationFailed("This account no longer has access.")
        return (token.user, token)
