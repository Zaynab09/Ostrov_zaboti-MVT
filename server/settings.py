import os
from pathlib import Path

from celery.schedules import crontab
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / '.env')

SECRET_KEY = os.getenv('SECRET_KEY', 'django-insecure-change-me-in-prod')
DEBUG = os.getenv('DEBUG', 'False') == 'True'
ALLOWED_HOSTS = os.getenv('ALLOWED_HOSTS', '*').split(',')

INSTALLED_APPS = [
    'daphne',  # Включает WebSocket в runserver, поэтому стоит первым.
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.forms',
    'core',
    'accounts',
    'market',
    'clinic',
    'animals',
    'story',
    'ai_assistant',
    'volunteers',
    'notifications',
    'payments',
    'crm',
    'messenger',
    'aftercare',
    'finder',
]

AUTH_USER_MODEL = 'accounts.User'

# Если CELERY_BROKER_URL пуст, письма отправляются сразу, без Redis и Celery.
CELERY_BROKER_URL = os.getenv('CELERY_BROKER_URL', '').strip()
CELERY_BROKER_CONNECTION_TIMEOUT = 2
CELERY_BROKER_TRANSPORT_OPTIONS = {'socket_connect_timeout': 2, 'socket_timeout': 5}
CELERY_TASK_IGNORE_RESULT = True
CELERY_ACCEPT_CONTENT = ['json']
CELERY_TASK_SERIALIZER = 'json'
# Расписание для Celery Beat. Без Redis то же самое делает команда send_reminders.
CELERY_TIMEZONE = 'Asia/Dushanbe'
CELERY_BEAT_SCHEDULE = {
    'reminders': {'task': 'notifications.tasks.send_reminders', 'schedule': 15 * 60},
    'digests': {'task': 'notifications.tasks.send_digests', 'schedule': crontab(hour=19, minute=0)},
    'payments': {'task': 'payments.tasks.reconcile', 'schedule': 10 * 60},
}

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'core.i18n.LanguageMiddleware',
    'django.middleware.common.CommonMiddleware',
    'core.translate.TranslatePageMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'server.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'core.context.site',
            ],
        },
    },
]

# {{ form }} на всех страницах рисует templates/includes/form.html.
FORM_RENDERER = 'django.forms.renderers.TemplatesSetting'

WSGI_APPLICATION = 'server.wsgi.application'
ASGI_APPLICATION = 'server.asgi.application'

# Сообщения чата между процессами передаёт Redis. Для одного процесса хватает памяти.
REDIS_URL = os.getenv('REDIS_URL', '').strip()
if REDIS_URL:
    CHANNEL_LAYERS = {'default': {'BACKEND': 'channels_redis.core.RedisChannelLayer', 'CONFIG': {'hosts': [REDIS_URL]}}}
else:
    CHANNEL_LAYERS = {'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}}

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]

LANGUAGE_CODE = 'ru-ru'

TIME_ZONE = 'Asia/Dushanbe'

USE_I18N = True

USE_TZ = True

STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

gmail_username = os.getenv('EMAIL_HOST_USER', '').strip()
gmail_app_password = ''.join(os.getenv('EMAIL_HOST_PASSWORD', '').split())

if gmail_username and gmail_app_password:
    MAILERS = {
        'default': {
            'BACKEND': 'django.core.mail.backends.smtp.EmailBackend',
            'OPTIONS': {
                'host': os.getenv('EMAIL_HOST', 'smtp.gmail.com'),
                'port': 587,
                'use_tls': True,
                'username': gmail_username,
                'password': gmail_app_password,
                'timeout': 5,
            },
        },
    }
else:
    # Почта не настроена: письма печатаются в терминале.
    MAILERS = {'default': {'BACKEND': 'django.core.mail.backends.console.EmailBackend'}}

if gmail_username:
    DEFAULT_FROM_EMAIL = f'Островок Заботы <{gmail_username}>'

MARKET_DEMO_PAYMENTS = os.getenv('MARKET_DEMO_PAYMENTS', '0') == '1'

# Адрес сайта для ссылок в письмах и для ответов платёжной системы.
SITE_URL = os.getenv('SITE_URL', 'http://127.0.0.1:8000')

# Приём оплаты через Alif. Пока ключи пусты, работает учебная оплата.
ALIF_TERMINAL_ID = os.getenv('ALIF_TERMINAL_ID', '').strip()
ALIF_PASSWORD = os.getenv('ALIF_PASSWORD', '').strip()
ALIF_URL = os.getenv('ALIF_URL', 'https://test-web.alif.tj').rstrip('/')

TELEGRAM_BOT_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN', '').strip()
TELEGRAM_BOT_NAME = os.getenv('TELEGRAM_BOT_NAME', '').strip().lstrip('@')

# Ключи создаёт команда manage.py vapid_keys.
VAPID_PUBLIC_KEY = os.getenv('VAPID_PUBLIC_KEY', '').strip()
VAPID_PRIVATE_KEY = os.getenv('VAPID_PRIVATE_KEY', '').strip()
VAPID_CONTACT = f'mailto:{gmail_username}' if gmail_username else SITE_URL

PET_PASSPORT_ORIGIN = os.getenv("PET_PASSPORT_ORIGIN", "")

VOLUNTEER_CERTIFICATE_FONT = os.getenv(
    "VOLUNTEER_CERTIFICATE_FONT", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
)

LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = 'profile'
LOGOUT_REDIRECT_URL = 'home'
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
