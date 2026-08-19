# fmarket-notifier

Telegram-бот, который каждые 15 минут в торговую сессию MOEX формирует топ
растущих акций режима TQBR по двум метрикам и рассылает его подписчикам:

- **рост за последние 15 минут** — собственный расчёт по сохранённой истории снимков цен;
- **рост с начала дня** — готовое поле `LASTTOPREVPRICE` из API MOEX ISS.

Никаких индикаторов, сигналов BUY/SELL и ML — только ранжирование по изменению цены (MVP).

## Стек

Python 3.12 · httpx (async) · APScheduler · SQLAlchemy 2.0 (async) · PostgreSQL
(SQLite для локальной разработки) · aiogram 3.x · Pydantic-settings ·
Poetry.

## Структура проекта

```
src/fmarket/
├── __main__.py                # точка входа (python -m fmarket)
├── core/                      # инфраструктура
│   ├── config.py              #   переменные окружения (Pydantic-settings)
│   ├── database.py            #   движок БД + репозитории
│   ├── models.py              #   ORM-модели (price_snapshots, subscribers)
│   ├── calendar.py            #   календарь торговой сессии MOEX
│   └── clients/
│       └── moex.py            #   HTTP-клиент MOEX ISS (+ DTO ответа)
└── services/                  # бизнес-логика
    ├── ranking.py             #   формирование топ-списков (см. docs/logic.md)
    ├── digest.py              #   форматирование сообщения
    ├── cycle.py               #   оркестрация цикла: fetch → store → rank → send
    ├── telegram.py            #   бот: /start, /stop
    └── scheduler.py           #   APScheduler
tests/                         # юнит- и интеграционные тесты
docs/logic.md                  # описание логики формирования топ-списков
```

## Как это работает

```
APScheduler (каждые 15 мин, только 10:00–18:45 MSK, будни)
        │
        ▼
GET iss.moex.com/.../boards/TQBR/securities.json   ← один запрос на все ~500 бумаг
        │  (блок marketdata: SECID, LAST, LASTTOPREVPRICE, VALTODAY, UPDATETIME)
        ▼
price_snapshots (secid, last_price, val_today, prev_close_change_pct, snapshot_ts)
        │  ← идемпотентная вставка: UNIQUE(secid, snapshot_ts), ON CONFLICT DO NOTHING
        ▼
Расчёт: growth_15m = (last_now − last_prev) / last_prev × 100   ← по снимку ~15 мин назад
        ▼
Фильтр ликвидности (VALTODAY ≥ MIN_TURNOVER) → сортировка → топ-N
        ▼
Telegram: сообщение всем активным подписчикам (таблица subscribers)
```

Детальное описание алгоритма формирования списков — в [docs/logic.md](docs/logic.md).

Пример сообщения:

```
📊 Топ движения MOEX | 14:15 MSK

🚀 Рост за 15 мин:
1. POSI  +3.2%  (838.20₽)
2. SFIN  +2.8%  (481.00₽)
3. TATN  +1.9%  (477.90₽)

📈 Рост за день:
1. KZOS-P +10.0%
2. SLAV   +7.3%
3. RUSN   +5.6%

Фильтр: оборот > 5 млн ₽
```

## Запуск локально (SQLite)

```bash
# один раз: установка Poetry (например, pip install poetry)
poetry install

cp .env.example .env
# заполните TELEGRAM_BOT_TOKEN (получите у @BotFather)
# при необходимости поменяйте DATABASE_URL / пороги

poetry run fmarket          # или: poetry run python -m fmarket
```

## Запуск через Docker Compose (PostgreSQL)

```bash
cp .env.example .env          # заполните TELEGRAM_BOT_TOKEN
docker compose up --build
```

В `docker-compose.yml` `DATABASE_URL` переопределяется на
`postgresql+asyncpg://fmarket:fmarket@db:5432/fmarket`, поэтому в `.env` его можно не указывать.

## Переменные окружения

| Переменная | По умолчанию | Описание |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | — (обязательная) | Токен бота от @BotFather |
| `DATABASE_URL` | `sqlite+aiosqlite:///./fmarket.db` | SQLAlchemy async URL |
| `TOP_N` | `10` | Размер топ-списка |
| `MIN_TURNOVER` | `5000000` | Мин. дневной оборот для фильтра ликвидности, руб. |
| `POLL_INTERVAL_MINUTES` | `15` | Интервал между циклами |
| `SNAPSHOT_TOLERANCE_MINUTES` | `5` | Допуск по времени для поиска снимка «15 мин назад» |
| `SESSION_START` / `SESSION_END` | `10:00` / `18:45` | Границы торговой сессии (Europe/Moscow) |
| `LOG_LEVEL` | `INFO` | Уровень логирования |

## Команды бота

- `/start` — подписаться на рассылку.
- `/stop` — отписаться.

## Разработка и тесты

```bash
poetry run pytest
```

Юнит-тесты покрывают расчёт `growth_15m`, топ-ранжирование с фильтром
ликвидности, расписание торговой сессии, репозитории и парсинг реального
ответа MOEX ISS (фикстура `tests/fixtures/moex_marketdata_sample.json` снята
с боевого API).

## Что осознанно вне MVP

- Индикаторы, сигналы BUY/SELL, риск-фильтры.
- Исторические свечи (только точечные снимки цены).
- Веб-интерфейс/дашборд.
- Праздничный календарь MOEX (учитываются только будни + временное окно сессии).
