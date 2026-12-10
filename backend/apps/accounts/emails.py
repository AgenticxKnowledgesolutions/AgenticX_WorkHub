"""Login emails for employees (owner decision, 21 Nov 2026; professional HTML layout 9 Dec 2026).

- When an employee is added (or their email changes), they get a "Welcome / set your password" email
  with a one-time link (valid 3 days).
- When their details are edited, they get a short "your profile was updated" email.
- "Forgot password?" and "Resend" send a fresh one-time link.
- No password is ever written in an email.

Every email is sent as HTML (branded, with a button) plus a plain-text version for simple mail apps.
Links use settings.SITE_URL: on this computer http://127.0.0.1:8000, on the server the real address
(set SITE_URL in backend/.env or backend/email.env).
"""
from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import EmailMultiAlternatives
from django.utils.encoding import force_bytes
from django.utils.html import escape
from django.utils.http import urlsafe_base64_encode

COMPANY = 'AgenticX Knowledge Solutions LLP'
PRODUCT = 'AgenticX WorkHub'
ADDRESS = 'Kollam, Kerala'


def set_password_link(user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    return f'{settings.SITE_URL}/set-password?uid={uid}&token={token}'


def _first_name(employee):
    return (employee.full_name or '').split()[0] if employee and employee.full_name else 'there'


# ---------------------------------------------------------------- layout
def _html(*, preheader, heading, greeting, paragraphs, details=None, items=None, button=None, link_note=None, notes=None):
    """A simple, widely supported email layout (tables + inline styles, no images)."""
    p_style = 'margin:0 0 14px;font-size:14px;line-height:22px;color:#334155;'
    parts = [f'<p style="{p_style}">{escape(greeting)}</p>']
    parts += [f'<p style="{p_style}">{escape(t)}</p>' for t in paragraphs]
    if details:
        rows = ''.join(
            f'<tr><td style="padding:8px 12px;font-size:13px;color:#64748b;width:38%;border-bottom:1px solid #e2e8f0;">{escape(k)}</td>'
            f'<td style="padding:8px 12px;font-size:13px;color:#0f172a;font-weight:600;border-bottom:1px solid #e2e8f0;">{escape(v)}</td></tr>'
            for k, v in details if v)
        parts.append(f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
                     f'style="border:1px solid #e2e8f0;border-radius:8px;border-collapse:separate;margin:4px 0 20px;">{rows}</table>')
    if items:
        lis = ''.join(f'<li style="margin:0 0 6px;">{escape(i)}</li>' for i in items)
        parts.append(f'<ul style="margin:0 0 18px;padding-left:20px;font-size:14px;line-height:22px;color:#0f172a;">{lis}</ul>')
    if button:
        text, url = button
        parts.append(
            '<table role="presentation" cellpadding="0" cellspacing="0" style="margin:6px 0 22px;"><tr>'
            f'<td style="border-radius:8px;background:#2563eb;">'
            f'<a href="{escape(url)}" style="display:inline-block;padding:12px 26px;font-size:14px;font-weight:700;'
            f'color:#ffffff;text-decoration:none;border-radius:8px;">{escape(text)}</a></td></tr></table>')
    if link_note:
        label, url = link_note
        parts.append(f'<p style="margin:0 0 18px;font-size:12px;line-height:18px;color:#64748b;">{escape(label)}<br>'
                     f'<a href="{escape(url)}" style="color:#2563eb;word-break:break-all;">{escape(url)}</a></p>')
    for n in notes or []:
        parts.append(f'<p style="margin:0 0 10px;font-size:12px;line-height:18px;color:#64748b;">{escape(n)}</p>')
    body = ''.join(parts)
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(heading)}</title></head>
<body style="margin:0;padding:0;background:#f1f5f9;font-family:Segoe UI,Roboto,Helvetica,Arial,sans-serif;">
<span style="display:none;max-height:0;overflow:hidden;opacity:0;">{escape(preheader)}</span>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f1f5f9;padding:24px 12px;">
<tr><td align="center">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px;background:#ffffff;border-radius:12px;overflow:hidden;border:1px solid #e2e8f0;">
    <tr><td style="background:#0a1128;padding:20px 28px;">
      <span style="font-size:18px;font-weight:800;color:#ffffff;letter-spacing:-0.2px;">AgenticX</span>
      <span style="font-size:18px;font-weight:600;color:#22d3ee;"> WorkHub</span>
    </td></tr>
    <tr><td style="padding:28px 28px 8px;">
      <h1 style="margin:0 0 18px;font-size:20px;line-height:28px;color:#0f172a;">{escape(heading)}</h1>
      {body}
      <p style="margin:18px 0 0;font-size:14px;line-height:22px;color:#334155;">Regards,<br><strong>{COMPANY}</strong></p>
    </td></tr>
    <tr><td style="padding:20px 28px 24px;">
      <p style="margin:0;padding-top:16px;border-top:1px solid #e2e8f0;font-size:11px;line-height:17px;color:#94a3b8;">
        This is an automated message from {PRODUCT}, the internal workspace of {COMPANY}, {ADDRESS}.
        Please do not reply to this email. For help, contact the office administration.
      </p>
    </td></tr>
  </table>
</td></tr></table>
</body></html>'''


def _text(*, heading, preheader=None, greeting, paragraphs, details=None, items=None, button=None, link_note=None, notes=None):
    lines = [heading, '=' * len(heading), '', greeting, '']
    for t in paragraphs:
        lines += [t, '']
    if details:
        w = max(len(k) for k, v in details if v) if any(v for _, v in details) else 0
        lines += [f'  {k.ljust(w)} : {v}' for k, v in details if v] + ['']
    if items:
        lines += [f'  - {i}' for i in items] + ['']
    if button:
        lines += [f'{button[0]}:', button[1], '']
    for n in notes or []:
        lines += [n, '']
    lines += ['Regards,', COMPANY, '', '--',
              f'This is an automated message from {PRODUCT}, the internal workspace of {COMPANY}, {ADDRESS}.',
              'Please do not reply to this email. For help, contact the office administration.']
    return '\n'.join(lines)


def _send(to, subject, **content):
    msg = EmailMultiAlternatives(subject, _text(**content), settings.DEFAULT_FROM_EMAIL, [to])
    msg.attach_alternative(_html(**content), 'text/html')
    msg.send(fail_silently=False)


def _account_details(user, employee):
    return [
        ('Employee ID', employee.employee_id),
        ('Name', employee.full_name),
        ('Login email', user.email),
        ('Role', user.get_role_display()),
        ('Designation', getattr(employee.designation, 'title', '') if employee.designation_id else ''),
        ('Department', getattr(employee.department, 'name', '') if employee.department_id else ''),
    ]


# ---------------------------------------------------------------- emails
def send_login_invite(user, employee, reason='welcome'):
    """reason: 'welcome' (new employee), 'email_changed', 'resend', or 'reset' (Forgot password)."""
    link = set_password_link(user)
    days = settings.PASSWORD_RESET_TIMEOUT // 86400
    site = f'{settings.SITE_URL}/'
    greeting = f'Dear {_first_name(employee)},'
    expiry = (f'For your security, this link can be used only once and expires in {days} days. '
              f'If it has expired, use "Forgot password?" on the sign-in page to get a new one.')
    never = 'AgenticX will never ask you for your password by email, phone or message.'

    if reason == 'reset':
        subject = f'Reset your {PRODUCT} password'
        content = dict(
            preheader='A link to choose a new password for your WorkHub account.',
            heading='Password reset request', greeting=greeting,
            paragraphs=[f'We received a request to reset the password for your {PRODUCT} account ({user.email}).',
                        'Click the button below to choose a new password.'],
            button=('Reset password', link),
            link_note=('If the button does not work, copy and paste this link into your browser:', link),
            notes=[expiry, 'If you did not request a password reset, you can safely ignore this email. '
                           'Your current password will continue to work.', never])
    elif reason == 'email_changed':
        subject = f'Your {PRODUCT} login email has been updated'
        content = dict(
            preheader='Your WorkHub sign-in email has changed. Set your password to continue.',
            heading='Your login email has been updated', greeting=greeting,
            paragraphs=[f'The email address you use to sign in to {PRODUCT} has been changed to {user.email}.',
                        'Please set your password using the button below to continue using your account.'],
            details=_account_details(user, employee),
            button=('Set your password', link),
            link_note=('If the button does not work, copy and paste this link into your browser:', link),
            notes=[expiry, 'If you did not expect this change, please contact the office administration immediately.', never])
    elif reason == 'resend':
        subject = f'Set your {PRODUCT} password'
        content = dict(
            preheader='A new link to set your WorkHub password.',
            heading='Set your password', greeting=greeting,
            paragraphs=[f'As requested, here is a new link to set the password for your {PRODUCT} account.',
                        'Any earlier link will stop working once your password is set.'],
            details=_account_details(user, employee)[:4],
            button=('Set your password', link),
            link_note=('If the button does not work, copy and paste this link into your browser:', link),
            notes=[expiry, never])
    else:  # welcome
        subject = f'Welcome to {PRODUCT}: set up your account'
        content = dict(
            preheader='Your WorkHub account is ready. Set your password to get started.',
            heading=f'Welcome to {PRODUCT}', greeting=greeting,
            paragraphs=[f'An account has been created for you on {PRODUCT}, the internal workspace of {COMPANY} '
                        'for attendance, leave, tasks, daily reports and training.',
                        'To get started, please set your password using the button below.'],
            details=_account_details(user, employee),
            button=('Set your password', link),
            link_note=('If the button does not work, copy and paste this link into your browser:', link),
            notes=[expiry,
                   f'After setting your password, sign in at {site} with your login email. We recommend using your '
                   'phone and allowing location access, so that office check-in can be confirmed.',
                   never])
    _send(user.email, subject, **content)


def send_profile_updated(user, employee, changes):
    """changes: list of human-readable field names that changed."""
    if not changes:
        return
    _send(user.email, f'Your {PRODUCT} profile has been updated',
          preheader='Some of your employee details were changed in WorkHub.',
          heading='Your profile has been updated', greeting=f'Dear {_first_name(employee)},',
          paragraphs=[f'The following details in your {PRODUCT} profile have been updated:'],
          items=changes,
          button=('View your profile', f'{settings.SITE_URL}/'),
          notes=[f'Your sign-in email remains {user.email}.',
                 'If any of these changes look incorrect, please contact the office administration.'])


def send_test(to):
    """Used by 'manage.py send_test_email' to check the email settings."""
    _send(to, f'{PRODUCT}: test email',
          preheader='Email sending from WorkHub is working.',
          heading='Test email', greeting='Hello,',
          paragraphs=[f'This is a test message from {PRODUCT}. If you can read this, email sending is set up correctly.'],
          details=[('Sent from', settings.DEFAULT_FROM_EMAIL), ('Links in emails point to', settings.SITE_URL)],
          button=(f'Open {PRODUCT}', f'{settings.SITE_URL}/'))


def real_email_on():
    """True when emails are really sent (Gmail/SMTP on a normal server, or Brevo on Render)."""
    backend = settings.EMAIL_BACKEND.lower()
    return 'smtp' in backend or 'brevo' in backend
