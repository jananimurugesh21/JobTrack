from datetime import datetime
from app import db


class JobApplication(db.Model):
    __tablename__ = 'job_applications'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)

    company = db.Column(db.String(200), nullable=False)
    role = db.Column(db.String(200), nullable=False)
    source = db.Column(db.String(50), nullable=False, default='manual')
    # Sources: naukri, indeed, linkedin, whatsapp, referral, manual, other
    url = db.Column(db.String(500), nullable=True)
    status = db.Column(db.String(30), nullable=False, default='wishlist')
    # Statuses: wishlist, applied, phone_screen, interview, offer, accepted, rejected, ghosted
    salary_range = db.Column(db.String(100), nullable=True)
    location = db.Column(db.String(200), nullable=True)
    contact_person = db.Column(db.String(200), nullable=True)
    notes = db.Column(db.Text, nullable=True)
    applied_date = db.Column(db.Date, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    job_notes = db.relationship('JobNote', backref='job', lazy='dynamic', cascade='all, delete-orphan')

    # Status constants
    STATUSES = [
        ('wishlist', 'Wishlist'),
        ('applied', 'Applied'),
        ('phone_screen', 'Phone Screen'),
        ('interview', 'Interview'),
        ('offer', 'Offer'),
        ('accepted', 'Accepted'),
        ('rejected', 'Rejected'),
        ('ghosted', 'Ghosted'),
    ]

    SOURCES = [
        ('naukri', 'Naukri'),
        ('indeed', 'Indeed'),
        ('linkedin', 'LinkedIn'),
        ('whatsapp', 'WhatsApp'),
        ('referral', 'Referral'),
        ('manual', 'Manual'),
        ('other', 'Other'),
    ]

    STATUS_COLORS = {
        'wishlist': 'gray',
        'applied': 'blue',
        'phone_screen': 'yellow',
        'interview': 'purple',
        'offer': 'green',
        'accepted': 'emerald',
        'rejected': 'red',
        'ghosted': 'slate',
    }

    @property
    def status_label(self):
        return dict(self.STATUSES).get(self.status, self.status)

    @property
    def source_label(self):
        return dict(self.SOURCES).get(self.source, self.source)

    @property
    def status_color(self):
        return self.STATUS_COLORS.get(self.status, 'gray')

    def __repr__(self):
        return f'<Job {self.company} - {self.role}>'


class JobNote(db.Model):
    __tablename__ = 'job_notes'

    id = db.Column(db.Integer, primary_key=True)
    job_id = db.Column(db.Integer, db.ForeignKey('job_applications.id'), nullable=False)
    content = db.Column(db.Text, nullable=False)
    note_type = db.Column(db.String(30), default='note')
    # Types: note, interview_scheduled, follow_up, status_change
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f'<JobNote {self.id} for Job {self.job_id}>'
