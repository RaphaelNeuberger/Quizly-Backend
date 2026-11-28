"""Shared test data and helpers for the quiz tests."""

from django.contrib.auth.models import User

from quiz_app.models import Question, Quiz

PASSWORD = "Secure123pass"
VIDEO_URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


def build_quiz_data(question_count=10):
    """Return quiz data in the format Gemini is asked to produce."""
    return {
        "title": "Python Basics",
        "description": "A short quiz about Python.",
        "questions": [
            {
                "question_title": f"Question {number}?",
                "question_options": ["A", "B", "C", "D"],
                "answer": "A",
            }
            for number in range(1, question_count + 1)
        ],
    }


def create_user(username="anna"):
    """Create a user with the default test password."""
    return User.objects.create_user(
        username, f"{username}@example.com", PASSWORD)


def create_quiz(owner, title="Python Basics", question_count=2):
    """Create a quiz with simple questions for the given owner."""
    quiz = Quiz.objects.create(
        owner=owner, title=title, description="Desc", video_url=VIDEO_URL)
    for number in range(1, question_count + 1):
        Question.objects.create(
            quiz=quiz, question_title=f"Question {number}?",
            question_options=["A", "B", "C", "D"], answer="A")
    return quiz
