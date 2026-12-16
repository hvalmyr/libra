# Libra 6.0 — release gate and physical acceptance

**Stable: HOLD.** MIT is the owner-selected project license; separate third-party rights, history review and explicit release approval remain necessary. Do not tag, publish a release or upload a candidate before clearance. Repository visibility is not release approval.

## Exact candidate

Record the final commit, tree, source checks run, history audit run and independent review scope. Previous RC35 security acceptance covers the original RC35 mount fix, not arbitrary later code. Every subsequent change needs appropriate review. Build only from a trusted exact commit, using the official PDF.js 5.4.149 archive verified against the pinned checksum in check.yml.

From a trusted checkout, using a separate output directory that does not exist:

```sh
candidate=$(git rev-parse HEAD)
python3 tools/prepare_candidate.py --commit "$candidate" --pdfjs-dir /path/to/verified/pdfjs --output-dir ../libra-candidate
(cd ../libra-candidate && sha256sum --check SHA256SUMS)
```

The output is a local candidate, not a release. SOURCE-COMMIT.json records commit, tree, version and archive digest. SHA256SUMS covers the archive and receipt; it is not a signature. Inspect the archive file set and notices before distributing; never include private state, reports, books, backups or Git metadata. The CI real bundle test builds from the exact checkout commit and exercises installation and transfer without publishing an artifact.

## History review

Run in a full trusted clone with all authorized refs. Keep the index outside the repository and never upload it. The scanner records only object IDs and finding categories, not matched strings or author addresses.

```sh
python3 tools/audit_history.py --check --review-index ../libra-private-review.json
```

Locally inspect each flagged object (git cat-file -t and git cat-file -p), classify synthetic/documentation examples versus genuine private data; review authors and committers and binary/oversize omissions. Do not paste raw values into tickets or public logs. Review all refs, inaccessible/unreachable objects and provider-side retained history separately. If real credentials are found, rotate them; owner approval is required for history rewriting or access changes. Public exposure cannot be undone by merely rewriting Git. A clean heuristic count is not clearance. Record only a redacted disposition and owner approval.

### Owner disposition (2026-12-16)

Scope: commit f8601718cdec05662c43b8c0fbfe010663617586; history audit 49683315117 and local review index with 1,770 objects and 265 commits. The owner accepted retaining the existing history and its recorded author/committer addresses and historical disk configuration. The 111 path candidates were classified as 106 historical disk configuration code objects and five synthetic test objects. No tested token/private-key patterns or sensitive historical filenames matched. Two distinct author/committer addresses were identified locally; raw values are intentionally not recorded here.

Disposition: accepted within the scan and reviewed-candidate scope. This is not a guarantee of absence of secrets or approval of arbitrary future history. Binary/oversize omissions, unreachable/inaccessible objects, provider retention and unrecognized patterns remain limitations. No history rewrite, access change or publication approved. New commits must not introduce new private material or identities without review.

## Physical acceptance (not CI)

Prepare a disposable kit using the exact checkout commit and the official PDF.js 5.4.149 ZIP. The tool verifies the pinned ZIP digest before extraction, builds the candidate, writes synthetic PDF, image-only PDF (OCR), EPUB with internal footnote and FB2 fixtures and an indexed course and an unfilled acceptance record, and performs no installation or launch. Preparation requires Poppler (pdftoppm and pdftotext). The output must be a new directory outside the repository. See the generated START-HERE.md. The CI additionally rebuilds the same archive with independently unpacked PDF.js and compares hashes. Reproducibility is scoped to the same content and compatible Python/zlib tooling, not a signature or proof of authenticity.

Use a disposable VM or separate Linux test account, copied books, separate HOME/XDG directories and verified backup. Record exact SHA, OS/kernel, desktop/compositor, browser, Tk, Orca and outcomes. Never modify real Docker mounts, production installation or the sole copy of user data.

| ID | Test | Required outcome |
|---|---|---|
| P01 | Verify external digest; extract; launch native setup on fresh Linux | Correct version, license notices, safe empty library setup |
| P02 | Repeat setup with existing unrelated Docker namespace mounts | Installation succeeds; no Docker or host mount changes |
| P03 | In a disposable private mount namespace run mandatory mount suite | Covered nsfs and bind conflicts refused before mutation/journal |
| P04 | Desktop launch, stop, restart, browser fallback | Correct icon/window, health, no unrelated process termination |
| P05 | Real PDF, EPUB/FB2, footnotes, OCR, course, search, notes, annotations, split reader | Correct navigation and persisted state; source files unchanged |
| P06 | Backup/export/import into second isolated install; cancel; restore | Data preserved, SQLite integrity passes, source hashes unchanged |
| P07 | Upgrade copied legacy install; recovery, retirement/reactivation | Verified journals, safe refusal, preserved data |
| P08 | Keyboard-only and Orca; 200%/400% zoom; all themes | Named controls, logical focus, no traps, no clipped essential actions |
| P09 | Fresh installation with documented prerequisites | Record supported versions and failures |
| P10 | Review exact candidate archive, README, MIT and vendor notices | No personal files; checksums verify; owner confirms distribution |

The kit includes rc27-acceptance.md, third-party.md, the verified official PDF.js ZIP, the immutable-member checksum list, and physical-source-procedure.md. Follow that procedure to obtain and verify the exact source checkout and pinned 5.4.1 source in a disposable VM; do not run source tests from a live installation. If source retrieval is unavailable, mark P03/P07 BLOCKED. The kit is not a self-contained offline source distribution. Record both P01–P10 and D01–D09. Virtual desktop and automated tests are evidence, not physical acceptance.

## Final publication gate

- [ ] Exact candidate source checks and history audit pass.
- [ ] Independent security review appropriate to final changes.
- [x] Owner accepts redacted history/privacy dispositions for the reviewed baseline (see scope above). Recheck new history for material changes.
- [ ] Physical acceptance and assistive-technology checks complete.
- [ ] Exact package and third-party notices verified.
- [ ] Final version/tag and publication explicitly approved.

If a gate fails, keep HOLD. Do not convert an RC to Stable simply by changing VERSION. Record final source SHA and archive digest after the final version change and rerun checks.

## 6.0.0 final preparation — owner decision (2026-12-16)

Integrated RC37 baseline: `10567c69088a787c9eb97ec142098d892a7623f1`, tree `8ad6abf2373b592d7fb980b7ede341cf5b1fead2`. Independent Revision 2 review ACCEPT on `3f4009c0840476d06e6196f0b9d6cfcb9b20b6f0` with identical tree, [PR #16 review](https://github.com/hvalmyr/libra/pull/16#issuecomment-7757347693). [Integrated source CI](https://github.com/hvalmyr/libra/actions/runs/49709059883) and [history audit](https://github.com/hvalmyr/libra/actions/runs/49709059890) passed. The owner confirmed local review and retention of candidate history before merge. The merge added one commit and no blobs or trees. New final preparation commits and identities require review.

The owner explicitly declined further disposable-VM testing after the guarded script refused on the host; the subsequent owner-approved preparation plan also records Orca as waived. Record these as WAIVED, not PASS; do not run privileged acceptance on the production host. Existing real mount/UID CI, historical synthetic migration, real PDF.js, cross-install transfer and virtual desktop evidence remain valid for the RC37 tree. The owner reported successful manual functional and integrity checks in CachyOS/Niri using separate HOME/XDG directories under the ordinary UID, not the required separate OS account. Full P01–P10/D01–D09 and Yomitan are not certified; individual unexercised rows remain pending or blocked. This is a risk acceptance for the waived checks only, not a WCAG or cross-platform certification.

Final preparation includes version labels, documentation and release regression coverage, plus security-sensitive hardening of the local TCP ownership proof. The independent final review of the preceding candidate ([MEDIUM-01 and LOW-01](https://github.com/hvalmyr/libra/pull/17#issuecomment-7759332782)) found that an accepted-socket duplicate could mask invalid peer evidence before a retry. The revised proof validates both endpoints in each read, treats identical duplicates only as a retry flag, rejects identity changes and requires two fresh unambiguous reads anchored to the original descriptor. This change requires repeat independent security review and exact-tree CI; implementation alone does not close the gate. Keep the final version off main until exact-head CI and appropriate independent delta review; verify history, archive digest, included notices, and obtain explicit approval of exact final commit/tag/distribution. No tag or release publication authorized yet. Defer feature/UX changes to 6.1.

## Revision 3 experiment — HOLD

Revision 2 remains frozen in PR #17. Revision 3 evaluates exact INET_DIAG ownership checks without request-time fallback, with retained procfs regressions, original descriptor cookie anchoring, four exact queries and strict reply validation. User-reported CachyOS experiments: 1,300/1,300 isolated connections and 2,400/2,400 real HTTP health requests using the prototype; 3/2,400 procfs refusals in the same comparison. These are exploratory results, not a release reliability estimate. An isolated alternate Linux environment returned ENOENT. Require exact-tree CI, real cross-UID and tuple reuse tests, kernel compatibility, independent review and repeat history/package gates before any promotion. No merge or distribution approved.


## INET_DIAG compatibility follow-up — HOLD

COMPAT-01: an additional isolated Linux environment returned ENOENT on exact diagnostic queries to live sockets; its root cause is not established. Add a mandatory pre-listen same-UID loopback proof and a standalone diagnostic command; a failing probe prevents HTTP startup with exit 78 and redacted diagnostic output. This provides explicit unsupported-environment behavior, not a fix for the underlying kernel/sandbox or certification of that environment. Require fresh exact-tree CI and independent review of the follow-up, and owner acceptance of the supported-environment scope before promotion. No authorization fallback, feature expansion, release publication or change to the frozen Revision 2 PR.
