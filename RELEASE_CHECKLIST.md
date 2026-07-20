# StorypoleDoc release checklist

## Freeze

- [ ] System directory contains no conducted cases or case screenshots.
- [ ] `storypoledoc storage` points active cases to
      `Supervault2/Shared/Projects/StorypoleDoc_Cases` and auxiliary QA to
      `Supervault2/Archive/StorypoleDoc`; the old main-vault case root is absent.
- [ ] Case and packet templates are domain-empty.
- [ ] `python3 -m unittest discover -s code/tests -v` passes.
- [ ] Negative tests cover path escape, stale/self review, holdout leak, ID
      collision, singleton overwrite, release drift, and run process metadata.
- [ ] `release-manifest` is the final write to a release-defined file.
- [ ] `release-check` and `doctor` pass after the manifest is written.
- [ ] `library`, `open <case> --print-only`, case-root `OPEN_CASE.html`, and the
      `CASE_LIBRARY.html` links resolve without a server-specific dependency.
- [ ] The operator cockpit is checked at desktop and mobile widths: all three
      role lenses, status separation, character details, navigation, drawers,
      keyboard focus, reduced motion and console errors.

## Case launch

- [ ] Case pins the same release ID/hash.
- [ ] Questions, corpus rules, contamination and holdout are registered before
      research.
- [ ] Agent identities, tools/models, prompts, access and exclusions are logged.
- [ ] Independent first passes are sealed before cross-agent access.
- [ ] Promotions have independent reviews and receipts.
- [ ] Pre-holdout run is sealed before film/script comparison.

## Publication

- [ ] Baseline and multi-pass conditions use the registered budgets and rubrics.
- [ ] All three cases use one unchanged release, or differences are disclosed.
- [ ] Error analysis includes abstentions, disagreements, null results, and
      human revision reasons.
- [ ] Factual, editorial, ethical/legal and rights decisions remain human-signed.
- [ ] Data/code availability and rights-based omissions are explicit.
- [ ] Claims match `MECHANISM-PASS`, `CONTENT-PASS`, `SCRIPT-READY`, and
      `METHOD-VALIDATED` definitions.
