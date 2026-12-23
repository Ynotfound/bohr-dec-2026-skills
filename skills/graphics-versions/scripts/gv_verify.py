"""gv_verify.py - result.json contract mapping, changelog, comparison sheet and verification."""
import json
from pathlib import Path

from gv_case import case_contract, get_case_id
from gv_png import Image, PNGError, read_png, sha256_file, verdicts, write_png


META_KEYS = ("description", "notes", "note", "version", "schema_version", "title", "type",
             "required", "additionalproperties", "$schema", "comment", "examples")


FIELD_ALIASES = {
    "case_id": ("case_id", "caseid", "id"),
    "status": ("status", "state", "overall_status"),
    "rounds": ("rounds", "edits", "modifications", "history", "round_records"),
    "versions": ("versions", "version_history", "lineage"),
    "artifacts": ("artifacts", "outputs", "files", "deliverables", "output_files"),
    "changelog": ("changelog", "change_log", "change_log_file", "change_record", "modification_log",
                  "changelog_file", "changes_log"),
    "comparison": ("comparison", "compare", "comparison_file", "before_after", "comparison_image",
                   "before_after_comparison"),
    "metrics": ("metrics", "verification", "audit", "checks", "quality_metrics"),
    "summary": ("summary", "overview", "result_summary"),
    "uncertainties": ("uncertainties", "limitations", "issues", "warnings", "open_questions"),
    "base_versions": ("base_versions", "base_version", "base_images"),
    "final_images": ("final_images", "final_image", "final_output", "output_images", "output_image",
                     "image", "result_image"),
    "targets": ("targets", "target", "target_objects", "modified_regions"),
    "changes": ("changes", "change", "modifications_summary", "instructions"),
    "protected": ("protected", "protected_regions", "protect", "preserved_regions", "protection"),
    "notes": ("notes", "note", "method_notes"),
}


def contract_fields(contract):
    fields = []

    def add(name):
        if isinstance(name, str):
            nm = name.strip()
            if nm and nm not in fields and nm.lower() not in META_KEYS:
                fields.append(nm)

    def from_list(lst):
        for item in lst:
            if isinstance(item, str):
                add(item)
            elif isinstance(item, dict):
                for k in ("name", "key", "field", "id"):
                    if isinstance(item.get(k), str):
                        add(item[k])
                        break

    if contract is None:
        return fields
    if isinstance(contract, list):
        from_list(contract)
        return fields
    if not isinstance(contract, dict):
        return fields
    found = False
    for key in ("required_fields", "mandatory_fields", "required", "fields", "outputs"):
        val = contract.get(key)
        if isinstance(val, list):
            found = True
            from_list(val)
        elif isinstance(val, dict):
            found = True
            for k, v in val.items():
                add(k)
                if isinstance(v, dict) and isinstance(v.get("name"), str):
                    add(v["name"])
    schema = contract.get("schema")
    if not isinstance(schema, dict) and ("properties" in contract or "required" in contract):
        schema = contract
    if isinstance(schema, dict):
        props = schema.get("properties")
        if isinstance(props, dict):
            found = True
            for k in props:
                add(k)
        req = schema.get("required")
        if isinstance(req, list):
            found = True
            from_list(req)
    if not found:
        for k, v in contract.items():
            if k.lower() in META_KEYS or k.startswith("$"):
                continue
            if isinstance(v, (str, bool)) or v is None:
                add(k)
            elif isinstance(v, dict):
                if any(t in v for t in ("type", "description", "required", "format", "enum")):
                    add(k)
                else:
                    for kk in v:
                        add(kk)
            elif isinstance(v, list):
                add(k)
    return fields


def resolve_field(name, ctx):
    key = str(name).strip().lower().replace("-", "_").replace(" ", "_")
    for group, aliases in FIELD_ALIASES.items():
        if key == group or key in aliases:
            return group, ctx.get(group)
    return None, None


def _artifact_index(outdir):
    idx = {}
    p = Path(outdir)
    if p.is_dir():
        for f in sorted(p.iterdir()):
            if f.is_file():
                idx[f.name] = f
    return idx


def _sha(path):
    try:
        return sha256_file(path)
    except OSError:
        return None


def build_result(case, plan, outdir, audit=None):
    outdir = Path(outdir)
    idx = _artifact_index(outdir)

    def first_name(cands):
        for c in cands:
            if c in idx:
                return c
        return None

    case_id = plan.get("case_id") if isinstance(plan, dict) else None
    if case_id is None:
        case_id = get_case_id(case)
    rounds_plan = plan.get("rounds", []) if isinstance(plan, dict) else []
    rounds_out = []
    all_done = bool(rounds_plan)
    any_audit_fail = False
    for rp in rounds_plan:
        rid = rp.get("round_id")
        final_file = first_name(["final_%s.png" % rid, "%s_final.png" % rid])
        raw_file = first_name(["raw_%s.png" % rid, "%s_raw.png" % rid])
        mask_file = first_name(["mask_%s.png" % rid, "%s_mask.png" % rid])
        prompt_file = first_name(["prompt_%s.md" % rid, "%s_prompt.md" % rid])
        audit_rec = None
        if isinstance(audit, dict):
            if isinstance(audit.get("rounds"), dict):
                audit_rec = audit["rounds"].get(rid)
            elif isinstance(audit.get("rounds"), list):
                for item in audit["rounds"]:
                    if isinstance(item, dict) and item.get("round_id") == rid:
                        audit_rec = item
                        break
            if audit_rec is None and rid in audit:
                audit_rec = audit.get(rid)
        verdict_codes = []
        if isinstance(audit_rec, dict):
            verdict_codes = list(audit_rec.get("verdicts") or [])
            fs = audit_rec.get("final_stats")
            if not verdict_codes and isinstance(fs, dict) and fs.get("same_dimensions") is not None:
                verdict_codes = verdicts(fs, mask_given=fs.get("mask_pixels") is not None)
            audit_rec = dict(audit_rec)
            audit_rec["verdicts"] = verdict_codes
        bad = [c for c in verdict_codes if c in ("PROTECTED_VIOLATION", "DIMENSION_MISMATCH", "NO_CHANGE", "EDIT_NO_EFFECT")]
        if bad:
            any_audit_fail = True
        plan_status = rp.get("status", "ok")
        if plan_status == "blocked":
            rstatus = "blocked"
        elif final_file:
            rstatus = "done"
        elif plan_status == "needs_confirmation":
            rstatus = "needs_confirmation"
        else:
            rstatus = "pending"
        if rstatus != "done":
            all_done = False
        rec = {
            "round_id": rid,
            "index": rp.get("index"),
            "status": rstatus,
            "plan_status": plan_status,
            "base_ref": rp.get("base_ref"),
            "base_ref_how": rp.get("base_ref_how"),
            "base_version": rp.get("base_version"),
            "base_file": rp.get("base_file"),
            "base_sha256": rp.get("base_sha256"),
            "produced_version": rp.get("produced_version"),
            "inherited_rounds": rp.get("inherited_rounds", []),
            "inherited_missing_confirmed": rp.get("inherited_missing_confirmed", []),
            "is_branch": rp.get("is_branch", False),
            "targets": [{"name": t.get("name")} for t in rp.get("targets", [])],
            "change": (rp.get("change") or {}).get("text", ""),
            "protected": [p.get("name") for p in rp.get("protect", [])],
            "assets": [a.get("file") for a in rp.get("assets", [])],
            "prompt": prompt_file,
            "mask": mask_file,
            "raw_output": raw_file,
            "final_image": final_file,
            "final_sha256": _sha(idx[final_file]) if final_file else None,
            "audit": audit_rec,
            "issues": rp.get("issues", []),
        }
        rounds_out.append(rec)

    artifacts = []
    for _name, p in sorted(idx.items()):
        if p.name in ("result.json", "result.json.tmp"):
            continue
        artifacts.append({"file": p.name, "bytes": p.stat().st_size, "sha256": _sha(p)})
    changelog = "changelog.md" if "changelog.md" in idx else None
    comparison = first_name(["compare.png", "comparison.png"])
    final_images = [r["final_image"] for r in rounds_out if r["final_image"]]
    versions = []
    for r in rounds_out:
        versions.append({
            "version": r["produced_version"],
            "round_id": r["round_id"],
            "parent_version": r["base_version"],
            "inherited_rounds": r["inherited_rounds"],
            "final_image": r["final_image"],
            "sha256": r["final_sha256"],
            "status": r["status"],
        })

    blockers = plan.get("blockers", []) if isinstance(plan, dict) else []
    warnings = plan.get("warnings", []) if isinstance(plan, dict) else []
    uncertainties = []
    if isinstance(plan, dict):
        for u in list(plan.get("uncertainties", [])) + list(plan.get("blockers", [])):
            uncertainties.append({"round_id": u.get("round_id"), "code": u.get("code"),
                                  "message": u.get("message") or u.get("detail") or ""})
        for w in plan.get("warnings", []):
            uncertainties.append({"round_id": w.get("round_id"), "code": w.get("code"),
                                  "message": w.get("message") or "", "severity": "warning"})
    for r in rounds_out:
        if r["status"] == "pending":
            uncertainties.append({"round_id": r["round_id"], "code": "ROUND_PENDING", "message": "final image not produced yet"})
        if r["status"] == "blocked":
            uncertainties.append({"round_id": r["round_id"], "code": "ROUND_BLOCKED", "message": "round blocked by plan"})
        arec = r.get("audit") if isinstance(r.get("audit"), dict) else {}
        for c in (arec.get("verdicts") or []):
            if c in ("PROTECTED_VIOLATION", "PROTECTED_DRIFT", "DIMENSION_MISMATCH", "NO_CHANGE", "EDIT_NO_EFFECT"):
                uncertainties.append({"round_id": r["round_id"], "code": c, "message": "audit verdict on final output"})

    if blockers or (isinstance(plan, dict) and plan.get("status") == "blocked"):
        status = "blocked"
    elif all_done and not any_audit_fail and not uncertainties:
        status = "ok"
    else:
        status = "partial"

    summary = {
        "rounds_total": len(rounds_out),
        "rounds_done": sum(1 for r in rounds_out if r["status"] == "done"),
        "rounds_pending": sum(1 for r in rounds_out if r["status"] == "pending"),
        "rounds_blocked": sum(1 for r in rounds_out if r["status"] == "blocked"),
        "blockers": len(blockers),
        "warnings": len(warnings),
        "uncertainties": len(uncertainties),
    }
    notes = [
        "result.json 由 graphics-versions Skill 的 gv.py 生成；图像由运行环境提供的生图工具产生（如有）。",
        "像素校验为 8 位非隔行 PNG 的逐像素统计；非 PNG 或未能解码的轮次未做像素级校验。",
        "status 语义：ok=全部轮次完成且无阻塞/警告/不确定项；partial=有未完成、警告或待确认项；blocked=计划阻塞。",
    ]
    ctx = {
        "case_id": case_id,
        "status": status,
        "rounds": rounds_out,
        "versions": versions,
        "artifacts": artifacts,
        "changelog": changelog,
        "comparison": comparison,
        "metrics": (audit.get("summary") if isinstance(audit, dict) else None),
        "summary": summary,
        "uncertainties": uncertainties,
        "base_versions": [r["base_version"] for r in rounds_out],
        "final_images": final_images,
        "targets": [t["name"] for r in rounds_out for t in r["targets"]],
        "changes": [r["change"] for r in rounds_out],
        "protected": sorted({p for r in rounds_out for p in r["protected"] if p}),
        "notes": notes,
    }
    contract = case_contract(case)
    fields = contract_fields(contract)
    result = {
        "case_id": case_id,
        "status": status,
        "skill": {"name": "graphics-versions", "entry": "SKILL.md", "generator": "scripts/gv.py"},
        "contract_fields": fields,
        "missing_contract_fields": [],
        "rounds": rounds_out,
        "versions": versions,
        "artifacts": artifacts,
        "changelog": changelog,
        "comparison": comparison,
        "metrics": ctx["metrics"],
        "summary": summary,
        "uncertainties": uncertainties,
        "warnings": warnings,
        "notes": notes,
    }
    missing = []
    for f in fields:
        group, val = resolve_field(f, ctx)
        if group is not None:
            result[f] = val
        else:
            result[f] = None
            missing.append(f)
    result["missing_contract_fields"] = missing
    return result


def write_json(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf8", newline="\n")
    tmp.replace(p)
    return p


def build_compare_sheet(pairs, out_path, gap=8):
    imgs = []
    for left, right in pairs:
        try:
            a = read_png(left)
            b = read_png(right)
        except PNGError:
            continue
        if (a.width, a.height) != (b.width, b.height):
            continue
        imgs.append((a, b))
    if not imgs:
        return None
    w, h = imgs[0][0].width, imgs[0][0].height
    imgs = [(a, b) for a, b in imgs if a.width == w and a.height == h]
    rows = len(imgs)
    out_w = 2 * w + gap
    out_h = rows * h + (rows - 1) * gap
    sheet = Image(out_w, out_h, fill=(32, 32, 36, 255))
    for r, (a, b) in enumerate(imgs):
        y0 = r * (h + gap)
        for src, x0 in ((a, 0), (b, w + gap)):
            for y in range(h):
                sb = y * w * 4
                db = ((y0 + y) * out_w + x0) * 4
                sheet.pixels[db:db + w * 4] = src.pixels[sb:sb + w * 4]
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    write_png(p, sheet, with_alpha=False)
    return p


def _cell(text):
    return str(text if text is not None else "").replace("|", "/").replace("\n", " ").strip()


def write_changelog(case, result, outdir):
    outdir = Path(outdir)
    rounds = result.get("rounds", [])
    lines = []
    lines.append("# 修改记录 / Change Log")
    lines.append("")
    lines.append("- case_id: `%s`" % result.get("case_id"))
    lines.append("- 整体状态: `%s`" % result.get("status"))
    lines.append("- 生成工具: graphics-versions Skill (`scripts/gv.py finalize`)")
    lines.append("- 说明: 本记录由脚本依据 case 输入、plan 与 audit 指标生成；未执行的轮次如实标记为 pending/blocked/needs_confirmation。")
    lines.append("")
    lines.append("| 轮次 | 底图版本 | 目标 | 修改 | 保护范围 | 结果文件 | 状态 | 掩膜外变化比例 | 继承前轮 |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for r in rounds:
        rec = r.get("audit") if isinstance(r.get("audit"), dict) else {}
        stats = rec.get("final_stats") if isinstance(rec.get("final_stats"), dict) else {}
        out_ratio = stats.get("outside_changed_ratio")
        out_txt = ("%.3f%%" % (out_ratio * 100.0)) if isinstance(out_ratio, (int, float)) else "-"
        targets = "、".join(t.get("name", "") for t in r.get("targets", [])) or "-"
        prot = "、".join(p for p in r.get("protected", []) if p) or "-"
        inh = "、".join(r.get("inherited_rounds", [])) or "-"
        lines.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            _cell(r.get("round_id")), _cell(r.get("base_version")), _cell(targets), _cell(r.get("change")),
            _cell(prot), _cell(r.get("final_image") or "-"), _cell(r.get("status")), _cell(out_txt), _cell(inh)))
    lines.append("")
    lines.append("## 逐轮说明")
    lines.append("")
    for r in rounds:
        lines.append("### %s（版本 %s）" % (r.get("round_id"), r.get("produced_version")))
        lines.append("")
        lines.append("- 底图: `%s`（引用 `%s`，解析方式 %s，文件 `%s`，SHA-256 `%s`）" % (
            r.get("base_version"), r.get("base_ref"), r.get("base_ref_how"), r.get("base_file"),
            r.get("base_sha256") or "未计算"))
        lines.append("- 继承的已确认修改: %s" % ("、".join(r.get("inherited_rounds", [])) or "无"))
        if r.get("inherited_missing_confirmed"):
            lines.append("- **未继承的已确认修改**: %s（旧底图/分支导致；见不确定项）" % "、".join(r["inherited_missing_confirmed"]))
        lines.append("- 目标: %s" % ("、".join(t.get("name", "") for t in r.get("targets", [])) or "见修改说明"))
        lines.append("- 修改: %s" % (r.get("change") or "（空）"))
        lines.append("- 保护范围: %s；默认保护目标掩膜外全部像素" % ("、".join(p for p in r.get("protected", []) if p) or "无显式项"))
        lines.append("- 文件: prompt=`%s` mask=`%s` raw=`%s` final=`%s`（SHA-256 `%s`）" % (
            r.get("prompt") or "-", r.get("mask") or "-", r.get("raw_output") or "-",
            r.get("final_image") or "-", r.get("final_sha256") or "未生成"))
        rec = r.get("audit") if isinstance(r.get("audit"), dict) else None
        if rec:
            stats = rec.get("final_stats") or {}
            ic = rec.get("inherited_check") or {}
            lines.append("- 校验: inside_changed_ratio=%s, outside_changed_ratio=%s, verdicts=%s, inherited_changed_ratio=%s" % (
                stats.get("inside_changed_ratio"), stats.get("outside_changed_ratio"),
                ",".join(rec.get("verdicts") or []) or "clean", ic.get("changed_ratio")))
            if rec.get("naive_stats"):
                ns = rec["naive_stats"]
                lines.append("- 朴素整图重生成对照: outside_changed_ratio=%s, verdicts=%s（仅自测对照记录）" % (
                    ns.get("outside_changed_ratio"), ",".join(rec.get("naive_verdicts") or []) or "clean"))
        else:
            lines.append("- 校验: 未记录 audit（未做或未保存像素级校验）")
        if r.get("issues"):
            lines.append("- 计划提示码: %s" % ", ".join(r["issues"]))
        lines.append("")
    if result.get("uncertainties"):
        lines.append("## 不确定项与限制")
        lines.append("")
        for u in result["uncertainties"]:
            lines.append("- [%s] %s%s" % (u.get("code"), ("%s: " % u.get("round_id")) if u.get("round_id") else "", u.get("message") or ""))
        lines.append("")
    p = outdir / "changelog.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(lines).rstrip() + "\n", encoding="utf8", newline="\n")
    return p


def finalize_outputs(case, plan, outdir, audit=None):
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    idx = _artifact_index(outdir)
    pairs = []
    for rp in plan.get("rounds", []) if isinstance(plan, dict) else []:
        rid = rp.get("round_id")
        fin = None
        for cand in ("final_%s.png" % rid, "%s_final.png" % rid):
            if cand in idx:
                fin = cand
                break
        if not fin:
            continue
        base_path = None
        bpath = rp.get("base_file_path")
        if bpath and Path(bpath).is_file():
            base_path = Path(bpath)
        else:
            bf = rp.get("base_file")
            if bf and (outdir / bf).is_file():
                base_path = outdir / bf
        if base_path is not None:
            pairs.append((base_path, idx[fin]))
    if pairs:
        build_compare_sheet(pairs, outdir / "compare.png")
    result = build_result(case, plan, outdir, audit=audit)
    write_changelog(case, result, outdir)
    result = build_result(case, plan, outdir, audit=audit)
    write_json(outdir / "result.json", result)
    return result


def verify_result(case, result, outdir, plan=None):
    outdir = Path(outdir)
    checks = []

    def check(name, ok, detail=""):
        checks.append({"check": name, "ok": bool(ok), "detail": str(detail)})

    exp_id = get_case_id(case)
    check("case_id_matches", result.get("case_id") == exp_id, "result=%r expected=%r" % (result.get("case_id"), exp_id))
    contract = case_contract(case)
    fields = contract_fields(contract)
    missing = result.get("missing_contract_fields") or []
    for f in fields:
        ok = (f in result) and (f not in missing)
        check("contract_field:" + f, ok, "present" if ok else "missing or unmapped")
    rounds = result.get("rounds")
    check("rounds_is_list", isinstance(rounds, list), type(rounds).__name__)
    if isinstance(rounds, list):
        check("rounds_non_empty", bool(rounds), len(rounds))
        pr = plan.get("rounds") if isinstance(plan, dict) else None
        if isinstance(pr, list):
            check("round_count", len(rounds) == len(pr), "%d vs %d" % (len(rounds), len(pr)))
            check("round_order", [r.get("round_id") for r in rounds] == [r.get("round_id") for r in pr], "")
        ids = [r.get("round_id") for r in rounds]
        for i, r in enumerate(rounds):
            rid = r.get("round_id")
            check("round_%s_base_version" % rid, bool(str(r.get("base_version") or "").strip()), r.get("base_version"))
            check("round_%s_change" % rid, bool(str(r.get("change") or "").strip()), "")
            check("round_%s_targets" % rid, bool(r.get("targets")), "")
            inh = r.get("inherited_rounds") or []
            check("round_%s_inherited_known" % rid, all(x in ids[:i] for x in inh), inh)
            if r.get("base_ref_how") == "previous" and i > 0:
                check("round_%s_previous_inherited" % rid, ids[i - 1] in inh, inh)
            fin = r.get("final_image")
            if r.get("status") == "done":
                fp = outdir / str(fin) if fin else None
                exists = bool(fp and fp.is_file())
                check("round_%s_final_exists" % rid, exists, fin)
                if exists and r.get("final_sha256"):
                    check("round_%s_final_sha256" % rid, _sha(fp) == r.get("final_sha256"), "")
                arec = r.get("audit")
                if isinstance(arec, dict):
                    bad = [c for c in (arec.get("verdicts") or [])
                           if c in ("PROTECTED_VIOLATION", "DIMENSION_MISMATCH", "NO_CHANGE", "EDIT_NO_EFFECT")]
                    check("round_%s_audit_clean" % rid, not bad, ",".join(bad))
            elif r.get("status") not in ("pending", "blocked", "needs_confirmation"):
                check("round_%s_status_valid" % rid, False, r.get("status"))
    for key in ("changelog", "comparison"):
        v = result.get(key)
        if isinstance(v, str) and v:
            check(key + "_exists", (outdir / v).is_file(), v)
    arts = result.get("artifacts")
    if isinstance(arts, list):
        for a in arts:
            fn = a.get("file") if isinstance(a, dict) else str(a)
            if fn:
                ok = (outdir / fn).is_file()
                check("artifact_exists:" + fn, ok, fn)
                if ok and isinstance(a, dict) and a.get("sha256"):
                    check("artifact_sha256:" + fn, _sha(outdir / fn) == a.get("sha256"), fn)
    elif isinstance(arts, dict):
        for _k, v in arts.items():
            fn = v if isinstance(v, str) else (v.get("file") if isinstance(v, dict) else None)
            if fn:
                check("artifact_exists:" + str(fn), (outdir / fn).is_file(), str(fn))
    check("status_present", result.get("status") in ("ok", "partial", "blocked"), result.get("status"))
    failed = [c for c in checks if not c["ok"]]
    return {"ok": not failed, "passed": len(checks) - len(failed), "total": len(checks), "failed": failed, "checks": checks}
