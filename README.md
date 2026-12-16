# Либра.

Local-first personal library and study workspace for Linux. **6.0.0 — final release preparation; publication not yet approved.** Your books stay in your folders; the application keeps its index, notes and progress locally in SQLite.

## Install

Requirements: Linux with working exact INET_DIAG, SO_COOKIE, TCP_INFO, readable /proc/sys/kernel/overflowuid and /proc/self/mountinfo (experimental INET_DIAG candidate; compatibility limited to tested environments), Python 3.12 (CI baseline; other versions are not yet certified), Chromium-family browser and xdg-utils. Python Tk is required for graphical setup and maintenance. Poppler and Tesseract are optional reading/OCR tools. Quick scheduling of a PDF reading session requires Poppler `pdfinfo` to verify the actual page count; without it scheduling fails safely, while normal reading remains available. No system package or browser is installed automatically.

Use a trusted offline bundle, independently verify its SHA-256 before extraction, then run:

    ./install.sh

Or from the extracted bundle: `python3 setup_gui.py`. Terminal alternative:

    python3 deploy.py --install --library-root ~/Library --pdfjs-dir vendor/pdfjs

From a trusted Git checkout, supply the unpacked official generic PDF.js distribution instead of vendor/pdfjs. The setup wizard creates missing Books/ and Courses/ directories without modifying existing source books. Choose a stable mounted library outside application/state directories. Do not use root for normal installation. A clean install refuses occupied destinations.

Launch with `~/.local/bin/library` (add ~/.local/bin to PATH). Use `library --desktop` to create the managed desktop entry, `library --browser` for the default browser, `library --refresh` to reindex, `library --status` to check the local service, and `library --stop` to stop it. Before starting the HTTP server, Libra tests the actual ownership proof on a temporary same-user loopback connection. Run `library --check-inet-diag` to test an installed copy without opening the library or reading its database (from a source checkout: `python3 app/server.py check-inet-diag`). Exit 78 means the proof could not be established; the diagnostic reports a stage and, if available, an OS errno. Unsupported kernels, sandbox policies and network namespace configurations are not automatically supported. Do not run as root or bypass the guard; no procfs fallback is available. A passing check is point-in-time evidence, not a guarantee of future request success. Closing the window does not stop the server. App mode uses the existing Chromium profile; grouping and extension integration depend on the browser and desktop.

## Read and study

The four main areas are Home, Library, Notebook and Learning. PDF/EPUB/FB2 readers include progress, bookmarks, annotations, navigation and split reading. Other indexed file types use the desktop MIME handler. Search, collections, metadata editing, course overview and plans use the local catalog. Local outline/OCR tools are optional; the AI outline action uses Codex only after per-run consent and sends selected rendered PDF pages. It is not a local-only operation.

## Backups and moving a library

Settings → Data and backups opens native dialogs. Close all windows and local MCP clients before restore, import, relocation or updating. Keep an independent backup of source books as well as SQLite user data.

    library --backup ~/libra-backup.libra.zip
    library --export ~/libra-transfer.libra.zip
    library --stop
    library --restore ~/libra-backup.libra.zip --yes
    library --import ~/libra-transfer.libra.zip --library-root ~/Library --yes
    library --relocate /path/to/library

Portable archives are private, unencrypted, contain SQLite plus a manifest, and do not contain source books, PDF.js, configuration or browser storage. Restore/import replaces rather than merges data. Version 6.0.0 accepts its own archive format and known RC1–RC37 versions only with a valid matching schema. Original historical exporter regression coverage targets representative versions RC1/15/27/35/37; this is not a guarantee about every possible historical database. Copy books separately, preserving relative paths. Signature-bound data is rebound only after verified content match; stale, ambiguous or folder-only identities may not transfer. Relocation assumes source files are already at the new location. Automatic pre-restore backups are retained.

## Updating and recovery

Close windows and MCP clients, save work, and run `library --stop`. From the official clean main checkout, use `library --update` (fast-forward only), or:

    git pull --ff-only
    python3 deploy.py

For an offline installation, extract a trusted new bundle and run its deploy.py without --install. Upgrades refuse unexpected installed code, active services and unsafe paths. Historical 4.3.1/4.3.2 adoption requires a recognized baseline; back up first.

If an operation is interrupted, keep the original HOME/XDG and mount layout. Do not remove pending journals or overwrite staging paths. For an update/restore rollback use `library --recover --yes`. If the launcher is unavailable, or installation/retirement/reactivation was interrupted, use `python3 app/recovery.py --recover --yes` from trusted current source/bundle with the original environment. The lifecycle move journal finishes the recorded operation; the rollback journal restores previous code/data. Format-1 unbound journals are refused: preserve files and arrange verified manual recovery. If a journal or recorded member is corrupt/missing, automatic recovery refuses. See docs/release-6.md for historical recovery changes.

To retire an installation without deleting data, stop it then use `library --uninstall --yes`. It moves managed code/launcher/shortcut to retired siblings and retains data/config. Reactivate from the retired lifecycle.py with `--reactivate --yes`; use the original XDG path. Never remove the only copy of user data.

## Security and privacy

Linux single-user boundary: the local HTTP server verifies a live IPv4 accepted socket's inode and TCP peer UID, in addition to Host/Origin and CSRF controls. Only established native IPv4 connections to 127.0.0.1 are supported; IPv4-mapped IPv6 and half-closed sockets are refused. Same-UID processes and privileged users remain trusted. No public/network sharing or reverse proxy is supported. See [security model](docs/security.md). Do not commit books, database, config, backups, audit reports or private screenshots. Git history retains previously accepted historical metadata. See [third-party notices](docs/third-party.md) and [MIT LICENSE](LICENSE).

## Building and testing (source checkout)

    python3 -m unittest discover -s tests -v
    node tests/test_ebook_browser.mjs
    python3 tools/build_bundle.py --pdfjs-dir /path/to/verified/pdfjs --output ../libra-linux.tar.gz

The builder creates a deterministic local archive for identical inputs and compatible tooling; SHA-256 is not a signature. CI verifies a pinned official PDF.js ZIP, the archive, clean installs, transfer, historical exporters, real mount regressions and virtual desktop tests. Use `tools/prepare_physical_acceptance.py --help` for a disposable kit; preparation requires Poppler. See [release history and gates](docs/release-6.md) and [physical acceptance](docs/rc35-release-acceptance.md) in the source checkout. See the release gate for the owner-recorded waiver of additional disposable-VM and Orca checks; unverified scenarios remain explicitly unverified. No Stable tag or distribution is authorized by this preparation branch.

Historical feature and operation details are retained in the Git history and [release notes](docs/release-6.md).
