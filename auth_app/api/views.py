"""Views for registration, login, logout and token refresh."""

from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer

from auth_app.authentication import PublicEndpointAuthentication
from auth_app.utils import (
    REFRESH_COOKIE,
    blacklist_access_token,
    blacklist_refresh_token,
    delete_auth_cookies,
    set_access_cookie,
    set_auth_cookies,
)

from .serializers import (
    LoginSerializer,
    RegistrationSerializer,
    UserSerializer,
)


class RegistrationView(APIView):
    """Register a new user."""

    authentication_classes = [PublicEndpointAuthentication]
    permission_classes = [AllowAny]

    def post(self, request):
        """Validate the sign-up data and create the account."""
        serializer = RegistrationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({"detail": "User created successfully!"},
                        status=status.HTTP_201_CREATED)


class LoginView(APIView):
    """Log a user in and set the JWT cookies."""

    authentication_classes = [PublicEndpointAuthentication]
    permission_classes = [AllowAny]

    def post(self, request):
        """Check the credentials and return the basic user data."""
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]
        response = Response({
            "detail": "Login successfully!",
            "user": UserSerializer(user).data,
        }, status=status.HTTP_200_OK)
        set_auth_cookies(response, user)
        return response


class LogoutView(APIView):
    """Log the user out, blacklist the tokens and delete the cookies."""

    def post(self, request):
        """Invalidate both tokens of the current user."""
        blacklist_refresh_token(request.COOKIES.get(REFRESH_COOKIE))
        blacklist_access_token(request.auth)
        response = Response({
            "detail": "Log-Out successfully! All Tokens will be deleted. "
                      "Refresh token is now invalid."
        }, status=status.HTTP_200_OK)
        delete_auth_cookies(response)
        return response


class TokenRefreshView(APIView):
    """Issue a new access token from the refresh token cookie."""

    authentication_classes = [PublicEndpointAuthentication]
    permission_classes = [AllowAny]

    def post(self, request):
        """Validate the refresh cookie and set a new access cookie."""
        refresh_token = request.COOKIES.get(REFRESH_COOKIE)
        if not refresh_token:
            raise InvalidToken("Refresh token is missing.")
        serializer = TokenRefreshSerializer(data={"refresh": refresh_token})
        try:
            serializer.is_valid(raise_exception=True)
        except TokenError as error:
            raise InvalidToken(str(error))
        response = Response({"detail": "Token refreshed"})
        set_access_cookie(response, serializer.validated_data["access"])
        return response
