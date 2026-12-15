# Libra 6.0 — final acceptance (RC27)

Decision: **HOLD stable publication**. Feature freeze; fix regressions only. The release candidate is not a stable tag or public package approval.

## Verified baseline

RC26 commit `3db1a3a450bff605cea540e7b3fcf95fd586d606`, [Actions 49627785626](https://github.com/hvalmyr/libra/actions/runs/49627785626): all three jobs succeeded.

- Source suite: 109 tests, 108 passed, one optional MCP dependency skip. Separate six-test MCP run passed, including real stdio.
- Chromium: full browser scenarios, empty library with independent state/config, 2,000-record synthetic catalog, 320 CSS-pixel reflow, computed palette checks (260 pairs, minimum 4.85:1 catalog and 4.93:1 reader).
- Official PDF.js bundle: actual rendering and selectable text, isolated installation and cross-installation data transfer.
- Virtual desktop: real Tk widgets and Chromium app-mode under Xvfb/Openbox; native picker results and confirmations test-controlled.

RC27 adds upright wordmark regression coverage. Baseline evidence is not evidence that the new candidate has passed. Record the exact RC27 (or final successor) SHA and CI result before acceptance.

## Manual acceptance — disposable installation only

Record commit, distro/version, desktop/compositor, browser version, Python/Tk version, Orca version and outcome for each row. Use a separate Linux test user or VM, copied books and a verified independent backup. Do not overwrite or restore the only copy of user data. Never place private books, screenshots containing personal material, state, credentials or backups in Git.

| ID | Procedure | Required result | Status |
| --- | --- | --- | --- |
| D01 | Verify archive SHA-256 against a trusted expected digest; extract and use actual setup wizard with a new empty root | Upright wordmark, working native folder picker, clean install, correct Books/Courses and home guidance | Pending |
| D02 | Launch via desktop menu; run `library --doctor` and `library --status` | Correct version, one app-mode window per launch behavior, correct icon/grouping, healthy local service | Pending |
| D03 | Resize and maximize, reopen; test browser fallback `library --browser` | No inaccessible controls; documented window behavior, no second reader header | Pending |
| D04 | Read a real PDF and EPUB/FB2, use Yomitan selection, notes, bookmark, search, split panes and resume | Text remains selectable; correct source navigation; progress survives reopening | Pending |
| D05 | Keyboard-only navigation and Orca in catalog and reader | Names/roles/selected states announced; logical Tab order; focus returns after dialogs; no traps; F2 annotation actions operable | Pending |
| D06 | Browser zoom at 200% and 400%, four themes and OS contrast/reduced-motion | No essential action clipped or lost; scrollable dialogs, date picker and overflow; focus visible | Pending |
| D07 | Native backup/export, cancellation, restore/import using independent copied data and actual dialogs | Cancellation is non-destructive; restored progress/notes/links and source files verified; no partial change | Pending |
| D08 | Upgrade disposable 5.4.1 installation offline with verified backup; then exercise update/recovery on copies | Existing data preserved, version consistent, recovery fails closed; no unrelated process terminated | Pending |
| D09 | Clean shutdown via `library --stop`; inspect actual source-file hashes and database integrity on test copy | Unmodified books, consistent database, clean restart | Pending |

## Release safety gates

- [ ] Independent security review of current installer, deployment, recovery, locking, authorization, pidfd and restoration; address blocking findings. Earlier fixes are not independent acceptance.
- [ ] Review complete repository history and all refs, author metadata and private content. Heuristic scan alone is not clearance.
- [ ] Owner selects project license and approves third-party notices and distribution rights. See [third-party inventory](third-party.md).
- [ ] Exact final candidate passes all CI jobs; trusted final archive, external SHA-256 and independent verification.
- [ ] Physical desktop / Orca manual acceptance and documented supported platform versions.
- [ ] Owner approves exact stable SHA, tag and release publication.

No license, tag, repository visibility or installed user data changed as part of this stabilization package.

## RC29 additional manual acceptance

The new lifecycle move journal completes a recorded installation, retirement or reactivation rather than undoing it. On a disposable test installation, verify recovery from trusted RC29 source using the original HOME/XDG locations, preservation of books and SQLite/config on retirement/reactivation, refusal on occupied destinations and interruption before/after journal publication. Do not simulate physical power loss on the sole copy of user data. The automated SIGKILL suite is separate evidence; do not mark this row accepted from CI alone.

## RC30 acceptance gate

The independent RC29 review rejected release. Verify all four findings on the exact RC30 commit, including wrong HOME/XDG with two installations, changed staged PDF.js/config/SQLite, retired shortcut substitution, interrupted shortcut publication and refusal of old unbound pending journals. Keep stable HOLD until independent acceptance and the remaining physical desktop, historical migration, privacy/history and licensing gates are satisfied.

## RC31 acceptance gate

RC30 was rejected despite successful CI. Before acceptance, repeat the physical XDG alias/normalization and shortcut fsync-failure counterexamples against RC31, verify rejection before publication, and confirm valid disjoint layouts, recovery and custom shortcut protection still work. Do not waive remaining release gates.

## RC32 acceptance gate

Repeat MEDIUM-03R with actual static bind mounts of proper descendants, including missing targets, reversed operand order, disjoint positive controls, escaped mountpoints, and unavailable/inconsistent topology. Confirm refusal before journal publication. Repeat LOW-02 with injected fsync failure after intermediate and leaf mkdir, repeated failure, then successful retry preserving directory identity and permissions. Recheck all prior findings and format-2 recovery; do not waive remaining stable-release gates.
