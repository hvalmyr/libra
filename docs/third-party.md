# Third-party inventory — RC35

Libra's original code is licensed under the MIT License (see ../LICENSE). This inventory records separate third-party licensing boundaries; it is not legal clearance of every dependency or approval of public release.

| Component | Distribution boundary | License / evidence |
| --- | --- | --- |
| Mozilla PDF.js 5.4.149 generic release | Included in local bundle from supplied official archive; not committed | Apache-2.0; official LICENSE retained, NOTICE retained if supplied. https://github.com/mozilla/pdf.js/tree/v5.4.149 |
| Bootstrap Icons | Adapted inline SVG outlines in app/core.js | MIT; existing copyright and permission notice in source. https://github.com/twbs/icons |
| Python standard library, Tk/Tcl, SQLite | System runtime; not bundled | Separately distributed; review provider notices if ever bundling them |
| Chromium-family browsers, xdg-utils | System runtime; not bundled | Browser and system-package licensing remains with provider |
| Poppler and Tesseract | Optional external programs; not bundled | Review licenses before redistributing binaries |
| MCP and pypdf | Optional separate development/MCP environment; not bundled by tools/build_bundle.py | Review exact versions and transitive dependencies before redistribution |
| Experimental outline engines and their dependencies | Optional research tools; excluded from release bundle | Separate license and model-weight review; unverified Chapter Segmentation requires explicit opt-in |

The existing bundle allowlist excludes tools, tests, Git metadata and user data. The bundle allowlist includes the MIT license and this third-party inventory; both are required and covered by the bundle manifest. PDF.js and Bootstrap Icons retain their respective notices. The release builder preserves PDF.js license files and hashes the shipped files; hashes are not signatures.

Owner decision: MIT for Libra. Stable distribution still requires history/privacy clearance, physical acceptance, third-party notice review and explicit publication approval. No stable tag or public package is authorized by the license decision alone.
