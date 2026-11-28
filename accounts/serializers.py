"""
Serializers for authentication and user management in VECTRA.
"""

from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.models import Group
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import UserAuthState
from accounts.roles import (
    MANAGEABLE_ROLES,
    RECOGNIZED_ROLES,
    ROLE_ADMIN,
    get_user_role,
)
from accounts.tokens import get_tokens_for_user, get_user_auth_state

User = get_user_model()


class UserSummarySerializer(serializers.ModelSerializer):
    """Safe public representation of an authenticated user."""

    role = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ("id", "username", "role", "is_active")
        read_only_fields = fields

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_role(self, obj):
        return get_user_role(obj)


class UserDetailSerializer(serializers.ModelSerializer):
    """Safe user detail representation for admin user management."""

    role = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ("id", "username", "role", "is_active", "date_joined")
        read_only_fields = fields

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_role(self, obj):
        return get_user_role(obj)


class LoginSerializer(serializers.Serializer):
    """Validates login credentials and returns user and JWT tokens."""

    username = serializers.CharField(write_only=True)
    password = serializers.CharField(write_only=True, style={"input_type": "password"})

    access = serializers.CharField(read_only=True)
    refresh = serializers.CharField(read_only=True)
    user = UserSummarySerializer(read_only=True)

    def validate(self, attrs):
        username = attrs.get("username")
        password = attrs.get("password")

        user = authenticate(username=username, password=password)
        if not user or not user.is_active:
            raise serializers.ValidationError("Invalid credentials or account is inactive.")

        role = get_user_role(user)
        if not role:
            raise serializers.ValidationError("Account does not have a recognized application role.")

        refresh = get_tokens_for_user(user)

        return {
            "access": str(refresh.access_token),
            "refresh": str(refresh),
            "user": UserSummarySerializer(user).data,
        }


class CustomTokenRefreshSerializer(TokenRefreshSerializer):
    """
    Subclasses Simple JWT's TokenRefreshSerializer to enforce that
    inactive users and users without a recognized role cannot refresh tokens,
    and validates that the refresh token carries a matching token_version.
    """

    def validate(self, attrs):
        # Inspect user before super().validate() rotates/blacklists the token
        refresh_str = attrs["refresh"]
        token = RefreshToken(refresh_str)
        user_id = token.payload.get("user_id")

        try:
            user = User.objects.get(id=user_id)
        except User.DoesNotExist:
            raise serializers.ValidationError("User does not exist.")

        if not user.is_active:
            raise serializers.ValidationError("Account is inactive.")

        if not get_user_role(user):
            raise serializers.ValidationError("Account does not have a recognized application role.")

        auth_state = get_user_auth_state(user)
        token_version = token.payload.get("token_version")
        if token_version is None or token_version != auth_state.token_version:
            raise serializers.ValidationError("Token session has expired or been invalidated.")

        return super().validate(attrs)


class LogoutSerializer(serializers.Serializer):
    """Validates that a refresh token is supplied and belongs to the requesting user."""

    refresh = serializers.CharField()

    def validate(self, attrs):
        refresh_str = attrs.get("refresh")
        request = self.context.get("request")

        try:
            token = RefreshToken(refresh_str)
        except Exception:
            raise serializers.ValidationError("Invalid or expired refresh token.")

        token_user_id = token.payload.get("user_id")
        if request and request.user and str(request.user.id) != str(token_user_id):
            raise serializers.ValidationError("Refresh token does not belong to the authenticated user.")

        attrs["token"] = token
        return attrs

    def save(self, **kwargs):
        token = self.validated_data["token"]
        token.blacklist()


class UserCreateSerializer(serializers.Serializer):
    """Allows administrators to create Auditor and Technician accounts."""

    id = serializers.IntegerField(read_only=True)
    username = serializers.CharField(max_length=150)
    password = serializers.CharField(write_only=True, style={"input_type": "password"})
    role = serializers.ChoiceField(choices=MANAGEABLE_ROLES)
    is_active = serializers.BooleanField(read_only=True)
    date_joined = serializers.DateTimeField(read_only=True)

    def validate_username(self, value):
        from django.contrib.auth.validators import UnicodeUsernameValidator
        validator = UnicodeUsernameValidator()
        validator(value)

        if User.objects.filter(username=value).exists():
            raise serializers.ValidationError("A user with that username already exists.")
        return value

    def validate_password(self, value):
        username = self.initial_data.get("username")
        user = User(username=username) if username else None
        try:
            validate_password(value, user=user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages))
        return value

    def validate(self, attrs):
        # Explicit allowlist: reject unexpected privilege fields
        disallowed = {"is_staff", "is_superuser", "groups", "user_permissions"}
        unexpected = disallowed.intersection(self.initial_data.keys())
        if unexpected:
            raise serializers.ValidationError(f"Setting privilege fields is forbidden: {', '.join(unexpected)}")

        role = attrs.get("role")
        if role not in MANAGEABLE_ROLES:
            raise serializers.ValidationError(f"Role must be one of: {', '.join(MANAGEABLE_ROLES)}")

        return attrs

    def create(self, validated_data):
        username = validated_data["username"]
        password = validated_data["password"]
        role_name = validated_data["role"]

        with transaction.atomic():
            user = User.objects.create_user(username=username, password=password)
            group, _ = Group.objects.get_or_create(name=role_name)
            user.groups.add(group)
            get_user_auth_state(user)
            return user


class UserUpdateSerializer(serializers.Serializer):
    """Allows administrators to update role and active status for non-admin accounts."""

    role = serializers.ChoiceField(choices=MANAGEABLE_ROLES, required=False)
    is_active = serializers.BooleanField(required=False)

    def validate(self, attrs):
        disallowed = {"is_staff", "is_superuser", "groups", "user_permissions", "username", "password"}
        unexpected = disallowed.intersection(self.initial_data.keys())
        if unexpected:
            raise serializers.ValidationError(f"Modifying field(s) not allowed: {', '.join(unexpected)}")

        if "role" not in attrs and "is_active" not in attrs:
            raise serializers.ValidationError("At least one field ('role' or 'is_active') must be provided.")

        target_user = self.instance
        request_user = self.context["request"].user

        # Prevent modification of Admin accounts
        if get_user_role(target_user) == ROLE_ADMIN:
            raise serializers.ValidationError("Existing Admin accounts cannot be modified.")

        # Prevent self-deactivation
        if "is_active" in attrs and attrs["is_active"] is False and target_user.id == request_user.id:
            raise serializers.ValidationError("Administrators cannot deactivate their own account.")

        return attrs

    def update(self, instance, validated_data):
        from rest_framework_simplejwt.token_blacklist.models import OutstandingToken, BlacklistedToken

        with transaction.atomic():
            if "role" in validated_data:
                new_role = validated_data["role"]
                group, _ = Group.objects.get_or_create(name=new_role)
                # Clear existing application role groups and set the new one
                role_groups = Group.objects.filter(name__in=RECOGNIZED_ROLES)
                instance.groups.remove(*role_groups)
                instance.groups.add(group)

            if "is_active" in validated_data:
                new_active = validated_data["is_active"]
                instance.is_active = new_active
                # If deactivating, invalidate all outstanding refresh tokens and advance token_version
                # Preserves user's actual password so existing credentials work upon reactivation
                if not new_active:
                    outstanding = OutstandingToken.objects.filter(user=instance)
                    for token in outstanding:
                        BlacklistedToken.objects.get_or_create(token=token)
                    auth_state = get_user_auth_state(instance)
                    auth_state.increment_version()

            instance.save()
            return instance


class PasswordResetSerializer(serializers.Serializer):
    """Allows administrators to reset passwords for Auditor and Technician accounts."""

    password = serializers.CharField(write_only=True, style={"input_type": "password"})

    def validate_password(self, value):
        target_user = self.context["target_user"]
        try:
            validate_password(value, user=target_user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages))
        return value

    def save(self, **kwargs):
        from rest_framework_simplejwt.token_blacklist.models import OutstandingToken, BlacklistedToken

        target_user = self.context["target_user"]
        new_password = self.validated_data["password"]

        with transaction.atomic():
            target_user.set_password(new_password)
            target_user.save()

            # Invalidate all outstanding refresh tokens for the user and increment token_version
            outstanding = OutstandingToken.objects.filter(user=target_user)
            for token in outstanding:
                BlacklistedToken.objects.get_or_create(token=token)
            auth_state = get_user_auth_state(target_user)
            auth_state.increment_version()
