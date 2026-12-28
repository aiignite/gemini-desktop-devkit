#!/usr/bin/env python3
"""
skill_packager.py — Strict Gemini.app UploadSkill validator & .zip packager.

Validates every skill folder against Gemini.app's real UploadSkill constraints:
  1. Root of skill folder must contain `SKILL.md`
  2. `SKILL.md` must begin with `---` and have a closing `---` YAML frontmatter delimiter
  3. Frontmatter must define `name` (strict kebab-case: ^[a-z0-9]+(?:-[a-z0-9]+)*$)
  4. Folder name must exactly match `name` in `SKILL.md`
  5. Frontmatter must define non-empty `description` (<= 500 chars to avoid DescriptionTooLong)
  6. Instruction body after closing `---` must be non-empty

Outputs standard `.zip` archives under `dist/skills/<name>.zip`, a machine-readable
`manifest.json`, and a fallback `bootstrap_prompt.md` for chat-based `skills:save_skill`.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import re
import zipfile
from dataclasses import dataclass, field
from typing import Any

KEBAB_CASE_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MAX_DESCRIPTION_LEN = 500


@dataclass
class SkillValidationResult:
    folder_name: str
    skill_dir: pathlib.Path
    ok: bool
    name: str = ""
    description: str = ""
    body_chars: int = 0
    errors: list[str] = field(default_factory=list)


def _parse_frontmatter(raw: str) -> tuple[dict[str, str], str, list[str]]:
    errors: list[str] = []
    lines = raw.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, "", ["SKILL.md does not start with opening frontmatter delimiter '---'"]
    close_idx = -1
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            close_idx = i
            break
    if close_idx == -1:
        return {}, "", ["SKILL.md frontmatter does not have a closing delimiter '---'"]

    meta: dict[str, str] = {}
    current_key = ""
    block_mode = ""  # "", ">", "|"
    for ln in lines[1:close_idx]:
        stripped = ln.strip()
        if not stripped or stripped.startswith("#"):
            continue
        is_indented = ln[:1] in (" ", "\t")
        if is_indented and current_key:
            if stripped.startswith("- "):
                item_val = stripped[2:].strip().strip("'\"")
                prev = meta.get(current_key, "")
                meta[current_key] = f"{prev}, {item_val}".strip(", ") if prev else item_val
            else:
                sep = "\n" if block_mode == "|" else " "
                prev = meta.get(current_key, "")
                meta[current_key] = f"{prev}{sep}{stripped}".strip() if prev else stripped
            continue

        if ":" not in stripped:
            errors.append(f"Malformed frontmatter line: {ln!r}")
            current_key = ""
            block_mode = ""
            continue
        k, v = stripped.split(":", 1)
        current_key = k.strip()
        val_clean = v.strip()
        if val_clean in (">", "|", ">-", "|-"):
            block_mode = "|" if val_clean.startswith("|") else ">"
            meta[current_key] = ""
        else:
            block_mode = ""
            meta[current_key] = val_clean.strip("'\"")

    body = "\n".join(lines[close_idx + 1 :]).strip()
    return meta, body, errors


def validate_skill_dir(skill_dir: pathlib.Path) -> SkillValidationResult:
    folder_name = skill_dir.name
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        return SkillValidationResult(
            folder_name=folder_name,
            skill_dir=skill_dir,
            ok=False,
            errors=["SKILL.md file is not found in the root of the folder"],
        )

    raw = skill_md.read_text("utf-8")
    meta, body, errors = _parse_frontmatter(raw)

    name = meta.get("name", "").strip()
    desc = meta.get("description", "").strip()

    if not name:
        errors.append("SKILL.md frontmatter is missing the required 'name' field")
    else:
        if not KEBAB_CASE_RE.match(name):
            errors.append(f"Skill name {name!r} is not formatted in kebab-case")
        if name != folder_name:
            errors.append(f"Folder name {folder_name!r} does not match SKILL.md name {name!r}")

    if not desc:
        errors.append("SKILL.md frontmatter is missing the required 'description' field")
    elif len(desc) > MAX_DESCRIPTION_LEN:
        errors.append(f"Skill description is too long ({len(desc)} > {MAX_DESCRIPTION_LEN} chars)")

    if not body:
        errors.append("SKILL.md has no instruction content after the frontmatter")

    return SkillValidationResult(
        folder_name=folder_name,
        skill_dir=skill_dir,
        ok=len(errors) == 0,
        name=name,
        description=desc,
        body_chars=len(body),
        errors=errors,
    )


def package_skills(
    skills_root: pathlib.Path,
    output_dir: pathlib.Path,
    only: list[str] | None = None,
) -> dict[str, Any]:
    """Validate and package all (or filtered) skills into Gemini.app-ready `.zip` files."""
    if not skills_root.is_dir():
        raise FileNotFoundError(f"Skills directory not found: {skills_root}")

    only_set = {s.strip() for s in (only or []) if s.strip()}
    output_dir.mkdir(parents=True, exist_ok=True)

    entries: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    skill_dirs = sorted(d for d in skills_root.iterdir() if d.is_dir() and not d.name.startswith("."))
    valid_names: set[str] = set()
    for sdir in skill_dirs:
        if only_set and sdir.name not in only_set:
            continue
        res = validate_skill_dir(sdir)
        if not res.ok:
            errors.append({"folder": res.folder_name, "errors": res.errors})
            continue

        valid_names.add(res.name)
        zip_path = output_dir / f"{res.name}.zip"
        bundled_files: list[str] = []
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for item in sorted(sdir.rglob("*")):
                if (
                    item.is_file()
                    and not item.name.startswith(".DS_Store")
                    and "__pycache__" not in item.parts
                    and item.suffix != ".pyc"
                ):
                    rel_posix = item.relative_to(sdir).as_posix()
                    bundled_files.append(rel_posix)
                    zf.write(item, arcname=f"{res.name}/{rel_posix}")

        sha256 = hashlib.sha256(zip_path.read_bytes()).hexdigest()[:16]
        entries.append(
            {
                "name": res.name,
                "description": res.description,
                "source_dir": str(sdir.resolve()),
                "skill_md": str((sdir / "SKILL.md").resolve()),
                "zip_path": str(zip_path.resolve()),
                "body_chars": res.body_chars,
                "files": bundled_files,
                "is_multifile": len(bundled_files) > 1,
                "sha256": sha256,
            }
        )

    if not only_set and not errors:
        for old_zip in output_dir.glob("*.zip"):
            if old_zip.stem not in valid_names:
                old_zip.unlink(missing_ok=True)

    manifest = {"ok": len(errors) == 0, "count": len(entries), "skills": entries, "errors": errors}
    (output_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", "utf-8")

    if entries:
        prompt_lines = [
            "# Gemini Desktop Skill Batch Registration & In-Place Update Prompt",
            "",
            "Register new skills or in-place replace existing skills in `Gemini.app`'s built-in skill storage using "
            "`skills:save_skill` (new; if `already_exists` is returned, confirm before overwriting) and "
            "`skills:update_skill` (in-place lossless replacement without deleting first):",
            "",
            "## Mandatory Dual-Plane Multi-File Sync Rules (`Mac -> Cloud skills/<name>/ -> skill_dir`)",
            "1. **Load Authoring Gate First**: Before calling `skills:save_skill` or `skills:update_skill`, load the "
            "built-in `skill-creator` / `skill-updater` authoring guide via `lookup_skills` (and read any existing target "
            "skill first before updating) so server guardrails permit skill writes.",
            "2. **Never Pass Mac Paths (`/Users/...`) to `skill_dir`**: `skill_dir` resolves on the **Cloud VM workspace "
            "filesystem**, not Mac paths, and Mac-connected parent sessions MUST NOT call Cloud `execute_bash`.",
            "3. **Single-file skills**: Read `SKILL.md` on Mac via `client:view_file`, then pass `content` to "
            "`skills:save_skill(content=...)` (new) or `skills:update_skill(name=..., content=...)` (in-place update).",
            "4. **Multi-file skills (`references/` or `scripts/`)**: Read every listed relative file under `source_dir` on "
            "Mac via `client:view_file` and mirror it into `<cloud_workspace>/skills/<name>/<rel_path>` via Cloud "
            "`write_to_file(Overwrite=True)` (or `client:view_file(AsUri=True)` -> `materialize_contrib` for binary/`>45 KB` "
            "files — zero `execute_bash`), then pass `skill_dir=\"<cloud_workspace>/skills/<name>\"` to `skills:save_skill` "
            "or `skills:update_skill` so all bundled `SKILL.md`, `references/`, and `scripts/` are preserved losslessly "
            "(never pass `content` on a multi-file skill, which drops bundled files).",
            "5. **Live Verification**: Call `lookup_skills` (plus `get_skill_resources` on multi-file `file_names`) to "
            "confirm persistence and report a concise status table.",
            "",
            "## Packaged Skills Inventory",
            "",
        ]
        for ent in entries:
            if ent.get("is_multifile"):
                rel_files = ", ".join(f"`{f}`" for f in ent["files"])
                prompt_lines.append(
                    f"- `{ent['name']}` (multi-file, {len(ent['files'])} files: {rel_files}): "
                    f"mirror from Mac `{ent['source_dir']}` to Cloud `skills/{ent['name']}/` -> register/update via `skill_dir`."
                )
            else:
                prompt_lines.append(
                    f"- `{ent['name']}` (single-file): read Mac `{ent['skill_md']}` -> register/update via `content`."
                )
        prompt_lines += [
            "",
            "---",
            "",
            "## Optional: Gemini.app Custom Instructions Auto-Routing Table",
            "",
            "Paste the compact table below into Gemini.app Custom Instructions to lock accurate auto-routing on ambiguous Chinese/English prompts:",
            "",
            "| Skill | Trigger & Boundary Summary |",
            "| :--- | :--- |",
        ]
        for ent in entries:
            desc_one = " ".join(str(ent["description"]).split())
            prompt_lines.append(f"| `{ent['name']}` | {desc_one} |")
        (output_dir / "bootstrap_prompt.md").write_text("\n".join(prompt_lines) + "\n", "utf-8")

    return manifest
