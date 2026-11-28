"""
Token and authentication state utilities for VECTRA.
"""

from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import UserAuthState


def get_user_auth_state(user) -> UserAuthState:
    """
    Returns or creates the UserAuthState for the given user in an idempotent manner.
    """
    auth_state, _ = UserAuthState.objects.get_or_create(user=user)
    return auth_state


class VersionedRefreshToken(RefreshToken):
    """
    Subclasses RefreshToken to ensure newly generated access tokens inherit
    the token_version claim.
    """

    @property
    def access_token(self):
        token = super().access_token
        if "token_version" in self.payload:
            token["token_version"] = self.payload["token_version"]
        return token


def get_tokens_for_user(user) -> VersionedRefreshToken:
    """
    Generates a VersionedRefreshToken pair for the given user containing the current token_version.
    """
    auth_state = get_user_auth_state(user)
    refresh = VersionedRefreshToken.for_user(user)
    refresh["token_version"] = auth_state.token_version
    return refresh
