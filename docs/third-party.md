# Third-party inventory — RC10

This inventory is not a grant of rights or legal approval. The project has no owner-approved license yet. Public visibility alone does not grant general permission to redistribute Libra.

| Component | Distribution boundary | License / evidence |
| --- | --- | --- |
| Mozilla PDF.js 5.4.149 generic release | Included in local bundle from supplied official archive; not committed | Apache-2.0; official LICENSE retained, NOTICE retained if supplied. https://github.com/mozilla/pdf.js/tree/v5.4.149 |
| Bootstrap Icons | Adapted inline SVG outlines in app/core.js | MIT; existing copyright and permission notice in source. https://github.com/twbs/icons |
| Python standard library, Tk/Tcl, SQLite | System runtime; not bundled | Separately distributed; review provider notices if ever bundling them |
| Chromium-family browsers, xdg-utils | System runtime; not bundled | Browser and system-package licensing remains with provider |
| Poppler and Tesseract | Optional external programs; not bundled | Review licenses before redistributing binaries |
| MCP and pypdf | Optional separate development/MCP environment; not bundled by tools/build_bundle.py | Review exact versions and transitive dependencies before redistribution |
| Experimental outline engines and their dependencies | Optional research tools; excluded from release bundle | Separate license and model-weight review; unverified Chapter Segmentation requires explicit opt-in |

The existing bundle allowlist excludes tools, tests, Git metadata and user data. The project license must be selected by the owner and the allowlist updated to include the final project license and third-party inventory before stable distribution. The release builder preserves PDF.js license files and hashes the shipped files; hashes are not signatures.

License options: MIT for permissive reuse; GPL-3.0 for reciprocal distribution obligations; or a proprietary license for more restricted redistribution. No option is selected in RC10.
