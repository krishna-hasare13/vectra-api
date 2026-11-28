"""
Custom JWT Authentication validating token_version claims for VECTRA.
"""

from django.utils.translation import gettext_lazy as _
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import AuthenticationFailed

from accounts.models import UserAuthState
from accounts.tokens import get_user_auth_state
from drf_spectacular.extensions import OpenApiAuthenticationExtension


class VersionedJWTAuthentication(JWTAuthentication):
    """
    Subclasses Simple JWT's JWTAuthentication to enforce that the token_version
    claim matches the user's current database UserAuthState.
    """

    def get_user(self, validated_token):
        user = super().get_user(validated_token)

        token_version = validated_token.get("token_version")
        if token_version is None:
            raise AuthenticationFailed(
                _("Token is missing required session version claim."),
                code="token_version_missing",
            )

        auth_state = get_user_auth_state(user)
        if token_version != auth_state.token_version:
            raise AuthenticationFailed(
                _("Token session has been invalidated."),
                code="token_version_invalid",
            )

        return user


class VersionedJWTScheme(OpenApiAuthenticationExtension):
    """
    OpenAPI extension so drf-spectacular recognizes VersionedJWTAuthentication
    and renders bearer JWT authentication without warnings.
    """

    target_class = "accounts.authentication.VersionedJWTAuthentication"
    name = "jwtAuth"

    def get_security_definition(self, auto_schema):
        return {
            "type": "http",
            "scheme": "bearer",
            "bearerFormat": "JWT",
        }

