# Либра.

Local-first personal library for Linux. Python standard-library server, SQLite, browser interface, local PDF.js reader and learning planner.

## Clean installation — 6.0.0-rc.10

Linux, Python 3, Chromium-compatible browser, xdg-utils, and a locally unpacked official generic PDF.js distribution. Libra does not download dependencies automatically.

    python3 deploy.py --install

The terminal setup wizard asks for the library root and PDF.js directory. A graphical alternative is `python3 setup_gui.py` (requires system Python Tk and a desktop session). It uses the same installation checks, lets users select folders, optionally creates a desktop shortcut, and opens Libra on completion. The root contains Books/ and Courses/; missing directories are created, existing materials are untouched. For a noninteractive install:

    python3 deploy.py --install --library-root ~/Library --pdfjs-dir /path/to/pdfjs
    ~/.local/bin/library
    library --desktop

Add ~/.local/bin to PATH if needed. The desktop entry and plain `library` launch the existing interface in a separate Chromium app-mode window (no address bar or browser tab strip). `library --browser` explicitly opens the default browser instead; `library --refresh --browser` refreshes the index before opening it. The launcher prefers a supported Chromium-family default browser and otherwise selects an installed supported Chromium executable. It uses the browser's regular profile, not a new isolated profile. If the selected browser differs from the previous one, browser-local preferences and extensions may differ; SQLite data stays unchanged. No browser is downloaded or sandbox protections disabled. Browser startup diagnostics are in `$XDG_STATE_HOME/library/desktop.log` (default `~/.local/state/library/desktop.log`). Closing the window does not stop the local server; `library --stop` is available. App mode is not a native binary or bundled browser. Real desktop behavior, window grouping and Yomitan still require verification. Clean install refuses occupied application/config/state/launcher paths. Existing installations must use the upgrade path below.

## Backup, export and relocation

Settings → Data and backups displays the library root and opens local system dialogs for backup, restore, export, import and relocation. These use the same validated lifecycle operations as the CLI. They require Python Tk and a desktop session. Backup/export writes to a user-selected new archive; existing files are not overwritten. For restore/import or relocation, close all Libra windows and browser tabs and explicitly confirm in the independent desktop dialog; it preflights the archive before stopping the server, performs offline maintenance and offers to reopen Libra. A failed operation is reported in the dialog. The browser does not submit arbitrary filesystem paths or shutdown requests. The older progress JSON controls remain separate. The desktop tool can also be started using library --data-dialog backup (or restore, export, import, relocate).

    library --backup ~/libra-backup.libra.zip
    library --export ~/libra-transfer.libra.zip

Both commands create the same portable, private, unencrypted archive: a consistent SQLite snapshot and a manifest with version, size and SHA-256. No book contents, PDF.js, tokens, configuration or browser localStorage are included. Keep book files separately, preserving relative paths. For indexed books, a content-hash match safely rebinds the previous indexed file signature after a copy to a new disk; preserving modification times remains useful for other data. Backups contain personal notes and should be kept securely. Export can run while the app is open; it includes committed data only.

Close all Libra windows and reader/browser tabs before destructive maintenance:

    library --stop
    library --restore ~/libra-backup.libra.zip --yes
    library --import ~/libra-transfer.libra.zip --library-root ~/Library --yes
    library --relocate /path/to/library
    library

Restore/import replaces all user data rather than merging; version must be supported and schema must match (RC3 accepts RC1 and RC2 archives). It validates the archive and reindexes a staged database against the selected root, creates an automatic pre-restore backup, and rolls back on reported errors. Only trusted, self-created archives should be imported; the checksum is not an authenticity signature. Existing books are never moved by Libra. Relocation assumes Books and Courses have already been copied or moved to the new root; signature-bound records are rebound only for identical indexed file hashes and exact previous indexed signatures. Folder-only file identities, stale file signatures and course directory identities may not transfer automatically. The pre-restore archive has a separate local config sidecar for recovery. A process or power interruption between database replacement and config write may require manually restoring this backup and its library root. Browser-local appearance settings and open tabs are not backed up. See docs/release-6.md for release gates.

## Offline release bundle

From the trusted source checkout, build a local Linux archive with an official unpacked PDF.js distribution and its license notice:

    python3 tools/build_bundle.py --pdfjs-dir /path/to/pdfjs --output ~/libra-linux.tar.gz

Unpack the archive and run `install.sh` (or `python3 setup_gui.py`). PDF.js is included, so the end user selects only the library location. Python, Tk for graphical setup, a browser and xdg-utils are system prerequisites; the bundle does not install system packages. The terminal fallback is `python3 deploy.py --install --library-root ~/Library --pdfjs-dir vendor/pdfjs`. On a file manager that permits executable scripts, install.sh can be opened directly. This is a local release archive, not a distro package or native binary; do not distribute until licensing is approved. No personal data or Git metadata is copied. The manifest contains hashes, not a digital signature. Bundle installations update manually with deploy.py from a trusted new extracted release; library --update requires a Git checkout. An existing installation can use the regular deploy path without replacing PDF.js.

## Existing installation

This repository supports adopting an already installed 4.3.2 or upgrading an unmodified 4.3.1. Existing PDF.js and the library launcher remain compatible.

```sh
python3 deploy.py
library
```

After the one-time deployment of 4.3.3, close all Libra windows and save changes, then update and open the application with:

```sh
library --stop
library --update
```

This requires a clean checkout of `main` and the official `hvalmyr/libra` origin. It fetches and fast-forwards only, then deploys. Close old Libra windows and browser tabs before updating. If deployment fails, the checkout stays updated and you can retry after resolving the reported issue. Manual `library --stop`, then `git pull --ff-only && python3 deploy.py` remains supported.

Close the app's old windows and browser tabs and run `library --stop` before deployment. `deploy.py` checks the installed code, refuses to modify an installation while its server is running, takes a consistent SQLite backup, and copies tracked application files into XDG_DATA_HOME (default `~/.local/share/library`). It installs the tracked launcher at `~/.local/bin/library` and records the checkout location in the deployment receipt. Modified launchers are rejected rather than overwritten. User data and PDF.js are never committed. Unmodified installations of 4.3.1 and 4.3.2 can be adopted; the existing launcher must match the known source or be absent.

## Optional cycle calendar (5.1.1)

Choose the calendar system in Settings → Calendar, select any Monday and apply. Weeks 1–52 are counted in civil days from that anchor, not ISO calendar weeks. Each 13-week quarter contains three four-week cycles followed by a rest week (13, 26, 39, 52). Every 364 days the week and cycle counters restart and the cycle year increments. Dates before the anchor have no cycle number. The cycle calendar offers exclusive cycle (28 days or a seven-day rest period), quarter (91 days), and year (52 weeks) views. The year view links to cycles and quarters and shows completion of scheduled task occurrences; empty weeks have no progress bar. Weeks are numbered continuously within the cycle year, and month shading is consistent across views. Ordinary mode shows months. Dates before the anchor open the first cycle. All date fields use a shared theme-aware popup. Disabling the overlay retains the anchor. Settings persist in SQLite and the existing JSON progress export/import. Rest weeks are visual indicators only: they never delete or skip scheduled tasks.

## Learning calendar (5.1)

Plans retain their existing goals, deadlines and tasks. The Plans section now opens a monthly calendar with a daily agenda, scheduled duration, plan deadlines and overdue one-off tasks. The dashboard lists today's unfinished sessions and overdue one-off tasks. Tasks can repeat daily or weekly on the weekday of the first date, optionally through an end date. Each occurrence has its own completion date; the checkbox in the plan's task list finishes the entire series. Plan progress counts finished tasks/series, not individual occurrences. Dates/times are local wall-clock values; there are no external calendar integrations or notifications. A task may open a specific PDF page, EPUB/FB2 section (numbered from one in the form), or existing file inside a course. Full course/lesson management and video progress from 5.0 are not implemented. Existing plan JSON remains compatible, with defaults for newly added fields.

## Library discovery

Use the sidebar text-search section to build or refresh a local, incremental text index. It covers PDF and ebook files in the catalog and folder view (including course materials): PDF (via optional local Poppler pdftotext), EPUB and FB2/FB2.ZIP books with readable text, not OCR, video, or arbitrary documents. It stores per-page/chapter text in SQLite and searches case-insensitive phrases. New/replaced books are indexed on demand. A run can be stopped between books; failed books are reported and can be retried. Limits: 512 MiB input, 24 MiB extracted PDF text, 5000 PDF pages, 60 seconds per PDF; EPUB/FB2 parser limits apply. Results open the matching page/chapter, with up to 100 matches per query.

The book details editor changes title, author, publication year, publisher, language, description, tags, collection membership and a local raster cover (up to 4 MiB). Original files are unchanged. Collections may be created, renamed or removed independently of books. The global notebook aggregates quotes, notes and bookmarks across available books, filters by type/color/text, and opens an existing annotation by its stored anchor. It displays up to 200 filtered entries from a bounded recent-record list.

## Annotations

Select text within a PDF page or EPUB/FB2 chapter, then choose Quote (Q), Note (N), a palette color or Copy (C). Quotes use a translucent fill, notes a colored underline. Close the note editor to save; Cancel discards the draft. The notebook combines quotes, notes and existing bookmarks with search and color filters. Annotations are stored in SQLite using text offsets and exact quotes, never screen coordinates or changes to the source files. A unique text match is used as a fallback; ambiguous or missing matches are not silently attached. Requires Chromium CSS Custom Highlights; scanned PDFs without a text layer cannot be annotated. Ebook bookmarks can share a chapter at different scroll positions. No cloud, publishing or translation integration is added.

## Reading tools 4.8

Select text across neighboring rendered PDF pages in spread or continuous mode. A single annotation retains all ranges, up to 12 pages and 4000 UTF-16 characters in the reader. EPUB/FB2 selections are within the currently rendered chapter. Internal PDF destinations and local EPUB/FB2 links, including referenced footnote documents outside an EPUB spine, support returning to the previous reading location. External publication links remain inactive. PDF link behavior depends on PDF.js destination data.

EPUB/FB2 bookmarks now support multiple distinct scroll positions per chapter; existing bookmarks and comments are migrated once. Comments are independently attached to the position. PDF bookmarks remain page-based, so multiple pages of a chapter can be bookmarked. Reflow bookmarks use chapter scroll fractions, not exact character anchors after a change of typography.

In PDF appearance settings choose the OCR language and "Распознать страницу (OCR)" on a page without extractable text. Requires locally installed Poppler and Tesseract with the selected language data (default Russian + English). On Arch/CachyOS: install poppler, tesseract, tesseract-data-eng, tesseract-data-rus; Spanish and French language packages are optional. No OCR work or upload occurs automatically. Each recognized page gets a cached selectable text layer and becomes searchable in the reader and global search. OCR is per-page, not batch, and word geometry/accuracy depends on scan quality. A cached page is not silently replaced by another language result, preserving saved annotation anchors. Input file cap 512 MiB, raster cap 2600 px, 45-second rendering and 120-second OCR timeouts. Originals are unchanged.

The global notebook exports Markdown and JSON locally, including notes, quotes, bookmarks, comments and locations, independent of active UI filters. It exports the available notebook dataset (up to 10,000 entries per source type); JSON is an export, not an import/restore function.

## Notebook and dashboard

Bookmark comments can be added in both notebooks without naming the bookmark or changing its location. Comments are removed with their bookmark. Notebook dates display local time to the minute. Global notebook color filters use the same five swatches as the reader. Dashboard sections remember their expanded state in browser-local preferences. Click a metadata value directly in the existing book detail drawer; Enter or blur saves the changed field (Ctrl+Enter for multiline text), Escape cancels. Click the cover to replace it; tags and collections save individually. An unsaved book note stays in its field.

## Reader controls

Click the reading surface to toggle the toolbar and centered navigation slider. The latter shows chapter, remaining pages in PDF (or remaining sections in reflowable formats), and position. Drag the slider or use arrow keys while focused to seek. Hidden controls retain the original thin progress line. In reading appearance settings, choose the side of reader panels (left or right); the shared browser-local preference applies to PDF and EPUB/FB2, including notebook and note editor. Selection menus remain anchored near selected text, aligned toward the preferred side. Native browser dialogs are unaffected. Text search in the reader has a submit action inside the input container.

## Reading formats

PDF uses local PDF.js. EPUB (XML/XHTML spine), FB2 and single-file FB2.ZIP use a separate reflowable, selectable-text reader without additional runtime dependencies. Use the toolbar minus/plus and the center reset button to change PDF scale or text size. EPUB/FB2 supports four themes, fonts, line spacing, column width, chapter navigation, text search, multiple bookmarks per chapter and saved reading position. The parser renders a restricted reading tree, not original publication HTML/CSS; scripts, external resources, SVG, DRM and arbitrary publication styling are unsupported. Raster illustrations are bounded; search results navigate to chapters. Reflow position is stored as chapter and scroll fraction, and progress is estimated by chapter text lengths rather than PDF page numbers.

Upgrading from a recorded 4.3.x deployment adds the new reader files and tables. The backup/rollback path preserves the prior code and database. Close old Libra windows and browser tabs before updating.

## Layout

- `app/`: application sources, including backend, indexer, interface and PDF reader.
- `launcher.py`: source of the existing Linux launcher.
- `deploy.py`: clean installation or update an existing installation.
- `app/lifecycle.py`: setup, backup, restore and desktop integration.
- `VERSION`: application release.
- `baseline-4.3.1.json`: known migration baseline.

Keep the database, personal catalog metadata, configuration, PDFs, courses, caches and backups outside Git. Existing XDG paths and port remain unchanged. Third-party icons retain notices in the source; PDF.js is not distributed in this repository. No project license has been selected yet.

## Verification

```sh
python3 -m unittest discover -s tests -v
```

The included checks are smoke tests, not a full browser/PDF.js suite. Real reader and Yomitan testing remains a separate integration task.

## Generated table of contents (5.1.4)
For PDFs without a native outline, open the outline panel and generate a local outline from text layout and chapter patterns. Existing cached OCR is reused; optional OCR recognizes up to 20 otherwise textless pages per run. A scan is limited to 5,000 pages and 1,000 saved entries, reports coverage, and can be stopped. Generated headings are heuristic and can be renamed, added, removed or assigned to another page. They are stored in SQLite against the exact file signature; the PDF is never modified. Native PDF outlines take precedence. EPUB and FB2 use their existing chapter structure plus internal heading navigation without changing chapter indices or annotation anchors. TXT is not a native reader format.

## Interface refinements (5.1.5)
Rest weeks use green borders rather than replacing month shading. Calendar mode controls and inline metadata fields use a single visual contour. Book notes are automatically saved after typing and flushed when the drawer closes; favorites appear in a collapsible dashboard section.

## Printed contents (5.1.6)
For a PDF without a native outline, select physical PDF pages containing the printed table of contents (ranges or comma-separated numbers), or mark the current page in the reader appearance menu. The local parser reconstructs aligned page-number columns, Roman/Arabic numbers, wrapped headings and indentation; optional OCR is used when no rows are detected or explicitly selected instead of the text layer. Review the separate printed-to-PDF page anchors (or PDF page labels), then correct titles, destinations and levels before saving. Existing generated outlines are retained until confirmation. Limits: 40 selected pages and 20 new OCR pages per run. Complex layouts and inaccurate OCR may require manual edits. No source file is modified.

## Explicit AI outline (5.1.7)
The PDF outline panel defaults to local recognition (no AI). Select **Распознавание с ИИ**, select 1–8 physical contents pages, check the per-run consent and click **Запустить Codex**. An already installed Codex CLI logged in via ChatGPT is required (no API-key fallback); Poppler renders only the selected pages as JPEGs. A single ephemeral read-only Codex invocation uses low reasoning effort, disables user config, shell, agents, apps, hooks and web search via CLI settings, and returns structured printed titles/numbers/levels. These settings are not an OS-level confidentiality sandbox; managed CLI requirements may differ. The exact quota/credit cost cannot be predicted. The chosen page images are sent to the model. No application-level retry or automatic invocation, no MCP catalog access is needed for this path. One active job, 5-minute total deadline, cancellation on closing the outline or leaving the page, 35-second polling lease; cancellation cannot undo tokens already used. If the CLI reports token counts they are shown, otherwise usage is explicitly unknown. Verify physical page anchors and edit the draft before saving. Concurrent changes to the existing outline are rejected at save. No full-book AI verification or automatic page mapping in this release. No changes to the PDF. Legacy standalone MCP remains available.

## Clear page-number mapping (5.1.8)
For local and AI-generated printed contents, match any visible printed page number to its physical PDF page, not necessarily page 1/I. An explicit button confirms equal numbering. Roman controls are shown only when Roman page labels occur in the recognized contents. Existing unique PDF page labels are reused unless a manual anchor is supplied. The UI displays coverage and requires review; it does not guess the offset from a single screenshot or call AI again. A separate constant offset is used for each numbering style; irregular numbering still needs individual corrections.

## Smart planning (5.2.0)

The Plans → Автопланирование tab previews dates for unfinished one-off tasks with no date or, by explicit opt-in, overdue untimed tasks. Select a plan, date range (up to 364 days), weekdays and a daily minute budget. Existing dated sessions across all plans, including recurring occurrences, reserve capacity; days containing sessions of unknown duration are excluded. The plan deadline is a hard limit. Optional cycle rest weeks are excluded from new allocations only. The deterministic greedy allocator picks the least-loaded eligible day (earliest on ties); it does not enforce task order, split tasks or assign clock times. Unplaced tasks are reported; applying a partial preview is explicit. No data changes occur before Apply. Existing progress JSON and the revision-checked save path are reused; no schema migration or new dependency is required.

Smart planning also has a PDF reading mode: choose an indexed PDF with a known page count, a physical page range, reading speed (pages/hour) and maximum session length. The allocator splits the range into consecutive sessions in chronological order using the remaining daily capacity, including other plans. Each task records its start and end page; opening it navigates to the start. The complete range must fit before any task can be created. Overlapping generated ranges in the same plan are rejected; changing the material, start page or recurrence in the normal task editor removes the stored end page. This mode does not estimate speed automatically, parse chapters or use printed page labels.

## Learning statistics (5.2.0)
Plans → Statistics (and a seven-day dashboard summary). Rolling 7/28/90/365-day reports and the current cycle/rest week or 52-week year when enabled. Shows completed dated occurrences, known planned minutes, planned minutes of checked occurrences, completed assigned PDF page ranges and a separate all-time count of undated finished tasks. Recurring series closure does not fabricate completion history; closed series include only explicitly checked dates. Reports follow the current schedule, not an immutable event history. Actual study minutes are entered manually as one daily total (1–1440), separate from planned durations; missing entries are unknown, not measured zero. Daily time is editable/removable and included in revision-checked preferences and JSON export/import (import merges dates, incoming value wins). No timer, automatic page-read measurement, AI, telemetry or external calls. Up to 3660 recorded days.

## Reader statistics (5.2.1)
PDF, EPUB and FB2 readers share a local foreground reading-time estimate. A chart icon in the reader controls shows current position, time today, all recorded time for the book, and 7/28-day activity. Timing starts only after the text/page is ready and the reader is focused and visible with the reading controls hidden. Opening the controls (including any reader panel) or selection menu pauses it; closing controls resumes it. It does not require scrolling or mouse movement. Blur, hidden tabs, pagehide and long scheduling gaps stop time accrual; a crash or network failure can lose the last short unsaved interval. Validated intervals are stored in SQLite, merged when adjacent, with overlapping time counted only once across all tabs and books. Dates use the machine's local civil midnight; no Varnothing integration, network provider, actual attention detection, backfill, or modification of book files. This is separate from the study-plan statistics. The existing JSON progress export does not include these reader intervals; SQLite backup preserves them.

## Saved outline drafts (5.2.2)
Generated or manually edited PDF outlines save a separate local SQLite draft before acceptance, including printed-page anchors and partial entries. Reopen the PDF and select Continue draft; cancel returns to the accepted outline without erasing the draft. Explicit discard is separate. A revision token prevents stale tabs from overwriting or deleting newer drafts; acceptance also checks the accepted-outline snapshot and clears the draft in the same transaction. No repeat model request on restoration. Autosave is debounced for edits, with immediate saves at phase boundaries and best-effort flush on navigation; unfinished recognition jobs are not persisted, and an interrupted request or abrupt process exit can lose unsaved changes. Source signature changes isolate stale drafts. Existing deployment SQLite backup covers the new table; JSON export does not yet include it. Reading time now uses current document focus without a redundant cached focus flag, and pauses for modal note dialogs too. No new runtime dependencies.

## Find printed contents (5.2.3)
In the PDF outline generator, Find contents scans the text layer of the first 40 and last 20 unique physical pages, never the entire book by default. An optional manual range searches at most 40 pages. The existing layout parser and heuristics rank up to five contiguous candidate groups (multilingual headings, numbered entries, ascending labels, dot leaders, density and negative index/bibliography headings). Scores are not probabilities; sparse or unusual contents may be missed. Candidate previews show parsed titles and printed numbers; open a candidate in the reader to inspect the actual page. Confirm the selected pages to fill the existing range, then explicitly start local recognition or authorize Codex. Search with OCR is a separate manual action over at most 12 physical pages, using cached OCR or Tesseract. Cancellation stops after the current operation; no automatic AI calls, whole-book OCR or new dependencies. The existing printed-number mapping and saved draft remain separate. Browser test startup timeout increased to 45 seconds; focus and assertion checks retained.

## Verify outline destinations (5.2.4)
The PDF outline editor offers explicit local destination checks, in batches of up to 60 entries. For each valid target, it reads the PDF.js text layer on the target and up to two pages in either direction, caching each page once per batch (at most 300 distinct pages). The check looks for a full normalized heading or a short consecutive multiline heading near the top of a page or in heading-like text, and excludes detected contents/index pages. Repeated matches are ambiguous, missing text is reported, and a nearby unique text match can be inspected and applied only by a user action. A text match does not prove a chapter begins there; different wording, equations, scans, or unusual layouts may not match. Checks are advisory, transient, invalidated on edits, and cancellable between page reads. The accepted outline is unchanged until normal draft acceptance; no AI, OCR, file edits or added dependencies.

## Reader jump history (5.2.5)
PDF and EPUB/FB2 readers share a bounded per-tab navigation history (up to 50 entries in each direction). Explicit jumps through contents, internal links, search, bookmarks, notebook entries and position controls can be undone and redone without using browser history. PDF snapshots retain relative page coordinates; reflowable books retain chapter and scroll fraction. Normal scrolling and page turns do not create history entries; a new explicit jump clears forward history. History is session-local and resets on reloading or switching books; exact position after layout changes is approximate. No new database table or network dependency.

## Reader tools (5.3.0)
Marked EPUB/FB2 note references open a local text preview; Shift-click previews other internal ebook links and PDF destinations. PDF preview displays a bounded raster of the target page without changing position until the user chooses to jump. The optional pointer loupe magnifies already rendered PDF pixels or ebook illustrations (not additional vector detail). Named PDF region bookmarks store normalized rectangles, separately from page bookmarks, tied to the source signature. Reading estimates use new, bounded forward-progress samples and at least five minutes plus three movements; old elapsed time is not used as reading-speed evidence. All data stays local; the SQLite backup includes regions and pace samples. No AI or Varnothing integration.

## Integrated reader tabs

Every ordinary PDF, EPUB and FB2 reader opens with built-in book tabs in the normal reading menu. Click the text to show or hide one shared header: logo, tabs, add/split controls and a single set of tools for the active book. The book title occurs only in its tab. The book viewport retains its size; individual reader headers remain hidden. Use + to select another book and the two-book control to split the view. Each distinct book has its own live position, annotations and history, up to four tabs and two visible panes. Ordinary links preserve their page, chapter, offset and annotation targets. The old /workspace URL is retained only for compatibility and normalizes to the active reader URL. Hidden panes pause time accounting. Tabs are session-local. Closing or leaving checks pending saves. Internal reader frames use a same-origin-only framing exception; normal reader and library responses still deny framing.

## Study tools (5.4.0)
Select text for an editable local Unicode-to-LaTeX draft, a dictionary entry, or a question/answer card. Formula conversion is deliberately text-only: no reconstruction of two-dimensional layout or image recognition, and no AI call. The notebook's Study section stores user-authored terms and cards, supports answer-reveal self-check and Anki Basic TSV export (not direct Anki synchronization). Existing notes and quotes can be linked bidirectionally, including between indexed books; removal deletes incident links. Study entry revision checks prevent stale edits; source position is disabled when the file signature changes. Cards, glossary and links are backed up with SQLite, not included in legacy progress JSON export.

## PDF handwriting and temporary answer masks (5.4.0)
In the PDF reader appearance menu, Handwritten notes enables mouse/stylus input, six pen colors, three widths, undo of the latest stroke on the last drawn/current page, and exit. Strokes save individually to local SQLite with normalized page coordinates; they reappear at different zoom levels and after reopening. A failed stroke remains available for retry or explicit discard. No pressure sensitivity, handwriting recognition, PDF export, or destructive source-file edits. The signature isolates drawings from replacement PDFs. In either reader, select a text answer and choose Hide answer to cover that fragment with a temporary highlight until Reveal hidden text; the mask is visual only, not a security or redaction feature, and disappears when its source DOM is replaced. Self-check cards remain separate durable entries. SQLite backup covers new tables; legacy JSON export does not.

## Single reader header (5.4.1)
The tab strip and active reader tools share one horizontal row, including split view. The shared controls mirror the active book's labels, icons, pressed and disabled states and dispatch only to that reader. Switching books changes the shared controls without reloading either reader. Narrow windows scroll the row horizontally instead of creating another header. The PDF/ebook-specific panels remain local to the active book.

## Desktop integration (RC5)

Run `library --desktop` after updating to refresh the system menu entry with Libra's own vector icon and a browser fallback action. Only the exact previously generated entry is migrated; custom entries are preserved. App-mode uses `/libra-desktop` on the same localhost origin; a distinct Chromium app name and StartupWMClass hint help desktop grouping and allow Chromium to keep its own window geometry. Actual grouping, size and position restoration depend on the browser and compositor and are not yet verified. The last top-level library section is remembered in the regular browser profile (not book tabs or an open reader); invalid or unavailable local storage falls back to Dashboard. `library --status` checks the existing server without starting it; `library --serve-only` starts or reuses it without opening a window. Multiple launches share the existing server, but can open multiple app windows. Closing an app window never kills a shared browser process or stops the server. Close all windows before running `library --stop`.

## Diagnostics and reversible removal (RC6)

`library --doctor` checks installed source hashes, library folders, SQLite quick_check, PDF.js files and system dependencies without starting the server or changing user data. Tk, display, Poppler and OCR are optional capability checks. A successful report is not a real desktop/PDF rendering test.

To remove Libra from the active installation, close all windows, run `library --stop`, then `library --uninstall --yes`. This moves the application directory, launcher and exact managed shortcut to sibling paths ending in `.libra-retired`. It retains the SQLite database, configuration, backups, browser profile, books and courses in place. Custom shortcuts are left untouched. Nothing is recursively deleted; disk space is not reclaimed. Existing destinations or modified installed code cause refusal. Reactivate by running `python3 ~/.local/share/library.libra-retired/lifecycle.py --reactivate --yes` (adjust for XDG_DATA_HOME). Do not run a fresh installer over the retained data. If interrupted by power loss between renames, inspect original and `.libra-retired` paths before manually moving them back; never overwrite existing files.

## Release integrity (RC7)

The offline bundle builder and both installation paths check the manifest version, required file set, SHA-256 values, bundled PDF.js and license notice. These checks detect corruption, not authenticity: the manifest is not signed and Python entry points are already executing when checked. Use only a trusted archive and verify its external SHA-256 before extraction. Deployment holds the launch lock and, after stopping the existing server, the server lock throughout code/database replacement, refuses an occupied port and restores the previous receipt on rollback. Backups from RC1–RC6 remain supported.

## Real bundle integration (RC8)

The release-bundle CI job fetches the official PDF.js 5.4.149 generic distribution and verifies its pinned SHA-256 before extraction. It builds and installs an archive without Git into a temporary HOME/XDG environment, opens a real two-page PDF in Chromium, checks rendered canvas pixels, selectable text and persisted page navigation, exports user data, imports it into a second isolated installation with a copied book, and checks the restored position. Run locally using `python3 tests/release_bundle_smoke.py --pdfjs-dir /path/to/official/pdfjs` (Python 3.12, Node 22, Chromium, Poppler). No network is needed by this test when PDF.js is supplied. CI-only dependency retrieval does not change application runtime requirements. This is a headless integration check, not certification of Tk, physical desktop, Yomitan or a fresh OS installation.

## Desktop integration test (RC9)

Official PDF.js generic releases can contain `web/viewer.css` instead of `web/pdf_viewer.css`; Libra accepts both and serves the compatible stylesheet at the existing reader URL. The desktop CI job uses Xvfb, actual Tk widgets and the unpacked release with official PDF.js. Test-driven file picker and confirmation responses exercise installation, backup and restore, including the confirmation gate. It also opens a real Chromium app-mode window through the installed launcher. Test-only browser flags and temporary profiles never enter the shipped launcher. This does not certify native picker visuals, physical desktop compositors or Yomitan.

## Stable release acceptance (RC10)

See `docs/release-6.md` for the acceptance checklist and `docs/third-party.md` for the dependency and license inventory. RC9's actual bundle test passed with official PDF.js 5.4.149. RC10 retries the virtual desktop gate with a real X11 window manager and waits for Tk mapping before driving widgets. A green CI does not certify physical desktop integration or Yomitan. No project license, stable tag, public downloadable release or release approval has been added. Historical archives and local backups contain user data; do not upload them.

## Interrupted maintenance (RC15)

Close Libra and all local MCP clients before updates and restore operations. If an update or restore is interrupted, the new launcher refuses normal startup while a durable rollback journal exists. Run `library --recover --yes` to roll back to the prior code, receipt, database and configuration. If the launcher was not yet upgraded or is unavailable, run `python3 app/recovery.py --recover --yes` from the trusted RC15+ checkout/bundle instead. Do not remove the pending journal manually; if its contents are missing or damaged, recovery refuses without applying a partial rollback. The first upgrade from a pre-RC15 installation must be performed offline: older entry points cannot recognize the new journal. The database rollback journal is scoped to deployment and restore/relocation. RC29 adds a separate durable lifecycle move journal for clean installation, retirement and reactivation. A Linux kernel/Python with pidfd support is required for automatic server stop; otherwise stop the server manually. The journal and backups contain personal data and must remain private.

### Interrupted installation or retirement (RC29)

Before clean installation publication, code, PDF.js, configuration, and SQLite are prepared and synced in private sibling staging paths. An interruption before the move journal is published leaves no active installation; retrying with the same trusted source is safe. Abandoned `.libra-stage-*` paths can remain; do not delete them without checking the journal and their contents. Books/Courses created during setup are never removed by recovery.

Once the external move journal is published, supported launch/data entry points refuse access. From a trusted RC29-or-newer checkout or unpacked bundle, with the original HOME/XDG settings, run `python3 app/recovery.py --recover --yes` to **finish** the recorded installation, retirement or reactivation. This also works when the installed launcher is absent. The operation validates fixed destinations, member identity, source receipt and file checksums before continuing. If a member is missing, changed or a destination is occupied, it refuses; keep the journal and resolve the conflict without overwriting user files. Retirement/reactivation moves only application code, launcher and the managed desktop shortcut; existing SQLite, config, backups and books remain in place. The existing update/restore journal still rolls back using `library --recover --yes`. Do not run these commands against unrelated XDG paths. SIGKILL tests are not physical power-loss certification. Filesystem durability assumes local filesystems with working fsync and atomic sibling renames; same-user manual interference during operations and older non-cooperating clients are outside the supported concurrency model.

### RC30 recovery format and safety

RC30 binds rollback journals to the original resolved installation locations and directory identities. Both rollback and installation/retirement move journals use format 2. A staged installation is checked against a digest of its complete file tree (including PDF.js, configuration, SQLite, receipt and launcher), including names, modes and contents. Recovery refuses unexpected, missing or altered files. Managed archived desktop entries must exactly match a supported generated entry, and new entries are published only after the temporary file is fully written and synced.

Do not change HOME or XDG locations while an operation is pending. A legacy format-1 pending journal cannot establish the same binding and is deliberately refused by RC30 recovery. Preserve the journal and all original files; arrange verified manual recovery using independently established original paths and backups. Do not edit the journal to bypass validation or run an older automatic helper under changed paths. If filesystem identities change, automatic recovery may also refuse; preserve the data and inspect the original installation. Existing completed installations and supported user-data backup archives are not invalidated by this journal-format change.

### RC31 installation path validation

Installation destinations must be physically disjoint; distinct XDG spellings do not make a shared or nested directory safe. The installer and recovery move planner reject aliases and nesting before publication. Keep the original HOME/XDG layout when recovering. Creating a managed desktop shortcut again retries file and directory synchronization, including after an earlier sync failure, without replacing an identical entry. Filesystem checks assume no concurrent arbitrary changes to mounts or paths.

### RC32 Linux mount topology and directory durability

Libra validates the installation and recovery paths using the current Linux mount namespace (/proc/self/mountinfo and descriptor mount IDs), in addition to normalized paths and existing directory identities. Static bind mounts of nested directories do not bypass the overlap check. An unavailable or inconsistent topology, or a lifecycle member that is or contains a visible mountpoint, causes refusal before publication. Use disjoint destinations in a stable mount namespace; concurrent changes of mounts or paths are outside the supported concurrency model. Retrying directory creation also retries parent-directory synchronization for existing directories, without changing their permissions. The format-2 recovery journal remains compatible at its original safe locations; no automatic recovery of unbound format-1 journals is introduced.

### Library volume protection (RC33)

New installs and relocations record the required visible mountpoint in the private configuration as `library_mount` (null for a root-filesystem library). Legacy configurations without the field infer it from Linux mount information; a library under an unmounted conventional /mnt or /media volume fails closed rather than indexing a fallback directory. Restore to the same location retains the existing requirement. Explicit null denotes a local root; change private configuration only while Libra is stopped and after verifying the intended storage. This check is not filesystem UUID authentication and assumes a static mount namespace.

AI outline processing is opt-in and sends selected JPEG page images to Codex; ephemeral CLI execution is not a promise of zero provider retention or OS-level confidentiality. Do not submit confidential pages unless permitted by your data-handling rules. Review the provider/account settings separately.

RC34 tightens the mount contract: the visible mount ID at the library root must equal that of the configured mountpoint (or the visible root filesystem for null). Legacy inference under /mnt/<volume>, /media/<volume>, or /media/<login>/<volume> requires the actual conventional volume mount; a parent mount or a deeper ambiguous mount is refused. RC33 configurations that recorded an incorrect parent or null for a conventional volume are refused rather than silently migrated. Stop Libra, mount and verify the intended volume, then correct the private library_mount field to its actual canonical mountpoint before restarting. Explicit deeper mountpoints are supported when verified. Outside conventional paths legacy inference has no historical mount identity: verify the intended storage and set library_mount explicitly if necessary. No persistent UUID or concurrent hostile mount guarantee is made.

RC35 supports Linux mountinfo namespace-file records (nsfs), including Docker-style `net:[inode]` roots. Ordinary path parsing remains strict; namespace roots are opaque, and their mountpoints and IDs remain in the topology. A namespace mount inside or above a checked tree is refused instead of being assigned a fictitious filesystem coordinate. Unrelated namespace mounts no longer prevent setup. Real namespace-file and nested bind mount regressions run in a private Linux namespace in CI, without requiring Docker or changes to host mounts.

RC36 uses the Libra light palette in the Tk setup wizard, with scrollable content and fixed actions. Setup shows indeterminate progress during real work, a full bar only after successful installation, and resets on failure. App mode requests `--no-first-run` and `--no-default-browser-check` from the existing Chromium-family browser; ordinary browser mode is unchanged. No browser settings, profiles, telemetry consent, or sandbox options are rewritten. Browser forks and already-running instances may handle startup flags differently; physical clean-profile acceptance remains required.
