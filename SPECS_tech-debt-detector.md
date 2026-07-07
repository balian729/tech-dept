# Specs: Кейс «Детектор и исправление тех. долга»

> Хакатон-трек: сделать core-агентов (разработка, тестирование, аналитика) полезными в реальных инженерных кейсах.

---

## 1. Описание кейса

Команда разрабатывает решение на базе AI-агентов, которое:

1. **Сканирует** кодовую базу (или отдельный модуль) и выявляет технический долг.
2. **Приоритизирует** найденные проблемы по влиянию на бизнес и стоимости исправления.
3. **Автоматически исправляет** типовые случаи и открывает Pull Request'ы с фиксами.

| | |
|---|---|
| **Входные данные** | Кодовая база целиком или отдельный модуль (git-репозиторий) |
| **Выходные данные** | 1) Отчёт: список проблем с приоритетами; 2) Автоматические PR с фиксами для типовых случаев |
| **Целевые агенты** | Разработка (генерация фиксов), Тестирование (валидация фиксов), Аналитика (приоритизация, отчёты) |

### Что считаем техническим долгом (scope)

- **Code smells**: дублирование кода, мёртвый код, длинные методы/классы, высокая цикломатическая сложность, god-objects.
- **Уязвимости и security hotspots**: устаревшие зависимости с CVE, небезопасные API, hardcoded secrets, инъекции.
- **Устаревшие практики**: deprecated API, legacy-паттерны, отсутствие типизации.
- **Тестовый долг**: низкое покрытие критических модулей, flaky-тесты, отсутствие тестов на баг-фиксы.
- **Документационный долг**: устаревшие README, отсутствие docstring'ов на публичных API.
- **TODO/FIXME/HACK-маркеры** с оценкой давности (через git blame).

---

## 2. Архитектура решения

```
┌─────────────────────────────────────────────────────────────┐
│                      Orchestrator (skill)                    │
│              tech-debt-detector/SKILL.md                     │
└──────┬───────────────────┬───────────────────┬──────────────┘
       │                   │                   │
┌──────▼──────┐    ┌───────▼───────┐   ┌───────▼────────┐
│  Агент-     │    │  Агент-       │   │  Агент-        │
│  аналитик   │    │  разработчик  │   │  тестировщик   │
│             │    │               │   │                │
│ Сканирование│    │ Генерация     │   │ Валидация      │
│ Приоритизац.│    │ фиксов + PR   │   │ фиксов, тесты  │
└──────┬──────┘    └───────┬───────┘   └───────┬────────┘
       │                   │                   │
┌──────▼───────────────────▼───────────────────▼──────────────┐
│                        MCP-слой                              │
│  sonarqube-mcp │ appsec-mcp (Semgrep/Trivy) │ git/gh-mcp    │
└──────────────────────────────────────────────────────────────┘
```

**Пайплайн (happy path):**

1. `scan` — аналитик запускает SonarQube + Semgrep + собственные эвристики → сырой список issues.
2. `triage` — дедупликация, кластеризация, скоринг приоритета → `debt-report.md` + `debt-report.json`.
3. `fix` — разработчик берёт issues с меткой `auto-fixable`, генерирует патчи (по одному issue-кластеру на ветку).
4. `verify` — тестировщик прогоняет линтеры/тесты/повторный скан на ветке; фикс не ухудшил baseline.
5. `pr` — скрипт открывает PR с описанием: проблема, приоритет, что изменено, как проверено.

---

## 3. Артефакты к разработке

### 3.1. Skills

| Skill | Назначение | Ключевое содержимое |
|---|---|---|
| `tech-debt-detector/SKILL.md` | Оркестратор: полный цикл scan → triage → fix → verify → PR | Порядок шагов, критерии остановки, формат отчёта |
| `debt-triage/SKILL.md` | Приоритизация и классификация долга | Скоринговая модель, правила `auto-fixable`, шаблон отчёта |
| `debt-fixer/SKILL.md` | Генерация безопасных фиксов | Каталог типовых фиксов, правила «одна проблема — один PR», запрещённые изменения |
| `fix-verifier/SKILL.md` | Валидация фиксов перед PR | Чек-лист: сборка, тесты, повторный скан, дифф-ревью |

**Требования к SKILL.md (общие):**

- Frontmatter: `name`, `description` (триггерные фразы), допустимые инструменты.
- Явные **guardrails**: не менять публичные API, не трогать бизнес-логику без тестов, лимит размера диффа на PR (например, ≤ 300 строк).
- Прогрессивное раскрытие: тело skill'а короткое, детали (каталог фиксов, шаблоны) — в соседних файлах `references/`.

**Пример структуры `tech-debt-detector/SKILL.md`:**

```markdown
---
name: tech-debt-detector
description: Сканирует репозиторий на технический долг, приоритизирует
  проблемы и открывает PR с фиксами типовых случаев. Использовать при
  запросах "найди тех долг", "почисти код", "debt report".
---

# Tech Debt Detector

## Шаги
1. Запусти скан: `scripts/scan.py --repo <path>` (SonarQube + Semgrep via MCP).
2. Прочитай references/scoring.md, присвой каждой проблеме приоритет P0–P3.
3. Отфильтруй auto-fixable по references/fix-catalog.md.
4. Для каждого кластера: ветка → фикс → verify → `scripts/create_pr.py`.
5. Сгенерируй отчёт по шаблону references/report-template.md.

## Guardrails
- Не изменяй публичные сигнатуры без пометки P0-security.
- PR ≤ 300 строк диффа; иначе разбей на несколько.
- Если тесты падали ДО фикса — зафиксируй в отчёте, фикс не блокируй.
```

### 3.2. MCP-tools

| MCP-сервер | Инструменты | Назначение |
|---|---|---|
| `sonarqube-mcp` | `get_issues`, `get_hotspots`, `get_measures`, `get_quality_gate` | Чтение issues/метрик из SonarQube (baseline и повторные сканы) |
| `appsec-mcp` | `semgrep_scan`, `trivy_scan_deps`, `secrets_scan` (gitleaks) | SAST, сканирование зависимостей (CVE), поиск секретов |
| `git-mcp` (или gh CLI) | `create_branch`, `commit`, `create_pr`, `pr_status` | Автоматизация веток и PR |
| `coverage-mcp` *(опционально)* | `get_coverage`, `uncovered_critical_paths` | Тестовый долг: покрытие по модулям |

**Спецификация `sonarqube-mcp` (минимум):**

```jsonc
// tools
{
  "get_issues": {
    "input": { "project_key": "string", "severities?": "string[]",
               "types?": "['BUG','VULNERABILITY','CODE_SMELL']",
               "resolved": "boolean" },
    "output": "Issue[] { key, rule, severity, component, line, message, effort, tags }"
  },
  "get_measures": {
    "input": { "project_key": "string",
               "metrics": "['sqale_index','code_smells','coverage','duplicated_lines_density']" },
    "output": "Measure[]"
  }
}
```

- Транспорт: stdio; конфигурация через env (`SONAR_HOST_URL`, `SONAR_TOKEN`).
- Обязательно: пагинация issues, маппинг `component` → путь файла в репо.

### 3.3. Скрипты

| Скрипт | Назначение |
|---|---|
| `scripts/scan.py` | Единая точка запуска всех сканеров, мёрж результатов в `issues.json` (единая схема) |
| `scripts/triage.py` | Дедупликация (один и тот же файл/строка из разных сканеров), кластеризация по типу фикса |
| `scripts/create_pr.py` | Ветка → коммит → PR через `gh`; тело PR из шаблона; лейблы `tech-debt`, `auto-fix`, приоритет |
| `scripts/verify_fix.sh` | Сборка + тесты + точечный повторный скан изменённых файлов; exit code для агента |
| `scripts/benchmark.py` | Подсчёт метрик бенчмарка (см. §5) |

**Единая схема issue (`issues.json`):**

```json
{
  "id": "sq-AXk...|semgrep-py.lang...",
  "source": "sonarqube | semgrep | trivy | gitleaks | heuristic",
  "type": "code_smell | vulnerability | outdated_dep | secret | test_debt | doc_debt",
  "severity": "blocker | critical | major | minor",
  "priority": "P0 | P1 | P2 | P3",
  "file": "src/module/foo.py",
  "line": 42,
  "message": "…",
  "effort_minutes": 15,
  "auto_fixable": true,
  "fix_recipe": "remove-dead-code | bump-dependency | extract-method | …"
}
```

### 3.4. Компоненты окружения

- **SonarQube** (Community Edition) в Docker + `sonar-scanner` — baseline-анализ. `docker-compose.yml` в комплекте.
- **Semgrep** (OSS-правила + свои правила в `rules/`), **Trivy**, **gitleaks** — CLI, вызываются из MCP/скриптов.
- **GitHub/GitLab** тестовый репозиторий с включёнными Actions: CI, который агент-тестировщик использует для verify.
- **Шаблоны**: `templates/pr-body.md`, `templates/report-template.md`.
- `.mcp.json` проекта — регистрация всех MCP-серверов.

### 3.5. Каталог типовых авто-фиксов (fix-catalog)

Минимальный набор рецептов, которые агент-разработчик применяет автоматически:

| Рецепт | Пример | Риск |
|---|---|---|
| `remove-dead-code` | Неиспользуемые импорты, недостижимый код, закомментированные блоки > 6 мес. | Низкий |
| `bump-dependency` | Patch/minor-обновление зависимости с CVE (по semver) | Низкий/средний |
| `replace-deprecated-api` | `datetime.utcnow()` → `datetime.now(UTC)` и т.п. | Низкий |
| `extract-secret-to-env` | Hardcoded token → env var + запись в `.env.example` | Средний |
| `add-missing-docstring` | Публичные функции без docstring | Низкий |
| `simplify-condition` | Двойные отрицания, `if x == True` | Низкий |
| `dedupe-code` | Извлечение дублированного блока в функцию (только внутри одного файла) | Средний |

Всё, что не попало в каталог, — в отчёт с пометкой `manual` и предложенным планом.

---

## 4. Модель приоритизации (агент-аналитик)

```
priority_score = impact × exposure / effort
```

- **impact** (1–5): severity сканера + тип (vulnerability > bug > smell) + находится ли в критическом модуле (по частоте изменений из `git log`).
- **exposure** (1–3): горячий код (часто меняется/много авторов) против замороженного legacy.
- **effort**: оценка SonarQube (`effort`) либо эвристика по размеру изменения.

Маппинг: `P0` — security/blocker в горячем коде; `P1` — score ≥ порога; `P2` — типовые smells; `P3` — косметика/доки.

---

## 5. Бенчмарк и критерии оценки

### Основные метрики (из условия кейса)

| Метрика | Формула | Цель |
|---|---|---|
| **PR acceptance rate** | принятые PR без правок / все открытые PR | ≥ 70% |
| **Debt coverage vs SonarQube baseline** | issues, найденные решением ∩ baseline / baseline | ≥ 90% (+ уникальные находки сверх baseline) |

### Дополнительные метрики

- **Precision отчёта**: доля issues, признанных валидными при ручном ревью выборки (цель ≥ 85%, меньше false positives).
- **No-regression rate**: доля PR, не сломавших CI (цель: 100% — verify-шаг обязателен).
- **Time-to-report**: полный цикл scan → отчёт на репо ~50k LOC (цель ≤ 15 мин).
- **Auto-fix share**: доля issues, закрытых автоматически (информативная метрика).

### Протокол бенчмарка

1. Взять 2–3 открытых репозитория с известным долгом (например, заведомо legacy Python/Java-проекты) + один «подсадной» репо с заранее внедрёнными проблемами (ground truth).
2. Снять SonarQube baseline до запуска решения.
3. Запустить полный пайплайн, собрать `debt-report.json` и PR'ы.
4. `scripts/benchmark.py` сравнивает отчёт с baseline и ground truth, считает метрики.
5. Ревью PR'ов жюри/мейнтейнерами: accept as-is / accept with changes / reject.

---

## 6. Демо-сценарий (5 минут)

1. Показать «грязный» репозиторий и SonarQube baseline (N issues).
2. Одна команда: `claude "/tech-debt-detector scan ./legacy-module"`.
3. Показать `debt-report.md`: приоритезированный список, P0 вверху.
4. Показать 2–3 автоматически открытых PR: понятное описание, зелёный CI, маленький дифф.
5. Смёржить один PR вживую, показать дельту метрик после повторного скана.

---

## 7. Структура репозитория решения

```
tech-debt-agent/
├── .mcp.json
├── docker-compose.yml            # SonarQube + Postgres
├── skills/
│   ├── tech-debt-detector/
│   │   ├── SKILL.md
│   │   └── references/
│   │       ├── scoring.md
│   │       ├── fix-catalog.md
│   │       └── report-template.md
│   ├── debt-triage/SKILL.md
│   ├── debt-fixer/SKILL.md
│   └── fix-verifier/SKILL.md
├── mcp/
│   ├── sonarqube-mcp/            # сервер + README
│   └── appsec-mcp/               # semgrep/trivy/gitleaks
├── scripts/
│   ├── scan.py
│   ├── triage.py
│   ├── create_pr.py
│   ├── verify_fix.sh
│   └── benchmark.py
├── rules/                        # кастомные semgrep-правила
├── templates/
│   ├── pr-body.md
│   └── report-template.md
├── examples/
│   ├── dirty-repo/               # подсадной репо с ground truth
│   ├── sample-debt-report.md
│   └── sample-pr.md
└── README.md                     # quickstart + демо-сценарий
```

---

## 8. План работ (хакатон, ~2 дня)

| Этап | Время | Результат |
|---|---|---|
| Окружение: SonarQube в Docker, тестовый репо, `.mcp.json` | 2 ч | Скан руками работает |
| `sonarqube-mcp` + `appsec-mcp` (MVP: get_issues, semgrep_scan) | 4 ч | Агент читает issues |
| `scan.py` + `triage.py` + скоринг | 3 ч | `debt-report.json/md` |
| `debt-fixer` skill + fix-catalog (3–4 рецепта) + `create_pr.py` | 5 ч | Первые авто-PR |
| `fix-verifier` skill + `verify_fix.sh` + CI | 3 ч | PR только с зелёным CI |
| `benchmark.py` + прогон на 2 репо | 3 ч | Числа для питча |
| Отчёт-шаблоны, примеры, README, демо | 4 ч | Готовое демо |

**Приоритет при нехватке времени:** scan → report → 2 рецепта фикса → 1 живой PR. Бенчмарк можно показать на одном репозитории.

---

## 9. Риски и ограничения

- **Опасные авто-фиксы** → жёсткий каталог рецептов, verify-шаг обязателен, лимит диффа, PR всегда через ревью человека.
- **False positives сканеров** → дедупликация + LLM-триаж перед включением в отчёт (аналитик подтверждает контекстом кода).
- **Rate limits / стоимость LLM** → кластеризация issues: один PR закрывает кластер однотипных проблем, а не по одному вызову на issue.
- **Flaky CI** → до фикса фиксируем состояние тестов; сравниваем «до/после», а не абсолютный зелёный.
