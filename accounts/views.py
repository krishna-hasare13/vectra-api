"""
API views for authentication and admin user management in VECTRA.
"""

from django.contrib.auth import get_user_model
from drf_spectacular.utils import extend_schema, OpenApiResponse
from rest_framework import status
from rest_framework.generics import (
    GenericAPIView,
    ListCreateAPIView,
    RetrieveUpdateAPIView,
)
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework_simplejwt.views import TokenRefreshView

from accounts.permissions import HasApplicationRole, IsAdmin
from accounts.roles import ROLE_ADMIN, get_user_role
from accounts.serializers import (
    CustomTokenRefreshSerializer,
    LoginSerializer,
    LogoutSerializer,
    PasswordResetSerializer,
    UserCreateSerializer,
    UserDetailSerializer,
    UserSummarySerializer,
    UserUpdateSerializer,
)

User = get_user_model()


# ---------------------------------------------------------------------------
# Authentication Views
# ---------------------------------------------------------------------------

class LoginView(GenericAPIView):
    """Authenticate with username and password, returning tokens and user info."""

    permission_classes = [AllowAny]
    serializer_class = LoginSerializer

    @extend_schema(
        summary="User login",
        description="Authenticate an active user with a recognized role and return JWT tokens.",
        responses={
            200: LoginSerializer,
            400: OpenApiResponse(description="Invalid credentials or account is inactive/unauthorized"),
        },
    )
    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(serializer.validated_data, status=status.HTTP_200_OK)


class CustomTokenRefreshView(TokenRefreshView):
    """Refresh access token with refresh rotation and blacklisting."""

    serializer_class = CustomTokenRefreshSerializer

    @extend_schema(
        summary="Refresh JWT access token",
        description="Obtain a new access token using a valid, non-blacklisted refresh token.",
    )
    def post(self, request, *args, **kwargs):
        return super().post(request, *args, **kwargs)


class LogoutView(GenericAPIView):
    """Blacklist the user's refresh token upon logout."""

    permission_classes = [IsAuthenticated]
    serializer_class = LogoutSerializer

    @extend_schema(
        summary="User logout",
        description="Blacklist a refresh token belonging to the authenticated user.",
        responses={
            204: OpenApiResponse(description="Successfully logged out"),
            400: OpenApiResponse(description="Invalid token or token does not belong to user"),
        },
    )
    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(status=status.HTTP_204_NO_CONTENT)


class CurrentUserView(GenericAPIView):
    """Return the currently authenticated user's profile and active role."""

    permission_classes = [HasApplicationRole]
    serializer_class = UserSummarySerializer

    @extend_schema(
        summary="Current user profile",
        description="Get current authenticated user info including live database role.",
        responses={200: UserSummarySerializer},
    )
    def get(self, request, *args, **kwargs):
        serializer = self.get_serializer(request.user)
        return Response(serializer.data, status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Admin User Management Views
# ---------------------------------------------------------------------------

class UserListCreateView(ListCreateAPIView):
    """
    List all users (Admin only) or create a new Auditor/Technician user.
    """

    permission_classes = [IsAdmin]
    queryset = User.objects.all().order_by("id")

    def get_serializer_class(self):
        if self.request.method == "POST":
            return UserCreateSerializer
        return UserDetailSerializer

    @extend_schema(
        summary="List all users",
        description="Admin-only: list all application users with deterministic ID ordering.",
        responses={200: UserDetailSerializer(many=True)},
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(
        summary="Create a new user",
        description="Admin-only: create a new Auditor or Technician user.",
        responses={
            201: UserDetailSerializer,
            400: OpenApiResponse(description="Validation error"),
        },
    )
    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        output_serializer = UserDetailSerializer(user)
        return Response(output_serializer.data, status=status.HTTP_201_CREATED)


class UserDetailUpdateView(RetrieveUpdateAPIView):
    """
    Retrieve or update user details (Admin only).
    """

    permission_classes = [IsAdmin]
    queryset = User.objects.all()
    http_method_names = ["get", "patch", "head", "options"]

    def get_serializer_class(self):
        if self.request.method == "PATCH":
            return UserUpdateSerializer
        return UserDetailSerializer

    @extend_schema(
        summary="Get user details",
        description="Admin-only: retrieve user details by ID.",
        responses={200: UserDetailSerializer},
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(
        summary="Update user role or active status",
        description="Admin-only: change Auditor/Technician role or activate/deactivate account.",
        responses={
            200: UserDetailSerializer,
            400: OpenApiResponse(description="Invalid update or attempt to modify an Admin"),
        },
    )
    def patch(self, request, *args, **kwargs):
        user = self.get_object()
        serializer = self.get_serializer(user, data=request.data, partial=True, context={"request": request})
        serializer.is_valid(raise_exception=True)
        updated_user = serializer.save()
        output_serializer = UserDetailSerializer(updated_user)
        return Response(output_serializer.data, status=status.HTTP_200_OK)


class PasswordResetView(GenericAPIView):
    """
    Admin-only password reset for Auditor and Technician accounts.
    """

    permission_classes = [IsAdmin]
    serializer_class = PasswordResetSerializer
    queryset = User.objects.all()

    @extend_schema(
        summary="Reset user password",
        description="Admin-only: reset password for an Auditor or Technician account.",
        responses={
            204: OpenApiResponse(description="Password successfully reset"),
            400: OpenApiResponse(description="Validation error or attempt to reset an Admin"),
        },
    )
    def post(self, request, pk=None, *args, **kwargs):
        target_user = self.get_object()

        if get_user_role(target_user) == ROLE_ADMIN:
            return Response(
                {"detail": "Cannot reset password for Admin accounts through this endpoint."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = self.get_serializer(
            data=request.data,
            context={"request": request, "target_user": target_user},
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(status=status.HTTP_204_NO_CONTENT)
