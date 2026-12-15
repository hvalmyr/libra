# Libra 6.0 RC10 — release acceptance audit

Decision: **HOLD stable release**. Reviewed commit `ed99a8cc17cca925d75db28a8545f2531632b0b4`. This is a maintainer-side review, not independent security certification. No stable tag, release, license, visibility or user installation change authorized.

## Verified CI evidence

Actions run [49603199162](https://github.com/hvalmyr/libra/actions/runs/49603199162): all three jobs completed successfully.

- smoke: 102 Python tests, 101 passed and one skipped; Chromium integration passed; six additional MCP tests passed.
- release-bundle: verified official PDF.js 5.4.149 archive, two fresh isolated installs, actual canvas and selectable PDF text, page position persisted and restored, SQLite integrity and unchanged books.
- desktop-bundle: actual Tk install, backup and restore, mapped Chromium app-mode window under Xvfb/Openbox. File picker results and confirmations are test-controlled; not physical desktop certification.

## Open safety findings

### HIGH-01 — Interrupted restore/update lacks a durable transaction boundary

Locations: app/lifecycle.py replace_data (lines 298–327), deploy.py main replacement/rollback block.

Both operations create recovery material and handle Python exceptions, but restore writes SQLite before replacing config.json and deploy replaces multiple source files before recording the new receipt. SIGKILL, power loss or abrupt OS exit does not invoke the rollback handler. An interrupted restore may expose a database indexed against a different root; an interrupted deployment may expose mixed source versions. Normal launch does not check for a pending operation. Existing backups support manual recovery, but they are not a durable transaction or a tested recovery protocol.

Acceptance: a private durable intent/phase record written and synced before first mutation; startup and other mutating entry points fail closed while pending; idempotent recovery verifies known prior state, restores consistent code/config/database/receipt and clears the marker only after validation. Fault-injection tests at each boundary, including interruption during recovery. Document what happens when recovery files are missing or damaged; never silently overwrite books.

### MEDIUM-01 — Direct refresh is not fenced by the normal launch lock

Locations: launcher.py main (launch.lock), app/server.py main (refresh vs serve), deploy.py main, app/lifecycle.py maintenance.

The ordinary launcher serializes refresh and maintenance, but the directly invoked installed server.py refresh entry point does not acquire the launch lock. It can write the live index while update/restore holds that lock. The staged restore uses an internal refresh path which must remain isolated.

Acceptance: define supported refresh entry points, serialize all live refreshes with maintenance and deployment, avoid nested lock deadlocks; explicitly separate staging from live mutation. Add concurrent-process regression tests.

### MEDIUM-02 — Process identification and signaling are not atomic

Locations: app/lifecycle.py stop and deploy.py process matching/termination.

Both operations recheck process identity before SIGTERM but still use numeric PID signaling. A process could exit and its PID be reused between the last check and signal. This is a narrow local race, not a demonstrated exploit.

Acceptance: use a Linux pidfd when supported, validate identity after obtaining the handle, signal the handle, and fail safely where identity cannot be guaranteed. Regression tests for disappearing and changed processes. Do not terminate an unrelated service.

## Remaining release gates

- Address HIGH-01 and MEDIUM-01/02 and obtain an independent review of the resulting candidate.
- Run full CI on the exact candidate after fixes.
- Physical Linux desktop/Yomitan/manual picker and upgrade/recovery acceptance.
- Complete repository history/content and author metadata review across all refs; automated heuristic scanning is not clearance. API enumeration at review time: 18 branches, 83 commits reachable from main in the returned list; all 83 author emails were outside GitHub noreply domains. No personal email values are reproduced here. Tag enumeration via connector was unavailable.
- Owner chooses project license and approves third-party notices. Final archive must include approved project license and notices.
- Owner approves exact stable SHA, tag and publication.

No claim of complete safety, independent acceptance, or final licensing clearance is made.

## RC15–RC16 follow-up

Candidate implementation addresses the three findings with durable rollback journaling, fail-closed launcher/database access, nonblocking live-refresh fencing, and pidfd termination. Additional fault-injection tests cover changed code, the live database/configuration boundary, receipt replacement, interrupted rollback and corrupt journal/helper. Closure is subject to exact-commit CI and independent review. The first update from older code must be offline; those old entry points do not know the new marker. Physical power-loss behavior and initial installation/retirement crash recovery are not certified.
