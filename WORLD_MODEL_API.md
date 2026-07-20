# World Model API і provenance-first screenplay

## Навіщо цей шар

`world_state.json` відповідає на вузьке питання: який стан утворився після згортки подій. Сценаристові цього недостатньо. Йому треба бачити:

- чи є значення лише кандидатом або має доказовий trace;
- який стан був до й після події;
- що у світі невідомо або не змодельовано;
- коли подія сталася, коли дослідник її записав і коли глядач про неї дізнається;
- які claims, права та QA залежать від конкретної фрази сценарію.

Тому кожен `build` створює статичний file API в
`/Users/sannikov/Desktop/Supervault2/Shared/Projects/StorypoleDoc_Cases/<case>/outputs/api/`,
головну людську поверхню в `outputs/screenplay/STORY_STUDIO.html` і стабільний
case-root вхід `OPEN_CASE.html`. `READER.html` лишається alias для старих посилань.

## Три trust views

### `candidate`

Показує всі `record_type: fact`, навіть якщо немає цитати або джерело не перевірене. Це інструмент дослідника: він дозволяє побачити структуру гіпотези та прогалини. Текст із цього view не можна автоматично переносити у factual voice-over.

### `agent_supported`

Показує лише події, для яких система бачить джерело, локатор, короткий фрагмент і щонайменше agent-level перевірку. Це default view для сценарного R&D. Він не підміняє source/domain review людиною.

### `production_validated`

Показує agent-supported події лише після content gate і людського review актуального `review_target_hash`. Навіть цей view не очищає сторінку, фотографію, figure або archive footage для екрану: це робить `rights.json`.

## Атом стану

Подія може змінити кілька речей. API розкладає її effects на `state_atoms`:

```json
{
  "state_atom_id": "STATE-E010-01",
  "target": "entity:rdd_policy/attributes/stc_audit_2019",
  "operation": "set",
  "value": "performance and sustainment limitations documented",
  "valid_time": {"start": "2019-05-13"},
  "derived_from_event_id": "E010",
  "evidence_ids": ["INLINE-E010-01"],
  "support_status": "agent_supported",
  "blocking_issues": [],
  "forbidden_inferences": []
}
```

`INLINE-*` — стабільний generated ID для старого inline evidence. Він робить trace клікабельним, але не підвищує статус матеріалу. У schema 2.x канонічним лишається окремий `evidence_id` із pinned artifact hash.

## Checkpoints і переходи

Кожен trust view має початковий checkpoint і стан після кожної допустимої події:

```text
CP-AGENT_SUPPORTED-009 → E010 → CP-AGENT_SUPPORTED-010
```

Перехід містить `changed_paths`, `effects`, evidence assessment і `before_checkpoint/after_checkpoint`. Це дає сценарному читачеві не просто «факт», а драматургічно корисну відповідь: що саме стало іншим.

## Чотири годинники

| Годинник | Поле | Питання |
|---|---|---|
| World | `valid_time` | Коли змінився світ? |
| Research | `recorded_at` | Коли команда внесла цей запис? |
| Epistemic | `source_available_from` + `know` | Що конкретна аудиторія могла знати? |
| Screen | `screen_order` | Коли це відкривається глядачеві? |

Відсутність `know`-effect означає `not modelled`, а не `did not know`. Reveal order ніколи не переписує chronology.

## Screenplay block як основна одиниця

Сцена надто велика для точного fact-check. `data/screenplay.json` зберігає blocks:

```json
{
  "block_id": "B14.03",
  "type": "voiceover",
  "certainty": "claim",
  "text": "Це не доказ, що Нью-Йорк не здатен реагувати...",
  "claim_refs": ["C002"],
  "forbidden_inferences": ["Program limitation != total NYC failure"]
}
```

Дозволені certainty:

- `fact` — потрібен `record_refs` до event;
- `claim` — потрібен `claim_refs`;
- `interpretation` — потрібен `interpretation_refs`;
- `simulation` — потрібен `simulation_refs` і видимий scene label;
- `production_note` — питання, завдання або placeholder, не факт;
- `unknown` — свідома межа знання.

У режимі «Сценарій» Story Studio синхронізує block із людським inspector: exact evidence, рівень певності, concrete screen use і технічні деталі за запитом. Deep link до режиму має форму:

```text
STORY_STUDIO.html#view=script
```

`story_studio.operator_cockpit` є похідним операторським контрактом: окремі
маршрути сценариста, продюсера й режисера, п’ять незалежних станів готовності,
люди з крайніми зафіксованими подіями, лічильники корпусу та наступні рішення.
Він не створює нових фактів і не підвищує trust view.

## Логічні запити

API є файловим, тому не потребує сервера. Його ресурси відповідають таким операціям:

```text
stateAt(trust_view, at)
stateBefore(event_id)
stateAfter(event_id)
diff(checkpoint_a, checkpoint_b)
trace(record_id)
uses(record_id | scene_id | block_id)
ready(block_id)
```

Для двох найчастіших запитів є CLI:

```bash
./storypoledoc world <slug> --trust-view agent_supported --at 2019
./storypoledoc trace <slug> E010
```

## Що запозичено з Narrative World Model

Стаття Saifullah et al., *Narrative World Model* ([arXiv:2607.05577](https://arxiv.org/abs/2607.05577), v1, CC BY 4.0) обґрунтовує корисність evidence-backed typed temporal state, causal cutoff, event/reveal order і query-conditioned retrieval для multi-hop story-state questions.

У StorypoleDoc retrieval має додатковий документальний gate: тематично релевантний запис або назва джерела не стають evidence. Без перевіреного джерела, локатора, цитати й semantic trace результат лишається `abstain`, а збіг повертається окремо як lead для подальшого дослідження.

StorypoleDoc переносить ці механіки в документальну область з додатковими межами evidence alignment, claims, screen-use rights і людського sign-off. Стаття не є валідацією StorypoleDoc: її conditioned generation ще не оцінено, production backend і private corpus закриті, а public multi-hop subset має обмежену статистичну потужність.

## Історичний приклад: Caillebotte 3.2

Після міграції case 3.2 мав 56 candidate і 56 agent-supported подій, 173 evidence spans, 17 сцен і 98 screenplay blocks. `production_validated` лишався порожнім через людські та rights gates. Раніші runs із 28 legacy candidates збережені як історія розвитку, але не описують фінальний стан кейсу. Сам кейс лежить поза системою в `/Users/sannikov/Desktop/Supervault2/Shared/Projects/StorypoleDoc_Cases/caillebotte/` і не входить до frozen release.

## Supported-with-gates приклад: NYC RDD

У NYC-кейсі 14 історичних подій входять до view `agent_supported` зі статусом `agent_supported_legacy`: цитати й локатори звірені на рівні старого контракту, але немає v2 pinned-artifact guarantee. `production_validated` тому лишається порожнім незалежно від майбутнього legacy sign-off — потрібна міграція на schema v2. Сценарій має 18 сцен і 84 blocks; rights review для thesis/NYC screenshots/archive/interviews і human review лишають `SCRIPT-READY: NO`.
