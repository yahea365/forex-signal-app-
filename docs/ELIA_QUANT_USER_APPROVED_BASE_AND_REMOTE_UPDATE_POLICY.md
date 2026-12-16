# ELIA QUANT — User-Approved Base and Remote Update Policy

**Recorded:** 2026-12-16  
**Status:** Governance baseline approved by the user; exact binary identity must be verified before an immutable APK tag is created.  
**Repository:** `yahea365/forex-signal-app-`

## 1. User decision

The ELIA QUANT build the user has just accepted in the current work session is the sole operational starting point for future ELIA QUANT corrections. Future work must continue from that accepted application state, not from an arbitrary newer version, an older historical branch, or a parallel rewrite.

The user's acceptance is the authority for choosing the operational base. It does **not** by itself prove a particular APK filename, versionCode, commit, artifact ID, or SHA-256. Those identifiers must be read from the exact delivered/installed APK and its originating CI run before creating a permanent binary tag. Never guess or substitute these values.

## 2. Preserve the accepted base

- Treat the accepted build as a protected reference; do not overwrite or delete its source branch, commit, APK artifact, or checksum record.
- Create all future changes on a clearly named task branch derived from the verified base.
- Keep changes small, additive, isolated, reviewable, and reversible.
- Do not refactor or replace working ELIA QUANT core modules as collateral work.
- Preserve existing user data and app identity: package `app.elia.quant`, signing identity, persistent storage, and server-side records.
- Do not merge or deploy to production merely because CI passes. Require regression checks, staging verification, Android installation/launch verification where native code changes, and explicit user approval.
- Keep a known-good rollback build and record its SHA-256.
- No cleanup may delete the protected base or its build artifact.

## 3. Current repository context (not a claim that PR #148 is already the approved binary)

The repository operating map at commit `a4794e48af9fce81a48879b92558d6c5bd5ea3b0` identifies PR #148 and its branch `fix/integrated-safety-yas-yk65-20261216` as the current combined candidate, pending tests and Android 14 installation/launch validation. It also identifies `baseline/elia-quant-1.4.1-approved-20261213` as an older protected rollback baseline.

Neither fact is sufficient to identify the exact build the user has just accepted. Do not silently substitute either one for the user-approved current build. First reconcile the delivered APK with its CI run, source commit, PR/branch, versionName, versionCode, package ID, signing certificate, and SHA-256.

## 4. Remote-first update target

The development target is to make routine corrections possible without asking the user to uninstall/reinstall the app. Classify each change before implementation:

### A. Remote updates — no APK replacement expected
- Server/API behavior and data corrections.
- WebView-hosted page content, UI bundles, chart rendering logic, and research dashboards, where the installed app already loads these from a controlled remote origin.
- Feature flags and non-secret configuration delivered through a versioned remote configuration endpoint.

These updates must be compatible with the minimum supported native app version. Keep the last known-good web bundle/config cached so a failed deployment can be rolled back.

### B. Native Android updates — APK update may still be required
- Android manifest, permissions, native Kotlin/Java code, WebView container capabilities, local libraries, signing, or app-level update mechanism.
- Changes that require new native capabilities cannot be delivered by changing server files alone.

Where feasible, implement a secure in-app update path. If distributed through Google Play, evaluate Play in-app updates. For direct APK distribution, any updater must verify a signed update manifest and APK, package ID, signing-certificate continuity, versionCode monotonicity, download integrity, and release channel. Android's installation confirmation/security rules must be respected; do not promise silent installation or bypass the operating system.

## 5. Required safety design for remote delivery

Any remote update mechanism must include:
1. HTTPS-only delivery.
2. A signed, versioned manifest and integrity hashes.
3. Compatibility checks (minimum native version and schema/API compatibility).
4. Staged rollout or a staging channel before production.
5. Health checks and client-side validation before activation.
6. Last-known-good cache and one-step server-side rollback.
7. A kill switch for a defective remote bundle/config.
8. No arbitrary downloaded executable code, no unsigned scripts, and no remote changes to trading permissions or risk limits without explicit authorization.
9. No loss or reset of local app data during an update.
10. Audit records: release ID, source commit, artifact hash, rollout time, compatibility range, and rollback result.

## 6. Required release record for every change

Record all of the following in the PR/release notes:
- Protected base commit and branch.
- Task branch and PR number.
- Source commit SHA.
- CI workflow/run and test results.
- APK filename, versionName, versionCode, package ID, signing-certificate fingerprint, artifact ID, and SHA-256 (for native releases).
- Server deployment ID and release ID (for remote-only releases).
- Android version/device validation result when applicable.
- User approval and rollback reference.

## 7. Immediate next action

Before modifying application code, identify the exact APK/build accepted by the user in this session and bind it to its source commit and CI artifact. Then create a protected immutable tag or reference record for that exact base. Until this identity check is complete, this document records the user's base decision but does not falsely label an unverified commit or APK as the binary base.

## 8. Scope and production safety

This commit is documentation-only. It does not change application runtime behavior, APK contents, Railway services, production deployment, or any open PR. The user-approved base must be protected independently of the older 1.4.1 rollback baseline and of unvalidated integration candidates.
