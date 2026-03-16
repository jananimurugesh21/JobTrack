from flask import Blueprint, render_template
from flask_login import login_required, current_user
from datetime import date, timedelta
from sqlalchemy import func

from app import db
from app.models.job import JobApplication
from app.models.task import Task

dashboard_bp = Blueprint('dashboard', __name__)


@dashboard_bp.route('/')
@login_required
def index():
    # Job stats
    total_jobs = JobApplication.query.filter_by(user_id=current_user.id).count()
    jobs_by_status = dict(
        db.session.query(JobApplication.status, func.count(JobApplication.id))
        .filter_by(user_id=current_user.id)
        .group_by(JobApplication.status)
        .all()
    )

    # Today's tasks
    today = date.today()
    todays_tasks = Task.query.filter_by(
        user_id=current_user.id, date=today
    ).order_by(Task.status.asc(), Task.created_at.desc()).all()

    # Heatmap data: last 365 days task completion counts
    year_ago = today - timedelta(days=364)
    heatmap_data = dict(
        db.session.query(Task.date, func.count(Task.id))
        .filter(
            Task.user_id == current_user.id,
            Task.status == 'done',
            Task.date >= year_ago,
            Task.date <= today,
        )
        .group_by(Task.date)
        .all()
    )

    # Format heatmap data for JS
    heatmap_entries = []
    current_date = year_ago
    while current_date <= today:
        count = heatmap_data.get(current_date, 0)
        heatmap_entries.append({
            'date': current_date.isoformat(),
            'count': count,
        })
        current_date += timedelta(days=1)

    # Streak calculation
    streak = 0
    check_date = today
    while True:
        count = heatmap_data.get(check_date, 0)
        if count > 0:
            streak += 1
            check_date -= timedelta(days=1)
        else:
            break

    # Recent jobs
    recent_jobs = JobApplication.query.filter_by(
        user_id=current_user.id
    ).order_by(JobApplication.updated_at.desc()).limit(5).all()

    return render_template(
        'dashboard/index.html',
        total_jobs=total_jobs,
        jobs_by_status=jobs_by_status,
        todays_tasks=todays_tasks,
        heatmap_entries=heatmap_entries,
        streak=streak,
        recent_jobs=recent_jobs,
    )
