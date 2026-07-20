# StorypoleDoc 3.4 — контракт даних

Після reviewed promotion вхідні `case.json`, `protocol/*.json`, `data/*.json`, case-local artifacts і promotion receipts є каноном процесу. `outputs/` — змінні похідні; `runs/<run_id>/` — hash-sealed пакет входів, результатів, process metadata, коду й audit trail. Він виявляє підміну, але не є криптографічно підписаним або фізично незмінним сховищем.

## Мінімальна структура

```text
case.json
protocol/
  experiment.json       # питання, корпус, ізоляція, holdout, outcomes
research/
  agent_packets/         # ізольовані пропозиції; не канон
  promotion_receipts/    # packet hash → reviewer → canonical transition
data/
  sources.json          # паспорти джерел
  evidence.json         # атомарні фрагменти
  entities.json         # сталі ID людей, місць, організацій, об'єктів
  events.json           # канонічні події та effects
  places.json           # місця і маршрути з координатною та історичною опорами
  artworks.json         # твори/об'єкти, їхня географія, репозиторії та image rights
  relations.json        # типізовані зв'язки людей, інституцій, подій, місць і творів
  claims.json           # конкурентні перевірювані версії
  interpretations.json  # авторські пояснення
  simulations.json      # лише noncanonical branches
  storyspace.json       # людська панорама і простір кількох можливих фільмів
  hypotheses.json       # доказові вузли, робочі гіпотези й типізовані ребра
  narrative.json        # story threads і screen order
  screenplay.json       # повний текст: scene → block → certainty → trace
  qa.json               # gold questions, hops, evidence, adjudication
  rights.json           # конкретні screen uses
artifacts/               # case-local review snapshots; зовнішні шляхи заборонені
outputs/                 # rebuildable projections
runs/                    # append-only-by-policy tamper-evident milestones
```

## Ланцюг провенансу

`source_id → artifact_ref.sha256 → evidence_id(locator + quote) → alignment → record_id → scene_id → use_id`

Повна специфікація й приклад — у [PROVENANCE_FORMAT.md](PROVENANCE_FORMAT.md).

## Чотири часові поля

- `events[].valid_time` — коли змінився світ;
- `events[].recorded_at` — коли запис увійшов у дослідницьку систему;
- `sources[].source_available_from` — відколи свідчення існувало/було доступне;
- `scenes[].screen_order` — коли матеріал розкривається глядачеві; це не історичний час.

## Подія і effects

Лише `record_type: fact` змінює канонічний стан. Дозволені effects:

- `set/add/remove` — атрибути сутності;
- `transfer` — custody конкретного `asset_id#portion_id`;
- `know` — явний стан знання/віри актора про event/claim;
- `relate` — реальне типізоване відношення між двома сутностями.

Інтерпретація і симуляція фізично не потрапляють до згортки стану.

## Claims

`claim` має питання, статус, `question_ids`, правило розв’язання і щонайменше дві версії, якщо статус `disputed`. Кожна ключова версія має `falsifier`, evidence trace і достатню кількість незалежних `independence_group`. Це поріг дослідницької опори, не автоматичний вирок істини.

## World Atlas

World Atlas — доказова проєкція канонічного корпусу, а не окрема «красива база фактів»:

- `places[].coordinates` потрібні для проєкції на карті й мають `basis`; точка будинку, муніципалітету чи сучасного музею — різні твердження;
- `routes[].stops` задають дослідницьку послідовність між відомими місцями, але лінія між точками не означає відновлений історичний шлях;
- `artworks[]` відокремлює `creation_place_id`, `depicted_place_id`, `current_repository_id` і `image.rights_status`;
- `relations[]` має одне дієслово (`family`, `friendship`, `patronage`, `collaboration`, `exhibited_with`, `influenced`, `owned`, `bequeathed_to` тощо), два валідні вузли, статус і доказову опору;
- усі `event_ids`, `source_ids` та `evidence_ids` перевіряються; причинний зв'язок не можна замінити біографічним сусідством.

В одному кейсі place/artwork може бути також entity з тим самим ID, якщо він бере участь у state effects. Розширення зберігає картографічні, каталожні та екранні поля; entity — стабільну ідентичність у моделі світу. Повний дидактичний опис — у [WORLD_ATLAS.md](WORLD_ATLAS.md).

## Narrative

`narrative.json` розділяє:

- `threads` — обіцянки, відкриття, payoff і статус дослідницької нитки;
- `scenes` — `screen_order`, режим, функцію, beat, visual strategy, record/evidence trace і screen-use IDs.

Реконструкція та симуляція обов’язково мають `on_screen_label`.

## Story Space

`storyspace.json` не є другим сховищем фактів. Це авторська проєкція evidence-моделі для роботи над фільмом:

- `orientation` — головне питання, центральна напруга, обіцянка, актуальність і шлях глядача;
- `story_paths` — щонайменше дві справді різні траєкторії з питанням, ставками, поворотами, можливим фіналом і візуальним підписом;
- `world_forces` — фізичні, людські, інституційні та символічні сили, які тиснуть на події;
- `timeline_lanes` — кілька часових доріжок; умовна гілка позначається окремо;
- `scene_ideas` — спостережувана дія, місце, звук, питання до героя, доступ, етика й джерельні опори;
- `visual_atlas` — не лише графіка, а простори, жести, матеріали, архів, звук, інтерв'ю та правила реконструкції;
- `source_constellations` — тематичні групи, які показують весь джерельний ландшафт і його межі;
- `writing_room` — openings/endings, мотиви, сім'ї героїв, комбінації та `do_not_claim`.

Внутрішні ID потрібні для трасування, але Story Studio не використовує їх як основну мову інтерфейсу. Кожне посилання на запис, сцену або джерело валідатор перевіряє; сильна драматургічна ідея не може створити новий факт.

## Hypothesis Graph

`hypotheses.json` не змінює стан світу і не є таблицею «найімовірніших відповідей». Він тримає три окремі сутності:

- `evidence_nodes` — процес, об’єкт, подія, людина, інституція, claim або спостереження; кожен вузол має власні `record_refs`, `entity_refs` і `source_ids`;
- `hypotheses` — версії, які можуть пояснювати кілька вузлів; обов’язкові питання, статус, можливі пояснення, фальсифікатори й наступний доказ;
- `relations` — напрям аргументу `supports / refutes / context / uncertain` між одним вузлом і однією гіпотезою.

Ребро не є числовою ймовірністю. Кількість джерел не створює автоматичного рейтингу, а одне джерело, повторене в кількох публікаціях, не стає незалежним підтвердженням. Повний дидактичний контракт — у [HYPOTHESIS_GRAPH.md](HYPOTHESIS_GRAPH.md).

## Screenplay

`screenplay.json` зберігає sequences і scenes, але атомом fact-check є `block`. Мінімальні поля блока: `block_id`, `type`, `certainty`, `text`. `fact` потребує `record_refs`; `claim` — `claim_refs`; `interpretation` — `interpretation_refs`; `simulation` — `simulation_refs` і видимого `on_screen_label` на сцені. `production_note` не можна видавати за записане інтерв'ю.

Build нормалізує старі inline citations у generated `INLINE-<record>-<n>` для навігації, не підвищуючи їхнього доказового статусу. Повний контракт outputs описано в [WORLD_MODEL_API.md](WORLD_MODEL_API.md).

## Rights

`sources[].rights` — орієнтир для дослідника. Юридичний production gate читає `rights.json`: один запис на один конкретний фрагмент і спосіб показу. `cleared` потребує legal basis, територій і proof; `review_required` та `blocked` блокують SCRIPT-READY.

## QA і reviews

QA охоплює single-hop, multi-hop і abstention/gap; human-pass має незалежного reviewer та дату. Чотири case reviews (`source`, `domain`, `editorial`, `legal_ethics`) підписують `review_target_hash`. Зміна будь-якого канонічного JSON анулює попередній підпис.

## Структурована помилка

```json
{
  "code": "EVIDENCE_QUOTE_NOT_FOUND",
  "severity": "error",
  "record_id": "EV001",
  "category": "evidence",
  "message": "Цитату не знайдено у зафіксованому snapshot.",
  "fix": "Виправте quote/locator або зафіксуйте правильну версію джерела."
}
```

Валідатор перевіряє форму й інваріанти. Він не доводить правдивість джерела, законність винятку чи наукову валідність методу.
