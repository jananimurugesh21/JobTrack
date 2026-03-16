from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from flask_login import LoginManager
from flask_wtf.csrf import CSRFProtect

from app.config import config

db = SQLAlchemy()
migrate = Migrate()
login_manager = LoginManager()
csrf = CSRFProtect()

login_manager.login_view = 'auth.login'
login_manager.login_message_category = 'info'


def create_app(config_name='default'):
    app = Flask(__name__)
    app.config.from_object(config.get(config_name, config['default']))

    # Initialize extensions
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)

    # Import models so they are registered with SQLAlchemy
    from app.models import user, job, task, resume, template, platform  # noqa: F401

    # Register blueprints
    from app.routes.auth import auth_bp
    from app.routes.dashboard import dashboard_bp
    from app.routes.jobs import jobs_bp
    from app.routes.tasks import tasks_bp
    from app.routes.resumes import resumes_bp
    from app.routes.templates_bp import templates_bp
    from app.routes.leetcode import leetcode_bp
    from app.routes.job_search import job_search_bp
    from app.routes.platform import platform_bp
    from app.routes.job_feed import job_feed_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(jobs_bp, url_prefix='/jobs')
    app.register_blueprint(tasks_bp, url_prefix='/tasks')
    app.register_blueprint(resumes_bp, url_prefix='/resumes')
    app.register_blueprint(templates_bp, url_prefix='/templates')
    app.register_blueprint(leetcode_bp, url_prefix='/leetcode')
    app.register_blueprint(job_search_bp, url_prefix='/search')
    app.register_blueprint(platform_bp, url_prefix='/platform')
    app.register_blueprint(job_feed_bp, url_prefix='/feed')

    # Create tables if they don't exist
    with app.app_context():
        db.create_all()

        # Seed default admin user if no users exist
        from app.models.user import User
        if User.query.count() == 0:
            default_user = User(
                name='Janani M',
                email='janani@jobtrack.com',
            )
            default_user.set_password('janani123')
            db.session.add(default_user)
            db.session.commit()
            print(' * Default user created: janani@jobtrack.com / janani123')

    # Start background sync scheduler (skip in testing)
    if not app.config.get('TESTING'):
        from app.services.sync_scheduler import start_sync_scheduler
        start_sync_scheduler(app)

    return app
