import json
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit

from django.apps import apps
from django.conf import settings
from django.contrib.auth.models import Group, Permission, User
from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from monitoring_kit import conf, dashboard
from monitoring_kit.clients import PrometheusClient
from monitoring_kit.exceptions import InvalidDashboard, InvalidMonitoringSettings, UnknownMonitoringSetting

ENDPOINTS = ('stats', 'targets', 'alerts', 'series', 'tables')


class FakePrometheus:
    def __init__(self):
        self.expressions = []
        self.samples = []
        self.alerts = []

    def __call__(self, request, timeout=None):
        url = urlsplit(request.full_url)

        if url.path.endswith('/targets'):
            data = {
                'activeTargets': [
                    {'labels': {'job': job, 'instance': f'{job}:8000'}, 'health': 'up'} for job in ('shop', 'other')
                ]
            }
        elif url.path.endswith('/alerts'):
            data = {'alerts': self.alerts}
        else:
            self.expressions.append(parse_qs(url.query)['query'][0])
            data = {'result': self.samples}

        return BytesIO(json.dumps({'status': 'success', 'data': data}).encode())


class MonitoringApiTests(TestCase):
    def setUp(self):
        self.prometheus = FakePrometheus()
        patcher = mock.patch('monitoring_kit.clients.urlopen', self.prometheus)
        patcher.start()
        self.addCleanup(patcher.stop)
        cache.clear()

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

    @override_settings(MONITORING_KIT={**settings.MONITORING_KIT, 'REQUIRED_PERMISSION': 'auth.view_user'})
    def test_permission_can_be_replaced(self):
        self.user.user_permissions.add(self.permission())
        self.login()
        self.assert_status(403)

        self.user.user_permissions.add(self.permission('view_user'))
        self.login()
        self.assert_status(200)

    @override_settings(
        MONITORING_KIT={**settings.MONITORING_KIT, 'PERMISSION_CLASSES': ['rest_framework.permissions.IsAdminUser']}
    )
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

    @override_settings(MONITORING_KIT={**settings.MONITORING_KIT, 'PROMETHEUS_JOB': 'shop'})
    def test_job_restricts_queries_and_targets(self):
        self.login(User.objects.create_superuser('root'))

        for endpoint in ('stats', 'series', 'tables'):
            self.get(endpoint)

        for expression in self.prometheus.expressions:
            with self.subTest(expression=expression):
                self.assertEqual(expression.count('django_'), expression.count('job="shop"'))

        self.assertEqual([item['job'] for item in self.get('targets').json()], ['shop'])

    @override_settings(MONITORING_KIT={**settings.MONITORING_KIT, 'AUTH_VIEWS': ['login', 'admin:.*']})
    def test_auth_table_uses_configured_views(self):
        self.login(User.objects.create_superuser('root'))

        tables = self.get('tables').json()['tables']

        self.assertIn('auth', [table['key'] for table in tables])
        self.assertTrue(any('view=~"login|admin:.*"' in expression for expression in self.prometheus.expressions))

    @override_settings(MONITORING_KIT={**settings.MONITORING_KIT, 'AUTH_VIEWS': []})
    def test_auth_table_can_be_disabled(self):
        self.login(User.objects.create_superuser('root'))

        tables = self.get('tables').json()['tables']

        self.assertNotIn('auth', [table['key'] for table in tables])
        self.assertEqual(len(tables), len(dashboard.load()['tables']) - 1)

    def test_dashboard_can_be_replaced(self):
        self.login(User.objects.create_superuser('root'))
        stat = {'key': 'up', 'label': 'No ar', 'unit': '', 'expression': 'up{$job}'}

        with TemporaryDirectory() as directory:
            path = Path(directory, 'dashboard.json')
            path.write_text(json.dumps({'stats': [stat]}), encoding='utf-8')

            with override_settings(MONITORING_KIT={**settings.MONITORING_KIT, 'DASHBOARD_FILE': path}):
                self.assertEqual([item['key'] for item in self.get('stats').json()], ['up'])
                self.assertEqual(self.get('series').json()['panels'], [])
                self.assertEqual(self.get('tables').json()['tables'], [])

        self.assertEqual(self.prometheus.expressions, ['up{job=~".*"}'])

    def test_limit_sets_the_table_size(self):
        self.login(User.objects.create_superuser('root'))

        self.client.get('/api/monitoring/tables/', {'limit': 25})

        for expression in self.prometheus.expressions:
            with self.subTest(expression=expression):
                self.assertTrue(expression.startswith('topk(25, '))

    def test_max_points_sets_the_step(self):
        self.login(User.objects.create_superuser('root'))

        response = self.client.get('/api/monitoring/series/', {'range': '24h', 'max_points': 500})

        self.assertEqual(response.json()['step'], 173)

    @override_settings(MONITORING_KIT={**settings.MONITORING_KIT, 'SCRAPE_INTERVAL': 60})
    def test_scrape_interval_sets_the_minimum_step_and_window(self):
        self.login(User.objects.create_superuser('root'))

        response = self.client.get('/api/monitoring/series/', {'range': '15m'})

        self.assertEqual(response.json()['step'], 60)
        self.assertTrue(all('[240s]' in expression for expression in self.prometheus.expressions))

    def test_query_params_out_of_bounds_are_rejected(self):
        self.login(User.objects.create_superuser('root'))
        cases = (
            ('series', 'max_points', 9),
            ('series', 'max_points', 501),
            ('tables', 'limit', 0),
            ('tables', 'limit', 51),
        )

        for endpoint, param, value in cases:
            with self.subTest(param=param, value=value):
                response = self.client.get(f'/api/monitoring/{endpoint}/', {param: value})

                self.assertEqual(response.status_code, 400)

        self.assertEqual(self.prometheus.expressions, [])

    def test_unknown_range_is_rejected(self):
        self.login(User.objects.create_superuser('root'))

        self.assertEqual(self.client.get('/api/monitoring/series/', {'range': '1y'}).status_code, 400)

    def test_prometheus_failure_answers_503(self):
        self.login(User.objects.create_superuser('root'))

        with (
            mock.patch('monitoring_kit.clients.urlopen', side_effect=URLError('connection refused')),
            self.assertLogs('monitoring_kit', 'WARNING'),
        ):
            self.assert_status(503)

    def test_rejected_query_is_logged(self):
        self.login(User.objects.create_superuser('root'))
        body = BytesIO(b'{"status": "error", "error": "parse error: unexpected )"}')
        error = HTTPError('http://prometheus.test', 400, 'Bad Request', {}, body)

        with (
            mock.patch('monitoring_kit.clients.urlopen', side_effect=error),
            self.assertLogs('monitoring_kit', 'WARNING') as logs,
        ):
            self.assertEqual(self.get('stats').status_code, 503)

        self.assertIn('HTTP 400 to query: parse error: unexpected ) (query: ', logs.output[0])

    def test_cached_response_is_shared_between_users(self):
        self.login(User.objects.create_superuser('root'))
        first = self.get('stats')
        queries = len(self.prometheus.expressions)

        self.login(User.objects.create_superuser('bia'))
        second = self.get('stats')

        self.assertEqual(second.json(), first.json())
        self.assertEqual(len(self.prometheus.expressions), queries)
        self.assertIn('private', second['Cache-Control'])
        self.assertIn('max-age=15', second['Cache-Control'])

    def test_cache_does_not_bypass_permissions(self):
        self.login(User.objects.create_superuser('root'))
        self.assert_status(200)

        self.login()
        self.assert_status(403)

        self.client = APIClient()
        self.assert_status(403)

    def test_each_query_string_is_cached_apart(self):
        self.login(User.objects.create_superuser('root'))

        for range_key in ('1h', '6h'):
            response = self.client.get('/api/monitoring/series/', {'range': range_key})

            self.assertEqual(response.json()['range'], range_key)

    def test_failures_are_not_cached(self):
        self.login(User.objects.create_superuser('root'))

        with (
            mock.patch('monitoring_kit.clients.urlopen', side_effect=URLError('connection refused')),
            self.assertLogs('monitoring_kit', 'WARNING'),
        ):
            self.assert_status(503)

        self.assert_status(200)

    @override_settings(MONITORING_KIT={**settings.MONITORING_KIT, 'CACHE_TIMEOUT': 0})
    def test_cache_can_be_disabled(self):
        self.login(User.objects.create_superuser('root'))
        self.get('stats')
        queries = len(self.prometheus.expressions)

        self.get('stats')

        self.assertEqual(len(self.prometheus.expressions), queries * 2)

    def test_browsable_api_is_not_served(self):
        self.login(User.objects.create_superuser('root'))

        response = self.client.get('/api/monitoring/stats/', headers={'accept': 'text/html,*/*'})

        self.assertEqual(response['Content-Type'], 'application/json')

    def test_stat_status_follows_the_thresholds(self):
        self.login(User.objects.create_superuser('root'))
        self.prometheus.samples = [{'value': [0, '90']}]
        cases = {
            'higher_ok': (95, 99, 'ok'),
            'higher_warning': (90, 99, 'warning'),
            'higher_critical': (50, 90, 'critical'),
            'lower_ok': (80, 50, 'ok'),
            'lower_warning': (95, 50, 'warning'),
            'lower_critical': (99, 95, 'critical'),
        }
        stats = [
            {'key': key, 'label': key, 'unit': '%', 'expression': 'up', 'warning': warning, 'critical': critical}
            for key, (warning, critical, _) in cases.items()
        ]
        stats.append({'key': 'none', 'label': 'none', 'unit': '%', 'expression': 'up'})

        with TemporaryDirectory() as directory:
            path = Path(directory, 'dashboard.json')
            path.write_text(json.dumps({'stats': stats}), encoding='utf-8')

            with override_settings(MONITORING_KIT={**settings.MONITORING_KIT, 'DASHBOARD_FILE': path}):
                statuses = {item['key']: item['status'] for item in self.get('stats').json()}

        self.assertEqual(statuses, {**{key: status for key, (_, _, status) in cases.items()}, 'none': None})

    @override_settings(MONITORING_KIT={**settings.MONITORING_KIT, 'PROMETHEUS_JOB': 'shop'})
    def test_alerts_are_filtered_by_job_and_sorted(self):
        self.login(User.objects.create_superuser('root'))
        self.prometheus.alerts = [
            {'labels': {'alertname': 'Pending', 'job': 'shop'}, 'state': 'pending'},
            {'labels': {'alertname': 'Other', 'job': 'other'}, 'state': 'firing'},
            {
                'labels': {'alertname': 'Firing', 'severity': 'page'},
                'annotations': {'summary': 'Fora do ar'},
                'state': 'firing',
                'activeAt': '2026-12-28T10:00:00Z',
            },
        ]

        alerts = self.get('alerts').json()

        self.assertEqual([alert['name'] for alert in alerts], ['Firing', 'Pending'])
        self.assertEqual(alerts[0]['severity'], 'page')
        self.assertEqual(alerts[0]['summary'], 'Fora do ar')
        self.assertEqual(alerts[0]['active_since'], '2026-12-28T10:00:00Z')


class ConfigurationTests(TestCase):
    @override_settings(MONITORING_KIT={'JOBS': 'shop', 'PERMISSION': 'auth.view_user'})
    def test_unknown_keys_are_rejected(self):
        with self.assertRaises(UnknownMonitoringSetting) as raised:
            conf.get('PROMETHEUS_JOB')

        self.assertEqual(raised.exception.keys, ('JOBS', 'PERMISSION'))

    @override_settings(MONITORING_KIT={'JOBS': 'shop'})
    def test_unknown_keys_stop_the_application_at_startup(self):
        with self.assertRaises(UnknownMonitoringSetting):
            apps.get_app_config('monitoring_kit').ready()

    @override_settings(MONITORING_KIT=['PROMETHEUS_JOB'])
    def test_setting_must_be_a_dict(self):
        with self.assertRaises(InvalidMonitoringSettings):
            conf.get('PROMETHEUS_JOB')

    def test_invalid_dashboards_stop_the_application_at_startup(self):
        stat = {'key': 'up', 'label': 'No ar', 'unit': '', 'expression': 'up'}
        documents = {
            'not json': '{',
            'not an object': '[]',
            'unknown section': json.dumps({'panel': []}),
            'missing field': json.dumps({'stats': [{'key': 'up'}]}),
            'unknown field': json.dumps({'stats': [{**stat, 'color': 'red'}]}),
            'wrong type': json.dumps({'stats': [{**stat, 'unit': 1}]}),
            'duplicated key': json.dumps({'stats': [stat, stat]}),
            'single threshold': json.dumps({'stats': [{**stat, 'warning': 1}]}),
            'equal thresholds': json.dumps({'stats': [{**stat, 'warning': 1, 'critical': 1}]}),
            'text threshold': json.dumps({'stats': [{**stat, 'warning': '1', 'critical': 2}]}),
            'infinite threshold': json.dumps({'stats': [{**stat, 'warning': 1, 'critical': float('inf')}]}),
            'unknown variable': json.dumps({'stats': [{**stat, 'expression': 'rate(up[$window])'}]}),
            'empty series': json.dumps(
                {'panels': [{'key': 'up', 'title': 'No ar', 'description': '', 'unit': '', 'series': []}]}
            ),
            'loose dollar': json.dumps({'stats': [{**stat, 'expression': 'up{job=~"a$"}'}]}),
        }

        with TemporaryDirectory() as directory:
            for index, (case, content) in enumerate(documents.items()):
                path = Path(directory, f'{index}.json')
                path.write_text(content, encoding='utf-8')

                with (
                    self.subTest(case=case),
                    override_settings(MONITORING_KIT={'DASHBOARD_FILE': path}),
                    self.assertRaises(InvalidDashboard),
                ):
                    apps.get_app_config('monitoring_kit').ready()

    @override_settings(MONITORING_KIT={'DASHBOARD_FILE': 'missing.json'})
    def test_missing_dashboard_is_rejected(self):
        with self.assertRaises(InvalidDashboard):
            dashboard.load()

    def test_scrape_interval_must_be_a_positive_integer(self):
        for value in (0, -15, '15s', 1.5, True):
            with (
                self.subTest(value=value),
                override_settings(MONITORING_KIT={'SCRAPE_INTERVAL': value}),
                self.assertRaises(InvalidMonitoringSettings),
            ):
                apps.get_app_config('monitoring_kit').ready()

    def test_cache_timeout_must_not_be_negative(self):
        for value in (-1, '15', 1.5, True, None):
            with (
                self.subTest(value=value),
                override_settings(MONITORING_KIT={'CACHE_TIMEOUT': value}),
                self.assertRaises(InvalidMonitoringSettings),
            ):
                apps.get_app_config('monitoring_kit').ready()

    def test_headers_must_be_a_dict_of_strings(self):
        for value in (['Authorization'], {'X-Scope-OrgID': 1}):
            with (
                self.subTest(value=value),
                override_settings(MONITORING_KIT={'PROMETHEUS_HEADERS': value}),
                self.assertRaises(InvalidMonitoringSettings),
            ):
                apps.get_app_config('monitoring_kit').ready()

    @override_settings(
        MONITORING_KIT={
            'PROMETHEUS_URL': 'http://ana:senha@prometheus:9090',
            'PROMETHEUS_HEADERS': {'Authorization': 'Bearer abc', 'X-Scope-OrgID': 'shop'},
        }
    )
    def test_configured_headers_are_sent(self):
        response = BytesIO(b'{"status": "success", "data": {"result": []}}')

        with mock.patch('monitoring_kit.clients.urlopen', return_value=response) as urlopen:
            PrometheusClient().query('up')

        request = urlopen.call_args.args[0]
        self.assertEqual(request.get_header('Authorization'), 'Bearer abc')
        self.assertEqual(request.get_header('X-scope-orgid'), 'shop')

    def test_default_timeout_is_shorter_than_the_server_timeout(self):
        self.assertEqual(PrometheusClient().timeout, 15.0)

    @override_settings(MONITORING_KIT={'PROMETHEUS_URL': 'http://ana:s%40nha@prometheus:9090/'})
    def test_credentials_in_the_url_become_basic_auth(self):
        response = BytesIO(b'{"status": "success", "data": {"result": []}}')

        with mock.patch('monitoring_kit.clients.urlopen', return_value=response) as urlopen:
            PrometheusClient().query('up')

        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, 'http://prometheus:9090/api/v1/query?query=up')
        self.assertEqual(request.get_header('Authorization'), 'Basic YW5hOnNAbmhh')

    @override_settings(MONITORING_KIT={})
    def test_prometheus_url_is_required(self):
        with self.assertRaises(InvalidMonitoringSettings):
            PrometheusClient()
