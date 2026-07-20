# Agent start and functional contracts

This is the operational entrypoint for research agents. Human operators start
with [START_HERE.md](START_HERE.md).

## 1. Check before reading the corpus

Run `doctor`, `release-check`, and `session`. Read only:

- `case.json`;
- `protocol/experiment.json`;
- `SESSION.md`;
- the source locations explicitly assigned to your pass.

Record prior knowledge, accidental access, model/tool version, prompt/protocol
reference, and exclusions in the packet manifest. If the release hash differs
from the case pin, stop: the experiment is not comparable.

## 2. Create one isolated packet

```bash
./storypoledoc packet-init <case-id> \
  --packet-id <case>-<pass>-<operator> \
  --role <scope_corpus|extraction|verification|narrative|comparison> \
  --operator <stable-id>
```

You own only this packet. Do not repair canonical data while researching.
For `verification`, add the submitted extraction packet ID to
`independence.assigned_packet_ids`; unrestricted packet access is not permitted.

## 3. Role contracts

| Role | Reads | May submit | Must not do |
|---|---|---|---|
| `scope_corpus` | question, inclusion rules, candidate sources | source passports and snapshots | infer events or view holdouts |
| `extraction` | admitted source snapshots | sources, exact spans, entities, events, places, objects, relations | see other extraction or comparison results |
| `verification` | submitted extraction packet and source snapshots | corrected evidence links, claims, hypotheses, QA | reuse creator identity or manufacture agreement |
| `narrative` | promoted evidence/world model | interpretations, Story Space, scenes, screenplay, QA, rights ledger | convert interpretation into fact or invent quotation/sync |
| `comparison` | sealed pre-holdout run plus registered holdout | evaluation report in packet artifacts | promote results or tune the same frozen release |

Role labels are enforcement scopes, not personas. Multiple agents are useful
only when their information access and rubrics are genuinely different.

## 4. Submission and independent review

1. Set `manifest.json.status` to `submitted` and stop editing packet content.
2. Run `packet-hash`; give the hash and packet to a reviewer with a different
   stable identity.
3. Reviewer checks source fidelity, link alignment, ID scope, omissions, and
   holdout disclosure. They fill `review.json`, including preserved dissent.
4. Run `packet-status <packet> --case <case>`.
5. A promoter runs `promote`. The command rejects stale review hashes,
   self-review, role expansion, holdout leaks, path escapes, duplicates,
   singleton overwrites, and second promotion.

Do not resolve disagreement by silently editing one answer into consensus.
Adjudication must retain the original packets and record the decision rule.

## 5. Finish a pre-holdout pass

Run `validate`, `build`, representative `query/world/trace`, then:

```bash
./storypoledoc run <case> --reason "pre-holdout milestone" \
  --operator <stable-id> --execution-kind hybrid
```

Open holdout films/scripts only after `protocol/experiment.json` records that
run ID. If any system or rubric change follows, bump/freeze the release and
rerun all comparison cases; the opened holdout becomes validation material.

The canonical case root is
`/Users/sannikov/Desktop/Supervault2/Shared/Projects/StorypoleDoc_Cases/`.
Use `./storypoledoc storage` to verify it and `./storypoledoc open <case-id>`
to inspect the same world that the human film team sees.

## 6. Correct stopping behaviour

Return `abstain/gap` when the packet lacks an exact, eligible evidence span.
Log unresolved contradictions, archive survival bias, rights uncertainty, and
model contamination risk. Never equate source count, consensus, confidence,
centrality, or reproducibility with historical truth.
