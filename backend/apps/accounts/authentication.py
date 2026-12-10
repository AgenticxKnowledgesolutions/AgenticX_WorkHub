"""Logins end after a period of no use (logic-gap fix, 2 Dec 2026).

A WorkHub login (token) that has not been used for LOGIN_IDLE_DAYS days stops working and the person
must log in again, so a forgotten or stolen browser does not stay logged in for ever. While someone
keeps using WorkHub their login stays active (the token's date is renewed at most once an hour)."""
from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from rest_framework.authentication import TokenAuthentication
from rest_framework.exceptions import AuthenticationFailed


def idle_limit():
    return timedelta(days=getattr(settings, 'LOGIN_IDLE_DAYS', 7))


def token_expired(token):
    return timezone.now() - token.created > idle_limit()


class ExpiringTokenAuthentication(TokenAuthentication):
    def authenticate_credentials(self, key):
        user, token = super().authenticate_credentials(key)
        now = timezone.now()
        if token_expired(token):
            token.delete()
            raise AuthenticationFailed('Your login has expired because it was not used for a while. Please log in again.')
        if now - token.created > timedelta(hours=1):
            type(token).objects.filter(pk=token.pk).update(created=now)
        return user, token
