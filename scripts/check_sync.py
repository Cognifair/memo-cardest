"""Local installation audit. No network, automatic update, git writes or repairs."""
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

import check_updates

SKILL = "memo-cardest"
OLD = "memo-txt"
ERRORS = (SyntaxError, ValueError, KeyError, TypeError, AttributeError, OSError, subprocess.SubprocessError)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def files(path):
    # Use the same tracked + non-ignored set as the local synchronizer. Include new files.
    result = subprocess.run(["git", "--no-optional-locks", "-C", str(path),
                             "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
                            check=True, capture_output=True, timeout=30)
    names = sorted(set(result.stdout.decode("utf-8").split("\0")) - {""})
    hashes = {}
    for name in names:
        file = path / name
        if file.suffix == ".pyc" or "__pycache__" in file.parts or not file.exists():
            continue
        if file.resolve() != file.absolute() or not file.is_file():
            raise ValueError(f"unexpected link or non-file: {name}")
        hashes[name] = digest(file.read_bytes())
    return hashes


def metadata(path, members):
    name, version = check_updates.skill_metadata(path / "SKILL.md")
    info = json.loads((path / "version.json").read_bytes())
    if not version or name != path.name or info["id"] != name or info["version"] != version:
        raise ValueError("SKILL.md / version.json identity or version mismatch")
    cfg = check_updates.config(path)
    peers = {item["id"] for item in cfg["satellites"]}
    if peers != members - {name} or OLD in peers:
        raise ValueError("series inventory missing, inconsistent or contains retired TXT")
    display = (path / "agents/openai.yaml").read_text(encoding="utf-8-sig")
    title = (path / "SKILL.md").read_text(encoding="utf-8-sig")
    expected = "v" + version.replace("-beta", " Beta")
    for text, pattern in [(display, r"(?m)^\s*display_name:([^\n]+)"), (title, r"(?m)^# (.+)$")]:
        field = re.search(pattern, text)
        if not field or not field[1].strip().rstrip("\"'").endswith(expected):
            raise ValueError("display_name or title differs from " + version)
    return version


def active_txt(root):
    def fail(exc):
        raise exc
    for directory, dirs, names in os.walk(root, onerror=fail):
        dirs[:] = [d for d in dirs if d not in {".git", "__pycache__", "node_modules", ".pytest_cache"}]
        for name in names:
            if name.lower() != "skill.md":
                continue
            p = Path(directory) / name
            header = p.read_text(encoding="utf-8-sig", errors="replace").split("---", 2)
            if p.parent.name.lower() == OLD or (len(header) == 3 and re.search(
                    r"""(?im)^name:\s*["']?memo-txt["']?\s*(?:#.*)?$""", header[1])):
                yield str(p.relative_to(root))


# Match the shipped delegators without executing code from an installation under audit.
CLI = """
from pathlib import Path
import subprocess
import sys

def main(argv=None):
    target = Path(__file__).resolve().parents[2] / "memo-cardest/scripts/txt/cli.py"
    if not target.is_file():
        raise SystemExit("The adjacent MC4 skill must include its built-in TXT module.")
    return subprocess.call([sys.executable, "-B", str(target), *(sys.argv[1:] if argv is None else argv)])

if __name__ == "__main__":
    raise SystemExit(main())
"""
WRAPPER = """
import sys
from cli import main
if __name__ == "__main__":
    raise SystemExit(main([{command!r}, *sys.argv[1:]]))
"""
COMMANDS = {"finalize_txt": "validate", "lint_txt": "lint", "import_guide": "guide",
            "bulk_edit": "bulk-edit", "import_txt": "import-txt", "web_media": "web-media"}


def structure(source):
    tree = ast.parse(source)
    if ast.get_docstring(tree) is not None:
        tree.body.pop(0)
    return ast.dump(tree)


def legacy(root):
    retired = root / OLD
    if (retired / "agents/openai.yaml").exists():
        raise ValueError("standalone TXT UI entry still present")
    if not retired.exists():
        return "absent"
    entries = {"cli": CLI, **{k: WRAPPER.format(command=v) for k, v in COMMANDS.items()}}
    bad = []
    for name, expected in entries.items():
        path = retired / "scripts" / (name + ".py")
        if (not path.is_file() or path.resolve() != path
                or structure(path.read_text(encoding="utf-8-sig")) != structure(expected)):
            bad.append(name)
    if bad:
        raise ValueError("incorrect TXT delegation: " + ", ".join(bad))
    return "forwarded"


def audit(roots):
    roots = [p.expanduser().resolve() for p in roots]
    if len(roots) != 3 or len(set(roots)) != 3:
        raise ValueError("需要三个不同的技能根目录，首个为基线。")
    cfg = check_updates.config(roots[0] / SKILL)
    members = {SKILL, *(row["id"] for row in cfg["satellites"])}
    if OLD in members or not cfg.get("series_self"):
        raise ValueError("invalid MC4 baseline inventory")
    baseline, rows, errors = {}, [], []
    for i, root in enumerate(roots):
        row = dict(root=str(root), skills={})
        rows.append(row)
        try:
            row["active_txt"] = list(active_txt(root))
            if row["active_txt"]:
                raise ValueError("active TXT manifest: " + ", ".join(row["active_txt"]))
            row["legacy_txt"] = legacy(root)
            row["forwarded_commands"] = ["cli", *COMMANDS] if row["legacy_txt"] == "forwarded" else []
        except ERRORS as exc:
            errors.append(dict(root=str(root), skill=OLD, issue=str(exc)))
        for name in sorted(members):
            path = root / name
            try:
                if path.resolve() != path or not (path / ".git").exists():
                    raise ValueError("expected an independent local Git checkout")
                if name == SKILL:
                    for entry in ("scripts/mc4.py", "scripts/txt/cli.py"):
                        if not (path / entry).is_file():
                            errors.append(dict(root=str(root), skill=name, issue="missing " + entry))
                version = metadata(path, members)
                current = files(path)
                signature = digest(json.dumps(current, ensure_ascii=False, sort_keys=True,
                                              separators=(",", ":")).encode())
                row["skills"][name] = dict(version=version, files=len(current), sha256=signature)
                if not i:
                    baseline[name] = current
                elif name in baseline and current != baseline[name]:
                    original = baseline[name]
                    errors.append(dict(root=str(root), skill=name, issue="content_drift",
                                       missing=sorted(original.keys() - current.keys()),
                                       extra=sorted(current.keys() - original.keys()),
                                       changed=sorted(n for n in original.keys() & current.keys()
                                                      if current[n] != original[n])))
            except ERRORS as exc:
                errors.append(dict(root=str(root), skill=name, issue=str(exc)))
    states = [row.get("legacy_txt") for row in rows]
    if "forwarded" in states and "absent" in states:
        errors.append(dict(skill=OLD, issue="legacy command availability differs between roots"))
    return dict(schema=1, read_only=True, ok=not errors, roots=rows, errors=errors)


def main(roots):
    try:
        report = audit(roots or [Path.home() / name / "skills" for name in (".agents", ".codex", ".workbuddy")])
    except ERRORS as exc:
        report = dict(schema=1, read_only=True, ok=False, errors=[dict(issue=str(exc))])
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 2
