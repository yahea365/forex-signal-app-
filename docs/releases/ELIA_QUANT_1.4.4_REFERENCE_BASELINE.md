# ELIA QUANT 1.4.4 — Reference Baseline

**Record date:** 2026-12-18  
**Product:** ELIA QUANT  
**Release:** 1.4.4 online Android APK  
**Status:** Build and APK audit passed; Android 14 emulator installation audit was still running when this record was created. Do not describe the emulator audit as passed until its workflow result is green.

## Canonical source
- Repository: `yahea365/forex-signal-app-`
- Release branch: `release/elia-quant-1.4.3-workspace-history-20261218`
- Release branch commit at APK build: `b75e66238b7cd55381a56e4bf5a39029e798844d`
- Base line: ELIA QUANT 1.4.3 mobile history/card-design baseline at `aa69dee05a1c25cca85d46f7f02b1663c77b0c00`
- CI workflow run: `50247529565`
- APK artifact: `17203658502` (`elia-quant-android-online-apk.zip`)

## Installable APK
- File: `ELIA_QUANT_1.4.4_online.apk`
- SHA-256: `a67e908aab8d2d9ba3d35661bf1b5ff2ea7a6b125bc09db55556f580638a890e`
- Runtime backend: `https://elia-quant-1-3-7-staging-production.up.railway.app`

## Included changes
- Additive Workspace Agent signal-history and performance pages/endpoints.
- Workspace signal history remains isolated from core ELIA QUANT signals.
- Signal cards retain the 1.4.3 visual baseline.
- History review and TP/SL outcome persistence is part of the Workspace module.
- Performance is exposed only for validated/approved research items.

## Verification recorded
- Release CI: 317 passed; mobile UI contract audit passed 14 checks.
- Staging backend suite: 1546 passed; 6 subtests passed.
- Online APK build and APK audit/checksum steps: passed.
- APK SHA-256 independently rechecked against the checksum file.
- Android 14 emulator install: **pending at record time**.

## Protected baseline rules
1. Treat this release and its source commit as the reference starting point for subsequent ELIA QUANT changes.
2. Future work must be additive, isolated, and reversible; do not rewrite or replace the ELIA QUANT core.
3. Do not merge this staging release into the production/main server without explicit authorization.
4. Keep Workspace/Elia98 research functionality isolated from core signal generation.
5. For future releases, compare against this record and preserve this APK checksum as the identity of this exact binary.

This record is a durable project reference, not a guarantee of permanent availability of external hosting or download links. Preserve the APK and this record in the project archive.
