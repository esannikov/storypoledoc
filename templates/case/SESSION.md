# {{TITLE}} — робоча сесія

## Objective

Одне конкретне питання цієї сесії:

## Scope

- Читаємо:
- Не читаємо:
- Потрібне рішення:

## Plan

1. Перевірити frozen release через `{{CLI_PATH}} release-check` і стан через `{{CLI_PATH}} session .`.
2. Працювати лише в ізольованому пакеті `research/agent_packets/<id>/`; не редагувати `data/` напряму.
3. Додати паспорт джерела, дозволений snapshot/hash, evidence spans і semantic alignment.
4. Передати submitted packet незалежному reviewer; зафіксувати hash і unresolved disagreements у `review.json`.
5. Після `packet-status` промотувати append-only командою `{{CLI_PATH}} promote . <packet> --operator <id>`.
6. Окремими проходами побудувати події/claims/hypotheses, Story Space, narrative, QA, rights і block-level screenplay.
7. Запустити `validate`, `build`, `world`, `trace` і вузький `query`; відкрити `OPEN_CASE.html`, пройти операторський кабінет і перевірити доказові траси у Story Studio.
8. До відкриття holdout зафіксувати run: `{{CLI_PATH}} run . --reason ... --operator ... --execution-kind hybrid`.
9. Порівняльний пакет створити лише після sealed run; не промотувати його до історичного канону.
10. Зафіксувати висновок, прогалини, розбіжності та рішення, що потребують людини.

## Decisions

- {{TODAY}} — кейс створено зі стандартного шаблону.
- {{TODAY}} — pinned system release: `{{SYSTEM_RELEASE_ID}}` / `{{SYSTEM_RELEASE_HASH}}`.

## Open questions

- Який перший доказ може змінити основну версію?
