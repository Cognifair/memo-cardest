"""API update coverage: freeze original inventory, review exact candidate, fail closed."""
import re
from pathlib import Path


def need(condition, code):
    if not condition:
        raise ValueError(f"content_gate_{code}")


def text(value):
    return isinstance(value, str) and bool(value.strip())


def compact(value):
    return " ".join(value.split())


def inventory(plan, sources):
    """Validate source-side coverage before any candidate is available."""
    coverage = plan.get("content_coverage")
    need(isinstance(coverage, dict) and set(coverage) == set(sources), "source_inventory_required")
    units, requirements = {}, {}
    for source_id, source in sources.items():
        rows = coverage[source_id]
        need(isinstance(rows, list) and rows, f"source_units_required:{source_id}")
        path = Path(source["path"])
        # Never replace this inventory with an OCR export. Other formats need original visual review.
        lines = path.read_text(encoding="utf-8-sig").splitlines() if path.suffix.lower() in (
            ".txt", ".md", ".markdown") else None
        last = 0
        for row in rows:
            need(isinstance(row, dict) and text(row.get("id")), "unit_id_required")
            unit = row["id"]
            need(unit not in units and text(row.get("locator")) and text(row.get("excerpt")),
                 f"source_locator_or_excerpt_invalid:{unit}")
            units[unit] = row
            if lines is not None:
                start, end = row.get("start_line"), row.get("end_line")
                need(type(start) is int and type(end) is int and last < start <= end <= len(lines)
                     and not any(s.strip() for s in lines[last:start - 1]),
                     f"original_text_missing_or_overlap:{unit}")
                need(compact(row["excerpt"]) == compact("\n".join(lines[start - 1:end])),
                     f"original_excerpt_incomplete:{unit}")
                last = end
            status, entries = row.get("status"), row.get("requirements")
            need(isinstance(entries, list) and status in ("required", "excluded"),
                 f"unresolved_source_unit:{unit}")
            if status == "excluded":
                need(not entries and text(row.get("exclusion_basis")), f"exclusion_without_basis:{unit}")
                continue
            need(entries, f"required_unit_has_no_requirements:{unit}")
            for req in entries:
                need(isinstance(req, dict) and text(req.get("id")), f"invalid_requirement:{unit}")
                key, kind = req["id"], req.get("kind")
                need(key not in requirements and text(req.get("card_key")) and text(req.get("expected"))
                     and kind in ("verbatim", "meaning", "chapter"),
                     f"invalid_or_unsupported_requirement:{key}")
                if kind in ("verbatim", "meaning"):
                    need(req.get("side") in ("front", "back"), f"side_required:{key}")
                if kind == "verbatim":
                    need(compact(req["expected"]) in compact(row["excerpt"]),
                         f"verbatim_not_in_source:{key}")
                requirements[key] = req
        if lines is not None:
            need(not any(s.strip() for s in lines[last:]), f"original_text_tail_missing:{source_id}")
    need(requirements, "no_required_content")
    return units, requirements


def binding_basis(state, plan_sha):
    from api_batch_gate import identity
    return {"plan_sha256": plan_sha, "candidate_sha256": identity(state)}


def review(state, plan, basis, sources, receipt):
    """Text checks are deterministic; meaning/association is an explicit reviewer judgment."""
    units, requirements = inventory(plan, sources)
    need(isinstance(receipt, dict) and receipt.get("schema") == 1 and text(receipt.get("reviewer"))
         and all(receipt.get(k) == v for k, v in binding_basis(state, basis["plan_sha256"]).items()),
         "receipt_missing_or_stale")
    source_checks, item_checks = receipt.get("source_units"), receipt.get("requirements")
    need(isinstance(source_checks, dict) and set(source_checks) == set(units),
         "source_rescan_scope_mismatch")
    for unit, row in units.items():
        check = source_checks[unit]
        need(isinstance(check, dict) and check.get("verdict") == row["status"]
             and text(check.get("observation")), f"source_rescan_not_passed:{unit}")
    need(isinstance(item_checks, dict) and set(item_checks) == set(requirements),
         "requirement_review_scope_mismatch")
    items = {item["key"]: item["expected"] for item in state["items"]}
    required_cards = {req["card_key"] for req in requirements.values() if req["kind"] != "chapter"}
    need(required_cards == set(items), "unmapped_candidate_cards")
    card_checks = receipt.get("cards")
    need(isinstance(card_checks, dict) and set(card_checks) == set(items), "candidate_review_scope_mismatch")
    sides = {}
    for key, item in items.items():
        check = card_checks[key]
        need(isinstance(check, dict) and check.get("verdict") == "pass" and text(check.get("observation")),
             f"candidate_not_passed:{key}")
        pieces = re.split(r"(?m)^[ \t]*---[ \t]*\r?$", item["content"], maxsplit=1)
        sides[key] = dict(front=pieces[0], back=pieces[1] if len(pieces) == 2 else "")
    for key, req in requirements.items():
        check = item_checks[key]
        target, kind = req["card_key"], req["kind"]
        need(target in items and isinstance(check, dict) and check.get("verdict") == "pass"
             and check.get("card_key") == target and text(check.get("observation")),
             f"requirement_not_passed:{key}")
        if kind == "chapter":
            need(items[target]["chapter_id"] == req["expected"], f"wrong_chapter:{key}")
            continue
        actual = sides[target][req["side"]]
        observed = req["expected"] if kind == "verbatim" else check.get("observed_text")
        need(text(observed) and compact(observed) in compact(actual), f"required_text_missing:{key}")
