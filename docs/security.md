# Libra security model (RC36)

Libra is a single-user local Linux application, not a network service. Its HTTP listener binds to IPv4 loopback; every GET, HEAD and POST requires the expected Host and a live reverse TCP four-tuple in /proc/net/tcp owned by the server's real/effective UID. Missing, ambiguous, non-established, non-local or unmapped/overflow identity evidence is denied. Requests that mutate state additionally require the exact Origin and per-process CSRF token. Browser CSP and cross-site checks provide defense in depth.

This is Linux socket-owner isolation, not a general authentication protocol. Processes running as the same UID (including browser extensions), root, privileged networking, socket descriptors intentionally shared by the owner, and arbitrary concurrent filesystem/mount mutations are outside the isolation boundary. Do not reverse-proxy the application, run it as a shared account or expose its port to other machines. It requires a working /proc/net/tcp and /proc/sys/kernel/overflowuid; unsupported configurations fail closed. No URL credential or new browser profile is used.

Data and backup archives are local and unencrypted; protect account permissions and backups. PDF.js and external readers are trusted dependencies. Optional AI outline recognition sends the explicitly selected rendered pages to Codex only after explicit consent; it is not an OS-level confidentiality sandbox. Local OCR uses Poppler/Tesseract. Use only trusted source archives and independently obtained SHA-256; a manifest is not a signature.

Mount protection checks a consistent static Linux topology and visible mount IDs, not persistent filesystem UUID authentication. Recovery requires original HOME/XDG paths and a stable mount namespace. Never delete or edit a pending transaction journal to bypass refusal.

Report suspected issues without publishing private content, source books, tokens, backups or raw audit indexes. Stable release remains on HOLD.
