"""App configuration of the authentication app."""

from django.apps import AppConfig


class AuthAppConfig(AppConfig):
    """Registration, login, logout and token refresh via JWT cookies."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "auth_app"
