# System / case / run boundary

StorypoleDoc is split into four layers so a method release cannot quietly learn
from a case it is supposed to evaluate.

```text
/Users/sannikov/Desktop/
├── SuperVault/03PROJECTS/StorypoleDoc/       frozen system and publication method
│   ├── code/                                 deterministic runtime and tests
│   ├── templates/                            domain-empty case and packet templates
│   └── SYSTEM_RELEASE.json                   exact release file hashes
└── Supervault2/
    ├── Shared/Projects/StorypoleDoc_Cases/   active, Syncthing-shared case library
    │   ├── CASE_LIBRARY.html                 human library entrypoint
    │   └── <case-id>/
    │       ├── OPEN_CASE.html                stable operator entrypoint
    │       ├── protocol/                     registered questions, isolation, holdouts
    │       ├── research/agent_packets/       untrusted isolated proposals
    │       ├── research/promotion_receipts/  reviewed append-only transitions
    │       ├── data/                         canonical inputs
    │       ├── artifacts/                    case-local source snapshots
    │       ├── outputs/                      rebuildable projections
    │       └── runs/                         hash-sealed milestone packages
    └── Archive/StorypoleDoc/                 prior UI QA, caches and non-operational material
```

Only `Supervault2/Shared/` is part of the M3 ↔ M1 Syncthing surface. Do not put
active cases into `Supervault2/Local/` (runtime-only) or reconnect the whole
`Supervault2` tree to Syncthing. `STORYPOLEDOC_CASES_ROOT` and
`STORYPOLEDOC_ARCHIVE_ROOT` are explicit portability overrides.

## Authority

- `code/`, templates, method docs and `SYSTEM_RELEASE.json` define a release.
- `case.json`, `protocol/*.json`, `data/*.json`, promoted artifacts and receipts
  define a case input state.
- `outputs/` are derived and disposable.
- `OPEN_CASE.html` and `CASE_HOME.md` are rebuildable case-root entrypoints;
  they contain no new canonical claims.
- `runs/` are append-only by policy and tamper-evident, not physically
  immutable. Copy-mode evidence can make a run self-contained; hash-only mode
  preserves integrity evidence when redistribution is forbidden.
- Agent packets are proposals. Only a reviewed promotion receipt links them to
  canonical data.

## Change control

Never edit the engine after seeing a final holdout and call the old comparison
unchanged. Any runtime, template, protocol, rubric, or agent-contract change
requires a new release hash. All cases in the comparison must then be rerun on
that same release, or reported as non-comparable exploratory runs.
