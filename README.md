# JobTrack

**One place for your entire job search.**

Track applications, search jobs from Naukri & Indeed, edit resumes, manage cold outreach templates, track DSA prep — all in one dashboard.

![Dashboard](screenshots/dashboard.png)

---

## Features

### Kanban Board
Track your job applications across stages — Wishlist, Applied, Phone Screen, Interview, Offer, Accepted.

![Kanban Board](screenshots/kanban.png)

### Job Search & Auto-Sync
Search and import jobs directly from **Naukri** and **Indeed**. Configure search tags and auto-sync matching jobs using Playwright-based browser automation.

![Job Search](screenshots/job_search.png)

### Job Feed
View all synced jobs in one feed. Filter by platform, status, or search tag. Apply or bookmark with one click.

![Job Feed](screenshots/job_feed.png)

### Platform Integration
Connect your Naukri & Indeed accounts. Configure search tags with keyword, location, platform, and experience filters. Jobs are fetched automatically on sync.

![Integrations](screenshots/integrations.png)

### Task Tracker with Heatmap
Daily task tracking with a GitHub-style activity heatmap to visualize your consistency.

![Tasks](screenshots/tasks.png)

### Resume Editor
Create and manage multiple resume versions with an in-browser editor and live preview.

![Resumes](screenshots/resumes.png)

### Cold Message Templates
Store and organize cold email/LinkedIn/WhatsApp outreach templates. Load defaults or create your own.

![Templates](screenshots/templates.png)

### LeetCode Stats
Track your DSA prep progress by connecting your LeetCode username.

![LeetCode](screenshots/leetcode.png)

---

## Tech Stack

| Layer       | Technology                          |
|-------------|-------------------------------------|
| Backend     | Flask, SQLAlchemy, Flask-Login      |
| Frontend    | TailwindCSS (CDN), HTMX (CDN)      |
| Database    | SQLite (dev), PostgreSQL (prod)     |
| Automation  | Playwright (Chromium)               |
| Encryption  | Fernet (cryptography)               |

**No React. No Docker. No build step. No npm install.**

---

## Getting Started

### Prerequisites

- Python 3.12+
- pip

### Installation

```bash
# Clone the repository
git clone https://github.com/jananimurugesh21/JobTrack.git
cd JobTrack

# Create virtual environment
python -m venv venv

# Activate virtual environment
# Windows
venv\Scripts\activate
# Linux/Mac
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Install Playwright browser (required for job sync)
playwright install chromium
```

### Run

```bash
python run.py
```

The app runs at **http://127.0.0.1:5000**

### Default Login

| Field    | Value                |
|----------|----------------------|
| Email    | janani@jobtrack.com  |
| Password | janani123            |

---

## Project Structure

```
Project/
  run.py                    # Entry point
  requirements.txt          # Dependencies
  app/
    __init__.py             # App factory, blueprints, user seeding
    config.py               # Config (Dev/Production/Testing)
    models/                 # SQLAlchemy models
    routes/                 # Blueprint route files (one per feature)
    services/               # Business logic & external API clients
    templates/              # Jinja2 HTML templates
  migrations/               # Flask-Migrate / Alembic
```

---

## How It Works

### Job Platform Integration

Naukri and Indeed have aggressive bot detection — Cloudflare, fingerprinting, multi-step logins. This app uses **Playwright with full Chromium** and stealth techniques to handle authenticated sessions. Indeed splits login across 3 pages; the scraper handles each step with multiple parsing fallbacks.

### Architecture Decisions

- **Thread-per-session**: Playwright doesn't play nice across threads inside a web server, so each browser session runs in a dedicated thread.
- **Multiple parsing strategies**: HTML structure on job boards changes without warning. The scrapers use JSON-LD, `__NEXT_DATA__`, mosaic-data, and raw HTML parsing as fallback layers.
- **Encrypted credentials**: Platform passwords are encrypted at rest with Fernet symmetric encryption derived from `SECRET_KEY`.

---

## Environment Variables

Create a `.env` file (see `.env.example`):

| Variable       | Purpose                                   | Default                 |
|----------------|-------------------------------------------|-------------------------|
| `FLASK_APP`    | Flask entry point                         | `run.py`                |
| `FLASK_ENV`    | `development` or `production`             | `development`           |
| `SECRET_KEY`   | Flask session signing key                 | (random string)         |
| `DATABASE_URL` | DB connection string                      | `sqlite:///jobtrack.db` |

---

## Contributing

Looking for contributors! Some areas where help is needed:

- LinkedIn / Glassdoor integration
- Chrome extension for one-click job import
- AI-powered resume tailoring per JD
- Calendar sync for interviews
- Analytics on response rates
- Hosting & deployment for public access

If you're interested, open an issue or submit a PR.

---

## License

This project is open source and available under the [MIT License](LICENSE).
