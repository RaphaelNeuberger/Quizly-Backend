# Quizly Backend

REST API for **Quizly**, a quiz app that turns any YouTube video into a
multiple-choice quiz. The backend downloads the audio track with
**yt-dlp**, transcribes it locally with **Whisper AI** and lets
**Gemini Flash** create a quiz with 10 questions and 4 answer options each.

Built with **Django** and the **Django REST Framework**. Authentication uses
**JWT stored in HttpOnly cookies**.

The frontend is **not** part of this repository. It is provided by the
Developer Akademie: <https://github.com/Developer-Akademie-Backendkurs/project.Quizly>

## Requirements

| Tool | Why |
| --- | --- |
| Python 3.10 – 3.12 | Whisper and PyTorch do not support newer versions everywhere yet |
| **FFmpeg (installed globally, available in `PATH`)** | **Required by Whisper** to read the audio files |
| Deno (recommended) | JavaScript runtime that yt-dlp uses for YouTube |
| Gemini API key | Free key from <https://aistudio.google.com/apikey> |

> **FFmpeg is mandatory.** Without it Whisper cannot transcribe the audio
> and every quiz generation fails.

Install FFmpeg (and Deno):

```bash
# Windows
winget install Gyan.FFmpeg
winget install DenoLand.Deno
# macOS
brew install ffmpeg deno
# Debian / Ubuntu
sudo apt install ffmpeg
curl -fsSL https://deno.land/install.sh | sh
```

Open a **new** terminal afterwards and check the installation with
`ffmpeg -version`.

## Tech stack

- Django 5.2 LTS, Django REST Framework
- djangorestframework-simplejwt (JWT, token blacklist)
- django-cors-headers (the frontend runs on a different port)
- yt-dlp (YouTube audio download)
- openai-whisper (local speech-to-text)
- google-genai (Gemini Flash)
- SQLite (local development)

## Quick start

```bash
# 1. Clone the repository
git clone https://github.com/RaphaelNeuberger/Quizly-Backend.git
cd Quizly-Backend

# 2. Create and activate a virtual environment
python -m venv env
# Windows
env\Scripts\activate
# macOS / Linux
source env/bin/activate

# 3. Install the dependencies
pip install -r requirements.txt

# 4. Create your environment file and add your Gemini API key
cp .env.example .env

# 5. Create the database
python manage.py migrate

# 6. Optional: create an admin account for the admin panel
python manage.py createsuperuser

# 7. Start the server
python manage.py runserver
```

The API is now available at <http://127.0.0.1:8000/api/> and the admin
panel at <http://127.0.0.1:8000/admin/>.

> **Windows:** if `pip install` fails with "No such file or directory" inside
> `torch\include`, the path is too long. Enable
> [long paths](https://pip.pypa.io/warnings/enable-long-paths) or create
> the virtual environment in a short folder (e.g. `C:\venvs\quizly`).

### Frontend

1. Clone the [frontend repository](https://github.com/Developer-Akademie-Backendkurs/project.Quizly).
2. Open it in VS Code and start it with **Live Server** (port 5500).
3. Open <http://127.0.0.1:5500/pages/login.html>.

Use `127.0.0.1` (not `localhost`) for the frontend as well, so that the
browser sends the cookies to the API.

## Environment variables

All values are read from `.env` (see `.env.example`).

| Variable | Default | Description |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | development key | Secret key, **must** be changed in production |
| `DJANGO_DEBUG` | `True` | Debug mode |
| `DJANGO_ALLOWED_HOSTS` | `127.0.0.1,localhost` | Comma-separated host names |
| `DJANGO_CORS_ALLOWED_ORIGINS` | `http://127.0.0.1:5500,http://localhost:5500` | Frontend origins allowed to send cookies |
| `JWT_COOKIE_SECURE` | `False` | Set to `True` when running on HTTPS |
| `GEMINI_API_KEY` | – | Your Gemini API key (required for quiz generation) |
| `GEMINI_MODEL` | `gemini-3.8-flash` | Gemini Flash model name |
| `WHISPER_MODEL` | `base` | Whisper model (`tiny`, `base`, `small`, `medium`, `large`) |
| `QUIZ_MAX_VIDEO_MINUTES` | `30` | Longer videos and live streams are rejected with `400` |
| `YTDLP_COOKIE_FILE` | – | Optional path to an exported YouTube `cookies.txt` |
| `YTDLP_COOKIES_FROM_BROWSER` | – | Optional browser to read YouTube cookies from (e.g. `firefox`) |

The two cookie settings are only needed if YouTube answers with
*"Sign in to confirm you're not a bot"* (this happens on some networks).

## Authentication

- `POST /api/login/` sets the `access_token` (30 minutes) and the
  `refresh_token` (1 day) as **HttpOnly cookies** (`SameSite=Lax`).
- Every protected request is authenticated with the `access_token` cookie.
  The frontend never reads the tokens.
- `POST /api/token/refresh/` issues a new `access_token` cookie from the
  `refresh_token` cookie.
- `POST /api/logout/` puts the refresh **and** the access token on a
  blacklist and deletes both cookies. Old tokens can no longer be used.

## API overview

| Method | Endpoint | Description | Auth |
| --- | --- | --- | --- |
| POST | `/api/register/` | Register (`username`, `email`, `password`, `confirmed_password`) | – |
| POST | `/api/login/` | Log in and set the JWT cookies | – |
| POST | `/api/logout/` | Log out and blacklist all tokens | ✓ |
| POST | `/api/token/refresh/` | New access token from the refresh cookie | refresh cookie |
| POST | `/api/quizzes/` | Generate a quiz from a YouTube URL (`url`) | ✓ |
| GET | `/api/quizzes/` | List all quizzes of the user (newest first) | ✓ |
| GET | `/api/quizzes/{id}/` | Get one quiz with its questions | owner |
| PATCH | `/api/quizzes/{id}/` | Update `title` and/or `description` | owner |
| DELETE | `/api/quizzes/{id}/` | Delete a quiz and all its questions | owner |

Accessing a quiz of another user returns `403`, an unknown id `404`.
All timestamps are returned in UTC (`2025-07-29T12:34:56.789Z`).

Full documentation:
<https://cdn.developerakademie.com/courses/Backend/EndpointDoku/index.html?name=quizly>

### Quiz generation

1. The URL is validated and normalised to
   `https://www.youtube.com/watch?v=<id>` (`youtu.be`, Shorts and embed links
   are accepted).
2. yt-dlp downloads the audio track into a temporary folder.
3. Whisper transcribes the audio locally (the model is downloaded on the
   first run and then kept in memory).
4. Gemini Flash turns the transcript into a quiz (JSON).
5. The answer is validated (10 questions, 4 different options, the answer
   is one of the options), HTML is removed and the quiz is saved.

Generating a quiz takes from a few seconds up to some minutes, depending on
the video length and the Whisper model.

### Troubleshooting

The frontend only shows *"Error generating quiz"*. The exact reason is
printed in the terminal of the Django server (and returned in the API
response):

| Message | Solution |
| --- | --- |
| `Sign in to confirm you're not a bot` | Disconnect your VPN or switch the network. If it still happens, set `YTDLP_COOKIE_FILE` |
| `FFmpeg is not installed.` | Install FFmpeg and open a **new** terminal (restart VS Code) |
| `The AI service is not reachable.` | Check `GEMINI_API_KEY` and `GEMINI_MODEL` (the original Gemini error is logged) |

## Admin panel

Quizzes and single questions can be listed, searched and edited at
`/admin/`. Questions can also be edited directly inside their quiz. The
options are stored as a JSON list, e.g. `["A", "B", "C", "D"]`; the panel
checks that there are four different options and that the answer is one
of them.

## Project structure

```
core/                Project settings and root URLs
auth_app/
  api/               Serializers, views and URLs for the auth endpoints
  authentication.py  JWT authentication via the access_token cookie
  utils.py           Cookie and blacklist helpers
quiz_app/
  api/               Serializers, views, URLs, permissions, exceptions
  models.py          Quiz and Question
  admin.py           Admin panel configuration
  utils.py           yt-dlp → Whisper → Gemini pipeline
```

## Tests

The tests mock yt-dlp, Whisper and Gemini, so they run without internet
access or an API key.

```bash
python manage.py test
coverage run manage.py test
coverage report
flake8 --exclude=env,migrations .
```
