"""App configuration of the quiz app."""

from django.apps import AppConfig


class QuizAppConfig(AppConfig):
    """Quizzes generated from YouTube videos and their questions."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "quiz_app"
