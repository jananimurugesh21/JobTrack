from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_required, current_user
from datetime import date, datetime

from app import db
from app.models.platform import PlatformCredential, SearchTag, SyncedJob
from app.models.job import JobApplication

job_feed_bp = Blueprint('job_feed', __name__)


@job_feed_bp.route('/')
@login_required
def index():
    platform_filter = request.args.get('platform', '')
    tag_filter = request.args.get('tag', '', type=int) if request.args.get('tag') else None
    status_filter = request.args.get('status', '')  # 'new', 'applied', 'bookmarked', 'hidden'
    page = request.args.get('page', 1, type=int)
    per_page = 20

    query = SyncedJob.query.filter_by(user_id=current_user.id)

    # Apply filters
    if platform_filter:
        query = query.filter_by(platform=platform_filter)
    if tag_filter:
        query = query.filter_by(search_tag_id=tag_filter)
    if status_filter == 'new':
        query = query.filter_by(is_applied=False, is_hidden=False)
    elif status_filter == 'applied':
        query = query.filter_by(is_applied=True)
    elif status_filter == 'bookmarked':
        query = query.filter_by(is_bookmarked=True)
    elif status_filter == 'hidden':
        query = query.filter_by(is_hidden=True)
    else:
        # Default: show non-hidden jobs
        query = query.filter_by(is_hidden=False)

    total = query.count()
    jobs = query.order_by(SyncedJob.created_at.desc()).offset((page - 1) * per_page).limit(per_page).all()
    tags = SearchTag.query.filter_by(user_id=current_user.id).all()

    # Stats
    total_synced = SyncedJob.query.filter_by(user_id=current_user.id, is_hidden=False).count()
    total_applied = SyncedJob.query.filter_by(user_id=current_user.id, is_applied=True).count()
    total_bookmarked = SyncedJob.query.filter_by(user_id=current_user.id, is_bookmarked=True).count()
    total_hidden = SyncedJob.query.filter_by(user_id=current_user.id, is_hidden=True).count()

    credentials = PlatformCredential.query.filter_by(user_id=current_user.id).all()
    has_credentials = len(credentials) > 0

    return render_template('job_feed/index.html',
                         jobs=jobs,
                         tags=tags,
                         total=total,
                         page=page,
                         per_page=per_page,
                         platform_filter=platform_filter,
                         tag_filter=tag_filter,
                         status_filter=status_filter,
                         total_synced=total_synced,
                         total_applied=total_applied,
                         total_bookmarked=total_bookmarked,
                         total_hidden=total_hidden,
                         has_credentials=has_credentials)


@job_feed_bp.route('/apply/<int:job_id>', methods=['POST'])
@login_required
def mark_applied(job_id):
    """Mark a synced job as applied and optionally import to tracker."""
    synced_job = SyncedJob.query.filter_by(id=job_id, user_id=current_user.id).first_or_404()

    synced_job.is_applied = True
    synced_job.applied_at = datetime.utcnow()

    # Also import into JobApplication tracker if not already imported
    if not synced_job.imported_job_id:
        # Check for duplicate in tracker
        existing = JobApplication.query.filter_by(
            user_id=current_user.id,
            company=synced_job.company,
            role=synced_job.title,
            source=synced_job.platform,
        ).first()

        if existing:
            synced_job.imported_job_id = existing.id
        else:
            job = JobApplication(
                user_id=current_user.id,
                company=synced_job.company,
                role=synced_job.title,
                source=synced_job.platform,
                url=synced_job.url,
                location=synced_job.location,
                salary_range=synced_job.salary,
                status='applied',
                applied_date=date.today(),
            )
            db.session.add(job)
            db.session.flush()
            synced_job.imported_job_id = job.id

    db.session.commit()

    if request.headers.get('HX-Request'):
        return render_template('job_feed/_job_card.html', job=synced_job)

    flash(f'Marked "{synced_job.title}" at {synced_job.company} as applied.', 'success')
    return redirect(url_for('job_feed.index'))


@job_feed_bp.route('/bookmark/<int:job_id>', methods=['POST'])
@login_required
def toggle_bookmark(job_id):
    synced_job = SyncedJob.query.filter_by(id=job_id, user_id=current_user.id).first_or_404()
    synced_job.is_bookmarked = not synced_job.is_bookmarked
    db.session.commit()

    if request.headers.get('HX-Request'):
        return render_template('job_feed/_job_card.html', job=synced_job)

    return redirect(url_for('job_feed.index'))


@job_feed_bp.route('/hide/<int:job_id>', methods=['POST'])
@login_required
def hide_job(job_id):
    synced_job = SyncedJob.query.filter_by(id=job_id, user_id=current_user.id).first_or_404()
    synced_job.is_hidden = True
    db.session.commit()

    if request.headers.get('HX-Request'):
        return ''  # Remove the card from DOM

    return redirect(url_for('job_feed.index'))


@job_feed_bp.route('/clear-all', methods=['POST'])
@login_required
def clear_all():
    """Clear all synced jobs (not applied ones)."""
    SyncedJob.query.filter_by(user_id=current_user.id, is_applied=False).delete()
    db.session.commit()
    flash('Cleared all non-applied synced jobs.', 'success')
    return redirect(url_for('job_feed.index'))
