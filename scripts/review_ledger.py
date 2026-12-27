"""Append-only, content-addressed evidence for G4. No network or renderer calls."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from uuid import uuid4

from check_txt_visual import GateError, digest, need, nonblank, verify_card, verify_feedback


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def fingerprint(value):
    return digest(encode(value))


def policy():
    path = Path(__file__).resolve().parents[1] / "references" / "review-policy.json"
    return json.loads(path.read_text(encoding="utf-8"))


def store(directory, data):
    directory.mkdir(parents=True, exist_ok=True)
    key = digest(data)
    target = directory / key
    if not target.exists():
        temp = directory / (".pending-" + uuid4().hex)
        try:
            temp.write_bytes(data)
            try:
                target.hardlink_to(temp)
            except FileExistsError:
                pass
        finally:
            temp.unlink(missing_ok=True)
    need(digest(target.read_bytes()) == key, "审核存档损坏，保留现场并重新取证")
    return key


def blob(directory, key):
    need(isinstance(key, str) and re.fullmatch("[0-9a-f]{64}", key), "无效审核索引")
    data = (directory / key).read_bytes()
    need(digest(data) == key, "审核证据已被替换")
    return data


def root_for(plan_path, plan):
    base = Path(plan_path).resolve().parent
    if base.name.endswith(".g4"):
        base = base.parent
    # One stable namespace across clean rebuilds; never store under batch or renderer output.
    location = Path(plan.get("reviews_dir", base.parent / "reviews")).resolve()
    need(location != base and base not in location.parents, "reviews 必须位于可重建批次目录之外")
    return location / fingerprint(plan.get("review_task") or str(base))[:20]


def card_key(spec):
    return spec.get("key") or fingerprint([spec["source_ref"], spec["chapter"]])


def capture_set(root, report, report_sha, cards, source):
    shots = report["screenshots"]
    return dict(directory=str(root / "captures"), report=report_sha, source=source,
                files=report["engine"]["files"], assets=report["cardRendererAssets"],
                renderer=report["cardRenderer"], origin=report["origin"], runtime=shots.get("runtime"),
                width=shots.get("cardWidth"), cards=cards)


def capture_candidates(root, plan, width, refresh=(), *, plan_sha=None, include_index=False):
    """Offer the last checked capture, never a verdict. The renderer checks current inputs."""
    directory = root / "indices"
    if not directory.is_dir():
        return None
    version = fingerprint(policy())
    for path in sorted(directory.iterdir(), key=lambda p: p.stat().st_mtime_ns, reverse=True):
        try:
            index = json.loads(blob(directory, path.name))
            binding = index["binding"]
            if (index["inputChanged"] is not False or binding["schema"] != 2
                    or binding["phase"] != "prewrite" or binding["policy_sha256"] != version
                    or (plan_sha is not None and binding["plan_sha256"] != plan_sha)):
                continue
            report = json.loads(blob(root / "reports", binding["report_sha256"]))
            shots = report["screenshots"]
            if (report["inputSha256"] != binding["txt_sha256"] or report["gate"]["verdict"] != "pass"
                    or report["findings"] or shots["inputChanged"] is not False
                    or shots["scope"] != "all_cards" or shots["allCardsCaptured"] is not True
                    or shots.get("cardWidth") != width):
                continue
            prior = {}
            for row, item, evidence in zip(index["cards"], report["inventory"], shots["evidence"], strict=True):
                if (row["card"] == item["card"] == evidence["card"] and evidence["complete"] is True
                        and not evidence.get("error") and row["png_sha256"]
                        and row["png_sha256"] == [s["pngSha256"] for s in evidence["segments"]]):
                    prior[row["key"]] = dict(content=row["content_sha256"], chapter=item["chapter"],
                                             evidence=evidence)
            cards = []
            for spec in plan["cards"]:
                candidate = prior.get(card_key(spec))
                if spec["card"] in refresh or (candidate and candidate["chapter"] != spec["chapter"]):
                    candidate = None
                cards.append(candidate)
            if any(cards):
                result = capture_set(root, report, binding["report_sha256"], cards, "same_task")
                if include_index:
                    result.update(index=path.name, index_rows=index["cards"])
                return result
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            # A missing or damaged index/report cannot provide any evidence.
            continue
    return None


def check_exam(spec, body):
    """Compare independently frozen, visible exam fields. Don't strip meaningful punctuation."""
    expected = spec.get("exam")
    if expected is None:
        return
    opts, answer = expected["options"], expected["answer"]
    need(isinstance(opts, dict) and len(opts) >= 2 and all(nonblank(v) for v in opts.values())
         and isinstance(answer, list) and answer and len(set(answer)) == len(answer)
         and set(answer) <= set(opts) and nonblank(expected.get("stem"))
         and nonblank(expected.get("answer_ref")), "缺少原卷题干、完整选项或答案定位", 2)
    front = re.split(r"(?m)^[ \t]*---[ \t]*$", body, maxsplit=1)[0]
    choices = re.search(r"(?ms)^\[Choice#[^\n]*?#\s*\n(.*?)^\][ \t]*$", front)
    need(choices and expected["stem"] in front[:choices.start()], "题干不完整或 Choice 块缺失", 2)
    actual = [line.strip() for line in choices[1].splitlines() if line.strip()]
    lines = [("* " if k in answer else "- ") + value for k, value in opts.items()]
    need(actual == lines, "选项、顺序、星标或答案与原卷不符", 2)


def renderer_fingerprint(report):
    return fingerprint([report["engine"]["files"], report["cardRendererAssets"],
                        report["screenshots"].get("cardWidth"), report["cardRenderer"], report["origin"]])


def card_fingerprint(spec, row, phase, version, env):
    return fingerprint(dict(key=row["key"], phase=phase, policy_sha256=version,
                            source_sha256=row["source_sha256"], plan={k: v for k, v in spec.items() if k != "card"},
                            content_sha256=row["content_sha256"], renderer_sha256=env,
                            png_sha256=row["png_sha256"], media=row.get("media", [])))


def same_evidence(old, current):
    return all(old[k] == current[k] for k in ("key", "source_ref", "source_sha256", "sides",
                                              "content_sha256", "png_sha256")) and old.get("media") == current.get("media")


def context(plan_path, plan, txt, report_path, queue, phase="prewrite"):
    rule = policy()
    version = fingerprint(rule)
    need(plan.get("review_policy_sha256", version) == version, "审核标准变更，另存新版本并重新冻结")
    root = root_for(plan_path, plan)
    report = json.loads(report_path.read_bytes())
    env = renderer_fingerprint(report)
    rows = txt.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    sources = {}
    seen = set()
    for spec, actual, row in zip(plan["cards"], report["inventory"], queue, strict=True):
        key = card_key(spec)
        need(nonblank(key) and key not in seen, "稳定键缺失或重复，同来源多卡请提供独立 key")
        seen.add(key)
        source = spec.get("source_id")
        if source is not None and source not in sources:
            with Path(plan["sources"][source]).open("rb") as f:
                sources[source] = hashlib.file_digest(f, "sha256").hexdigest()
            need(plan.get("source_hashes", {}).get(source, sources[source]) == sources[source],
                 "原始材料已变更，请重新冻结")
        body = "\n".join(rows[actual["sourceLine"] - 1:actual["sourceLastLine"]])
        if phase == "prewrite":
            need(plan.get("kind") != "exam" or "exam" in spec, "试卷卡缺原题清单", 2)
            check_exam(spec, body)
        row.update(key=key, content_sha256=digest(body.encode()), source_sha256=sources.get(source))
        row["fingerprint"] = card_fingerprint(spec, row, phase, version, env)
    return root, dict(schema=2, policy_sha256=version, policy_version=rule["version"], phase=phase)


def archive_capture(root, binding, queue, report):
    need(store(root / "policies", encode(policy())) == binding["policy_sha256"], "审核标准在取证中变化")
    need(store(root / "reports", report.read_bytes()) == binding["report_sha256"], "截图报告在取证中变化")
    for row in queue:
        for path, sha in zip(row["screenshot_paths"], row["png_sha256"], strict=True):
            need(store(root / "captures", Path(path).read_bytes()) == sha, "截图在取证中变化")
    return store(root / "indices", encode(dict(binding=binding, cards=queue, inputChanged=False)))


def check_observation(card, row):
    need(card.get("key") == row["key"] and card.get("fingerprint") == row["fingerprint"],
         "逐卡记录不属于当前稳定键或证据")
    verify_card(card, row)
    need(nonblank(card.get("source_observation")) and nonblank(card.get("structure_observation")),
         f"{row['key']} 缺来源对照或结构核对")
    segments = card.get("segments")
    need(isinstance(segments, list) and len(segments) == len(row["png_sha256"])
         and all(nonblank(x) for x in segments), f"{row['key']} 缺逐段观察")
    need(not card.get("issues"), "不能把未解决的问题登记为通过")
    placeholders = {"正面齐全", "背面完整", "解析截图真实加载、完整", "背面：解析截图完整",
                    "正面：chip/题号/题干/四选项/答案行齐全一致", "已检查", "待复审"}
    need(not any(str(item).strip() in placeholders for item in [
        card.get("front"), card.get("back"), *segments, card["source_observation"],
        card["structure_observation"], *(m["observation"] for m in card.get("media", []))]),
        "请写具体观察，不能用默认通过文案")
    for media in card.get("media", []):
        if media["side"] == "back":
            need(all(media.get(k) is True for k in policy()["back_image"]["require"]),
                 "背图解析不完整、不可读或归属不清")


def observation_entries(root, row):
    directory = root / "observations" / row["fingerprint"][:24]
    return sorted(directory.glob("*.json"))


def latest(root, row):
    entries = observation_entries(root, row)
    if not entries:
        return None
    try:
        key = entries[-1].stem.split("-")[-1]
        obj = json.loads(blob(root / "records", key))
        card = obj["card"]
        check_observation(dict(card, card=row["card"]), row)
        for sha in row["png_sha256"]:
            blob(root / "captures", sha)
        for sha in obj["feedback"]:
            blob(root / "feedback", sha)
        return key
    except (ValueError, OSError, TypeError, KeyError, AttributeError):
        return None


def observation(root, row, reused):
    sha = latest(root, row)
    if sha:
        return dict(observation=sha)
    # A later rejection or damaged record on the current draft must not be
    # hidden by a previously passing observation on its local preview.
    if reused and row["key"] in reused and not observation_entries(root, row):
        previous, index, prior = reused[row["key"]]
        sha = latest(previous, prior)
        if sha:
            return dict(observation=sha, reused_from=dict(root=str(previous), index=index))
    return None


def pending(root, queue, reused=None):
    return [row for row in queue if not observation(root, row, reused)]


def observation_matches(root, record, row, indices):
    previous = record.get("reused_from")
    if previous is None:
        return latest(root, row) == record["observation"]
    if observation_entries(root, row):
        return False
    source, index = Path(previous["root"]), previous["index"]
    key = (source, index)
    if key not in indices:
        data = json.loads(blob(source / "indices", index))
        need(data["inputChanged"] is False and data["binding"]["phase"] == "prewrite", "预览索引无效")
        indices[key] = {r["key"]: r for r in data["cards"]}
    prior = indices[key][row["key"]]
    if not same_evidence(prior, row) or latest(source, prior) != record["observation"]:
        return False
    for sha in row["png_sha256"]:
        blob(root / "captures", sha)
    return True


class IncompleteReview(GateError):
    def __init__(self, missing):
        super().__init__(f"{missing[0]} 缺有效观察，不能放行")
        self.missing = missing


def check_patterns(observations):
    """Flag repeated conclusions on distinct images; never infer a pass from text."""
    groups = {}
    for card in observations:
        if card.get("verdict") != "pass":
            continue
        # Strip variable tokens and quoted answer spans, not the reviewer's findings.
        def shape(text):
            text = re.sub(r"[「『“][^」』”]*[」』”]", "@", text)
            return re.sub(r"\s+", "", re.sub(r"[A-Za-z0-9_.-]+", "@", text))
        fields = [card["front"], card["structure_observation"], *card["segments"]]
        signature = tuple(map(shape, fields))
        exact = tuple(fields + [card.get("back", ""), card["source_observation"]])
        for pattern in (("exact", exact), ("shape", signature)):
            if pattern[0] == "shape" and sum(map(len, signature)) < 32:
                continue
            group = groups.setdefault(pattern, {})
            group[tuple(card["seen_png_sha256"])] = card["key"]
            need(len(group) < 4, "多张不同截图的观察疑似套写，请逐张复核实际画面并更正记录：" +
                 "、".join(group.values()), 2)


def review(root, binding, queue, path, report, *, write, reused=None):
    """Accept partial reviewer submissions. Failed observations survive a rebuild."""
    raw = path.read_bytes()
    submission = json.loads(raw.decode("utf-8-sig"))
    need(all(submission.get(k) == v for k, v in binding.items()), "回执版本、审核口径或取证绑定不匹配")
    verify_feedback(path, submission)
    feedback = [(path.parent / name).read_bytes() for name in submission["feedback"]]
    rows = {r["key"]: r for r in queue}
    submitted, failed = {}, []
    need(isinstance(submission["cards"], list), "缺逐卡记录")
    need(len(submission["cards"]) <= 10, "每次最多归档 10 张实际观察；逐批看图，不得拆分预填的通过记录", 2)
    for card in submission["cards"]:
        key = card["key"]
        need(key in rows and key not in submitted, "重复或未知的审核卡片")
        row = rows[key]
        need(card.get("card") == row["card"] and card.get("fingerprint") == row["fingerprint"],
             "审核序号或取证版本不匹配")
        if card.get("verdict") == "fail":
            need(card.get("cause") in ("source", "extraction", "cleaning", "rendering", "unknown")
                 and isinstance(card.get("issues"), list) and any(nonblank(x) for x in card["issues"]),
                 "失败项必须记录问题和归因")
            if card["cause"] in ("extraction", "cleaning", "rendering"):
                need(feedback and nonblank(card.get("actual")) and nonblank(card.get("expected")),
                     "流程错误必须有反馈和可回归的实际值、期望值")
            failed.append(key)
        else:
            check_observation(card, row)
        submitted[key] = card
    # Validate the whole batch before any write. Include earlier batches so splitting
    # a generated form into smaller submissions does not hide a repeated pattern.
    prior_records = {r["key"]: observation(root, r, reused) for r in queue if r["key"] not in submitted}
    if not failed or len(failed) != len(submitted):
        check_patterns([*submitted.values(), *(json.loads(blob(
            Path(ref.get("reused_from", {}).get("root", root)) / "records", ref["observation"]))["card"]
            for ref in prior_records.values() if ref)])
    if write:
        index = archive_capture(root, binding, queue, report)
        files = [store(root / "feedback", data) for data in feedback]
        for key, card in submitted.items():
            row = rows[key]
            obj = dict(card=card, index=index, feedback=files, binding=binding)
            sha = store(root / "records", encode(obj))
            folder = root / "observations" / row["fingerprint"][:24]
            folder.mkdir(parents=True, exist_ok=True)
            prior = sorted(folder.glob("*.json"))
            if not prior or not prior[-1].name.endswith("-" + sha + ".json"):
                stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")
                (folder / f"{stamp}-{sha}.json").touch(exist_ok=False)
    need(not failed, "视觉核验失败：" + ",".join(failed), 2)
    records = {}
    missing = []
    for row in queue:
        if not write and row["key"] in submitted:
            continue
        ref = observation(root, row, None) if row["key"] in submitted else prior_records[row["key"]]
        if not ref:
            missing.append(row["key"])
            continue
        records[row["key"]] = dict(**ref, fingerprint=row["fingerprint"],
                                   content_sha256=row["content_sha256"], png_sha256=row["png_sha256"])
    if missing:
        raise IncompleteReview(missing)
    if write:
        need(path.read_bytes() == raw, "审核记录在校验期间发生变化")
        indices = {}
        need(all(observation_matches(root, records[r["key"]], r, indices) for r in queue),
             "审核存档在校验期间变化，重新核对当前队列")
        result = dict(**binding, index=index, records=records, review_sha256=digest(raw))
        sha = store(root / "receipts", encode(result))
        return dict(root=str(root), sha256=sha, submitted=len(submitted), reused=len(queue)-len(submitted))
