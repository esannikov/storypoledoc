---
id: project.storypole_doc
type: project_state
status: active
priority: 2
domain: documentary_research_system
phase: frozen_release_3_4_ready_for_registered_cases
current_gate: protocol_registration_before_tesla_turing_munch
blocked_by:
  - human approval of case-specific research questions and holdout lists
  - execution of the three-case validation protocol
owner: sannikov
state_updated: 2026-07-20
updated: 2026-07-20
---

# StorypoleDoc — current system state

## Snapshot

StorypoleDoc 3.4 is a clean case-free system release candidate. Runtime,
domain-empty templates, human and agent entrypoints, isolated packets,
independent review, append-only promotion receipts, case-local artifact paths,
release pinning, tamper-evident runs and a publication protocol are implemented.

The human surface now opens at `<case>/OPEN_CASE.html` and starts with a
role-aware case cockpit for screenwriter, producer and director. It separates
authoring, evidence, human review, rights/ethics and production readiness;
shows character anchors and typed connections; and routes each next decision
into the relevant world, story, scene, visual or source view.

Conducted Caillebotte and NYC cases now live in
`/Users/sannikov/Desktop/Supervault2/Shared/Projects/StorypoleDoc_Cases/`.
Prior UI QA, caches and design-service files live in
`/Users/sannikov/Desktop/Supervault2/Archive/StorypoleDoc/`. The cases predate
3.3 and are not clean validation cases. Historical sealed-run paths inside their old manifests are
left untouched because modifying them would falsify the record.

## Verified implementation

- engine: `3.4.0`;
- frozen release: `storypoledoc-3.4.0-cbda9bf1817d` / `cbda9bf1817dafc37d2faf7f2043fd67ec8faf97ffc9b7bfa51005f2d07462b8`;
- automated suite: 37 tests after operator-entry hardening;
- case template and packet template: domain-empty;
- current method: `METHODOLOGY.md` v3.0;
- planned validation: Tesla / Alan Turing / Edvard Munch;
- paper status: protocol and methods blueprint ready; results not yet generated;
- scientific status: implemented method candidate, not `METHOD-VALIDATED`.
- operator browser QA: desktop and mobile layout, role switching, action routing,
  character drawer and case library PASS; 0 console errors/warnings;
- final neutral operator smoke: init → build → library → open PASS in the
  external archive; empty corpus correctly remained `SCRIPT-READY: NO`.

## Next

1. Register exact questions, corpus cutoffs, contamination and holdouts for all
   three cases before initializing any of them.
2. Execute the same release and baseline/multi-pass protocol on all cases.
3. Seal pre-holdout runs, then compare with registered films/scripts.
4. Publish metrics, costs, disagreements, failures, limitations and artifacts.

## Canonical artifacts

- `START_HERE.md` — human operational entrypoint.
- `AGENTS.md` and `AGENT_START.md` — machine-discoverable agent contracts.
- `SYSTEM_BOUNDARY.md` — system/case/run authority.
- `METHODOLOGY.md` — canonical method v3.0.
- `EXPERIMENT_PROTOCOL.md` — three-case frozen design.
- `ARTICLE_METHODS_BLUEPRINT.md` — article claim and reporting structure.
- `METHOD_VALIDATION_PROTOCOL.md` — metrics and validity states.
- `RELEASE_CHECKLIST.md` — launch and publication checklist.
- `/Users/sannikov/Desktop/Supervault2/Shared/Projects/StorypoleDoc_Cases/CASE_LIBRARY.html` — human case library.

## Open risks

- Formal provenance may still carry a semantically wrong claim.
- Multiple agents may repeat a correlated error; consensus is not validation.
- Opaque model training contamination cannot be ruled out.
- Reproducible replay does not validate historical interpretation.
- Rights clearance is per screen use and remains a human/legal decision.
