---
type: validation_protocol
id: storypoledoc.method_validation.v2
status: frozen_candidate
updated: 2026-07-20
---

# Протокол зовнішньої валідації методу

## Твердження, яке перевіряємо

StorypoleDoc має зменшувати непідкріплені твердження та втрату провенансу, не погіршуючи здатність дослідника побудувати точну й зрозумілу документальну структуру. Детермінований build сам цього не доводить.

## Заморожений дизайн

1. До оцінки зафіксувати engine version, контракт, питання, метрики й exclusion rules.
2. Взяти три різнотипні біографічно-мистецькі кейси Tesla / Turing / Munch, обґрунтувати variation source ecology, ethics, rights і world projections; не видавати три кейси за доказ універсальності.
3. Два дослідники незалежно анотують однаковий source packet у прихованих один від одного packet; третя людина adjudicates розбіжності, зберігає dissent і створює gold set.
4. Окремо дати held-constant reader лише query packet і вимагати відповідь або `abstain` з evidence IDs.
5. Порівняти StorypoleDoc з контрольним workflow без структурованого провенансу, а multi-pass — із зареєстрованим single-agent/self-consistency baseline на однаковому часі, корпусі й бюджеті.
6. Опублікувати всі помилки, зміни протоколу й невдалі кейси, а не лише середні бали.
7. Заморозити release до першого кейсу; film/script holdout відкривати один раз після sealed pre-holdout run. Після tuning цей holdout уже не є final.

## Метрики

- extraction precision/recall/F1 для подій, акторів, часу і evidence links;
- semantic-alignment precision: частка links, які gold reviewer визнав справжньою підтримкою;
- unsupported-claim rate у treatment;
- provenance completeness: частка factual sentences із повним `source→span→record→scene`;
- temporal leakage rate у трьох replay modes;
- abstention precision/recall на питаннях без достатніх доказів;
- risk–coverage curve та unsupported-error rate при зростанні coverage;
- agreement: Cohen’s kappa для парних категорій або Krippendorff’s alpha для кількох анотаторів/пропусків;
- time-to-audit і частка доказів, які незалежний reviewer відтворив;
- narrative usability — сліпа рубрика ясності/структури, окремо від factuality.

Механічний exact-match harness:

```bash
python3 code/method_benchmark.py gold.json candidate.json \
  --annotator-b second_annotator.json --output benchmark_report.json
```

Шаблони лежать у `templates/validation/`. Harness рахує precision/recall/F1 для items, labels, evidence links і record links, а також Cohen’s kappa для двох наборів категорій. Для складніших/пропущених/багатьох анотаторів Krippendorff’s alpha слід рахувати окремим зафіксованим statistical workflow; цей легкий код не підміняє його.

## Мінімальні негативні фікстури

Підмінений artifact hash; правдоподібна, але відсутня цитата; stale human review; залежні джерела, видані за незалежні; dead actor; частковий custody без portion; future leakage; симуляція у world state; сцена без trace/label; screen use без clearance; multi-hop answer з одним hop; питання, де правильна дія — утриматись.

Додаткові інфраструктурні фікстури v2: case path escape; packet artifact escape; self-review; stale packet review hash; роль із недозволеним data file; holdout access до comparison; ID collision; singleton overwrite; подвійна promotion; release drift; run без process receipts або з хибним execution kind.

## Умови статусів

- `MECHANISM-PASS`: усі deterministic/negative tests проходять на зафіксованому engine.
- `CASE-CONTENT-PASS`: gold reviewer відтворив критичні evidence links конкретного кейсу.
- `SCRIPT-READY`: усі machine gates і свіжі людські sign-offs зелені.
- `METHOD-VALIDATED`: протокол завершено на ≥3 корпусах, метрики й error analysis опубліковані, а ядро не підганялося під кожен кейс після розкриття gold set.

До виконання останньої умови коректний статус StorypoleDoc: **реалізований метод-кандидат із перевіреним механізмом**, а не науково валідований метод.
