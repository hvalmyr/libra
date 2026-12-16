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

## RC10 release acceptance

Evidence from RC9 (3fb5a016db553637314091d6d625302423c2edf1, Actions run 49602787577): source regression and official release-bundle passed, including two isolated installations, actual rendered canvas and selectable PDF text, page persistence, cross-installation import, SQLite integrity and unchanged books. Desktop-bundle failed before GUI interaction because Tk had not mapped the window. RC10 starts Openbox under Xvfb, waits for mapping within the existing bounded timeout, reads actual Tk text variables, and retains confirmation and window checks. RC1–RC9 archives remain compatible.

### Stable publication gates (all mandatory)

- [x] All three jobs succeeded on RC10 (49603199162); re-run on the final candidate after security fixes.
- [ ] On a physical supported Linux desktop, verify installation wizard and file picker dialogs, window chrome/grouping/geometry, Yomitan selection, update of an existing installation, and recovery from a user-data archive. Use disposable data or a verified backup.
- [ ] Independently review installer/update/restore authorization, locking, rollback and power-loss behavior; resolve blocking findings. Same-process rollback is not a crash recovery guarantee.
- [ ] Review complete repository history, including non-main refs, author metadata, paths, secrets and personal material. Automated history scan is a heuristic, not clearance. The repository is already public; if credentials are found, rotate them before considering history remediation.
- [ ] Owner explicitly chooses a project license, approves third-party notices and distribution rights. See `docs/third-party.md`.
- [ ] Produce a trusted final archive with external SHA-256, verify extraction, install and update of the final version; do not publish personal state or test artifacts.
- [ ] Owner approves the exact stable commit, tag and release publication. No public visibility change is authorized by this candidate.

Manual checklist: run `library --doctor`, open the menu shortcut, open a real PDF and select words with Yomitan, create a note and bookmark, close and reopen, export an archive to a new path, verify an independent restoration with a copy of the books, check `library --status` and `library --stop`. Do not test removal or destructive restoration against the only copy of user data.

## RC10 acceptance result

All three RC10 jobs passed. Stable remains on HOLD: see `docs/rc10-acceptance-audit.md` for concrete safety findings and remaining acceptance gates. `tools/audit_history.py` provides a read-only heuristic history scan across fetched refs; it does not print matched secrets or constitute complete clearance.

## RC11 UI foundation

Shared interface tokens are loaded in both catalog and reader without a new runtime dependency. Paper theme secondary text is darker; controls have consistent focus colors, and the reading stage has a visible keyboard focus contour. Search preserves the selected catalog view. Navigation buttons remain stable across renders; themed date grids use one sequential tab stop, and reader tabs support arrows, Home/End and Delete. Dialogs have accessible names. Browser regression assertions cover these changes. Backup compatibility extends through RC10. This is the first UI/UX implementation slice, not a WCAG conformance claim; physical desktop and assistive-technology tests are still required. All stable publication gates apply to the exact candidate.

## RC12 keyboard and panel accessibility

RC11 passed source/browser, real release-bundle and virtual desktop jobs (Actions run 49606758178). RC12 adds explicit focus entry/return for reader panels, including the shared toolbar across frames; F2 opens annotation actions for an existing selection, with arrow and Home/End navigation. Escape respects open native dialogs. Catalog table exposes row/column semantics without changing its layout. Browser assertions cover the new behavior; prior backup compatibility extends through RC11. This does not certify screen-reader operation, keyboard text selection in all PDF documents, or WCAG conformance. All stable publication gates apply to the exact candidate.

## RC13 information architecture

RC12 passed all three CI jobs (49607562971). RC13 groups folders, collections and indexed text discovery inside Library; the four main sections are Home, Library, Notebook and Learning. Ctrl+K and a visible search trigger open a non-destructive local search dialog for material metadata, notebook entries and indexed text. Requests are generation-guarded; results are capped and index scope is disclosed. Favorites can be combined with status, and home lists have progressive disclosure. Tests cover navigation, scope, result retrieval and preservation of the current view. Prior backup compatibility extends through RC12. Physical desktop, assistive-technology and stable release gates remain outstanding.

## RC14 reader workflow

RC13 passed all three CI jobs (49608350868). RC14 separates visual preferences from study and PDF tools, adds a responsive overflow for the single-row reader toolbar, and makes split panes resizable via pointer or keyboard (25–75%, double click resets). Session storage restores open books and split proportions on reload of the same window, using saved reading positions; a newly opened direct link takes priority. Browser assertions cover the narrow header, split controls and reload. Prior backup compatibility extends through RC13. Actual desktop and assistive-technology acceptance remain outstanding; closing the browser or opening a new window does not guarantee tab restoration.

## RC15 crash recovery candidate

Based on RC14, retaining intervening UI changes. Added a private durable rollback journal with synced snapshots, file hashes, fixed destinations, startup/maintenance/database-client fencing, standalone recovery helper and idempotent rollback. Update migrates a staged database before replacing the live database. Direct live refresh acquires launch.lock; staged refresh remains separate. Stop uses pidfd instead of numeric PID signals. First migration from older entry points must be offline; those old entry points do not know the new marker. No claim of physical power-loss testing, crash-safe initial installation/retirement, or independent acceptance. Stable remains on HOLD until exact candidate CI and independent review, physical desktop and licensing gates are satisfied.

## RC16 library and notebook

RC14 passed all three CI jobs (49610046549). This candidate builds on RC15 without replacing recovery changes. RC16 reduces catalog cards to favorite, status and details; opening uses the card or title and folder navigation remains in details. Format, collection and tag filters combine with status and favorites. The global notebook supports book filtering, 50-entry progressive display, selection and explicit export scope (filtered by default, selected or all). Annotation text/color/type editing uses an existing-record compare-and-update operation that preserves anchors and links and rejects stale or deleted entries. The reader editor shares this operation for existing annotations. Deletion undo, bulk metadata editing, full-scale dataset benchmarks and physical desktop/accessibility acceptance remain outstanding. Prior backup compatibility extends through RC15. RC15 recovery acceptance gates remain in force.

## RC17 contextual reading and overdue work

RC16 passed all three CI jobs (49611141697). RC17 retains the subsequent recovery hardening commit. Reading plans can be started from book details, with a preselected material and saved position; when no plan exists the new-plan dialog is prefilled. EPUB/FB2 use actual parsed chapter counts and one task per section with user-entered minutes, using existing zero-based chapter locations; PDF uses page ranges and reading speed. Both use shared budget, rest weeks, deadline and all-or-nothing preview. Overdue one-time entries can open the date editor prefilled with today, or enter smart planning with the overdue option selected; recurring series are not moved automatically. No new persisted task fields. Browser and scheduler regression assertions added; physical desktop/accessibility, per-section duration estimation, course overview and full cross-window reading entry remain outstanding. Prior backup compatibility extends through RC16.

## RC18 course overview

RC17 passed 109 Python tests and the release/virtual desktop jobs, but its browser test timed out expecting a second task for an already-planned chapter (49611918677). RC18 tests both the overlap rejection and a non-overlapping preview; duplicate protection is unchanged. Course cards now open a dedicated library overview derived from the indexed folder contents, existing progress and plans. Files are grouped by their actual parent path, lesson task creation uses the existing editor, linked tasks expose their completion state, and the next unfinished one-time task can open its material. Course manual progress is not silently derived from task counts. The course notebook shows existing notes and links to their source, with an explicit 100-record display cap; editing remains in the global/per-book notebook. The last course is restored when returning to the library. Existing folder navigation remains available. No persisted task schema changes. Browser assertions cover the course route, lesson linkage and return from the reader. Prior backup compatibility extends through RC17. Exact-candidate CI and physical desktop/accessibility acceptance are still required.

## RC19 reader-to-planner and persistent reading session

RC18 passed 109 Python tests and the release/virtual desktop jobs, but its browser test timed out waiting for an outdated two-source index count after adding a course ebook fixture (49612836495). RC19 updates the expected count to three and uses distinct fixture text. The reader tools can open contextual reading planning for tracked books, after the strict existing save/exit barrier for all open panes; the catalog route accepts the local query and validates the selected material. Course deep links use the same catalog route. The home page offers explicit restoration of the last reading session, including split proportions and active tab, from browser-local storage; same-window reload behavior is retained. Ordinary direct book links continue to take precedence. Saved paths are resolved through the existing catalog or the validated reader-state endpoint, missing files are skipped, and closing all tabs clears the session. Browser assertions cover restoration after clearing session storage, and the reader-to-planner handoff. Session state is local to the same browser profile and application origin, not part of portable user archives; the last writing workspace wins if several windows are open. Planning from untracked course files is not enabled. Prior backup compatibility extends through RC18. Exact-candidate CI and physical desktop/accessibility acceptance remain required.

## RC20 reversible annotation deletion and course regression

RC19 passed 109 Python tests and the release/virtual desktop jobs, but the browser scenario timed out at course discovery (49615647175). The course fixture is in a collapsed category; the revised test searches within courses before following its link. RC20 stages reader annotation deletion for 12 seconds, with a focused Cancel action and an explicit Delete now alternative. Cancellation leaves the original database row, anchor and links untouched; only final commit calls the existing transactional deletion endpoint, with a compare-and-delete check for concurrent annotation edits. Pending deletion blocks normal reader exit; abrupt shutdown before commit leaves the record intact. This is a pre-commit undo window, not a recycle bin or restoration after permanent deletion. Bookmark deletion is unchanged. Tests cover cancellation, stale deletion rejection and atomic removal of links. No new database tables or archive fields; backup compatibility extends through RC19. Bulk metadata editing and exact-candidate browser, desktop and accessibility acceptance remain outstanding.

## RC21 catalog selection and state

RC20 passed all three CI jobs (49620893768). RC21 adds explicit selection of up to 200 catalog materials, including selection of filtered results and a preview of the selected titles and paths. Bulk metadata operations set only explicitly enabled author, year, publisher and language fields, and add (not replace) tags and collections. The server validates all selected items, checks expected scalar values, and applies the entire batch in one transaction. Other metadata, covers, progress, notes and source files are preserved. The last catalog search, filters, sort, folder and scroll position are restored on reload/return from reading using browser-local storage; changing sections still resets search/filters. Selection itself is not persisted. Browser and transactional regression assertions added; physical desktop and accessibility acceptance remain outstanding. Prior backup compatibility extends through RC20.

## RC22 bounded catalog rendering

RC21 passed all three CI jobs (49621862797). RC22 paginates filtered catalog results at 100 materials in table, shelf and tree views. Tree groups/counts describe the current page; the pager and catalog count describe the entire result set. Search, filters and bulk selection still span all matching materials; a page-specific selection action is available when more than 100 match, respecting the existing 200-item batch limit. Page number survives reload and view switches, and resets when query/filter/sort changes. The table exposes total row count and absolute row indexes. Filter options are not recreated if unchanged; normalization is performed once per record per query, and bulk selection reuses the already sorted result. A synthetic 2,000-record Chromium test checks bounded DOM, paging, cross-page selection and whole-catalog search. This is not a storage/index throughput benchmark or proof of wall-clock speedup. Raw filesystem browsing, course content and global notebook have separate rendering paths; their full-scale performance remains to be measured. No schema changes; backup compatibility extends through RC21.

## RC23 contrast and keyboard focus

At preparation time RC22 smoke (including 2,000 synthetic catalog records) and release-bundle succeeded; desktop-bundle was still installing test dependencies (49624228656). RC23 centralizes accent and green tokens for all four themes, fixes paper selected-surface accent/green contrast (4.03/3.14 to 5.28/4.85), strengthens keyboard focus outlines without layout shifts, makes selected states distinguishable without color alone, and honors forced colors and reduced motion. Compact select triggers expose the current value in their accessible description; today's date exposes aria-current. Chromium assertions measure computed opaque foreground/background tokens in catalog, PDF, ebook and workspace documents (80 + 60 + 60 + 60 pairs), test forced-colors focus and reduced motion. These are targeted checks rather than full WCAG certification. Theme switching in the palette matrix changes document attributes temporarily without saving user preferences. The roadmap now distinguishes implemented work from outstanding acceptance evidence. Prior backup compatibility extends through RC22. Exact-candidate CI, real desktop, Orca and complete zoom/reflow review remain outstanding.

## RC24 follow-up UX review

RC23 passed all three CI jobs (49625335729). RC24 restores the last submitted indexed search after reader return/reload within the same browser session; draft edits clear stale results and invalidate earlier requests. Collections render at most 100 cards per page. At 420px and below, the shared reader header moves all book-specific tools into the existing overflow. The picker discloses its result cap. Browser tests cover search return/draft restoration, 320px header bounds, and collection paging with synthetic catalog records. Exact in-unit text highlighting, actual desktop/screen-reader review, and remaining release acceptance are not complete. Prior backup compatibility extends through RC23.

## RC25 transient search hit navigation

RC24 passed all three CI jobs (49626159141). RC25 links indexed search and reader search to the first matched range within the target page or section, without modifying the publication DOM or saving an annotation. The query travels in a local URL fragment; persistent tab state excludes it. Matching is bounded (250,000 characters, 25,000 text nodes), with whitespace/case normalization and honest page/section fallback when no rendered match is available. Tests cover FB2 indexed search, multi-node range mapping, and PDF workspace fragment forwarding using the existing fixture text layer. Actual PDF extraction, all Unicode normalization cases and highlights after layout changes are not comprehensively verified. Prior backup compatibility extends through RC24. Exact-candidate CI and release acceptance remain outstanding.

## RC26 empty-library guidance and dialog reflow

RC25 passed all three CI jobs (49627106581). RC26 provides actionable empty-library guidance on the dashboard and catalog, and resets search/filters from a no-result state. Existing file layout and command-line refresh are unchanged. Static catalog dialogs receive narrow-viewport reflow improvements. The browser suite adds 320×568 CSS-pixel bounds checks for search, settings, material details, plan, task and date picker, and a real second server with an empty library, isolated config and database. Dashboard active/planned membership uses a Set. Exact-candidate CI is required; effective-viewport emulation is not actual browser zoom, a native setup walkthrough or screen-reader acceptance. Prior backup compatibility extends through RC25. Release and security gates remain in force.

## RC27 stabilization and upright wordmark

RC26 passed all three CI jobs (49627785626): 109 Python tests (108 passed, one optional dependency skip), Chromium including empty-library and reflow scenarios, six separate MCP tests including real stdio, official PDF.js release bundle and virtual desktop. RC27 explicitly fixes wordmark slant to normal/roman in the catalog, PDF/ebook readers, shared workspace and Tk installer. Computed CSS and actual Tk font-slant assertions guard the approved wordmark. Prior backup compatibility extends through RC26. No feature additions or schema changes. [Final acceptance checklist](rc27-acceptance.md) records remaining physical desktop, assistive-technology, independent security, history, licensing and publication gates. Stable remains on HOLD; exact RC27 CI is required.

## RC28 maintenance safety review

RC27 passed all three CI jobs (49628845662). A maintainer-side review of the pinned RC27 source confirms implementation of the earlier recovery, lock and pidfd changes, and identifies gaps in SQLite sidecar validation, archive directory durability and implicit server termination by deployment. RC28 prevalidates database/sidecar paths before recovery writes, refuses unexpected sidecars in the journal snapshot, makes standalone backup snapshots using the shared synced SQLite backup path, syncs the export destination directory, and refuses live deployment rather than stopping the server. Close windows, save, run library --stop, then update. New isolated regression tests check refusal before config replacement, archive directory sync, and survival of a running server after refused deployment. Prior backup compatibility extends through RC27. See [RC27 maintenance review](rc27-security-review.md) for scope and remaining blockers. No independent sign-off, physical power-loss verification, crash-safe initial installation/retirement, licensing or release approval. Stable remains on HOLD; exact RC28 CI is required.

## RC29 recoverable installation and retirement

RC28 passed CI (49629784682). RC29 stages clean installation on each destination filesystem, syncs file and directory contents, then publishes an external lifecycle move journal before the first active rename. Supported entry points refuse access while the journal is present. Fixed, sibling-only move destinations are derived from original XDG settings and verified against recorded identity and installed source receipts; occupied/missing/changed paths cause refusal before replay writes. Recovery from a trusted source uses `python3 app/recovery.py --recover --yes` and completes the recorded move sequence, even if the launcher is absent. Retirement/reactivation retain SQLite, configuration, backups and source books. Existing update/restore rollback is unchanged. Before journal publication, a crash may leave private orphan staging directories, but no active installation; retry is supported. Tests inject SIGKILL after all four installation and six retirement/reactivation rename boundaries, refuse source corruption and destination collisions, and check retry before publication. These tests are not physical power-loss certification; exact candidate CI and independent review remain required. Previous backup compatibility extends through RC28. Stable stays on HOLD.

## RC30 independent-review corrections

RC29 CI 49632091246 passed (114/115 Python tests, one optional dependency skip; six separate MCP tests; all three jobs). The independent RC29 review returned REJECT with HIGH-01, MEDIUM-01/02 and LOW-01; green CI did not establish safety. RC30 binds rollback journals to canonical locations and directory identity, refuses unbound legacy pending journals, binds the complete staged install tree to a digest and rejects unexpected SQLite sidecars, validates the archived shortcut against supported generated bytes both before journaling and during replay, and publishes new shortcuts using a synced temporary file and an exclusive atomic hard link. Added targeted regression tests for wrong HOME/XDG with another installation, absent source file protection, legacy refusal, valid-but-altered SQLite/config and PDF.js payloads, unexpected/missing assets, modified retired shortcut and SIGKILL around shortcut publication. Backup compatibility extends through RC29. Format-1 pending journals require verified manual recovery, not an automatic format upgrade. Stable remains on HOLD pending exact RC30 CI and a repeat independent HIGH-review.

## RC31 targeted final-review corrections

RC30 exact CI (49639210163) passed all three jobs. The independent RC30 review confirmed elimination of the earlier dangerous RC29 counterexamples, but returned REJECT on MEDIUM-03 (physical XDG directory overlap) and LOW-01R (directory fsync not retried on an already published shortcut). RC31 shares a canonical disjoint-path preflight between clean installation, the lifecycle move planner (publication and replay), and rollback path validation. It compares resolved paths and existing ancestor device/inode identities, refusing equality or nesting before publishing a journal. PDF.js source and library-root checks account for path aliases as well. Desktop shortcut success now requires syncing the target and directory even when the desired entry already exists; unknown entries remain untouched. Regression tests cover symlink ancestors, `..`, nested destinations, a valid shared-parent layout, direct move-planner refusal, repeated fsync failure after publication, and successful retry without replacing the shortcut. No journal format change; existing backup compatibility extends through RC30. Stable remains on HOLD pending exact RC31 CI and independent repeat review. Physical power loss and arbitrary concurrent filesystem/mount changes are not certified by these tests.

## RC32 bind-mount topology and directory durability

RC31 exact CI (49644475641) passed. The independent RC31 review left MEDIUM-03R (static Linux bind-mount nesting) and LOW-02 (retry of parent directory fsync after mkdir). RC32 extends the existing disjoint-path preflight using /proc/self/mountinfo, the visible mount ID from /proc/self/fdinfo, matching device numbers and filesystem-relative root coordinates for existing ancestors and missing descendants. It retains normalized path and inode checks, refuses moving a visible mountpoint or tree containing one, and refuses unreadable, inconsistent, incomplete or changing topology before journal publication. The same guard is used in installation, move planning/replay, rollback and protected Books/Courses checks. Existing-directory retries now sync each parent entry from the resolved root downward, without replacing existing directories or changing their modes. Tests include synthetic nested bind topology and failure cases, a real private mount-namespace integration test (explicitly skipped when unavailable), and repeat fsync failure at intermediate and final mkdir boundaries. The journal schema and binding digests remain format 2, unchanged; user-data archive compatibility extends through RC31. Automatic recovery remains fail-closed for unsafe locations and unbound legacy journals. The trust boundary remains a static supported Linux filesystem namespace; concurrent hostile mount changes, arbitrary filesystem aliases outside kernel mount evidence and physical power loss are not certified. Stable remains HOLD pending exact-candidate CI and repeat independent review.


## RC33 — Privacy & Release Hardening

RC32 independent security acceptance is scoped to RC32. RC33 removes installation-specific disk paths and records the required mountpoint on install/relocation, retaining it during same-root restore. Legacy configurations infer visible mounts and fail closed for conventional unmounted volume paths. The Git audit enumerates all historical commit root trees with NUL-delimited paths independently of object deduplication; every main push and manual dispatch runs the audit with credential/sensitive-filename failure checks. Counts of personal paths and non-noreply author metadata still require owner review; green CI is not privacy clearance. The prior 61 personal-path candidate objects and 234 non-noreply author commits are unresolved historical findings, not proof of leaked credentials. RC1–RC32 data archives remain supported. Stable remains HOLD pending exact-candidate CI, independent review, history clearance, desktop acceptance and owner-approved licensing/publication. No history rewriting or licensing decision is authorized by this change.


## RC34 — close PRIV-02R

RC33 independent review rejected two real bind-mount counterexamples: missing conventional child volume under a mounted parent, and a foreign overmount of the root below a valid configured mount. RC34 validates the root's descriptor mount ID against the expected mountpoint in one consistent mountinfo snapshot, checks visible ancestry and rejects ambiguous legacy conventional paths or incorrectly recorded RC33 parent/null settings. Null requires the root filesystem. Missing roots may use only an existing ancestor with consistent mount evidence. Restore revalidates after locking and before journal publication. Adds deterministic counterexamples and a mandatory CI step executing real nested bind mounts in an isolated Linux namespace (no skip allowed). RC1–RC33 archives remain compatible; format-2 journal schema, prior recovery protections and the history audit remain unchanged. No claim of persistent filesystem identity or concurrent hostile mount protection. Stable remains HOLD until exact candidate CI, independent HIGH-review, privacy/history clearance, physical acceptance, licensing and publication approval.


## RC35 — Linux Mount Compatibility (MOUNT-01)

Physical acceptance of RC34 found that valid nsfs roots such as net:[4026532936] caused Invalid mountinfo path on Docker hosts. RC35 parses namespace roots as opaque records only for filesystem type nsfs, retains the mount ID, device and validated absolute mountpoint, and refuses non-spatial records in or above checked trees or returned by a descriptor. Ordinary path grammar, physical projection and mount snapshot consistency are unchanged. Tests cover unrelated namespace mounts, malformed/non-nsfs identifiers, mountpoint grammar, overlap/descriptor refusal, and actual namespace-file bind mounts in an isolated Linux namespace. CI requires the real tests without skip. RC1–RC34 archives remain compatible; format-2 journals and history audit are unchanged. Stable remains HOLD pending full CI, independent HIGH-review, renewed physical acceptance, historical privacy clearance and licensing/publication approval.

## RC35 follow-up — MIT licensing

The owner selected MIT for Libra. The project license and third-party inventory are included in offline bundles and covered by manifest verification; missing or changed notices are rejected before installation. PDF.js retains its own Apache-2.0 license. This is not a Stable release approval, repository visibility change or historical privacy clearance. The feature freeze and all remaining physical acceptance and publication gates remain in force.

## RC36 — Release Hardening

Addresses the RC35 readiness audit: Linux HTTP peer socket ownership (same UID), deterministic CSS transition sampling, explicit RC-to-stable archive policy, original historical export regressions, expanded acceptance kit and linear-time identity grouping. Stable remains HOLD pending exact CI, independent review, physical acceptance, accessibility and final publication approval. Same-UID processes and privileged users remain trusted; see README and security model. Original archive tests sample RC1, RC15, RC27 and RC35, not all historical releases or arbitrary personal databases.

## RC37 — Security & Acceptance

Bind TCP peer evidence to the live accepted socket inode and TCP state, including a fresh accepted-entry check after peer lookup. Add real tuple-reuse and nonprivileged server regressions. Native established IPv4 is the supported transport; mapped IPv6 and half-close fail closed. Extend explicit archive policy through RC37 and preserve schema/integrity gates. Stable remains HOLD pending review and physical acceptance.

RC37 physical acceptance kit includes the detailed desktop checklist, verified vendor ZIP, exact source receipt, immutable-member checksums, and explicit source retrieval and legacy reconstruction instructions. P03/P07 are mandatory; missing source or prerequisites are BLOCKED, never PASS. The synthetic 5.4.1 installation reconstruction does not claim to be an original 5.4.1 installer, which did not exist.
