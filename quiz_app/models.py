"""Database models for quizzes and their questions."""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class Quiz(models.Model):
    """A quiz generated from one YouTube video and owned by one user."""

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="quizzes",
    )
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    video_url = models.URLField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name_plural = "quizzes"

    def __str__(self):
        """Return the quiz title."""
        return self.title


class Question(models.Model):
    """A multiple-choice question with four options and one answer."""

    quiz = models.ForeignKey(
        Quiz, on_delete=models.CASCADE, related_name="questions")
    question_title = models.CharField(max_length=500)
    question_options = models.JSONField(default=list)
    answer = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        """Return the question text."""
        return self.question_title

    def clean(self):
        """Ensure four distinct text options and an answer among them."""
        options = self.question_options
        is_text_list = isinstance(options, list) and all(
            isinstance(option, str) for option in options)
        if not is_text_list or len(set(options)) != settings.QUIZ_OPTION_COUNT:
            raise ValidationError({"question_options": (
                f"Enter exactly {settings.QUIZ_OPTION_COUNT} different "
                "options as a JSON list of strings.")})
        if self.answer not in options:
            raise ValidationError(
                {"answer": "The answer must be one of the options."})
