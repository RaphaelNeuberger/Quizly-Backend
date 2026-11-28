"""Tests for the quiz endpoints."""

import json
from unittest.mock import patch

from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from quiz_app.api.exceptions import QuizGenerationFailed
from quiz_app.models import Question, Quiz

from .helpers import (
    PASSWORD,
    VIDEO_URL,
    build_quiz_data,
    create_quiz,
    create_user,
)

QUIZ_KEYS = {"id", "title", "description", "created_at", "updated_at",
             "video_url", "questions"}
QUESTION_KEYS = {"id", "question_title", "question_options", "answer"}


class QuizApiTestCase(APITestCase):
    """Log in a user through the login endpoint before each test."""

    def setUp(self):
        """Create the owner, a second user and log the owner in."""
        self.user = create_user("anna")
        self.other_user = create_user("bob")
        self.client.post(
            reverse("login"), {"username": "anna", "password": PASSWORD})


@patch("quiz_app.utils.request_quiz_json")
@patch("quiz_app.utils.transcribe_video", return_value="Transcript text")
class QuizCreateTests(QuizApiTestCase):
    """POST /api/quizzes/"""

    url = reverse("quiz-list")

    def post_url(self, mock_gemini, url=VIDEO_URL, quiz_data=None):
        """Send a create request with a mocked Gemini answer."""
        mock_gemini.return_value = json.dumps(quiz_data or build_quiz_data())
        return self.client.post(self.url, {"url": url}, format="json")

    def test_create_returns_201_with_documented_fields(self, _, gemini):
        """The created quiz is returned with all documented fields."""
        response = self.post_url(gemini)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        data = response.json()
        self.assertEqual(set(data), QUIZ_KEYS)
        self.assertEqual(data["video_url"], VIDEO_URL)
        self.assertEqual(len(data["questions"]), 10)
        self.assertEqual(set(data["questions"][0]),
                         QUESTION_KEYS | {"created_at", "updated_at"})

    def test_timestamps_are_utc_with_z(self, _, gemini):
        """All timestamps end with "Z" like in the documentation."""
        data = self.post_url(gemini).json()
        self.assertTrue(data["created_at"].endswith("Z"))
        self.assertTrue(data["updated_at"].endswith("Z"))
        self.assertTrue(data["questions"][0]["created_at"].endswith("Z"))

    def test_quiz_is_stored_for_user(self, _, gemini):
        """The quiz and its ten questions are saved for the user."""
        self.post_url(gemini)
        quiz = Quiz.objects.get()
        self.assertEqual(quiz.owner, self.user)
        self.assertEqual(quiz.questions.count(), 10)

    def test_short_url_is_normalised(self, transcribe, gemini):
        """youtu.be links are stored as canonical watch URLs."""
        response = self.post_url(gemini, url="https://youtu.be/dQw4w9WgXcQ")
        self.assertEqual(response.json()["video_url"], VIDEO_URL)
        transcribe.assert_called_once_with(VIDEO_URL)

    def test_html_from_ai_is_removed(self, _, gemini):
        """HTML in the generated text is stripped before saving."""
        quiz_data = build_quiz_data()
        quiz_data["title"] = "<script>alert(1)</script>Python"
        response = self.post_url(gemini, quiz_data=quiz_data)
        self.assertEqual(response.json()["title"], "alert(1)Python")

    def test_non_youtube_url_returns_400(self, transcribe, gemini):
        """Only YouTube URLs are accepted."""
        response = self.post_url(gemini, url="https://vimeo.com/123")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("url", response.json())
        transcribe.assert_not_called()

    def test_missing_url_returns_400(self, _, gemini):
        """The url field is required."""
        response = self.client.post(self.url, {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_invalid_ai_answer_returns_500(self, _, gemini):
        """An incomplete AI answer does not create a quiz."""
        response = self.post_url(gemini, quiz_data=build_quiz_data(3))
        self.assertEqual(response.status_code,
                         status.HTTP_500_INTERNAL_SERVER_ERROR)
        self.assertFalse(Quiz.objects.exists())

    def test_ai_failure_returns_500(self, _, gemini):
        """Errors of the AI service are reported as 500."""
        gemini.side_effect = QuizGenerationFailed()
        response = self.client.post(
            self.url, {"url": VIDEO_URL}, format="json")
        self.assertEqual(response.status_code,
                         status.HTTP_500_INTERNAL_SERVER_ERROR)
        self.assertIn("detail", response.json())

    def test_unauthenticated_returns_401(self, transcribe, gemini):
        """Creating a quiz requires authentication."""
        self.client.cookies.clear()
        response = self.client.post(
            self.url, {"url": VIDEO_URL}, format="json")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        transcribe.assert_not_called()


class QuizListTests(QuizApiTestCase):
    """GET /api/quizzes/"""

    url = reverse("quiz-list")

    def test_list_returns_only_own_quizzes(self):
        """Quizzes of other users are not listed."""
        own_quiz = create_quiz(self.user)
        create_quiz(self.other_user, title="Foreign")
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual([quiz["id"] for quiz in response.json()],
                         [own_quiz.id])

    def test_list_matches_documented_format(self):
        """Each quiz has the documented fields and nested questions."""
        create_quiz(self.user)
        quiz = self.client.get(self.url).json()[0]
        self.assertEqual(set(quiz), QUIZ_KEYS)
        self.assertEqual(set(quiz["questions"][0]), QUESTION_KEYS)
        self.assertIsInstance(quiz["questions"][0]["question_options"], list)
        self.assertTrue(quiz["created_at"].endswith("Z"))

    def test_newest_quiz_comes_first(self):
        """Quizzes are ordered by creation date, newest first."""
        first = create_quiz(self.user, title="First")
        second = create_quiz(self.user, title="Second")
        ids = [quiz["id"] for quiz in self.client.get(self.url).json()]
        self.assertEqual(ids, [second.id, first.id])

    def test_empty_list(self):
        """A new user gets an empty list."""
        self.assertEqual(self.client.get(self.url).json(), [])

    def test_unauthenticated_returns_401(self):
        """Listing requires authentication."""
        self.client.cookies.clear()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


class QuizDetailTests(QuizApiTestCase):
    """GET, PATCH and DELETE /api/quizzes/{id}/"""

    def setUp(self):
        """Create one quiz of the user and one of another user."""
        super().setUp()
        self.quiz = create_quiz(self.user)
        self.foreign_quiz = create_quiz(self.other_user, title="Foreign")

    def detail_url(self, quiz_id):
        """Return the detail URL of a quiz."""
        return reverse("quiz-detail", args=[quiz_id])

    def test_get_own_quiz(self):
        """The owner gets the quiz with all fields."""
        response = self.client.get(self.detail_url(self.quiz.id))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(set(response.json()), QUIZ_KEYS)
        self.assertEqual(len(response.json()["questions"]), 2)

    def test_get_foreign_quiz_returns_403(self):
        """Quizzes of other users are forbidden."""
        response = self.client.get(self.detail_url(self.foreign_quiz.id))
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_get_missing_quiz_returns_404(self):
        """Unknown ids return 404."""
        response = self.client.get(self.detail_url(9999))
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_get_unauthenticated_returns_401(self):
        """Details require authentication."""
        self.client.cookies.clear()
        response = self.client.get(self.detail_url(self.quiz.id))
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_patch_updates_title_and_description(self):
        """Title and description can be changed and are saved."""
        response = self.client.patch(self.detail_url(self.quiz.id), {
            "title": "New title", "description": "New description",
        }, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()["title"], "New title")
        self.quiz.refresh_from_db()
        self.assertEqual(self.quiz.description, "New description")

    def test_patch_single_field(self):
        """A partial update keeps the other fields."""
        response = self.client.patch(self.detail_url(self.quiz.id), {
            "title": "Only title"}, format="json")
        self.assertEqual(response.json()["description"], "Desc")
        self.assertEqual(set(response.json()), QUIZ_KEYS)

    def test_patch_ignores_read_only_fields(self):
        """The video URL cannot be changed."""
        self.client.patch(self.detail_url(self.quiz.id), {
            "video_url": "https://example.com"}, format="json")
        self.quiz.refresh_from_db()
        self.assertEqual(self.quiz.video_url, VIDEO_URL)

    def test_patch_blank_title_returns_400(self):
        """An empty title (also after stripping HTML) is rejected."""
        for title in ["", "   ", "<b></b>"]:
            response = self.client.patch(self.detail_url(self.quiz.id), {
                "title": title}, format="json")
            self.assertEqual(response.status_code, 400, title)

    def test_patch_strips_html(self):
        """HTML tags are removed from title and description."""
        response = self.client.patch(self.detail_url(self.quiz.id), {
            "title": "<img src=x onerror=alert(1)>Safe",
            "description": "<b>bold</b>"}, format="json")
        self.assertEqual(response.json()["title"], "Safe")
        self.assertEqual(response.json()["description"], "bold")

    def test_patch_foreign_quiz_returns_403(self):
        """Quizzes of other users cannot be changed."""
        response = self.client.patch(self.detail_url(self.foreign_quiz.id), {
            "title": "Hacked"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.foreign_quiz.refresh_from_db()
        self.assertEqual(self.foreign_quiz.title, "Foreign")

    def test_patch_missing_quiz_returns_404(self):
        """Unknown ids return 404 on update."""
        response = self.client.patch(
            self.detail_url(9999), {"title": "X"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_put_is_not_allowed(self):
        """Only partial updates are supported."""
        response = self.client.put(
            self.detail_url(self.quiz.id), {"title": "X"}, format="json")
        self.assertEqual(response.status_code,
                         status.HTTP_405_METHOD_NOT_ALLOWED)

    def test_delete_removes_quiz_and_questions(self):
        """Deleting returns 204 and removes all questions."""
        response = self.client.delete(self.detail_url(self.quiz.id))
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Quiz.objects.filter(id=self.quiz.id).exists())
        self.assertFalse(Question.objects.filter(quiz_id=self.quiz.id))

    def test_delete_foreign_quiz_returns_403(self):
        """Quizzes of other users cannot be deleted."""
        response = self.client.delete(self.detail_url(self.foreign_quiz.id))
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(Quiz.objects.filter(
            id=self.foreign_quiz.id).exists())

    def test_delete_missing_quiz_returns_404(self):
        """Unknown ids return 404 on delete."""
        response = self.client.delete(self.detail_url(9999))
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_delete_unauthenticated_returns_401(self):
        """Deleting requires authentication."""
        self.client.cookies.clear()
        response = self.client.delete(self.detail_url(self.quiz.id))
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
