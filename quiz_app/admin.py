"""Admin panel configuration for quizzes and questions."""

from django.contrib import admin

from .models import Question, Quiz


class QuestionInline(admin.StackedInline):
    """Edit the questions directly inside their quiz."""

    model = Question
    extra = 0
    fields = ["question_title", "question_options", "answer"]


@admin.register(Quiz)
class QuizAdmin(admin.ModelAdmin):
    """List, search and edit quizzes including their questions."""

    list_display = ["id", "title", "owner", "question_count", "created_at"]
    list_filter = ["created_at", "owner"]
    search_fields = ["title", "description", "owner__username"]
    readonly_fields = ["created_at", "updated_at"]
    inlines = [QuestionInline]

    @admin.display(description="Questions")
    def question_count(self, quiz):
        """Return the number of questions of the quiz."""
        return quiz.questions.count()


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):
    """List, search and edit single quiz questions."""

    list_display = ["id", "question_title", "answer", "quiz"]
    list_filter = ["quiz"]
    search_fields = ["question_title", "answer", "quiz__title"]
    readonly_fields = ["created_at", "updated_at"]
