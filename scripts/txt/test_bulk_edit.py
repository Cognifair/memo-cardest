import base64
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import MagicMock, patch
from zipfile import ZIP_DEFLATED, ZipFile

import bulk_edit as edit
import bulk_edit_xlsx as xlsx
from login_handoff import ACCOUNT_URL, AccountGuard


URL = "https://www.markji.com/deck/editor/mock-deck"
NAME = "模拟牌组"
ACCOUNT = "mock-account-stable"
ROWS = [("card_a", "原章节", "同题面\n---\n原答 A"),
        ("card_b", "原章节", "同题面\n---\n原答 B"),
        ("card_c", "别的章节", "保留题面\n---\n[Pic#ID/known#]\n[Audio#ID/audio#]")]
AFTER = "同题面\n---\n新答 A & < > _x000D_ 🧪"


def workbook(rows=ROWS, *, bad_header=False, formula=False):
    payload = BytesIO()
    with ZipFile(payload, "w", compression=ZIP_DEFLATED) as z:
        z.writestr("xl/workbook.xml", f'<workbook xmlns="{xlsx.MAIN}" xmlns:r="{xlsx.REL}">'
                   '<sheets><sheet name="数据列表" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", f'<Relationships xmlns="{xlsx.PKG_REL}">'
                   f'<Relationship Id="rId1" Type="{xlsx.REL}/worksheet" Target="worksheets/sheet1.xml"/>'
                   '</Relationships>')
        content = []
        for i, row in enumerate([xlsx.HEADERS if not bad_header else ("id", *xlsx.HEADERS[1:]), *rows], 1):
            cells = []
            for col, value in zip("ABC", row):
                val = xlsx.encode_text(value).decode()
                f = "<f>1+1</f>" if formula and col == "C" and i == 2 else ""
                cells.append(f'<c r="{col}{i}" t="str">{f}<v>{val}</v></c>')
            content.append(f'<row r="{i}">{"".join(cells)}</row>')
        z.writestr(xlsx.SHEET, f'<worksheet xmlns="{xlsx.MAIN}"><sheetData>{"".join(content)}</sheetData></worksheet>')
        z.writestr("docProps/custom.xml", "unchanged workbook part")
    return payload.getvalue()


def edits(after=AFTER, *, card=ROWS[0]):
    return {"schema": 1, "edits": [{"card_id": card[0], "before": card[2], "after": after}]}


def staged(root):
    edit.snapshot(root / "export", workbook(), edit.target_info(URL, NAME, ACCOUNT))
    request = root / "edits.json"
    xlsx.json_write(request, edits())
    folder = root / "batch"
    edit.prepare(root / "export", request, folder, "free")
    return folder, edit.check(folder, account=ACCOUNT)


@contextmanager
def live_receipt(folder, batch, *, purpose="xlsx-edit"):
    row = {"purpose": purpose, "proof_sha256": "a" * 64, "reviewed_cards": len(batch.ids),
           "bindings": {"files": [[edit.BATCH, batch.manifest_sha], [edit.MODIFIED, edit.sha(batch.xlsx)]]}}
    scope = edit.sha(json.dumps(row, sort_keys=True, separators=(",", ":")).encode("ascii"))
    row.update(schema=2, txt_sha256=batch.preview_sha, token="b" * 32, painted_media="c" * 64)
    health = json.dumps(dict(txt_sha256=batch.preview_sha, token=row["token"],
                             media_sha256=row["painted_media"], scope_sha256=scope)).encode()

    class Preview(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200 if self.path == "/handoff-health" else 404)
            self.end_headers()
            self.wfile.write(health)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Preview) as server:
        row["preview_url"] = f"http://127.0.0.1:{server.server_port}/"
        receipt = folder / f"{purpose}-handoff.json"
        xlsx.json_write(receipt, row)
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": .05}, daemon=True)
        worker.start()
        try:
            yield receipt
        finally:
            server.shutdown()
            worker.join()


class ExcelEditTests(unittest.TestCase):
    def test_only_exact_card_payload_changes(self):
        base = workbook()
        raw, before, after = xlsx.build(base, edits(), "free")
        self.assertEqual([c.card_id for c in after], [c.card_id for c in before])
        self.assertEqual(before[1:], after[1:])
        self.assertEqual(after[0], xlsx.Card("card_a", "原章节", AFTER))
        with ZipFile(BytesIO(raw)) as modified, ZipFile(BytesIO(base)) as original:
            self.assertEqual(original.namelist(), modified.namelist())
            self.assertEqual([n for n in original.namelist() if original.read(n) != modified.read(n)], [xlsx.SHEET])
            old, new = original.read(xlsx.SHEET), modified.read(xlsx.SHEET)
            start, end = xlsx.cell_values(old, {"C2"})["C2"]
            self.assertEqual(new, old[:start] + xlsx.encode_text(AFTER) + old[end:])
        projected, changed, _ = xlsx.projection(NAME, before, after, "free")
        self.assertEqual([c.card_id for c in changed], ["card_a"])
        self.assertIn(AFTER.encode(), projected)
        self.assertNotIn(ROWS[1][2].encode(), projected)

    def test_formula_like_content_remains_literal(self):
        data, _, cards = xlsx.build(workbook(), edits("=SUM(1,2)"), "free")
        self.assertEqual(cards[0].content, "=SUM(1,2)")
        self.assertNotIn(b"<f>", xlsx.read_book(data)[1])

    def test_wrong_headers_duplicate_ids_and_formula_are_refused(self):
        for invalid in (workbook(bad_header=True), workbook([ROWS[0], ROWS[0]]), workbook(formula=True)):
            with self.subTest(), self.assertRaises(ValueError):
                xlsx.read_book(invalid)

    def test_wrong_scope_stale_baseline_and_media_edits_are_refused(self):
        for request in (
            edits(card=("unknown_card", *ROWS[0][1:])), edits(card=("card_a", "原章节", "旧稿")),
            edits(""), edits("🧪" * 901), edits("题面\n===\n答"), edits("题面\n### 另一章\n答"),
            edits("改稿但漏掉原图", card=ROWS[2]),
        ):
            with self.subTest(), self.assertRaises(ValueError):
                xlsx.build(workbook(), request, "free")

    def test_check_blocks_account_and_drift_even_with_changed_hash(self):
        with TemporaryDirectory() as root:
            folder, batch = staged(Path(root))
            self.assertEqual(len(batch.before), 3)
            with self.assertRaisesRegex(ValueError, "账号"):
                edit.check(folder, account="different-account")
            plan = xlsx.json_read(folder / edit.BATCH)
            fake = workbook([*ROWS[:1], ("card_b", "原章节", "夹带改动"), ROWS[2]])
            (folder / edit.MODIFIED).write_bytes(fake)
            plan["modified_sha256"] = edit.sha(fake)
            (folder / edit.BATCH).write_text(json.dumps(plan), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "只改正文"):
                edit.check(folder)

    def test_missing_wrong_or_dead_receipt_does_not_enter_browser(self):
        with TemporaryDirectory() as root:
            folder, batch = staged(Path(root))
            argument = ["apply", str(folder), "--account", ACCOUNT, "--commit", "--receipt"]
            with patch.object(edit, "browser_context") as browser:
                with self.assertRaises(ValueError):
                    edit.run(edit.parse(argument + [str(folder / "missing")]))
                with live_receipt(folder, batch, purpose="txt-import") as receipt, self.assertRaises(ValueError):
                    edit.run(edit.parse(argument + [str(receipt)]))
                with live_receipt(folder, batch) as receipt:
                    self.assertTrue(edit.check(folder).receipt(receipt).startswith("http://127.0.0.1:"))
                with self.assertRaises(ValueError):
                    edit.run(edit.parse(argument + [str(receipt)]))
                browser.assert_not_called()
            self.assertFalse((folder / edit.ATTEMPT).exists())

    def test_changed_unchanged_card_stops_before_file_chooser(self):
        with TemporaryDirectory() as root:
            folder, batch = staged(Path(root))
            drift = list(batch.before)
            drift[1] = xlsx.Card("card_b", "原章节", "同时有人改了另一张")
            with live_receipt(folder, batch) as receipt, patch.object(edit, "reread", return_value=drift), \
                 patch.object(edit, "open_editor") as open_page, patch.object(edit, "choose_upload") as choose:
                with self.assertRaisesRegex(ValueError, "目标牌组已变化"):
                    edit.apply(object(), folder, batch, receipt, MagicMock())
                open_page.assert_not_called()
                choose.assert_not_called()
            self.assertFalse((folder / edit.ATTEMPT).exists())

    def test_comparison_detects_order_chapters_and_partial_writes(self):
        original, _ = xlsx.read_book(workbook())
        changed = [xlsx.Card("card_a", "原章节", AFTER), *original[1:]]
        self.assertFalse(edit.matches(changed, list(reversed(changed)))["verified"])
        self.assertEqual(edit.matches(changed, original)["different_card_ids"], ["card_a"])
        self.assertFalse(edit.matches(changed, [xlsx.Card("card_a", "被移动", AFTER), *changed[1:]])["verified"])


@unittest.skipUnless(os.environ.get("MEMO_TXT_BROWSER_TEST") == "1", "opt-in offline Playwright mock")
class ExcelPlaywrightTests(unittest.TestCase):
    @contextmanager
    def editor(self, *, changed_count=1, delay_ms=25, question=True):
        from playwright.sync_api import sync_playwright

        with TemporaryDirectory() as root, sync_playwright() as pw:
            folder, batch = staged(Path(root))
            base64_original = base64.b64encode(workbook()).decode("ascii")
            prompt = (f"检测到已修改 <b>{changed_count}</b> 张卡片，是否要导入该修改?" if question
                      else "无法确认此次修改。")
            # Match the observed site's nested confirmation: no file name and the button is just 导入.
            html = f'''<!doctype html><meta charset=utf-8>
<header id="deck"><h1>{NAME}</h1><span>卡片数: 3</span><button id="start">批量修改</button></header>
<div role="dialog" id="bulk" hidden>
  <button id="left">Excel 导出</button><button id="right">Excel 导入</button>
  <button id="unrelated">导入</button>
  <div role="alertdialog" id="confirmation" hidden>
    <h2>导入牌组</h2><p>{prompt}</p><button>取消</button><button id="confirm">导入</button>
  </div>
</div>
<input type="file" id="file" accept=".xlsx" hidden>
<script>
const el = id => document.getElementById(id);
let next;
el('start').onclick = () => el('bulk').hidden = false;
el('left').onclick = () => {{
  const a = document.createElement('a'); a.download = 'mock-deck.xlsx';
  a.href = 'data:application/vnd.openxmlformats-officedocument.spreadsheetml.sheet;base64,' +
    (localStorage.getItem('payload') || '{base64_original}');
  a.click(); el('bulk').hidden = true;
}};
el('right').onclick = () => el('file').click();
el('file').onchange = async () => {{
  const f = el('file').files[0];
  localStorage.setItem('selected', (Number(localStorage.getItem('selected')) || 0) + 1);
  next = btoa(String.fromCharCode(...new Uint8Array(await f.arrayBuffer())));
  setTimeout(() => {{
    el('deck').setAttribute('aria-hidden', 'true');
    el('confirmation').hidden = false;
  }}, {delay_ms});
}};
el('confirm').onclick = () => {{
  localStorage.setItem('payload', next); el('confirmation').hidden = true; el('bulk').hidden = true;
  el('deck').removeAttribute('aria-hidden');
  localStorage.setItem('committed', (Number(localStorage.getItem('committed')) || 0) + 1);
}};
el('unrelated').onclick = () => localStorage.setItem('wrong', '1');
</script>'''

            def serve(route):
                if route.request.url in {URL, ACCOUNT_URL}:
                    body = html if route.request.url == URL else f'<meta charset=utf-8><p>{ACCOUNT}</p>'
                    route.fulfill(status=200, body=body, content_type="text/html; charset=utf-8")
                else:
                    route.abort()

            with pw.chromium.launch(channel="chrome", headless=True) as browser:
                ctx = browser.new_context(accept_downloads=True, service_workers="block")
                ctx.route("**/*", serve)
                yield folder, batch, ctx, AccountGuard(ctx, ACCOUNT, lambda _: None)

    def counters(self, ctx):
        page = edit.open_editor(ctx, URL, NAME)
        try:
            return page.evaluate("() => [localStorage.selected, localStorage.committed, localStorage.wrong]")
        finally:
            page.close()

    def test_download_single_file_upload_confirm_and_fresh_download(self):
        # Real workbook parsing can outlast the old 3-second confirmation timeout.
        with self.editor(delay_ms=3_500) as (folder, batch, ctx, guard), live_receipt(folder, batch) as receipt:
            self.assertEqual(edit.reread(ctx, batch.target), batch.before)
            result = edit.apply(ctx, folder, batch, receipt, guard, record=lambda _: None)
            self.assertTrue(result["verified"], result)
            self.assertEqual(result["submission"], "confirmation_clicked")
            from submission import inspect_attempt
            self.assertEqual(inspect_attempt(folder / edit.ATTEMPT, batch.target["name"], True), "verified")
            before_retry = (folder / edit.ATTEMPT).read_bytes()
            with self.assertRaisesRegex(ValueError, "禁止重复提交"):
                edit.apply(ctx, folder, batch, receipt, guard)
            self.assertEqual((folder / edit.ATTEMPT).read_bytes(), before_retry)
            self.assertEqual(edit.reread(ctx, batch.target), batch.after)
            self.assertEqual(self.counters(ctx), ["1", "1", None])

    def test_mismatched_count_or_unknown_dialog_is_not_confirmed(self):
        cases = [(dict(changed_count=2), "官网检测到 2 张，本批应为 1 张"),
                 (dict(question=False), "未识别到唯一的改动张数")]
        for options, expected in cases:
            with self.subTest(options=options), self.editor(**options) as (folder, batch, ctx, guard), \
                 live_receipt(folder, batch) as receipt, patch.object(edit.time, "sleep"):
                logs = []
                result = edit.apply(ctx, folder, batch, receipt, guard, record=logs.append)
                self.assertFalse(result["verified"], result)
                self.assertEqual(result["submission"], "confirmation_not_clicked")
                self.assertTrue(any(expected in line for line in logs), logs)
                self.assertEqual(edit.reread(ctx, batch.target), batch.before)
                self.assertEqual(self.counters(ctx), ["1", None, None])

    def test_receipt_disappearing_after_picker_blocks_final_click(self):
        with self.editor() as (folder, batch, ctx, guard), live_receipt(folder, batch) as receipt, \
             patch.object(edit.time, "sleep"):
            original_check = guard.before_write
            calls, logs = [], []

            def recheck(stage):
                calls.append(stage)
                if len(calls) == 3:
                    receipt.unlink()  # Disposable local fixture, not the running browser's data.
                original_check(stage)

            with patch.object(guard, "before_write", side_effect=recheck):
                result = edit.apply(ctx, folder, batch, receipt, guard, record=logs.append)
            self.assertFalse(result["verified"], result)
            self.assertEqual(result["submission"], "confirmation_not_clicked")
            self.assertEqual(len(calls), 3)
            self.assertTrue(any("写前复核未通过" in line for line in logs), logs)
            self.assertEqual(edit.reread(ctx, batch.target), batch.before)
            self.assertEqual(self.counters(ctx), ["1", None, None])


if __name__ == "__main__":
    unittest.main()
