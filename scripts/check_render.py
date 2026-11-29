"""Offline structural checks for the final Markji payload; no client simulation."""
import argparse
import json
import re
import subprocess
from pathlib import Path

F = re.compile(r"\[F#(\d+)#")
TAG = re.compile(r"\[(?:E##|(?:T|P|Choice|Card|Pic)#)")
TEXT = re.compile(r"\\text\s*\{")
GLUED = re.compile(r"\\(?:rbrack|lbrack)[A-Za-z]+(?![A-Za-z])")


def end_of(s, begin, op, cl):
    depth, i = 1, begin
    while i < len(s):
        if s[i] == "\\":
            i += 2
            continue
        if s[i] == op:
            depth += 1
        elif s[i] == cl:
            depth -= 1
            if not depth:
                return i
        i += 1
    return len(s)


def blocks(text):
    pos = 0
    while (p := text.find("[E##", pos)) >= 0:
        end = end_of(text, p + 4, "[", "]")
        yield text[p + 4:end], end < len(text)
        pos = end + 1


def parts(block):
    pos = 0
    while (m := F.search(block, pos)):
        yield None, block[pos:m.start()]
        end = end_of(block, m.end(), "[", "]")
        yield m[1], block[m.end():end]
        pos = end + 1
    yield None, block[pos:]


def math_only(tex):
    out, pos = [], 0
    while (m := TEXT.search(tex, pos)):
        out.append(tex[pos:m.start()])
        pos = end_of(tex, m.end(), "{", "}") + 1
    return "".join(out) + tex[pos:]


def brace_ok(tex):
    depth = 0
    for token in re.findall(r"\\.|[{}]", tex):
        depth += (token == "{") - (token == "}")
        if depth < 0:
            return False
    return depth == 0


def compiled_tex(pieces):
    out = ""
    for _, value in pieces:
        if value and value[0].isascii() and value[0].isalpha() and re.search(r"\\[A-Za-z]+$", out):
            out += " "
        out += value
    return out


def mixed_condition(chunks):
    """Track delimiters by cloze group, including punctuation inside text runs."""
    stacks = {}
    for group, tex in chunks:
        stack = stacks.setdefault(group, [])
        text_spans = []
        offset = 0
        while (m := TEXT.search(tex, offset)):
            end = end_of(tex, m.end(), "{", "}")
            text_spans.append((m.end(), end))
            offset = end + 1
        for m in re.finditer(r"\\(?:lbrack|rbrack)\b|\\.|[()（）]", tex):
            char = m[0]
            in_text = any(lo <= m.start() < hi for lo, hi in text_spans)
            if char in ("(", "（", r"\lbrack"):
                stack.append((char, in_text))
            elif char in (")", "）", r"\rbrack") and stack:
                opening, was_text = stack.pop()
                if opening == "(" and char == "）" and in_text and not was_text:
                    yield group, tex


def inspect(text, key, field):
    err, warn, samples = [], [], []
    for i, (block, closed) in enumerate(blocks(text)):
        base = dict(key=key, field=field, block=i)
        pieces = list(parts(block)) if closed else []
        samples.append(dict(key=f"{key}#{i}", field=field,
                            tex=compiled_tex(pieces) if closed else None))
        if not closed:
            err.append(dict(base, kind="unclosed_block"))
            continue
        if TAG.search(block):
            err.append(dict(base, kind="markup_in_formula"))
        chunks = [(n,v) for n,v in pieces if n is not None]
        for pos,(n,v) in enumerate(pieces):
            b = dict(base, chunk=n, snippet=v[:80])
            math = math_only(v)
            if not brace_ok(v):
                err.append(dict(b, kind="chunk_brace_imbalance"))
            for m in GLUED.finditer(math):
                err.append(dict(b, kind="glued_command", snippet=m[0]))
        for group, tex in mixed_condition(chunks):
            err.append(dict(base, chunk=group, kind="chunk_paren_imbalance", snippet=tex[:80]))
        for j,(_,v) in enumerate(chunks):
            if len(v)>60 or (j and len(v)>45 and TEXT.match(chunks[j-1][1])):
                warn.append(dict(base, kind="review_width", snippet=v[:80]))
    return err, warn, samples


def fields(card):
    yield "title", card.get("title", "")
    name = "content_wrapped" if "content_wrapped" in card else "content"
    yield name, card[name]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("cards", type=Path)
    cli.add_argument("--json", action="store_true")
    cli.add_argument("--katex", type=Path, help="directory containing node_modules/katex")
    args = cli.parse_args()
    data = json.loads(args.cards.read_text(encoding="utf-8-sig"))
    cards = data if isinstance(data,list) else data["cards"]
    errors, warnings, samples = [], [], []
    for idx,c in enumerate(cards):
        for field,t in fields(c):
            e,w,s = inspect(t, c.get("key",f"#{idx+1}"), field)
            errors.extend(e); warnings.extend(w); samples.extend(s)
    failures = None
    if args.katex:
        js = """const k=require(process.argv[1]),fs=require('fs'),bad=[];
for(const s of JSON.parse(fs.readFileSync(0,'utf8'))){if(s.tex===null)continue;
try{k.renderToString(s.tex,{throwOnError:true})}catch(e){bad.push({key:s.key,field:s.field,err:e.message})}}
console.log(JSON.stringify(bad))"""
        try:
            p = subprocess.run(["node","-e",js,str(args.katex.resolve()/"node_modules"/"katex")],
                input=json.dumps(samples), text=True, encoding="utf-8", capture_output=True, timeout=90, check=True)
            failures = json.loads(p.stdout)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            cli.exit(2, f"KaTeX check unavailable: {type(exc).__name__}\n")
    result = dict(cards=len(cards), blocks=len(samples), errors=errors, warnings=warnings,
                  katex_failures=failures, ok=not errors and not failures)
    print(json.dumps(result,ensure_ascii=True,indent=None if args.json else 2))
    return int(not result["ok"])


if __name__ == "__main__":
    raise SystemExit(main())
