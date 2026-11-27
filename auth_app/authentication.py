"""JWT authentication that reads the access token from an HttpOnly cookie."""

from rest_framework.authentication import BaseAuthentication
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken

from .utils import ACCESS_COOKIE, is_token_blacklisted


class CookieJWTAuthentication(JWTAuthentication):
    """Authenticate requests with the "access_token" cookie."""

    def authenticate(self, request):
        """Return (user, token) or None when no access cookie is sent."""
        raw_token = request.COOKIES.get(ACCESS_COOKIE)
        if not raw_token:
            return None
        validated_token = self.get_validated_token(raw_token)
        if is_token_blacklisted(validated_token):
            raise InvalidToken("Token is blacklisted.")
        return self.get_user(validated_token), validated_token


class PublicEndpointAuthentication(BaseAuthentication):
    """Ignore all cookies on public endpoints but keep 401 responses."""

    def authenticate(self, request):
        """Never authenticate, so stale cookies cannot block the request."""
        return None

    def authenticate_header(self, request):
        """Return the header that makes DRF answer with 401 instead of 403."""
        return 'Bearer realm="api"'
