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
    @skipUnless(os.environ.get("MEMO_INCREMENTAL_E2E"), "requires Chrome and offline official renderer")
    def test_api_projection_reuses_preview_and_resumes_only_incomplete_cards(self):
        with TemporaryDirectory() as tmp:
            project = Path(tmp) / "task"
            batch = project / "api"
            batch.mkdir(parents=True)
            plan, frozen, journal = setup(batch)
            home = gate.stage(journal, plan, frozen)
            route = project / "delivery-route.json"
            cj.save(route, dict(delivery="openapi", target_deck={"id": "demo-deck"}))
            cj.save(batch / "chapters.json", dict(deck_id="demo-deck",
                                                chapters=[dict(id="demo-chapter", name="原章")]))
            preview_plan = project / "visual-plan.json"
            preview_txt = project / "local.txt"
            preview_txt.write_text("牌组名称：本地\n牌组简介：\n### 原章\n题1\n---\n答案\n===\n题2\n---\n答案草稿\n===\n",
                                   encoding="utf-8")
            source_plan = gate.read(plan)
            for spec in source_plan["cards"]:
                spec["chapter"] = "原章"
            cj.save(preview_plan, source_plan)
            args = Namespace(command="capture", txt=preview_txt, plan=preview_plan, output=project / "shots",
                             width=375, member="pro", renderer=None, offline=True, jobs=2, media_manifest=None)
            before, _ = visual.main(args)
            self.assertEqual(before["capture_stats"]["rendered"], 2)
            first_args = Namespace(**vars(args))
            args.txt, args.plan = home / "prewrite.txt", home / "prewrite-plan.json"
            args.output = batch / "prewrite-shots"
            after, _ = visual.main(args)
            self.assertEqual(after["capture_stats"]["source"], "api_preview")
            self.assertEqual(after["capture_stats"]["rendered_cards"], [2])
            self.assertEqual(len(after["queue"]), 2)
            self.assertEqual(after["queue"][0]["png_sha256"], before["queue"][0]["png_sha256"])
            from capture_reuse import api_preview, recover_report
            projection = gate.read(args.plan)
            raw = args.txt.read_bytes()
            # Images alone are not an observation. Once the preview is reviewed,
            # only the changed card stays in the API review queue.
            first_args.command, first_args.review = "verify", project / "local-review.json"
            gate.save_new(first_args.review, synthetic_review(before))
            self.assertEqual(visual.main(first_args)[1], 0)
            verify_args = Namespace(**dict(vars(args), command="verify", review=None))
            todo, _ = visual.main(verify_args)
            self.assertEqual([r["card"] for r in todo["queue"]], [2])
            self.assertEqual(todo["reused"], 1)
            out = {}
            api_batch.inspect(Namespace(batch=batch, offline=True, media_manifest=None, width=375), out)
            self.assertEqual([r["card"] for r in out["review_queue"]], [2])
            cj.save(route, dict(delivery="openapi", target_deck={"id": "other"}))
            with self.assertRaisesRegex(visual.GateError, "牌组"):
                api_preview(args.plan, projection, raw, 375)
            self.assertEqual(len(visual.main(verify_args)[0]["queue"]), 2)

            # Simulate timeout in one worker. A partial report cannot pass ordinary verification.
            report = gate.read(args.report)
            for field in ("gate", "screenshots"):
                report[field]["allCardsCaptured"] = False
                report[field]["evidence"][0].update(complete=False, segments=[], error="timeout")
            report["gate"]["verdict"] = "unverified"
            cj.save(args.report, report)
            with self.assertRaises(visual.GateError):
                visual.evidence_queue(args.report, raw, projection, 375)
            for data, width in ((raw + b" ", 375), (raw, 380)):
                with self.assertRaises(visual.GateError):
                    recover_report(args.report, project / "unused", data, projection, width)
            out = {}
            api_batch.inspect(Namespace(batch=batch, offline=True, media_manifest=None, width=375), out)
            self.assertEqual((out["stage"], out["missing_cards"]), ("prewrite_resume", [1]))
            self.assertEqual(out["next"]["argv"][-2:], ["--resume-report", str(args.report)])
            args.resume_report = args.report
            resumed, _ = visual.main(args)
            self.assertEqual(resumed["capture_stats"]["rendered_cards"], [1])
            self.assertEqual(resumed["capture_stats"]["source"], "incomplete_report")
            self.assertEqual(resumed["reused"], 0)
            self.assertFalse(gate.read(args.resume_report)["screenshots"]["allCardsCaptured"])
            self.assertTrue(gate.read(args.report)["screenshots"]["allCardsCaptured"])

    @skipUnless(os.environ.get("MEMO_INCREMENTAL_E2E"), "requires Chrome and offline official renderer")
    def test_same_directory_preview_reuses_all_observations_but_seals_api_binding(self):
        from capture_reuse import api_observations
        with TemporaryDirectory() as tmp:
            batch = Path(tmp) / "task"
            local = batch / "local-preview"
            local.mkdir(parents=True)
            plan, frozen, journal = setup(batch)
            home = gate.stage(journal, plan, frozen)
            cj.save(batch / "delivery-route.json", dict(delivery="openapi", target_name="旧路线只记牌组名"))
            chapters = batch / "chapters.json"
            chapter_map = dict(deck_id="demo-deck", chapters=[dict(id="demo-chapter", name="原章")])
            cj.save(chapters, chapter_map)
            task_id = gate.read(journal)["task_id"]
            cj.save(batch / "chapter_plan.json", dict(task_id=task_id, chapters=[dict(name="原章")]))
            cj.save(batch / "chapters-receipt.json", dict(schema=1, deck_id="demo-deck", planned_order=["原章"],
                                                        created=chapter_map["chapters"], post_create_order=["原章"]))
            preview_plan = local / "local-preview-plan.json"
            first_plan = gate.read(plan)
            first_plan["task_id"] = task_id
            for card in first_plan["cards"]:
                card["chapter"] = "原章"
            cj.save(preview_plan, first_plan)
            txt = local / "local-preview.txt"
            txt.write_text("牌组名称：本地\n牌组简介：\n### 原章\n题1\n---\n答案\n===\n题2\n---\n答案\n===\n",
                           encoding="utf-8")
            args = Namespace(command="capture", txt=txt, plan=preview_plan, output=local / "shots",
                             width=375, member="pro", renderer=None, offline=True, jobs=2, media_manifest=None)
            before, _ = visual.main(args)
            args.command, args.review = "verify", local / "review.json"
            gate.save_new(args.review, synthetic_review(before))
            passed, code = visual.main(args)
            self.assertEqual(code, 0, passed)

            args.command, args.review = "capture", None
            args.txt, args.plan = home / "prewrite.txt", home / "prewrite-plan.json"
            args.output = batch / "prewrite-shots"
            after, _ = visual.main(args)
            self.assertEqual(after["capture_stats"]["rendered_cards"], [])
            self.assertEqual((after["capture_stats"]["reused"], after["reused"], after["queue"]), (2, 2, []))
            raw, projection = args.txt.read_bytes(), gate.read(args.plan)
            rows, *_ = visual.evidence_queue(args.report, raw, projection, 375)
            root, _ = ledger.context(args.plan, projection, raw, args.report, rows)
            report = gate.read(args.report)
            report["screenshots"]["runtime"] = "changed"
            self.assertEqual(api_observations(args.plan, projection, raw, report, rows), {})

            # Only same-chapter mappings qualify, regardless of matching pixels.
            cj.save(chapters, dict(chapter_map, chapters=[dict(id="demo-chapter", name="别章")]))
            verify_args = Namespace(**dict(vars(args), command="verify", review=None))
            self.assertEqual(len(visual.main(verify_args)[0]["queue"]), 2)
            cj.save(chapters, chapter_map)
            args.command, args.review = "verify", batch / "prewrite-review.json"
            gate.save_new(args.review, synthetic_review(after))
            result, code = visual.main(args)
            self.assertEqual(code, 0, result)
            seal = result["visual_receipt"]
            self.assertEqual((seal["submitted"], seal["reused"]), (0, 2))
            receipt = json.loads(ledger.blob(root / "receipts", seal["sha256"]))
            self.assertEqual(receipt["plan_sha256"], gate.file_sha(args.plan))
            self.assertNotEqual(receipt["plan_sha256"], before["plan_sha256"])
            records = receipt["records"]
            self.assertTrue(all(ref["reused_from"]["root"] == before["reviews_dir"] for ref in records.values()))
            self.assertTrue(all(rb.evidence_ok(root, records[row["key"]], row) for row in rows))
            out = {}
            api_batch.inspect(Namespace(batch=batch, offline=True, media_manifest=None, width=375), out)
            self.assertEqual((out["stage"], out["reused"], out["eligible_planned_keys"]), ("prewrite_handoff", 2, []))

            # Missing original observation invalidates only that card. A rejected
            # current observation must also never fall back to an old pass.
            ref = records[rows[0]["key"]]
            (Path(ref["reused_from"]["root"]) / "records" / ref["observation"]).unlink()
            self.assertFalse(rb.evidence_ok(root, ref, rows[0]))
            self.assertEqual([r["card"] for r in visual.main(verify_args)[0]["queue"]], [1])
            rejected = synthetic_review(dict(after, queue=[rows[1]]))
            rejected["cards"][0].update(verdict="fail", cause="unknown", issues=["需复核"])
            args.review = batch / "rejected.json"
            gate.save_new(args.review, rejected)
            self.assertNotEqual(visual.main(args)[1], 0)
            self.assertEqual([r["card"] for r in visual.main(verify_args)[0]["queue"]], [1, 2])

    @skipUnless(os.environ.get("MEMO_INCREMENTAL_E2E"), "requires Chrome and offline official renderer")
    def test_capture_delta_is_independent_of_review_delta(self):
        from test_check_visual_media import swatch
        with TemporaryDirectory() as tmp:
            batch = Path(tmp) / "batch"
            batch.mkdir()
            img = batch / "figure.png"
            img.write_bytes(swatch(1100))
            args = Namespace(command="capture", txt=batch / "input.txt", plan=batch / "plan.json",
                             output=batch / "shots", renderer=None, offline=True, member="pro",
                             width=375, jobs=2, media_manifest=batch / "images.json")
            cj.save(args.media_manifest, dict(schema=1, images={"photo": img.name}))
            cards = [dict(card=n, key=f"q{n}", chapter="练习", source_ref=f"段落 {n}",
                          front=[f"题{n}"], back=["答"]) for n in (1, 2, 3)]
            cj.save(args.plan, dict(schema=1, cards=cards))

            def edit(extra=""):
                args.txt.write_text("牌组名称：测试\n牌组简介：\n### 练习\n题1\n---\n答一" + extra +
                                    "\n===\n题2\n---\n答二\n[Pic#ID/photo#]\n===\n题3\n---\n答三\n===\n",
                                    encoding="utf-8")

            def capture(rendered, pending):
                result, code = visual.main(args)
                self.assertEqual((code, result["status"]), (3, "awaiting_visual_review"), result)
                self.assertEqual(result["capture_stats"]["rendered_cards"], rendered)
                self.assertEqual(result["capture_stats"]["reused"], 3-len(rendered))
                self.assertEqual([q["card"] for q in result["queue"]], pending)
                return result

            edit()
            first = capture([1, 2, 3], [1, 2, 3])
            self.assertGreater(len(first["queue"][1]["png_sha256"]), 1)
            # Screenshots can be reused before any card has a review.
            edit("\n补充一行")
            second = capture([1], [1, 2, 3])
            check = Namespace(**vars(args))
            check.command, check.review = "verify", batch / "synthetic.json"
            mock = synthetic_review(second)
            for row, obs in zip(second["queue"], mock["cards"]):
                obs["media"] = [dict(m, observation="synthetic local figure", complete=True, readable=True,
                                     unambiguous=True) for m in row.get("media", [])]
            from visual_progress import run_with_visual_progress
            with patch.dict(os.environ, DSH_SESSION_ID="review-test", MEMO_CARDEST_REGISTRY=str(batch / "tasks")):
                def checkpoint(unit, count):
                    before = set((batch / "scan").glob("*.json"))
                    result, code = run_with_visual_progress(check, visual.main)
                    record, = set((batch / "scan").glob("*.json")) - before
                    event = gate.read(record)
                    self.assertEqual((event["unit"], event["done"], event["total"]), (unit, count, 3))
                    return result, code

                cj.save(check.review, dict(mock, cards=mock["cards"][1:2]))
                for _ in range(2):
                    partial, code = checkpoint("visual_review", 1)
                    self.assertEqual((code, partial["remaining"], partial["next_key"]), (3, 2, second["queue"][0]["key"]))
                    self.assertNotIn("visual_receipt", partial)
                saved, check.review = check.review, None
                resume, _ = checkpoint("visual_review", 1)
                self.assertEqual([c["card"] for c in resume["queue"]], [1, 3])
                check.review = saved
                cj.save(check.review, dict(mock, cards=mock["cards"][::2]))
                self.assertEqual(checkpoint("visual_pass", 3)[1], 0)

            # Editing one card invalidates its verdict, even if the old review is supplied.
            edit("\n新的补充")
            third = capture([1], [1])
            check.report = args.report
            self.assertNotEqual(visual.main(check)[1], 0)
            self.assertEqual(third["reused"], 2)
            cj.save(check.review, synthetic_review(third))
            self.assertEqual(visual.main(check)[1], 0)
            # Lost tail: the entire long card is re-shot; unrelated cards never are.
            tail = second["queue"][1]["png_sha256"][-1]
            (Path(second["reviews_dir"]) / "captures" / tail).unlink()
            restored = capture([2], [])
            self.assertEqual(restored["reused"], 3)
            img.write_bytes(swatch(90))
            capture([2], [2])
            args.recapture = [3]
            capture([3], [2])
            args.width = 390
            capture([1, 2, 3], [1, 2, 3])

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
                self.assertEqual(step(), "preview_ready")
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

    def test_cross_chunk_template_is_rejected_before_archiving(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            report, review = root / "report", root / "review"
            report.write_bytes(b"{}")
            binding = dict(schema=2, report_sha256=gate.file_sha(report),
                           policy_sha256=ledger.fingerprint(ledger.policy()))
            queue = []
            for n in range(1, 290):
                image = root / str(n)
                image.write_bytes(str(n).encode())
                digest = gate.file_sha(image)
                queue.append(dict(key=str(n), card=n, fingerprint=digest, content_sha256=digest,
                                  png_sha256=[digest], screenshot_paths=[str(image)], sides=["front"]))
            def submit(rows):
                data = synthetic_review(dict(review_binding=binding, queue=rows))
                for card in data["cards"]:
                    card["front"] = "词条" + str(card["card"]) + "：绿色单词位置正确，下面的蓝色例句与黑色的词义全部没有出现截断或遮挡"
                cj.save(review, data)
                ledger.review(root, binding, queue, review, report, write=True)
            with self.assertRaises(ledger.IncompleteReview):
                submit(queue[:3])
            with self.assertRaisesRegex(visual.GateError, "套写"):
                submit(queue[3:5])
            self.assertEqual(ledger.pending(root, queue), queue[3:])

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
            cj.save(review, synthetic_review(dict(review_binding=binding, queue=q[:289])))
            with self.assertRaisesRegex(visual.GateError, "最多归档"):
                ledger.review(archive, binding, q, review, report, write=True)
            self.assertEqual(len(ledger.pending(archive, q)), 660)
            for offset in range(0, 660, 10):
                # Seed independent chunks of the same task to exercise rebuild/reuse.
                group = q[offset:offset+10]
                cj.save(review, synthetic_review(dict(review_binding=binding, queue=group)))
                ledger.review(archive, binding, group, review, report, write=True)
            cj.save(review, synthetic_review(dict(review_binding=binding, queue=[])))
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
