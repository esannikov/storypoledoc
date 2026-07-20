# StorypoleDoc — людський старт

Це єдиний системний ентрипойнт для оператора. Агентам передавайте
[AGENT_START.md](AGENT_START.md); фізичну й логічну межу пояснює
[SYSTEM_BOUNDARY.md](SYSTEM_BOUNDARY.md).

## 1. Відкрити наявний кейс

```bash
cd /Users/sannikov/Desktop/SuperVault/03PROJECTS/StorypoleDoc
./storypoledoc library --open
```

Канонічна бібліотека:
`/Users/sannikov/Desktop/Supervault2/Shared/Projects/StorypoleDoc_Cases/`.
У кожному кейсі є стабільний `OPEN_CASE.html`. Також можна відкрити кейс за ID:

```bash
./storypoledoc open caillebotte
```

Перший екран — **Кабінет кейсу**, а не raw JSON і не один нав'язаний драфт.
Він показує головне питання, центральну напругу, стан доказів і виробництва,
людей у русі, їхні зв'язки, кілька можливих фільмів і наступні рішення.

Оберіть професійний погляд:

- **Сценарист** — лінії історії, дуги людей, сцени, добірка й монтаж;
- **Продюсер** — доступ, права, людські рішення, прогалини та здійсненність;
- **Режисер** — люди у зміні, простори, дії, звук і візуальна мова.

## 2. Перевірити чистий реліз і сховище

```bash
./storypoledoc doctor
./storypoledoc release-check
./storypoledoc storage
```

`release-check` доводить, що код, тести, шаблони, методологія та інструкції
відповідають одному frozen hash. Це перевірка версії, не істинності даних.
`storage` має показати малу систему в `SuperVault`, кейси у
`Supervault2/Shared/Projects` і допоміжний архів у `Supervault2/Archive`.

## 3. Створити доменно-порожній кейс

```bash
./storypoledoc init "Назва теми" --slug topic-slug
```

CLI створює зовнішній кейс, pin-ить release ID/hash, одразу будує порожній
операторський кабінет і оновлює `CASE_LIBRARY.html`. Кейс містить `data/`,
registered protocol, packet workspace, receipts, artifacts, outputs і runs.

До пошуку затвердьте в `protocol/experiment.json`:

1. 3–5 конкретних дослідницьких питань;
2. include/exclude та часову межу;
3. критерії входження джерел і відоме забруднення;
4. holdout: фільми, сценарії, treatments, prompt banks і старі outputs;
5. primary/secondary outcomes і stopping rule.

## 4. Не давати агенту прямий доступ до канону

```bash
CASE=/Users/sannikov/Desktop/Supervault2/Shared/Projects/StorypoleDoc_Cases/topic-slug
./storypoledoc packet-init topic-slug \
  --packet-id topic-p1-researcher-a \
  --role scope_corpus \
  --operator researcher-a
```

Агент працює тільки в packet. Після `status: submitted` він обчислює hash:

```bash
./storypoledoc packet-hash "$CASE/research/agent_packets/topic-p1-researcher-a"
```

Інший reviewer підписує саме цей hash у `review.json`. Потім:

```bash
./storypoledoc packet-status "$CASE/research/agent_packets/topic-p1-researcher-a" --case topic-slug
./storypoledoc promote topic-slug "$CASE/research/agent_packets/topic-p1-researcher-a" --operator lead-researcher
```

Promotion append-only: self/stale review, доступ до holdout у фактичному проході,
невідповідна роль, зовнішній artifact path, повторний ID або overwrite блокуються.

## 5. Послідовність функцій

1. `scope_corpus` — питання, корпус, source passports, contamination.
2. `extraction` — exact spans, сутності, події, місця, об'єкти, відношення.
3. `verification` — незалежна перевірка alignment, claims, hypotheses і QA.
4. Adjudication — рішення щодо розбіжностей зі збереженням первинних packets.
5. `narrative` — Story Space, сцени, візуальна мова, rights, block-level draft.
6. Людські source/domain/editorial/legal-ethics reviews актуального target hash.
7. Sealed pre-holdout run.
8. `comparison` — окремий непромотований пакет після відкриття holdout.

Не кожен крок потребує кількох агентів. Незалежні проходи обов'язкові для
екстракції/перевірки у validation study; narrative може вести один авторський
агент із людським редактором. Debate не замінює adjudication і baseline.

## 6. Перевірити й зафіксувати milestone

```bash
./storypoledoc session topic-slug
./storypoledoc validate topic-slug
./storypoledoc build topic-slug
./storypoledoc query topic-slug "вузьке питання" --mode research --save
./storypoledoc world topic-slug --trust-view agent_supported
./storypoledoc trace topic-slug <record-id>
./storypoledoc run topic-slug --reason "pre-holdout milestone" \
  --operator lead-researcher --execution-kind hybrid
```

`SCRIPT-READY: NO` дозволяє дослідницький драфт із видимими маркерами, але не
production-ready factual script. `runs/` hash-sealed і append-only за політикою;
вони не є фізично незмінними.

## 7. Три заплановані ізольовані тести

Протокол Tesla / Alan Turing / Edvard Munch описано в
[EXPERIMENT_PROTOCOL.md](EXPERIMENT_PROTOCOL.md). Кейси не створюються, доки
оператор не затвердить реєстраційні питання й склад holdout.
