"""Small helpers to send in-app notifications. Never raises: a notification problem must not
break the action that caused it (approving leave, assigning a task, ...)."""
import logging

from apps.audit.recorder import current_actor

logger = logging.getLogger(__name__)

CLASSES_LINK = '/training?view=courses&tab=classes'


def user_of(employee):
    """Login of an Employee (or None)."""
    return getattr(employee, 'user', None) if employee is not None else None


def leaders(*roles):
    """Active logins with the given roles (default: Director)."""
    from apps.accounts.models import User
    return list(User.objects.filter(role__in=roles or ('director',), is_active=True))


def notify(recipients, title, message='', category='TASK', link='', level='INFO', include_actor=False):
    """Create one notification per recipient (Users or Employees; None and duplicates are skipped).
    The person who did the action is not notified about their own action unless include_actor=True."""
    from .models import Notification
    try:
        actor = current_actor()
        seen, rows = set(), []
        for r in recipients or []:
            user = r if hasattr(r, 'role') else user_of(r)
            if user is None or not user.is_active or user.pk in seen:
                continue
            if actor is not None and user.pk == actor.pk and not include_actor:
                continue
            seen.add(user.pk)
            rows.append(Notification(recipient=user, actor=actor, category=category, level=level,
                                     title=title[:200], message=message, link=link))
        if rows:
            Notification.objects.bulk_create(rows)
    except Exception:  # pragma: no cover - never block the real action
        logger.exception('Could not create notification: %s', title)
