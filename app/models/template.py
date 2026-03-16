from datetime import datetime
from app import db


class Template(db.Model):
    __tablename__ = 'templates'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)

    name = db.Column(db.String(200), nullable=False)
    category = db.Column(db.String(50), nullable=False, default='email')
    # Categories: email, linkedin, whatsapp, other
    subject = db.Column(db.String(300), nullable=True)
    body = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    CATEGORIES = [
        ('email', 'Email'),
        ('linkedin', 'LinkedIn'),
        ('whatsapp', 'WhatsApp'),
        ('other', 'Other'),
    ]

    @property
    def category_label(self):
        return dict(self.CATEGORIES).get(self.category, self.category)

    def __repr__(self):
        return f'<Template {self.name}>'
