"""Local fixtures only: no Markji account or customer materials."""
from argparse import Namespace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch
import json
import os

import api_batch_gate as gate
import api_batch
import change_journal as cj
import check_txt_visual as visual
import check_api_visual as api
import deliver
import review_ledger as ledger
import readback_gate as rb
from test_api_batch_gate import setup, task_for, write_fixture


def synthetic_review(capture):
    cards = []
    for row in capture["queue"]:
        cards.append(dict(key=row["key"], fingerprint=row["fingerprint"], card=row["card"],
                          seen_png_sha256=row["png_sha256"], verdict="pass", front="synthetic question",
                          back="synthetic answer", source_observation="simulated source cross-check",
                          structure_observation="fixture question + answer", segments=["synthetic segment"]
                          * len(row["png_sha256"])))
    return dict(**capture["review_binding"], self_errors_found=False, feedback=[], cards=cards)


class V2Tests(TestCase):
    @skipUnless(os.environ.get("MEMO_API_PILOT_E2E"), "requires Chrome and offline official renderer")
    def test_prewrite_once_and_get_only_expansion(self):
        batch = Path(os.environ["MEMO_API_PILOT_E2E"]).with_name("v2-batch")
        batch.mkdir(parents=True)
        plan, frozen, journal = setup(batch)
        home = gate.stage(journal, plan, frozen)

        def step():
            out = {}
            api_batch.inspect(Namespace(batch=batch, offline=True, width=375, media_manifest=None,
                                        prewrite_report=None), out)
            return out["stage"]

        self.assertEqual(step(), "prewrite_capture")
        args = Namespace(command="capture", txt=home / "prewrite.txt", plan=home / "prewrite-plan.json",
                         member="pro", output=batch / "prewrite-shots", width=375, renderer=None,
                         offline=True, media_manifest=None)
        capture, code = visual.main(args)
        self.assertEqual((code, capture["status"]), (3, "awaiting_visual_review"), capture)
        self.assertEqual(step(), "prewrite_review")
        args.review = batch / "prewrite-review.json"
        gate.save_new(args.review, synthetic_review(capture))
        args.route, args.journal = "api-prewrite", journal
        self.assertEqual(step(), "prewrite_handoff")
        before, code = deliver.deliver(args)
        self.assertEqual(code, 0, before)
        self.assertEqual(step(), "pilot_write")
        args = Namespace(command="reconcile", journal=journal, pilot=True, output=batch / "exceptions",
                         width=375, offline=True, media_manifest=None, review=None, renderer=None)
        with task_for(journal) as task:
            write_fixture(task, "q1")
            self.assertEqual(step(), "pilot_readback")
            with patch("check_txt_visual.locate", side_effect=AssertionError("unexpected renderer")):
                result, code = api.main(args)
                self.assertEqual((code, result["matched"]), (0, 1))
                self.assertEqual(step(), "expand")
                write_fixture(task, "q2")
                args.pilot = False
                self.assertEqual(step(), "full_readback")
                result, code = api.main(args)
                self.assertEqual((code, result["matched"], result["postwrite_visual_cards"]), (0, 2, 0))
                self.assertEqual(step(), "handoff")
                with patch("deliver.start_preview", side_effect=AssertionError("already open")):
                    handoff, code = deliver.deliver(Namespace(route="api", journal=journal, media_manifest=None))
                self.assertEqual((code, handoff["preview_url"]), (0, before["preview_url"]))
                self.assertEqual(step(), "delivered")
                self.assertEqual(task.finish()["visual_delivery"], "pass")
            original = gate.read(gate.snapshots_path(journal))["cards"]["q2"]
            # Lose one indexed observation while both GETs remain correct.
            seal = gate.read(home / "api-prewrite-handoff.json")["visual_receipt"]
            archive = Path(seal["root"])
            records = json.loads(ledger.blob(archive / "receipts", seal["sha256"]))["records"]
            file = archive / "records" / records["q2"]["observation"]
            saved = file.read_bytes()
            file.unlink()
            missing, code = api.main(args)
            self.assertEqual((code, missing["visual_keys"]), (3, ["q2"]))
            args.review = batch / "missing.json"
            gate.save_new(args.review, synthetic_review(missing))
            args.txt, args.report = Path(missing["evidence_txt"]), Path(missing["report"])
            args.command = "reconcile"
            verified, code = api.main(args)
            self.assertEqual((code, verified["matched"], verified["postwrite_visual_cards"]), (0,1,1))
            self.assertTrue(gate.delivery_current(journal))
            file.write_bytes(saved)
            args.review, args.command = None, "reconcile"
            task.verify("q2", lambda: dict(original, content="题2\n---\n错误答案"))
            self.assertFalse(gate.delivery_current(journal))
            self.assertEqual(step(), "review_differences")
            diff, code = api.main(args)
            self.assertEqual((code, diff["visual_keys"]), (3, ["q2"]), diff)
            self.assertEqual(len(diff["queue"]), 1)
            args.review = batch / "diff.json"
            gate.save_new(args.review, synthetic_review(diff))
            args.txt, args.report = Path(diff["evidence_txt"]), Path(diff["report"])
            args.command = "reconcile"
            result, code = api.main(args)
            self.assertEqual((code, result["status"]), (2, "different"))
            self.assertFalse(gate.delivery_current(journal))

    def test_rebuild_660_no_loss_change_five_and_one_tail(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            batch = root / "batch"
            batch.mkdir()
            plan = dict(schema=1, cards=[dict(card=n, key=f"q{n}", source_ref=f"p{n}",
                                             chapter=None, front=["题"], back=[]) for n in range(1,661)])
            def project(changed):
                txt = "\n".join("题+" if n in changed else "题" for n in range(1,661)).encode()
                path = batch / "report.json"
                cj.save(path, dict(engine={"files": {}}, cardRendererAssets={}, screenshots={"cardWidth":375},
                                   cardRenderer="fixture", origin="offline-snapshot",
                                   inventory=[dict(sourceLine=n, sourceLastLine=n) for n in range(1,661)]))
                parts = [batch / "part1", batch / "part2"]
                for p in parts:
                    p.write_bytes(p.name.encode())
                queue = [dict(card=n, sides=["front"], screenshot_paths=list(map(str, parts)),
                              png_sha256=[gate.file_sha(p) for p in parts]) for n in range(1,661)]
                archive, binding = ledger.context(batch / "plan.json", plan, txt, path, queue)
                binding.update(report_sha256=gate.file_sha(path), txt_sha256=gate.sha(txt))
                return queue, archive, binding, path
            q, archive, binding, report = project(set())
            self.assertEqual(len(ledger.pending(archive,q)), 660)
            review = batch / "input.json"
            cj.save(review, synthetic_review(dict(review_binding=binding, queue=q)))
            ledger.review(archive, binding, q, review, report, write=True)
            # Simulate losing the rebuildable directory without deleting the evidence.
            batch.rename(root / "retired")
            batch.mkdir()
            q, archive, binding, report = project(set())
            self.assertEqual(ledger.pending(archive,q), [])
            q, archive, binding, report = project({1,4,99,508,660})
            self.assertEqual([c["card"] for c in ledger.pending(archive,q)], [1,4,99,508,660])
            q[1]["png_sha256"][-1] = gate.sha(b"different tail")
            self.assertEqual([c["card"] for c in ledger.pending(archive,q)], [1,2,4,99,508,660])

    def test_660_fresh_readbacks_separate_missing_and_different(self):
        items, snaps = {}, {}
        for n in range(660):
            key = str(n)
            body = "正确"
            snap = dict(deck_id="d", chapter_id="c", card_id=key, content=body, grammar_version=3)
            snaps[key] = snap
            observed = {k:v for k,v in snap.items() if k != "content"}
            observed.update(content_sha256=gate.sha(body.encode()), content_length=len(body))
            items[key] = dict(status="verified", bound_card_id=key, expected=dict(snap,card_id=None),
                              verification={"observed":observed})
        result = rb.classify(items,snaps,list(items),set(items))
        self.assertEqual(sum(row[0]=="matched" for row in result.values()),660)
        for key in ("0","23","659"):
            items[key]["expected"]["content"] += "-"
            items[key]["status"] = "mismatch"
        result = rb.classify(items,snaps,list(items),set(items))
        self.assertEqual([k for k,v in result.items() if v[0]=="different"],["0","23","659"])
        del snaps["9"]
        result = rb.classify(items,snaps,list(items),set(items)-{"21"})
        self.assertEqual(result["9"],("insufficient_evidence","fresh_get"))
        self.assertEqual(result["21"],("insufficient_evidence","visual"))

    def test_exam_and_adjacent(self):
        spec = {"exam":dict(stem="WBC 6.8×10⁹/L 查体：T 37.0℃", options={"A":"A. HER2-","B":"B. HCO3-"},
                            answer=["A"], answer_ref="p.1")}
        body = spec["exam"]["stem"] + "\n[Choice#fixed#\n* A. HER2-\n- B. HCO3-\n]\n---\n解析"
        ledger.check_exam(spec, body)
        for old,new in [(" 6.8×10⁹/L",""),(" 37.0℃",""),("HER2-","HER2"),("HCO3-","HCO3"),
                        ("HER2-","HER2-旁注"),("* A.","- A."),("WBC","ᨀ᧿")]:
            with self.assertRaises(visual.GateError):
                ledger.check_exam(spec, body.replace(old,new))
        for n in range(30):
            media = dict(id="mock",side="back",state=None,image_index=0,image_sha256="pic",png_sha256=["x"])
            row = dict(card=n+1,key=str(n),fingerprint="f",png_sha256=["x"],sides=["front","back"],media=[media])
            obs = synthetic_review(dict(review_binding={},queue=[row]))["cards"][0]
            obs["media"] = [dict(media, observation="本题解析完整，相邻题开头不影响阅读", adjacent=True,
                                 complete=True, readable=True, unambiguous=True)]
            ledger.check_observation(obs,row)
            obs["media"][0]["complete"] = False
            with self.assertRaises(visual.GateError):
                ledger.check_observation(obs,row)
            obs["media"][0]["complete"] = True
            del obs["segments"]
            with self.assertRaises(visual.GateError):
                ledger.check_observation(obs,row)
