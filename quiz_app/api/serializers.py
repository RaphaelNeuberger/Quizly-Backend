"""Serializers for quizzes and questions."""

from rest_framework import serializers

from quiz_app.models import Question, Quiz
from quiz_app.utils import build_video_url, clean_text

QUESTION_FIELDS = ["id", "question_title", "question_options", "answer"]
QUIZ_FIELDS = [
    "id", "title", "description", "created_at", "updated_at",
    "video_url", "questions",
]


class QuestionSerializer(serializers.ModelSerializer):
    """Question as shown in quiz lists and details."""

    class Meta:
        model = Question
        fields = QUESTION_FIELDS


class QuestionWithTimestampsSerializer(serializers.ModelSerializer):
    """Question including timestamps, returned after creating a quiz."""

    class Meta:
        model = Question
        fields = QUESTION_FIELDS + ["created_at", "updated_at"]


class QuizSerializer(serializers.ModelSerializer):
    """Quiz with its questions; only title and description are editable."""

    questions = QuestionSerializer(many=True, read_only=True)

    class Meta:
        model = Quiz
        fields = QUIZ_FIELDS
        read_only_fields = ["id", "created_at", "updated_at", "video_url"]

    def validate_title(self, value):
        """Strip HTML from the title and reject an empty one."""
        title = clean_text(value)
        if not title:
            raise serializers.ValidationError("Title may not be blank.")
        return title

    def validate_description(self, value):
        """Strip HTML from the description."""
        return clean_text(value)


class QuizCreatedSerializer(QuizSerializer):
    """Newly created quiz including the timestamps of its questions."""

    questions = QuestionWithTimestampsSerializer(many=True, read_only=True)


class QuizCreateSerializer(serializers.Serializer):
    """Validate the YouTube URL a new quiz is generated from."""

    url = serializers.URLField()

    def validate_url(self, value):
        """Return the canonical YouTube watch URL."""
        return build_video_url(value)
