# ELIA QUANT 1.4.5 — Workspace History Separation

**Release candidate:** 1.4.5  
**Android version code:** 34  
**Record date:** 2026-12-18  
**Reference baseline:** ELIA QUANT 1.4.4, retained unchanged as the prior approved baseline.

## Purpose

Fix the Workspace history flow so that all twelve research-card slots (EURUSD, GBPUSD, USDJPY × SCALP, SWING, MULTI_DAY, FUTURE_TURNING_POINT) are recorded in the isolated Workspace ledger, each has an explicit review state, and the live Workspace dashboard only shows cards within the three-minute freshness window.

## Behavior

- Added a dedicated **تاریخچه WORKSPACE** navigation tab and page.
- The history endpoint returns fresh and archived Workspace Agent records, not only already-archived rows.
- Every recorded card has a review state:
  - Candidates with valid entry, stop and target levels remain pending until valid closed-candle review updates the result.
  - Observation-only/reversal research cards without valid trade levels are marked OBSERVATION_ONLY and never receive fabricated TP/SL outcomes.
- The live cards endpoint filters by each card's own creation/source timestamp; stale cards remain in history.
- Review state is preserved across subsequent Worker snapshots.
- Performance summaries include only explicitly approved/eligible items.
- ELIA QUANT core signal generation and production service are not rewritten or enabled for automatic execution.

## Source and deployment

- Repository: `yahea365/forex-signal-app-`
- Android release branch: `release/elia-quant-1.4.3-workspace-history-20261218`
- APK build source commit: `6ac413029d0ff96854a18a1a8f4b376b99a000af`
- Backend branch: `work/eu-gu-strengths-from-usdjpy-baseline`
- Backend API implementation commit: `2fa11a3779332f71d07399780c467e380a025448`
- Backend staging deployment: `b57c46c3-9914-40a4-88f5-52520f658e8b` (SUCCESS)
- Railway verifier: `070c8950-0fdb-418f-9b7a-4bbaeebad2b1` (VERIFIED)

## Android APK

- Artifact: `17205911681`
- Workflow run: `50250935582`
- File: `ELIA_QUANT_1.4.5_online.apk`
- SHA-256: `c73939108ec1831aa058685543b26d4aac6085cbfb990e63a797afa5e0ed81c0`
- APK build and online-backend audit: passed.
- APK asset inspection: version 1.4.5, dedicated Workspace history tab, history API path and staging HTTPS API origin confirmed.
- Android 14 emulator installation: still running in workflow run `50250935582`; do not describe it as passed until the workflow reports success.

## Tests

- Backend/API test suite including the new Workspace history tests: **325 passed**, 7 warnings (workflow run `50251239731`).
- Release branch regression suite: **322 passed**, 7 warnings (workflow run `50251485002`).
- Mobile JavaScript syntax and mobile UI contract audit: passed in APK build and release CI.
- Android 14 emulator installation: still running; pending final workflow result.

## Preservation rules

1. Keep the 1.4.4 reference-baseline record unchanged.
2. Treat 1.4.5 as an additive successor, not a replacement of the 1.4.4 source baseline.
3. Preserve the separation between Workspace research history and core ELIA QUANT signals.
4. Keep production/main service untouched unless the user explicitly authorizes a production release.
5. For future changes, use the exact APK SHA-256 above to identify this binary; do not infer binary identity from the version label alone.
