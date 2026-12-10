"""Small security helpers (owner "fix all" after the security check, 5 Dec 2026).

- client_ip(): the visitor's address. The X-Forwarded-For header can be typed by anyone, so it is only
  trusted when the app runs behind a known proxy (env TRUST_X_FORWARDED_FOR=True when hosted).
- Login lock: 5 wrong passwords for one email -> that email is locked for 15 minutes; 20 failures from
  one address -> that address is locked for 15 minutes. The Director is told once per lock.
- safe_csv_writer(): text that starts with = + - @ (or a tab / line break) is a formula to Excel and could
  run when the file is opened, so such text gets a leading apostrophe (shown as plain text).
"""
import csv
import re

from django.conf import settings
from django.core.cache import cache

MAX_FAILS_PER_EMAIL = 5
MAX_FAILS_PER_IP = 20
LOCK_SECONDS = 15 * 60


def client_ip(request):
    if request is None:
        return ''
    if getattr(settings, 'TRUST_X_FORWARDED_FOR', False):
        fwd = request.META.get('HTTP_X_FORWARDED_FOR')
        if fwd:
            return fwd.split(',')[0].strip()
    return (request.META.get('REMOTE_ADDR') or '').strip()


def _keys(email, ip):
    return f'login_fail:e:{email.lower()}', f'login_fail:ip:{ip}'


def login_locked(email, ip):
    ek, ik = _keys(email, ip)
    return (cache.get(ek, 0) >= MAX_FAILS_PER_EMAIL) or (cache.get(ik, 0) >= MAX_FAILS_PER_IP)


def record_login_failure(email, ip):
    """Count a wrong login. Returns True when this failure just locked the email."""
    ek, ik = _keys(email, ip)
    n = cache.get(ek, 0) + 1
    cache.set(ek, n, LOCK_SECONDS)
    cache.set(ik, cache.get(ik, 0) + 1, LOCK_SECONDS)
    return n == MAX_FAILS_PER_EMAIL


RESET_PER_EMAIL = 3      # "Forgot password" requests per email per hour
RESET_PER_IP = 10        # ... and per network address per hour
RESET_SECONDS = 60 * 60


def reset_allowed(email, ip):
    """Count a 'Forgot password' request; False once the hourly limit is reached (no email is sent then)."""
    ek, ik = f'pw_reset:e:{email.lower()}', f'pw_reset:ip:{ip}'
    e, i = cache.get(ek, 0), cache.get(ik, 0)
    if e >= RESET_PER_EMAIL or i >= RESET_PER_IP:
        return False
    cache.set(ek, e + 1, RESET_SECONDS)
    cache.set(ik, i + 1, RESET_SECONDS)
    return True


def clear_login_failures(email):
    cache.delete(_keys(email, '')[0])


_NUMBER = re.compile(r'^[+-]?\d+(\.\d+)?$')


def _safe(v):
    if isinstance(v, str) and v and v[0] in '=+-@\t\r' and not _NUMBER.match(v):
        return "'" + v
    return v


class _SafeWriter:
    def __init__(self, f, **kw):
        self._w = csv.writer(f, **kw)

    def writerow(self, row):
        return self._w.writerow([_safe(v) for v in row])

    def writerows(self, rows):
        for r in rows:
            self.writerow(r)


def safe_csv_writer(f, **kw):
    return _SafeWriter(f, **kw)
