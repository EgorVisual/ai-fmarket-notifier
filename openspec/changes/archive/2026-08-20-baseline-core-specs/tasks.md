# План реализации: baseline-core-specs

Это change захвата baseline specs — **никакого нового кода не пишется**.
Задачи сфокусированы на валидации спек против существующего кода.

## 1. Валидация specs против кода

- [ ] 1.1 Проверить соответствие спеки `market-data-ingestion` коду в `core/clients/moex.py`, `core/database/models.py`, `core/database/repositories.py`
- [ ] 1.2 Проверить соответствие спеки `signals` коду в `services/ranking.py`
- [ ] 1.3 Проверить соответствие спеки `digest` коду в `services/digest.py`
- [ ] 1.4 Проверить соответствие спеки `notifications` коду в `services/cycle.py` (`_send_to_subscribers`)
- [ ] 1.5 Проверить соответствие спеки `user-preferences` коду в `services/telegram.py`, `core/database/repositories.py` (SubscriberRepository)

## 2. Валидация через тесты

- [ ] 2.1 Запустить `pytest tests/test_ranking.py` — покрывает сигналы (рост 15м, фильтр ликвидности, top-N)
- [ ] 2.2 Запустить `pytest tests/test_digest.py` — покрывает форматирование digest
- [ ] 2.3 Запустить `pytest tests/test_moex.py` — покрывает парсинг MOEX ISS ответа
- [ ] 2.4 Запустить `pytest tests/test_pipeline.py` — покрывает end-to-end цикл, календарь, репозитории, подписчики

## 3. Проверка неясностей (risks)

- [ ] 3.1 Зафиксировать расхождение `POLL_INTERVAL_MINUTES`: `.env` = 1, `.env.example` = 15
- [ ] 3.2 Зафиксировать misleading название колонки `prev_close_change_pct`
- [ ] 3.3 Зафиксировать отсутствие per-user настроек и watchlist как intentional MVP out-of-scope

## 4. Архив спек (sync to main specs)

- [ ] 4.1 Выполнить `openspec sync-specs` для копирования baseline specs в `openspec/specs/`
- [ ] 4.2 Выполнить `openspec validate` для проверки валидности всех артефактов
- [ ] 4.3 Выполнить `openspec archive` для завершения change

## Порядок выполнения

1. Валидация spec → код (задачи 1.1–1.5)
2. Валидация spec → тесты (задачи 2.1–2.4)
3. Резолюция risks (задачи 3.1–3.3) — без изменения кода
4. Архив спек в main specs (задачи 4.1–4.3) — только если все предыдущие задачи выполнены

## План проверок

- **pytest**: `poetry run pytest` — все тесты должны пройти (baseline, без изменений)
- **openspec validate**: проверка структуры и связей артефактов
- **openspec archive**: копирование specs в основной каталог

## Риски и откат

**Риск**: baseline спека может не соответствовать фактическому code behaviour в
некоторых edge случаях.

**Mitigation**: каждая задача валидации (1.x, 2.x) проверяет spec против кода
и тестов. Расхождения фиксируются в `Risks / Open Questions` секциях спек,
а не исправляются на этом этапе.

**Откат**: baseline capture не вносит изменений в production-код. Откат =
удаление директории `openspec/changes/baseline-core-specs/`.
