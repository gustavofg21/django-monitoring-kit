# django-monitoring-kit

[![Test](https://github.com/gustavofg21/django-monitoring-kit/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/gustavofg21/django-monitoring-kit/actions/workflows/test.yml)

API de monitoramento para projetos Django + DRF. Ela consulta um Prometheus e devolve JSON pronto para o seu painel,
sem que o frontend precise escrever PromQL nem acessar o Prometheus.

## Funcionalidades

- **Indicadores** atuais, como requisições por segundo, erros 5xx e latência p95, com limiares opcionais de alerta.
- **Séries temporais** de requisições, status HTTP, latência, banco de dados, exceções e volume de dados.
- **Rankings** de rotas mais lentas, mais usadas e com mais erros, além de acessos negados e exceções.
- **Saúde das coletas** e **alertas** ativos do Prometheus.
- **Dashboard em JSON**: troque os indicadores, gráficos e tabelas sem mudar o código.
- **Acesso restrito** por permissão, cache curto das respostas, schema OpenAPI com `drf-spectacular` e type hints.

## Requisitos

- Python 3.12+
- Django 5.2 a 6.1 e Django REST framework 3.16+
- Um Prometheus acessível pela API

## Início rápido

### 1. Instale

```bash
uv add git+https://github.com/gustavofg21/django-monitoring-kit --tag v0.4.0
# ou
pip install "git+https://github.com/gustavofg21/django-monitoring-kit.git@v0.4.0"
```

### 2. Configure o `settings.py`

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

MONITORING_KIT = {
    'PROMETHEUS_URL': 'http://prometheus:9090',
}
```

Sem o engine do `django_prometheus`, os painéis de banco ficam vazios. Há engines equivalentes para MySQL e SQLite.

### 3. Inclua as rotas

```python
urlpatterns = [
    path('api/v1/', include('monitoring_kit.urls')),
    path('', include('django_prometheus.urls')),
]
```

A segunda linha cria o `/metrics`, que **não tem autenticação**. Exponha-o apenas na rede interna: não o publique no
proxy reverso.

### 4. Aplique as migrações

```bash
python manage.py migrate
```

Cria a permissão `monitoring_kit.view_monitoring`. Nenhuma tabela nova é criada.

### 5. Suba o Prometheus

Há um exemplo de configuração e de serviço do compose na pasta [`examples/`](examples/). Troque `api:8000` pelo endereço
da sua aplicação e inclua esse nome de host no `ALLOWED_HOSTS`, senão a coleta recebe 400.

### 6. Consulte a API

Com a autenticação padrão do DRF e um superusuário:

```bash
curl -u admin http://localhost:8000/api/v1/monitoring/stats/
```

A resposta tem este formato (trecho, com valores ilustrativos):

```json
[
  {
    "key": "requests",
    "label": "Requisições",
    "unit": "req/s",
    "value": 12.4,
    "warning": null,
    "critical": null,
    "status": null
  },
  {
    "key": "latency_p95",
    "label": "Latência p95",
    "unit": "s",
    "value": 0.182,
    "warning": null,
    "critical": null,
    "status": null
  }
]
```

## Produção

### Timeout

`PROMETHEUS_TIMEOUT` é o limite, em segundos, de cada consulta ao Prometheus. O padrão é 15. Mantenha-o abaixo do
timeout do seu servidor (30 s no Gunicorn), para que um Prometheus lento resulte em 503 e não derrube o worker.

### Gunicorn com mais de um worker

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

Só `PROMETHEUS_URL` é obrigatória:

```python
MONITORING_KIT = {
    'PROMETHEUS_URL': 'http://prometheus:9090',
    'PROMETHEUS_TIMEOUT': 10,
    'PROMETHEUS_HEADERS': {'X-Scope-OrgID': 'minha-api'},
    'REQUIRED_PERMISSION': 'minha_app.ver_painel',
    'PERMISSION_CLASSES': ['minha_app.permissions.MinhaPermissao'],
    'PROMETHEUS_JOB': 'api',
    'AUTH_VIEWS': ['login', 'token_refresh', 'admin:.*'],
    'DASHBOARD_FILE': BASE_DIR / 'monitoring.json',
    'SCRAPE_INTERVAL': 15,
    'CACHE_TIMEOUT': 15,
}
```

| Chave                 | Padrão                                        | Efeito                                                                                                                                                  |
| --------------------- | --------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `PROMETHEUS_URL`      | obrigatória                                   | Endereço do Prometheus. Usuário e senha podem ir na própria URL.                                                                                        |
| `PROMETHEUS_TIMEOUT`  | `15`                                          | Limite, em segundos, de cada consulta.                                                                                                                  |
| `PROMETHEUS_HEADERS`  | `{}`                                          | Headers enviados em cada consulta, como um token Bearer em `Authorization`, que prevalece sobre o usuário da URL.                                       |
| `REQUIRED_PERMISSION` | `monitoring_kit.view_monitoring`              | Permissão exigida do usuário.                                                                                                                           |
| `PERMISSION_CLASSES`  | `IsAuthenticated` e `HasMonitoringPermission` | Substitui toda a verificação de acesso. Com ela, `REQUIRED_PERMISSION` só vale se a lista incluir `monitoring_kit.permissions.HasMonitoringPermission`. |
| `PROMETHEUS_JOB`      | `None`                                        | `job_name` do Prometheus usado para filtrar métricas e alvos. **Defina se o Prometheus coletar mais de uma aplicação**, senão os números são somados.   |
| `AUTH_VIEWS`          | `['admin:.*']`                                | Nomes de rota (expressões regulares) da tabela "Autenticação e admin". Lista vazia remove a tabela.                                                     |
| `DASHBOARD_FILE`      | `None`                                        | Caminho de um JSON que substitui os indicadores, gráficos e tabelas. Veja [Dashboard](#dashboard).                                                      |
| `SCRAPE_INTERVAL`     | `15`                                          | `scrape_interval` do Prometheus, em segundos. Define o menor `step` e a menor janela do `rate()`.                                                       |
| `CACHE_TIMEOUT`       | `15`                                          | Segundos em que cada resposta fica em cache. `0` desliga. Veja [Cache](#cache).                                                                         |

## Cache

As respostas ficam no cache `default` do Django por `CACHE_TIMEOUT` segundos, para que várias pessoas com o painel
aberto não repitam as consultas ao Prometheus. O cache é compartilhado entre os usuários, e a permissão é verificada em
toda requisição.

- A chave considera a URL, com os parâmetros, e o header `Accept`.
- Só respostas bem-sucedidas são guardadas: um 503 é tentado de novo na requisição seguinte.
- As respostas levam `Cache-Control: max-age` e `private`, então o navegador também as reaproveita.
- Sem `CACHES` no `settings.py`, o Django usa a memória local, e cada worker tem o seu cache. Para compartilhá-lo, use um
  backend como o Redis.
- A browsable API do DRF fica desativada nesses endpoints, pois o HTML dela traz dados do usuário.

## Dashboard

Os indicadores, gráficos e tabelas são definidos em um JSON. Para mudá-los, copie o
[arquivo padrão](src/monitoring_kit/dashboard.json), edite a cópia e aponte `DASHBOARD_FILE` para ela. O arquivo informado
**substitui o padrão por inteiro**.

```json
{
  "panels": [
    {
      "key": "requests",
      "title": "Requisições",
      "description": "Requisições recebidas por segundo.",
      "unit": "req/s",
      "series": [
        {
          "name": "Requisições",
          "expression": "sum(rate(django_http_requests_total_by_method_total{$job}[$window]))"
        }
      ]
    }
  ],
  "stats": [],
  "tables": []
}
```

| Seção    | Campos                                                                                   | Variáveis                                  |
| -------- | ---------------------------------------------------------------------------------------- | ------------------------------------------ |
| `panels` | `key`, `title`, `description`, `unit`, `series`                                          | `$job`, `$window`                          |
| `stats`  | `key`, `label`, `unit`, `expression`, `warning`, `critical`                              | `$job`                                     |
| `tables` | `key`, `title`, `description`, `unit`, `name`, `name_label`, `value_label`, `expression` | `$job`, `$window`, `$auth_views`, `$limit` |

- Cada item de `series` tem `expression` e, opcionalmente, `name` (nome da linha) ou `label` (rótulo da métrica que dá
  nome a cada linha).
- Em `stats`, `warning` e `critical` são números opcionais, informados juntos e diferentes entre si. Com `critical`
  maior que `warning`, o indicador piora ao subir; com `critical` menor, piora ao cair. O dashboard padrão não define
  limiares.
- `$job` é o filtro definido por `PROMETHEUS_JOB`, `$window` é o intervalo calculado a partir de `range` e `$auth_views` vem de
  `AUTH_VIEWS`. Com `AUTH_VIEWS` vazio, as tabelas que usam `$auth_views` são omitidas.
- Para um `$` literal no PromQL, escreva `$$`.
- Em `tables`, `name` é o rótulo da métrica exibido em cada linha, e os valores são arredondados quando `unit` não é
  `s`. Cada tabela mostra até `limit` linhas: use `topk($limit, ...)`, pois um número fixo no `topk` limita o resultado.
- O arquivo é validado quando a aplicação inicia, sem consultar o Prometheus: a sintaxe do PromQL não é verificada.

## Erros

| Exceção (`monitoring_kit.exceptions`) | Quando acontece                                                                   |
| ------------------------------------- | --------------------------------------------------------------------------------- |
| `UnknownMonitoringSetting`            | `MONITORING_KIT` tem uma chave que não existe. O atributo `keys` lista as chaves. |
| `InvalidMonitoringSettings`           | Valor inválido ou falta `PROMETHEUS_URL`. É a classe base da anterior.            |
| `InvalidDashboard`                    | O JSON do dashboard não existe ou é inválido.                                     |
| `PrometheusUnavailableError`          | O Prometheus não respondeu. A API devolve 503.                                    |

As três primeiras impedem a aplicação de iniciar, exceto quando falta `PROMETHEUS_URL`: o erro surge na primeira consulta.

## Endpoints

Todos são `GET`, relativos ao prefixo escolhido no `include`.

| Rota                  | Parâmetro             | Resposta                                                                                                             |
| --------------------- | --------------------- | -------------------------------------------------------------------------------------------------------------------- |
| `monitoring/stats/`   |                       | `[{key, label, unit, value, warning, critical, status}]`, referente aos últimos 5 minutos                            |
| `monitoring/targets/` |                       | `[{job, instance, health, last_scrape, last_scrape_seconds, last_error}]`                                            |
| `monitoring/alerts/`  |                       | `[{name, severity, state, summary, description, active_since, labels}]`                                              |
| `monitoring/series/`  | `range`, `max_points` | `{range, step, panels: [{key, title, description, unit, series: [{name, points: [{time, value}]}]}]}`                |
| `monitoring/tables/`  | `range`, `limit`      | `{range, tables: [{key, title, description, unit, name_label, value_label, rows: [{name, method, status, value}]}]}` |

- `range`: `15m`, `1h` (padrão), `6h`, `24h` ou `7d`.
- `max_points`: resolução dos gráficos, de 10 a 500 (padrão 120). O `step` nunca fica abaixo de `SCRAPE_INTERVAL`,
  então períodos curtos podem ter menos pontos.
- `limit`: linhas por tabela, de 1 a 50 (padrão 10).
- Um parâmetro fora do intervalo aceito resulta em 400.
- `time` é um timestamp Unix em segundos.
- `value` em `stats` é `null` enquanto não houver amostras.
- `status` é `ok`, `warning` ou `critical`, e `null` sem valor ou sem limiares. Um valor igual ao limiar já o atinge.
- `alerts` lista os alertas `firing` e `pending` das regras do Prometheus (`rule_files`); sem regras, a lista é vazia.
  Com `PROMETHEUS_JOB`, os de outros jobs são omitidos, mas os sem o rótulo `job` aparecem.
- Se o Prometheus não responder ou recusar uma consulta, a API devolve 503; o motivo fica no log `monitoring_kit`.
- Títulos e descrições vêm em português.

O indicador "Requisições rápidas" conta as respostas em até 0,25 s. Se você mudar `PROMETHEUS_LATENCY_BUCKETS`, mantenha
esse limite na lista.

## Desenvolvimento

```bash
uv run python -m django test tests --settings=tests.settings
```
