"""Custom API exceptions of the quiz app."""

from rest_framework import status
from rest_framework.exceptions import APIException


class QuizGenerationFailed(APIException):
    """Raised when the AI pipeline cannot create a quiz."""

    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
    default_detail = "The quiz could not be generated."
    default_code = "quiz_generation_failed"
