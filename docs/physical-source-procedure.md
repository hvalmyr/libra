# Exact source and historical acceptance procedure (RC37+)

**Use a disposable Linux VM, not the normal workstation.** Use a normal unprivileged user for installation and historical migration. Only the isolated mount/UID regression processes use sudo. Never mount, unmount or stop real Docker or a production service. Keep the candidate package and fixtures immutable. A successful scripted scenario is additional evidence, not physical desktop acceptance.

## Verify and retrieve source

From the copied kit directory, obtain the expected candidate commit, tree and archive digest independently from the trusted review record. Check the candidate receipt against that record; checksums stored with files are corruption checks, not signatures.

```sh
sha256sum --check KIT-SHA256SUMS
(cd candidate && sha256sum --check SHA256SUMS)
```

The immutable-member list intentionally excludes the editable ACCEPTANCE-RESULT.json, itself and the final KIT-READY marker. Inspect the latter: it must say PREPARED_NOT_ACCEPTED.

The installation archive deliberately contains no Git repository or tests. Obtain a fresh full clone from the official repository in the disposable VM. Replace the two expected placeholders using the independent review record (not just the copied kit).

```sh
git clone --no-checkout https://github.com/hvalmyr/libra.git acceptance-source
cd acceptance-source
expected_commit=REPLACE_WITH_REVIEWED_COMMIT
expected_tree=REPLACE_WITH_REVIEWED_TREE
git checkout --detach "$expected_commit"
test "$(git rev-parse HEAD)" = "$expected_commit"
test "$(git rev-parse HEAD^{tree})" = "$expected_tree"
test -z "$(git status --porcelain)"
git cat-file -e b90eac193f9b3156e623f20c6f08e89a66e1c801^{commit}
```

Compare ACCEPTANCE-SOURCE.json to these independently obtained values. If the clone is inaccessible, an independently verified source copy with the exact tree and the pinned historical source can be supplied instead; do not use an arbitrary branch tip. If either source cannot be verified, P03/P07 are BLOCKED, not PASS.

## P03: actual mount tests

In the verified source checkout, inside the disposable VM:

```sh
sudo env LIBRA_REQUIRE_REAL_MOUNTS=1 "$(command -v python3)" -m unittest discover -s tests -p test_library_mount.py -v
sudo env LIBRA_REQUIRE_REAL_MOUNTS=1 "$(command -v python3)" -m unittest discover -s tests -p test_lifecycle.py -k test_real_static_bind_mount_private_namespace -v
sudo env LIBRA_REQUIRE_REAL_PEER_UID=1 "$(command -v python3)" -m unittest discover -s tests -p test_local_peer.py -v
```

Record no skips for mandatory real mount and peer scenarios. P02 (unrelated Docker namespace mounts) must separately be tested on a disposable VM with Docker namespace mounts present; do not modify those mounts.

## P07 / D08: historical upgrade and recovery

5.4.1 preceded the clean-install wizard. The reproducible synthetic installation is reconstructed from the pinned 5.4.1 code, not represented as a historically shipped installer. It creates a new private temporary HOME/XDG tree with synthetic PDF, original historical program files, an exact deployment receipt, and an isolated PDF.js copy with the historical stylesheet alias. The historical server creates its own SQLite schema and index. No real library is read or changed.

From the verified source checkout, substitute the absolute copied kit path:

```sh
python3 tests/legacy_upgrade_smoke.py --pdfjs-archive /absolute/path/to/kit/pdfjs-official.zip
python3 -m unittest discover -s tests -p test_crash_recovery.py -v
python3 -m unittest discover -s tests -p test_lifecycle.py -v
```

The first command verifies the pinned PDF.js ZIP, obtains original 5.4.1 code using git archive, reconstructs the isolated installation, seeds historical progress and page position, takes an independent SQLite backup and upgrades using the exact candidate source. It checks the resulting receipt, SQLite, source bytes and retained user data. It refuses to run as root. The temporary installation is removed at completion. Use a separate copied installation for manual recovery and retirement/reactivation according to rc27-acceptance.md; never simulate power loss on a live installation. Record manual outcomes independently. If a real historical installation is available, test a disposable verified copy as additional evidence, not the only copy.

## Physical UI

Complete every D01–D09 row of rc27-acceptance.md using copied fixture books and a normal desktop session. Orca and Yomitan cannot be marked PASS from the automated jobs. If unavailable, record BLOCKED. Complete P01–P10 in ACCEPTANCE-RESULT.json; retain only redacted logs/screenshots outside Git. Keep Stable HOLD until independent review and owner approval of the final exact package.
