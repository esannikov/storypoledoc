---
type: preregistration_template
status: ready_for_case_registration
engine: 3.4.0
---

# Frozen three-case validation protocol

The first intended comparison set is Tesla, Alan Turing, and Edvard Munch. The
system is ready to initialize them, but this document records a protocol—not
completed evidence or results.

## Research questions

1. Does StorypoleDoc reduce unsupported production-relevant claims while
   preserving useful narrative coverage?
2. Can independent researchers reproduce source-to-scene links and temporal
   states from the sealed package?
3. What kinds of causal, ethical, cinematic, and continuity errors remain after
   deterministic validation and independent review?
4. Does a structured multi-pass workflow outperform a registered single-agent
   baseline enough to justify its cost?

## Case rationale

- **Tesla:** abundant mixed-quality corpus and a planned generated short film;
  prior prompts, treatments, storyboards, generated images, and finished-film
  references are contamination/holdout material, not factual-pass input.
- **Turing:** a bounded biography with public archival and institutional sources,
  contested interpretation, secrecy, law, ethics, and well-known screen versions.
- **Munch:** a creator-centred world with diaries, letters, works, exhibition and
  reception histories, material-object provenance, and visual-rights questions.

Together they vary source ecology, event types, world projections, ethical
risk, and relation between life record and existing screen narratives.

## Frozen design

1. Freeze one `SYSTEM_RELEASE.json` before any case is initialized.
2. Register identical core fields and case-specific questions in each
   `protocol/experiment.json`.
3. Run a baseline with one agent plus registered self-consistency sampling.
4. Run independent extraction and verification passes. Initial packets remain
   hidden from one another until submission; adjudication preserves dissent.
5. Produce narrative/Story Space/screenplay from promoted evidence only.
6. Seal the pre-holdout run. Record cost, time, prompts/tools, errors, abstentions,
   human edits, and promotion receipts.
7. Open named films/scripts once. A blind expert panel scores the registered
   rubric without knowing condition where feasible.
8. Do not tune release 3.4 on final holdout results. If tuning occurs, relabel
   those materials as validation and acquire a new final holdout.

## Primary measures

- unsupported-claim rate with 95% confidence interval;
- evidence-link precision/recall/F1 against independently adjudicated gold;
- exact locator and artifact-hash coverage;
- temporal/world-state invariant violations;
- risk–coverage curve: unsupported error as coverage rises;
- abstention counts split into justified, excessive, and missed abstentions.

## Secondary measures

- inter-annotator agreement with disagreements and prevalence reported;
- source diversity and independence-group errors;
- number and reasons for human factual, editorial, ethical, rights, and
  cinematic revisions;
- elapsed time, model/tool calls, and cost by pass;
- blinded expert ratings of causal clarity, scene necessity, continuity,
  documentary ethics, and cinematic viability.

Style similarity, source count, consensus, ROUGE, and generated-film polish are
not primary validity measures.

## Stopping and failure rules

- Missing eligible evidence produces `abstain/gap`, not a guessed fact.
- Self-review, stale packet hash, holdout leakage, or release mismatch invalidates
  the affected pass.
- A code/protocol change invalidates cross-case comparability until all three
  cases are rerun.
- Human reviews remain mandatory before `SCRIPT-READY`; they cannot be inferred
  from an agent majority.
- Failure and null findings are published with the same artifact manifest and
  error taxonomy as positive findings.
