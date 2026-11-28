"""
URL patterns for the accounts app in VECTRA.
"""

from django.urls import path
from accounts.views import (
    CurrentUserView,
    CustomTokenRefreshView,
    LoginView,
    LogoutView,
    PasswordResetView,
    UserDetailUpdateView,
    UserListCreateView,
)

urlpatterns = [
    # Authentication endpoints
    path("api/v1/auth/login/", LoginView.as_view(), name="auth-login"),
    path("api/v1/auth/refresh/", CustomTokenRefreshView.as_view(), name="auth-refresh"),
    path("api/v1/auth/logout/", LogoutView.as_view(), name="auth-logout"),
    path("api/v1/auth/me/", CurrentUserView.as_view(), name="auth-me"),

    # User management endpoints (Admin only)
    path("api/v1/users/", UserListCreateView.as_view(), name="user-list-create"),
    path("api/v1/users/<int:pk>/", UserDetailUpdateView.as_view(), name="user-detail-update"),
    path("api/v1/users/<int:pk>/reset-password/", PasswordResetView.as_view(), name="user-reset-password"),
]
