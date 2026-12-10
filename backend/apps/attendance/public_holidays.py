"""Kerala public holidays (owner, 3 Dec 2026: "public holidays in the usual calendar are company holidays").

Source for 2027: Government of Kerala public holiday list as published (G.O.(P) No. 22/2026/GAD, via
instapdf.in / kppha.in; cross-checked with govtcalendar.org and calendarkerala.com, Dec 2026). Festival
dates that follow the moon (Id, Bakrid, Muharram) can move by a day: the Director/Admin can edit the list
on the Attendance page. Holidays that fall on a Sunday are skipped (Sunday is already off).
Add a new year here when the Government publishes it, then run `python manage.py load_public_holidays`.
"""
from datetime import date

KERALA_PUBLIC_HOLIDAYS = {
    2026: [
        (date(2026, 12, 25), 'Christmas'),
    ],
    2027: [
        (date(2027, 1, 2), 'Mannam Jayanthi'),
        (date(2027, 1, 26), 'Republic Day'),
        (date(2027, 3, 6), 'Maha Sivarathri'),
        (date(2027, 3, 10), 'Id-ul-Fitr (Ramzan)'),
        (date(2027, 3, 25), 'Maundy Thursday'),
        (date(2027, 3, 26), 'Good Friday'),
        (date(2027, 4, 14), 'Dr. B.R. Ambedkar Jayanthi'),
        (date(2027, 4, 15), 'Vishu'),
        (date(2027, 5, 1), 'May Day'),
        (date(2027, 5, 17), 'Id-ul-Adha (Bakrid)'),
        (date(2027, 6, 15), 'Muharram'),
        (date(2027, 8, 2), 'Karkadaka Vavu'),
        (date(2027, 8, 15), 'Independence Day'),
        (date(2027, 8, 24), 'Sree Krishna Jayanthi'),
        (date(2027, 8, 28), 'Ayyankali Jayanthi'),
        (date(2027, 9, 12), 'First Onam'),
        (date(2027, 9, 13), 'Thiruvonam'),
        (date(2027, 9, 14), 'Third Onam / Sree Narayana Guru Jayanthi'),
        (date(2027, 9, 21), 'Sree Narayana Guru Samadhi'),
        (date(2027, 10, 2), 'Gandhi Jayanthi'),
        (date(2027, 10, 8), 'Mahanavami'),
        (date(2027, 10, 9), 'Vijayadasami'),
        (date(2027, 10, 29), 'Deepavali'),
        (date(2027, 12, 25), 'Christmas'),
    ],
}


def load_public_holidays(year, user=None, today=None):
    """Add the year's public holidays that are not there yet (Sundays and past days skipped).
    Returns the list of dates added. Only runs when someone asks (button / command), so a day the
    Director/Admin removed stays removed unless they load the list again."""
    from django.db import transaction
    from django.utils import timezone
    from .holidays import holiday_added
    from .models import Holiday
    today = today or timezone.localdate()
    added = []
    for d, name in KERALA_PUBLIC_HOLIDAYS.get(year, []):
        if d.weekday() == 6 or d < today or Holiday.objects.filter(date=d).exists():
            continue
        with transaction.atomic():
            Holiday.objects.create(date=d, name=name, kind='PUBLIC', created_by=user)
            holiday_added(d, user)
        added.append(d)
    return added
