from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch
from zipfile import ZipFile

import bulk_edit as edit
import bulk_edit_images as images
import bulk_edit_xlsx as xlsx
from test_bulk_edit import ACCOUNT, NAME, URL, live_receipt, workbook
from web_media import apkg_projection, verify_excel_relay_scope


OLD = "[Pic#ID/old#]"
NEW = "[Pic#ID/new#替换图]"
BODY = f"题面\n---\n{OLD}\n[T#B#保留题注]\n{OLD}\n[Audio#ID/keep#]"
ROWS = [("double", "原章节", BODY), ("untouched", "别的章", f"另一张\n---\n{OLD}")]
BASE = workbook(ROWS)


def request():
    return {"schema": 1, "replacements": [{"card_id": "double", "picture": 2, "before": OLD, "slot": "IMG_001"}]}


def export(tag=NEW, slot="IMG_001"):
    return f"牌组名称：测试中转\r\n\r\n### test\r\n{slot}\r\n---\r\n{tag}\r\n===\r\n".encode("utf-8")


def planned(root):
    exported = root / "export"
    edit.snapshot(exported, BASE, edit.target_info(URL, NAME, ACCOUNT))
    req = root / "request.json"
    xlsx.json_write(req, request())
    plan = root / "plan"
    edit.plan_images(exported, req, plan)
    relay = root / "export-001.txt"
    relay.write_bytes(export())
    return exported, plan, relay


def staged_images(root):
    exported, plan, relay = planned(root)
    folder = root / "batch"
    result = edit.prepare_images(exported, plan, [relay], folder, "free")
    return folder, edit.check(folder, account=ACCOUNT), result


class ImageReplacementTests(unittest.TestCase):
    def test_cli_plan_and_prepare_replace_only_second_identical_tag(self):
        with TemporaryDirectory() as temp:
            path = Path(temp)
            edit.snapshot(path / "export", BASE, edit.target_info(URL, NAME, ACCOUNT))
            xlsx.json_write(path / "request.json", request())
            result = edit.run(edit.parse(["plan-images", str(path / "export"), "--replacements", str(path / "request.json"),
                                          "--out", str(path / "plan")]))
            self.assertEqual(result["slots"], ["IMG_001"])
            self.assertFalse(list((path / "plan").glob("*.xlsx")))
            template = (path / "plan" / edit.RELAY_TEMPLATE).read_text(encoding="utf-8")
            self.assertNotIn("保留题注", template)
            self.assertIn("[Pic#ID/MemoLocal_IMG_001#]", apkg_projection(template, NAME))
            self.assertEqual((path / "export" / edit.ORIGINAL).read_bytes(), BASE)
            relay = path / "from-site.txt"
            relay.write_bytes(export())
            result = edit.run(edit.parse(["prepare-images", str(path / "export"), "--plan", str(path / "plan"),
                                         "--exported-txt", str(relay), "--out", str(path / "batch")]))
            self.assertEqual(result["replaced_images"], 1)
            batch = edit.check(path / "batch", account=ACCOUNT)
            expected = BODY.replace(f"保留题注]\n{OLD}", f"保留题注]\n{NEW}")
            self.assertEqual(batch.after, [xlsx.Card("double", "原章节", expected), batch.before[1]])
            self.assertEqual(batch.ids, ["double"])
            self.assertEqual((path / "batch" / edit.relay_name(1)).read_bytes(), export())
            self.assertNotIn(b"{{IMG_", (path / "batch" / edit.PROJECTION).read_bytes())
            with ZipFile(BytesIO(BASE)) as old, ZipFile(BytesIO(batch.xlsx)) as new:
                src = old.read(xlsx.SHEET)
                start, stop = xlsx.cell_values(src, {"C2"})["C2"]
                self.assertEqual(new.read(xlsx.SHEET), src[:start] + xlsx.encode_text(expected) + src[stop:])
                self.assertEqual(old.read("docProps/custom.xml"), new.read("docProps/custom.xml"))

    def test_multiple_positions_are_frozen_in_original_order(self):
        source = request()
        another = "[Pic#ID/another#]"
        source["replacements"] += [
            {"card_id": "double", "picture": 1, "before": OLD, "slot": "IMG_002"},
            {"card_id": "untouched", "picture": 1, "before": OLD, "slot": "IMG_002"},
        ]
        _, _, after = images.build(BASE, source, [export(), export(another, "IMG_002")], "free")
        _, _, one_pack = images.build(BASE, source, [b"\xef\xbb\xbf" + export() + export(another, "IMG_002")], "free")
        self.assertEqual(one_pack, after)
        self.assertEqual(after[0].content.splitlines()[2:], [another, "[T#B#保留题注]", NEW, "[Audio#ID/keep#]"])
        self.assertEqual(after[1].content, f"另一张\n---\n{another}")

    def test_invalid_slot_wrong_old_tag_and_duplicate_position_refuse_plan(self):
        for changes in [{"card_id": "unknown"}, {"picture": 3}, {"picture": True}, {"before": NEW}, {"slot": "AUD_001"}]:
            req = request()
            req["replacements"][0].update(changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                images.select(req, xlsx.read_book(BASE)[0])
        req = request()
        req["replacements"].append(deepcopy(req["replacements"][0]))
        with self.assertRaisesRegex(ValueError, "重复指定"):
            images.select(req, xlsx.read_book(BASE)[0])

    def test_incomplete_duplicate_or_nonreal_exports_refuse_build(self):
        for exports in [[], [export(slot="IMG_002")], [export(), export()], [export() + export()],
                        [export(), export(slot="IMG_002")], [export(OLD)], [export("[Pic#ID/MemoLocal_x#]")],
                        [export("[Audio#ID/x#]")], [export("[Pic#ID/x#new]\n[Pic#ID/y#too]")],
                        [export("[Pic#ID/x#" + "大" * 1800 + "]")]]:
            with self.subTest(export_count=len(exports)), self.assertRaises(ValueError):
                images.build(BASE, request(), exports, "free")

    def test_escaped_pic_is_not_counted_and_special_pic_is_not_replaced(self):
        literal = r"\[Pic#ID/demo#]"
        source = workbook([("double", "原章节", literal + "\n" + BODY)])
        _, _, after = images.build(source, request(), [export()], "free")
        self.assertEqual(after[0].content.splitlines()[0], literal)
        self.assertEqual(list(images.picture_matches(after[0].content))[-1][0], NEW)
        special = "[Pic#ID/masked,MID/1#]"
        req = request()
        req["replacements"][0]["before"] = special
        source = workbook([("double", "原章节", BODY.replace(OLD, special))])
        with self.assertRaisesRegex(ValueError, "额外参数"):
            images.build(source, req, [export()], "free")

    def test_wrong_target_changed_template_and_ordinary_edit_cannot_swap_images(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            exported, plan, relay = planned(root)
            other = root / "different"
            edit.snapshot(other, BASE, edit.target_info(URL, NAME, "different-account"))
            with self.assertRaisesRegex(ValueError, "不一致"):
                edit.prepare_images(other, plan, [relay], root / "batch", "free")
            (plan / edit.RELAY_TEMPLATE).write_bytes(b"changed template")
            with self.assertRaisesRegex(ValueError, "模板"):
                edit.prepare_images(exported, plan, [relay], root / "batch", "free")
            self.assertFalse((root / "batch").exists())
        literal_edit = {"schema": 1, "edits": [{"card_id": "double", "before": BODY, "after": BODY.replace(OLD, NEW)}]}
        with self.assertRaisesRegex(ValueError, "仅保留原媒体"):
            xlsx.build(BASE, literal_edit, "free")

    def test_original_relay_bytes_and_full_rebuild_are_checked(self):
        with TemporaryDirectory() as temp:
            folder, batch, _ = staged_images(Path(temp))
            relay = folder / edit.relay_name(1)
            relay.write_bytes(export("[Pic#ID/other#]"))
            with self.assertRaisesRegex(ValueError, "原始导出已变化"):
                edit.check(folder)
            plan = xlsx.json_read(folder / edit.BATCH)
            plan["relay_sha256"] = [edit.sha(relay.read_bytes())]
            (folder / edit.BATCH).write_text(json.dumps(plan), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "不匹配"):
                edit.check(folder)
            self.assertNotEqual(edit.sha((folder / edit.BATCH).read_bytes()), batch.manifest_sha)

    def test_apkg_template_pins_same_named_target_account_and_plan(self):
        req = request()
        selected = images.select(req, xlsx.read_book(BASE)[0])
        plan = {"schema": 1, "target": edit.target_info(URL, NAME, ACCOUNT), "original_sha256": edit.sha(BASE),
                "request": req}
        template = images.relay_template(selected, plan)
        verify_excel_relay_scope(template.decode(), URL, ACCOUNT)
        for url, account in [(None, ACCOUNT), (URL, None), (URL + "-other", ACCOUNT), (URL, "other-account")]:
            with self.subTest(url=url, account=account), self.assertRaisesRegex(ValueError, "匹配冻结换图计划"):
                verify_excel_relay_scope(template.decode(), url, account)
        # Same account, same named deck and same APKG slots, but different original slot selection.
        plan["request"]["replacements"][0]["picture"] = 1
        other = images.select(plan["request"], xlsx.read_book(BASE)[0])
        self.assertEqual(images.slots(other), images.slots(selected))
        self.assertNotEqual(template, images.relay_template(other, plan))

    def test_image_write_uses_same_live_gate_and_single_attempt(self):
        with TemporaryDirectory() as temp:
            folder, batch, _ = staged_images(Path(temp))
            with patch.object(edit, "browser_context") as browser, self.assertRaises(ValueError):
                edit.run(edit.parse(["apply", str(folder), "--account", ACCOUNT, "--commit",
                                     "--receipt", str(folder / "missing.json")]))
            browser.assert_not_called()
            self.assertFalse((folder / edit.ATTEMPT).exists())

            writes = []

            def choose(_page, selected, before_file, before_confirm, *, record):
                before_file()
                before_confirm()
                writes.append(selected.xlsx)

            ctx, guard = object(), MagicMock()
            with live_receipt(folder, batch) as receipt, patch.object(edit, "open_editor"), \
                 patch.object(edit, "assert_target"), patch.object(edit, "existing_count", return_value=2), \
                 patch.object(edit, "reread", side_effect=[batch.before, batch.after]), \
                 patch.object(edit, "choose_upload", side_effect=choose):
                result = edit.apply(ctx, folder, batch, receipt, guard, record=lambda _: None)
                self.assertTrue(result["verified"])
                self.assertEqual(writes, [batch.xlsx])
                with self.assertRaisesRegex(ValueError, "禁止重复提交"):
                    edit.apply(ctx, folder, batch, receipt, guard)
            self.assertTrue((folder / edit.ATTEMPT).exists())


if __name__ == "__main__":
    unittest.main()
