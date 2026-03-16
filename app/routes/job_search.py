from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
from flask_login import login_required, current_user
from datetime import date

from app import db
from app.models.job import JobApplication
from app.models.platform import PlatformCredential
from app.services import naukri, indeed
from app.services.platform_browser import login_and_search

job_search_bp = Blueprint('job_search', __name__)


@job_search_bp.route('/')
@login_required
def index():
    return render_template('job_search/index.html',
                         naukri_experience=naukri.EXPERIENCE_OPTIONS,
                         indeed_experience=indeed.EXPERIENCE_OPTIONS,
                         indeed_date_posted=indeed.DATE_POSTED_OPTIONS)


@job_search_bp.route('/search')
@login_required
def search():
    """HTMX endpoint that searches Naukri or Indeed and returns partial results."""
    platform = request.args.get('platform', 'naukri')
    query = request.args.get('q', '').strip()
    location = request.args.get('location', '').strip()
    experience = request.args.get('experience', '')
    date_posted = request.args.get('date_posted', '')
    page = request.args.get('page', 1, type=int)

    if not query:
        return render_template('job_search/_results.html',
                             jobs=[], total=0, error='Please enter a search query.',
                             platform=platform, query=query, page=page)

    if platform == 'indeed':
        # Try Playwright browser if user has Indeed credentials
        cred = PlatformCredential.query.filter_by(
            user_id=current_user.id, platform='indeed'
        ).first()
        if cred:
            try:
                # Map experience for Indeed (pass as-is)
                browser_result, cookies, status = login_and_search(
                    platform='indeed', email=cred.email,
                    password=cred.get_password(), keyword=query,
                    location=location, page=page,
                    stored_cookies=cred.session_cookies,
                    experience=experience, max_pages=1,
                )
                if cookies:
                    cred.session_cookies = cookies
                    db.session.commit()
                result = browser_result
            except Exception:
                result = indeed.search_jobs(query, location, experience, date_posted, page)
        else:
            result = indeed.search_jobs(query, location, experience, date_posted, page)
    else:
        # Use Playwright browser with saved Naukri credentials (bypasses Akamai)
        cred = PlatformCredential.query.filter_by(
            user_id=current_user.id, platform='naukri'
        ).first()
        if cred:
            try:
                # Map experience: '0' -> 'fresher', '1' -> '0-1'
                exp_map = {'0': 'fresher', '1': '0-1'}
                browser_exp = exp_map.get(experience, '')
                browser_result, cookies, status = login_and_search(
                    platform='naukri', email=cred.email,
                    password=cred.get_password(), keyword=query,
                    location=location, page=page,
                    stored_cookies=cred.session_cookies,
                    experience=browser_exp, max_pages=1,
                )
                if cookies:
                    cred.session_cookies = cookies
                    db.session.commit()
                result = browser_result
            except Exception:
                result = naukri.search_jobs(query, location, experience, page)
        else:
            result = naukri.search_jobs(query, location, experience, page)

    return render_template('job_search/_results.html',
                         jobs=result['jobs'],
                         total=result['total'],
                         error=result['error'],
                         platform=platform,
                         query=query,
                         location=location,
                         experience=experience,
                         date_posted=date_posted,
                         page=page)


@job_search_bp.route('/import', methods=['POST'])
@login_required
def import_job():
    """Import a job from search results into the user's job tracker."""
    company = request.form.get('company', '').strip()
    role = request.form.get('role', '').strip()
    source = request.form.get('source', 'manual')
    url = request.form.get('url', '').strip() or None
    location = request.form.get('location', '').strip() or None
    salary_range = request.form.get('salary_range', '').strip() or None

    if not company or not role:
        if request.headers.get('HX-Request'):
            return '<span class="text-red-400 text-sm">Company and role are required.</span>', 400
        flash('Company and role are required.', 'error')
        return redirect(url_for('job_search.index'))

    # Check for duplicate (same company + role + source for this user)
    existing = JobApplication.query.filter_by(
        user_id=current_user.id,
        company=company,
        role=role,
        source=source,
    ).first()

    if existing:
        if request.headers.get('HX-Request'):
            return render_template('job_search/_import_status.html',
                                 status='duplicate',
                                 job_id=existing.id,
                                 company=company,
                                 role=role)
        flash(f'"{role}" at {company} already exists in your tracker.', 'info')
        return redirect(url_for('job_search.index'))

    job = JobApplication(
        user_id=current_user.id,
        company=company,
        role=role,
        source=source,
        url=url,
        location=location,
        salary_range=salary_range,
        status='wishlist',
        applied_date=date.today(),
    )
    db.session.add(job)
    db.session.commit()

    if request.headers.get('HX-Request'):
        return render_template('job_search/_import_status.html',
                             status='success',
                             job_id=job.id,
                             company=company,
                             role=role)

    flash(f'"{role}" at {company} imported successfully!', 'success')
    return redirect(url_for('jobs.detail', job_id=job.id))
