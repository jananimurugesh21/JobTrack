from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
from flask_login import login_required, current_user
from datetime import date, timedelta
from sqlalchemy import func

from app import db
from app.models.task import Task

tasks_bp = Blueprint('tasks', __name__)


@tasks_bp.route('/')
@login_required
def index():
    selected_date_str = request.args.get('date', '')
    if selected_date_str:
        try:
            selected_date = date.fromisoformat(selected_date_str)
        except ValueError:
            selected_date = date.today()
    else:
        selected_date = date.today()

    tasks = Task.query.filter_by(
        user_id=current_user.id, date=selected_date
    ).order_by(Task.status.asc(), Task.created_at.desc()).all()

    # Heatmap data for the calendar
    today = date.today()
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

    heatmap_entries = []
    current_date = year_ago
    while current_date <= today:
        count = heatmap_data.get(current_date, 0)
        heatmap_entries.append({
            'date': current_date.isoformat(),
            'count': count,
        })
        current_date += timedelta(days=1)

    # Stats
    total_done_today = Task.query.filter_by(
        user_id=current_user.id, date=today, status='done'
    ).count()
    total_pending_today = Task.query.filter_by(
        user_id=current_user.id, date=today, status='pending'
    ).count()

    return render_template(
        'tasks/index.html',
        tasks=tasks,
        selected_date=selected_date,
        heatmap_entries=heatmap_entries,
        total_done_today=total_done_today,
        total_pending_today=total_pending_today,
    )


@tasks_bp.route('/add', methods=['POST'])
@login_required
def add():
    title = request.form.get('title', '').strip()
    category = request.form.get('category', 'general')
    task_date_str = request.form.get('date', '')

    if not title:
        flash('Task title is required.', 'error')
        return redirect(url_for('tasks.index'))

    try:
        task_date = date.fromisoformat(task_date_str) if task_date_str else date.today()
    except ValueError:
        task_date = date.today()

    task = Task(
        user_id=current_user.id,
        title=title,
        category=category,
        date=task_date,
    )
    db.session.add(task)
    db.session.commit()

    # If HTMX request, return updated task list
    if request.headers.get('HX-Request'):
        tasks = Task.query.filter_by(
            user_id=current_user.id, date=task_date
        ).order_by(Task.status.asc(), Task.created_at.desc()).all()
        return render_template('tasks/_task_list.html', tasks=tasks, selected_date=task_date)

    return redirect(url_for('tasks.index', date=task_date.isoformat()))


@tasks_bp.route('/<int:task_id>/toggle', methods=['POST'])
@login_required
def toggle(task_id):
    task = Task.query.filter_by(id=task_id, user_id=current_user.id).first_or_404()
    task.status = 'done' if task.status == 'pending' else 'pending'
    db.session.commit()

    # If HTMX, return updated task list
    if request.headers.get('HX-Request'):
        tasks = Task.query.filter_by(
            user_id=current_user.id, date=task.date
        ).order_by(Task.status.asc(), Task.created_at.desc()).all()
        return render_template('tasks/_task_list.html', tasks=tasks, selected_date=task.date)

    return redirect(url_for('tasks.index', date=task.date.isoformat()))


@tasks_bp.route('/<int:task_id>/delete', methods=['POST'])
@login_required
def delete(task_id):
    task = Task.query.filter_by(id=task_id, user_id=current_user.id).first_or_404()
    task_date = task.date
    db.session.delete(task)
    db.session.commit()

    if request.headers.get('HX-Request'):
        tasks = Task.query.filter_by(
            user_id=current_user.id, date=task_date
        ).order_by(Task.status.asc(), Task.created_at.desc()).all()
        return render_template('tasks/_task_list.html', tasks=tasks, selected_date=task_date)

    return redirect(url_for('tasks.index', date=task_date.isoformat()))
