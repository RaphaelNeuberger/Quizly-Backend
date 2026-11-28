"""Tests for registration, login, logout and token refresh."""

from django.contrib.auth.models import User
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from auth_app.utils import ACCESS_COOKIE, REFRESH_COOKIE

PASSWORD = "Secure123pass"


def registration_data(**overrides):
    """Return valid registration data, optionally overridden."""
    data = {
        "username": "anna",
        "email": "anna@example.com",
        "password": PASSWORD,
        "confirmed_password": PASSWORD,
    }
    data.update(overrides)
    return data


class RegistrationTests(APITestCase):
    """POST /api/register/"""

    url = reverse("register")

    def test_register_creates_user(self):
        """A valid request creates the user and returns 201."""
        response = self.client.post(self.url, registration_data())
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.json(),
                         {"detail": "User created successfully!"})
        self.assertTrue(User.objects.get(username="anna").check_password(
            PASSWORD))

    def test_email_is_stored_lowercase(self):
        """The e-mail address is trimmed and stored in lower case."""
        self.client.post(self.url, registration_data(
            email=" Anna@Example.COM "))
        self.assertEqual(User.objects.get().email, "anna@example.com")

    def test_password_mismatch_returns_400(self):
        """Different passwords are rejected."""
        response = self.client.post(self.url, registration_data(
            confirmed_password="Other123pass"))
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("confirmed_password", response.json())

    def test_duplicate_email_returns_400(self):
        """An e-mail address can only be used once."""
        User.objects.create_user("bob", "anna@example.com", PASSWORD)
        response = self.client.post(self.url, registration_data(
            email="ANNA@example.com"))
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("email", response.json())

    def test_duplicate_username_returns_400(self):
        """A username can only be used once."""
        User.objects.create_user("anna", "other@example.com", PASSWORD)
        response = self.client.post(self.url, registration_data())
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("username", response.json())

    def test_weak_password_returns_400(self):
        """Django's password validators are applied."""
        response = self.client.post(self.url, registration_data(
            password="12345", confirmed_password="12345"))
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("password", response.json())

    def test_username_is_unique_ignoring_case(self):
        """'Anna' cannot be registered when 'anna' already exists."""
        User.objects.create_user("anna", "other@example.com", PASSWORD)
        response = self.client.post(self.url, registration_data(
            username="Anna"))
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("username", response.json())

    def test_simple_password_like_frontend_rule_is_accepted(self):
        """Passwords allowed by the frontend are accepted."""
        response = self.client.post(self.url, registration_data(
            password="Test1234", confirmed_password="Test1234"))
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_invalid_email_returns_400(self):
        """Malformed e-mail addresses are rejected."""
        for email in ["test@@test.de", "test @test.de", "test@.de", ""]:
            response = self.client.post(self.url, registration_data(
                email=email))
            self.assertEqual(response.status_code, 400, email)

    def test_missing_fields_return_400(self):
        """All four fields are required."""
        response = self.client.post(self.url, {})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(set(response.json()), {
            "username", "email", "password", "confirmed_password"})


class LoginTests(APITestCase):
    """POST /api/login/"""

    url = reverse("login")

    def setUp(self):
        """Create a user to log in with."""
        self.user = User.objects.create_user(
            "anna", "anna@example.com", PASSWORD)

    def test_login_sets_http_only_cookies(self):
        """A successful login sets both tokens as HttpOnly cookies."""
        response = self.client.post(
            self.url, {"username": "anna", "password": PASSWORD})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        for name in (ACCESS_COOKIE, REFRESH_COOKIE):
            self.assertTrue(response.cookies[name].value)
            self.assertTrue(response.cookies[name]["httponly"])
            self.assertEqual(response.cookies[name]["samesite"], "Lax")

    def test_login_response_matches_documentation(self):
        """The body contains the message and the basic user data."""
        response = self.client.post(
            self.url, {"username": "anna", "password": PASSWORD})
        self.assertEqual(response.json(), {
            "detail": "Login successfully!",
            "user": {"id": self.user.id, "username": "anna",
                     "email": "anna@example.com"},
        })

    def test_wrong_password_returns_401_with_generic_message(self):
        """Wrong credentials return 401 without details."""
        response = self.client.post(
            self.url, {"username": "anna", "password": "wrong"})
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(response.json()["detail"],
                         "Invalid username or password.")
        self.assertNotIn(ACCESS_COOKIE, response.cookies)

    def test_unknown_user_returns_same_message(self):
        """An unknown username gets the same generic error."""
        response = self.client.post(
            self.url, {"username": "ghost", "password": PASSWORD})
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(response.json()["detail"],
                         "Invalid username or password.")

    def test_login_ignores_case_of_username(self):
        """'ANNA' logs in the user 'anna'; the password stays exact."""
        response = self.client.post(
            self.url, {"username": "ANNA", "password": PASSWORD})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()["user"]["username"], "anna")
        response = self.client.post(
            self.url, {"username": "ANNA", "password": PASSWORD.upper()})
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_missing_fields_return_400(self):
        """Username and password are required."""
        response = self.client.post(self.url, {})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_login_works_with_stale_access_cookie(self):
        """An invalid old cookie does not block a new login."""
        self.client.cookies[ACCESS_COOKIE] = "broken-token"
        response = self.client.post(
            self.url, {"username": "anna", "password": PASSWORD})
        self.assertEqual(response.status_code, status.HTTP_200_OK)


class LoggedInTestCase(APITestCase):
    """Base class that logs a user in via the login endpoint."""

    def setUp(self):
        """Create and log in a user; cookies are kept by the client."""
        self.user = User.objects.create_user(
            "anna", "anna@example.com", PASSWORD)
        self.client.post(
            reverse("login"), {"username": "anna", "password": PASSWORD})
        self.access = self.client.cookies[ACCESS_COOKIE].value
        self.refresh = self.client.cookies[REFRESH_COOKIE].value


class LogoutTests(LoggedInTestCase):
    """POST /api/logout/"""

    url = reverse("logout")

    def test_logout_deletes_cookies(self):
        """Logout returns the message and expires both cookies."""
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()["detail"], (
            "Log-Out successfully! All Tokens will be deleted. "
            "Refresh token is now invalid."))
        for name in (ACCESS_COOKIE, REFRESH_COOKIE):
            self.assertEqual(response.cookies[name].value, "")

    def test_refresh_token_is_blacklisted(self):
        """The old refresh token can no longer be used."""
        self.client.post(self.url)
        self.client.cookies[REFRESH_COOKIE] = self.refresh
        response = self.client.post(reverse("token-refresh"))
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_access_token_is_blacklisted(self):
        """The old access token can no longer be used."""
        self.client.post(self.url)
        self.client.cookies[ACCESS_COOKIE] = self.access
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_logout_without_login_returns_401(self):
        """Logout requires authentication."""
        self.client.cookies.clear()
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_logout_without_refresh_cookie_still_works(self):
        """A missing refresh cookie does not break the logout."""
        del self.client.cookies[REFRESH_COOKIE]
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_logout_with_invalid_refresh_cookie_still_works(self):
        """An invalid refresh cookie does not break the logout."""
        self.client.cookies[REFRESH_COOKIE] = "broken-token"
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)


class TokenRefreshTests(LoggedInTestCase):
    """POST /api/token/refresh/"""

    url = reverse("token-refresh")

    def test_refresh_sets_new_access_cookie(self):
        """A valid refresh cookie returns 200 and a new access cookie."""
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json(), {"detail": "Token refreshed"})
        self.assertTrue(response.cookies[ACCESS_COOKIE]["httponly"])
        self.assertNotIn(REFRESH_COOKIE, response.cookies)

    def test_new_access_cookie_authenticates(self):
        """The refreshed access token works for protected routes."""
        self.client.post(self.url)
        new_access = self.client.cookies[ACCESS_COOKIE].value
        self.assertNotEqual(new_access, self.access)
        del self.client.cookies[REFRESH_COOKIE]
        response = self.client.post(reverse("logout"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_missing_refresh_cookie_returns_401(self):
        """Without a refresh cookie the request fails."""
        self.client.cookies.clear()
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_invalid_refresh_cookie_returns_401(self):
        """A manipulated refresh cookie is rejected."""
        self.client.cookies[REFRESH_COOKIE] = "broken-token"
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_access_token_is_not_accepted_as_refresh_token(self):
        """The access token cannot be used to refresh."""
        self.client.cookies[REFRESH_COOKIE] = self.access
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
