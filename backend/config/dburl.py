"""Read an online database address (Render free hosting, 10 Dec 2026).

DATABASE_URL looks like  postgresql://USER:PASSWORD@HOST:5432/postgres?sslmode=require
(Supabase: Project settings -> Database -> "Session pooler" connection string).
"""
from urllib.parse import parse_qs, unquote, urlparse


def parse_database_url(url):
    u = urlparse(url.strip())
    if u.scheme not in ('postgres', 'postgresql'):
        raise ValueError('DATABASE_URL must start with postgresql://')
    query = {k: v[-1] for k, v in parse_qs(u.query).items()}
    return {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': unquote(u.path.lstrip('/')) or 'postgres',
        'USER': unquote(u.username or ''),
        'PASSWORD': unquote(u.password or ''),
        'HOST': u.hostname or '',
        'PORT': str(u.port or 5432),
        # keep a connection open for a minute (faster pages), and check it is still alive before use
        'CONN_MAX_AGE': 60,
        'CONN_HEALTH_CHECKS': True,
        'OPTIONS': {'sslmode': query.get('sslmode', 'require')},
    }
