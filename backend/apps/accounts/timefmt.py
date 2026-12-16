"""Owner, 16 Dec 2026: times shown to people are in AM/PM ('5:05 PM')."""


def ampm(t):
    """A time or datetime as '5:05 PM' (no leading zero)."""
    return t.strftime('%I:%M %p').lstrip('0') if t else ''
