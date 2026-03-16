from datetime import datetime, date
from app import db


class Task(db.Model):
    __tablename__ = 'tasks'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)

    title = db.Column(db.String(300), nullable=False)
    description = db.Column(db.Text, nullable=True)
    category = db.Column(db.String(50), nullable=False, default='general')
    # Categories: dsa, applications, learning, projects, general
    date = db.Column(db.Date, nullable=False, default=date.today)
    status = db.Column(db.String(20), nullable=False, default='pending')
    # Statuses: pending, done
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    CATEGORIES = [
        ('dsa', 'DSA Practice'),
        ('applications', 'Job Applications'),
        ('learning', 'Learning'),
        ('projects', 'Projects'),
        ('general', 'General'),
    ]

    CATEGORY_COLORS = {
        'dsa': 'purple',
        'applications': 'blue',
        'learning': 'yellow',
        'projects': 'green',
        'general': 'gray',
    }

    @property
    def category_label(self):
        return dict(self.CATEGORIES).get(self.category, self.category)

    @property
    def category_color(self):
        return self.CATEGORY_COLORS.get(self.category, 'gray')

    def __repr__(self):
        return f'<Task {self.title}>'
