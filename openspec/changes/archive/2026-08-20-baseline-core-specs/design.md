## Context

Это baseline capture — изменение не вносит нового поведения, а фиксирует
существующую архитектуру и алгоритмы. Текущее состояние системы описано в
`docs/logic.md`, но разрознено между README, комментариями в коде и тестами.

Ключевые ограничения текущей архитектуры:

- **Один источник данных**: MOEX ISS (TQBR), один HTTP-запрос за цикл
- **Один канал доставки**: Telegram Bot API через aiogram
- **Одно расписание**: APScheduler interval trigger
- **Один набор параметров для всех** подписчиков (без per-user settings)
- **Python 3.12**, SQLAlchemy 2.0 async, SQLite (dev) / PostgreSQL (prod)

См. `proposal.md` для мотивации.

## Goals / Non-Goals

**Goals:**
- Зафиксовать текущую архитектуру компонентов, их зависимости и потоки данных
  в виде design.md, который будет служить справочником для будущих изменений
- Явно документировать ключевые решения, принятые при current реализации
- Выделить риски и trade-offs, присущие текущей архитексе

**Non-Goals:**
- Изменение алгоритма ранжирования
- Добавление per-user настроек, watchlist или новых каналов доставки
- Рефакторинг кода

## Decisions

### D1: Единый цикл fetch → store → rank → format → send

**Решение**: один метод `NotifierService.run()` оркеструет весь цикл.

**Архитектурная схема:**

```
┌──────────────────────────────────────────────────────────────────┐
│                         Application                              │
│  (__main__.py)                                                  │
│                                                                  │
│  Settings.load() → Settings                                       │
│  Database(url)   → Database                                     │
│  MoexClient(...) → BaseClient                                    │
│  TelegramBot(...)→ BaseSender                                    │
│  NotifierService(settings, db, client, sender)                   │
│  CycleScheduler(interval, tz, notifier.run)                      │
│                                                                  │
│  1. db.create_all()      ← создаёт таблицы                        │
│  2. scheduler.start()    ← APScheduler запускает notifier.run() │
│  3. bot.dispatcher.start_polling(bot)  ← Telegram long-polling   │
└──────────────────────────────────────────────────────────────────┘
```

**Цикл `NotifierService.run()`:**

```
run()
  ├─ TradingCalendar.is_trading_time(now)  → skip if outside session
  ├─ client.fetch_marketdata()             → list[MarketDataRow] (~500 rows)
  ├─ snapshots.insert_many(rows, ts_utc)   → идемпотентная вставка
  ├─ snapshots.get_previous_prices(        → dict[secid → Decimal]
  │     ts_utc, interval_min, tolerance_min, secids)
  ├─ subscribers.list_active_chat_ids()    → list[int]
  ├─ ranking.compute_top_movers(rows, prev) → (top_15m, top_day)
  ├─ formatter.format(top_15m, top_day, now_msk) → str
  └─ _send_to_subscribers(chat_ids, msg)   → per-chat send + error isolation
```

**Rationale**: простота. Один цикл, одна точка входа в бизнес-логику.
Легко unit-тестировать через `FakeMoexClient` и `FakeBot`.

**Alternatives considered (future)**: выделить в отдельный service/worker
с очередью. Отклонено — MVP не нуждается в очередях.

### D2: Порты (BaseClient, BaseSender) для тестируемости

**Решение**: сервисы зависят от абстракций (`BaseClient`, `BaseSender`),
а не от конкретных реализаций (`MoexClient`, `TelegramBot`).

```
NotifierService
  ├─ client: BaseClient  ← MoexClient (prod) или FakeMoexClient (test)
  ├─ sender: BaseSender  ← TelegramBot (prod) или FakeBot (test)
```

**Rationale**: чистая unit-тестируемость — `test_pipeline.py` использует
фиктивные реализации для end-to-end теста без сети.

### D3: Идемпотентность через БД, а не через приложение

**Решение**: дублирование снимков предотвращается на уровне БД через
`UNIQUE(secid, snapshot_ts)` + `ON CONFLICT DO NOTHING`, а не через кэш
в приложении.

**Rationale**: простота. Приложение не хранит состояние о предыдущих
циклах — всё в базе.

### D4: snapshot_ts = datetime.now(UTC), а не округленное время

**Решение**: `snapshot_ts` устанавливается на точное `datetime.now(UTC)`
в момент выполнения цикла, без округления до минуты.

**Trade-off**: при частых циклах (1 минута в `.env`) каждый снимок имеет
микросекундную точность, что создаёт уникальные записи. Это не проблема
для `get_previous_prices`, т.к. tolerance window ±5 минут охватывает
вариации.

**Risk**: если бы tolerance был меньше точности снапшотов, поиск
предыдущего снимка стал бы ненадёжным.

### D5: Один параметр POLL_INTERVAL_MINUTES для двух целей

**Решение**: `poll_interval_minutes` используется как:
1. Интервал APScheduler (как часто запускать цикл)
2. Окно поиска предыдущего снимка для расчёта `growth_15m`

**Risk / Trade-off**: изменение интервала меняет смысл "15-минутного роста".
В `.env` установлено в 1 минуту, что делает `growth_15m` на самом деле
`growth_1m`. Переменные `growth_15m` и `day_change_pct` в коде имеют
жёстко закодированную связь с `poll_interval_minutes`.

### D6: Нет per-user настроек и watchlist

**Решение**: все пользователи получают один и тот же digest.

**Rationale**: MVP. Добавление per-user filtering потребовало бы:
- таблицы `user_settings` с FK на `subscribers`
- изменения `compute_top_movers` для per-user filtering
- per-user форматирования и очереди

Отложено до будущих изменений.

## Data Model

```
price_snapshots
├─ id (BIGSERIAL, PK)
├─ secid (VARCHAR(20), NOT NULL)
├─ last_price (Numeric(14,4))
├─ val_today (Numeric(18,2))
├─ prev_close_change_pct (Numeric(8,4))  ← хранит LASTTOPREVPRICE (%)
├─ snapshot_ts (DateTime(tz), NOT NULL)
└─ UNIQUE(secid, snapshot_ts)

subscribers
├─ id (BIGSERIAL, PK)
├─ chat_id (BIGINT, UNIQUE, NOT NULL)
├─ is_active (BOOLEAN, default=True)
└─ created_at (DateTime(tz), server_default=NOW())
```

**DB backends**:
- dev: SQLite (`aiosqlite:///./fmarket.db`)
- prod: PostgreSQL (`postgresql+asyncpg://fmarket:fmarket@db:5432/fmarket`)
- `BigSerial` TypeDecorator: BIGINT на PG, INTEGER на SQLite (autoincrement)

## Risks / Trade-offs

| Risk | Mitigation |
|------|------------|
| Последовательная доставка не масштабируется | Текущее количество подписчиков невелико; при росте добавить concurrency |
| Нет per-user настроек | Зафиксировано как MVP out-of-scope; baseline-спека как foundation для будущего |
| Название колонки `prev_close_change_pct` вводит в заблуждение | Зафиксировано в спеке; переименование — будущее breaking change |
| `next_run_time` в scheduler использует нейтральный datetime | Работает при сервере в Москве; при смене TZ — bugfix |
| Нет праздников MOEX в календаре | Игнорируются будни + временное окно; если праздник падает на будний день — цикл всё равно запустится |

## Open Questions

1. **`.env` имеет `POLL_INTERVAL_MINUTES=1`** — это intentional (интервал
   для тестов) или ошибка? Если intentional, `growth_15m` на самом деле
   `growth_1m`. Требует уточнения у владельца.

2. **Колонка `prev_close_change_pct`** — стоит ли в baseline-спеке
   отметить как известную проблему или сразу предложить переименовать?
   (Переименование — breaking DB change, требует миграции.)
