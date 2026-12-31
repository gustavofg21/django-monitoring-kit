# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

`django-monitoring-kit` é um app Django + DRF reutilizável (pacote `monitoring_kit`, em `src/`) que consulta um
Prometheus e devolve indicadores, séries temporais, rankings e a saúde das coletas. O [README.md](README.md) documenta a
instalação, as opções de `MONITORING_KIT`, o formato do dashboard e os endpoints.

## Comandos

```bash
# Todos os testes (SQLite em memória, Prometheus simulado)
uv run python -m django test tests --settings=tests.settings

# Um teste só
uv run python -m django test tests.test_api.MonitoringApiTests.test_limit_sets_the_table_size --settings=tests.settings

# Com outra versão do Django, como no CI (.github/workflows/test.yml)
uv run --locked --with "django~=5.2.0" python -m django test tests --settings=tests.settings

# Cobertura de docstrings, também conferida no CI (configuração em pyproject.toml)
uv run interrogate src

# Lint, formatação e build
uvx ruff check .
uvx ruff format .
uv build
```

## Arquitetura

Uma requisição percorre `views.py` → `panels.py` → `clients.py`:

- `views.py`: um `ViewSet` com as ações `stats`, `targets`, `alerts`, `series` e `tables`. As permissões vêm de
  `MONITORING_KIT['PERMISSION_CLASSES']`, resolvidas a cada requisição.
- `panels.py`: substitui as variáveis (`$job`, `$window`, `$auth_views`, `$limit`) nas expressões PromQL do dashboard,
  com o `render_expression` de `utils.py`, e converte o retorno do Prometheus no payload da API.
- `clients.py`: cliente HTTP com `urllib`, sem dependências externas; as várias consultas de um endpoint rodam em um
  `ThreadPoolExecutor`. Qualquer falha vira `PrometheusUnavailableError` (503).

O conteúdo dos painéis é dado, não código: fica em `dashboard.json`. `dashboard.py` valida o arquivo com serializers
estritos, tanto na inicialização (`AppConfig.ready`) quanto a cada requisição. Um campo ou uma variável nova precisa
entrar no serializer correspondente, na renderização em `panels.py` e na tabela da seção "Dashboard" do README.

Toda configuração passa por `conf.get()`, que recusa chaves desconhecidas em `MONITORING_KIT`. Uma opção nova entra em
`conf.DEFAULTS` e no README.

Os serializers de resposta em `serializers.py` servem só ao schema do OpenAPI (`drf-spectacular`): as views devolvem os
dicionários de `panels.py` direto. Ao mudar o payload, atualize os dois e a seção "Endpoints" do README.

`models.py` tem um modelo `managed = False` que existe apenas para criar a permissão
`monitoring_kit.view_monitoring`.

Nos testes, o Prometheus é simulado com um `mock.patch` de `monitoring_kit.clients.urlopen` (`FakePrometheus`).

## Convenções

- Docstrings, comentários, documentação e mensagens de commit em português; as mensagens de exceção e de log, em inglês.
  Os commits seguem o Conventional Commits.
- Não extraia lógica para funções pequenas usadas uma única vez.
- O `CHANGELOG.md` segue o Keep a Changelog em português: seção `[Não publicado]` e os tipos `Adicionado`,
  `Modificado`, `Obsoleto`, `Removido`, `Corrigido` e `Segurança`. Antes da 1.0.0, uma versão _minor_ pode quebrar a
  compatibilidade.
- A faixa de Django em `pyproject.toml` acompanha a matriz do CI: mude as duas juntas.

## Release

O trabalho acontece na `development`. Para publicar uma versão:

1. Atualize a versão em `pyproject.toml` e no `uv.lock` (`uv lock`), o `CHANGELOG.md` (com os links do rodapé) e a tag
   nos comandos de instalação do README.
2. Crie a tag anotada `vX.Y.Z` na `development` e envie o branch e a tag.
3. Abra o PR para a `main` e faça o merge com **merge commit** (sem squash nem rebase), para o commit da tag entrar no
   histórico da `main`.
4. Depois do merge, crie o release no GitHub com o texto da versão no `CHANGELOG.md`:
   `gh release create vX.Y.Z --verify-tag --title vX.Y.Z --notes-file <arquivo>`. No arquivo, junte as linhas quebradas
   de cada parágrafo e item (o release mostra as quebras) e termine com
   `**Changelog completo:** https://github.com/gustavofg21/django-monitoring-kit/compare/vA.B.C...vX.Y.Z`, em que
   `vA.B.C` é a versão anterior.
