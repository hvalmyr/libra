# Либра.

Local-first personal library for Linux. Python standard-library server, SQLite, browser interface, local PDF.js reader and learning planner.

## Existing installation

This repository starts at **4.3.2**. It supports adopting an already installed 4.3.2 or upgrading an unmodified 4.3.1. It is not a clean-install package. Existing PDF.js and the `library` launcher are prerequisites.

```sh
python3 deploy.py
library
```

Subsequent updates:

```sh
git pull --ff-only
python3 deploy.py
library
```

Close the app's old browser tabs before deployment. `deploy.py` checks the installed code, takes a consistent SQLite backup, stops only the existing Library server, and copies tracked application files into XDG_DATA_HOME (default `~/.local/share/library`). It does not update the existing launcher; `launcher.py` is its reference source. User data and PDF.js are never committed. The initial deployment of identical 4.3.2 code only records a local deployment receipt.

## Layout

- `app/`: application sources, including backend, indexer, interface and PDF reader.
- `launcher.py`: source of the existing Linux launcher.
- `deploy.py`: update an existing installation.
- `VERSION`: application release.
- `baseline-4.3.1.json`: known migration baseline.

Keep the database, personal catalog metadata, configuration, PDFs, courses, caches and backups outside Git. Existing XDG paths and port remain unchanged. Third-party icons retain notices in the source; PDF.js is not distributed in this repository. No project license has been selected yet.

## Verification

```sh
python3 -m unittest discover -s tests -v
```

The included checks are smoke tests, not a full browser/PDF.js suite. Real reader and Yomitan testing remains a separate integration task.
