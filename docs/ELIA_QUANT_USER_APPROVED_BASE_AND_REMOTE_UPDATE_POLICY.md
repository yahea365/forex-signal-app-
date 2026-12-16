# ELIA QUANT — User-Approved Base and Remote Update Policy

**Recorded:** 2026-12-16  
**Status:** Source/build reference identified from the active YAS/YK65 work; exact physical-device APK match remains unverified.  
**Repository:** `yahea365/forex-signal-app-`

## 1. User decision

The user has designated the accepted ELIA QUANT application state in this work session as the sole starting point for future corrections. Future work must continue from this protected reference, not from an arbitrary newer version, an older historical branch, or a parallel rewrite.

## 2. Identified source and APK artifact

The closest verified build artifact corresponding to the active YAS/YK65 integration work is:

- Product: **ELIA QUANT**
- Version name: **1.4.6**
- Version code: **33**
- Android application ID: **app.elia.quant**
- Build variant: **onlineRelease**
- APK inside artifact ZIP: `app-online-release.apk`
- APK size: **2,025,333 bytes**
- APK SHA-256: **286925081cccda8c9144028916d0896dd61354c2db8f2830821f6819ceb2b98a**
- GitHub Actions artifact ID: **17042905369**
- Artifact name: `elia-quant-1.4.6-yk65-yas-online-apk`
- Artifact ZIP SHA-256 (not the APK hash): **541eee1308673db635426b688adb151f00dc17d428e95c1c92770e9200c6dcb9**
- Workflow run: **49889587267**, run number **52**, conclusion **success**
- Workflow: `.github/workflows/yk65-yas-android-apk.yml`
- Source branch: `integration/yk65-yas-dashboard-20261216`
- Source commit: `2fa1869ce3153b895b31251d219265226347a159`
- Related integration PR: [#146](https://github.com/yahea365/forex-signal-app-/pull/146)
- API origin embedded by this workflow: `https://elia-quant-1-3-7-staging-production.up.railway.app`

The artifact ZIP was downloaded and inspected. Its embedded APK SHA-256 matches the accompanying `.sha256` file. The workflow source explicitly sets application ID, version name, version code, and online API origin; the build run completed successfully.

**Important verification boundary:** this proves the identity of the recovered GitHub build artifact. It does not yet prove that the exact same APK bytes are installed on the user's physical phone. The workflow run's success is not a physical-device installation test. Until the installed package's version/signing identity or the phone's APK hash is matched, record this as the **identified working-session base candidate**, not as a physically verified installed binary.

## 3. Preserve the reference

- Preserve source commit `2fa1869ce3153b895b31251d219265226347a159`, source branch, APK artifact, and checksum record.
- Derive all future work branches from this source commit unless the user explicitly approves a different base.
- Keep changes small, additive, isolated, reviewable, and reversible.
- Do not refactor or replace working ELIA QUANT core modules as collateral work.
- Preserve app identity `app.elia.quant`, signing identity, persistent storage, and server-side records.
- Do not merge or deploy to production merely because CI passes.
- Require regression checks, staging verification, Android installation/launch verification where native code changes, and explicit user approval.
- Never delete or overwrite the protected artifact or its checksum.

## 4. Remote-first update target

Routine corrections should be delivered without asking the user to uninstall/reinstall whenever technically possible.

### A. Remote updates — no APK replacement expected
- Server/API behavior and data corrections.
- WebView-hosted page content, UI bundles, chart rendering logic, and research dashboards, where the installed app already loads these from a controlled remote origin.
- Feature flags and non-secret configuration delivered through a versioned remote configuration endpoint.

Keep the last known-good web bundle/config cached so a failed deployment can be rolled back.

### B. Native Android updates — APK update may still be required
- Android manifest, permissions, native Kotlin/Java code, WebView container capabilities, local libraries, signing, or app-level update mechanism.
- Changes that require new native capabilities cannot be delivered by changing server files alone.

For direct APK distribution, any in-app updater must verify a signed update manifest and APK, package ID, signing-certificate continuity, monotonically increasing versionCode, download integrity, and release channel. Android installation confirmation/security rules must be respected; do not promise silent installation or bypass the operating system.

## 5. Required safety design for remote delivery

1. HTTPS-only delivery.
2. Signed, versioned manifest and integrity hashes.
3. Compatibility checks (minimum native version and schema/API compatibility).
4. Staged rollout or staging channel before production.
5. Health checks and client-side validation before activation.
6. Last-known-good cache and server-side rollback.
7. Kill switch for a defective remote bundle/config.
8. No arbitrary downloaded executable code, unsigned scripts, or remote changes to trading permissions/risk limits without explicit authorization.
9. No loss or reset of local app data during updates.
10. Audit records: release ID, source commit, artifact hash, rollout time, compatibility range, and rollback result.

## 6. Required release record for every change

Record protected base commit/branch, task branch and PR, source commit, CI workflow/run and tests, APK filename/version/versionCode/package/signing fingerprint/artifact ID/APK SHA-256, server deployment ID/release ID for remote-only changes, Android device validation, user approval, and rollback reference.

## 7. Immediate operating rule

Use source commit `2fa1869ce3153b895b31251d219265226347a159` and artifact `17042905369` as the working-session base reference for further investigation and isolated corrections. Do not silently substitute PR #148 or another newer candidate. Before calling the binary physically verified, match the installed APK on the user's phone to the recovered artifact.

## 8. Scope and production safety

This document update is documentation-only. It does not change application runtime behavior, APK contents, Railway services, production deployment, or any open PR. The identified base candidate remains separate from the older 1.4.1 rollback baseline and from unvalidated candidates.
