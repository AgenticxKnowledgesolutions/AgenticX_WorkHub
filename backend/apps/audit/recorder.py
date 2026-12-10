"""Audit trail (requirement 4.13): who did what, to which record, when, from which IP, with before/after values.

How it works
- AuditRequestMiddleware remembers the current web request (per thread), so we know who is acting and their IP.
  (DRF sets request.user on the underlying Django request after token login, so it is available when saving.)
- Model changes are recorded automatically by signals (see signals.py) for the business tables.
- Logins, failed logins, logouts, password changes and document downloads are recorded explicitly with log_event().
- Passwords, tokens and similar secrets are never stored. Entries cannot be edited or deleted in the app.
"""
import threading
from datetime import date, datetime, time
from decimal import Decimal

_local = threading.local()

SECRET_WORDS = ('password', 'token', 'secret', 'key')


class AuditRequestMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        _local.request = request
        try:
            return self.get_response(request)
        finally:
            _local.request = None


def current_request():
    return getattr(_local, 'request', None)


def client_ip(request):
    if request is None:
        return None
    from apps.accounts.security import client_ip as _ip
    return _ip(request) or None


def current_actor():
    req = current_request()
    user = getattr(req, 'user', None) if req is not None else None
    return user if (user is not None and getattr(user, 'is_authenticated', False)) else None


def clean_value(v):
    """Make a value safe and readable for storage."""
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, (date, datetime, time)):
        return v.isoformat()
    return str(v)


def redact(d):
    return {k: ('***' if any(w in k.lower() for w in SECRET_WORDS) else v) for k, v in (d or {}).items()}


def log_event(action, module, target_id='', target_label='', details='', changes=None, actor=None, request=None):
    """Write one audit entry. Never raises (auditing must not break the real action)."""
    from .models import AuditLog
    try:
        request = request if request is not None else current_request()
        if actor is None:
            actor = current_actor()
        AuditLog.objects.create(
            actor=actor if (actor is not None and getattr(actor, 'pk', None)) else None,
            action=action[:100], module=module[:50], target_id=str(target_id or '')[:100],
            target_label=str(target_label or '')[:255], details=details or '',
            changes=redact(changes or {}), ip_address=client_ip(request),
        )
    except Exception:  # pragma: no cover - auditing failures are swallowed on purpose
        pass
