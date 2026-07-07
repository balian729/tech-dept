# tech-debt-agent — backend

Backend для кейса «Детектор и исправление тех. долга» (см. [../SPECS_tech-debt-detector.md](../SPECS_tech-debt-detector.md)).

## Состав

- `src/debt_agent/scanners/` — SonarQube (REST), Semgrep, Trivy, gitleaks, собственные эвристики (stale TODO через git blame, god-files). Все результаты в единой схеме `Issue`.
- `src/debt_agent/triage.py` — дедупликация, скоринг `impact × exposure / effort`, приоритеты P0–P3, определение auto-fixable рецептов, кластеризация «один рецепт × одна директория = один PR».
- `src/debt_agent/pipeline.py` — общая оркестрация scan → triage → cluster → report; переиспользуется CLI и HTTP API.
- `src/debt_agent/report.py` — `debt-report.md`, `debt-report.json`, `clusters.json`.
- `src/debt_agent/github_pr.py` — ветка → коммит → push → PR через `gh`, guardrail ≤ 300 строк диффа.
- `src/debt_agent/benchmark.py` — метрики из SPECS §5: покрытие vs SonarQube baseline, % принятых PR без правок, recall по ground truth.
- `src/debt_agent/cli.py` — CLI `debt-agent {scan|triage|pr|benchmark}`.
- `src/debt_agent/api/` — HTTP API (FastAPI) с асинхронной job-моделью; см. раздел «HTTP API».
- `src/debt_agent/mcp_servers/` — MCP-серверы `sonarqube` и `appsec` (stdio, FastMCP).
- `src/debt_agent/llm.py` — тонкий клиент LLM через **OpenRouter** (OpenAI-совместимый шлюз). Модель namespaced `provider/model`, задаётся в env. **Пока это только клиент** — сами фичи (генерация фиксов, LLM-триаж, суммаризация) ещё не реализованы.
- `scripts/verify_fix.sh` — верификация фикс-ветки: guardrail диффа, сборка, тесты, точечный semgrep.

> **Ещё не реализовано:** фичи на базе `llm.py` (генератор фиксов/триаж), а также подсадной репозиторий `examples/` с ground-truth для бенчмарка. Путь `examples/ground-truth.json` в примерах ниже — плейсхолдер.

## Установка

```bash
cd tech-debt-agent
pip install -e .
# внешние CLI (опционально, сканеры без них молча пропускаются):
pip install semgrep          # SAST
# trivy, gitleaks, gh — см. официальные инструкции
docker compose up -d         # SonarQube на http://localhost:9000
export SONAR_TOKEN=...       # токен после первичной настройки SonarQube

# LLM через OpenRouter (для генерации фиксов, триажа, суммаризации):
export OPENROUTER_API_KEY=sk-or-...
export DEBT_AGENT_MODEL=anthropic/claude-sonnet-4.5   # опц., дефолт задан в config.py
```

## Пайплайн

```bash
# 1. Скан (SonarQube подключается, если передан ключ проекта)
debt-agent scan --repo /path/to/legacy --sonar-project my-project -o out/issues.json

# 2. Триаж: дедуп, скоринг, приоритеты, кластеры
debt-agent triage --repo /path/to/legacy --issues out/issues.json -o out

# 3. Агент-разработчик правит working tree под конкретный кластер, затем:
bash scripts/verify_fix.sh /path/to/legacy
debt-agent pr --repo /path/to/legacy --cluster remove-dead-code--src --base main

# 4. Бенчмарк
debt-agent benchmark --repo /path/to/legacy --issues out/issues.json \
    --sonar-project my-project --ground-truth examples/ground-truth.json
```

## HTTP API (для фронтенда)

FastAPI-слой поверх тех же модулей — фронт работает по REST, а не через CLI. Сканы долгие, поэтому модель асинхронная: `POST /scans` создаёт фоновую задачу, фронт поллит её статус и затем читает результаты.

```bash
debt-agent-api           # uvicorn на http://127.0.0.1:8000, Swagger UI на /docs
```

| Метод | Путь | Назначение |
|---|---|---|
| GET | `/health` | liveness + версия |
| GET | `/meta` | словари enum'ов (приоритеты, severity, типы, рецепты) для фильтров/легенд UI |
| POST | `/scans` | запустить скан → `{job_id, status}` (202) |
| GET | `/scans` | список задач (дашборд) |
| GET | `/scans/{id}` | статус задачи + счётчики по приоритетам |
| GET | `/scans/{id}/issues` | проблемы (фильтры `priority`, `type`, `auto_fixable`) |
| GET | `/scans/{id}/clusters` | кластеры авто-фиксов (кандидаты в PR) |
| GET | `/scans/{id}/report` | отчёт `?format=markdown\|json` |
| DELETE | `/scans/{id}` | удалить задачу |
| POST | `/scans/{id}/pr` | создать PR по кластеру (working tree уже должен содержать фикс) |

- **OpenAPI-схема** доступна на `/openapi.json` — фронт может генерировать из неё типы (например, `openapi-typescript`).
- CORS для dev-фронта: `DEBT_AGENT_CORS` (список origin через запятую, по умолчанию `*`).
- Хост/порт/каталог задач: `DEBT_AGENT_API_HOST`, `DEBT_AGENT_API_PORT`, `DEBT_AGENT_API_OUT`.
- Job-реестр сейчас in-memory (хватает для хакатона); под прод меняется на очередь (Celery/RQ) без изменения API.

## MCP для агентов

`.mcp.json` регистрирует оба сервера. Инструменты:

- `sonarqube`: `get_issues`, `get_hotspots`, `get_measures`, `get_quality_gate`
- `appsec`: `semgrep_scan`, `trivy_scan_deps`, `secrets_scan`

Env для sonarqube-сервера: `SONAR_HOST_URL`, `SONAR_TOKEN`.

## Тесты

```bash
pip install -e .[dev]
pytest
```
