"""Small security helpers (owner "fix all" after the security check, 5 Dec 2026).

- client_ip(): the visitor's address. The X-Forwarded-For header can be typed by anyone, so it is only
  trusted when the app runs behind a known proxy (env TRUST_X_FORWARDED_FOR=True when hosted).
- Login lock: 5 wrong passwords for one email -> that email is locked for 10 minutes (owner, 21 Dec 2026;
  was 15); 20 failures from one address (50 since 21 Dec 2026; the office shares one) -> that address is locked for 10 minutes. The sign-in page shows
  the time left. The Director is told once per lock.
- safe_csv_writer(): text that starts with = + - @ (or a tab / line break) is a formula to Excel and could
  run when the file is opened, so such text gets a leading apostrophe (shown as plain text).
"""
import csv
import math
import re
import time

from django.conf import settings
from django.core.cache import cache

MAX_FAILS_PER_EMAIL = 5
MAX_FAILS_PER_IP = 50   # owner, 21 Dec 2026: the whole office shares one connection (was 20)
LOCK_SECONDS = 10 * 60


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


def _left(key):
    until = cache.get(key)
    return max(0, math.ceil(until - time.time())) if until else 0


def login_locked(email, ip):
    """Seconds until the lock ends (0 = not locked)."""
    ek, ik = _keys(email, ip)
    return max(_left('lock_until:' + ek), _left('lock_until:' + ik))


def record_login_failure(email, ip):
    """Count a wrong login. Returns True when this failure just locked the email."""
    ek, ik = _keys(email, ip)
    n = cache.get(ek, 0) + 1
    i = cache.get(ik, 0) + 1
    cache.set(ek, n, LOCK_SECONDS)
    cache.set(ik, i, LOCK_SECONDS)
    until = time.time() + LOCK_SECONDS
    if n >= MAX_FAILS_PER_EMAIL:
        cache.set('lock_until:' + ek, until, LOCK_SECONDS)
        cache.delete(ek)          # a fresh 5 tries once the lock ends
    if i >= MAX_FAILS_PER_IP:
        cache.set('lock_until:' + ik, until, LOCK_SECONDS)
        cache.delete(ik)
    return n >= MAX_FAILS_PER_EMAIL


def change_pw_locked(user):
    """Seconds left on the change-password pause for this login (0 = free)."""
    return _left(f'lock_until:pwchange:{user.pk}')


def record_change_pw_failure(user):
    """Wrong current password in "Change password" (owner, 21 Dec 2026): 5 in a row -> 10 minutes' pause.
    Returns True when this one started the pause."""
    key = f'pwchange:{user.pk}'
    n = cache.get(key, 0) + 1
    if n >= MAX_FAILS_PER_EMAIL:
        cache.set('lock_until:' + key, time.time() + LOCK_SECONDS, LOCK_SECONDS)
        cache.delete(key)
        return True
    cache.set(key, n, LOCK_SECONDS)
    return False


def clear_change_pw_failures(user):
    cache.delete(f'pwchange:{user.pk}')
    cache.delete(f'lock_until:pwchange:{user.pk}')


def lock_message(seconds):
    m, s = divmod(int(seconds), 60)
    left = f'{m} min {s:02d} sec' if m else f'{s} sec'
    return f'Too many wrong attempts. Please try again in {left}, or use "Forgot password?".'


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
    ek = _keys(email, '')[0]
    cache.delete(ek)
    cache.delete('lock_until:' + ek)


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
