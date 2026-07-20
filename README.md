# StorypoleDoc

StorypoleDoc 3.4 — файлова дослідницька й сценарна система, яка перетворює джерела про реальну тему на панораму світу, карту місць і маршрутів, мережу людей та інституцій, каталог матеріальних об'єктів, кілька можливих фільмів, причинно-часову модель, граф спростовних гіпотез, набір сцен і візуальних стратегій та provenance-first сценарний пакет.

Система дає tamper-evident відтворюваність, а не автоматичну істину: hash доводить незмінність зафіксованої версії, валідатор — виконання контракту, людські review — змістове/редакційне/правове рішення.

Головна обіцянка системи подвійна: сценарист спочатку бачить людей, сили, місця, часові лінії та альтернативні історії людською мовою; коли потрібна перевірка, будь-який факт можна простежити назад до події, цитатного фрагмента і джерела. Інтерпретація та симуляція позначені окремо.

## Швидкий старт

```bash
cd /Users/sannikov/Desktop/SuperVault/03PROJECTS/StorypoleDoc
./storypoledoc doctor
./storypoledoc release-check
./storypoledoc library --open
./storypoledoc init "Моя тема" --slug my-topic
./storypoledoc open my-topic
./storypoledoc session my-topic
```

Після внесення джерел і подій:

```bash
CASE=/Users/sannikov/Desktop/Supervault2/Shared/Projects/StorypoleDoc_Cases/my-topic
./storypoledoc packet-init "$CASE" --packet-id my-topic-p1-a --role extraction --operator researcher-a
./storypoledoc packet-status "$CASE/research/agent_packets/my-topic-p1-a" --case "$CASE"
./storypoledoc promote "$CASE" "$CASE/research/agent_packets/my-topic-p1-a" --operator lead
./storypoledoc validate "$CASE"
./storypoledoc build "$CASE"
./storypoledoc replay "$CASE" --mode world --at 1991
./storypoledoc query "$CASE" "Хто і якими доказами змінив рішення?" --mode research --save
./storypoledoc world "$CASE" --trust-view agent_supported --at 1991
./storypoledoc trace "$CASE" E010
./storypoledoc run "$CASE" --reason "research milestone" --operator "researcher-id" --execution-kind hybrid
```

Результати з'являються в
`/Users/sannikov/Desktop/Supervault2/Shared/Projects/StorypoleDoc_Cases/<slug>/outputs/`.
У корені кейсу `OPEN_CASE.html` є стабільним входом, а `CASE_HOME.md` — коротким
операторським паспортом:

- `validation_report.md` і `.json` — що пройдено, що блокує сценарій;
- `world_state.json` — стани світу за подіями;
- `event_states.json` — переходи до/після кожної події;
- `claim_state.json` — спірні версії без автоматичного «вироку»;
- `interpretation_state.json` — авторські синтези, відділені від фактів;
- `simulation_state.json` — conditional branches з обов’язковим noncanonical статусом;
- `control_state.json` — стан дослідницького процесу;
- `narrative_state.json`, `qa_state.json`, `rights_state.json` — окремі production gates;
- `story_studio.json` — людська панорама: траєкторії, сили, часові доріжки, граф гіпотез, сцени, візуальні ходи й джерельні сузір'я;
- `api/world_atlas.json` — карта місць і маршрутів, каталог об'єктів/творів та типізована мережа відношень із доказовими трасами;
- `api/` і `world_api.json` — fail-closed world-model API з candidate/agent-supported/production-validated views, checkpoints і trace indices;
- `graph.json`, `lineage.json`, Mermaid-файли — відношення і provenance;
- `visualizations/index.html` — автономний evidence workbench без сервера/CDN;
- `screenplay/SCREENPLAY_DRAFT.md` — сценарний драфт із block-level provenance;
- `screenplay/STORY_STUDIO.html` — автономний кабінет команди: професійний погляд → стан кейсу → люди у зміні → можливі фільми → світ → карта → зв'язки → твори → час → гіпотези → сцени → візуальна мова → джерела → драфт; джерельні чіпи відкривають цитату, локатор, пов’язану тезу, межу та зовнішній оригінал без виходу з панелі;
- `screenplay/STORY_ATLAS.md` — повна друкована панорама світу й сценарних можливостей без технічної мови;
- `screenplay/READER.html` — сумісний alias того самого Story Studio для старих посилань;
- `screenplay/SCRIPT_PACKET.md` — доказовий пакет для treatment/сценарію;
- `screenplay/SCENARIO_BRANCHES.md` — хронологія можливих станів і decision gates без змішування з каноном.

## Структура

```text
StorypoleDoc/
├── START_HERE.md              # людський ентрипойнт
├── AGENTS.md / AGENT_START.md # agent router і функціональні контракти
├── SYSTEM_BOUNDARY.md         # фізична й логічна межа system/case/run
├── SYSTEM_RELEASE.json        # frozen hash системи без кейсів
├── METHODOLOGY.md             # канонічний метод v3.0
├── DATA_CONTRACT.md           # точні поля й шари
├── HYPOTHESIS_GRAPH.md        # універсальний доказовий граф гіпотез
├── WORLD_ATLAS.md             # карта, маршрути, об'єкти й типізовані зв'язки
├── WORLD_MODEL_API.md         # checkpoints, trust views і screenplay blocks
├── NWM_ADOPTION_NOTE.md       # точна межа запозичення arXiv:2607.05577
├── PROVENANCE_FORMAT.md       # source → span → record → scene → screen use
├── METHOD_VALIDATION_PROTOCOL.md
├── EXPERIMENT_PROTOCOL.md     # Tesla/Turing/Munch preregistration
├── ARTICLE_METHODS_BLUEPRINT.md
├── RIGHTS_AND_LEGAL.md
├── TEACHING_GUIDE.md          # як викладати метод
├── REFERENCES.md              # перевірені зовнішні опори
├── storypoledoc                # CLI
├── code/                       # runtime, promotion, release seal і тести
├── templates/case/             # чистий універсальний шаблон без даних демонстраційного кейсу
├── templates/agent_packet/     # ізольований пакет із review target
└── templates/validation/       # frozen gold/candidate benchmark

/Users/sannikov/Desktop/Supervault2/Shared/Projects/StorypoleDoc_Cases/
                                # активна бібліотека дослідницьких світів
```

## Статуси готовності

- `PROTOTYPE` — файли існують, але докази ще неповні.
- `MECHANISM-PASS` — код детерміновано будує стани й ловить ін'єктовані помилки.
- `CONTENT-PASS` — pinned artifacts, цитати, локатори й semantic alignment відтворювані.
- `SCRIPT-READY` — усі machine gates плюс source/domain/editorial/legal-ethics sign-offs на актуальний hash.
- `METHOD-VALIDATED` — заморожений протокол на ≥3 різнотипних незалежно анотованих кейсах із опублікованими метриками.

Рушій StorypoleDoc 3.4 є реалізованим кандидатом із frozen-release, isolated-packet і tamper-evident run контрактами. Операторський кабінет дає окремі погляди сценариста, продюсера й режисера, показує людей у русі, наступні рішення та розрізняє авторський драфт, доказову готовність і виробниче очищення. Story Space, джерельні чіпи, Hypothesis Graph і World Atlas підтримують авторський синтез, але не підвищують доказовий статус корпусу. Кейс, карта чи каталог стають content-pass лише тоді, коли їхні записи мають відтворюваний evidence trace; жодна машинна збірка, agent consensus або hash не підміняє людські source/domain/editorial/legal review.
