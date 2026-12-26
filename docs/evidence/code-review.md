# Two-axis code review — zhangruiyi-felix-acps-connector-dingtalk

Fixed point: the initial commit (`HEAD`), so the reviewed change set is the whole tree. This pass ran after the TDD green state.
Method: two fresh-context reviewers, Standards axis and Spec axis, reviewed independently; findings were aggregated here without reranking across axes. Both reviewers verified the manifests load through `load_manifests(..., aic_salt="0x1234")`, `capabilities()` equals the manifest, the test counts, and the clean tree.

## Standards

- Hard violations: none.
- Cross-cutting (J13): `_NoRedirect`, the urllib request block, `_LOOPBACK_HOSTS` and the three exception classes are near-verbatim across the HTTP repos. Accepted trade-off: independent repos must be installable/versioned alone; the safety logic is small and covered by the same tests in each repo.
- Judgement call (J1, Data Clumps): `_validate_payload() -> tuple[str, str, str]` and `_configured_webhook() -> tuple[str, str]` pass bare tuples of related values; a small request/credential type would prevent positional mixups. Left as-is (no correctness impact).
- Real bugs: none. Signing matches the original DeerFlow implementation; redirect/timeout/2 MB/credential-in-env/error-message checks pass. Verified on CPython 3.12.15 and 3.13.17.
- Verdict: **PASS** (0 hard violations, 0).

## Spec

- Missing/partial requirements: none.
- Scope creep: none material (size caps, redirect refusal, defensive copy are safety hardening).
- Implemented wrong: none.
- Doc-accuracy findings fixed: loader command path (`../acps-refactored/src` did not exist from the repo; now a `<path-to-acps-refactored>` placeholder with the workspace layout noted); ticket 03 said HTTP 401 was tested when only 500/302 were (wording fixed).
- Verdict: **PASS**.

## Summary

Standards: 0 hard violations; 2 low real bugs across the five repos (hubspot, github `_limit`), both fixed with regression tests. Spec: 0 missing mandatory requirements; only documentation/verification-command accuracy findings, all fixed.
