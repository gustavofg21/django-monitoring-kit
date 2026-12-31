# Changelog

Todas as mudanças relevantes deste projeto são documentadas neste arquivo.

O formato segue o [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e o projeto adota o
[Versionamento Semântico](https://semver.org/lang/pt-BR/). Antes da 1.0.0, uma versão _minor_ pode quebrar a
compatibilidade.

## [Não publicado]

## [0.5.0] - 2026-12-31

### Adicionado

- Type hints no pacote e o marcador `py.typed` (PEP 561), para os verificadores de tipos do projeto os usarem.
- Cache das respostas dos endpoints, compartilhado entre os usuários, com a duração em `CACHE_TIMEOUT` (15 segundos por
  padrão; `0` desliga).

### Modificado

- A browsable API do DRF deixa de ser servida nos endpoints de monitoramento.

## [0.4.0] - 2026-12-28

### Adicionado

- Endpoint `monitoring/alerts/`, com os alertas ativos do Prometheus.
- Limiares `warning` e `critical` nos indicadores do dashboard. `monitoring/stats/` passa a devolver `warning`,
  `critical` e `status`.
- Chave `PROMETHEUS_HEADERS`, com headers enviados em cada consulta.
- O log de uma consulta recusada pelo Prometheus passa a trazer o motivo e a expressão.

### Modificado

- O Django suportado passa a ser limitado às versões testadas: `>=5.2,<6.2`.

## [0.3.0] - 2026-12-28

### Removido

- A dependência `requests`: as consultas ao Prometheus passam a usar o `urllib` da biblioteca padrão. Os
  certificados TLS passam a ser os do sistema (`SSL_CERT_FILE` no lugar de `REQUESTS_CA_BUNDLE`), o `~/.netrc` deixa
  de ser lido e o basic auth não é reenviado em redirects.

## [0.2.0] - 2026-12-23

Esta versão quebra a configuração da 0.1.0. Antes de atualizar, siga o guia abaixo.

### Como atualizar da 0.1.0

1. Troque `PROMETHEUS_CLIENTS` por chaves do `MONITORING_KIT`:

   ```python
   # 0.1.0
   PROMETHEUS_CLIENTS = {
       'default': {'OPTIONS': {'url': 'http://prometheus:9090', 'timeout': 10}},
   }

   # 0.2.0
   MONITORING_KIT = {
       'PROMETHEUS_URL': 'http://prometheus:9090',
       'PROMETHEUS_TIMEOUT': 10,
   }
   ```

2. Renomeie `ACCESS_PERMISSION` para `REQUIRED_PERMISSION` e `JOB` para `PROMETHEUS_JOB`.

Com um nome antigo em `MONITORING_KIT`, a aplicação não inicia e levanta `UnknownMonitoringSetting`. Já o
`PROMETHEUS_CLIENTS` é ignorado: sem `PROMETHEUS_URL`, a aplicação inicia, mas a primeira consulta falha.

### Adicionado

- Dashboard configurável: a chave `DASHBOARD_FILE` aponta para um JSON que substitui os indicadores, gráficos e
  tabelas. O arquivo é validado quando a aplicação inicia, e um erro nele levanta `InvalidDashboard`.
- Parâmetro `max_points` em `monitoring/series/`, para escolher a resolução dos gráficos (de 10 a 500, padrão 120).
- Parâmetro `limit` em `monitoring/tables/`, para escolher as linhas por tabela (de 1 a 50, padrão 10).
- Chave `SCRAPE_INTERVAL` (padrão 15), que deve acompanhar o `scrape_interval` do Prometheus e define o menor `step` e
  a menor janela do `rate()`.

### Modificado

- **Quebra de compatibilidade:** o endereço e o timeout do Prometheus passam a ser `PROMETHEUS_URL` e
  `PROMETHEUS_TIMEOUT`, dentro de `MONITORING_KIT`.
- **Quebra de compatibilidade:** `ACCESS_PERMISSION` passa a se chamar `REQUIRED_PERMISSION`, e `JOB` passa a se chamar
  `PROMETHEUS_JOB`.
- O timeout padrão de cada consulta ao Prometheus passa de 10 para 15 segundos.
- O kit passa a ser instalado direto do repositório no GitHub.

### Removido

- **Quebra de compatibilidade:** o setting `PROMETHEUS_CLIENTS`, com os aliases e o `BACKEND` configurável.
- **Quebra de compatibilidade:** o pacote `monitoring_kit.backends` e as exceções `InvalidPrometheusClient` e
  `PrometheusClientDoesNotExist`.

## [0.1.0] - 2026-12-23

### Adicionado

- Endpoints `monitoring/stats/`, `monitoring/targets/`, `monitoring/series/` e `monitoring/tables/`, com indicadores,
  saúde das coletas, séries temporais e rankings de rotas e exceções consultados no Prometheus.
- Períodos de `15m`, `1h`, `6h`, `24h` e `7d` para séries e tabelas.
- Permissão `monitoring_kit.view_monitoring`, exigida por padrão nos endpoints.
- Opções `ACCESS_PERMISSION`, `PERMISSION_CLASSES`, `JOB` e `AUTH_VIEWS` em `MONITORING_KIT`.
- Cliente do Prometheus configurado em `PROMETHEUS_CLIENTS`, com timeout padrão de 10 segundos.
- Exemplos de configuração do Prometheus e do Docker Compose.

[Não publicado]: https://github.com/gustavofg21/django-monitoring-kit/compare/v0.5.0...HEAD
[0.5.0]: https://github.com/gustavofg21/django-monitoring-kit/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/gustavofg21/django-monitoring-kit/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/gustavofg21/django-monitoring-kit/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/gustavofg21/django-monitoring-kit/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/gustavofg21/django-monitoring-kit/releases/tag/v0.1.0
