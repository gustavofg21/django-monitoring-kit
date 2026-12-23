from unittest import mock

import requests
from django.contrib.auth.models import Group, Permission, User
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from monitoring_kit import panels

ENDPOINTS = ('stats', 'targets', 'series', 'tables')


class FakePrometheus:
    def __init__(self):
        self.expressions = []

    def __call__(self, url, params=None, timeout=None):
        if url.endswith('/targets'):
            data = {
                'activeTargets': [
                    {'labels': {'job': job, 'instance': f'{job}:8000'}, 'health': 'up'} for job in ('shop', 'other')
                ]
            }
        else:
            self.expressions.append(params['query'])
            data = {'result': []}

        response = mock.Mock()
        response.json.return_value = {'status': 'success', 'data': data}

        return response


class MonitoringApiTests(TestCase):
    def setUp(self):
        self.prometheus = FakePrometheus()
        patcher = mock.patch('monitoring_kit.backends.http.requests.get', self.prometheus)
        patcher.start()
        self.addCleanup(patcher.stop)

        self.client = APIClient()
        self.user = User.objects.create_user('ana')

    def permission(self, codename='view_monitoring'):
        return Permission.objects.get(codename=codename)

    def login(self, user=None):
        user = user or self.user
        self.client.force_authenticate(User.objects.get(pk=user.pk))

    def get(self, endpoint):
        return self.client.get(f'/api/monitoring/{endpoint}/')

    def assert_status(self, expected):
        for endpoint in ENDPOINTS:
            with self.subTest(endpoint=endpoint):
                self.assertEqual(self.get(endpoint).status_code, expected)

    def test_anonymous_is_rejected(self):
        self.assert_status(403)
        self.assertEqual(self.prometheus.expressions, [])

    def test_user_without_permission_is_rejected(self):
        self.login()

        self.assert_status(403)
        self.assertEqual(self.prometheus.expressions, [])

    def test_user_permission_grants_access(self):
        self.user.user_permissions.add(self.permission())
        self.login()

        self.assert_status(200)

    def test_permission_inherited_from_group_grants_access(self):
        group = Group.objects.create(name='Qualquer')
        group.permissions.add(self.permission())
        self.user.groups.add(group)
        self.login()

        self.assert_status(200)

    def test_superuser_has_access(self):
        self.login(User.objects.create_superuser('root'))

        self.assert_status(200)

    @override_settings(MONITORING_KIT={'ACCESS_PERMISSION': 'auth.view_user'})
    def test_permission_can_be_replaced(self):
        self.user.user_permissions.add(self.permission())
        self.login()
        self.assert_status(403)

        self.user.user_permissions.add(self.permission('view_user'))
        self.login()
        self.assert_status(200)

    @override_settings(MONITORING_KIT={'PERMISSION_CLASSES': ['rest_framework.permissions.IsAdminUser']})
    def test_permission_classes_can_be_replaced(self):
        self.user.is_staff = True
        self.user.save()
        self.login()

        self.assert_status(200)

    def test_every_query_is_fully_rendered(self):
        self.login(User.objects.create_superuser('root'))

        for endpoint in ENDPOINTS:
            self.get(endpoint)

        self.assertTrue(self.prometheus.expressions)

        for expression in self.prometheus.expressions:
            with self.subTest(expression=expression):
                self.assertNotIn('$', expression)
                self.assertIn('job=~".*"', expression)

    @override_settings(MONITORING_KIT={'JOB': 'shop'})
    def test_job_restricts_queries_and_targets(self):
        self.login(User.objects.create_superuser('root'))

        for endpoint in ('stats', 'series', 'tables'):
            self.get(endpoint)

        for expression in self.prometheus.expressions:
            with self.subTest(expression=expression):
                self.assertEqual(expression.count('django_'), expression.count('job="shop"'))

        self.assertEqual([item['job'] for item in self.get('targets').json()], ['shop'])

    @override_settings(MONITORING_KIT={'AUTH_VIEWS': ['login', 'admin:.*']})
    def test_auth_table_uses_configured_views(self):
        self.login(User.objects.create_superuser('root'))

        tables = self.get('tables').json()['tables']

        self.assertIn('auth', [table['key'] for table in tables])
        self.assertTrue(any('view=~"login|admin:.*"' in expression for expression in self.prometheus.expressions))

    @override_settings(MONITORING_KIT={'AUTH_VIEWS': []})
    def test_auth_table_can_be_disabled(self):
        self.login(User.objects.create_superuser('root'))

        tables = self.get('tables').json()['tables']

        self.assertEqual(len(tables), len(panels.TABLES))

    def test_unknown_range_is_rejected(self):
        self.login(User.objects.create_superuser('root'))

        self.assertEqual(self.client.get('/api/monitoring/series/', {'range': '1y'}).status_code, 400)

    def test_prometheus_failure_answers_503(self):
        self.login(User.objects.create_superuser('root'))

        with (
            mock.patch('monitoring_kit.backends.http.requests.get', side_effect=requests.ConnectionError),
            self.assertLogs('monitoring_kit', 'WARNING'),
        ):
            self.assert_status(503)
