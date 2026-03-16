import json
from flask import (Blueprint, render_template, request, redirect, url_for,
                   flash, jsonify, Response, stream_with_context)
from flask_login import login_required, current_user
from datetime import datetime

from app import db
from app.models.platform import (PlatformCredential, SearchTag, SyncedJob,
                                 SyncSettings)
from app.services.platform_browser import (login_and_search, sync_jobs_for_tags,
                                           sync_jobs_for_tag, IndeedLoginSession)

platform_bp = Blueprint('platform', __name__)

# Temporary browser sessions for Indeed code verification (user_id -> IndeedLoginSession)
_indeed_sessions = {}


# ── Platform Settings Page ────────────────────────────────────────────

@platform_bp.route('/')
@login_required
def settings():
    credentials = PlatformCredential.query.filter_by(user_id=current_user.id).all()
    creds_dict = {c.platform: c for c in credentials}
    tags = SearchTag.query.filter_by(user_id=current_user.id).order_by(SearchTag.created_at.desc()).all()
    sync_settings = SyncSettings.query.filter_by(user_id=current_user.id).first()
    return render_template('platform/settings.html',
                           credentials=creds_dict, tags=tags,
                           sync_settings=sync_settings)


# ── Connect / Update Credentials ─────────────────────────────────────

@platform_bp.route('/connect', methods=['POST'])
@login_required
def connect():
    platform = request.form.get('platform', '').strip()
    email = request.form.get('email', '').strip()
    password = request.form.get('password', '').strip()

    if not platform or platform not in ('naukri', 'indeed'):
        flash('Invalid platform.', 'error')
        return redirect(url_for('platform.settings'))

    # Check if credentials already exist for this platform
    cred = PlatformCredential.query.filter_by(
        user_id=current_user.id, platform=platform
    ).first()

    if cred:
        # Updating existing credentials — password is optional (keeps old one)
        if not email:
            flash('Email is required.', 'error')
            return redirect(url_for('platform.settings'))
        cred.email = email
        if password:
            cred.set_password(password)
            cred.is_connected = False
            cred.session_cookies = None
    else:
        # New credentials — both email and password required
        if not email or not password:
            flash('Email and password are required.', 'error')
            return redirect(url_for('platform.settings'))
        cred = PlatformCredential(
            user_id=current_user.id,
            platform=platform,
            email=email,
        )
        cred.set_password(password)
        db.session.add(cred)

    db.session.commit()

    # Test the connection with Playwright
    test_password = password if password else cred.get_password()
    try:
        result, cookies, status = login_and_search(
            platform=platform,
            email=email,
            password=test_password,
            keyword='test',
            stored_cookies=None,
        )

        if 'successful' in status.lower() or 'already logged in' in status.lower():
            cred.is_connected = True
            if cookies:
                cred.session_cookies = cookies
            cred.last_synced_at = datetime.utcnow()
            db.session.commit()
            platform_label = 'Naukri' if platform == 'naukri' else 'Indeed'
            flash(f'Successfully connected to {platform_label}!', 'success')
        else:
            db.session.commit()
            flash(f'Credentials saved but login test failed: {status}', 'info')

    except Exception as e:
        db.session.commit()
        flash(f'Credentials saved. Login test error: {str(e)}', 'info')

    return redirect(url_for('platform.settings'))


# ── Indeed Code-Based Connect ────────────────────────────────────────

@platform_bp.route('/indeed/send-code', methods=['POST'])
@login_required
def indeed_send_code():
    """Step 1: Enter email, trigger Indeed to send verification code."""
    email = request.form.get('email', '').strip()
    if not email:
        return '<span class="text-red-400 text-sm">Email is required.</span>'

    # Save/update credential (no password needed for Indeed)
    cred = PlatformCredential.query.filter_by(
        user_id=current_user.id, platform='indeed'
    ).first()
    if cred:
        cred.email = email
    else:
        cred = PlatformCredential(
            user_id=current_user.id, platform='indeed', email=email)
        cred.set_password('code-based-auth')  # placeholder
        db.session.add(cred)
    db.session.commit()

    # Clean up any existing session
    old = _indeed_sessions.pop(current_user.id, None)
    if old:
        try:
            old.cancel()
        except Exception:
            pass

    # Start the dedicated-thread login session
    try:
        session = IndeedLoginSession(email, stored_cookies=cred.session_cookies)
        success, msg = session.start_send_code()

        if success and 'Already logged in' in msg:
            cred.is_connected = True
            cred.session_cookies = session.cookies_json
            db.session.commit()
            return f'''<div class="text-green-400 text-sm">{msg}</div>'''

        if success:
            _indeed_sessions[current_user.id] = session
            return f'''
            <div class="space-y-3">
                <p class="text-green-400 text-sm">{msg}</p>
                <div class="flex items-center gap-2">
                    <input type="text" name="code" id="indeed-code" placeholder="Enter verification code"
                           class="bg-dark-800 border border-dark-600 rounded-lg px-4 py-2 text-white text-sm
                                  placeholder-gray-500 focus:outline-none focus:ring-2 focus:ring-purple-500 w-48"
                           autofocus>
                    <button type="button"
                            hx-post="{url_for('platform.indeed_verify_code')}"
                            hx-include="#indeed-code"
                            hx-target="#indeed-connect-area"
                            hx-swap="innerHTML"
                            class="px-4 py-2 bg-purple-600 hover:bg-purple-700 text-white text-xs font-medium rounded-lg transition">
                        Verify Code
                    </button>
                </div>
            </div>'''
        else:
            return f'<span class="text-red-400 text-sm">{msg}</span>'

    except Exception as e:
        return f'<span class="text-red-400 text-sm">Error: {str(e)}</span>'


@platform_bp.route('/indeed/verify-code', methods=['POST'])
@login_required
def indeed_verify_code():
    """Step 2: Enter the verification code to complete Indeed login."""
    code = request.form.get('code', '').strip()
    if not code:
        return '<span class="text-red-400 text-sm">Please enter the verification code.</span>'

    session = _indeed_sessions.pop(current_user.id, None)
    if not session:
        return '<span class="text-red-400 text-sm">Session expired. Please try sending the code again.</span>'

    try:
        success, msg = session.submit_code(code)

        cred = PlatformCredential.query.filter_by(
            user_id=current_user.id, platform='indeed'
        ).first()

        if success:
            cred.is_connected = True
            cred.session_cookies = session.cookies_json
            cred.last_synced_at = datetime.utcnow()
            db.session.commit()
            return f'''<div class="text-green-400 text-sm font-medium">
                Successfully connected to Indeed!
                <a href="" onclick="location.reload(); return false;"
                   class="text-purple-400 underline ml-2">Refresh page</a>
            </div>'''
        else:
            return f'''
            <div class="space-y-3">
                <p class="text-red-400 text-sm">{msg}</p>
                <p class="text-gray-400 text-xs">Please click "Send Verification Code" to try again.</p>
            </div>'''

    except Exception as e:
        return f'<span class="text-red-400 text-sm">Error: {str(e)}</span>'


# ── Indeed Cookie Import ─────────────────────────────────────────────

@platform_bp.route('/indeed/import-cookies', methods=['POST'])
@login_required
def indeed_import_cookies():
    """Connect Indeed by pasting browser cookies directly."""
    raw = request.form.get('cookies', '').strip()
    if not raw:
        return '<span class="text-red-400 text-sm">Please paste your cookies JSON.</span>'

    try:
        cookies = json.loads(raw)
        if not isinstance(cookies, list):
            return '<span class="text-red-400 text-sm">Cookies must be a JSON array.</span>'
    except json.JSONDecodeError:
        return '<span class="text-red-400 text-sm">Invalid JSON. Please paste valid cookies JSON.</span>'

    # Normalize cookies for Playwright format (some exporters use different keys)
    normalized = []
    for c in cookies:
        if not isinstance(c, dict):
            continue
        entry = {
            'name': c.get('name', ''),
            'value': c.get('value', ''),
            'domain': c.get('domain', '.indeed.com'),
            'path': c.get('path', '/'),
        }
        if not entry['name'] or not entry['value']:
            continue
        # Ensure domain starts with dot for broad matching
        if entry['domain'] and not entry['domain'].startswith('.'):
            entry['domain'] = '.' + entry['domain']
        normalized.append(entry)

    if not normalized:
        return '<span class="text-red-400 text-sm">No valid cookies found in the JSON.</span>'

    cookies_json = json.dumps(normalized)

    # Save/update credential
    cred = PlatformCredential.query.filter_by(
        user_id=current_user.id, platform='indeed'
    ).first()
    if cred:
        cred.session_cookies = cookies_json
        cred.is_connected = True
        cred.last_synced_at = datetime.utcnow()
    else:
        cred = PlatformCredential(
            user_id=current_user.id, platform='indeed', email='cookie-auth')
        cred.set_password('cookie-auth')
        cred.session_cookies = cookies_json
        cred.is_connected = True
        cred.last_synced_at = datetime.utcnow()
        db.session.add(cred)

    db.session.commit()

    return f'''<div class="text-green-400 text-sm font-medium">
        Successfully connected to Indeed with {len(normalized)} cookies!
        <a href="" onclick="location.reload(); return false;"
           class="text-purple-400 underline ml-2">Refresh page</a>
    </div>'''


# ── Disconnect Platform ───────────────────────────────────────────────

@platform_bp.route('/disconnect/<platform>', methods=['POST'])
@login_required
def disconnect(platform):
    cred = PlatformCredential.query.filter_by(
        user_id=current_user.id, platform=platform
    ).first()

    if cred:
        db.session.delete(cred)
        db.session.commit()
        platform_label = 'Naukri' if platform == 'naukri' else 'Indeed'
        flash(f'Disconnected from {platform_label}.', 'success')

    return redirect(url_for('platform.settings'))


# ── Test Connection ───────────────────────────────────────────────────

@platform_bp.route('/test/<platform>', methods=['POST'])
@login_required
def test_connection(platform):
    cred = PlatformCredential.query.filter_by(
        user_id=current_user.id, platform=platform
    ).first()

    if not cred:
        if request.headers.get('HX-Request'):
            return '<span class="text-red-400 text-sm">No credentials found. Please connect first.</span>'
        flash('No credentials found.', 'error')
        return redirect(url_for('platform.settings'))

    try:
        result, cookies, status = login_and_search(
            platform=platform,
            email=cred.email,
            password=cred.get_password(),
            keyword='developer',
            stored_cookies=cred.session_cookies,
        )

        if 'successful' in status.lower() or 'already logged in' in status.lower():
            cred.is_connected = True
            if cookies:
                cred.session_cookies = cookies
            db.session.commit()
            msg = f'Connection verified! Found {result.get("total", 0)} jobs in test search.'
            if request.headers.get('HX-Request'):
                return f'<span class="text-green-400 text-sm">{msg}</span>'
            flash(msg, 'success')
        else:
            cred.is_connected = False
            db.session.commit()
            if request.headers.get('HX-Request'):
                return f'<span class="text-red-400 text-sm">{status}</span>'
            flash(status, 'error')

    except Exception as e:
        if request.headers.get('HX-Request'):
            return f'<span class="text-red-400 text-sm">Error: {str(e)}</span>'
        flash(f'Test error: {str(e)}', 'error')

    return redirect(url_for('platform.settings'))


# ── Search Tags CRUD ─────────────────────────────────────────────────

@platform_bp.route('/tags/add', methods=['POST'])
@login_required
def add_tag():
    keyword = request.form.get('keyword', '').strip()
    location = request.form.get('location', '').strip() or None
    platform = request.form.get('platform', 'both').strip()
    experience = request.form.get('experience', '').strip()

    if not keyword:
        flash('Keyword is required.', 'error')
        return redirect(url_for('platform.settings'))

    if platform not in ('naukri', 'indeed', 'both'):
        platform = 'both'

    if experience not in ('', 'fresher', '0-1'):
        experience = ''

    # Check for duplicate
    existing = SearchTag.query.filter_by(
        user_id=current_user.id, keyword=keyword, location=location,
        platform=platform, experience=experience
    ).first()

    if existing:
        flash('This search tag already exists.', 'info')
        return redirect(url_for('platform.settings'))

    tag = SearchTag(
        user_id=current_user.id,
        keyword=keyword,
        location=location,
        platform=platform,
        experience=experience,
    )
    db.session.add(tag)
    db.session.commit()

    flash(f'Search tag "{tag.display_name}" added.', 'success')
    return redirect(url_for('platform.settings'))


@platform_bp.route('/tags/<int:tag_id>/toggle', methods=['POST'])
@login_required
def toggle_tag(tag_id):
    tag = SearchTag.query.filter_by(id=tag_id, user_id=current_user.id).first_or_404()
    tag.is_active = not tag.is_active
    db.session.commit()

    if request.headers.get('HX-Request'):
        return render_template('platform/_tag_item.html', tag=tag)

    return redirect(url_for('platform.settings'))


@platform_bp.route('/tags/<int:tag_id>/delete', methods=['POST'])
@login_required
def delete_tag(tag_id):
    tag = SearchTag.query.filter_by(id=tag_id, user_id=current_user.id).first_or_404()
    db.session.delete(tag)
    db.session.commit()

    if request.headers.get('HX-Request'):
        return ''

    flash('Search tag deleted.', 'success')
    return redirect(url_for('platform.settings'))


# ── Sync Jobs (fallback POST) ────────────────────────────────────────

@platform_bp.route('/sync', methods=['POST'])
@login_required
def sync():
    credentials = PlatformCredential.query.filter_by(user_id=current_user.id).all()
    creds_dict = {c.platform: c for c in credentials}

    if not creds_dict:
        flash('No platform credentials configured. Please connect at least one platform.', 'error')
        return redirect(url_for('platform.settings'))

    tags = SearchTag.query.filter_by(user_id=current_user.id, is_active=True).all()

    if not tags:
        flash('No active search tags. Please add at least one search tag.', 'error')
        return redirect(url_for('platform.settings'))

    try:
        new_jobs_data = sync_jobs_for_tags(current_user.id, tags, creds_dict)

        added_count = 0
        skipped_count = 0

        # In-memory dedup set
        seen_keys = set()
        existing_jobs = SyncedJob.query.filter_by(user_id=current_user.id).with_entities(
            SyncedJob.platform, SyncedJob.title, SyncedJob.company
        ).all()
        for ej in existing_jobs:
            seen_keys.add((ej.platform, ej.title, ej.company))

        for job_data in new_jobs_data:
            job_key = (job_data['platform'], job_data['title'], job_data['company'])
            if job_key in seen_keys:
                skipped_count += 1
                continue

            seen_keys.add(job_key)
            synced_job = SyncedJob(**job_data)
            db.session.add(synced_job)
            added_count += 1

        for cred in credentials:
            cred.last_synced_at = datetime.utcnow()

        # Update sync settings timestamp
        ss = SyncSettings.query.filter_by(user_id=current_user.id).first()
        if ss:
            ss.last_synced_at = datetime.utcnow()

        db.session.commit()

        flash(f'Sync complete! {added_count} new jobs found, {skipped_count} duplicates skipped.', 'success')

    except Exception as e:
        db.session.rollback()
        flash(f'Sync failed: {str(e)}', 'error')

    return redirect(url_for('job_feed.index'))


# ── Live Sync via SSE ─────────────────────────────────────────────────

@platform_bp.route('/sync/stream')
@login_required
def sync_stream():
    user_id = current_user.id
    platform_only = request.args.get('platform', '')  # 'naukri', 'indeed', or '' for all

    def generate():
        credentials = PlatformCredential.query.filter_by(user_id=user_id).all()
        creds_dict = {c.platform: c for c in credentials}

        # If platform filter requested, only keep that platform's credentials
        if platform_only and platform_only in ('naukri', 'indeed'):
            creds_dict = {k: v for k, v in creds_dict.items() if k == platform_only}

        if not creds_dict:
            plat_label = platform_only.title() if platform_only else 'platform'
            yield _sse({'type': 'error', 'message': f'No {plat_label} credentials configured.'})
            return

        tags = SearchTag.query.filter_by(user_id=user_id, is_active=True).all()

        # Filter tags to only those that include the requested platform
        if platform_only:
            tags = [t for t in tags
                    if t.platform == platform_only or t.platform == 'both']

        if not tags:
            yield _sse({'type': 'error', 'message': 'No active search tags for this platform.'})
            return

        # Read manual max_pages from user settings (default 3)
        ss = SyncSettings.query.filter_by(user_id=user_id).first()
        max_pages = ss.manual_max_pages if ss else 3

        added_count = 0
        skipped_count = 0
        seen_keys = set()  # In-memory dedup for current sync batch

        # Pre-load existing job keys from DB to avoid duplicates
        existing_jobs = SyncedJob.query.filter_by(user_id=user_id).with_entities(
            SyncedJob.platform, SyncedJob.title, SyncedJob.company
        ).all()
        for ej in existing_jobs:
            seen_keys.add((ej.platform, ej.title, ej.company))

        for tag in tags:
            for event_type, data in sync_jobs_for_tag(user_id, tag, creds_dict,
                                                       max_pages=max_pages):
                if event_type == 'status':
                    yield _sse({'type': 'status', 'message': data})
                elif event_type == 'page_done':
                    yield _sse({'type': 'status',
                                'message': f'Finished page {data}, loading next...'})
                elif event_type == 'job':
                    # Deduplicate using in-memory set (fast & reliable)
                    job_key = (data['platform'], data['title'], data['company'])
                    if job_key in seen_keys:
                        skipped_count += 1
                        continue

                    seen_keys.add(job_key)
                    synced_job = SyncedJob(**data)
                    db.session.add(synced_job)
                    db.session.flush()
                    added_count += 1

                    # Render the card HTML
                    card_html = render_template('job_feed/_job_card.html',
                                               job=synced_job)
                    yield _sse({
                        'type': 'job',
                        'html': card_html,
                        'added': added_count,
                        'skipped': skipped_count,
                    })

        # Update timestamps
        for cred in credentials:
            cred.last_synced_at = datetime.utcnow()
        ss = SyncSettings.query.filter_by(user_id=user_id).first()
        if ss:
            ss.last_synced_at = datetime.utcnow()

        db.session.commit()
        yield _sse({
            'type': 'done',
            'added': added_count,
            'skipped': skipped_count,
        })

    return Response(
        stream_with_context(generate()),
        mimetype='text/event-stream',
        headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'},
    )


def _sse(data):
    """Format a dict as an SSE event string."""
    return f"data: {json.dumps(data)}\n\n"


# ── Sync Settings ─────────────────────────────────────────────────────

@platform_bp.route('/sync-settings', methods=['POST'])
@login_required
def save_sync_settings():
    auto_sync = request.form.get('auto_sync_enabled') == 'on'
    interval = request.form.get('sync_interval_minutes', 60, type=int)
    if interval not in (30, 60, 120):
        interval = 60

    ss = SyncSettings.query.filter_by(user_id=current_user.id).first()
    if not ss:
        ss = SyncSettings(user_id=current_user.id)
        db.session.add(ss)

    # Manual sync page limit
    max_pages = request.form.get('manual_max_pages', 3, type=int)
    if max_pages not in (1, 2, 3, 5, 10):
        max_pages = 3

    ss.auto_sync_enabled = auto_sync
    ss.sync_interval_minutes = interval
    ss.manual_max_pages = max_pages
    db.session.commit()

    flash('Sync settings updated.', 'success')
    return redirect(url_for('platform.settings'))


@platform_bp.route('/last-synced')
@login_required
def last_synced():
    """HTMX endpoint: returns 'Last synced X ago' text."""
    ss = SyncSettings.query.filter_by(user_id=current_user.id).first()
    ts = None
    if ss and ss.last_synced_at:
        ts = ss.last_synced_at
    else:
        cred = PlatformCredential.query.filter_by(user_id=current_user.id)\
            .order_by(PlatformCredential.last_synced_at.desc()).first()
        if cred and cred.last_synced_at:
            ts = cred.last_synced_at

    if not ts:
        return '<span class="text-gray-500 text-xs">Never synced</span>'

    diff = datetime.utcnow() - ts
    mins = int(diff.total_seconds() / 60)
    if mins < 1:
        ago = 'just now'
    elif mins < 60:
        ago = f'{mins}m ago'
    elif mins < 1440:
        ago = f'{mins // 60}h ago'
    else:
        ago = f'{mins // 1440}d ago'

    return f'<span class="text-gray-500 text-xs">Last synced {ago}</span>'
