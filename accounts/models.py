"""
Models for the accounts app in VECTRA.
"""

from django.conf import settings
from django.db import models


class UserAuthState(models.Model):
    """
    Per-user authentication state tracking session and token versions.

    Enables immediate invalidation of previously issued access and refresh tokens
    upon deactivation or password reset without destroying the user's password.
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="auth_state",
    )
    token_version = models.PositiveIntegerField(default=1)

    def increment_version(self):
        """Atomically increments the token version in the database."""
        self.token_version = models.F("token_version") + 1
        self.save(update_fields=["token_version"])
        self.refresh_from_db(fields=["token_version"])

    def __str__(self):
        return f"AuthState(user={self.user_id}, version={self.token_version})"
