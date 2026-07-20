# Перевірені методологічні опори

Цей список не доводить валідність StorypoleDoc автоматично. Він показує, які частини архітектури мають незалежні академічні або інженерні аналоги.

## Фактоїдна просопографія

King's College London описує factoid prosopography як підхід, центрований на фактоїді, і веде його від робіт Центру цифрових гуманітарних наук із середини 1990-х. Окрема сторінка моделі визначає первинні історичні джерела як місце, звідки походять factoids.

- [KCL — Factoid Prosopography](https://www.kcl.ac.uk/factoid-prosopography)
- [KCL — About Factoid Prosopography](https://www.kcl.ac.uk/factoid-prosopography/about)
- [KCL — FPO Sources](https://www.kcl.ac.uk/factoid-prosopography/fpo-sources)
- Short, H., & Bradley, J. (2005). *Texts into Databases: The Evolving Field of New-style Prosopography*. DOI: 10.1093/llc/fqi022.

Що беремо: запис має зберігати зв'язок із конкретним місцем у джерелі. Чого не беремо: слово «фактоїд» саме по собі не робить екстракцію правильною.

## Event sourcing

Martin Fowler формулює базовий патерн: кожна зміна стану фіксується як event object, а послідовність подій зберігається разом зі станом.

- [Martin Fowler — Event Sourcing](https://martinfowler.com/eaaDev/EventSourcing.html)

Що беремо: незмінний журнал, детермінована згортка, replay, похідні проекції. Чого не беремо: інженерний патерн не вирішує сам по собі питання історичної істини або якості джерела.

## CIDOC CRM і Linked Art

CIDOC CRM — формальна event-centric модель інтеграції культурно-історичної інформації. Linked Art дає практичний профіль для мистецтва й музеїв; provenance описується через створення/виявлення, передачі власності або custody та подальшу історію об'єкта.

- [CIDOC CRM](https://cidoc-crm.org/)
- [CIDOC CRM 7.1.1 definition](https://cidoc-crm.org/Resources/definition-of-the-cidoc-conceptual-reference-model-v7.1.1)
- [Linked Art Data Model](https://linked.art/model/)
- [Linked Art — Object Provenance](https://linked.art/model/provenance/)
- [Linked Art — Provenance Activity API](https://linked.art/api/1.0/endpoint/provenance_activity/)

Що беремо: подієцентричність, окремі ролі actor/participant/object/place, розрізнення transfer of title, custody, movement і rights. Чого не беремо: повну CIDOC-онтологію до того, як питання кейсу потребує її складності.

## Методологічний висновок

StorypoleDoc не заявляє новизну окремих компонентів. Його власна цінність — у зібраному робочому контракті для документального сценарію: точна цитата → подія → стан → перевірка → поліфонія → сценарний пакет із явним гейтом готовності.

## Provenance, belief та часові стани

- [W3C PROV-O Recommendation](https://www.w3.org/TR/prov-o/) — мінімальна
  міжсистемна мова `Entity–Activity–Agent`, derivation і responsibility. Для
  StorypoleDoc це основа майбутнього export/profile, але provenance не є
  перевіркою істинності.
- Jensen et al. (1994). [*A Consensus Glossary of Temporal Database
  Concepts*](https://doi.org/10.1145/181550.181560) — formal distinction valid
  time / transaction time. StorypoleDoc додає окремі source availability та
  audience knowledge, бо database semantics недостатня для епістемічного replay.
- [CRMinf 1.2.1](https://cidoc-crm.org/extensions/crminf/html/CRMinf_v1.2.1.html)
  — proposition set, argumentation, inference, belief adoption, evidence і
  belief value. Беремо розділення observation/proposition/inference/adoption;
  не автоматизуємо історичну істину одним числовим score.
- Kuhn et al. (2018). [*Decentralized provenance-aware publishing with
  nanopublications*](https://doi.org/10.1109/eScience.2018.00024) — атомарний
  assertion із provenance та publication information. Це підтримує packet-level
  hash і малу одиницю твердження, але не усуває metadata overhead.

## Abstention і multi-agent межі

- Geifman & El-Yaniv (2019). [*SelectiveNet*](https://proceedings.mlr.press/v97/geifman19a.html)
  — reject option слід оцінювати через risk–coverage trade-off. Ми переносимо
  метрику, а не результати classification benchmark на історичний корпус.
- Smit et al. (2024). [*Should we be going MAD?*](https://proceedings.mlr.press/v235/smit24a.html)
  — multi-agent debate не надійно перевершує self-consistency та multi-path
  ensembles без tuning. Тому debate не є gate; незалежні проходи порівнюються з
  простішим зареєстрованим baseline за якістю, часом і вартістю.
- Lorenz et al. (2011). [*How social influence can undermine the wisdom of crowd
  effect*](https://doi.org/10.1073/pnas.1008636108) — непрямий людський
  контрдоказ: ранній обмін відповідями може зменшити diversity без зростання
  accuracy. Звідси sealed first pass і видимий dissent; це не пряме дослідження
  LLM-агентів.

## Reproducibility та screenplay holdout

- Burrows (2023). [*Reproducibility, verifiability, and computational historical
  research*](https://doi.org/10.1007/s42803-023-00068-9) — для перевірюваної
  цифрової історії публікуються collections, metadata, transformations,
  software, settings і outputs. Повторний запуск не доводить інтерпретацію.
- Soiland-Reyes et al. (2022). [*Packaging research artefacts with
  RO-Crate*](https://doi.org/10.3233/DS-210053) — research object як пакет data,
  software, workflows, outputs і metadata. StorypoleDoc 3.4 реалізує вузький
  file-backed precursor; повний RO-Crate/PROV export є interoperability work.
- Saxena & Keller (2024). [*MovieSum*](https://aclanthology.org/2024.findings-acl.239/)
  — 2,200 screenplay/summary pairs і long-context baseline. Придатне лише для
  structural comparison; public screenplay summaries не є documentary factual
  або artistic ground truth.
- Mirowski et al. (2023). [*Co-Writing Screenplays and Theatre Scripts with
  Language Models*](https://doi.org/10.1145/3544548.3581225) — підтримка
  hierarchical human-in-the-loop authoring і одночасно evidence про loops,
  logical gaps, consistency, stageability, plagiarism та bias risks. Отже,
  screenplay quality оцінює blinded expert review, а не один automatic metric.

## Narrative World Model

- Saifullah et al. (2026). [*Narrative World Model: Narratology-Grounded Writer Memory for Long-Form Fiction*](https://arxiv.org/abs/2607.05577), arXiv:2607.05577, preprint, CC BY 4.0.

Що беремо: доказові записи, причинне відсікання майбутнього, query-conditioned retrieval, bounded evidence packets, розрізнення chronology/reveal order, character knowledge, open promises і multi-hop QA з evidence spans.

Чого не заявляємо: стаття не валідує StorypoleDoc; її production backend і корпус не оприлюднені повністю, public multi-hop subset малий, conditioned generation ще не оцінена. Важливий ablation-висновок самих авторів: типові мітки не дали окремого приросту; сильніший сигнал походить від декомпозиції на придатні одиниці та пошуку під конкретний запит.

## Наукова доброчесність і звітування

- [COPE Core Practices](https://publicationethics.org/core-practices)
- [EQUATOR Network](https://www.equator-network.org/) — дисциплінарні reporting guidelines; використовувати відповідний стандарт джерельної науки, а не універсальний чеклист для всіх тем.
- [FAIR Guiding Principles](https://www.go-fair.org/fair-principles/) — корисні для findability/accessibility/interoperability/reuse, але FAIR не дорівнює істинності або відкритій ліцензії.

## Правова рамка

- [Закон України «Про авторське право і суміжні права» №2811-IX](https://zakon.rada.gov.ua/laws/show/2811-20?lang=uk)
- [Бернська конвенція, ст. 10](https://www.wipo.int/wipolex/en/text/500541)
- [EU CJEU: Spiegel Online v Beck, C-516/17](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=ecli%3AECLI%3AEU%3AC%3A2019%3A625)
- [US Copyright Act, §107](https://www.copyright.gov/title17/92chap1.html#107)

Практичний висновок винесено до [RIGHTS_AND_LEGAL.md](RIGHTS_AND_LEGAL.md): атрибуція, дослідницький доступ, ліцензія на артефакт і правова підстава конкретного screen use — різні речі.
