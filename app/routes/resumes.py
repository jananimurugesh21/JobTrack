from flask import Blueprint, render_template, request, redirect, url_for, flash, Response
from flask_login import login_required, current_user

from app import db
from app.models.resume import Resume

resumes_bp = Blueprint('resumes', __name__)


@resumes_bp.route('/')
@login_required
def index():
    resumes = Resume.query.filter_by(user_id=current_user.id).order_by(Resume.updated_at.desc()).all()
    return render_template('resumes/index.html', resumes=resumes)


@resumes_bp.route('/add', methods=['GET', 'POST'])
@login_required
def add():
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        if not name:
            flash('Resume name is required.', 'error')
            return render_template('resumes/form.html', resume=None)

        resume = Resume(
            user_id=current_user.id,
            name=name,
            html_content=request.form.get('html_content', DEFAULT_HTML),
            css_content=request.form.get('css_content', ''),
        )
        db.session.add(resume)
        db.session.commit()
        flash('Resume created!', 'success')
        return redirect(url_for('resumes.edit', resume_id=resume.id))

    return render_template('resumes/form.html', resume=None)


@resumes_bp.route('/<int:resume_id>/edit', methods=['GET', 'POST'])
@login_required
def edit(resume_id):
    resume = Resume.query.filter_by(id=resume_id, user_id=current_user.id).first_or_404()

    if request.method == 'POST':
        resume.name = request.form.get('name', resume.name).strip()
        resume.html_content = request.form.get('html_content', resume.html_content)
        resume.css_content = request.form.get('css_content', resume.css_content)
        db.session.commit()
        flash('Resume saved!', 'success')

        # If HTMX request, just return success indicator
        if request.headers.get('HX-Request'):
            return '<span class="text-green-400 text-sm">Saved!</span>'

        return redirect(url_for('resumes.edit', resume_id=resume.id))

    return render_template('resumes/editor.html', resume=resume)


@resumes_bp.route('/<int:resume_id>/preview')
@login_required
def preview(resume_id):
    resume = Resume.query.filter_by(id=resume_id, user_id=current_user.id).first_or_404()
    # Return raw HTML for iframe preview
    html = f"""<!DOCTYPE html>
<html><head><meta charset="UTF-8"><style>{resume.css_content or ''}</style></head>
<body>{resume.html_content}</body></html>"""
    return Response(html, mimetype='text/html')


@resumes_bp.route('/<int:resume_id>/pdf')
@login_required
def download_pdf(resume_id):
    resume = Resume.query.filter_by(id=resume_id, user_id=current_user.id).first_or_404()
    try:
        from weasyprint import HTML
        html_string = f"""<!DOCTYPE html>
<html><head><meta charset="UTF-8"><style>{resume.css_content or ''}</style></head>
<body>{resume.html_content}</body></html>"""
        pdf = HTML(string=html_string).write_pdf()
        return Response(
            pdf,
            mimetype='application/pdf',
            headers={'Content-Disposition': f'attachment; filename={resume.name}.pdf'}
        )
    except ImportError:
        flash('PDF export requires WeasyPrint. Install it with: pip install weasyprint', 'error')
        return redirect(url_for('resumes.edit', resume_id=resume.id))
    except Exception as e:
        flash(f'PDF generation error: {str(e)}', 'error')
        return redirect(url_for('resumes.edit', resume_id=resume.id))


@resumes_bp.route('/<int:resume_id>/duplicate', methods=['POST'])
@login_required
def duplicate(resume_id):
    resume = Resume.query.filter_by(id=resume_id, user_id=current_user.id).first_or_404()
    new_resume = Resume(
        user_id=current_user.id,
        name=f'{resume.name} (Copy)',
        html_content=resume.html_content,
        css_content=resume.css_content,
    )
    db.session.add(new_resume)
    db.session.commit()
    flash('Resume duplicated!', 'success')
    return redirect(url_for('resumes.edit', resume_id=new_resume.id))


@resumes_bp.route('/<int:resume_id>/delete', methods=['POST'])
@login_required
def delete(resume_id):
    resume = Resume.query.filter_by(id=resume_id, user_id=current_user.id).first_or_404()
    db.session.delete(resume)
    db.session.commit()
    flash('Resume deleted.', 'info')
    return redirect(url_for('resumes.index'))


DEFAULT_HTML = """<div style="font-family: 'Segoe UI', sans-serif; max-width: 800px; margin: 0 auto; padding: 40px;">
  <h1 style="color: #1a1a1a; margin-bottom: 4px;">Your Name</h1>
  <p style="color: #666; margin-bottom: 20px;">your.email@example.com | +91-XXXXXXXXXX | City, State</p>
  
  <h2 style="color: #2563eb; border-bottom: 2px solid #2563eb; padding-bottom: 4px;">Professional Summary</h2>
  <p>Write your professional summary here...</p>
  
  <h2 style="color: #2563eb; border-bottom: 2px solid #2563eb; padding-bottom: 4px;">Experience</h2>
  <h3 style="margin-bottom: 2px;">Job Title — Company Name</h3>
  <p style="color: #888; font-size: 0.9em;">Duration</p>
  <ul>
    <li>Achievement or responsibility</li>
  </ul>
  
  <h2 style="color: #2563eb; border-bottom: 2px solid #2563eb; padding-bottom: 4px;">Education</h2>
  <p><strong>Degree</strong> — Institution (Year)</p>
  
  <h2 style="color: #2563eb; border-bottom: 2px solid #2563eb; padding-bottom: 4px;">Skills</h2>
  <p>Skill 1, Skill 2, Skill 3</p>
</div>"""
