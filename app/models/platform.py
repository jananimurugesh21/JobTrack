from datetime import datetime
from cryptography.fernet import Fernet
from flask import current_app

from app import db


def _get_cipher():
    """Get Fernet cipher using app SECRET_KEY (padded/truncated to 32 bytes, base64-encoded)."""
    import base64
    key = current_app.config['SECRET_KEY'].encode('utf-8')
    # Pad or truncate to exactly 32 bytes for Fernet
    key = key[:32].ljust(32, b'\0')
    return Fernet(base64.urlsafe_b64encode(key))


class PlatformCredential(db.Model):
    __tablename__ = 'platform_credentials'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    platform = db.Column(db.String(30), nullable=False)  # 'naukri' or 'indeed'
    email = db.Column(db.String(200), nullable=False)
    encrypted_password = db.Column(db.Text, nullable=False)
    is_connected = db.Column(db.Boolean, default=False)
    last_synced_at = db.Column(db.DateTime, nullable=True)
    session_cookies = db.Column(db.Text, nullable=True)  # JSON-stored session cookies
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    PLATFORMS = [
        ('naukri', 'Naukri'),
        ('indeed', 'Indeed'),
    ]

    def set_password(self, password):
        cipher = _get_cipher()
        self.encrypted_password = cipher.encrypt(password.encode('utf-8')).decode('utf-8')

    def get_password(self):
        cipher = _get_cipher()
        return cipher.decrypt(self.encrypted_password.encode('utf-8')).decode('utf-8')

    @property
    def platform_label(self):
        return dict(self.PLATFORMS).get(self.platform, self.platform)

    def __repr__(self):
        return f'<PlatformCredential {self.platform} - {self.email}>'


class SearchTag(db.Model):
    __tablename__ = 'search_tags'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    keyword = db.Column(db.String(200), nullable=False)
    location = db.Column(db.String(200), nullable=True)
    platform = db.Column(db.String(30), nullable=False, default='both')  # 'naukri', 'indeed', 'both'
    experience = db.Column(db.String(20), nullable=True, default='')  # '', 'fresher', '0-1'
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    PLATFORM_CHOICES = [
        ('both', 'Both Platforms'),
        ('naukri', 'Naukri Only'),
        ('indeed', 'Indeed Only'),
    ]

    EXPERIENCE_CHOICES = [
        ('', 'Any Experience'),
        ('fresher', 'Fresher (0 Yrs)'),
        ('0-1', '0-1 Years'),
    ]

    @property
    def display_name(self):
        parts = [self.keyword]
        if self.location:
            parts.append(f'in {self.location}')
        if self.experience:
            label = dict(self.EXPERIENCE_CHOICES).get(self.experience, '')
            if label:
                parts.append(f'({label})')
        return ' '.join(parts)

    def __repr__(self):
        return f'<SearchTag {self.keyword} ({self.platform})>'


class SyncSettings(db.Model):
    __tablename__ = 'sync_settings'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, unique=True)
    auto_sync_enabled = db.Column(db.Boolean, default=False)
    sync_interval_minutes = db.Column(db.Integer, default=60)
    manual_max_pages = db.Column(db.Integer, default=3)  # pages for manual sync
    last_synced_at = db.Column(db.DateTime, nullable=True)

    INTERVAL_CHOICES = [
        (30, 'Every 30 minutes'),
        (60, 'Every 1 hour'),
        (120, 'Every 2 hours'),
    ]

    MAX_PAGES_CHOICES = [
        (1, '1 page (~40 jobs)'),
        (2, '2 pages (~80 jobs)'),
        (3, '3 pages (~120 jobs)'),
        (5, '5 pages (~200 jobs)'),
        (10, '10 pages (~400 jobs)'),
    ]

    def __repr__(self):
        return f'<SyncSettings user={self.user_id} interval={self.sync_interval_minutes}m>'


class SyncedJob(db.Model):
    __tablename__ = 'synced_jobs'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    platform = db.Column(db.String(30), nullable=False)  # 'naukri' or 'indeed'
    external_id = db.Column(db.String(200), nullable=True)  # platform-specific job ID
    title = db.Column(db.String(300), nullable=False)
    company = db.Column(db.String(200), nullable=False)
    location = db.Column(db.String(200), nullable=True)
    salary = db.Column(db.String(200), nullable=True)
    experience = db.Column(db.String(100), nullable=True)
    url = db.Column(db.String(500), nullable=True)
    tags = db.Column(db.Text, nullable=True)  # comma-separated skills/tags
    snippet = db.Column(db.Text, nullable=True)
    posted_date = db.Column(db.String(100), nullable=True)
    search_tag_id = db.Column(db.Integer, db.ForeignKey('search_tags.id'), nullable=True)

    # Application tracking
    is_applied = db.Column(db.Boolean, default=False)
    applied_at = db.Column(db.DateTime, nullable=True)
    is_hidden = db.Column(db.Boolean, default=False)
    is_bookmarked = db.Column(db.Boolean, default=False)
    imported_job_id = db.Column(db.Integer, db.ForeignKey('job_applications.id'), nullable=True)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    search_tag = db.relationship('SearchTag', backref='synced_jobs')
    imported_job = db.relationship('JobApplication', backref='synced_entry')

    @property
    def tags_list(self):
        if not self.tags:
            return []
        return [t.strip() for t in self.tags.split(',') if t.strip()]

    @property
    def platform_label(self):
        return {'naukri': 'Naukri', 'indeed': 'Indeed'}.get(self.platform, self.platform)

    def __repr__(self):
        return f'<SyncedJob {self.company} - {self.title} ({self.platform})>'
