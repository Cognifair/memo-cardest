from pathlib import Path
import importlib.util
import tempfile
import unittest
from unittest.mock import Mock
import sys

import web_media as m


class SubmitTitleTests(unittest.TestCase):
    def test_plain_and_styled_identical_visible_titles_are_kept(self):
        self.assertEqual(m.submit_titles("相同  题面\n===\n[P#H1#[T#B#相同 题面]]"),
                         ["相同 题面", "相同 题面"])

    def test_unsupported_media_submit_titles_still_stop(self):
        for line in ("[P#UNKNOWN#题面]", "[P#H1#[F#1#题面]]", "[P#H1#[T#B#题面]", "[P#H1# ]",
                     "[T#B,!ffffff,!!36b59d# 青底色块 ]"):
            with self.subTest(line=line):
                with self.assertRaisesRegex(ValueError, "本地提交预检.*仅运行预览"):
                    m.submit_titles(f"### 第一章\n{line}\n---\n答案")


TEMPLATE = """### 默认章节

图片测试
---
{{IMG_001}}

===

音频测试
---
{{AUD_001}}
"""

EXPORT = """牌组名称：probe

牌组简介：

### 默认章节

IMG_001
---

[Pic#ID/abcAz#]

===

AUD_001
---

[Audio#ID/defZz#]

===
"""
SOURCE = "https://www.markji.com/deck/editor/mock-source"
TARGET = "https://www.markji.com/deck/editor/mock-target"
FOLDER_LIBRARY = """<app-my-decks><ul class=folders>
<li class="folder-name selected-folder" folder-id="first"><span folder-id="first">自用</span></li>
<li class=folder-name folder-id="second"><span folder-id="second">牌组托管</span></li>
</ul><p>长按拖动可调整排序及分组</p>
<div class=decks-of-folder><a>其他牌组</a></div>
<div class=loading-deck-list hidden>加载中</div></app-my-decks>
<script>
const list = document.querySelector('.decks-of-folder');
const loader = document.querySelector('.loading-deck-list');
const tabs = [...document.querySelectorAll('li.folder-name')];
for (const [i, tab] of tabs.entries()) tab.querySelector('span').onclick = () => {
    for (const t of tabs) t.classList.toggle('selected-folder', t === tab);
    list.hidden = true;
    loader.hidden = false;
    setTimeout(() => {
        list.innerHTML = i || document.body.dataset.duplicate
            ? '<a target="_blank" href="' + location.origin + '/deck/editor/mock-target">target</a>'
            : '<a>其他牌组</a>';
        list.hidden = false;
        loader.hidden = true;
    }, 70);
};
</script>"""
LIBRARY = """<a href="/setting" aria-label="打开账号管理">账号</a>
<p>长按拖动可调整排序及分组</p>
<button onclick="document.querySelector('[role=menuitem]').hidden=false">+ 新建牌组</button>
<button role=menuitem hidden onclick="document.querySelector('input').click()">导入 Anki 牌组</button>
<input type=file hidden onchange="document.querySelector('#filename').textContent=this.files[0].name; document.querySelector('#apkg-dialog').showModal()">
<dialog id="apkg-dialog"><h2>导入 Anki 牌组</h2><p id="filename"></p>
<button onclick="this.closest('dialog').close(); document.querySelector('#row').hidden=false">导入</button></dialog>
<a id=row hidden href='""" + SOURCE + """' target=_blank>probe</a>"""
SOURCE_PAGE = """<header><h1>probe</h1><button class=icondeck_more onclick="out.hidden=false">…</button></header>
<button id=out hidden onclick="txt.hidden=false">导出牌组</button>
<button id=txt hidden onclick="dlg.showModal()">TXT</button>
<dialog id=dlg>导出 TXT
<label><input type=radio checked>整个牌组</label>
<label><input type=radio checked>保留语法</label>
<button onclick="location.href='/mock-export'">导出</button></dialog>"""
DEST_PAGE = """<h1>target</h1><button onclick="mode.hidden=false">批量制卡</button>
<button id=mode hidden onclick="pane.hidden=false">从文本导入</button>
<section id=pane hidden>
<label><input type=radio checked>###</label>
<label><input type=radio checked>===</label>
<label><input type=radio checked>---</label>
<div class=ql-editor contenteditable=true oninput="result.textContent='2 张卡片'; go.disabled=false"></div>
<span id=result>0 张卡片</span><button id=go disabled onclick="document.body.dataset.committed='yes'">导入</button></section>"""
NEW_DECK_PAGE = """<h1 onclick="editor.hidden=false">未命名牌组</h1>
<input id=editor hidden placeholder="请输入标题" onkeydown="
  if(event.key==='Enter')document.querySelector('h1').textContent=this.value;
  if(event.key==='Escape')this.hidden=true;
">"""


class ProbeTests(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("playwright"), "optional Playwright not installed")
    def test_text_import_menu_retry_stops_without_final_submit(self):
        from playwright.sync_api import TimeoutError

        page = Mock()
        item = page.get_by_text.return_value
        item.is_visible.return_value = False
        item.wait_for.side_effect = TimeoutError("menu not ready")
        with self.assertRaisesRegex(RuntimeError, "未点击最终导入"):
            m.open_text_import(page)
        self.assertEqual(page.get_by_role.return_value.click.call_count, 2)
        item.click.assert_not_called()
        self.assertEqual(page.get_by_role.call_count, 1)

    def test_reference_mapping_and_boundaries(self):
        refs = m.media_refs(EXPORT)
        self.assertEqual(refs, {"IMG_001": "[Pic#ID/abcAz#]", "AUD_001": "[Audio#ID/defZz#]"})
        template = TEMPLATE
        payload, count = m.preview_text(m.fill_refs(template, refs) + "\n===\n")
        self.assertEqual(count, 2)
        self.assertFalse(payload.endswith("==="))
        self.assertEqual(payload.splitlines().count("==="), 1)
        self.assertEqual(m.preview_text(EXPORT)[1], 2)
        for bad in ("x {{IMG_001}}", "{{IMG_MISSING}}"):
            with self.assertRaises(ValueError):
                m.fill_refs(bad, refs)
        with self.assertRaises(ValueError):
            m.media_refs(EXPORT.replace("[Pic#", "[Audio#"))
        with self.assertRaises(ValueError):
            m.web_url("https://www.markji.com.evil.invalid/deck/editor/a", editor=True)

    @unittest.skipUnless(importlib.util.find_spec("playwright"), "optional Playwright not installed")
    def test_browser_workflow_without_real_site(self):
        from playwright.sync_api import Error, sync_playwright

        with tempfile.TemporaryDirectory() as temp, sync_playwright() as p:
            try:
                browser = p.chromium.launch(channel="chrome")
            except Error as exc:
                if "not found" in str(exc).lower():
                    self.skipTest("optional Chrome channel not installed")
                raise
            ctx = browser.new_context(accept_downloads=True)
            ctx.set_default_timeout(8000)
            def route(r):
                if r.request.url == "https://www.markji.com/mock-export":
                    return r.fulfill(status=200, content_type="text/plain; charset=utf-8",
                                     headers={"Content-Disposition": "attachment; filename=probe.txt"},
                                     body=EXPORT)
                return r.fulfill(status=200, content_type="text/html; charset=utf-8",
                    body={m.HOME_URL: LIBRARY, SOURCE: SOURCE_PAGE, TARGET: DEST_PAGE,
                          "https://www.markji.com/deck/editor/new": NEW_DECK_PAGE,
                          m.HOME_URL + "?mock=folders": FOLDER_LIBRARY}.get(r.request.url, ""))
            ctx.route("**/*", route)
            lib = m.library(ctx, m.HOME_URL)
            dest = m.open_editor(ctx, TARGET, "target")
            package = Path(temp) / "probe.apkg"
            package.touch()
            checker = Mock()
            source = m.upload_apkg(lib, package, 3000, verify_handoff=checker)
            self.assertEqual(checker.call_count, 3)
            with self.assertRaises(ValueError):
                m.upload_apkg(lib, package, 3000, verify_handoff=checker)
            saved = Path(temp) / "raw.txt"
            m.export_txt(source, saved)
            template = TEMPLATE
            payload, count = m.preview_text(m.fill_refs(template, m.media_refs(m.read_txt(saved))))
            m.import_preview(dest, payload, count)
            self.assertIn("[Audio#ID/defZz#]", dest.locator(".ql-editor").inner_text())
            self.assertIsNone(dest.locator("body").get_attribute("data-committed"))
            folders = ctx.new_page()
            folders.goto(m.HOME_URL + "?mock=folders")
            self.assertEqual(m.open_named_editor(folders, "target", 3000).url, TARGET)
            with self.assertRaisesRegex(ValueError, "未找到"):
                m.open_named_editor(folders, "missing", 3000)
            folders.locator("body").evaluate("(e) => { e.dataset.duplicate = 'yes'; }")
            with self.assertRaisesRegex(ValueError, "同名"):
                m.open_named_editor(folders, "target", 3000)
            self.assertIsNone(m.named_folder(folders, "unused", 3000, allow_missing=True))
            lib.locator("body").evaluate("""(e) => {
                e.insertAdjacentHTML('beforeend',
                    '<a href="/deck/editor/new" target="_blank" hidden>新建空牌组</a>');
                e.querySelector('button').addEventListener('click', () => e.lastElementChild.hidden = false);
            }""")
            created = m.create_target(lib, "new test target")
            self.assertTrue(created.get_by_role("heading", level=1, name="new test target").is_visible())
            self.assertFalse(created.get_by_placeholder("请输入标题").is_visible())
            browser.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
