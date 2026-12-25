# Trust-Boundary Security, Streaming IO & Host Subprocess Rules (`gemini-code`)

Load this reference whenever implementing file uploads/downloads, ZIP/archive handling, installer/C/batch template generation, RBAC endpoints, AI/MCP tools, or desktop/CLI subprocess drivers.

1. **RBAC, Ownership, Locking & Baseline Enforcement**:
   - Attach `Depends(require_permission("<domain>", "<read|write>"))` on every REST route, set `writes_db=True` + write permissions on mutating AI tools, and enforce workstation-agent token authentication on mutating `/mcp` / WebSocket tunnel tool calls.
   - Verify resource ownership (`session.user_id` / `program_id` project membership) and query baseline status (`draft` vs. `released`/`approved`) directly from the database—never trust client-supplied status booleans.
   - Guard concurrent state transitions (e.g., bridge/workflow/claim updates) with row-level `SELECT ... FOR UPDATE` (`with_for_update()`).

2. **Eliminate RCE, Arbitrary File Write, ZipSlip & Injection**:
   - Use strict Pydantic schemas (ban raw `dict = Body(...)` pass-through). Never read executable paths or server output file paths from HTTP/tool inputs.
   - Validate every file read/write, snapshot restore, and archive member path with `target.resolve().is_relative_to(allowed_root.resolve())` BEFORE opening or extracting (never rely on `str(target).startswith(str(root))`, which sibling directories bypass).
   - Validate `server_url` (`^https?://[A-Za-z0-9._:-]+$`) before interpolating into `.bat`/`.ps1`/`.sh` templates (never trust raw `X-Forwarded-Host`), and validate C/batch identifiers and literals against strict character allowlists before code generation.
   - Pass long-lived workstation tokens exclusively in HTTP Headers (`X-Workstation-Agent-Token`), bind short-lived HMAC tokens strictly to a single `purpose` (`download` vs. `callback`, zero cross-purpose fallback), and enforce `expires_ts` on read.

3. **Constant-Memory Streaming & Non-Blocking Async**:
   - Stream large artifacts/bundles in `64 KB` / `4 MB` chunks to object/document storage using `.part` temp files + SHA-256 verification + `os.replace`—never put multi-MB Base64 or raw meshes inside PostgreSQL JSONB columns.
   - Tail growing solver logs via incremental file `seek(last_offset)` rather than `read_bytes()`, and offload sync CPU, `subprocess.run`, or Win32 process probes with `asyncio.to_thread`.

4. **Cross-Platform Subprocess & License Hygiene**:
   - In Windows-targeted agents, never call POSIX-only `os.killpg` or `["sh", "-c", ...]`; use cross-platform process-tree termination (`taskkill /F /T /PID` on Windows, process groups on POSIX).
   - Filter Win32 modal watchers by target PID/process name before sending `WM_CLOSE`, and in `finally:` blocks always invoke the vendor's graceful license-release hook (`disconnect`) **before** killing the process tree.
