# django-monitoring-kit

API de monitoramento para projetos Django + DRF. Ela consulta um Prometheus e devolve indicadores, séries temporais,
rankings de rotas e a saúde das coletas.

Requer Python 3.12+, Django 5.2+ e um Prometheus acessível pela API.

## Instalação

```bash
uv add git+https://github.com/gustavofg21/django-monitoring-kit --tag v0.1.0
# ou
pip install "git+https://github.com/gustavofg21/django-monitoring-kit.git@v0.1.0"
```

## Configuração

### 1. `settings.py`

```python
INSTALLED_APPS = [
    # ...
    'django_prometheus',
    'rest_framework',
    'monitoring_kit',
]

MIDDLEWARE = [
    'django_prometheus.middleware.PrometheusBeforeMiddleware',
    # ... os seus middlewares
    'django_prometheus.middleware.PrometheusAfterMiddleware',
]

DATABASES['default']['ENGINE'] = 'django_prometheus.db.backends.postgresql'

PROMETHEUS_CLIENTS = {
    'default': {
        'OPTIONS': {
            'url': 'http://prometheus:9090',
            'timeout': 10,
        },
    },
}
```

`timeout` é o limite, em segundos, de cada consulta ao Prometheus. O padrão é 10. Mantenha-o abaixo do timeout do seu
servidor (30 s no Gunicorn), para que um Prometheus lento resulte em 503 e não derrube o worker.

Sem o engine do `django_prometheus`, os painéis de banco ficam vazios. Há engines equivalentes para MySQL e SQLite.

### 2. `urls.py`

```python
urlpatterns = [
    path('api/v1/', include('monitoring_kit.urls')),
    path('', include('django_prometheus.urls')),
]
```

A segunda linha cria o `/metrics`, que **não tem autenticação**. Exponha-o apenas na rede interna: não o publique no proxy
reverso.

### 3. Banco

```bash
python manage.py migrate
```

Cria a permissão `monitoring_kit.view_monitoring`. Nenhuma tabela nova é criada.

### 4. Prometheus

Há um exemplo de configuração e de serviço do compose na pasta `examples/` do repositório.
Troque `api:8000` pelo endereço da sua aplicação e inclua esse nome de host no `ALLOWED_HOSTS`, senão a coleta recebe 400.

### 5. Gunicorn com mais de um worker

Sem o modo multiprocesso, cada coleta lê os números de um worker só. Defina a variável `PROMETHEUS_MULTIPROC_DIR` com um
diretório vazio e gravável, limpe-o a cada inicialização e adicione ao `gunicorn.conf.py`:

```python
from prometheus_client import multiprocess


def child_exit(server, worker):
    multiprocess.mark_process_dead(worker.pid)
```

## Permissões

Por padrão, o acesso exige usuário autenticado com a permissão `monitoring_kit.view_monitoring`. A autenticação é a que
já estiver configurada no DRF. Superusuários ativos sempre têm acesso.

Para conceder, use o admin do Django (permissão "Pode ver o monitoramento", no usuário ou em um grupo) ou:

```python
from django.contrib.auth.models import Permission

permission = Permission.objects.get(content_type__app_label='monitoring_kit', codename='view_monitoring')
user.user_permissions.add(permission)
```

## Opções

Todas são opcionais:

```python
MONITORING_KIT = {
    'ACCESS_PERMISSION': 'minha_app.ver_painel',
    'PERMISSION_CLASSES': ['minha_app.permissions.MinhaPermissao'],
    'JOB': 'api',
    'AUTH_VIEWS': ['login', 'token_refresh', 'admin:.*'],
}
```

| Chave                | Padrão                                        | Efeito                                                                                                                                                |
| -------------------- | --------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ACCESS_PERMISSION`  | `monitoring_kit.view_monitoring`              | Permissão exigida do usuário.                                                                                                                         |
| `PERMISSION_CLASSES` | `IsAuthenticated` e `HasMonitoringPermission` | Substitui toda a verificação de acesso. Com ela, `ACCESS_PERMISSION` só vale se a lista incluir `monitoring_kit.permissions.HasMonitoringPermission`. |
| `JOB`                | `None`                                        | `job_name` do Prometheus usado para filtrar métricas e alvos. **Defina se o Prometheus coletar mais de uma aplicação**, senão os números são somados. |
| `AUTH_VIEWS`         | `['admin:.*']`                                | Nomes de rota (expressões regulares) da tabela "Autenticação e admin". Lista vazia remove a tabela.                                                   |

## Erros

| Exceção (`monitoring_kit.exceptions`) | Quando acontece                                                                   |
| ------------------------------------- | --------------------------------------------------------------------------------- |
| `UnknownMonitoringSetting`            | `MONITORING_KIT` tem uma chave que não existe. O atributo `keys` lista as chaves. |
| `InvalidMonitoringSettings`           | `MONITORING_KIT` não é um dicionário. É a classe base da anterior.                |
| `InvalidPrometheusClient`             | Uma entrada de `PROMETHEUS_CLIENTS` é inválida.                                   |
| `PrometheusClientDoesNotExist`        | Falta a entrada `default` em `PROMETHEUS_CLIENTS`.                                |
| `PrometheusUnavailableError`          | O Prometheus não respondeu. A API devolve 503.                                    |

As duas primeiras impedem a aplicação de iniciar.

## Endpoints

Todos são `GET`, relativos ao prefixo escolhido no `include`.

| Rota                  | Parâmetro | Resposta                                                                                                             |
| --------------------- | --------- | -------------------------------------------------------------------------------------------------------------------- |
| `monitoring/stats/`   |           | `[{key, label, unit, value}]`, referente aos últimos 5 minutos                                                       |
| `monitoring/targets/` |           | `[{job, instance, health, last_scrape, last_scrape_seconds, last_error}]`                                            |
| `monitoring/series/`  | `range`   | `{range, step, panels: [{key, title, description, unit, series: [{name, points: [{time, value}]}]}]}`                |
| `monitoring/tables/`  | `range`   | `{range, tables: [{key, title, description, unit, name_label, value_label, rows: [{name, method, status, value}]}]}` |

- `range`: `15m`, `1h` (padrão), `6h`, `24h` ou `7d`.
- `time` é um timestamp Unix em segundos.
- `value` em `stats` é `null` enquanto não houver amostras.
- Se o Prometheus não responder, a API devolve 503.
- Títulos e descrições vêm em português.

O indicador "Requisições rápidas" conta as respostas em até 0,25 s. Se você mudar `PROMETHEUS_LATENCY_BUCKETS`, mantenha
esse limite na lista.

## Desenvolvimento

```bash
uv run python -m django test tests --settings=tests.settings
```
