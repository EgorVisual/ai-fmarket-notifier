## Purpose

Описание текущего поведения сбора рыночных данных с MOEX ISS — единственный
HTTP-запрос к доске TQBR, разбор ответа и идемпотентное сохранение снимка цен.

## ADDED Requirements

### Requirement: Получение полного снимка TQBR за один запрос

Система **SHALL** выполнять один HTTP GET-запрос к эндпоинту исторических рыночных
данных MOEX ISS для доски **TQBR** (акции, торгуемые на ММВБ):

```
https://iss.moex.com/iss/engines/stock/markets/shares/boards/TQBR/securities.json
```

Параметры запроса:
- `iss.meta=off` — отключает метаданные
- `iss.only=marketdata` — возвращает только блок marketdata
- `marketdata.columns=SECID,LAST,LASTTOPREVPRICE,VALTODAY,UPDATETIME` —
  выбранные колонки

**Когда**: в начале каждого цикла нотификации (см. `signals`, `notifications`).

**Текущий статус MOEX ISS**: API возвращает все ~500 бумаг доски в одном ответе.
Пагинация (`start`/`limit`) не используется, т.к. ISS не применяет её для
единственного блока marketdata при запрошенных колонках.

#### Scenario: Успешный запрос к MOEX ISS

- **WHEN** цикл нотификации запущен в торговое время
- **THEN** система делает один GET-запрос с указанными параметрами
- **AND** полученный JSON валидируется через Pydantic-модель с полями
  `marketdata.data` (список строк) и `marketdata.columns`
  (`["SECID", "LAST", "LASTTOPREVPRICE", "VALTODAY", "UPDATETIME"]`)
- **AND** каждая строка преобразуется в объект с полями:
  `secid` (str), `last_price` (Decimal|None), `last_to_prev_price` (Decimal|None),
  `val_today` (Decimal|None), `update_time` (str|None)

#### Scenario: Пустой или невалидный ответ marketdata

- **WHEN** ответ MOEX не содержит блока `marketdata` (marketdata = null)
- **THEN** система возвращает пустой список `MarketDataRow`
- **AND** ни один снимок не сохраняется в базу

### Requirement: Повторные попытки при сбое запроса

Система **SHALL** выполнять до **3 попыток** с экспоненциальной задержкой между ними.
Задержка = `retry_backoff_seconds * 2^(attempt-1)` (по умолчанию 1s, 2s, 4s).

Перехватываются исключения: `httpx.HTTPError` (сетевые ошибки, HTTP-статусы 4xx/5xx)
и `ValueError` (невалидный JSON).

#### Scenario: API недоступен, но восстанавливается

- **WHEN** первый запрос к MOEX завершается ошибкой
- **THEN** система ждёт `retry_backoff_seconds * 2^0` секунд и повторяет запрос
- **AND** если вторая попытка тоже падает — ждёт `retry_backoff_seconds * 2^1`
- **AND** если все 3 попытки исчерпаны — выбрасывается `MoexClientError`
- **AND** цикл нотификации пропускается (см. `scheduling`)

#### Scenario: Успешный запрос с первой попытки

- **WHEN** первый GET возвращает HTTP 200 с валидным JSON
- **THEN** повторных попыток не выполняется
- **AND** данные сразу передаются на парсинг

### Requirement: Идемпотентное сохранение снимка цен

Система **SHALL** сохранять все полученные строки каждый цикл в таблицу `price_snapshots` с
общим таймстампом `snapshot_ts` в UTC.

Ограничения на уровне БД:
- **UNIQUE**(secid, snapshot_ts) — первичный ключ
- Повторная вставка в ту же секунду → `ON CONFLICT DO NOTHING` → 0 новых строк

**Примечание**: `snapshot_ts` = `datetime.now(UTC)` в момент выполнения цикла,
а не округляется до минуты. Два цикла, запущенные в разное микросекундное окно,
создадут разные снимки.

#### Scenario: Повторный запуск цикла в ту же минуту

- **WHEN** цикл выполняется дважды с одинаковым `snapshot_ts`
- **THEN** первая вставка сохраняет все строки
- **AND** вторая вставка сохраняет 0 строк (ON CONFLICT DO NOTHING)

#### Scenario: Сохранение разных циклов

- **WHEN** два цикла имеют разные `snapshot_ts`
- **THEN** оба снимка сохраняются как разные строки в `price_snapshots`
- **AND** каждый снимок содержит полную копию всех ~500 бумаг за этот момент

### Requirement: Хранилище данных

Система **MUST** использовать SQLAlchemy 2.0 (async) с двумя бэкендами:
- **SQLite** (`aiosqlite`) — локальная разработка (по умолчанию)
- **PostgreSQL** (`asyncpg`) — production / Docker Compose

Таблица `price_snapshots`:

| Колонка | Тип | Источник | Примечание |
|---------|-----|----------|------------|
| id | BIGINT автоинкремент | — | PK |
| secid | VARCHAR(20) | SECID | Не NULL |
| last_price | Numeric(14,4) | LAST | NULL если не торговалась |
| val_today | Numeric(18,2) | VALTODAY | NULL если 0 |
| prev_close_change_pct | Numeric(8,4) | LASTTOPREVPRICE | **ВНИМАНИЕ**: хранит % изменения, а не цену |
| snapshot_ts | DateTime(tz=True) | now(UTC) | Не NULL, часть UNIQUE |

#### Scenario: Нормализация timestamps к UTC

- **WHEN** `snapshot_ts` передаётся в `insert_many`
- **THEN** временная зона нормализуется к UTC перед записью
- **AND** запросы `get_previous_prices` сравнивают timestamps в UTC на всех бэкендах

## Risks / Open Questions

1. **Название колонки `prev_close_change_pct`** вводит в заблуждение: хранит
   `LASTTOPREVPRICE` (процент изменения к предыдущей закрывающей цене),
   а не цену. Переименовать не рекомендуется без согласования — это breaking
   изменение схемы БД.

2. **Получение всех бумаг в одном ответе**: если MOEX изменит поведение
   пагинации, текущий клиент может получить неполный снимок. Тесты используют
   фикстуру с 502 строками, но production-поведение API может измениться.

3. **`retry_backoff_seconds` по умолчанию 1.0с** с экспоненцией: общее время
   ожидания при 3 сбоях = 1 + 2 = 3 секунды. Это достаточно ли для
   восстановления MOEX?
