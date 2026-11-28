"""Object permissions of the quiz app."""

from rest_framework.permissions import BasePermission


class IsQuizOwner(BasePermission):
    """Allow access only to the user who created the quiz."""

    message = "You do not have permission to access this quiz."

    def has_object_permission(self, request, view, obj):
        """Return True if the requesting user owns the quiz."""
        return obj.owner_id == request.user.id
