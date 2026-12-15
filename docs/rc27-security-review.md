# Libra RC27 — maintenance security review

Reviewed immutable source commit `52a1f290444a4d4babad80b190576bf7db658728`. Decision: **HOLD stable release**. Maintainer-side source review, not independent security sign-off or physical fault-injection certification. No owner installation or private data accessed. RC27 CI [49628845662](https://github.com/hvalmyr/libra/actions/runs/49628845662) passed all three jobs. The findings below describe RC27; the targeted RC28 corrections require their own CI and review.

## Scope and trust boundary

Reviewed recovery.py, lifecycle.py, deploy.py, launcher.py, server connection/launch and request authorization paths, setup and maintenance dialogs, release/archive validation and existing crash-recovery tests. The application is localhost-only and runs as the current user. The checkout, executable package, filesystem under that user's control and self-created archives must be trusted. Checksums are integrity checks, not signatures. A malicious process with the same OS identity is outside this trust boundary. This is not a full audit of document parsers, browser extensions, third-party runtimes or repository history.

## Follow-up to RC10

- HIGH-01: durable intent/rollback journal now precedes live deployment and restore mutations. Snapshots are checked, writes synced, recovery replayable, and normal supported startup/database access fenced while pending. Existing subprocess tests cover SIGKILL before/after config replacement, code replacement, receipt replacement and interrupted rollback. **Implementation confirmed, independent closure pending.** First upgrade from pre-RC15 must be offline; older launchers cannot recognize the new journal. Physical power loss and initial installation/retirement remain unverified.
- MEDIUM-01: direct live refresh acquires launch.lock and database clients take shared data.lock; maintenance takes exclusive data and serve locks. Staged database paths are deliberately separate. Existing tests exercise refusal with held launch/data locks. **Implementation confirmed for supported current entry points.**
- MEDIUM-02: stop uses pidfd, process identity is checked before signaling, and no forced kill fallback exists. Existing test verifies refusal without signaling an unrelated process. **Implementation confirmed; supported Linux pidfd required.**

## New findings in RC27

| ID | Severity | Evidence and consequence | RC28 proposed correction |
| --- | --- | --- | --- |
| M01 | Medium | recovery.py validated() checks the DB destination but not all SQLite sidecars before rollback(). The restore mapping writes config first; copy_db() can then refuse a symlink sidecar, leaving a partially replayed rollback with marker still present. Snapshot sidecars are not covered by the manifest. | Prevalidate live SQLite paths, reject unexpected journal snapshot sidecars, apply regular-file checks at supported DB access and copy boundaries. Regression: rejected recovery leaves config and sentinel untouched, marker retained; retry succeeds after removing unsafe sidecar. |
| M02 | Medium | lifecycle.py export_archive() fsyncs temporary ZIP and publishes by hard link but does not fsync the destination directory. A successful export acknowledgement is not proof its name survives power loss. | Use shared standalone synced SQLite snapshot path, fsync destination directory after publishing; test sync ordering. Failure must not be reported as success. |
| M03 | Medium | deploy.py automatically terminates the owned server during deployment; it cannot tell whether browser changes remain unsaved. Documentation asks user to close tabs but code does not enforce offline server state. | Refuse live deployment without signaling; explicit user shutdown required. Test real fixture server remains alive and receipt unchanged after refusal. |

Severity is scoped to local data durability and operational safety; no remote exploit or privilege escalation is claimed.

## Outstanding release blockers / limitations

1. Initial install and retirement/reactivation use exception rollback but have no durable multi-directory journal. A process kill can leave occupied or partially renamed application paths; books should remain untouched but recovery may require manual intervention. Do not claim crash-safe installation/uninstallation. Define and test recovery across every rename/create boundary before sign-off, or explicitly defer these operations with an approved support policy.
2. Legacy first migration and non-cooperating older clients: current fencing cannot guarantee old binaries observe the pending marker. Enforce/document offline migration and test the actual supported prior release on disposable data.
3. Recovery checksums rely on trusted local manifest/helper. No authenticated distribution, external digest verification or complete history clearance is supplied by this review. Import only trusted self-created archives; archive schema/integrity checks are not complete semantic validation of untrusted data.
4. Actual power-loss/filesystem behavior, physical desktop and Orca/Yomitan acceptance, update of an actual 5.4.1 installation, complete history/privacy audit, licensing and owner-approved stable SHA/tag remain outstanding.
5. The RC28 regression tests are targeted and do not establish independent review acceptance. No claim is made that every concurrency interleaving or document format is safe.

No stable tag, public release, license selection or local installation change authorized. See release-6.md and rc27-acceptance.md.

## RC29 follow-up (implementation only)

The initial installation/retirement limitation is addressed by an external durable move journal and staged publication, with forward replay after the intent is committed. It is not a retrospective change to the RC27 findings. See release-6.md and README for the recovery contract and remaining limitations. Exact RC29 CI, independent review and physical acceptance remain outstanding.

## RC30 follow-up

Independent review of RC29 returned REJECT, including cross-installation rollback (HIGH-01), incomplete staged payload validation (MEDIUM-01), archived shortcut substitution (MEDIUM-02) and non-atomic shortcut creation (LOW-01). RC30 implements corrections; see release-6.md and the RC30 review request. Do not infer acceptance from implementation or CI alone.

## RC31 follow-up

Independent RC30 review: HIGH-01 and MEDIUM-01/02 corrected; LOW-01 partially corrected. RC30 was rejected on MEDIUM-03 (overlapping physical installation destinations) and LOW-01R (retry durability). RC31 implements targeted canonical and physical-ancestor overlap validation and repeat shortcut synchronization. Verification of the exact candidate and independent acceptance remain required.

## RC32 follow-up

Independent RC31 review left MEDIUM-03R (proper-descendant static bind mount) and LOW-02 (parent-directory fsync retry). RC32 implements a fail-closed Linux mountinfo/fdinfo-based extension to the existing disjoint-path guard and retries parent syncs even for directories already created by a failed operation. Format-2 journal encoding and location-binding digests are unchanged. Exact RC32 CI and independent repeat review remain required.
