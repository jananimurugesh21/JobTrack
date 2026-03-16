from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
from flask_login import login_required, current_user
from datetime import date

from app import db
from app.models.job import JobApplication, JobNote

jobs_bp = Blueprint('jobs', __name__)


@jobs_bp.route('/')
@login_required
def index():
    view = request.args.get('view', 'kanban')
    status_filter = request.args.get('status', '')
    source_filter = request.args.get('source', '')
    search = request.args.get('search', '').strip()

    query = JobApplication.query.filter_by(user_id=current_user.id)

    if status_filter:
        query = query.filter_by(status=status_filter)
    if source_filter:
        query = query.filter_by(source=source_filter)
    if search:
        query = query.filter(
            db.or_(
                JobApplication.company.ilike(f'%{search}%'),
                JobApplication.role.ilike(f'%{search}%'),
            )
        )

    if view == 'kanban':
        # Group jobs by status for kanban
        jobs_by_status = {}
        for status_key, status_label in JobApplication.STATUSES:
            jobs_by_status[status_key] = {
                'label': status_label,
                'jobs': query.filter_by(status=status_key)
                    .order_by(JobApplication.updated_at.desc()).all()
            }
        return render_template('jobs/kanban.html',
                             jobs_by_status=jobs_by_status,
                             view=view, search=search,
                             status_filter=status_filter,
                             source_filter=source_filter)
    else:
        jobs = query.order_by(JobApplication.updated_at.desc()).all()
        return render_template('jobs/list.html',
                             jobs=jobs, view=view, search=search,
                             status_filter=status_filter,
                             source_filter=source_filter)


@jobs_bp.route('/add', methods=['GET', 'POST'])
@login_required
def add():
    if request.method == 'POST':
        applied_date_str = request.form.get('applied_date', '')
        applied_date = None
        if applied_date_str:
            try:
                applied_date = date.fromisoformat(applied_date_str)
            except ValueError:
                applied_date = None

        job = JobApplication(
            user_id=current_user.id,
            company=request.form.get('company', '').strip(),
            role=request.form.get('role', '').strip(),
            source=request.form.get('source', 'manual'),
            url=request.form.get('url', '').strip() or None,
            status=request.form.get('status', 'wishlist'),
            salary_range=request.form.get('salary_range', '').strip() or None,
            location=request.form.get('location', '').strip() or None,
            contact_person=request.form.get('contact_person', '').strip() or None,
            notes=request.form.get('notes', '').strip() or None,
            applied_date=applied_date,
        )
        db.session.add(job)
        db.session.commit()
        flash('Job application added!', 'success')
        return redirect(url_for('jobs.index'))

    return render_template('jobs/form.html', job=None)


@jobs_bp.route('/<int:job_id>')
@login_required
def detail(job_id):
    job = JobApplication.query.filter_by(id=job_id, user_id=current_user.id).first_or_404()
    notes = job.job_notes.order_by(JobNote.created_at.desc()).all()
    return render_template('jobs/detail.html', job=job, notes=notes)


@jobs_bp.route('/<int:job_id>/edit', methods=['GET', 'POST'])
@login_required
def edit(job_id):
    job = JobApplication.query.filter_by(id=job_id, user_id=current_user.id).first_or_404()

    if request.method == 'POST':
        job.company = request.form.get('company', '').strip()
        job.role = request.form.get('role', '').strip()
        job.source = request.form.get('source', 'manual')
        job.url = request.form.get('url', '').strip() or None
        job.status = request.form.get('status', 'wishlist')
        job.salary_range = request.form.get('salary_range', '').strip() or None
        job.location = request.form.get('location', '').strip() or None
        job.contact_person = request.form.get('contact_person', '').strip() or None
        job.notes = request.form.get('notes', '').strip() or None

        applied_date_str = request.form.get('applied_date', '')
        if applied_date_str:
            try:
                job.applied_date = date.fromisoformat(applied_date_str)
            except ValueError:
                pass

        db.session.commit()
        flash('Job application updated!', 'success')
        return redirect(url_for('jobs.detail', job_id=job.id))

    return render_template('jobs/form.html', job=job)


@jobs_bp.route('/<int:job_id>/delete', methods=['POST'])
@login_required
def delete(job_id):
    job = JobApplication.query.filter_by(id=job_id, user_id=current_user.id).first_or_404()
    db.session.delete(job)
    db.session.commit()
    flash('Job application deleted.', 'info')
    return redirect(url_for('jobs.index'))


@jobs_bp.route('/<int:job_id>/status', methods=['POST'])
@login_required
def update_status(job_id):
    """HTMX endpoint to update job status (for kanban drag-drop)"""
    job = JobApplication.query.filter_by(id=job_id, user_id=current_user.id).first_or_404()
    new_status = request.form.get('status', '')
    if new_status in dict(JobApplication.STATUSES):
        old_status = job.status
        job.status = new_status
        # Add a status change note
        note = JobNote(
            job_id=job.id,
            content=f'Status changed from {dict(JobApplication.STATUSES).get(old_status)} to {dict(JobApplication.STATUSES).get(new_status)}',
            note_type='status_change',
        )
        db.session.add(note)
        db.session.commit()
    return '', 200


@jobs_bp.route('/<int:job_id>/notes', methods=['POST'])
@login_required
def add_note(job_id):
    job = JobApplication.query.filter_by(id=job_id, user_id=current_user.id).first_or_404()
    content = request.form.get('content', '').strip()
    note_type = request.form.get('note_type', 'note')

    if content:
        note = JobNote(
            job_id=job.id,
            content=content,
            note_type=note_type,
        )
        db.session.add(note)
        db.session.commit()

    # Return updated notes list for HTMX
    notes = job.job_notes.order_by(JobNote.created_at.desc()).all()
    return render_template('jobs/_notes.html', notes=notes, job=job)
