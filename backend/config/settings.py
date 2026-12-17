"""
Django settings for AgenticX WorkHub project.
Built for AgenticX Knowledge Solutions LLP.
"""
from pathlib import Path
import os
import sys

BASE_DIR = Path(__file__).resolve().parent.parent

# Add apps directory to sys.path so we can import apps directly or via apps.xxx
sys.path.insert(0, str(BASE_DIR))
sys.path.insert(0, str(BASE_DIR / 'apps'))

def _load_env_file(path):
    """Hosting (8 Dec 2026): read KEY=value lines from backend/.env into the environment.
    Values already set by the server win. Only used on the hosting server: this computer's .env
    holds PostgreSQL test settings that must not switch the local app away from SQLite."""
    try:
        lines = Path(path).read_text(encoding='utf-8').splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in '"\'':
            value = value[1:-1]
        os.environ.setdefault(key.strip(), value)


if os.environ.get('WORKHUB_SERVER') == '1':
    _load_env_file(BASE_DIR / '.env')
# Email settings only (9 Dec 2026): backend/email.env is read on this computer too, so real email can be
# tested before hosting. Private (contains the Gmail app password); never uploaded (.gitignore).
_load_env_file(BASE_DIR / 'email.env')

# Developer mode (security fix 5 Dec 2026): ON only when started with manage.py on this computer.
# A hosting server (gunicorn/uwsgi etc. load config/wsgi.py or asgi.py, which set WORKHUB_SERVER=1)
# is always OFF unless DEBUG=True is set on purpose.
_debug_default = 'False' if os.environ.get('WORKHUB_SERVER') == '1' else 'True'
DEBUG = os.environ.get('DEBUG', _debug_default).lower() in ('true', '1', 'yes')

# Only trust the X-Forwarded-For header (visitor address) behind your own proxy when hosted.
TRUST_X_FORWARDED_FOR = os.environ.get('TRUST_X_FORWARDED_FOR', 'False').lower() in ('true', '1', 'yes')

# Security (logic-gap fix 2 Dec 2026). On this computer (DEBUG on) nothing changes. When hosted
# (DEBUG=False) a real SECRET_KEY and ALLOWED_HOSTS are required, or the app refuses to start.
_DEV_KEY = 'agenticx-workhub-insecure-dev-key-change-in-production-2026'
SECRET_KEY = os.environ.get('SECRET_KEY', _DEV_KEY if DEBUG else '')
if not DEBUG and (not SECRET_KEY or SECRET_KEY == _DEV_KEY or SECRET_KEY.startswith('change-me')):
    from django.core.exceptions import ImproperlyConfigured
    raise ImproperlyConfigured('Set a long random SECRET_KEY in backend/.env before running with DEBUG=False.')

ALLOWED_HOSTS = [h.strip() for h in os.environ.get('ALLOWED_HOSTS', '*' if DEBUG else '').split(',') if h.strip()]
# Render gives every site an address like agenticx-workhub.onrender.com; allow it automatically.
if os.environ.get('RENDER_EXTERNAL_HOSTNAME') and '*' not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(os.environ['RENDER_EXTERNAL_HOSTNAME'])
if not DEBUG and (not ALLOWED_HOSTS or '*' in ALLOWED_HOSTS):
    from django.core.exceptions import ImproperlyConfigured
    raise ImproperlyConfigured('Set ALLOWED_HOSTS (e.g. workhub.agenticx.co.in) in backend/.env before running with DEBUG=False.')

if not DEBUG:
    # https only, cookies only over https, browsers remember to use https.
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SECURE_SSL_REDIRECT = os.environ.get('SECURE_SSL_REDIRECT', 'True').lower() in ('true', '1', 'yes')
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = int(os.environ.get('SECURE_HSTS_SECONDS', '3600'))
    SECURE_CONTENT_TYPE_NOSNIFF = True
    X_FRAME_OPTIONS = 'DENY'
    CSRF_TRUSTED_ORIGINS = [f'https://{h.lstrip(".")}' for h in ALLOWED_HOSTS]

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    # Third party
    'rest_framework',
    'rest_framework.authtoken',
    'corsheaders',

    # AgenticX WorkHub Apps
    'apps.accounts',
    'apps.employees',
    'apps.training',
    'apps.tasks',
    'apps.daily_reports',
    'apps.attendance',
    'apps.leave',
    'apps.meetings',
    'apps.documents',
    'apps.analytics',
    'apps.audit',
    'apps.notifications',
    'apps.payroll',
]

MIDDLEWARE = [
    'config.health.HealthCheckMiddleware',          # Render's health check, before host/https checks
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',   # serves the page files (frontend/dist) fast when hosted
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'apps.audit.recorder.AuditRequestMiddleware',  # remembers who is acting, for the audit trail
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [
            BASE_DIR / 'templates',
            BASE_DIR.parent / 'frontend' / 'dist',
        ],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

# Database: Flexible Postgres / SQLite fallback
USE_POSTGRES = os.environ.get('USE_POSTGRES', 'False').lower() in ('true', '1', 'yes')

if USE_POSTGRES and os.environ.get('POSTGRES_DB'):
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': os.environ.get('POSTGRES_DB', 'agenticx_workhub'),
            'USER': os.environ.get('POSTGRES_USER', 'postgres'),
            'PASSWORD': os.environ.get('POSTGRES_PASSWORD', ''),
            'HOST': os.environ.get('POSTGRES_HOST', 'localhost'),
            'PORT': os.environ.get('POSTGRES_PORT', '5432'),
        }
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }

# Online database (Render free hosting, 10 Dec 2026): DATABASE_URL wins over the settings above.
if os.environ.get('DATABASE_URL', '').strip():
    from config.dburl import parse_database_url
    DATABASES = {'default': parse_database_url(os.environ['DATABASE_URL'])}

AUTH_USER_MODEL = 'accounts.User'

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Asia/Kolkata'
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'

STATICFILES_DIRS = [
    BASE_DIR.parent / 'frontend' / 'dist',
]

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

# Uploaded documents: private folder, never served directly (only via the checked download endpoint).
PRIVATE_FILES_ROOT = Path(os.environ.get('PRIVATE_FILES_ROOT', BASE_DIR / 'private_files'))
DOCUMENT_MAX_BYTES = 10 * 1024 * 1024  # 10 MB (requirement 4.12)

# Render free hosting (10 Dec 2026): Render's own disk is wiped on every restart, so documents and the
# daily backups are kept in a PRIVATE Supabase Storage bucket (S3-compatible). Set all four to switch on:
#   S3_BUCKET, S3_ENDPOINT_URL (https://<project>.supabase.co/storage/v1/s3), S3_ACCESS_KEY, S3_SECRET_KEY
# (+ S3_REGION, e.g. ap-southeast-1 = Singapore, same place as the Render site). Without them files stay in PRIVATE_FILES_ROOT on this computer.
DOCUMENT_S3 = None
if all(os.environ.get(k) for k in ('S3_BUCKET', 'S3_ENDPOINT_URL', 'S3_ACCESS_KEY', 'S3_SECRET_KEY')):
    DOCUMENT_S3 = {
        'bucket_name': os.environ['S3_BUCKET'],
        'endpoint_url': os.environ['S3_ENDPOINT_URL'].rstrip('/'),
        'access_key': os.environ['S3_ACCESS_KEY'],
        'secret_key': os.environ['S3_SECRET_KEY'],
        'region_name': os.environ.get('S3_REGION', 'ap-southeast-1'),
        'default_acl': None,            # private: files are only sent through the checked download
        'querystring_auth': True,
        'file_overwrite': False,
        'addressing_style': 'path',
        'signature_version': 's3v4',
    }
# Large photos (JPG/PNG) are made smaller on upload to save storage space.
IMAGE_MAX_SIDE = int(os.environ.get('IMAGE_MAX_SIDE', '2000'))

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Page files built by Vite (frontend/dist: /assets/..., /agenticx-logo.png) served by WhiteNoise.
WHITENOISE_ROOT = BASE_DIR.parent / 'frontend' / 'dist'

# Shared store for the login lock and job timers (8 Dec 2026). A database table, so every copy
# of the app on the hosting server sees the same counts. Created by `manage.py createcachetable`.
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.db.DatabaseCache',
        'LOCATION': 'workhub_cache',
    }
}

# Error log (8 Dec 2026): backend/logs/workhub.log (rotated, 5 x 2 MB) + the console.
LOG_DIR = Path(os.environ.get('LOG_DIR', BASE_DIR / 'logs'))
# Render: the disk is temporary, so only the console (Render's "Logs" screen) is used (LOG_TO_FILE=False).
LOG_TO_FILE = os.environ.get('LOG_TO_FILE', 'True').lower() in ('true', '1', 'yes')
if LOG_TO_FILE:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {'plain': {'format': '{asctime} {levelname} {name}: {message}', 'style': '{'}},
    'handlers': {
        'console': {'class': 'logging.StreamHandler', 'formatter': 'plain'},
        'file': {'class': 'logging.handlers.RotatingFileHandler', 'filename': str(LOG_DIR / 'workhub.log'),
                 'maxBytes': 2 * 1024 * 1024, 'backupCount': 5, 'encoding': 'utf-8', 'formatter': 'plain',
                 'level': 'WARNING', 'delay': True},
    },
    'loggers': {
        'django': {'handlers': ['console', 'file'] if LOG_TO_FILE else ['console'], 'level': 'INFO'},
        'apps': {'handlers': ['console', 'file'] if LOG_TO_FILE else ['console'], 'level': 'INFO'},
    },
}

# Django REST Framework configuration
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'apps.accounts.authentication.ExpiringTokenAuthentication',  # logins end after 7 days without use
        'rest_framework.authentication.SessionAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated',
    ],
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 50,
}

# CORS: the app is served from the same address as the API, so other websites never need access.
# Open to all only while developing on this computer (DEBUG on). Extra origins: CORS_ALLOWED_ORIGINS=a,b
CORS_ALLOW_ALL_ORIGINS = DEBUG
CORS_ALLOWED_ORIGINS = [o for o in os.environ.get('CORS_ALLOWED_ORIGINS', '').split(',') if o]
CORS_ALLOW_CREDENTIALS = True

# ---------------------------------------------------------------------------
# Email (login invitations, profile-change notices)
# Local default: emails are NOT sent; each one is saved as a file in backend/sent_emails/
# so you can open it and click the link. When hosted, set these environment variables:
#   EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
#   EMAIL_HOST, EMAIL_PORT (587), EMAIL_HOST_USER, EMAIL_HOST_PASSWORD, EMAIL_USE_TLS=True
#   DEFAULT_FROM_EMAIL="AgenticX WorkHub <no-reply@agenticx.co.in>"
#   SITE_URL=https://workhub.agenticx.co.in   (the address people open in the browser)
# ---------------------------------------------------------------------------
EMAIL_BACKEND = os.environ.get('EMAIL_BACKEND', 'apps.accounts.mail_backend.ReadableFileEmailBackend')
# Render free hosting blocks normal email sending (SMTP), so email goes through Brevo's web service
# (free, 300 a day). Set BREVO_API_KEY (and DEFAULT_FROM_EMAIL with the sender verified in Brevo).
BREVO_API_KEY = os.environ.get('BREVO_API_KEY', '').strip()
if BREVO_API_KEY:
    EMAIL_BACKEND = 'apps.accounts.brevo_backend.BrevoEmailBackend'
EMAIL_FILE_PATH = BASE_DIR / 'sent_emails'
EMAIL_HOST = os.environ.get('EMAIL_HOST', '')
EMAIL_PORT = int(os.environ.get('EMAIL_PORT', '587'))
EMAIL_HOST_USER = os.environ.get('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', '')
EMAIL_USE_TLS = os.environ.get('EMAIL_USE_TLS', 'True').lower() in ('true', '1', 'yes')
DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', 'AgenticX WorkHub <no-reply@agenticx.co.in>')
SITE_URL = os.environ.get('SITE_URL', 'http://127.0.0.1:8000').rstrip('/')
# "Set your password" links in invitation emails stop working after 3 days.
PASSWORD_RESET_TIMEOUT = 3 * 24 * 60 * 60


# Timed jobs on Render free hosting (10 Dec 2026): an outside timer (cron-job.org) calls
# POST /api/v1/server/jobs/ with the header X-Jobs-Token: <JOBS_TOKEN> every 5 minutes. That keeps the
# site awake and runs reminders, no-check-in marking and the nightly backup. Empty = switched off.
JOBS_TOKEN = os.environ.get('JOBS_TOKEN', '').strip()
BACKUP_HOUR = int(os.environ.get('BACKUP_HOUR', '20'))      # nightly backup from 8 PM (India time)
BACKUP_KEEP_DAYS = int(os.environ.get('BACKUP_KEEP_DAYS', '30'))

# Admin "Data clean-up" page for removing TEST data (owner, 9 Dec 2026; brought back 17 Dec 2026).
# On this computer it is on by default. On the hosting server it is OFF unless the Render setting
# ALLOW_DATA_CLEANUP=True is added on purpose; remove it again once real use starts.
ALLOW_DATA_CLEANUP = os.environ.get('ALLOW_DATA_CLEANUP', 'True' if DEBUG else 'False').lower() in ('true', '1', 'yes')

# A login that is not used for this many days ends; the person logs in again (2 Dec 2026).
LOGIN_IDLE_DAYS = int(os.environ.get('LOGIN_IDLE_DAYS', '7'))
