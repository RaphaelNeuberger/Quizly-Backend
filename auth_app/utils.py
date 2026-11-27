"""Helper functions for the JWT cookies and the token blacklist."""

from datetime import datetime, timezone

from django.conf import settings
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.token_blacklist.models import (
    BlacklistedToken,
    OutstandingToken,
)
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

ACCESS_COOKIE = "access_token"
REFRESH_COOKIE = "refresh_token"


def set_cookie(response, name, value, lifetime):
    """Store a token as HttpOnly cookie on the response."""
    response.set_cookie(
        name,
        value,
        max_age=int(lifetime.total_seconds()),
        httponly=True,
        secure=settings.JWT_COOKIE_SECURE,
        samesite=settings.JWT_COOKIE_SAMESITE,
    )


def set_access_cookie(response, access_token):
    """Store the access token cookie on the response."""
    lifetime = settings.SIMPLE_JWT["ACCESS_TOKEN_LIFETIME"]
    set_cookie(response, ACCESS_COOKIE, str(access_token), lifetime)


def set_auth_cookies(response, user):
    """Create a new token pair for the user and set both cookies."""
    refresh = RefreshToken.for_user(user)
    lifetime = settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"]
    set_cookie(response, REFRESH_COOKIE, str(refresh), lifetime)
    set_access_cookie(response, refresh.access_token)


def delete_auth_cookies(response):
    """Remove both token cookies from the browser."""
    samesite = settings.JWT_COOKIE_SAMESITE
    response.delete_cookie(ACCESS_COOKIE, samesite=samesite)
    response.delete_cookie(REFRESH_COOKIE, samesite=samesite)


def blacklist_refresh_token(raw_token):
    """Blacklist a refresh token; ignore missing or invalid tokens."""
    if not raw_token:
        return
    try:
        RefreshToken(raw_token).blacklist()
    except TokenError:
        return


def blacklist_access_token(access_token: AccessToken):
    """Put an access token on the blacklist so it cannot be reused."""
    outstanding, _ = OutstandingToken.objects.get_or_create(
        jti=access_token["jti"],
        defaults={
            "user_id": access_token["user_id"],
            "token": str(access_token),
            "expires_at": datetime.fromtimestamp(
                access_token["exp"], tz=timezone.utc),
        },
    )
    BlacklistedToken.objects.get_or_create(token=outstanding)


def is_token_blacklisted(token):
    """Return True if the token's id is on the blacklist."""
    return BlacklistedToken.objects.filter(token__jti=token["jti"]).exists()
