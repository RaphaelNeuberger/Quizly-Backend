"""
Helper functions for generating a quiz from a YouTube video.

Pipeline: yt-dlp downloads the audio track, Whisper (via FFmpeg)
transcribes it locally and Gemini Flash turns the transcript into a
quiz with ten questions and four answer options each.
"""

import json
import logging
import re
import tempfile
from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import yt_dlp
from django.conf import settings
from django.db import transaction
from django.utils.html import strip_tags
from google import genai
from google.genai import errors as genai_errors
from rest_framework.exceptions import ValidationError

from .api.exceptions import QuizGenerationFailed
from .models import Question, Quiz

logger = logging.getLogger(__name__)

YOUTUBE_HOSTS = {
    "youtube.com", "www.youtube.com", "m.youtube.com",
    "music.youtube.com", "youtu.be", "www.youtu.be",
}
VIDEO_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{11}$")
PATH_PREFIXES = ("shorts", "embed", "live", "v")
MAX_TRANSCRIPT_CHARS = 100_000
INVALID_URL_MESSAGE = "Please enter a valid YouTube video URL."
PROMPT_TEMPLATE = (
    "Create a multiple-choice quiz from the following video transcript.\n"
    "Write exactly {count} questions with exactly {options} different "
    "answer options each. Exactly one option is correct and the "
    "'answer' value must be identical to that option.\n"
    "Ask about the content of the video: facts, ideas and explanations a "
    "viewer should remember. Do not ask about the wording, word counts or "
    "how the speaker starts or ends. Refer to it as 'the video', never as "
    "'the transcript', also in the title and description.\n"
    "Write the quiz in the language of the transcript. Use plain text "
    "without HTML or Markdown.\n"
    "Return only JSON in this format:\n"
    '{{"title": "...", "description": "max. 150 characters", '
    '"questions": [{{"question_title": "...", '
    '"question_options": ["...", "...", "...", "..."], '
    '"answer": "..."}}]}}\n\n'
    "Transcript:\n{transcript}"
)


def extract_video_id(url):
    """Return the video id of a YouTube URL or None if there is none."""
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in ("http", "https") or host not in YOUTUBE_HOSTS:
        return None
    segments = [part for part in parsed.path.split("/") if part]
    if host.endswith("youtu.be"):
        candidate = segments[0] if segments else ""
    elif len(segments) == 2 and segments[0] in PATH_PREFIXES:
        candidate = segments[1]
    else:
        candidate = parse_qs(parsed.query).get("v", [""])[0]
    return candidate if VIDEO_ID_PATTERN.match(candidate) else None


def build_video_url(url):
    """Return the canonical watch URL or raise a validation error."""
    video_id = extract_video_id(url)
    if video_id is None:
        raise ValidationError(INVALID_URL_MESSAGE)
    return f"https://www.youtube.com/watch?v={video_id}"


def build_download_options(target_dir):
    """Return the yt-dlp options, including optional YouTube cookies."""
    options = {
        "format": "bestaudio/best",
        "outtmpl": str(Path(target_dir) / "%(id)s.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
    }
    if settings.YTDLP_COOKIE_FILE:
        options["cookiefile"] = settings.YTDLP_COOKIE_FILE
    if settings.YTDLP_COOKIES_FROM_BROWSER:
        options["cookiesfrombrowser"] = (settings.YTDLP_COOKIES_FROM_BROWSER,)
    return options


def check_video_length(info):
    """Reject live streams and videos above the configured length."""
    if info.get("is_live"):
        raise ValidationError({"url": ["Live streams are not supported."]})
    limit = settings.QUIZ_MAX_VIDEO_MINUTES
    if (info.get("duration") or 0) > limit * 60:
        raise ValidationError(
            {"url": [f"The video is longer than {limit} minutes."]})


def download_audio(video_url, target_dir):
    """Download the audio track of a video and return the file path."""
    options = build_download_options(target_dir)
    try:
        with yt_dlp.YoutubeDL(options) as downloader:
            info = downloader.extract_info(video_url, download=False)
            check_video_length(info)
            info = downloader.process_ie_result(info, download=True)
            return downloader.prepare_filename(info)
    except yt_dlp.utils.DownloadError as error:
        logger.warning("Download of %s failed: %s", video_url, error)
        raise ValidationError({"url": ["The video could not be loaded."]})


def generation_error(message, reason=""):
    """Log why the quiz generation failed and return the API error."""
    logger.error("Quiz generation failed: %s %s", message, reason)
    return QuizGenerationFailed(message)


@lru_cache(maxsize=1)
def load_whisper_model():
    """Load the Whisper model once and keep it in memory."""
    import whisper

    return whisper.load_model(settings.WHISPER_MODEL)


def transcribe_audio(audio_path):
    """Transcribe an audio file with Whisper and return the text."""
    try:
        result = load_whisper_model().transcribe(audio_path, fp16=False)
    except FileNotFoundError as error:
        raise generation_error("FFmpeg is not installed.", error)
    transcript = result.get("text", "").strip()
    if not transcript:
        raise ValidationError({"url": ["The video contains no speech."]})
    return transcript


def transcribe_video(video_url):
    """Download the audio of a video into a temp folder and transcribe it."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        audio_path = download_audio(video_url, folder)
        return transcribe_audio(audio_path)


def build_prompt(transcript):
    """Build the Gemini prompt that turns a transcript into a quiz."""
    return PROMPT_TEMPLATE.format(
        count=settings.QUIZ_QUESTION_COUNT,
        options=settings.QUIZ_OPTION_COUNT,
        transcript=transcript[:MAX_TRANSCRIPT_CHARS],
    )


def request_quiz_json(prompt):
    """Send the prompt to Gemini and return the raw JSON answer."""
    if not settings.GEMINI_API_KEY:
        raise generation_error("GEMINI_API_KEY is not configured.")
    client = genai.Client(api_key=settings.GEMINI_API_KEY)
    try:
        response = client.models.generate_content(
            model=settings.GEMINI_MODEL,
            contents=prompt,
            config={"response_mime_type": "application/json"},
        )
    except genai_errors.APIError as error:
        raise generation_error("The AI service is not reachable.", error)
    return response.text or ""


def is_valid_question(question):
    """Check the structure of one generated question."""
    if not isinstance(question, dict):
        return False
    options = question.get("question_options")
    if not isinstance(options, list) or not all(
            isinstance(option, str) and option.strip() for option in options):
        return False
    has_title = bool(str(question.get("question_title", "")).strip())
    four_options = len(set(options)) == settings.QUIZ_OPTION_COUNT
    return has_title and four_options and question.get("answer") in options


def is_valid_quiz(data):
    """Check the structure of the generated quiz."""
    if not isinstance(data, dict) or not str(data.get("title", "")).strip():
        return False
    questions = data.get("questions")
    if not isinstance(questions, list):
        return False
    right_count = len(questions) == settings.QUIZ_QUESTION_COUNT
    return right_count and all(map(is_valid_question, questions))


def parse_quiz_data(raw_json):
    """Parse and validate the quiz JSON returned by Gemini."""
    try:
        data = json.loads(raw_json)
    except json.JSONDecodeError as error:
        raise generation_error("The AI returned an invalid quiz.", error)
    if not is_valid_quiz(data):
        raise generation_error(
            "The AI returned an incomplete quiz.", raw_json[:300])
    return data


def clean_text(value, max_length=None):
    """Remove HTML tags and surrounding whitespace from a text."""
    text = strip_tags(str(value)).strip()
    return text[:max_length] if max_length else text


@transaction.atomic
def save_quiz(owner, video_url, data):
    """Store the generated quiz and its questions in the database."""
    quiz = Quiz.objects.create(
        owner=owner,
        title=clean_text(data["title"], 255),
        description=clean_text(data.get("description", "")),
        video_url=video_url,
    )
    for question in data["questions"]:
        save_question(quiz, question)
    return quiz


def save_question(quiz, question):
    """Store one generated question of a quiz."""
    Question.objects.create(
        quiz=quiz,
        question_title=clean_text(question["question_title"], 500),
        question_options=[clean_text(opt) for opt in question[
            "question_options"]],
        answer=clean_text(question["answer"]),
    )


def generate_quiz(owner, video_url):
    """Run the whole pipeline and return the saved quiz."""
    transcript = transcribe_video(video_url)
    raw_json = request_quiz_json(build_prompt(transcript))
    quiz_data = parse_quiz_data(raw_json)
    return save_quiz(owner, video_url, quiz_data)
