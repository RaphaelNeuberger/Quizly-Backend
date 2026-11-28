"""Tests for the quiz generation pipeline and the models."""

import json
import sys
from unittest.mock import MagicMock, patch

import yt_dlp
from django.contrib.admin.sites import site
from django.core.exceptions import ValidationError as DjangoValidationError
from django.test import TestCase, override_settings
from google.genai import errors as genai_errors
from rest_framework.exceptions import ValidationError

from quiz_app import utils
from quiz_app.api.exceptions import QuizGenerationFailed
from quiz_app.models import Question, Quiz

from .helpers import VIDEO_URL, build_quiz_data, create_quiz, create_user

VIDEO_ID = "dQw4w9WgXcQ"


class VideoUrlTests(TestCase):
    """extract_video_id() and build_video_url()"""

    def test_supported_url_formats(self):
        """Watch, short, shorts, embed and mobile URLs are recognised."""
        urls = [
            f"https://www.youtube.com/watch?v={VIDEO_ID}&t=10s",
            f"https://youtube.com/watch?v={VIDEO_ID}",
            f"https://m.youtube.com/watch?v={VIDEO_ID}",
            f"https://youtu.be/{VIDEO_ID}?si=abc",
            f"https://www.youtube.com/shorts/{VIDEO_ID}",
            f"https://www.youtube.com/embed/{VIDEO_ID}",
            f" http://www.youtube.com/watch?v={VIDEO_ID} ",
        ]
        for url in urls:
            self.assertEqual(utils.extract_video_id(url), VIDEO_ID, url)

    def test_invalid_urls_are_rejected(self):
        """Foreign hosts, missing or malformed ids return None."""
        urls = [
            f"https://vimeo.com/watch?v={VIDEO_ID}",
            "https://www.youtube.com/watch?v=short",
            "https://www.youtube.com/",
            "https://youtu.be/",
            f"ftp://youtube.com/watch?v={VIDEO_ID}",
            f"https://evil.com/?u=youtube.com/watch?v={VIDEO_ID}",
        ]
        for url in urls:
            self.assertIsNone(utils.extract_video_id(url), url)

    def test_build_video_url(self):
        """A valid URL is turned into the canonical watch URL."""
        url = utils.build_video_url(f"https://youtu.be/{VIDEO_ID}")
        self.assertEqual(url, VIDEO_URL)

    def test_build_video_url_raises_for_invalid_url(self):
        """An invalid URL raises a validation error."""
        with self.assertRaises(ValidationError):
            utils.build_video_url("https://example.com")


class DownloadAndTranscribeTests(TestCase):
    """download_audio(), transcribe_audio() and transcribe_video()"""

    @patch("quiz_app.utils.yt_dlp.YoutubeDL")
    def test_download_returns_file_path(self, youtube_dl):
        """The prepared file name of the download is returned."""
        downloader = youtube_dl.return_value.__enter__.return_value
        downloader.extract_info.return_value = {"duration": 60}
        downloader.prepare_filename.return_value = "/tmp/audio.webm"
        path = utils.download_audio(VIDEO_URL, "/tmp")
        self.assertEqual(path, "/tmp/audio.webm")
        downloader.process_ie_result.assert_called_once()
        options = youtube_dl.call_args.args[0]
        self.assertEqual(options["format"], "bestaudio/best")
        self.assertTrue(options["noplaylist"])

    @override_settings(QUIZ_MAX_VIDEO_MINUTES=30)
    @patch("quiz_app.utils.yt_dlp.YoutubeDL")
    def test_long_video_is_rejected_before_download(self, youtube_dl):
        """Videos above the limit return 400 and are not downloaded."""
        downloader = youtube_dl.return_value.__enter__.return_value
        downloader.extract_info.return_value = {"duration": 31 * 60}
        with self.assertRaisesMessage(ValidationError, "30 minutes"):
            utils.download_audio(VIDEO_URL, "/tmp")
        downloader.process_ie_result.assert_not_called()

    def test_live_stream_is_rejected(self):
        """Live streams have no fixed length and are rejected."""
        with self.assertRaisesMessage(ValidationError, "Live streams"):
            utils.check_video_length({"is_live": True})

    def test_video_without_duration_is_accepted(self):
        """A missing duration does not block the download."""
        utils.check_video_length({})

    def test_download_options_without_cookies(self):
        """By default no cookies are passed to yt-dlp."""
        options = utils.build_download_options("/tmp")
        self.assertNotIn("cookiefile", options)
        self.assertNotIn("cookiesfrombrowser", options)

    @override_settings(YTDLP_COOKIE_FILE="cookies.txt",
                       YTDLP_COOKIES_FROM_BROWSER="firefox")
    def test_download_options_with_cookies(self):
        """Configured cookies are passed to yt-dlp."""
        options = utils.build_download_options("/tmp")
        self.assertEqual(options["cookiefile"], "cookies.txt")
        self.assertEqual(options["cookiesfrombrowser"], ("firefox",))

    @patch("quiz_app.utils.yt_dlp.YoutubeDL")
    def test_download_error_raises_validation_error(self, youtube_dl):
        """Unavailable videos lead to a 400 validation error."""
        downloader = youtube_dl.return_value.__enter__.return_value
        downloader.extract_info.side_effect = yt_dlp.utils.DownloadError(
            "not a bot")
        with self.assertLogs("quiz_app.utils", "WARNING") as logs:
            with self.assertRaises(ValidationError):
                utils.download_audio(VIDEO_URL, "/tmp")
        self.assertIn("not a bot", logs.output[0])

    @patch("quiz_app.utils.load_whisper_model")
    def test_transcribe_returns_text(self, load_model):
        """The Whisper text is returned without surrounding spaces."""
        load_model.return_value.transcribe.return_value = {"text": " Hi "}
        self.assertEqual(utils.transcribe_audio("audio.webm"), "Hi")

    @patch("quiz_app.utils.load_whisper_model")
    def test_empty_transcript_raises_validation_error(self, load_model):
        """Videos without speech are rejected."""
        load_model.return_value.transcribe.return_value = {"text": " "}
        with self.assertRaises(ValidationError):
            utils.transcribe_audio("audio.webm")

    @patch("quiz_app.utils.load_whisper_model")
    def test_missing_ffmpeg_raises_clear_error(self, load_model):
        """Without FFmpeg a clear 500 error is raised."""
        load_model.return_value.transcribe.side_effect = FileNotFoundError
        with self.assertRaisesMessage(QuizGenerationFailed, "FFmpeg"):
            utils.transcribe_audio("audio.webm")

    @patch("quiz_app.utils.transcribe_audio", return_value="Text")
    @patch("quiz_app.utils.download_audio", return_value="audio.webm")
    def test_transcribe_video(self, download, transcribe):
        """The video is downloaded into a temp folder and transcribed."""
        self.assertEqual(utils.transcribe_video(VIDEO_URL), "Text")
        download.assert_called_once()
        transcribe.assert_called_once_with("audio.webm")

    @override_settings(WHISPER_MODEL="tiny")
    @patch.dict("sys.modules", {"whisper": MagicMock()})
    def test_load_whisper_model_uses_setting(self):
        """The configured Whisper model is loaded once."""
        utils.load_whisper_model.cache_clear()
        utils.load_whisper_model()
        utils.load_whisper_model()
        sys.modules["whisper"].load_model.assert_called_once_with("tiny")
        utils.load_whisper_model.cache_clear()


class GeminiTests(TestCase):
    """build_prompt(), request_quiz_json() and parse_quiz_data()"""

    def test_prompt_contains_transcript_and_rules(self):
        """The prompt asks for 10 questions with 4 options as JSON."""
        prompt = utils.build_prompt("My transcript")
        self.assertIn("My transcript", prompt)
        self.assertIn("exactly 10 questions", prompt)
        self.assertIn("exactly 4 different", prompt)
        self.assertIn('{"title": "...", ', prompt)

    def test_prompt_asks_for_content_questions(self):
        """Questions are about the content and call it 'the video'."""
        prompt = utils.build_prompt("My transcript")
        self.assertIn("Ask about the content of the video", prompt)
        self.assertIn("never as 'the transcript'", prompt)

    @override_settings(GEMINI_API_KEY="")
    def test_missing_api_key_raises(self):
        """Without an API key the generation fails with 500."""
        with self.assertRaises(QuizGenerationFailed):
            utils.request_quiz_json("prompt")

    @override_settings(GEMINI_API_KEY="key", GEMINI_MODEL="flash-model")
    @patch("quiz_app.utils.genai.Client")
    def test_request_returns_response_text(self, client):
        """The JSON text of the Gemini answer is returned."""
        generate = client.return_value.models.generate_content
        generate.return_value.text = '{"a": 1}'
        self.assertEqual(utils.request_quiz_json("prompt"), '{"a": 1}')
        client.assert_called_once_with(api_key="key")
        self.assertEqual(generate.call_args.kwargs["model"], "flash-model")

    @override_settings(GEMINI_API_KEY="key")
    @patch("quiz_app.utils.genai.Client")
    def test_api_error_raises(self, client):
        """Errors of the Gemini API are turned into a 500 error."""
        generate = client.return_value.models.generate_content
        generate.side_effect = genai_errors.APIError(503, {})
        with self.assertRaises(QuizGenerationFailed):
            utils.request_quiz_json("prompt")

    @override_settings(GEMINI_API_KEY="key")
    @patch("quiz_app.utils.genai.Client")
    def test_api_error_reason_is_logged(self, client):
        """The original Gemini error is written to the server log."""
        generate = client.return_value.models.generate_content
        generate.side_effect = genai_errors.APIError(
            404, {"error": {"message": "model not available"}})
        with self.assertLogs("quiz_app.utils", "ERROR") as logs:
            with self.assertRaises(QuizGenerationFailed):
                utils.request_quiz_json("prompt")
        self.assertIn("model not available", logs.output[0])

    def test_parse_valid_quiz(self):
        """Valid JSON with ten complete questions is accepted."""
        data = utils.parse_quiz_data(json.dumps(build_quiz_data()))
        self.assertEqual(len(data["questions"]), 10)

    def test_parse_invalid_json_raises(self):
        """Broken JSON is rejected."""
        with self.assertRaises(QuizGenerationFailed):
            utils.parse_quiz_data("not json")

    def test_parse_incomplete_quiz_raises(self):
        """Wrong structures are rejected."""
        for data in self.invalid_quizzes():
            with self.assertRaises(QuizGenerationFailed, msg=data):
                utils.parse_quiz_data(json.dumps(data))

    def invalid_quizzes(self):
        """Return quiz structures that must be rejected."""
        no_title = {**build_quiz_data(), "title": " "}
        no_list = {**build_quiz_data(), "questions": "none"}
        wrong_answer = build_quiz_data()
        wrong_answer["questions"][0]["answer"] = "E"
        duplicate = build_quiz_data()
        duplicate["questions"][1]["question_options"] = ["A", "A", "B", "C"]
        not_dict = build_quiz_data()
        not_dict["questions"][2] = "question"
        empty_option = build_quiz_data()
        empty_option["questions"][3]["question_options"][3] = ""
        return [[], no_title, no_list, build_quiz_data(9), wrong_answer,
                duplicate, not_dict, empty_option]


class SaveQuizTests(TestCase):
    """save_quiz() and generate_quiz()"""

    def setUp(self):
        """Create the quiz owner."""
        self.user = create_user()

    def test_save_quiz_cleans_and_stores_data(self):
        """Quiz and questions are stored without HTML."""
        data = build_quiz_data()
        data["description"] = "<i>Intro</i>"
        data["questions"][0]["question_options"][0] = "<b>A</b>"
        quiz = utils.save_quiz(self.user, VIDEO_URL, data)
        self.assertEqual(quiz.description, "Intro")
        self.assertEqual(quiz.questions.count(), 10)
        self.assertEqual(quiz.questions.first().question_options[0], "A")

    def test_long_title_is_shortened(self):
        """Titles longer than the field are cut to 255 characters."""
        data = {**build_quiz_data(), "title": "T" * 300}
        quiz = utils.save_quiz(self.user, VIDEO_URL, data)
        self.assertEqual(len(quiz.title), 255)

    @patch("quiz_app.utils.request_quiz_json")
    @patch("quiz_app.utils.transcribe_video", return_value="Transcript")
    def test_generate_quiz_runs_pipeline(self, transcribe, gemini):
        """The pipeline transcribes, asks Gemini and saves the quiz."""
        gemini.return_value = json.dumps(build_quiz_data())
        quiz = utils.generate_quiz(self.user, VIDEO_URL)
        self.assertEqual(quiz.video_url, VIDEO_URL)
        self.assertIn("Transcript", gemini.call_args.args[0])


class ModelAndAdminTests(TestCase):
    """Model validation, string output and admin registration."""

    def setUp(self):
        """Create a quiz with two questions."""
        self.quiz = create_quiz(create_user())
        self.question = self.quiz.questions.first()

    def test_string_representations(self):
        """Quiz and question show their titles."""
        self.assertEqual(str(self.quiz), "Python Basics")
        self.assertEqual(str(self.question), "Question 1?")

    def test_valid_question_passes_clean(self):
        """Four different options with a matching answer are valid."""
        self.question.full_clean()

    def test_invalid_options_fail_clean(self):
        """Wrong option lists are rejected in the admin panel."""
        for options in [["A", "B"], ["A", "A", "B", "C"], "A,B,C,D",
                        ["A", "B", "C", 4]]:
            self.question.question_options = options
            with self.assertRaises(DjangoValidationError, msg=options):
                self.question.clean()

    def test_answer_must_be_an_option(self):
        """The answer has to be one of the options."""
        self.question.answer = "E"
        with self.assertRaises(DjangoValidationError):
            self.question.clean()

    def test_admin_registers_quiz_and_question(self):
        """Quizzes and single questions are editable in the admin."""
        self.assertIn(Quiz, site._registry)
        self.assertIn(Question, site._registry)
        self.assertEqual(site._registry[Quiz].question_count(self.quiz), 2)
