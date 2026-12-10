"""Encrypted text fields for PAN, PF UAN, ESI number and bank account (owner "fix all", 5 Dec 2026).

The database only holds scrambled text ("enc:..."), so a copy of the database file (or an old backup)
does not show these numbers. The app decrypts them when it reads them.

The key:
- env FIELD_ENCRYPTION_KEY (use this when hosted), otherwise
- a key file created on first use OUTSIDE the project folder, so OneDrive does not copy it:
  %LOCALAPPDATA%\\AgenticXWorkHub\\field.key on Windows (or ~/.agenticx_workhub/field.key).
  Path can be changed with env FIELD_ENCRYPTION_KEY_FILE.
IMPORTANT: keep a safe copy of the key. Without it the stored numbers cannot be read again
(employees would have to re-enter them). Empty values are stored empty (not encrypted).
"""
import os
from functools import lru_cache
from pathlib import Path

from django.db import models

PREFIX = 'enc:'


def key_file_path():
    custom = os.environ.get('FIELD_ENCRYPTION_KEY_FILE')
    if custom:
        return Path(custom)
    base = os.environ.get('LOCALAPPDATA')
    return (Path(base) / 'AgenticXWorkHub' if base else Path.home() / '.agenticx_workhub') / 'field.key'


@lru_cache(maxsize=1)
def _fernet():
    from cryptography.fernet import Fernet
    key = os.environ.get('FIELD_ENCRYPTION_KEY', '').strip()
    if not key:
        p = key_file_path()
        if p.exists():
            key = p.read_text().strip()
        else:
            p.parent.mkdir(parents=True, exist_ok=True)
            key = Fernet.generate_key().decode()
            p.write_text(key)
    return Fernet(key.encode())


def encrypt(value):
    if value in (None, '') or str(value).startswith(PREFIX):
        return value
    return PREFIX + _fernet().encrypt(str(value).encode()).decode()


def decrypt(value):
    if not value or not str(value).startswith(PREFIX):
        return value          # empty, or an old value saved before encryption
    from cryptography.fernet import InvalidToken
    try:
        return _fernet().decrypt(value[len(PREFIX):].encode()).decode()
    except InvalidToken:
        return ''             # wrong / lost key: show nothing rather than scrambled text


class EncryptedTextField(models.TextField):
    def from_db_value(self, value, expression, connection):
        return decrypt(value)

    def to_python(self, value):
        return decrypt(value) if isinstance(value, str) else value

    def get_prep_value(self, value):
        return encrypt(super().get_prep_value(value))
