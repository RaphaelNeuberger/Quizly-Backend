"""Views for creating, listing, updating and deleting quizzes."""

from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from quiz_app.models import Quiz
from quiz_app.utils import generate_quiz

from .permissions import IsQuizOwner
from .serializers import (
    QuizCreatedSerializer,
    QuizCreateSerializer,
    QuizSerializer,
)


class QuizListCreateView(generics.ListCreateAPIView):
    """List the user's quizzes or generate a new one from a YouTube URL."""

    serializer_class = QuizSerializer

    def get_queryset(self):
        """Return only the quizzes of the requesting user."""
        return Quiz.objects.filter(
            owner=self.request.user).prefetch_related("questions")

    def create(self, request, *args, **kwargs):
        """Generate, store and return a quiz for the given video URL."""
        serializer = QuizCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        quiz = generate_quiz(request.user, serializer.validated_data["url"])
        return Response(QuizCreatedSerializer(quiz).data,
                        status=status.HTTP_201_CREATED)


class QuizDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, partially update or delete one quiz of the user."""

    queryset = Quiz.objects.prefetch_related("questions")
    serializer_class = QuizSerializer
    permission_classes = [IsAuthenticated, IsQuizOwner]
    http_method_names = ["get", "patch", "delete", "head", "options"]
