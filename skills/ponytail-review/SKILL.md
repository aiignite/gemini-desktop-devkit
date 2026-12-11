---
name: ponytail-review
description: Quality review of a diff, branch, or PR checking logic, caller/sibling parity, DB index & non-deferrable FK safety, manifest floor versions, target-scale performance, real-entrypoint tests, and dead or bloated code. Reads connected 3-hop code beyond the diff and explains ranked findings in plain language without modifying code.
---

# ponytail-review

Review a change like the senior developer who will be paged when it breaks. Order of importance: correct, safe, holds under target load, tested at real entrypoints, fast, lean. Lists findings in full, changes no code.

## 1. Understand the Diff & Connected 3-Hop Code

- Inspect what the user names (or uncommitted changes via `git --no-ext-diff diff`, falling back to last commit).
- Read beyond the diff into connected 3-hop code:
  1. **Every production caller** (`dev_turbo.py trace <symbol> --callers-only`) and what default arguments they pass (`None` defaults bypassing new fast paths).
  2. **Sibling handlers** performing the same domain operation (single-item move vs multi-select move; direct HTTP route vs background batch service) and actual upstream event timing (`pointerup` drop-only vs `pointermove` live-frame).
  3. **Migrations, FKs, boundaries & manifests**: Existing migration index **leading columns** vs rewritten `WHERE`/`IN`/JSONB queries, non-deferrable PostgreSQL FK write order, `.gemini-devkit.json` `hooks.gate_cmds` boundary checks, Markdown doc path validity (`dev_turbo.py check-docs`), and `requirements*.txt` / `package.json` floor versions vs called APIs.
- Determine the expected **target load ($N_{\text{target}}$)** from the spec/README/config and evaluate performance at $N_{\text{target}}$ (never trusting toy `N=10..500` micro-tests alone). State the assumed load upfront.

## 2. Look For

1. **Bug & caller/sibling mismatch:** Wrong result, missed edge case, default-arg fast-path bypass, sibling handler left unpatched, frame-budget bypass wired to `pointerup` instead of `pointermove`, 3D shared material cloned by `material.uuid` without `partId`, or rest-pose bounds recomputed on deformed/exploded meshes.
2. **Risk, FK/boundary & manifest floor skew:** Auth/injection holes, updating child FKs before inserting parent rows on non-deferrable FKs, cross-module boundary violations, or calling newer library APIs while `requirements*.txt` permits an older incompatible floor version.
3. **Scale & index reality:** Async blocking I/O, per-item SQL loops, Python big-int bit-peeling (`while m: m & -m`) at bit-widths `> 1,000`, unpruned $O(N^2)$ solver arcs, queries missing migration index leading columns or `.limit(...)`, or `useEffect` cleanups resetting WebGL `clippingPlanes` / `needsUpdate = true` on every slider tick.
4. **Missing or substitute test & spec drift:** Spec DoD clauses tested only via low-level helpers or unconstrained mock sessions instead of real production entrypoints; specs marked `implemented` while citing broken file paths or failing repo gates.
5. **Speed & Lean:** Big slowdowns at $N_{\text{target}}$, dead flags/branches, duplicate loops across siblings, and triggerless `shortcut:` comments.

## 3. Verify Before Reporting

- Confirm every finding against live slices and quick offline checks (`RequiresNetworkAccess: false`: `dev_turbo.py verify`, `dev_turbo.py check-docs`, `dev_turbo.py debt`). Every finding must state a concrete failure scenario.

## 4. Output

Plain, concise language matching the user's query language. Start with what the change does (2–3 sentences) and the target load ($N_{\text{target}}$) assumed.

Group findings into **Must fix**, **Should fix**, and **Nice to have** (skip empty groups), numbered continuously (`1.`, `2.`, ...). Each finding includes (`path:Lstart-end`): **What this is**, **Problem**, **Fix**, and **If we skip it**.

End with:
- `Verdict: Ship.` or `Verdict: fix <numbers> first.`
- `Lean: -<N> lines possible.` (when applicable)
- `Not checked:` one line if anything could not be verified offline.
