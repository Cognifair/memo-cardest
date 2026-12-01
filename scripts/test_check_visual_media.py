"""Run browser coverage with MEMO_VISUAL_MEDIA_E2E set to a NEW output directory.

With MARKJI_PREVIEW_CACHE set to a validated offline cache, run:
python -B -m unittest discover -s scripts -p test_check_visual_media.py
The tests take screenshots but do not generate a human/AI visual receipt.
"""
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

import change_journal as cj
import check_api_visual as api
import check_txt_visual as gate
import test_check_api_visual as fixtures


def image_report():
    ref = dict(card=1, value="diagram", side="back", imageIndex=0)
    check = dict(ref, kind="image_origin_unverified", officialStatus="not_checked", imageSha256="a" * 64)
    return {"clientChecks": [check], "mediaReferences": [ref]}


def image_segment(start, end):
    location = dict(image_report()["clientChecks"][0], imageTop=110, imageBottom=230, clipped=False)
    return dict(top=0, bottom=300, coveredFrom=start, coveredTo=end,
                regions=[dict(side="back")], imageCapture="decode_then_paint",
                imageLocations=[location], pngSha256=hex(end)[2:].ljust(64, "0"))


def swatch(height, width=240):
    def chunk(kind, payload):
        return (struct.pack(">I", len(payload)) + kind + payload
                + struct.pack(">I", zlib.crc32(kind + payload)))
    colors = (b"\x0do\x69", b"\xf4\xc0\x61", b"\x2f\x51\x91")
    body = b"".join(b"\0" + colors[3 * y // height] * width for y in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(body)) + chunk(b"IEND", b""))


class VisualMediaTests(unittest.TestCase):
    def test_unknowns_do_not_move_to_client_scope_and_images_require_matching_refs(self):
        self.assertEqual(len(gate.client_scope(image_report())[1]), 1)
        for field, value in (("kind", "image_layout_unverified"), ("officialStatus", "pass"),
                             ("imageIndex", 1), ("side", "front")):
            with self.subTest(field=field), self.assertRaises(gate.GateError):
                report = image_report()
                report["clientChecks"][0][field] = value
                gate.client_scope(report)
        with self.assertRaises(gate.GateError):
            report = image_report()
            report["clientChecks"].append(report["clientChecks"][0])
            gate.client_scope(report)

    def test_media_segments_bind_bounds_hash_state_and_paint(self):
        check = image_report()["clientChecks"][0]
        first, second = image_segment(0, 160), image_segment(140, 300)
        result = gate.image_evidence(check, [first, second])
        self.assertEqual(result["png_sha256"], [p["pngSha256"] for p in (first, second)])
        for field, value in (("imageTop", 111), ("clipped", True), ("imageSha256", "b" * 64),
                             ("state", "hidden"), ("value", "other")):
            with self.subTest(field=field), self.assertRaises(gate.GateError):
                part = image_segment(140, 300)
                part["imageLocations"][0][field] = value
                gate.image_evidence(check, [first, part])
        for part in (image_segment(161, 300), dict(second, imageCapture=None), dict(second, regions=[])):
            with self.assertRaises(gate.GateError):
                gate.image_evidence(check, [first, part])

    def test_receipt_demands_observation_and_current_image_segments(self):
        media = gate.image_evidence(image_report()["clientChecks"][0],
                                    [image_segment(0, 160), image_segment(140, 300)])
        pngs = media["png_sha256"]
        queue = [dict(card=1, sides=["front", "back"], png_sha256=pngs, media=[media])]
        card = dict(card=1, verdict="pass", front="question", back="answer", seen_png_sha256=pngs)
        report = dict(schema=1, txt_sha256="txt", plan_sha256="plan", report_sha256="report",
                      web_paste_sha256="paste", cards=[card], self_errors_found=False, feedback=[])
        with tempfile.TemporaryDirectory() as tmp:
            receipt = Path(tmp) / "review.json"

            def verify():
                cj.save(receipt, report)
                gate.verify_review(receipt, queue, "txt", "plan", "report", "paste")

            with self.assertRaises(gate.GateError):
                verify()
            for broken in (dict(media, observation=""), dict(media, observation="完整", png_sha256=pngs[:1]),
                           dict(media, observation="完整", image_sha256="b" * 64)):
                card["media"] = [broken]
                with self.assertRaises(gate.GateError):
                    verify()
            card["media"] = [dict(media, observation="头尾两段可见")]
            verify()

    @unittest.skipUnless(os.environ.get("MEMO_VISUAL_MEDIA_E2E"), "requires pinned official cache and Chrome")
    def test_real_official_choice_and_api_readback_media(self):
        root = Path(os.environ["MEMO_VISUAL_MEDIA_E2E"]).resolve()
        root.mkdir(parents=True, exist_ok=False)
        (root / "normal.png").write_bytes(swatch(90))
        (root / "tall.png").write_bytes(swatch(1100))
        (root / "broken.png").write_bytes(b"not a raster")
        normal_id = "mkjf_.normal.fixture"
        refs = {normal_id: "normal.png", "tall": "tall.png"}

        def save_manifest(name, items):
            path = root / f"{name}.json"
            cj.save(path, dict(schema=1, images=items))
            return path

        # Existing local assets may have a large inventory. No unused file is required.
        manifest = save_manifest("images", dict(refs, **{f"unused-{i}": "not-present.png" for i in range(850)}))
        journal, reads, plan = (root / n for n in ("journal.json", "get.json", "plan.json"))
        choice = ("哪项可被 2 整除？\n[Choice#single,fixed#\n* 2\n- 3\n]\n---\n解析：2 可以。"
                  f"\n[Pic#ID/{normal_id}#]")
        long = "长图与公式\n---\n[E##a===b]\n[Pic#ID/tall#]\n长图后面的正文。"
        cj.save(plan, dict(schema=1, cards=[
            dict(card=1, key="choice", chapter=api.CHAPTER, source_ref="合成选择题与三色背图",
                 front=["哪项可被", "* 2", "- 3"], back=["解析：2 可以。", f"[Pic#ID/{normal_id}#]"]),
            dict(card=2, key="long", chapter=api.CHAPTER, source_ref="合成长图与公式",
                 front=["长图与公式"], back=["[E##a===b]", "[Pic#ID/tall#]", "长图后面的正文。"]),
        ]))
        fixtures.ApiVisualTests.write(journal, reads, [("choice", None, fixtures.card(1, choice)),
                                                       ("long", None, fixtures.card(2, long))])
        base = ["--journal", str(journal), "--snapshots", str(reads), "--plan", str(plan)]

        def run(command, *extra):
            p = subprocess.run([sys.executable, "-B", str(Path(api.__file__)), command, *base, *map(str, extra)],
                               capture_output=True, encoding="utf-8", timeout=90)
            self.assertTrue(p.stdout.strip(), p.stderr)
            return p.returncode, json.loads(p.stdout)

        def capture(name, mapping=None):
            return run("capture", "--offline", "--jobs", "2", "--width", "375", "--output", root / name,
                       *(["--media-manifest", mapping] if mapping is not None else []))

        code, missing = capture("no-map")
        self.assertEqual((code, missing["status"], missing["media_ids_needing_evidence"]), (3, "unverified", 2), missing)
        self.assertEqual({f["value"] for f in missing["triage"]}, set(refs))
        broken = save_manifest("broken", {normal_id: "broken.png", "tall": "not-present.png"})
        code, bad = capture("bad-map", broken)
        self.assertEqual((code, bad["status"]), (2, "block"), bad)
        self.assertEqual({f["imageFailureCause"] for f in bad["triage"] if f["kind"] == "local_image_failed"},
                         {"mapped_file_missing", "component_load_error"})
        code, good = capture("good", manifest)
        self.assertEqual((code, good["status"]), (3, "awaiting_visual_review"), good)
        self.assertEqual(good["client_checks_not_checked"], dict(choice_interaction_unverified=1, image_origin_unverified=2))
        small, tall = [q["media"][0] for q in good["queue"]]
        self.assertEqual(small["image_sha256"], hashlib.sha256(swatch(90)).hexdigest())
        self.assertEqual(tall["image_sha256"], hashlib.sha256(swatch(1100)).hexdigest())
        self.assertGreater(len(tall["png_sha256"]), 1)
        self.assertIn("source_tall", tall["layout_notes"])
        self.assertTrue(all(m["side"] == "back" for m in (small, tall)))
        cj.save(root / "capture-result.json", good)

        from deliver import reachable, start_preview
        painted = hashlib.sha256(json.dumps(
            sorted((m["id"], m["image_sha256"]) for m in (small, tall)),
            separators=(",", ":")).encode()).hexdigest()
        url, token = start_preview(Path(good["evidence_txt"]), good["txt_sha256"], root, manifest, painted)
        self.assertTrue(reachable(url, good["txt_sha256"], token, painted))
        self.assertFalse(reachable(url, good["txt_sha256"], token, "0" * 64))
