#!/usr/bin/env python3
"""plugin-team: 双人文献筛选协作协议（离线、纯标准库、确定性）。

角色 A / B 先后处理同一批文献：A 独立筛选 -> B 独立筛选并在分歧清单上核对、补筛 ->
讨论后由一位成员记录裁定 -> 生成定稿与贡献报告 -> verify 独立重算核对；revise 支持修订材料。
所有产物只写相对文件名，不含时间戳与随机数，同一输入重复运行结果逐字节一致。
"""
import argparse
import copy
import csv
import hashlib
import io
import json
import shutil
import sys
from pathlib import Path

PROTOCOL = "plugin-team/handoff-v1"
MEMBERS = ("A", "B")
DECISION_TOKENS = ("include", "exclude", "uncertain")
FINAL_TOKENS = ("include", "exclude", "defer")
DECISION_ALIASES = {
    "include": "include", "保留": "include", "纳入": "include",
    "exclude": "exclude", "排除": "exclude",
    "uncertain": "uncertain", "待议": "uncertain", "不确定": "uncertain",
}
FINAL_ALIASES = {
    "include": "include", "保留": "include", "纳入": "include",
    "exclude": "exclude", "排除": "exclude",
    "defer": "defer", "暂缓": "defer", "待定": "defer", "未决": "defer",
}
LABELS = {"include": "保留", "exclude": "排除", "uncertain": "待议", "defer": "暂缓", "undecided": "未决"}
AGREED_STATUSES = ("agree_include", "agree_exclude")
MISSING_STATUSES = ("missing_a", "missing_b", "missing_both")
SCREEN_FILES = {"A": "out/01_screened_a.json", "B": "out/02_screened_b.json"}
MERGE_JSON = "out/03_disagreements.json"
MERGE_MD = "out/03_disagreements.md"
FINAL_FILE = "out/04_final_decisions.json"
REPORT_FILE = "out/05_contribution_report.json"
VERIFY_FILE = "out/06_verify_report.json"
LOG_FILE = "workshop_log.json"
BATCH_FILE = "batch.json"
CHAIN_FILES = (BATCH_FILE, SCREEN_FILES["A"], SCREEN_FILES["B"], MERGE_JSON, MERGE_MD, FINAL_FILE)


class CoWorkError(Exception):
    """可预期的输入或协议错误；CLI 捕获后以退出码 2 输出简短说明。"""


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def dumps(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2) + "\n"


def write_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf8", newline="\n")


def read_bytes(path, label):
    p = Path(path)
    if not p.is_file():
        raise CoWorkError("找不到%s: %s" % (label, p.name))
    try:
        return p.read_bytes()
    except OSError as exc:
        raise CoWorkError("无法读取%s: %s (%s)" % (label, p.name, type(exc).__name__))


def read_json(path, label):
    raw = read_bytes(path, label)
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise CoWorkError("%s不是合法 UTF-8: %s" % (label, Path(path).name))
    try:
        obj = json.loads(text)
    except json.JSONDecodeError as exc:
        raise CoWorkError("%s不是合法 JSON: %s (line %d)" % (label, Path(path).name, exc.lineno))
    return obj, raw


def file_ref(wd, rel):
    p = Path(wd) / rel
    if not p.is_file():
        return {"file": rel, "sha256": None}
    return {"file": rel, "sha256": sha256_bytes(p.read_bytes())}


def refs(wd, rels):
    return [file_ref(wd, rel) for rel in rels]


def normalize_member(member):
    m = str(member or "").strip().upper()
    if m not in MEMBERS:
        raise CoWorkError("成员标识必须是 A 或 B")
    return m


def normalize_actor(by):
    b = str(by if by is not None else "shared").strip()
    if b in ("A", "B"):
        return b
    if b in ("", "shared"):
        return "shared"
    raise CoWorkError("--by 只能是 A、B 或 shared")


def load_log(wd):
    p = Path(wd) / LOG_FILE
    if not p.is_file():
        return {"protocol": PROTOCOL, "kind": "workshop_log", "entries": []}
    log, _ = read_json(p, "交接台账")
    if not isinstance(log, dict) or not isinstance(log.get("entries"), list):
        raise CoWorkError("交接台账格式不符: " + LOG_FILE)
    return log


def save_log(wd, log):
    write_text(Path(wd) / LOG_FILE, dumps(log))


def next_seq(wd):
    return len(load_log(wd)["entries"]) + 1


def add_entry(wd, action, actor, session, inputs, outputs, summary):
    log = load_log(wd)
    seq = len(log["entries"]) + 1
    log["entries"].append({
        "seq": seq, "action": action, "actor": actor, "session": str(session or ""),
        "inputs": inputs, "outputs": outputs, "summary": summary,
    })
    save_log(wd, log)
    return seq


def export_chain(log):
    return [{
        "seq": e.get("seq"), "action": e.get("action"), "actor": e.get("actor"), "session": e.get("session", ""),
        "inputs": [{"file": o.get("file"), "sha256": (o.get("sha256") or "")[:12]} for o in e.get("inputs", [])],
        "outputs": [{"file": o.get("file"), "sha256": (o.get("sha256") or "")[:12]} for o in e.get("outputs", [])],
        "summary": e.get("summary", {}),
    } for e in log.get("entries", [])]


def normalize_record(rec, where):
    if not isinstance(rec, dict):
        raise CoWorkError("%s: 记录必须是 JSON 对象" % where)
    rid = rec.get("id")
    if not isinstance(rid, str) or not rid.strip():
        raise CoWorkError("%s: 记录缺少非空字符串 id" % where)
    out = copy.deepcopy(rec)
    out["id"] = rid.strip()
    for key in ("title", "abstract"):
        val = out.get(key, "")
        out[key] = val.strip() if isinstance(val, str) else str(val or "").strip()
    out.setdefault("year", None)
    out.setdefault("venue", "")
    out.setdefault("type", "")
    return out


def normalize_batch(obj):
    if not isinstance(obj, dict):
        raise CoWorkError("材料文件必须是 JSON 对象")
    bid = obj.get("batch_id")
    if not isinstance(bid, str) or not bid.strip():
        raise CoWorkError("材料缺少非空字符串 batch_id")
    recs = obj.get("records")
    if not isinstance(recs, list):
        raise CoWorkError("材料缺少 records 列表")
    records = []
    seen = set()
    for i, r in enumerate(recs):
        rec = normalize_record(r, "records[%d]" % i)
        if rec["id"] in seen:
            raise CoWorkError("records 中 id 重复: %s" % rec["id"])
        seen.add(rec["id"])
        records.append(rec)
    crit = obj.get("criteria") or {}
    if isinstance(crit, str):
        crit = {"include": [crit], "exclude": []}
    if not isinstance(crit, dict):
        raise CoWorkError("criteria 必须是对象")

    def to_list(val):
        if val is None:
            return []
        if isinstance(val, str):
            return [val.strip()] if val.strip() else []
        if isinstance(val, list):
            return [str(x).strip() for x in val if str(x).strip()]
        return [str(val)]

    criteria = {"include": to_list(crit.get("include")), "exclude": to_list(crit.get("exclude"))}
    return {
        "protocol": PROTOCOL, "kind": "batch", "batch_id": bid.strip(), "version": 1,
        "topic": str(obj.get("topic") or "").strip(),
        "synthetic": bool(obj.get("synthetic", False)),
        "note": str(obj.get("note") or "").strip(),
        "criteria": criteria, "records": records, "withdrawn": [], "revisions": [],
    }


def load_batch(wd):
    bp = Path(wd) / BATCH_FILE
    if not bp.is_file():
        raise CoWorkError("工作目录未初始化：缺少 batch.json（请先运行 init）")
    batch, raw = read_json(bp, "材料文件")
    if not isinstance(batch, dict) or not isinstance(batch.get("records"), list):
        raise CoWorkError("batch.json 格式不符：请重新 init")
    return batch, sha256_bytes(raw)


def do_init(workdir, batch_path, by="shared", session=""):
    by = normalize_actor(by)
    wd = Path(workdir)
    if (wd / BATCH_FILE).exists():
        raise CoWorkError("工作目录已初始化（已存在 batch.json）；请换一个新目录")
    if wd.exists() and any(wd.iterdir()):
        raise CoWorkError("工作目录非空且未初始化；请换一个空目录")
    obj, raw = read_json(batch_path, "材料文件")
    batch = normalize_batch(obj)
    src_name = Path(batch_path).name
    wd.mkdir(parents=True, exist_ok=True)
    write_text(wd / BATCH_FILE, dumps(batch))
    bsha = sha256_bytes((wd / BATCH_FILE).read_bytes())
    summary = {
        "batch_id": batch["batch_id"], "records": len(batch["records"]), "batch_sha256": bsha[:12],
        "criteria_include": len(batch["criteria"]["include"]), "criteria_exclude": len(batch["criteria"]["exclude"]),
    }
    seq = add_entry(wd, "init", by, session, [{"file": src_name, "sha256": sha256_bytes(raw)}],
                    [{"file": BATCH_FILE, "sha256": bsha}], summary)
    return {"ok": True, "action": "init", "seq": seq, "batch_id": batch["batch_id"],
            "records": len(batch["records"]), "batch_sha256": bsha}


def parse_screen_input(path, member, batch):
    p = Path(path)
    raw = read_bytes(p, "筛选输入")
    fname = p.name
    rows = []
    if p.suffix.lower() == ".csv":
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise CoWorkError("筛选输入不是合法 UTF-8: " + fname)
        reader = csv.DictReader(io.StringIO(text))
        fields = [(f or "").strip().lower() for f in (reader.fieldnames or [])]
        if "id" not in fields or "decision" not in fields or "reason" not in fields:
            raise CoWorkError("CSV 表头需包含 id,decision,reason: " + fname)
        for i, row in enumerate(reader, start=2):
            norm = {(k or "").strip().lower(): (v if v is not None else "") for k, v in row.items()}
            rows.append((i, norm.get("id", ""), norm.get("decision", ""), norm.get("reason", "")))
    else:
        obj, _ = read_json(p, "筛选输入")
        if isinstance(obj, list):
            obj = {"decisions": obj}
        if not isinstance(obj, dict):
            raise CoWorkError("筛选输入必须是对象或记录数组: " + fname)
        declared_member = obj.get("member")
        if declared_member not in (None, ""):
            if normalize_member(declared_member) != member:
                raise CoWorkError("筛选输入声明的成员 %s 与 --member %s 不一致" % (str(declared_member), member))
        declared_batch = obj.get("batch_id")
        if declared_batch not in (None, "") and str(declared_batch).strip() != batch["batch_id"]:
            raise CoWorkError("筛选输入声明的 batch_id %s 与当前材料 %s 不一致；修订后请使用新批次输入" % (str(declared_batch), batch["batch_id"]))
        raw_rows = obj.get("decisions")
        if not isinstance(raw_rows, list):
            raise CoWorkError("筛选输入缺少 decisions 列表: " + fname)
        for i, item in enumerate(raw_rows, start=1):
            if not isinstance(item, dict):
                raise CoWorkError("decisions[%d] 必须是对象" % i)
            rows.append((i, item.get("id", ""), item.get("decision", ""), item.get("reason", "")))
    ids = {r["id"] for r in batch["records"]}
    parsed = []
    seen = set()
    errors = []
    warnings = []
    for pos, rid, dec_raw, reason_raw in rows:
        rid = str(rid or "").strip()
        reason = str(reason_raw or "").strip()
        if not rid:
            errors.append("第%d条缺少 id" % pos)
            continue
        if rid not in ids:
            errors.append("未知文献编号 %s" % rid)
            continue
        if rid in seen:
            errors.append("编号重复 %s" % rid)
            continue
        key = str(dec_raw or "").strip().lower()
        if key not in DECISION_ALIASES:
            errors.append("%s 的决定值无效: %r（允许 include/exclude/uncertain 或 保留/排除/待议）" % (rid, dec_raw))
            continue
        seen.add(rid)
        dec = DECISION_ALIASES[key]
        if not reason:
            warnings.append("missing_reason:%s" % rid)
        parsed.append({"id": rid, "decision": dec, "reason": reason})
    if errors:
        tail = "" if len(errors) <= 5 else " 等共 %d 处" % len(errors)
        raise CoWorkError("筛选记录校验失败: " + "; ".join(errors[:5]) + tail)
    return {"decisions": parsed, "warnings": sorted(warnings), "source_file": fname, "source_sha256": sha256_bytes(raw)}


def rebuild_screen(screen, batch):
    order = [r["id"] for r in batch["records"]]
    dec_map = {d["id"]: d for d in screen["decisions"]}
    stale_map = {s["id"]: s for s in screen.get("stale", [])}
    decs = [dec_map[i] for i in order if i in dec_map]
    stale = [stale_map[i] for i in order if i in stale_map and i not in dec_map]
    screen["decisions"] = decs
    screen["stale"] = stale
    screen["not_screened_ids"] = [i for i in order if i not in dec_map]
    cnt = {"total": len(order), "screened": len(decs), "include": 0, "exclude": 0, "uncertain": 0,
           "stale": len(stale), "not_screened": len(screen["not_screened_ids"])}
    for d in decs:
        cnt[d["decision"]] += 1
    screen["counts"] = cnt
    return screen


def do_screen(workdir, member, input_path, round_name="initial", session=""):
    member = normalize_member(member)
    if round_name not in ("initial", "supplement"):
        raise CoWorkError("--round 仅支持 initial 或 supplement")
    wd = Path(workdir)
    batch, bsha = load_batch(wd)
    parsed = parse_screen_input(input_path, member, batch)
    rel = SCREEN_FILES[member]
    sp = wd / rel
    if sp.is_file():
        existing, _ = read_json(sp, "交接记录")
        if not isinstance(existing, dict) or existing.get("member") != member:
            raise CoWorkError("交接记录成员不一致: " + rel)
        if existing.get("batch_id") != batch["batch_id"] or existing.get("batch_sha256") != bsha:
            raise CoWorkError("交接记录与当前材料批次不一致：请先按修订后的材料重新筛选")
    else:
        existing = {"protocol": PROTOCOL, "kind": "screened", "member": member, "batch_id": batch["batch_id"],
                    "batch_sha256": bsha, "batch_version": batch.get("version", 1), "decisions": [], "counts": {},
                    "not_screened_ids": [], "stale": [], "archived": [], "history": [], "rounds": [], "warnings": []}
    dec_map = {d["id"]: d for d in existing["decisions"]}
    stale_map = {s["id"]: s for s in existing.get("stale", [])}
    last_round = existing["rounds"][-1] if existing["rounds"] else None
    if last_round and last_round.get("source_sha256") == parsed["source_sha256"] and last_round.get("round") == round_name \
            and all(dec_map.get(d["id"]) == d for d in parsed["decisions"]):
        return {"ok": True, "action": "screen", "member": member, "unchanged": True,
                "screened": len(dec_map), "not_screened": len(existing["not_screened_ids"])}
    seq = next_seq(wd)
    imported = replaced = rescreened = kept = 0
    for d in parsed["decisions"]:
        rid = d["id"]
        cur = {"decision": d["decision"], "reason": d["reason"]}
        if rid in stale_map and rid not in dec_map:
            prev = stale_map.pop(rid)
            dec_map[rid] = d
            rescreened += 1
            existing["history"].append({"id": rid, "action": "rescreen", "previous": {"decision": prev["decision"], "reason": prev["reason"]}, "current": cur, "source_file": parsed["source_file"], "source_sha256": parsed["source_sha256"], "seq": seq})
        elif rid in dec_map:
            prev = dec_map[rid]
            if prev["decision"] == d["decision"] and prev["reason"] == d["reason"]:
                kept += 1
            else:
                dec_map[rid] = d
                replaced += 1
                existing["history"].append({"id": rid, "action": "replace", "previous": {"decision": prev["decision"], "reason": prev["reason"]}, "current": cur, "source_file": parsed["source_file"], "source_sha256": parsed["source_sha256"], "seq": seq})
        else:
            dec_map[rid] = d
            imported += 1
            existing["history"].append({"id": rid, "action": "import", "previous": None, "current": cur, "source_file": parsed["source_file"], "source_sha256": parsed["source_sha256"], "seq": seq})
    existing["decisions"] = list(dec_map.values())
    existing["stale"] = list(stale_map.values())
    existing["rounds"].append({"seq": seq, "round": round_name, "source_file": parsed["source_file"], "source_sha256": parsed["source_sha256"],
                               "decisions_submitted": len(parsed["decisions"]), "imported": imported, "replaced": replaced, "rescreened": rescreened, "kept": kept, "warnings": parsed["warnings"]})
    rebuild_screen(existing, batch)
    warns = []
    missing_reason = [d["id"] for d in existing["decisions"] if not d["reason"]]
    if missing_reason:
        warns.append("missing_reason:" + ",".join(missing_reason))
    if existing["stale"]:
        warns.append("awaiting_rescreen:" + ",".join(s["id"] for s in existing["stale"]))
    if existing["not_screened_ids"]:
        warns.append("not_screened:" + ",".join(existing["not_screened_ids"]))
    existing["warnings"] = warns
    write_text(sp, dumps(existing))
    summary = {"member": member, "round": round_name, "submitted": len(parsed["decisions"]), "imported": imported, "replaced": replaced,
               "rescreened": rescreened, "kept": kept, "screened": existing["counts"]["screened"],
               "not_screened": existing["counts"]["not_screened"], "stale": existing["counts"]["stale"]}
    add_entry(wd, "screen", member, session, [{"file": parsed["source_file"], "sha256": parsed["source_sha256"]}], [file_ref(wd, rel)], summary)
    out = {"ok": True, "action": "screen", "seq": seq}
    out.update(summary)
    out["warnings"] = existing["warnings"]
    return out


def make_prompt(item):
    a, b, st = item.get("a"), item.get("b"), item["status"]
    stale = [m for m in ("A", "B") if item.get("stale", {}).get(m.lower())]
    prefix = ("修订后待重筛（%s）；" % "、".join(stale)) if stale else ""
    if st == "disagree":
        return prefix + "A 判%s，B 判%s：请对照摘要、纳排标准与双方理由讨论，由一位成员用 resolve 记录最终决定、依据与裁定人。" % (LABELS[a["decision"]], LABELS[b["decision"]])
    if st == "agree_uncertain":
        return prefix + "两位都标为待议：请讨论后由一位成员用 resolve 写入最终决定与依据。"
    if st == "missing_a":
        return prefix + "A 尚未筛选此条：请先由 A 用 screen --round supplement 补筛，再重新 merge。"
    if st == "missing_b":
        return prefix + "B 尚未筛选此条：请先由 B 用 screen --round supplement 补筛，再重新 merge。"
    return prefix + "两位都尚未筛选此条：请先各自补筛，再重新 merge。"


def compute_merge(batch, sa, sb):
    a = {d["id"]: d for d in sa["decisions"]}
    b = {d["id"]: d for d in sb["decisions"]}
    stale_a = {s["id"] for s in sa.get("stale", [])}
    stale_b = {s["id"] for s in sb.get("stale", [])}
    status_by_id = {}
    items = []
    counts = {"records": len(batch["records"]), "agree_include": 0, "agree_exclude": 0, "agree_uncertain": 0,
              "disagree": 0, "missing_a": 0, "missing_b": 0, "missing_both": 0}
    agreed_include_ids, agreed_exclude_ids = [], []
    for rec in batch["records"]:
        rid = rec["id"]
        da, db = a.get(rid), b.get(rid)
        if da is None and db is None:
            st = "missing_both"
        elif da is None:
            st = "missing_a"
        elif db is None:
            st = "missing_b"
        elif da["decision"] == db["decision"]:
            st = {"include": "agree_include", "exclude": "agree_exclude", "uncertain": "agree_uncertain"}[da["decision"]]
        else:
            st = "disagree"
        status_by_id[rid] = st
        counts[st] += 1
        if st == "agree_include":
            agreed_include_ids.append(rid)
        elif st == "agree_exclude":
            agreed_exclude_ids.append(rid)
        else:
            item = {"id": rid, "status": st, "title": rec.get("title", ""), "year": rec.get("year"), "venue": rec.get("venue", ""),
                    "abstract": rec.get("abstract", ""),
                    "a": ({"decision": da["decision"], "reason": da["reason"]} if da else None),
                    "b": ({"decision": db["decision"], "reason": db["reason"]} if db else None),
                    "missing": ("B" if st == "missing_b" else "A" if st == "missing_a" else ("A,B" if st == "missing_both" else None)),
                    "stale": {"a": rid in stale_a, "b": rid in stale_b}}
            item["prompt"] = make_prompt(item)
            items.append(item)
    counts["agreed"] = counts["agree_include"] + counts["agree_exclude"]
    counts["needs_discussion"] = counts["records"] - counts["agreed"]
    both_screened = counts["agreed"] + counts["agree_uncertain"] + counts["disagree"]
    raw_rate = round(counts["agreed"] / both_screened, 4) if both_screened else None
    kappa = None
    if both_screened:
        both_inc = both_not = 0
        for rec in batch["records"]:
            rid = rec["id"]
            if rid in a and rid in b:
                ai = a[rid]["decision"] == "include"
                bi = b[rid]["decision"] == "include"
                if ai and bi:
                    both_inc += 1
                elif (not ai) and (not bi):
                    both_not += 1
        a_inc = sum(1 for rid in a if rid in b and a[rid]["decision"] == "include")
        b_inc = sum(1 for rid in b if rid in a and b[rid]["decision"] == "include")
        po = (both_inc + both_not) / both_screened
        pe = (a_inc / both_screened) * (b_inc / both_screened) + ((both_screened - a_inc) / both_screened) * ((both_screened - b_inc) / both_screened)
        if pe < 1:
            kappa = round((po - pe) / (1 - pe), 4)
    agreement = {"both_screened": both_screened, "agreed": counts["agreed"], "raw_rate": raw_rate,
                 "cohen_kappa_include_vs_not": kappa,
                 "definition": "both_screened=两方均已筛的条目数；raw_rate=(共同保留+共同排除)/both_screened；cohen_kappa_include_vs_not 按 保留 vs 非保留（排除与待议并入非保留，仅用两方均已筛条目）计算，pe=1 时记为 null"}
    return {"status_by_id": status_by_id, "counts": counts, "agreement": agreement, "items": items,
            "agreed_include_ids": agreed_include_ids, "agreed_exclude_ids": agreed_exclude_ids}


def render_disagreements_md(doc):
    c = doc["counts"]
    ag = doc["agreement"]
    scr = doc["screening"]
    raw = ag["raw_rate"]
    kap = ag["cohen_kappa_include_vs_not"]
    lines = ["# 分歧清单 · %s" % doc["batch_id"], ""]
    lines.append("- 材料版本: v%s（batch sha256 `%s`）" % (doc.get("batch_version", 1), doc["batch_sha256"]))
    lines.append("- 协议: %s；本清单只展开需要讨论或补筛的条目，一致条目仅在文末列编号" % PROTOCOL)
    lines.append("- 两位成员独立筛选: A %s/%s，B %s/%s" % (scr["a_screened"], c["records"], scr["b_screened"], c["records"]))
    lines.append("- 一致 %d（共同保留 %d / 共同排除 %d）；意见不同 %d；共同待议 %d；尚未覆盖 A 缺 %d / B 缺 %d / 双方缺 %d" % (
        c["agreed"], c["agree_include"], c["agree_exclude"], c["disagree"], c["agree_uncertain"], c["missing_a"], c["missing_b"], c["missing_both"]))
    lines.append("- 两人均筛条目 %d；原始一致率 %s；Cohen's kappa（保留 vs 非保留）%s" % (
        ag["both_screened"], "NA" if raw is None else "%.4f" % raw, "NA" if kap is None else "%.4f" % kap))
    if scr.get("a_stale") or scr.get("b_stale"):
        lines.append("- 修订后待重筛: A %s；B %s" % ("、".join(scr.get("a_stale", [])) or "无", "、".join(scr.get("b_stale", [])) or "无"))
    lines.append("")
    crit = doc.get("criteria") or {}
    lines.append("**纳入标准**: " + ("；".join(crit.get("include", [])) or "（未提供）"))
    lines.append("")
    lines.append("**排除标准**: " + ("；".join(crit.get("exclude", [])) or "（未提供）"))
    lines.append("")
    items = doc["items"]
    titles = {"disagree": "意见不同", "agree_uncertain": "两人都标为待议", "missing_a": "A 尚未筛选", "missing_b": "B 尚未筛选", "missing_both": "两人都尚未筛选"}
    if not items:
        lines.extend(["## 需讨论条目（0）", "", "两位成员对全部已筛条目意见一致，无需讨论。", ""])
    else:
        lines.extend(["## 需讨论条目（%d）" % len(items), ""])
        for idx, it in enumerate(items, 1):
            lines.append("### %d. %s · %s" % (idx, it["id"], titles.get(it["status"], it["status"])))
            lines.append("")
            lines.append("- 标题: %s" % (it.get("title") or "（空）"))
            lines.append("- 年份/来源: %s · %s" % (it.get("year") if it.get("year") is not None else "未提供", it.get("venue") or "未提供"))
            lines.append("- 摘要: %s" % (it.get("abstract") or "（无摘要）"))
            a, b = it.get("a"), it.get("b")
            lines.append("- A（%s）: %s" % (LABELS[a["decision"]], a["reason"] or "（未填理由）") if a else "- A: 尚未筛选")
            lines.append("- B（%s）: %s" % (LABELS[b["decision"]], b["reason"] or "（未填理由）") if b else "- B: 尚未筛选")
            lines.append("- 讨论提示: %s" % it["prompt"])
            lines.append("- 裁定记录: 以 04_final_decisions.json 为准（本文件为合并时快照）")
            lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("一致条目（不展开理由）: 共同保留 %s；共同排除 %s" % ("、".join(doc["agreed_include_ids"]) or "无", "、".join(doc["agreed_exclude_ids"]) or "无"))
    lines.append("")
    return "\n".join(lines)


def load_screen_file(wd, member, batch, bsha):
    rel = SCREEN_FILES[member]
    p = Path(wd) / rel
    if not p.is_file():
        raise CoWorkError("缺少 %s：请先由成员 %s 运行 screen" % (rel, member))
    sc, _ = read_json(p, "%s 的交接记录" % member)
    if not isinstance(sc, dict) or sc.get("member") != member or not isinstance(sc.get("decisions"), list):
        raise CoWorkError("交接记录格式不符: " + rel)
    if sc.get("batch_id") != batch["batch_id"] or sc.get("batch_sha256") != bsha:
        raise CoWorkError("%s 与当前材料批次不一致：请按修订后的材料由成员 %s 重新筛选" % (rel, member))
    return sc


def do_merge(workdir, by="shared", session=""):
    by = normalize_actor(by)
    wd = Path(workdir)
    batch, bsha = load_batch(wd)
    sa = load_screen_file(wd, "A", batch, bsha)
    sb = load_screen_file(wd, "B", batch, bsha)
    m = compute_merge(batch, sa, sb)
    seq = next_seq(wd)
    doc = {"protocol": PROTOCOL, "kind": "disagreements", "batch_id": batch["batch_id"], "batch_sha256": bsha,
           "batch_version": batch.get("version", 1), "seq": seq, "criteria": batch.get("criteria", {}),
           "screening": {"a_screened": sa["counts"].get("screened", 0), "b_screened": sb["counts"].get("screened", 0),
                         "a_stale": [s["id"] for s in sa.get("stale", [])], "b_stale": [s["id"] for s in sb.get("stale", [])]},
           "based_on": {"a": file_ref(wd, SCREEN_FILES["A"]), "b": file_ref(wd, SCREEN_FILES["B"])}}
    doc.update(m)
    warns = []
    if m["counts"]["needs_discussion"]:
        warns.append("needs_discussion:%d" % m["counts"]["needs_discussion"])
    if doc["screening"]["a_stale"]:
        warns.append("stale_a:" + ",".join(doc["screening"]["a_stale"]))
    if doc["screening"]["b_stale"]:
        warns.append("stale_b:" + ",".join(doc["screening"]["b_stale"]))
    doc["warnings"] = warns
    write_text(wd / MERGE_JSON, dumps(doc))
    write_text(wd / MERGE_MD, render_disagreements_md(doc))
    add_entry(wd, "merge", by, session, refs(wd, [SCREEN_FILES["A"], SCREEN_FILES["B"]]), refs(wd, [MERGE_JSON, MERGE_MD]),
              {"items": len(m["items"]), "disagree": m["counts"]["disagree"], "needs_discussion": m["counts"]["needs_discussion"], "agreed": m["counts"]["agreed"]})
    return {"ok": True, "action": "merge", "seq": seq, "batch_id": batch["batch_id"], "counts": m["counts"],
            "agreement": m["agreement"], "items": [{"id": it["id"], "status": it["status"]} for it in m["items"]]}


def outcome_vs_initial(final, a, b):
    if final == "defer":
        return "deferred"
    ad = a["decision"] if a else None
    bd = b["decision"] if b else None
    ma = final == ad
    mb = final == bd
    if ma and mb:
        return "matches_both"
    if ma:
        return "matches_a"
    if mb:
        return "matches_b"
    return "matches_neither"


def compute_final(batch, sa, sb, resolved_items):
    m = compute_merge(batch, sa, sb)
    res_by_id = {r["id"]: r for r in resolved_items}
    a = {d["id"]: d for d in sa["decisions"]}
    b = {d["id"]: d for d in sb["decisions"]}
    table = []
    for rec in batch["records"]:
        rid = rec["id"]
        st = m["status_by_id"][rid]
        row = {"id": rid, "title": rec.get("title", ""), "status": st,
               "a": a[rid]["decision"] if rid in a else None, "b": b[rid]["decision"] if rid in b else None,
               "final": None, "source": None, "pending_reason": None, "adjudicator": None, "rationale": None,
               "evidence": None, "outcome_vs_initial": None, "resolution_seq": None}
        res = res_by_id.get(rid)
        if st == "agree_include":
            row.update(final="include", source="agreed", outcome_vs_initial="matches_both")
        elif st == "agree_exclude":
            row.update(final="exclude", source="agreed", outcome_vs_initial="matches_both")
        elif st in MISSING_STATUSES:
            row.update(final="undecided", source="pending", pending_reason=st)
        elif res is not None:
            f = res["final"]
            if f == "defer":
                row.update(final="deferred", source="deferred", adjudicator=res["adjudicator"], rationale=res["rationale"],
                           evidence=res.get("evidence", ""), outcome_vs_initial="deferred", resolution_seq=res["seq"])
            else:
                row.update(final=f, source="adjudicated", adjudicator=res["adjudicator"], rationale=res["rationale"],
                           evidence=res.get("evidence", ""), outcome_vs_initial=outcome_vs_initial(f, a.get(rid), b.get(rid)), resolution_seq=res["seq"])
        else:
            row.update(final="undecided", source="pending", pending_reason=st + "_unresolved")
        table.append(row)
    include_ids = [r["id"] for r in table if r["final"] == "include"]
    exclude_ids = [r["id"] for r in table if r["final"] == "exclude"]
    deferred_ids = [r["id"] for r in table if r["final"] == "deferred"]
    pending_ids = [r["id"] for r in table if r["final"] == "undecided"]
    summary = {"records": len(table), "final_include": len(include_ids), "final_exclude": len(exclude_ids),
               "deferred": len(deferred_ids), "pending": len(pending_ids),
               "final_include_ids": include_ids, "final_exclude_ids": exclude_ids,
               "deferred_ids": deferred_ids, "pending_ids": pending_ids,
               "status": "complete" if not pending_ids and not deferred_ids else "needs_followup"}
    return {"table": table, "summary": summary, "merge": m}


def load_final(wd, batch, bsha, required=True):
    p = Path(wd) / FINAL_FILE
    if not p.is_file():
        if required:
            raise CoWorkError("缺少 %s：请先运行 resolve 记录裁定（无分歧时可提交空 resolutions）" % FINAL_FILE)
        return None
    doc, _ = read_json(p, "定稿记录")
    if not isinstance(doc, dict) or not isinstance(doc.get("resolved_items"), list):
        raise CoWorkError("定稿记录格式不符: " + FINAL_FILE)
    if doc.get("batch_id") != batch["batch_id"] or doc.get("batch_sha256") != bsha:
        raise CoWorkError("%s 与当前材料批次不一致：请重新 resolve（或先运行 revise）" % FINAL_FILE)
    return doc


def reconcile_resolutions(m, resolved_items, stale_resolutions, seq, order):
    keep = []
    index = {rid: i for i, rid in enumerate(order)}
    items = sorted(resolved_items, key=lambda r: index.get(r.get("id"), len(order)))
    for r in items:
        st = m["status_by_id"].get(r.get("id"))
        if st is None or st in AGREED_STATUSES or st in MISSING_STATUSES:
            s = dict(r)
            s["stale_reason"] = "not_in_batch" if st is None else "status_now:" + st
            s["stale_seq"] = seq
            stale_resolutions.append(s)
        else:
            keep.append(r)
    return keep, stale_resolutions


def do_resolve(workdir, member, input_path, session=""):
    member = normalize_member(member)
    wd = Path(workdir)
    batch, bsha = load_batch(wd)
    sa = load_screen_file(wd, "A", batch, bsha)
    sb = load_screen_file(wd, "B", batch, bsha)
    mp = wd / MERGE_JSON
    if not mp.is_file():
        raise CoWorkError("缺少 %s：请先运行 merge" % MERGE_JSON)
    mdoc, _ = read_json(mp, "分歧清单")
    cur_a, cur_b = file_ref(wd, SCREEN_FILES["A"]), file_ref(wd, SCREEN_FILES["B"])
    bo = mdoc.get("based_on") or {}
    if mdoc.get("batch_sha256") != bsha or bo.get("a", {}).get("sha256") != cur_a["sha256"] or bo.get("b", {}).get("sha256") != cur_b["sha256"]:
        raise CoWorkError("分歧清单已过期：请先重新运行 merge 再 resolve")
    obj, raw = read_json(input_path, "裁定输入")
    fname = Path(input_path).name
    if isinstance(obj, list):
        obj = {"resolutions": obj}
    if not isinstance(obj, dict):
        raise CoWorkError("裁定输入必须是 JSON 对象")
    if obj.get("batch_id") not in (None, "") and str(obj.get("batch_id")).strip() != batch["batch_id"]:
        raise CoWorkError("裁定输入的 batch_id 与当前材料不一致")
    entries = obj.get("resolutions")
    if not isinstance(entries, list):
        raise CoWorkError("裁定输入缺少 resolutions 列表")
    m = compute_merge(batch, sa, sb)
    rec_by_id = {r["id"]: r for r in batch["records"]}
    existing = load_final(wd, batch, bsha, required=False)
    resolved_items = list(existing["resolved_items"]) if existing else []
    stale_resolutions = list(existing.get("stale_resolutions", [])) if existing else []
    parsed = []
    seen = set()
    errors = []
    for i, e in enumerate(entries, 1):
        if not isinstance(e, dict):
            errors.append("resolutions[%d] 必须是对象" % i)
            continue
        rid = str(e.get("id") or "").strip()
        if not rid:
            errors.append("resolutions[%d] 缺少 id" % i)
            continue
        if rid in seen:
            errors.append("裁定中编号重复: %s" % rid)
            continue
        if rid not in rec_by_id:
            errors.append("未知文献编号: %s" % rid)
            continue
        key = str(e.get("final") or "").strip().lower()
        if key not in FINAL_ALIASES:
            errors.append("%s 的 final 无效: %r（允许 include/exclude/defer 或 保留/排除/暂缓）" % (rid, e.get("final")))
            continue
        rationale = str(e.get("rationale") or "").strip()
        if not rationale:
            errors.append("%s 缺少 rationale（最终决定必须写明依据）" % rid)
            continue
        st = m["status_by_id"][rid]
        if st in AGREED_STATUSES:
            errors.append("%s 两位已一致（%s），不能用 resolve 覆盖共识" % (rid, st))
            continue
        if st in MISSING_STATUSES:
            errors.append("%s 尚未由两位成员都筛选（%s），请先补筛" % (rid, st))
            continue
        seen.add(rid)
        parsed.append({"id": rid, "final": FINAL_ALIASES[key], "rationale": rationale, "evidence": str(e.get("evidence") or "").strip()})
    if errors:
        tail = "" if len(errors) <= 5 else " 等共 %d 处" % len(errors)
        raise CoWorkError("裁定输入校验失败: " + "; ".join(errors[:5]) + tail)
    seq = next_seq(wd)
    order = [r["id"] for r in batch["records"]]
    resolved_items, stale_resolutions = reconcile_resolutions(m, resolved_items, stale_resolutions, seq, order)
    res_by_id = {r["id"]: r for r in resolved_items}
    item_by_id = {it["id"]: it for it in m["items"]}
    for p in parsed:
        rid = p["id"]
        it = item_by_id[rid]
        fresh = {"id": rid, "status_at_resolution": m["status_by_id"][rid], "final": p["final"], "rationale": p["rationale"],
                 "evidence": p["evidence"], "adjudicator": member, "initial": {"a": it["a"], "b": it["b"]},
                 "outcome_vs_initial": outcome_vs_initial(p["final"], it["a"], it["b"]), "seq": seq, "history": []}
        old = res_by_id.get(rid)
        if old is not None:
            prev = {"final": old["final"], "rationale": old["rationale"], "evidence": old.get("evidence", ""),
                    "adjudicator": old["adjudicator"], "outcome_vs_initial": old["outcome_vs_initial"], "seq": old["seq"], "replaced_at_seq": seq}
            fresh["history"] = list(old.get("history", [])) + [prev]
        res_by_id[rid] = fresh
    resolved_items = [res_by_id[i] for i in order if i in res_by_id]
    cf = compute_final(batch, sa, sb, resolved_items)
    doc = {"protocol": PROTOCOL, "kind": "final_decisions", "batch_id": batch["batch_id"], "batch_sha256": bsha,
           "batch_version": batch.get("version", 1), "seq": seq, "members": list(MEMBERS),
           "resolved_items": resolved_items, "stale_resolutions": stale_resolutions,
           "table": cf["table"], "summary": cf["summary"], "note": str(obj.get("note") or "").strip(),
           "criteria": batch.get("criteria", {})}
    write_text(wd / FINAL_FILE, dumps(doc))
    add_entry(wd, "resolve", member, session, [{"file": fname, "sha256": sha256_bytes(raw)}, file_ref(wd, MERGE_JSON)], [file_ref(wd, FINAL_FILE)],
              {"submitted": len(parsed), "resolved_total": len(resolved_items), "status": cf["summary"]["status"],
               "final_include": cf["summary"]["final_include"], "final_exclude": cf["summary"]["final_exclude"],
               "pending": cf["summary"]["pending"], "deferred": cf["summary"]["deferred"]})
    return {"ok": True, "action": "resolve", "seq": seq, "member": member, "resolved_submitted": len(parsed),
            "resolved_total": len(resolved_items), "archived_resolutions": len(stale_resolutions), "summary": cf["summary"]}


def member_stats(screen, final_doc, member_key):
    decs = screen["decisions"]
    rounds = screen.get("rounds", [])
    hist = screen.get("history", [])
    hc = {"import": 0, "replace": 0, "rescreen": 0}
    for h in hist:
        if h.get("action") in hc:
            hc[h["action"]] += 1
    resolved = final_doc["resolved_items"]
    own = member_key.lower()
    counts = {"include": 0, "exclude": 0, "uncertain": 0}
    for d in decs:
        counts[d["decision"]] += 1
    return {
        "decisions_in_force": len(decs), "include": counts["include"], "exclude": counts["exclude"], "uncertain": counts["uncertain"],
        "reasons_present": sum(1 for d in decs if d["reason"]), "not_screened": len(screen.get("not_screened_ids", [])),
        "stale": len(screen.get("stale", [])), "archived": len(screen.get("archived", [])),
        "initial_imported": rounds[0]["imported"] if rounds else 0,
        "rounds": [{"round": r["round"], "source_file": r["source_file"], "decisions_submitted": r["decisions_submitted"],
                    "imported": r["imported"], "replaced": r["replaced"], "rescreened": r["rescreened"]} for r in rounds],
        "history_counts": hc,
        "adjudications": sum(1 for r in resolved if r["adjudicator"] == member_key),
        "resolutions_favouring_own_initial": sum(1 for r in resolved if r["outcome_vs_initial"] in ("matches_both", "matches_" + own)),
        "resolved_includes_matching_own_include": sum(1 for r in resolved if r["final"] == "include" and r["initial"][own] and r["initial"][own]["decision"] == "include"),
    }


def contribution_core(batch, sa, sb, final_doc):
    m = compute_merge(batch, sa, sb)
    cf = compute_final(batch, sa, sb, final_doc["resolved_items"])
    resolved = final_doc["resolved_items"]
    table = []
    for row in cf["table"]:
        if row["status"] in AGREED_STATUSES:
            continue
        table.append({"id": row["id"], "title": row["title"], "status": row["status"], "a": row["a"], "b": row["b"],
                      "final": row["final"], "adjudicator": row["adjudicator"], "outcome_vs_initial": row["outcome_vs_initial"],
                      "rationale": row["rationale"], "evidence": row["evidence"]})
    outcomes = {"matches_a": 0, "matches_b": 0, "matches_both": 0, "matches_neither": 0, "deferred": 0}
    for r in resolved:
        if r["outcome_vs_initial"] in outcomes:
            outcomes[r["outcome_vs_initial"]] += 1
    return {"counts": cf["summary"], "merge_counts": m["counts"], "agreement": m["agreement"],
            "members": {"A": member_stats(sa, final_doc, "A"), "B": member_stats(sb, final_doc, "B")},
            "outcomes": outcomes, "resolved_total": len(resolved), "stale_resolutions": final_doc.get("stale_resolutions", []),
            "disagreement_table": table}


def do_finalize(workdir, by="shared", session=""):
    by = normalize_actor(by)
    wd = Path(workdir)
    batch, bsha = load_batch(wd)
    sa = load_screen_file(wd, "A", batch, bsha)
    sb = load_screen_file(wd, "B", batch, bsha)
    mp = wd / MERGE_JSON
    if not mp.is_file():
        raise CoWorkError("缺少 %s：请先运行 merge" % MERGE_JSON)
    mdoc, _ = read_json(mp, "分歧清单")
    bo = mdoc.get("based_on") or {}
    if mdoc.get("batch_sha256") != bsha or bo.get("a", {}).get("sha256") != file_ref(wd, SCREEN_FILES["A"])["sha256"] or bo.get("b", {}).get("sha256") != file_ref(wd, SCREEN_FILES["B"])["sha256"]:
        raise CoWorkError("分歧清单已过期：请先重新运行 merge 再 finalize")
    final_doc = load_final(wd, batch, bsha, required=True)
    m = compute_merge(batch, sa, sb)
    for r in final_doc["resolved_items"]:
        st = m["status_by_id"].get(r["id"])
        if st not in ("disagree", "agree_uncertain"):
            raise CoWorkError("裁定记录与当前筛选状态不一致（%s 当前为 %s）：请重新运行 resolve 整理" % (r["id"], st))
    core = contribution_core(batch, sa, sb, final_doc)
    seq = next_seq(wd)
    artifacts = {rel: file_ref(wd, rel)["sha256"] for rel in CHAIN_FILES}
    entry = add_entry(wd, "finalize", by, session, refs(wd, [SCREEN_FILES["A"], SCREEN_FILES["B"], MERGE_JSON, FINAL_FILE]), [],
                      {"status": core["counts"]["status"], "final_include": core["counts"]["final_include"],
                       "final_exclude": core["counts"]["final_exclude"], "pending": core["counts"]["pending"], "deferred": core["counts"]["deferred"]})
    log = load_log(wd)
    doc = {"protocol": PROTOCOL, "kind": "contribution_report", "batch_id": batch["batch_id"], "batch_sha256": bsha,
           "batch_version": batch.get("version", 1), "seq": seq, "status": core["counts"]["status"]}
    doc.update(core)
    doc["revisions"] = [{"version": r.get("version"), "note": r.get("note", ""), "added_ids": r.get("added_ids", []),
                         "updated_ids": [u["id"] for u in r.get("updated", [])], "withdrawn_ids": [w["id"] for w in r.get("withdrawn", [])],
                         "needs_rescreen_ids": r.get("needs_rescreen_ids", [])} for r in batch.get("revisions", [])]
    doc["handoff_chain"] = export_chain(log)
    doc["artifacts"] = artifacts
    doc["note"] = "产物可由 verify 独立重算核对；A/B 角色由同一作者自测还是不同真人担任，需由使用者另行声明，脚本本身不能证明。"
    write_text(wd / REPORT_FILE, dumps(doc))
    return {"ok": True, "action": "finalize", "seq": entry, "batch_id": batch["batch_id"], "status": core["counts"]["status"],
            "final_include": core["counts"]["final_include"], "final_exclude": core["counts"]["final_exclude"],
            "pending": core["counts"]["pending"], "deferred": core["counts"]["deferred"], "resolved_total": core["resolved_total"]}


def do_revise(workdir, patch_path, by="shared", session=""):
    by = normalize_actor(by)
    wd = Path(workdir)
    batch, bsha = load_batch(wd)
    sa = load_screen_file(wd, "A", batch, bsha)
    sb = load_screen_file(wd, "B", batch, bsha)
    final_doc = load_final(wd, batch, bsha, required=False)
    obj, raw = read_json(patch_path, "修订补丁")
    fname = Path(patch_path).name
    if not isinstance(obj, dict):
        raise CoWorkError("修订补丁必须是 JSON 对象")
    if obj.get("target_batch_id") not in (None, "") and str(obj.get("target_batch_id")).strip() != batch["batch_id"]:
        raise CoWorkError("修订补丁 target_batch_id %s 与当前材料 %s 不一致" % (str(obj.get("target_batch_id")), batch["batch_id"]))
    new_version = batch.get("version", 1) + 1
    new_bid = str(obj.get("new_batch_id") or "").strip() or ("%s-r%d" % (batch["batch_id"], new_version))
    if new_bid == batch["batch_id"]:
        raise CoWorkError("new_batch_id 不能与当前 batch_id 相同")
    old_records = {r["id"]: r for r in batch["records"]}
    archived_ids = {w["id"] for w in batch.get("withdrawn", [])}
    errors = []
    added = []
    for i, rec in enumerate(obj.get("added") or []):
        try:
            nrec = normalize_record(rec, "added[%d]" % i)
        except CoWorkError as exc:
            errors.append(str(exc))
            continue
        if nrec["id"] in old_records or nrec["id"] in archived_ids or nrec["id"] in {a["id"] for a in added}:
            errors.append("added 中编号已存在或重复: %s" % nrec["id"])
            continue
        added.append(nrec)
    updated = []
    upd_seen = set()
    for i, item in enumerate(obj.get("updated") or []):
        if not isinstance(item, dict):
            errors.append("updated[%d] 必须是对象" % i)
            continue
        rid = str(item.get("id") or "").strip()
        fields = item.get("fields")
        if rid not in old_records:
            errors.append("updated 中编号不存在: %s" % (rid or "?"))
            continue
        if rid in upd_seen:
            errors.append("updated 中编号重复: %s" % rid)
            continue
        if not isinstance(fields, dict) or not fields:
            errors.append("updated %s 缺少非空 fields 对象" % rid)
            continue
        if "id" in fields:
            errors.append("updated %s 不允许修改 id" % rid)
            continue
        upd_seen.add(rid)
        clean = {}
        bad = False
        for k, v in fields.items():
            if k in ("title", "abstract"):
                if not isinstance(v, str):
                    errors.append("updated %s 的 %s 必须是字符串" % (rid, k))
                    bad = True
                    break
                clean[k] = v.strip()
            else:
                clean[k] = copy.deepcopy(v)
        if bad:
            continue
        changed = [k for k in clean if old_records[rid].get(k) != clean[k]]
        if not changed:
            continue
        updated.append({"id": rid, "fields": clean, "note": str(item.get("note") or "").strip(), "changed_fields": changed})
    withdrawn = []
    wd_seen = set()
    for i, item in enumerate(obj.get("withdrawn") or []):
        if isinstance(item, str):
            item = {"id": item}
        if not isinstance(item, dict):
            errors.append("withdrawn[%d] 必须是对象" % i)
            continue
        rid = str(item.get("id") or "").strip()
        if rid not in old_records:
            errors.append("withdrawn 中编号不存在: %s" % (rid or "?"))
            continue
        if rid in wd_seen or rid in upd_seen:
            errors.append("withdrawn 中编号重复或与 updated 冲突: %s" % rid)
            continue
        wd_seen.add(rid)
        withdrawn.append({"id": rid, "note": str(item.get("note") or "").strip()})
    if errors:
        tail = "" if len(errors) <= 5 else " 等共 %d 处" % len(errors)
        raise CoWorkError("修订补丁校验失败: " + "; ".join(errors[:5]) + tail)
    if not added and not updated and not withdrawn:
        raise CoWorkError("修订补丁没有任何有效变更（added/updated/withdrawn 均为空或字段值未变化）")
    upd_map = {u["id"]: u for u in updated}
    wd_map = {w["id"]: w for w in withdrawn}
    new_records = []
    for rec in batch["records"]:
        rid = rec["id"]
        if rid in wd_map:
            continue
        if rid in upd_map:
            r2 = copy.deepcopy(rec)
            r2.update(copy.deepcopy(upd_map[rid]["fields"]))
            new_records.append(r2)
        else:
            new_records.append(copy.deepcopy(rec))
    for rec in added:
        new_records.append(copy.deepcopy(rec))
    withdrawn_archive = list(batch.get("withdrawn", []))
    for rec in batch["records"]:
        if rec["id"] in wd_map:
            withdrawn_archive.append({"id": rec["id"], "note": wd_map[rec["id"]]["note"], "version": new_version, "record": copy.deepcopy(rec)})
    updated_ids = [u["id"] for u in updated]
    added_ids = [a["id"] for a in added]
    withdrawn_ids = [w["id"] for w in withdrawn]
    seq = next_seq(wd)
    rev_entry = {"version": new_version, "parent_batch_id": batch["batch_id"], "parent_sha256": bsha, "patch_file": fname,
                 "patch_sha256": sha256_bytes(raw), "note": str(obj.get("note") or "").strip(), "seq": seq,
                 "added_ids": added_ids, "updated": [{"id": u["id"], "changed_fields": u["changed_fields"], "note": u["note"]} for u in updated],
                 "withdrawn": withdrawn, "needs_rescreen_ids": updated_ids + added_ids}
    new_batch = copy.deepcopy(batch)
    new_batch.update({"batch_id": new_bid, "version": new_version, "records": new_records, "withdrawn": withdrawn_archive,
                      "revisions": list(batch.get("revisions", [])) + [rev_entry]})
    write_text(wd / BATCH_FILE, dumps(new_batch))
    nsha = sha256_bytes((wd / BATCH_FILE).read_bytes())
    changes = {}
    changed_set = set(updated_ids)
    removed_set = set(withdrawn_ids)
    for member, sc in (("A", sa), ("B", sb)):
        dec_map = {d["id"]: d for d in sc["decisions"]}
        stale_map = {s["id"]: s for s in sc.get("stale", [])}
        archived = list(sc.get("archived", []))
        staled = []
        archived_n = 0
        for rid, d in list(dec_map.items()):
            if rid in removed_set:
                archived.append({"id": rid, "decision": d["decision"], "reason": d["reason"], "version": new_version, "note": "withdrawn"})
                del dec_map[rid]
                archived_n += 1
            elif rid in changed_set:
                ch = upd_map[rid]["changed_fields"]
                stale_map[rid] = {"id": rid, "decision": d["decision"], "reason": d["reason"], "changed_fields": ch,
                                  "version": new_version, "stale_reason": "batch 修订 v%d: %s 变更" % (new_version, ",".join(ch))}
                del dec_map[rid]
                staled.append(rid)
        for rid in removed_set:
            if rid in stale_map:
                del stale_map[rid]
                archived_n += 1
        sc.update({"batch_id": new_bid, "batch_sha256": nsha, "batch_version": new_version,
                   "decisions": list(dec_map.values()), "stale": list(stale_map.values()), "archived": archived})
        rebuild_screen(sc, new_batch)
        warns = []
        if sc["stale"]:
            warns.append("awaiting_rescreen:" + ",".join(s["id"] for s in sc["stale"]))
        if sc["not_screened_ids"]:
            warns.append("not_screened:" + ",".join(sc["not_screened_ids"]))
        sc["warnings"] = warns
        write_text(wd / SCREEN_FILES[member], dumps(sc))
        changes[member] = {"stale_added": staled, "archived_added": archived_n, "stale_total": len(sc["stale"]),
                           "screened": sc["counts"]["screened"], "not_screened": sc["counts"]["not_screened"]}
    stale_res = list(final_doc.get("stale_resolutions", [])) if final_doc else []
    resolved_items = list(final_doc["resolved_items"]) if final_doc else []
    kept_res = []
    for r in resolved_items:
        rid = r["id"]
        if rid in changed_set:
            s = dict(r)
            s["stale_reason"] = "batch 修订 v%d: %s 变更，需复筛后重新裁定" % (new_version, ",".join(upd_map[rid]["changed_fields"]))
            s["version"] = new_version
            s["stale_seq"] = seq
            stale_res.append(s)
        elif rid in removed_set:
            s = dict(r)
            s["stale_reason"] = "batch 修订 v%d: 已撤稿/移除" % new_version
            s["version"] = new_version
            s["stale_seq"] = seq
            stale_res.append(s)
        else:
            kept_res.append(r)
    sa2, _ = read_json(wd / SCREEN_FILES["A"], "交接记录")
    sb2, _ = read_json(wd / SCREEN_FILES["B"], "交接记录")
    cf = compute_final(new_batch, sa2, sb2, kept_res)
    doc = {"protocol": PROTOCOL, "kind": "final_decisions", "batch_id": new_bid, "batch_sha256": nsha, "batch_version": new_version,
           "seq": seq, "members": list(MEMBERS), "resolved_items": kept_res, "stale_resolutions": stale_res,
           "table": cf["table"], "summary": cf["summary"], "note": (final_doc or {}).get("note", ""),
           "criteria": new_batch.get("criteria", {})}
    write_text(wd / FINAL_FILE, dumps(doc))
    add_entry(wd, "revise", by, session, [{"file": fname, "sha256": sha256_bytes(raw)}, {"file": BATCH_FILE, "sha256": bsha}],
              refs(wd, [BATCH_FILE, SCREEN_FILES["A"], SCREEN_FILES["B"], FINAL_FILE]),
              {"new_batch_id": new_bid, "version": new_version, "added": len(added_ids), "updated": len(updated_ids),
               "withdrawn": len(withdrawn_ids), "needs_rescreen": len(rev_entry["needs_rescreen_ids"]), "members": changes})
    return {"ok": True, "action": "revise", "seq": seq, "batch_id": new_bid, "version": new_version,
            "added_ids": added_ids, "updated_ids": updated_ids, "withdrawn_ids": withdrawn_ids,
            "needs_rescreen_ids": rev_entry["needs_rescreen_ids"], "members": changes, "summary": cf["summary"],
            "stale_resolutions": len(stale_res)}


def do_verify(workdir, write=True):
    wd = Path(workdir)
    batch, bsha = load_batch(wd)
    checks = []

    def add(name, ok, detail, critical=True):
        checks.append({"name": name, "ok": bool(ok), "critical": critical, "detail": detail})

    batch_ids = [r["id"] for r in batch["records"]]
    rec_by_id = {r["id"]: r for r in batch["records"]}
    screens = {}
    for m in MEMBERS:
        rel = SCREEN_FILES[m]
        name = "screen_%s_integrity" % m.lower()
        p = wd / rel
        if not p.is_file():
            add(name, False, "缺少 " + rel)
            screens[m] = None
            continue
        try:
            sc, _ = read_json(p, rel)
        except CoWorkError as exc:
            add(name, False, str(exc))
            screens[m] = None
            continue
        if not isinstance(sc, dict):
            add(name, False, "交接记录不是 JSON 对象")
            screens[m] = None
            continue
        screens[m] = sc
        ok = True
        details = []
        if sc.get("protocol") != PROTOCOL or sc.get("kind") != "screened" or sc.get("member") != m:
            ok = False
            details.append("基本字段不符")
        if sc.get("batch_id") != batch["batch_id"] or sc.get("batch_sha256") != bsha:
            ok = False
            details.append("batch 链不一致")
        decs = sc.get("decisions", [])
        ids = [d.get("id") for d in decs]
        id_set = set(ids)
        if len(ids) != len(id_set):
            ok = False
            details.append("决定编号重复")
        if any(i not in rec_by_id for i in ids):
            ok = False
            details.append("存在不在当前批次的编号")
        if any(d.get("decision") not in DECISION_TOKENS for d in decs):
            ok = False
            details.append("存在非法决定值")
        if ids != [i for i in batch_ids if i in id_set]:
            ok = False
            details.append("决定顺序未按批次顺序")
        stale_list = sc.get("stale", [])
        stale_ids = {s.get("id") for s in stale_list}
        if stale_ids & id_set:
            ok = False
            details.append("同一编号同时处于在效与待重筛状态")
        if any(s.get("id") not in rec_by_id for s in stale_list):
            ok = False
            details.append("待重筛编号不在批次中")
        cnt = {"total": len(batch_ids), "screened": len(decs), "include": 0, "exclude": 0, "uncertain": 0,
               "stale": len(stale_list), "not_screened": len([i for i in batch_ids if i not in id_set])}
        for d in decs:
            if d.get("decision") in cnt:
                cnt[d["decision"]] += 1
        if sc.get("counts") != cnt:
            ok = False
            details.append("counts 与重算不一致")
        if sc.get("not_screened_ids") != [i for i in batch_ids if i not in id_set]:
            ok = False
            details.append("not_screened_ids 与重算不一致")
        add(name, ok, "；".join(details) if details else "在效 %d 条，待重筛 %d 条，未筛 %d 条" % (cnt["screened"], cnt["stale"], cnt["not_screened"]))
    m = None
    if screens.get("A") is not None and screens.get("B") is not None:
        m = compute_merge(batch, screens["A"], screens["B"])
        ok = True
        details = []
        mp = wd / MERGE_JSON
        md = wd / MERGE_MD
        if not mp.is_file():
            ok = False
            details.append("缺少 " + MERGE_JSON)
        else:
            try:
                mdoc, _ = read_json(mp, "分歧清单")
            except CoWorkError as exc:
                mdoc = None
                ok = False
                details.append(str(exc))
            if mdoc is not None:
                if not isinstance(mdoc, dict):
                    ok = False
                    details.append("分歧清单不是 JSON 对象")
                else:
                    if mdoc.get("batch_id") != batch["batch_id"] or mdoc.get("batch_sha256") != bsha:
                        ok = False
                        details.append("batch 链不一致（可能需重新 merge）")
                    bo = mdoc.get("based_on") or {}
                    cur_a = sha256_bytes((wd / SCREEN_FILES["A"]).read_bytes())
                    cur_b = sha256_bytes((wd / SCREEN_FILES["B"]).read_bytes())
                    if bo.get("a", {}).get("sha256") != cur_a or bo.get("b", {}).get("sha256") != cur_b:
                        ok = False
                        details.append("based_on 与当前交接记录哈希不一致")
                    if mdoc.get("counts") != m["counts"]:
                        ok = False
                        details.append("counts 与重算不一致")
                    if mdoc.get("agreement") != m["agreement"]:
                        ok = False
                        details.append("agreement 与重算不一致")
                    if mdoc.get("status_by_id") != m["status_by_id"]:
                        ok = False
                        details.append("status_by_id 与重算不一致")
                    if mdoc.get("items") != m["items"]:
                        ok = False
                        details.append("items 与重算不一致")
                    if mdoc.get("agreed_include_ids") != m["agreed_include_ids"] or mdoc.get("agreed_exclude_ids") != m["agreed_exclude_ids"]:
                        ok = False
                        details.append("一致编号清单与重算不一致")
        if not md.is_file():
            ok = False
            details.append("缺少 " + MERGE_MD)
        else:
            mt = md.read_text("utf8")
            missing_ids = [it["id"] for it in m["items"] if ("### " not in mt or it["id"] not in mt)]
            if missing_ids:
                ok = False
                details.append("Markdown 缺少条目: " + ",".join(missing_ids[:5]))
        add("merge_recomputed", ok, "；".join(details) if details else "需讨论 %d 条，一致 %d 条，一致率 %s，kappa %s" % (
            m["counts"]["needs_discussion"], m["counts"]["agreed"], m["agreement"]["raw_rate"], m["agreement"]["cohen_kappa_include_vs_not"]))
    else:
        add("merge_recomputed", False, "交接记录不完整，无法重算分歧")
    fp = wd / FINAL_FILE
    final_doc = None
    if m is not None and fp.is_file():
        try:
            final_doc, _ = read_json(fp, "定稿记录")
            if not isinstance(final_doc, dict):
                final_doc = None
        except CoWorkError:
            final_doc = None
    if final_doc is not None and m is not None:
        ok = True
        details = []
        if final_doc.get("batch_id") != batch["batch_id"] or final_doc.get("batch_sha256") != bsha:
            ok = False
            details.append("batch 链不一致")
        a_map = {d["id"]: d for d in screens["A"]["decisions"]}
        b_map = {d["id"]: d for d in screens["B"]["decisions"]}
        seen = set()
        for r in final_doc.get("resolved_items", []):
            if not isinstance(r, dict):
                ok = False
                details.append("resolved_items 含非对象")
                continue
            rid = r.get("id")
            if rid in seen:
                ok = False
                details.append("裁定编号重复: %s" % rid)
            seen.add(rid)
            if rid not in rec_by_id:
                ok = False
                details.append("裁定编号不在批次: %s" % rid)
                continue
            st = m["status_by_id"][rid]
            if st not in ("disagree", "agree_uncertain"):
                ok = False
                details.append("%s 当前状态为 %s，不应保留裁定" % (rid, st))
            if rid not in a_map or rid not in b_map:
                ok = False
                details.append("%s 缺少一方筛选意见" % rid)
                continue
            if r.get("final") not in FINAL_TOKENS:
                ok = False
                details.append("%s final 非法" % rid)
            if not str(r.get("rationale") or "").strip():
                ok = False
                details.append("%s 缺少 rationale" % rid)
            if r.get("adjudicator") not in MEMBERS:
                ok = False
                details.append("%s 裁定人非法" % rid)
            exp = outcome_vs_initial(r.get("final"), a_map[rid], b_map[rid])
            if r.get("outcome_vs_initial") != exp:
                ok = False
                details.append("%s outcome 应为 %s" % (rid, exp))
            exp_init = {"a": {"decision": a_map[rid]["decision"], "reason": a_map[rid]["reason"]},
                        "b": {"decision": b_map[rid]["decision"], "reason": b_map[rid]["reason"]}}
            if r.get("initial") != exp_init:
                ok = False
                details.append("%s initial 与当前筛选意见不一致" % rid)
        for s in final_doc.get("stale_resolutions", []):
            if not isinstance(s, dict) or not s.get("stale_reason"):
                ok = False
                details.append("stale_resolutions 缺少 stale_reason")
        add("resolutions_valid", ok, "；".join(details[:6]) if details else "在效裁定 %d 条，归档裁定 %d 条" % (
            len(final_doc.get("resolved_items", [])), len(final_doc.get("stale_resolutions", []))))
        cf = compute_final(batch, screens["A"], screens["B"], final_doc.get("resolved_items", []))
        ok = final_doc.get("table") == cf["table"] and final_doc.get("summary") == cf["summary"]
        sm = cf["summary"]
        add("final_table_recomputed", ok, ("定稿 %d 条：保留 %d / 排除 %d / 待定 %d / 未决 %d，状态 %s" % (
            sm["records"], sm["final_include"], sm["final_exclude"], sm["deferred"], sm["pending"], sm["status"])) if ok else "定稿表或 summary 与重算不一致")
    else:
        add("resolutions_valid", False, "缺少 %s（或交接记录不完整）" % FINAL_FILE)
        add("final_table_recomputed", False, "缺少 %s（或交接记录不完整）" % FINAL_FILE)
    rp = wd / REPORT_FILE
    contrib_ok = False
    contrib_detail = "缺少 " + REPORT_FILE
    if final_doc is not None and m is not None and rp.is_file():
        try:
            report_doc, _ = read_json(rp, REPORT_FILE)
            if isinstance(report_doc, dict):
                core = contribution_core(batch, screens["A"], screens["B"], final_doc)
                bad = [k for k in ("counts", "merge_counts", "agreement", "members", "outcomes", "resolved_total", "stale_resolutions", "disagreement_table") if report_doc.get(k) != core[k]]
                log = load_log(wd)
                if report_doc.get("handoff_chain") != export_chain(log):
                    bad.append("handoff_chain")
                arts = report_doc.get("artifacts") or {}
                for rel in CHAIN_FILES:
                    p = wd / rel
                    if not p.is_file() or arts.get(rel) != sha256_bytes(p.read_bytes()):
                        bad.append("artifacts:" + rel)
                if report_doc.get("batch_id") != batch["batch_id"] or report_doc.get("batch_sha256") != bsha:
                    bad.append("batch 链")
                contrib_ok = not bad
                contrib_detail = "贡献报告与重算一致" if contrib_ok else "不一致项: " + ", ".join(bad[:6])
            else:
                contrib_detail = "贡献报告不是 JSON 对象"
        except (CoWorkError, KeyError, TypeError) as exc:
            contrib_detail = "贡献报告无法核对: " + type(exc).__name__
    add("contributions_recomputed", contrib_ok, contrib_detail)
    log = load_log(wd)
    last = {}
    for e in log.get("entries", []):
        for o in e.get("outputs", []):
            if isinstance(o, dict) and o.get("file") and o.get("sha256"):
                last[o["file"]] = o["sha256"]
    ok = True
    details = []
    for rel in CHAIN_FILES:
        p = wd / rel
        if not p.is_file():
            ok = False
            details.append("缺少文件 " + rel)
        elif last.get(rel) != sha256_bytes(p.read_bytes()):
            ok = False
            details.append("哈希与台账最后记录不符: " + rel)
    add("artifact_hashes", ok, "；".join(details[:6]) if details else "%d 个产物与 workshop_log.json 最后记录的 sha256 一致" % len(CHAIN_FILES))
    entries = log.get("entries", [])
    ok = bool(entries)
    details = []
    if ok and entries[0].get("action") != "init":
        ok = False
        details.append("首条不是 init")
    if [e.get("seq") for e in entries] != list(range(1, len(entries) + 1)):
        ok = False
        details.append("seq 不连续")
    for e in entries:
        if e.get("actor") not in ("A", "B", "shared"):
            ok = False
            details.append("actor 非法: %s" % e.get("actor"))
            break
        if not isinstance(e.get("inputs"), list) or not isinstance(e.get("outputs"), list) or not isinstance(e.get("summary"), dict):
            ok = False
            details.append("条目字段不完整: seq %s" % e.get("seq"))
            break
    add("ledger_integrity", ok, "；".join(details[:6]) if details else "%d 条交接记录，动作 %s" % (len(entries), ",".join(e.get("action", "?") for e in entries)))
    complete = False
    wf_detail = "无法判定（定稿记录不可用）"
    if final_doc is not None:
        sm = final_doc.get("summary", {})
        stale_n = sum(len(s.get("stale", [])) for s in screens.values() if isinstance(s, dict))
        complete = sm.get("status") == "complete" and stale_n == 0
        wf_detail = "status=%s，未决 %d，待定 %d，待重筛 %d" % (sm.get("status"), sm.get("pending", 0), sm.get("deferred", 0), stale_n)
    add("workflow_complete", complete, wf_detail, critical=False)
    critical = [c for c in checks if c["critical"]]
    ok = all(c["ok"] for c in critical)
    artifacts = {}
    for rel in CHAIN_FILES + (REPORT_FILE,):
        p = wd / rel
        artifacts[rel] = sha256_bytes(p.read_bytes()) if p.is_file() else None
    report = {"protocol": PROTOCOL, "kind": "verify_report", "batch_id": batch["batch_id"], "batch_sha256": bsha,
              "batch_version": batch.get("version", 1), "ok": ok, "workflow_status": "complete" if complete else "needs_followup",
              "passed": sum(1 for c in critical if c["ok"]), "failed": sum(1 for c in critical if not c["ok"]),
              "checks": checks, "artifacts": artifacts}
    if write:
        write_text(wd / VERIFY_FILE, dumps(report))
    return report


def measure(ws):
    ws = Path(ws)
    batch, _ = load_batch(ws)
    fin, _ = read_json(ws / FINAL_FILE, "定稿记录")
    mrg, _ = read_json(ws / MERGE_JSON, "分歧清单")
    rep, _ = read_json(ws / VERIFY_FILE, "核对报告")
    log = load_log(ws)
    sa, _ = read_json(ws / SCREEN_FILES["A"], "交接记录")
    sb, _ = read_json(ws / SCREEN_FILES["B"], "交接记录")
    sm = fin["summary"]
    return {"records": sm["records"], "final_include": sm["final_include"], "final_exclude": sm["final_exclude"],
            "pending": sm["pending"], "deferred": sm["deferred"], "status": sm["status"],
            "raw_agreement": mrg["agreement"]["raw_rate"], "cohen_kappa": mrg["agreement"]["cohen_kappa_include_vs_not"],
            "disagree": mrg["counts"]["disagree"], "needs_discussion": mrg["counts"]["needs_discussion"],
            "resolved": len(fin["resolved_items"]), "stale_resolutions": len(fin.get("stale_resolutions", [])),
            "archived_decisions": {"A": len(sa.get("archived", [])), "B": len(sb.get("archived", []))},
            "revisions": len(batch.get("revisions", [])), "handoff_entries": len(log["entries"]),
            "verify_ok": rep["ok"], "verify_passed": rep["passed"], "workflow_status": rep["workflow_status"]}


def do_demo(outdir, assets_dir=None):
    out = Path(outdir)
    if out.exists() and any(out.iterdir()):
        raise CoWorkError("demo 输出目录必须为空或不存在: " + out.name)
    out.mkdir(parents=True, exist_ok=True)
    assets = Path(assets_dir) if assets_dir else (Path(__file__).resolve().parent.parent / "assets")
    if not assets.is_dir():
        raise CoWorkError("找不到样例目录 assets（可用 --assets 指定）")
    gs = assets / "green_space"
    od = assets / "other_domain"

    def need(p):
        if not Path(p).is_file():
            raise CoWorkError("缺少样例输入文件: " + Path(p).name)
        return str(p)

    materials = {}
    ws1 = out / "green_space_v1"
    do_init(ws1, need(gs / "batch.json"), by="A", session="handoff-0-setup")
    do_screen(ws1, "A", need(gs / "screen_a.json"), "initial", "handoff-1-a-independent")
    do_screen(ws1, "B", need(gs / "screen_b.json"), "initial", "handoff-1-b-independent")
    do_merge(ws1, by="B", session="handoff-2-b-review")
    do_screen(ws1, "B", need(gs / "screen_b_supplement.json"), "supplement", "handoff-2-b-review")
    do_merge(ws1, by="B", session="handoff-2-b-review")
    do_resolve(ws1, "B", need(gs / "resolutions.json"), session="handoff-3-b-adjudicate")
    do_finalize(ws1, by="A", session="handoff-3-a-confirm")
    do_verify(ws1)
    materials["green_space_v1"] = measure(ws1)
    ws2 = out / "green_space_v2"
    shutil.copytree(ws1, ws2)
    do_revise(ws2, need(gs / "patch_v2.json"), by="A", session="handoff-4-a-revise")
    do_screen(ws2, "A", need(gs / "screen_a_rescreen_v2.json"), "supplement", "handoff-4-a-rescreen")
    do_screen(ws2, "B", need(gs / "screen_b_rescreen_v2.json"), "supplement", "handoff-4-b-rescreen")
    do_merge(ws2, by="B", session="handoff-5-b-review")
    do_resolve(ws2, "B", need(gs / "resolutions_v2.json"), session="handoff-5-b-adjudicate")
    do_finalize(ws2, by="A", session="handoff-5-a-confirm")
    do_verify(ws2)
    materials["green_space_v2"] = measure(ws2)
    ws3 = out / "other_domain"
    do_init(ws3, need(od / "batch.json"), by="A", session="handoff-0-setup")
    do_screen(ws3, "A", need(od / "screen_a.json"), "initial", "handoff-1-a-independent")
    do_screen(ws3, "B", need(od / "screen_b.csv"), "initial", "handoff-1-b-independent")
    do_merge(ws3, by="B", session="handoff-2-b-review")
    do_resolve(ws3, "B", need(od / "resolutions.json"), session="handoff-3-b-adjudicate")
    do_finalize(ws3, by="A", session="handoff-3-a-confirm")
    do_verify(ws3)
    materials["other_domain"] = measure(ws3)
    summary = {"protocol": PROTOCOL, "kind": "demo_summary",
               "note": "全部输入为自造脱敏合成样例；A/B 两个角色均由作者按剧本自测，不是真实合作者的使用记录，也不代表官方评分。",
               "materials": materials,
               "layout": {"green_space_v1": "第一次协作全流程（B 独立筛选漏 1 条 -> 分歧清单 -> B 补筛 -> 第二轮合并 -> 裁定 -> 定稿核对）",
                          "green_space_v2": "在 v1 工作区副本上修订材料（1 更新勘误、1 补充更新、1 撤稿、1 新增）后复筛、重裁与定稿",
                          "other_domain": "换一份材料（不同主题、B 用 CSV 提交）走通同一流程"}}
    write_text(out / "demo_summary.json", dumps(summary))
    return {"ok": True, "action": "demo", "materials": materials, "summary_file": "demo_summary.json"}


def build_parser():
    parser = argparse.ArgumentParser(prog="cowork.py", description="plugin-team: 双人文献筛选协作协议（离线、纯标准库、确定性）")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("init", help="初始化工作区并固化材料")
    p.add_argument("workdir")
    p.add_argument("--batch", required=True)
    p.add_argument("--by", default="shared")
    p.add_argument("--session", default="")
    p = sub.add_parser("screen", help="导入一位成员的独立筛选（JSON 或 CSV）")
    p.add_argument("workdir")
    p.add_argument("--member", required=True)
    p.add_argument("--input", required=True)
    p.add_argument("--round", dest="round_name", default="initial")
    p.add_argument("--session", default="")
    p = sub.add_parser("merge", help="按编号合并两份独立筛选，只展开分歧/待筛条目")
    p.add_argument("workdir")
    p.add_argument("--by", default="shared")
    p.add_argument("--session", default="")
    p = sub.add_parser("resolve", help="记录分歧条目的最终决定、依据与裁定人")
    p.add_argument("workdir")
    p.add_argument("--member", required=True)
    p.add_argument("--input", required=True)
    p.add_argument("--session", default="")
    p = sub.add_parser("finalize", help="生成定稿清单与双方贡献报告")
    p.add_argument("workdir")
    p.add_argument("--by", default="shared")
    p.add_argument("--session", default="")
    p = sub.add_parser("verify", help="独立重算并核对全部产物")
    p.add_argument("workdir")
    p.add_argument("--no-write", action="store_true")
    p = sub.add_parser("revise", help="修订材料（新增/更新/撤稿），失效旧决定与旧裁定")
    p.add_argument("workdir")
    p.add_argument("--patch", required=True)
    p.add_argument("--by", default="shared")
    p.add_argument("--session", default="")
    p = sub.add_parser("demo", help="用随附自造样例跑通全部材料与修订流程")
    p.add_argument("outdir")
    p.add_argument("--assets", default=None)
    return parser


def run_cli(argv=None):
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 2
    try:
        if args.command == "init":
            res = do_init(args.workdir, args.batch, args.by, args.session)
            rc = 0
        elif args.command == "screen":
            res = do_screen(args.workdir, args.member, args.input, args.round_name, args.session)
            rc = 0
        elif args.command == "merge":
            res = do_merge(args.workdir, args.by, args.session)
            rc = 0
        elif args.command == "resolve":
            res = do_resolve(args.workdir, args.member, args.input, args.session)
            rc = 0
        elif args.command == "finalize":
            res = do_finalize(args.workdir, args.by, args.session)
            rc = 0
        elif args.command == "revise":
            res = do_revise(args.workdir, args.patch, args.by, args.session)
            rc = 0
        elif args.command == "verify":
            res = do_verify(args.workdir, write=not args.no_write)
            rc = 0 if res["ok"] else 1
        else:
            res = do_demo(args.outdir, args.assets)
            rc = 0
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return rc
    except CoWorkError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2
    except Exception as exc:  # 顶层兜底：不输出 traceback
        print(json.dumps({"ok": False, "error": "未预期错误: %s: %s" % (type(exc).__name__, str(exc)[:200])}, ensure_ascii=False))
        return 2


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    return run_cli()


if __name__ == "__main__":
    sys.exit(main())
