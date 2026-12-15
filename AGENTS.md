# Development conventions

- Preserve the local-first model: no telemetry, cloud services, or external runtime dependencies without explicit agreement.
- Keep Books, Courses, PDF.js installation, personal metadata, SQLite, configuration, tokens and backups out of Git.
- Keep the existing XDG locations and `library` launcher compatible. Do not modify or delete source books or course materials.
- Preserve the approved wordmark `Либра.`, minimal reader chrome, four themes, keyboard accessibility with border-based focus, and selectable PDF text for Yomitan.
- Make changes in tracked source files rather than shipping a new embedded installer per release. Review `deploy.py` whenever the deployed file set or database schema changes. Increment VERSION and the health version together for releases.
- Run `python3 -m unittest discover -s tests -v`. Add regression tests for changed behavior. Distinguish real-browser/PDF.js testing from mocked engines and transport.
- Never claim production verification without evidence from the installed application.

- Prefer direct, non-force pushes to `main` for routine changes (owner preference); verify CI and report failures. Preserve work from concurrent commits.
- Avoid nested/double borders on interactive controls. Use one consistent focus contour; editing must not cause fields to jump in size or position.
