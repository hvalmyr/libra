# Libra 6.0.0 — final release notes (pending publication)

Not a published release. Final supported platforms and package details depend on acceptance.

Libra is a local Linux reading and study workspace: keep books and courses in your own folders, read PDF and EPUB/FB2, organize metadata, save notes and reading progress, plan study sessions and transfer your user data between installations.

## Highlights

- Standalone local installation with graphical setup and a desktop app-mode window.
- Search, collections, catalog metadata, course overview and contextual planning.
- Reading sessions, split workspace, annotations, bookmarks and notebook.
- Local backup, export/import and recoverable maintenance operations.
- Linux mount topology checks, including Docker-style unrelated namespace mounts.
- MIT license for Libra's own code; bundled PDF.js and other components retain their own licenses.

## Getting started

Use only the final approved archive with its independently obtained SHA-256. Extract it, run install.sh or the graphical setup, and choose a library folder. The archive includes PDF.js; system Python, Tk, a supported browser and desktop utilities are prerequisites. See README.md for detailed installation and update commands.

Close Libra and local clients before updating. Keep an independent backup of user data and source books. If a durable recovery journal exists, use the trusted recovery procedure in the README; do not delete the journal manually.

## Known boundaries

Linux-first; browser app-mode rather than a native bundled browser. Portable data archives do not include source books. The owner waived the additional disposable-VM acceptance round and Orca validation on 2026-12-16; these are not passed tests. Manual CachyOS/Niri functional checks were reported successful for exercised scenarios, with Ctrl+F opening browser search rather than in-book search and a request to improve annotation/context menus. Yomitan, remaining unexercised desktop scenarios and full accessibility conformance are not certified. Final exact-version CI, review, history/privacy disposition, package and distribution approval remain release gates. Screenshots must be captured from a disposable fixture library, without personal material. No external publication is authorized by this draft.
