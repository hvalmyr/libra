# UI/UX improvement programme

Preserve the four themes, local-first architecture, selectable text/Yomitan, minimal reader chrome and single-row book tabs. Do not remove existing capabilities.

## First slice (RC11)
- Shared UI tokens, improved secondary-text contrast, visible focus, native dialog labels.
- Preserve catalog view while searching; stable navigation nodes.
- Date-grid roving focus, month control focus restoration, tab keyboard navigation.
- Regression assertions in the existing Chromium suite; prior archive compatibility.

## Next slices
1. Accessibility: panel focus return, keyboard-only selection and annotations, semantic catalog tables, screen-reader tests (Orca), zoom/reflow, forced-colors and reduced-motion review.
2. Navigation: unified global search, simplified home, collections/folders within library, independent filters and state restoration.
3. Reader: group appearance, study, PDF and annotation tools; responsive single header; session restoration and adjustable split.
4. Notebook: unify global and per-book records, filter-aware exports, pagination and undo.
5. Learning: contextual planning, rescheduling, EPUB/FB2 planning, course overview.
6. Acceptance: end-to-end user journeys with PDF, EPUB and FB2, empty and large libraries, four themes, real desktop and recovery.

## Implementation ledger through RC23

| Scope | Implementation | Remaining evidence |
|---|---|---|
| Shared UI tokens | RC11, RC23: four themes, accent/muted/green contrast, focus indicators, forced colors and reduced motion | Inspect all individual controls and real OS high-contrast settings |
| Navigation | RC13, RC21–22: four main sections, global search, independent filters, restored catalog state, bounded catalog pages | Exact full-text hit positioning; usability walkthrough |
| Reader | RC12, RC14, RC19: keyboard annotation actions, panel focus, single header, overflow, split resize, explicit session resume | Real desktop/Yomitan and Orca; multi-window session semantics |
| Notebook | RC16, RC20: scoped export, selection, editing with stale-write protection, pre-commit deletion cancellation | Permanent-deletion recovery, bookmark undo, full-scale dataset performance |
| Learning | RC17–19: contextual planning, EPUB/FB2 section scheduling, overdue work, course overview | Per-section duration estimate, untracked course-file reading plans |
| Acceptance | RC22 smoke includes 2,000 synthetic catalog records; RC23 adds computed-color matrix in actual Chromium documents | RC23 exact-candidate CI; actual desktop, screen reader, complete reflow/zoom and human usability review |

The completed UI work is not a WCAG conformance claim or stable-release approval. Keep the release and security gates in release-6.md. Browser-local view/session state is not portable archive data.

## RC24 follow-up UX review

RC23 passed all three CI jobs (49625335729). Source review found three remaining friction points: lost indexed-search state on reader return, unbounded collection card creation, and limited space for essential reader controls in a 320px viewport. RC24 addresses these and adds regression assertions. Search state is scoped to the current browser session; editing the query invalidates in-flight results. Collection paging uses the existing 100-item limit. At widths up to 420px, all book-specific tools move into one overflow while the tabs and main navigation remain available. No persisted data schema changes.

Remaining acceptance: actual screen-reader and desktop walkthrough, exact search-hit highlighting within a chapter/page (currently the correct unit opens), full empty-library and reflow testing across dialogs, performance of raw folder browsing and real storage/indexing, and final stable release gates. This is a follow-up source review, not independent human usability certification.

## RC25 search navigation

RC24 passed all three CI jobs (49626159141). Catalog and in-book search now attempt to reveal the first matching range in the destination unit using a transient CSS Highlight, preserving selectable text and annotation anchors. Indexed query text is carried in the URL fragment (not sent to the server), removed from the workspace address, and not stored in persistent tab state. The matcher supports whitespace, case and common normalization differences, with bounded input and a truthful unit-level fallback if the actual rendered layer cannot be matched. Full Unicode casefold equivalence, every PDF extraction layout and highlighting after reflow are not guaranteed. Regression assertions cover the indexed FB2 result, range mapping and PDF workspace handoff. RC25 exact-candidate CI is still required. Remaining review: empty library, modal reflow/zoom, actual desktop and Orca; release/security gates remain unchanged.

## RC26 empty library and dialog reflow

RC25 passed all three CI jobs (49627106581). RC26 differentiates an empty library from a filtered-out result, explains the existing Books/Courses and library --refresh workflow, and offers settings/folder navigation. Nonempty catalog no-result states offer a reset action. Dialog reflow rules constrain widths and wrap text; global search fields stack at widths up to 420px. Browser assertions cover five static dialogs and the date picker at 320×568 CSS pixels, plus a separate real empty-library server and isolated SQLite/config directories. These are targeted effective-viewport checks, not actual browser zoom or complete WCAG verification. Native first-run setup, dynamic modal variants, actual desktop and Orca still require acceptance. No new persisted data fields. Stop feature expansion and prioritize stabilization after exact-candidate CI.

## RC27 stabilization

RC26 passed all three CI jobs (49627785626). Freeze feature expansion; the owner requested an upright wordmark. RC27 explicitly enforces normal slant in shared browser styles, including the collapsed sidebar mark, and roman slant in Tk setup. Tests inspect computed font style in all four themes and actual Tk font slant under Xvfb. See [final acceptance checklist](rc27-acceptance.md) for the remaining human and independent verification; no WCAG or stable release claim.

## UX foundation follow-up (separate branch based on RC37)

Implemented in `ux/foundation-rc37`: save recovery and import preview, graphical catalog refresh, section/search context, desktop metadata inspector, dashboard prioritization, in-reader quick scheduling, reader tool grouping and staged bookmark deletion. Existing four themes, local files and shared single reader header remain intact. Quick scheduling appends a single task; full schedule calculation still opens the library planner. Bookmark deletion from reader controls and notebook uses a cancellable pre-commit window, not post-commit recovery. Confirmations remain for plan/task removal.

New checks cover navigation and search restoration, conflict handling, keyboard focus, 320px reflow and coarse-pointer targets. These are source/browser checks; they do not certify every device, actual zoom, Orca, or the native desktop experience. Before promotion: exact-head green CI, independent review of new authenticated reader planning and refresh paths, physical desktop acceptance, and review of remaining layout/token exceptions. Do not equate this branch with a stable release.

### Stabilization and verification

Legacy JSON import now keeps the live model untouched until the revision-checked SQLite transaction succeeds. Unknown outcomes require reloading rather than blindly submitting another import. Quick reader planning rechecks the file signature inside the database transaction and exposes plan/task capacity before submission. The new POST routes are covered by wrong-Origin, wrong-token and actual foreign-UID rejection tests. A keyboard-focused annotation menu is protected from delayed selection and scroll callbacks; the Chromium regression retains its actual persisted-quote assertion. These are implementation-side checks, not an independent security verdict. Exact candidate CI and physical acceptance remain required.

Inline metadata drafts survive inspector switches after failed saves and can be reopened, downloaded separately, or explicitly discarded. A field-level expected-value check rejects stale text edits. Drafts remain in memory, not in the database; the export is a recovery copy, not a legacy progress import. Collapsed touch navigation is tested for both target dimensions using mobile touch emulation.

### UX Foundation Revision 2 — independent-review corrections

MEDIUM-01: independent request receipts stored under namespaced settings keys in the same SQLite transaction as the plan append; no schema change, no expiry or deletion on normal plan edits/imports. Exact replay returns the original acknowledgement without mutating plans or revision. A full historical database restore rolls back receipts along with the rest of the database; it must occur with the server and clients stopped. Pre-Revision-2 request IDs without surviving records cannot be reconstructed; this candidate was not released. MEDIUM-02: actual PDF page count verified using bounded Poppler pdfinfo; missing/unreadable utility or document refuses scheduling, regardless of catalog count. MEDIUM-03: strict legacy/v2/v3 progress formats; metadata-draft recovery files rejected before server write. LOW-01: modal picker actions and Escape locked during asynchronous replacement. Independent re-review and exact-head CI required; no release or merge approval implied.

Exact reader-plan replays are reported separately in the UI as previously handled requests (no new change to the plan). Receipts are not pruned while the database remains current; a receipt-insert failure rolls back the task and revision. Browser tests use a five-book disposable catalog to exercise Escape, search and close locking during a delayed prepare-exit operation, including failure and successful retry.
