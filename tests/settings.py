SECRET_KEY = 'tests'
USE_TZ = True
ROOT_URLCONF = 'tests.urls'

INSTALLED_APPS = [
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django_prometheus',
    'rest_framework',
    'monitoring_kit',
]

DATABASES = {
    'default': {
        'ENGINE': 'django_prometheus.db.backends.sqlite3',
        'NAME': ':memory:',
    }
}

PROMETHEUS_CLIENTS = {
    'default': {
        'OPTIONS': {'url': 'http://prometheus.test:9090'},
    }
}
