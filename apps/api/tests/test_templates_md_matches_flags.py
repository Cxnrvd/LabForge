"""TEMPLATES.md and the schema templates' experimental flags must agree.

TEMPLATES.md is the human-readable source for which templates are supported
and which are experimental. The LabConfig.experimental flag in each
packages/schema/templates/*.json is the machine-readable copy the gallery,
the API and the build code act on. If one says supported and the other says
experimental, something has drifted; this test fails loud rather than quiet.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
TEMPLATES_MD = REPO_ROOT / "TEMPLATES.md"
TEMPLATES_DIR = REPO_ROOT / "packages" / "schema" / "templates"


def _md_flags() -> dict[str, bool]:
    """Parse TEMPLATES.md's table: map template id -> is_experimental.

    A row's Verdict column is "experimental" (case-insensitive) if the
    template is shipped experimental. Anything else counts as supported.
    """
    text = TEMPLATES_MD.read_text(encoding="utf-8")
    out: dict[str, bool] = {}
    # Rows start with `| <id> | ... | <verdict> |`. The id in column 1 has no spaces.
    row = re.compile(r"^\|\s*([a-z0-9-]+)\s*\|.*\|\s*([^|]+?)\s*\|\s*$", re.MULTILINE)
    for m in row.finditer(text):
        tid, verdict = m.group(1), m.group(2).lower()
        # Skip the header row ("| ID | ... |") and the separator row
        # ("|---|---|...|"), which both match the same shape.
        if tid in {"id"} or set(tid) <= {"-"}:
            continue
        # Treat any verdict containing the word "experimental" as experimental.
        out[tid] = "experimental" in verdict
    return out


def _json_flags() -> dict[str, bool]:
    out: dict[str, bool] = {}
    for p in sorted(TEMPLATES_DIR.glob("*.json")):
        if p.name.startswith("._"):
            continue
        data = json.loads(p.read_text(encoding="utf-8"))
        out[p.stem] = bool(data.get("experimental", False))
    return out


def test_templates_md_and_json_agree_on_experimental_flag():
    md = _md_flags()
    js = _json_flags()
    only_md = set(md) - set(js)
    only_js = set(js) - set(md)
    assert not only_md, f"TEMPLATES.md has rows for templates with no JSON file: {sorted(only_md)}"
    assert not only_js, f"Templates have no row in TEMPLATES.md: {sorted(only_js)}"
    mismatches = {t: (md[t], js[t]) for t in md if md[t] != js[t]}
    assert not mismatches, (
        "TEMPLATES.md verdict and template JSON 'experimental' disagree. "
        "Each entry is {template_id: (md_experimental, json_experimental)}: "
        f"{mismatches}"
    )


def test_every_experimental_template_has_a_reason():
    for p in sorted(TEMPLATES_DIR.glob("*.json")):
        if p.name.startswith("._"):
            continue
        data = json.loads(p.read_text(encoding="utf-8"))
        if data.get("experimental", False):
            reason = data.get("experimental_reason")
            assert isinstance(reason, str) and reason.strip(), (
                f"{p.stem}: experimental=true with no non-empty experimental_reason"
            )


def test_experimental_reasons_are_written_for_users_not_engineers():
    """The reason text shows in the gallery preview. Keep it in plain English:
    no S-numbers (``S48``), commit hashes (``1cf59c6``, ``f04541f``), Vagrant
    or Windows exit codes (``267014``, ``VERR_NEM_VM_CREATE_FAILED``), plugin
    or error names (``vagrant-vmware-desktop``, ``dhcplease``). The technical
    detail belongs in TEMPLATES.md, not in the reason text.
    """
    import re

    # Each entry: (regex, label). Case-sensitive except where noted.
    forbidden = [
        (re.compile(r"\bS\d+\b"), "S-number (e.g. S48)"),
        # 7+ hex chars in a row: git short-sha and up.
        (re.compile(r"\b[0-9a-f]{7,40}\b"), "commit hash"),
        (re.compile(r"\bVERR_[A-Z_]+"), "VirtualBox error code (VERR_...)"),
        # Standalone 5-6 digit exit codes (267014 and the like). A year or a
        # byte count in the hundreds is allowed; the 5-6 digit window hits
        # Vagrant / Windows exit codes without false positives on anything
        # in these reasons today.
        (re.compile(r"\bexit(?:\s+code)?\s+\d{5,6}\b", re.IGNORECASE),
         "exit code (exit NNNNN)"),
        (re.compile(r"\b\d{5,6}\b"), "5-6 digit number (likely an exit code)"),
        (re.compile(r"vagrant-vmware-desktop", re.IGNORECASE),
         "plugin name (vagrant-vmware-desktop)"),
        (re.compile(r"\bdhcplease\b", re.IGNORECASE), "plugin-internal term (dhcplease)"),
        (re.compile(r"\bprovisioner-complete\b", re.IGNORECASE),
         "internal state name (provisioner-complete)"),
        (re.compile(r"NAT pinning", re.IGNORECASE),
         "internal workaround name (NAT pinning)"),
    ]

    problems: list[str] = []
    for p in sorted(TEMPLATES_DIR.glob("*.json")):
        if p.name.startswith("._"):
            continue
        data = json.loads(p.read_text(encoding="utf-8"))
        reason = data.get("experimental_reason") or ""
        if not reason:
            continue
        for rx, label in forbidden:
            hit = rx.search(reason)
            if hit:
                problems.append(f"{p.stem}: reason contains {label}: {hit.group(0)!r}")
    assert not problems, (
        "experimental_reason text must be written for users; the technical "
        "detail belongs in TEMPLATES.md. Problems:\n  " + "\n  ".join(problems)
    )


# --- README supported-list agreement ---

README = REPO_ROOT / "README.md"


def _readme_supported_block() -> list[str]:
    """Return the template ids listed under the Supported block in README.md.

    The block lives between the "**Supported** templates have passed" line
    and the "All 26 bundled templates are supported" paragraph. Rows are markdown bullets
    beginning with ``- `` then a backtick-quoted id.
    """
    import re
    text = README.read_text(encoding="utf-8")
    m = re.search(
        r"\*\*Supported\*\* templates are.*?\n(.*?)\nAll \d+ bundled templates are supported",
        text,
        flags=re.DOTALL,
    )
    assert m, "README.md Supported block not found"
    ids: list[str] = []
    for line in m.group(1).splitlines():
        hit = re.match(r"-\s+`([a-z0-9-]+)`", line.strip())
        if hit:
            ids.append(hit.group(1))
    return ids


def test_readme_supported_list_matches_schema_flags():
    readme = set(_readme_supported_block())
    not_experimental_in_schema = {
        t for t, exp in _json_flags().items() if not exp
    }
    assert readme == not_experimental_in_schema, (
        "README.md Supported block and schema experimental flags disagree. "
        f"Only in README: {sorted(readme - not_experimental_in_schema)}. "
        f"Only supported in schema: {sorted(not_experimental_in_schema - readme)}."
    )
