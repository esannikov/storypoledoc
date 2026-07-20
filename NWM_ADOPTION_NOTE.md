# Narrative World Model — що саме StorypoleDoc приймає і чого не заявляє

## Джерело

Saifullah, M., Kornmaier, T., Kazi, T., Sharma, V., Kanade, A. S., & Yadav, A. K. (2026). *Narrative World Model: Narratology-Grounded Writer Memory for Long-Form Fiction*. arXiv:2607.05577v1. Preprint marked “under review”, submitted 6 July 2026. [Abstract/PDF](https://arxiv.org/abs/2607.05577). Ліцензія препринту: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

## Яке твердження перевіряє стаття

Стаття оцінює memory/retrieval для long-form fiction, а не якість готового сценарію. Система зберігає evidence-backed typed temporal state й формує query-conditioned packet з causal cutoff. Один і той самий reader бачить лише пакет конкретної системи; це допомагає відокремити якість пам'яті/пошуку від answerer.

Автори повідомляють:

- private multi-hop slice: NWM Graph Retrieval 0.898 проти Graphiti 0.574, paired McNemar p < 10⁻⁵;
- public 576-item set: 0.625 проти 0.516, p = 0.0001;
- public multi-hop subset n=110: перевага 30 проти 16 є suggestive, але не significant, p = 0.054.

Ці числа описують їхній benchmark і конфігурації. Вони не є метрикою StorypoleDoc.

## Корисні механіки

1. **Causal publish flow.** Прийнятий запис оновлює стан; майбутній scaffold не може просочитися у попередній cutoff.
2. **Evidence-backed typed state.** Подія, knowledge, relationship, object location/condition, open thread і narrative function зберігаються окремими записами з evidence span.
3. **Temporal validity.** Старе значення лишається історією; поточний slice бере останній чинний стан, а не останню згадку.
4. **Event order / reveal order.** Час світу й час розкриття — різні осі.
5. **Query-conditioned retrieval.** Питання отримує обмежений heterogeneous packet і один крок графових сусідів замість dump усієї пам'яті.
6. **Multi-hop QA.** Перевіряються knowledge boundary, relationship change, object state, temporal order, setup/payoff і composite questions.
7. **Downstream invalidation.** Зміна прийнятого розділу анулює залежні edges; у StorypoleDoc змінений input hash анулює derived outputs і review hash.

## Адаптація до документалістики

| NWM | StorypoleDoc |
|---|---|
| accepted chapter | канонічний evidence-backed record |
| chapter checkpoint | event checkpoint / research cutoff |
| character knowledge | явний `know` effect; відсутність = not modelled |
| object location/state | entity attributes і custody portions |
| story event order | `valid_time` |
| reveal order | `screen_order` |
| evidence packet | query packet і block inspector |
| writer continuation | provenance-first documentary block |
| chapter republish invalidation | input/engine/review hash invalidation |

Документалістика додає те, чого fiction-memory benchmark не потребує: source existence/content/alignment gates, competing real-world claims, screen-use rights, simulation disclosure, dual-use exclusions і людські source/domain/editorial/legal reviews.

## Обмеження, які не можна приховувати

- Conditioned generation автори лишають майбутньою роботою; стаття не доводить, що NWM створює кращий long-form text.
- Private corpus, benchmark і production backend не розповсюджуються; повна незалежна реплікація private results неможлива з оприлюдненого пакета.
- Private benchmark навмисно narratology-tilted.
- Automatic scorer не є людською еквівалентністю.
- Порівняння не охоплює всі можливі GraphRAG/temporal-KG конфігурації.
- Ablations авторів показують, що самі type labels не дали окремого приросту. Практичний важіль — decomposition плюс query-conditioned retrieval.

## Висновок для StorypoleDoc

Стаття зміцнює дизайн world-model API, checkpoints, causal cutoff, reveal order і query packets. Вона не підвищує статус жодного кейсу, не робить NYC `SCRIPT-READY` і не перетворює Caillebotte legacy candidates на факти.

## Ліцензійна межа

CC BY 4.0 дозволяє поширювати й адаптувати матеріал, у тому числі комерційно, за умови належної атрибуції, посилання на ліцензію та позначення змін. Це не надає прав на сторонні матеріали, publicity/privacy/moral rights і не створює враження endorsement. StorypoleDoc адаптує ідеї й цитує короткі фрагменти; proprietary backend не копіюється і не заявляється відтвореним.
