"""Local-only email "sender": saves each email as a plain, readable .txt file in backend/sent_emails/
(one file per email, named by time and recipient). Used until real email (SMTP) is set up on hosting."""
import os
import re
from datetime import datetime

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend


class ReadableFileEmailBackend(BaseEmailBackend):
    def send_messages(self, email_messages):
        folder = getattr(settings, 'EMAIL_FILE_PATH', None) or os.path.join(settings.BASE_DIR, 'sent_emails')
        os.makedirs(folder, exist_ok=True)
        sent = 0
        for msg in email_messages:
            to = ', '.join(msg.to)
            safe_to = re.sub(r'[^A-Za-z0-9._-]+', '_', msg.to[0] if msg.to else 'unknown')
            stamp = datetime.now().strftime('%Y-%m-%d_%H-%M-%S-%f')
            path = os.path.join(folder, f'{stamp}_{safe_to}.txt')
            with open(path, 'w', encoding='utf-8') as fh:
                fh.write(f'From:    {msg.from_email}\nTo:      {to}\nSubject: {msg.subject}\n'
                         f'Date:    {datetime.now():%d %b %Y %H:%M}\n{"-" * 70}\n\n{msg.body}\n')
            sent += 1
        return sent
