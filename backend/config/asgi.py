import os
from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
os.environ.setdefault('WORKHUB_SERVER', '1')   # hosting server: developer mode off by default
application = get_asgi_application()

