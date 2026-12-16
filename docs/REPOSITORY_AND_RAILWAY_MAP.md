# ELIA QUANT repository and deployment map

Last reviewed: 2026-12-16 (UTC)

This document is the operational index for the repository. It is documentation only; it does not change application runtime behavior.

## 1. Non-negotiable safety rules

- Never force-push, delete, or rename a branch that is a head or base of an open pull request.
- Never delete the approved baseline `baseline/elia-quant-1.4.1-approved-20261213` (commit `67b91aea473d9eb6bbaa48dd5ce7eb2d3f90641b`).
- Never change the Railway production service as part of ordinary cleanup.
- Never delete Railway volumes or the separate ELIA 98 service as part of repository cleanup.
- Never delete workflow artifacts until the corresponding APK has been validated and the user has confirmed they no longer need older installers.
- Preserve PR history and commits. Prefer closing duplicate PRs only after their changes have been compared and any unique commits are retained.
- Do not put YAS or YK65 research code into ELIA QUANT signal/order execution paths. YAS and YK65 remain research-only/read-only unless separately validated and explicitly approved.

## 2. Source-of-truth branches

| Role | Branch / project | Notes |
|---|---|---|
| GitHub default | `main` | Repository default only; not the Railway ELIA QUANT production source. |
| Approved rollback baseline | `baseline/elia-quant-1.4.1-approved-20261213` | Immutable reference; preserve. |
| Railway ELIA QUANT production source | `elia-quant-1.3.2-full-motors-reversal` | Railway service `elia-quant`; do not switch during cleanup. |
| Railway ELIA QUANT staging source | `yk65-wave-wavelet-elia143-20261216` | Railway service `elia-quant-1-3-7-staging`; latest observed deployment SUCCESS on 2026-12-16. |
| Current YAS/YK65 integration base | `feature/yk65-yas-signal-lab-20261216` | Integration base for current research UI work. |
| YAS/YK65 integration candidate | `integration/yk65-yas-dashboard-20261216` | Head of PR #146; preserve until dependent PRs are resolved. |
| YK65 chart/navigation candidate | `fix/yk65-elliott-zoom-yas-nav-20261216` | Head of PR #147; preserve until PR is resolved. |
| Integrated safety candidate | `fix/integrated-safety-yas-yk65-20261216` | Head of PR #148; includes signal stop geometry and card work. |

## 3. Active pull-request queue (review before any cleanup)

- **PR #148** — integrated signal safety + YAS/YK65. Keep as the current combined candidate; do not merge until tests and Android 14 install/launch validation pass.
- **PR #147** — YK65 Elliott-style chart zoom and YAS/YK65 navigation. Dependency in the current chart work.
- **PR #146** — YK65 chart and YAS dashboard integration. Integration base for #147 and #148's target chain.
- **PR #145** — USDJPY scalp safety gate. Compare against #148 before deciding whether it is redundant.
- **PR #143** — YAS P0 audit fixes. Keep until its unique changes are either merged or ported.
- **PRs #140–142** — YAS navigation and Qodo remediation. Compare patches and dependencies; do not delete branches while these are open.
- **PRs #137–138** — YAS/YK65 research and chart-history integration. Preserve their unique research work until the current integration chain is audited.
- **PRs #131–136** — earlier YK65 integration/audit candidates. Treat as historical research candidates, not as production branches.
- Other open PRs remain protected from branch deletion until their unique commits and dependencies are reviewed.

## 4. Railway inventory (observed, not modified)

### ELIA QUANT project
Railway project ID: `fe3a216b-096f-4c3e-aca4-784889543628` (workspace display name: `splendid-tranquility`).

- Production service: `elia-quant`; source branch `elia-quant-1.3.2-full-motors-reversal`; Dockerfile `Dockerfile.quant`; health path `/health`; data volume `elia-comparison-data` mounted at `/data` (500 MB).
- Staging service: `elia-quant-1-3-7-staging`; source branch `yk65-wave-wavelet-elia143-20261216`; Dockerfile `Dockerfile.quant`; health path `/health`; data volume `elia-quant-staging-data` mounted at `/data` (500 MB); latest observed deployment SUCCESS at 2026-12-16 10:27 UTC.
- No pending Railway environment changes were present at review time.

### Separate ELIA 98 project
Railway project ID: `de3909ae-77fe-4c39-b713-b5965373390f` (workspace display name: `passionate-serenity`).

- Service: `elia-98-api`; source repository `yahea365/forex-signal-app`, branch `main`; volume `elia-98-data` mounted at `/data` (500 MB).
- This service and its volume are separate from the ELIA QUANT Railway service. Do not remove them as part of ELIA QUANT cleanup without a separate explicit decision.

## 5. Branch classification policy

Use these categories when reviewing branches:

1. **KEEP / PROTECTED** — default branch, approved baseline, current Railway production source, current Railway staging source, and any branch that is the head or base of an open PR.
2. **ACTIVE WORK** — current integration branches and PR heads listed above.
3. **RESEARCH ARCHIVE** — experimental YK65, YAS, ELIA 98, predictive-engine and audit branches whose work is not approved for runtime.
4. **MERGED HISTORY** — branches whose PR is merged and whose commit is reachable from its base; may be deleted only after checking no open PR uses that branch as a head or base and no Railway service tracks it.
5. **CLOSED / SUPERSEDED** — branches whose PR is closed without merge; do not delete until unique commits are checked for cherry-picks or later replacements.

A branch is not safe to delete merely because its name contains an old version number or its PR is closed.

## 6. Artifact policy

GitHub Actions currently contains multiple APK artifacts for 1.4.4–1.4.8 and generic online/offline builds. Keep the latest validated online APK and at least one known-good prior installer. Delete duplicate/expired artifacts only after:
- checking the artifact's originating run and commit,
- confirming the APK was superseded,
- confirming the user has the required installer,
- retaining its SHA-256 and audit metadata where needed.

## 7. Required workflow for future changes

1. Start from the approved baseline or the explicitly named active integration branch; do not guess a base branch.
2. Create one clearly named branch per cohesive task.
3. Keep one canonical PR per integrated task; avoid parallel duplicate PRs.
4. Record the PR number, branch, base, commit SHA, CI result, APK version/code, artifact ID, SHA-256, and emulator result in the PR body.
5. Keep Railway production untouched. Validate changes on the dedicated staging service first.
6. Merge only after required tests, APK audit, Android 14 install/launch, and user approval.
7. After merge, close superseded PRs, then archive/delete only branches proven unused.

## 8. Cleanup status at last review

- No branch deletions performed.
- No pull requests closed or merged.
- No Railway services, volumes, domains, variables, or deployments changed.
- No GitHub Actions artifacts deleted.
- Documentation map added to reduce branch/base confusion and prevent unsafe cleanup.
