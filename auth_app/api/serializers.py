"""Serializers for registration and login."""

from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed

LOGIN_FAILED_MESSAGE = "Invalid username or password."


def find_stored_username(username):
    """Return the stored spelling of a username, ignoring the case."""
    user = User.objects.filter(username__iexact=username).first()
    return user.username if user else username


class RegistrationSerializer(serializers.ModelSerializer):
    """Validate the sign-up data and create a new user."""

    confirmed_password = serializers.CharField(write_only=True)

    class Meta:
        model = User
        fields = ["username", "email", "password", "confirmed_password"]
        extra_kwargs = {
            "password": {"write_only": True},
            "email": {"required": True, "allow_blank": False},
        }

    def validate_username(self, value):
        """Reject usernames that only differ in upper and lower case."""
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError(
                "A user with that username already exists.")
        return value

    def validate_email(self, value):
        """Normalise the e-mail address and make sure it is unused."""
        email = value.strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise serializers.ValidationError("Email is already in use.")
        return email

    def validate(self, attrs):
        """Check that both passwords match and are strong enough."""
        if attrs["password"] != attrs["confirmed_password"]:
            raise serializers.ValidationError(
                {"confirmed_password": "Passwords do not match."})
        try:
            validate_password(attrs["password"])
        except DjangoValidationError as error:
            raise serializers.ValidationError({"password": error.messages})
        return attrs

    def create(self, validated_data):
        """Create the user with a hashed password."""
        validated_data.pop("confirmed_password")
        return User.objects.create_user(**validated_data)


class LoginSerializer(serializers.Serializer):
    """Check username and password of an existing user."""

    username = serializers.CharField()
    password = serializers.CharField(write_only=True)

    def validate(self, attrs):
        """Return the user or fail with a generic error message."""
        username = find_stored_username(attrs["username"])
        user = authenticate(username=username, password=attrs["password"])
        if user is None:
            raise AuthenticationFailed(LOGIN_FAILED_MESSAGE)
        attrs["user"] = user
        return attrs


class UserSerializer(serializers.ModelSerializer):
    """Basic user data returned after the login."""

    class Meta:
        model = User
        fields = ["id", "username", "email"]
