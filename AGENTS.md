# AGENTS.md - JobTrack Project Conventions

Instructions and conventions for AI coding agents (Cursor, Copilot, Claude, etc.)
working on the JobTrack Flask application.

---

## Project Overview

JobTrack is a personal job application tracker built with Flask. It includes job
management (kanban + list views), resume editing with live preview, daily task
tracking with a GitHub-style heatmap, cold message templates, LeetCode stats
integration, and **platform integrations** (Naukri + Indeed) with Playwright-based
browser automation for authenticated job syncing. It is a single-user tool seeded
with a default account on first run.

---

## Build & Run Commands

```bash
# Install dependencies (no venv available; use --break-system-packages if needed)
pip install -r requirements.txt

# Run the development server
flask run --debug
# OR
python run.py

# The app runs at http://127.0.0.1:5000 by default

# Default login credentials (auto-seeded when DB is empty):
#   Email:    janani@jobtrack.com
#   Password: janani123
```

### Database Commands

```bash
# Initialize migrations (already done — only run on fresh setup)
flask db init

# Create a new migration after model changes
flask db migrate -m "describe your changes"

# Apply migrations
flask db upgrade

# If db.create_all() already created tables, stamp the current state:
flask db stamp head
```

### Production / Deployment

```bash
# Production uses gunicorn + PostgreSQL (see render.yaml, build.sh)
gunicorn run:app

# Build script for Render.com:
bash build.sh
```

### Linting & Testing

No linter or test framework is currently configured. There is no `pyproject.toml`,
`setup.cfg`, `.flake8`, `Makefile`, or `tests/` directory. If adding tests, use
`pytest` and place tests under a `tests/` directory at the project root.

---

## Environment Variables

Defined in `.env` (see `.env.example` for the template):

| Variable       | Purpose                                      | Default                    |
|----------------|----------------------------------------------|----------------------------|
| `FLASK_APP`    | Flask entry point                            | `run.py`                   |
| `FLASK_ENV`    | `development` or `production`                | `development`              |
| `SECRET_KEY`   | Flask session signing key                    | (random string)            |
| `DATABASE_URL` | DB connection string (SQLite dev, PG prod)   | `sqlite:///jobtrack.db`    |

---

## Project Structure

```
Project/
  run.py                    # Entry point: create_app() with FLASK_ENV
  requirements.txt          # Pinned dependencies
  app/
    __init__.py             # App factory, extension init, blueprint registration, user seeding
    config.py               # Config classes (Dev/Production/Testing)
    models/                 # SQLAlchemy models (one file per entity)
      user.py               # User model with platform relationships
      job.py                # JobApplication + JobNote
      task.py               # Task model
      resume.py             # Resume model
      template.py           # Message template model
      platform.py           # PlatformCredential, SearchTag, SyncedJob (Naukri/Indeed integration)
    routes/                 # Blueprint route files (one per feature)
      auth.py               # Login/Register/Logout
      dashboard.py          # Dashboard with stats
      jobs.py               # Job CRUD (kanban + list)
      tasks.py              # Daily task tracking
      resumes.py            # Resume editor with live preview
      templates_bp.py       # Cold message templates
      leetcode.py           # LeetCode stats widget
      job_search.py         # Original requests-based job search (Naukri + Indeed)
      platform.py           # Platform credentials, search tags, sync trigger
      job_feed.py           # Synced job feed with apply/bookmark/hide
    services/               # Business logic / external API clients
      leetcode.py           # LeetCode GraphQL client
      naukri.py             # Naukri requests-based scraper (original)
      indeed.py             # Indeed requests-based scraper (original)
      platform_browser.py   # Playwright automation for Naukri + Indeed login + search
    templates/              # Jinja2 HTML templates
      platform/             # Platform settings + tag partials
      job_feed/             # Job feed + card partials
  migrations/               # Flask-Migrate / Alembic
  instance/                 # SQLite DB file (gitignored)
```

---

## Code Style & Conventions

### Python / General

- **Python version**: 3.12+
- **No type hints** are used in the codebase. Do not add them unless refactoring.
- **No docstrings** on most functions. Keep it consistent — add docstrings only
  if writing complex business logic.
- **Line length**: No enforced limit. Keep lines reasonable (~100-120 chars).
- **Formatting**: No formatter (Black/Ruff) is configured. Use standard PEP 8 style.

### Import Order

Separate groups with a blank line, in this order:

```python
# 1. Standard library
import os
from datetime import datetime

# 2. Flask and extensions
from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_required, current_user

# 3. App-level imports
from app import db
from app.models.job import JobApplication
```

### Blueprints

- One blueprint per file in `app/routes/`.
- Variable naming: `{feature}_bp` (e.g., `jobs_bp`, `tasks_bp`, `auth_bp`).
- Register with a URL prefix in `app/__init__.py`.
- The templates blueprint is named `templates_bp` in code, but the Blueprint name
  is `msg_templates` to avoid collision with Flask's `templates` directory.

### Models

- Explicit `__tablename__` on every model.
- Class-level constant lists for enums: `STATUSES`, `CATEGORIES`, `SOURCES` as
  lists of tuples `(value, label)`.
- Companion color mappings: `STATUS_COLORS`, `CATEGORY_COLORS` as dicts.
- Use `@property` for computed labels/colors.
- Every model must define `__repr__`.
- Relationships use `db.relationship()` with `backref` or `back_populates`.
- Timestamps: `created_at` and `updated_at` with `default=datetime.utcnow`
  and `onupdate=datetime.utcnow`.

### Route Patterns

- All authenticated routes use `@login_required`.
- Form data access: `request.form.get('field', '').strip()`.
- Ownership enforcement: `Model.query.filter_by(id=id, user_id=current_user.id).first_or_404()`.
- Flash message categories: `'success'`, `'error'`, `'info'`.
- HTMX detection: `request.headers.get('HX-Request')`.
- HTMX responses return partial templates (prefixed with `_`, e.g., `_task_list.html`).
- Non-HTMX responses return full pages or redirects.

### Templates (Jinja2 / HTML)

- **Indentation**: 4 spaces in HTML files.
- **Jinja2 tags**: spaces inside delimiters — `{% block content %}`, `{{ variable }}`.
- **Block naming**:
  - Authenticated pages extend `base.html` and use `{% block content %}`.
  - Auth pages (login/register) use `{% block noauth_content %}` — this is
    intentional to avoid a Jinja2 duplicate-block parsing bug.
- **Partials**: HTMX partial templates are prefixed with `_` (e.g., `_notes.html`).
- **CSS framework**: TailwindCSS via CDN. No build step for CSS.
- **JS libraries**: HTMX (CDN), CodeMirror (CDN for resume editor).
- **Theme**: Dark mode only. Backgrounds use `dark-900`/`dark-950` tones.

### CSRF Protection

- Flask-WTF CSRFProtect is enabled globally.
- A `<meta name="csrf-token">` tag is in `base.html`.
- HTMX requests inject the CSRF token via an `htmx:configRequest` event listener
  that adds the `X-CSRFToken` header automatically.

### External APIs

- **LeetCode**: Uses the public GraphQL API at `https://leetcode.com/graphql`.
  No authentication required. Client code is in `app/services/leetcode.py`.
- **Naukri**: Web scraping via `requests` + `BeautifulSoup`. Parses JSON-LD
  structured data, HTML cards, and `__NEXT_DATA__` as fallback strategies.
  Client code is in `app/services/naukri.py`. Note: Naukri has anti-bot
  protections that may block server-side requests; the UI includes a
  "Browse on Naukri" fallback link.
- **Indeed**: Web scraping via `requests` + `BeautifulSoup`. Parses JSON-LD,
  mosaic-data script, `_initialData`, and HTML cards. Client code is in
  `app/services/indeed.py`. Same anti-bot caveat as Naukri.

### Platform Integration (Playwright)

The app has a second, more robust integration layer using Playwright headless
browser automation (`app/services/platform_browser.py`):

- **Two separate systems coexist**: Original `job_search` routes use
  `requests`-based scraping. New `platform`/`job_feed` routes use Playwright.
- **Credential storage**: `PlatformCredential` model encrypts passwords with
  Fernet (`cryptography` library). The encryption key is derived from
  `SECRET_KEY` — changing `SECRET_KEY` makes stored passwords unrecoverable.
- **Login flow (Naukri)**: Fill `#usernameField` and `#passwordField`, click
  submit, verify auth cookies.
- **Login flow (Indeed)**: Two-step — email field first, then password on a
  second page.
- **Session caching**: Playwright cookies are stored as JSON in the
  `session_cookies` column and restored on subsequent requests to avoid re-login.
- **Tag-based sync**: Users configure search tags (keyword + location + platform).
  On sync, Playwright searches both platforms and returns matching jobs.
- **Apply flow**: Click "Apply" opens the job URL in a new tab AND fires an
  HTMX POST to auto-import the job into `JobApplication` with status `applied`.
- **Dependencies**: `playwright==1.58.0`, `cryptography==41.0.7`. Chromium
  browser must be installed via `playwright install chromium`.

---

## Security Notes

- Passwords are hashed with Werkzeug's `generate_password_hash` / `check_password_hash`.
- Platform credentials (Naukri/Indeed passwords) are encrypted at rest with Fernet
  symmetric encryption. The key is derived from `SECRET_KEY` — do not change
  `SECRET_KEY` after credentials are stored.
- The login route validates the `next` redirect parameter with `is_safe_url()` to
  prevent open redirect attacks.
- Never commit `.env` or `instance/jobtrack.db` (both are in `.gitignore`).

---

## Deployment

- Target: Render.com free tier (PostgreSQL + web service).
- Config files: `render.yaml` (blueprint), `build.sh` (install + migrate).
- The `config.py` auto-fixes Render's `postgres://` URLs to `postgresql://` for
  SQLAlchemy compatibility.
- Production uses `gunicorn` as the WSGI server.
