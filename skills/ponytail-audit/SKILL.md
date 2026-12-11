---
name: ponytail-audit
description: Quality audit of a module or whole repo covering bugs, security holes, what breaks at target scale, caller/sibling & DB index/FK mismatches, missing real-entrypoint tests, slow paths, and dead code to delete. Runs 3-hop topology & static AST/3D radar first, then outputs ranked plain-language findings without modifying code.
---

# ponytail-audit

Audit the target module or whole repo like the senior developer who just inherited it and will be paged when it breaks. Order of importance: correct, safe, holds under target load, tested at real entrypoints, fast, lean. One-shot report, changes no code.

## 1. Map first (Zero-Popup, 3-Hop Closure & Target Load)

- Audit what the user names: a folder, a package, a feature, or the whole repo. Nothing named: the whole repo.
- **House rules & dependency manifests first:** Read `AGENTS.md` / `CLAUDE.md` (if present), `.gemini-devkit.json` (`hooks.gate_cmds`), and true dependency manifests (`requirements*.txt`, `package.json`, `pyproject.toml`, `go.mod`, `Cargo.toml`) to verify repo invariants and minimum floor versions against actual API usage.
- **Run static 3-hop radar first (<0.3s, Zero Popups):** Run offline `dev_turbo.py audit-pack <targets...>` (`RequiresNetworkAccess: false`) and `dev_turbo.py debt` in Turn 1 to discover the 3-hop file closure and pre-scan AST/3D/UX anti-patterns (`ASYNC_BLOCKING_IO`, `SQL_IN_LOOP_N_PLUS_1`, `HOT_PATH_DDL`, `PY_BIGINT_BIT_PEEL_LOOP`, `THREE_SHARED_MATERIAL_CLONE_KEY`, `THREE_SLIDER_CLIPPING_CLEANUP`, `SHORTCUT_NO_TRIGGER`, `DEAD_FRONTEND_FILE`).
- **Enforce 3-Hop Closure (Entry -> Core -> Sink + Sibling Handlers + Migrations + Tests):**
  1. **Upstream Entry & Callers:** HTTP routers/controllers, auth guards, all callers (`dev_turbo.py trace <sym> --callers-only`) and their default arguments (e.g. `scope=None` silently bypassing batch preload).
  2. **Core Domain & Siblings:** Business state transitions, sibling UI/canvas handlers (`single` vs `multi` move, `pointermove` per-frame vs `pointerup` drop-only), Three.js/WebGL material cloning & rest-pose bounds.
  3. **Downstream Sinks, Indexes & FKs:** External provider limits, migration index **leading columns** vs rewritten `WHERE`/`IN`/JSONB queries, non-deferrable PostgreSQL FK write ordering, and repo boundary scripts (`hooks.gate_cmds`).
  4. **Real-Entrypoint Tests & Doc Paths:** Check whether existing tests hit real production entrypoints (vs helper-only or unconstrained mock sessions) and run `dev_turbo.py check-docs` on relevant `docs/design/*.md`.
- **State Target Load ($N_{\text{target}}$):** Determine expected production scale (`500` concurrent users, `5k–20k` graph nodes, `150` ops/machine, `300` canvas wires, `120` 3D devices) and judge algorithms at **$N_{\text{target}}$**, never toy `N=10..500` micro-inputs.

## 2. Look for

1. **Bug & caller/sibling skew:** Wrong result, crash, default-arg fast-path bypass in production callers, optimization flag wired to wrong event phase (`pointerup` treated as `pointermove`), sibling entrypoint left unpatched, shared 3D material cloned by `material.uuid` without `partId`, or rest-pose bounds recomputed on already-exploded meshes.
2. **Risk, FK/boundary & manifest floor skew:** Injection/auth holes, parent-ID remap updating child FKs before parent row exists, cross-module imports violating boundary gates, or code calling newer library APIs while `requirements*.txt` / `package.json` allows an older floor version.
3. **Scale & index reality:** Async blocking I/O, N+1 SQL in loops, Python big-int bit-peeling loops (`while m: m & -m`) at `V >= 1,000`, unpruned $O(N^2)$ solver arcs, queries missing migration index leading columns or `.limit(...)`, or `useEffect` cleanups resetting WebGL `clippingPlanes` / `needsUpdate = true` per slider frame.
4. **Missing or substitute test:** Risky logic or spec DoD clauses tested only via low-level helpers or unconstrained mock sessions instead of real entrypoints with FK enforcement.
5. **Speed & Lean:** Major slowdowns at $N_{\text{target}}$, `0`-import dead files, triggerless `shortcut:` comments, duplicate sibling loops, and `>1000`-line monoliths.

## 3. Verify before reporting

- Every finding requires a concrete failure case and direct slice verification (never echo static radar hits blindly). Run offline repo gate scripts (`RequiresNetworkAccess: false`) when available to confirm boundary/doc/manifest facts.
- A `shortcut:` comment naming both its ceiling and upgrade trigger is an intentional decision unless expected load already exceeds that ceiling.

## 4. Output

Clear, simple language matching the user's query language. Open with 2–3 sentences stating what the audited scope does and the target load ($N_{\text{target}}$) assumed.

Group findings into **Must fix**, **Should fix**, and **Nice to have** (skip empty groups), numbered continuously (`1.` to `<= 20.`). Each finding has four concise parts (`path:Lstart-end`): **What this is**, **Problem**, **Fix**, and **If we skip it**.

Close with:
- Overall judgment (one line),
- Lean savings (`-<N> lines, -<M> dependencies possible.`) when applicable,
- Not checked (parts not read or not executable offline).
