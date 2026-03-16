from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_required, current_user

from app import db
from app.models.template import Template

templates_bp = Blueprint('msg_templates', __name__)


@templates_bp.route('/')
@login_required
def index():
    category = request.args.get('category', '')
    query = Template.query.filter_by(user_id=current_user.id)
    if category:
        query = query.filter_by(category=category)
    templates = query.order_by(Template.updated_at.desc()).all()
    return render_template('msg_templates/index.html', templates=templates, category_filter=category)


@templates_bp.route('/add', methods=['GET', 'POST'])
@login_required
def add():
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        if not name:
            flash('Template name is required.', 'error')
            return render_template('msg_templates/form.html', template=None)

        tmpl = Template(
            user_id=current_user.id,
            name=name,
            category=request.form.get('category', 'email'),
            subject=request.form.get('subject', '').strip() or None,
            body=request.form.get('body', '').strip(),
        )
        db.session.add(tmpl)
        db.session.commit()
        flash('Template created!', 'success')
        return redirect(url_for('msg_templates.index'))

    return render_template('msg_templates/form.html', template=None)


@templates_bp.route('/<int:template_id>/edit', methods=['GET', 'POST'])
@login_required
def edit(template_id):
    tmpl = Template.query.filter_by(id=template_id, user_id=current_user.id).first_or_404()

    if request.method == 'POST':
        tmpl.name = request.form.get('name', tmpl.name).strip()
        tmpl.category = request.form.get('category', tmpl.category)
        tmpl.subject = request.form.get('subject', '').strip() or None
        tmpl.body = request.form.get('body', '').strip()
        db.session.commit()
        flash('Template updated!', 'success')
        return redirect(url_for('msg_templates.index'))

    return render_template('msg_templates/form.html', template=tmpl)


@templates_bp.route('/<int:template_id>/delete', methods=['POST'])
@login_required
def delete(template_id):
    tmpl = Template.query.filter_by(id=template_id, user_id=current_user.id).first_or_404()
    db.session.delete(tmpl)
    db.session.commit()
    flash('Template deleted.', 'info')
    return redirect(url_for('msg_templates.index'))


@templates_bp.route('/seed', methods=['POST'])
@login_required
def seed_defaults():
    """Seed default cold email/message templates."""
    existing = Template.query.filter_by(user_id=current_user.id).count()
    if existing > 0:
        flash('You already have templates. Defaults not added.', 'info')
        return redirect(url_for('msg_templates.index'))

    defaults = [
        {
            'name': 'Cold Email to Recruiter',
            'category': 'email',
            'subject': 'Application for {{role}} position at {{company}}',
            'body': """Dear {{name}},

I hope this message finds you well. My name is {{your_name}}, and I'm writing to express my strong interest in the {{role}} position at {{company}}.

With my background in Java full-stack development, including hands-on experience with Core Java, Spring Boot, REST APIs, and MySQL, I believe I can contribute meaningfully to your team.

I've attached my resume for your review. I'd welcome the opportunity to discuss how my skills align with your team's needs.

Thank you for your time and consideration.

Best regards,
{{your_name}}
{{your_email}}
{{your_phone}}""",
        },
        {
            'name': 'LinkedIn Connection Request',
            'category': 'linkedin',
            'subject': None,
            'body': """Hi {{name}}, I came across your profile and noticed you work at {{company}}. I'm a Java developer actively looking for {{role}} opportunities. I'd love to connect and learn more about the team. Thank you!""",
        },
        {
            'name': 'LinkedIn Follow-Up Message',
            'category': 'linkedin',
            'subject': None,
            'body': """Hi {{name}},

Thank you for connecting! I noticed {{company}} has openings for {{role}} positions. I'm very interested in this opportunity and believe my skills in Java, Spring Boot, and REST APIs would be a great fit.

Would you be open to a brief chat or could you point me to the right person to reach out to?

Thanks,
{{your_name}}""",
        },
        {
            'name': 'WhatsApp Job Inquiry',
            'category': 'whatsapp',
            'subject': None,
            'body': """Hi {{name}},

I found your post about the {{role}} opening at {{company}}. I'm a Java Full Stack Developer with experience in Core Java, Servlets, Spring Boot, and MySQL.

I'm very interested in this opportunity. Could you share more details or let me know the application process?

Thank you!
{{your_name}}""",
        },
        {
            'name': 'Referral Request',
            'category': 'email',
            'subject': 'Referral Request for {{role}} at {{company}}',
            'body': """Hi {{name}},

I hope you're doing well! I noticed that {{company}} is hiring for a {{role}} position, and I'm very interested in applying.

Given your experience at {{company}}, I was wondering if you'd be open to referring me for this role. I've attached my resume for your reference.

I'd really appreciate any guidance or support you can offer.

Thank you so much!

Best,
{{your_name}}""",
        },
        {
            'name': 'Thank You After Interview',
            'category': 'email',
            'subject': 'Thank You - {{role}} Interview at {{company}}',
            'body': """Dear {{name}},

Thank you for taking the time to interview me for the {{role}} position at {{company}}. I enjoyed our conversation and learning more about the team and the work you're doing.

I'm very excited about the opportunity and am confident that my skills and experience align well with what you're looking for. I look forward to hearing from you about the next steps.

Please don't hesitate to reach out if you need any additional information.

Best regards,
{{your_name}}""",
        },
    ]

    for tmpl_data in defaults:
        tmpl = Template(user_id=current_user.id, **tmpl_data)
        db.session.add(tmpl)

    db.session.commit()
    flash(f'{len(defaults)} default templates added!', 'success')
    return redirect(url_for('msg_templates.index'))
