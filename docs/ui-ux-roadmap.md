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

Changes beyond the first slice are planned, not implemented. Verify browser and native desktop behavior before claiming accessibility or release readiness.
