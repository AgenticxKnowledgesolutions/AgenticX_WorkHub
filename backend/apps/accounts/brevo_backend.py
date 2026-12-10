"""Send email through Brevo's web service (Render free hosting, 10 Dec 2026).

Render's free plan blocks normal email sending (SMTP ports), but web requests (https) are allowed.
Brevo's free plan sends up to 300 emails a day. Settings: BREVO_API_KEY, and DEFAULT_FROM_EMAIL
("AgenticX WorkHub <address>") where the address is a sender verified in Brevo.
"""
import json
import logging
import urllib.error
import urllib.request
from email.utils import parseaddr

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend

log = logging.getLogger('apps.accounts')
API_URL = 'https://api.brevo.com/v3/smtp/email'


def _person(address):
    name, email = parseaddr(address)
    return {'email': email, 'name': name} if name else {'email': email}


def build_payload(message):
    payload = {
        'sender': _person(message.from_email or settings.DEFAULT_FROM_EMAIL),
        'to': [_person(a) for a in message.to],
        'subject': message.subject,
        'textContent': message.body or ' ',
    }
    for content, mimetype in getattr(message, 'alternatives', None) or []:
        if mimetype == 'text/html':
            payload['htmlContent'] = content
    if message.cc:
        payload['cc'] = [_person(a) for a in message.cc]
    if message.bcc:
        payload['bcc'] = [_person(a) for a in message.bcc]
    if message.reply_to:
        payload['replyTo'] = _person(message.reply_to[0])
    return payload


class BrevoEmailBackend(BaseEmailBackend):
    def send_messages(self, email_messages):
        sent = 0
        for message in email_messages:
            if not message.to:
                continue
            data = json.dumps(build_payload(message)).encode('utf-8')
            req = urllib.request.Request(API_URL, data=data, method='POST', headers={
                'api-key': settings.BREVO_API_KEY, 'content-type': 'application/json', 'accept': 'application/json'})
            try:
                with urllib.request.urlopen(req, timeout=20) as resp:
                    if 200 <= resp.status < 300:
                        sent += 1
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode('utf-8', 'replace')[:300]
                log.error('Brevo refused the email to %s: %s %s', message.to, exc.code, detail)
                if not self.fail_silently:
                    raise RuntimeError(f'Email could not be sent (Brevo {exc.code}): {detail}') from exc
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                log.error('Brevo could not be reached: %s', exc)
                if not self.fail_silently:
                    raise RuntimeError(f'Email could not be sent: {exc}') from exc
        return sent
