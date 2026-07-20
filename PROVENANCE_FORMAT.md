---
type: specification
id: storypoledoc.provenance.v3
status: implemented
updated: 2026-07-20
---

# Формат провенансу StorypoleDoc 3.0

## Навіщо

Посилання у титрах відповідає на питання «звідки це взято». Провенанс відповідає на складніше: яку версію джерела бачили, де саме фрагмент, що він буквально говорить, яке формулювання підтримує, хто це перевірив, у якій сцені його використано і на якій правовій підставі показують.

## Атомарна одиниця

```json
{
  "evidence_id": "EV042",
  "source_id": "S012",
  "locator": {"page": "47", "paragraph": "2"},
  "quote": "Короткий автентичний фрагмент",
  "artifact_ref": {
    "text_snapshot_path": "artifacts/S012.txt",
    "sha256": "64-hex-digest",
    "seal_mode": "copy"
  },
  "verification": {
    "quote_status": "agent_verified",
    "checked_by": "researcher-id",
    "checked_at": "2026-07-18"
  },
  "links": [{
    "record_id": "E017",
    "alignment": "direct",
    "review_status": "agent_verified",
    "note": "Підтримує дату й суб'єкта; не доводить мотив"
  }]
}
```

## Значення alignment

- `direct` — фрагмент прямо підтримує все формулювання;
- `qualified` — підтримує лише явно названу частину;
- `context` — пояснює тло, але не доводить record;
- `contradicts` — суперечить;
- `unsupported` — зв’язок відхилено;
- `pending` — ще не перевірено.

## П'ять незалежних перевірок

1. `identity`: джерело та версія існують.
2. `integrity`: snapshot не змінився; hash збігається.
3. `fidelity`: quote буквально знайдено у snapshot і locator придатний для повторної перевірки.
4. `alignment`: quote справді підтримує точне формулювання, не лише тему поруч.
5. `independence`: перехресні джерела не є копіями одного походження.

Hash підтверджує лише незмінність файлу. Авторитетність, істинність і legal clearance залишаються окремими питаннями.

Artifact path завжди відносний до case root і не може виходити за його межі.
`seal_mode: copy` копіює snapshot у milestone run; `hash_only` записує path/hash,
коли ліцензія або чутливість забороняє redistribution. Hash-only run є
перевірюваним лише там, де reviewer має законний доступ до того самого artifact.

## Process provenance

Канонічний запис має ще один ланцюг:

`agent/human → isolated packet hash → independent reviewer → promotion receipt → canonical input hash → reducer/code hash → run manifest`.

Пакет є proposal, receipt — доказ контрольованого переходу, а run — seal
конкретної версії. Жоден із них не підвищує semantic status без source/domain
review. Оригінальні packets і dissent зберігаються, щоб consensus не стирав
походження рішення.

## Lineage до сценарію

Кожна сцена має `record_refs`, `evidence_ids` і `screen_use_ids`. Це дозволяє:

- відкрити доказ одним кліком;
- побачити, чи сцена є фактом, інтерпретацією, реконструкцією або симуляцією;
- анулювати залежні сцени після зміни/видалення evidence;
- скласти source notes, fact-check packet і clearance report без ручного копіювання.

## Обмежені джерела

Не кладіть повні захищені PDF у публічний пакет лише заради hash. У case-local
artifact store можна зафіксувати дозволений короткий review snapshot; для
обмеженого матеріалу використовуйте `hash_only` і access/omission note. Зовнішні
абсолютні paths не допускаються, бо вони руйнують ізоляцію та відтворюваність.
`artifact_ref` не надає права повторно розповсюджувати артефакт.
