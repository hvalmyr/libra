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
