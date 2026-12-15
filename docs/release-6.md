# Libra 6.0 release candidate

Target: Linux desktop, Chromium app-mode window (browser fallback), localhost only. Not a published stable release.

## Release gates

- [ ] Clean installation with a real official PDF.js generic distribution on a fresh Linux user account.
- [ ] First-run graphical and terminal wizard, existing and empty library root, desktop menu launch. (Headless install tests exist.)
- [ ] Upgrade a real 5.4.1 installation and verify all existing reading data.
- [ ] Verify backup/export and restore/import on a second machine with preserved book paths, changed inode and verified matching content hash.
- [ ] Verify relocation, missing books, file replacement, course identity limitations, restore failure and server-stop behavior.
- [ ] Full CI; real PDF.js, Chromium, OCR, annotations, workspace, study tools and Yomitan smoke test.
- [ ] Select project license with owner approval; review third-party notices and PDF.js distribution requirements.
- [ ] Validate supported Python/browser/distro versions and offline archive installer with real PDF.js and Tk. Local bundle builder exists; no bundled native executable or public distribution yet.
- [ ] Document browser-local settings, private archive storage, backup retention and recovery.
- [ ] Inspect repository history for personal paths, credentials, personal metadata and unpublished content before making it public.
- [ ] Owner approves public visibility, version tag, and release publication.

No public repository visibility, release tag, licensing or publication is changed by this RC.

## RC2 automated coverage

The bundle tests use synthetic PDF.js files and a synthetic license fixture. They check archive contents, checksums, executable installer, clean installation without Git, rejection of overwrite/missing license, and RC1 backup compatibility. They do not prove actual PDF rendering or Tk behavior on a desktop.

## RC3 data-management UI

Settings can launch fixed-action local desktop dialogs for backup/export, restore/import and relocation. Native file selection keeps filesystem paths out of HTTP mutation endpoints. Tests exercise authorized launch routing, invalid actions, confirmation gating, and actual lifecycle operations without a desktop. Real Tk interaction and window-manager behavior still need manual verification.

## RC4 desktop window

Plain `library` (including existing desktop entries) opens a Chromium-family app-mode window. `library --browser` preserves explicit regular-browser access. The regular browser profile is used; browser-local settings/extensions may differ if a different browser is selected. No browser engine is bundled, no new mandatory dependency is introduced and the existing server lifetime is unchanged. Backups from RC1–RC3 remain supported. Launcher tests verify command selection, explicit fallback, and process arguments using mocks. Verify actual window chrome, desktop launch/grouping, reader navigation, file dialogs, downloads, Yomitan and multiple launches on supported Linux desktops before release.

## RC5 desktop integration

Dedicated same-origin desktop entry path, vector icon, managed shortcut migration with custom-entry protection, Chromium grouping hint, browser fallback action, last top-level section persistence, server-only launch and read-only health status. Earlier RC archives remain compatible. Window geometry is delegated to Chromium; no cross-desktop single-window activation or automatic server shutdown is claimed. Verify shortcut migration, actual compositor grouping, window bounds, repeated launches and Yomitan manually. Automated CI tests use mocked launcher commands and headless lifecycle fixtures.

## RC6 diagnostics and reversible removal

Read-only installation diagnostics, dependency checks, offline reversible retirement of app/launcher/managed shortcut, confirmation and collision guards, data-preserving reactivation, prior RC backup compatibility. Corrected browser regression test for intentional last-section persistence. Automated checks still do not certify a real desktop or actual PDF.js package.

## RC7 audit and hardening

Bundle integrity verification at build and install, mandatory manifest for bundled PDF.js, shared allowlist, path and checksum checks; manifest is not a signature. Deployment now excludes direct server startup during replacement, rejects an occupied port, revalidates configuration and preserves deployment receipt on rollback. RC1–RC6 backups supported. CI covers synthetic bundle corruption and active maintenance lock refusal. Real desktop, real official PDF.js installation, independent review, complete repository history content audit and owner-approved licensing/publication remain release gates. Repository is already public; no visibility change or release tag is performed.

## RC8 official PDF.js bundle gate

Separate CI job with pinned official generic PDF.js 5.4.149 distribution and SHA-256 verification. Builds and installs the actual archive into two isolated user environments, exercises real Chromium/PDF.js rendering and text, reading-position persistence, server start/stop and cross-installation export/import. No fabricated PDF.js implementation or AI provider is used. Synthetic PDF document generated locally for the test. Actual CI outcome must be checked before release; desktop/Tk/Yomitan and separate physical machine checks remain outstanding. Prior RC1–RC7 archives remain supported.

## RC9 virtual desktop gate

RC8 official archive download and checksum succeeded, but build exposed the `viewer.css` vs `pdf_viewer.css` mismatch. RC9 accepts both distributions and preserves old installations. Separate Xvfb job covers real Tk widgets with controlled dialog return values, installed backup and restore, and actual Chromium app-mode launch. Real-bundle and source jobs remain mandatory. Actual job outcomes must be verified; physical desktop window grouping/geometry and Yomitan still require manual checks.
