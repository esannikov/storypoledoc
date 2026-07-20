---
type: agent_entrypoint
system: StorypoleDoc
engine: 3.4.0
---

# StorypoleDoc agent entrypoint

Read [AGENT_START.md](AGENT_START.md) completely before touching a case. The
system directory is frozen infrastructure; case work lives in the external
`/Users/sannikov/Desktop/Supervault2/Shared/Projects/StorypoleDoc_Cases/<case-id>/`
library. CLI commands accept either that absolute path or the short case ID.

## Hard boundaries

1. Do not edit `StorypoleDoc/data`, `templates/`, code, method documents, or
   `SYSTEM_RELEASE.json` during a case run.
2. Do not edit canonical case `data/*.json` directly. Create an isolated packet
   with `packet-init`; promotion is the only canonical write path.
3. Do not read other agents' packets before submitting an independent first
   pass. Declare accidental access in `manifest.json`.
4. Do not read named films, scripts, prior StorypoleDoc outputs, prompt banks,
   or generated treatments listed as holdouts until a pre-holdout run is sealed.
5. Never promote a `comparison` packet. Comparison is an evaluation layer, not
   historical evidence.
6. Preserve `fact`, `claim`, `interpretation`, `simulation`, and `production_note`
   as different types. Missing evidence means candidate/gap/abstain.
7. A hash proves version integrity, not truth. Agent review does not replace
   source, domain, editorial, legal/ethics, or rights review by people.

## Required startup

```bash
cd /Users/sannikov/Desktop/SuperVault/03PROJECTS/StorypoleDoc
./storypoledoc doctor
./storypoledoc release-check
./storypoledoc session <case-id>
```

Then follow the role-specific write scope in [AGENT_START.md](AGENT_START.md)
and the case's `protocol/experiment.json`.

Human operators enter through `<case>/OPEN_CASE.html` or
`./storypoledoc open <case-id>`; do not route them through raw JSON first.
