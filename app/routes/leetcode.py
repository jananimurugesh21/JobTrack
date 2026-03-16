from flask import Blueprint, render_template, request, flash, redirect, url_for, jsonify
from flask_login import login_required, current_user

from app import db
from app.models.user import User
from app.services.leetcode import fetch_leetcode_stats

leetcode_bp = Blueprint('leetcode', __name__)


@leetcode_bp.route('/')
@login_required
def index():
    stats = None
    username = current_user.leetcode_username

    if username:
        stats = fetch_leetcode_stats(username)

    return render_template('dashboard/leetcode.html', stats=stats, username=username)


@leetcode_bp.route('/set-username', methods=['POST'])
@login_required
def set_username():
    username = request.form.get('username', '').strip()
    current_user.leetcode_username = username or None
    db.session.commit()

    if username:
        flash(f'LeetCode username set to: {username}', 'success')
    else:
        flash('LeetCode username removed.', 'info')

    return redirect(url_for('leetcode.index'))


@leetcode_bp.route('/stats')
@login_required
def stats_api():
    """HTMX endpoint to fetch LeetCode stats."""
    username = current_user.leetcode_username
    if not username:
        return '<p class="text-gray-400 text-sm">No LeetCode username set.</p>'

    stats = fetch_leetcode_stats(username)
    if stats is None:
        return '<p class="text-red-400 text-sm">Failed to fetch LeetCode stats. Check your username.</p>'

    return render_template('dashboard/_leetcode_stats.html', stats=stats)
