"""gv_case.py - case parsing, version-graph resolution, edit normalization and prompt packing."""
import json
import re
from pathlib import Path

from gv_png import (PNGError, RegionError, normalize_region, read_png, region_mask,
                    sha256_file)


class CaseError(Exception):
    pass


IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff")
ROUND_KEYS = ("rounds", "edits", "requests", "modifications", "steps", "iterations", "operations", "history")
VERSION_KEYS = ("versions", "version_history", "version_map", "snapshots", "revisions")
WRAPPER_KEYS = ("case", "input", "task", "data", "payload", "request")
ID_KEYS = ("round_id", "id", "round", "step", "name", "version_id", "version")
BASE_KEYS = ("base_version", "base", "based_on", "base_image", "source_version", "parent", "parent_version",
             "input_version", "from", "底图版本", "基础版本", "基于", "底图")
CHANGE_KEYS = ("change", "modification", "edit", "instruction", "change_description", "request", "prompt",
               "修改说明", "修改", "改动")
TARGET_KEYS = ("target", "target_object", "object", "target_region", "region", "edit_region", "targets", "objects",
               "修改对象", "目标对象", "目标区域", "目标")
PROTECT_KEYS = ("protect", "protected", "protected_regions", "keep", "preserve", "do_not_change",
                "保护范围", "保护", "保留")
ASSET_KEYS = ("assets", "replacement_assets", "references", "replacement_asset", "素材", "替换素材")
OUTPUT_KEYS = ("output_version", "produces", "result_version", "outputs_version", "creates_version")
PRODUCE_FILE_KEYS = ("output_file", "output_image", "result_image", "result_file", "result", "output")
FILE_KEYS = ("file", "image", "path", "file_path", "image_file", "output_file", "output_image",
             "result_image", "filename")
ORIGINAL_FILE_KEYS = ("original_image", "source_image", "input_image", "original", "source",
                      "base_image", "image", "image_file", "原图", "原始图像")
CASE_ID_KEYS = ("case_id", "id", "challenge_case_id", "sample_id")
CONTRACT_KEYS = ("output_contract", "contract", "output_schema", "result_contract")
STATUS_BAD = ("rejected", "discarded", "draft", "cancelled", "canceled", "未确认", "待确认", "作废", "已撤回")
BRANCH_WORDS = ("branch", "revert", "rollback", "fork", "分支", "回退", "恢复", "基于旧版", "回到旧版", "旧版底图")
ROOT_WORDS = {"original", "orig", "source", "input", "root", "base", "initial",
              "原图", "原始", "初始", "初始版本", "原版", "底图", "基础版本", "第0版", "v0", "version 0",
              "round 0", "r0", "0"}
PREV_WORDS = {"previous", "prev", "last", "prior", "earlier", "上一版", "上一轮", "前一轮", "前版",
              "前一次", "上一个", "上一版本", "上一轮结果", "上一轮修改", "同前", "沿用上一版"}


def load_case(path):
    p = Path(path)
    try:
        text = p.read_text("utf8")
    except OSError as exc:
        raise CaseError("cannot read case file: %s" % exc)
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as exc:
        raise CaseError("invalid JSON in case file: %s" % exc)
    if not isinstance(raw, dict):
        raise CaseError("case root must be a JSON object")
    return raw


def _iter_dicts(raw):
    yield raw
    for w in WRAPPER_KEYS:
        sub = raw.get(w)
        if isinstance(sub, dict):
            yield sub


def _round_items(raw):
    for d in _iter_dicts(raw):
        for key in ROUND_KEYS:
            val = d.get(key)
            if val is None:
                continue
            if isinstance(val, list):
                if not val:
                    continue
                items = []
                for idx, item in enumerate(val):
                    if isinstance(item, dict):
                        items.append((idx + 1, item))
                    else:
                        items.append((idx + 1, {"change": item}))
                return items, key
            if isinstance(val, dict):
                inner = None
                for lk in ("items", "list", "entries"):
                    if isinstance(val.get(lk), list):
                        inner = val[lk]
                        break
                if inner is None:
                    items = []
                    for idx, (rid, spec) in enumerate(val.items()):
                        if isinstance(spec, dict):
                            s = dict(spec)
                            s.setdefault("id", rid)
                        else:
                            s = {"id": rid, "change": spec}
                        items.append((idx + 1, s))
                    return items, key
                items = []
                for idx, item in enumerate(inner):
                    if isinstance(item, dict):
                        items.append((idx + 1, item))
                return items, key
    return [], None


def _version_items(raw):
    out = []
    for d in _iter_dicts(raw):
        for key in VERSION_KEYS:
            val = d.get(key)
            if not val:
                continue
            if isinstance(val, list):
                for item in val:
                    if isinstance(item, dict):
                        out.append(dict(item))
                    elif isinstance(item, str):
                        out.append({"id": item})
                return out
            if isinstance(val, dict):
                for vid, spec in val.items():
                    if isinstance(spec, dict):
                        s = dict(spec)
                    else:
                        s = {"file": str(spec)}
                    s.setdefault("id", vid)
                    out.append(s)
                return out
    return out


def _round_id(spec, idx):
    for k in ID_KEYS:
        v = spec.get(k)
        if isinstance(v, (str, int, float)) and str(v).strip():
            return str(v).strip()
    return "r%d" % idx


def _as_ref_text(val):
    if val is None:
        return None
    if isinstance(val, (str, int, float)):
        return str(val).strip()
    if isinstance(val, dict):
        for k in ("version", "version_id", "id", "round", "round_id", "ref", "name", "index", "版本"):
            if k in val and isinstance(val[k], (str, int, float)):
                return str(val[k]).strip()
        return json.dumps(val, ensure_ascii=False, sort_keys=True)
    if isinstance(val, list):
        return ", ".join(x for x in (_as_ref_text(v) for v in val) if x)
    return str(val)


def _is_image_name(name):
    return str(name).strip().lower().endswith(IMAGE_EXTS)


def _is_confirmed(status_val):
    if status_val is None:
        return True
    if isinstance(status_val, bool):
        return status_val
    s = str(status_val).strip().lower()
    return not any(bad in s for bad in STATUS_BAD)


def _has_branch_words(spec):
    try:
        text = json.dumps(spec, ensure_ascii=False).lower()
    except (TypeError, ValueError):
        text = str(spec).lower()
    return any(w in text for w in BRANCH_WORDS)


def parse_rounds(case):
    items, key = _round_items(case)
    rounds = []
    seen = set()
    for num, spec in items:
        rid = _round_id(spec, num)
        if rid in seen:
            raise CaseError("duplicate round id: %s" % rid)
        seen.add(rid)
        dlist = [spec]
        for wrap in ("input", "details", "detail"):
            if isinstance(spec.get(wrap), dict):
                dlist.append(spec[wrap])

        def first_val(keys, val_list):
            for d in dlist:
                for k in keys:
                    if k in d and d[k] not in val_list:
                        return d[k], k
            return None, None

        base_val, base_key = first_val(BASE_KEYS, (None, "", [], {}))
        base_ref = _as_ref_text(base_val)
        change_val, _ck = first_val(CHANGE_KEYS, (None, "", [], {}))
        target_val, _tk = first_val(TARGET_KEYS, (None, "", []))
        protect_val, _pk = first_val(PROTECT_KEYS, (None, "", []))
        asset_val, _ak = first_val(ASSET_KEYS, (None, "", []))
        out_ver = None
        for d in dlist:
            for k in OUTPUT_KEYS:
                if isinstance(d.get(k), (str, int, float)) and str(d[k]).strip():
                    out_ver = str(d[k]).strip()
                    break
            if out_ver:
                break
        produce_hints = []
        for d in dlist:
            for k in PRODUCE_FILE_KEYS:
                v = d.get(k)
                if isinstance(v, str) and v.strip():
                    produce_hints.append(v.strip())
                elif isinstance(v, dict):
                    for fk in FILE_KEYS:
                        if isinstance(v.get(fk), str) and v[fk].strip():
                            produce_hints.append(v[fk].strip())
                            break
        base_file_hint = None
        if isinstance(base_val, dict):
            for fk in FILE_KEYS:
                if isinstance(base_val.get(fk), str) and base_val[fk].strip():
                    base_file_hint = base_val[fk].strip()
                    break
        if base_file_hint is None:
            for d in dlist:
                for fk in ("base_image", "base_file", "base_path", "base_image_path"):
                    if isinstance(d.get(fk), str) and d[fk].strip():
                        base_file_hint = d[fk].strip()
                        break
                if base_file_hint:
                    break
        if base_file_hint is None and base_ref and _is_image_name(base_ref):
            base_file_hint = base_ref
        status_val = None
        for k in ("status", "state", "confirmed", "状态"):
            if k in spec:
                status_val = spec[k]
                break
        rounds.append({
            "round_id": rid,
            "index": num,
            "base_ref": base_ref,
            "base_ref_source": base_key,
            "base_file_hint": base_file_hint,
            "produced_version": out_ver or ("v%d" % num),
            "produced_version_explicit": out_ver is not None,
            "produced_file_hints": produce_hints,
            "targets": norm_targets(target_val),
            "change": norm_change(change_val),
            "protect": norm_protect(protect_val),
            "assets": norm_assets(asset_val),
            "status_hint": status_val,
            "confirmed": _is_confirmed(status_val),
            "branch_words": _has_branch_words(spec),
            "raw_keys": sorted(spec.keys()),
        })
    return rounds, key


def parse_versions(case):
    out = []
    seen = set()
    for item in _version_items(case):
        vid = None
        for k in ("id", "version", "version_id", "name", "label"):
            if isinstance(item.get(k), (str, int, float)) and str(item[k]).strip():
                vid = str(item[k]).strip()
                break
        if not vid or vid in seen:
            continue
        seen.add(vid)
        parent = None
        for k in ("parent", "base_version", "base", "based_on", "from", "source"):
            if isinstance(item.get(k), (str, int, float)) and str(item[k]).strip():
                parent = str(item[k]).strip()
                break
        file_hint = None
        for k in FILE_KEYS:
            if isinstance(item.get(k), str) and item[k].strip():
                file_hint = item[k].strip()
                break
        out.append({"id": vid, "parent_ref": parent, "file_hint": file_hint, "raw": item})
    return out


def original_info(case):
    info = {"file_hint": None, "version_id": None}
    for d in list(_iter_dicts(case)):
        for k in ORIGINAL_FILE_KEYS:
            v = d.get(k)
            if isinstance(v, str) and v.strip():
                info["file_hint"] = v.strip()
                break
            if isinstance(v, dict):
                for fk in FILE_KEYS:
                    if isinstance(v.get(fk), str) and v[fk].strip():
                        info["file_hint"] = v[fk].strip()
                        break
                for idk in ("id", "version", "version_id"):
                    if isinstance(v.get(idk), str) and v[idk].strip():
                        info["version_id"] = v[idk].strip()
                        break
                if info["file_hint"] or info["version_id"]:
                    break
        if info["file_hint"] or info["version_id"]:
            break
    return info


def get_case_id(case):
    for d in _iter_dicts(case):
        for k in CASE_ID_KEYS:
            v = d.get(k)
            if isinstance(v, (str, int, float)) and str(v).strip():
                return v if isinstance(v, str) else str(v)
    return None


def case_contract(case):
    for d in _iter_dicts(case):
        for k in CONTRACT_KEYS:
            if isinstance(d.get(k), (dict, list)) and d[k]:
                return d[k]
    return None


def _target_list(raw):
    if raw is None:
        return []
    if isinstance(raw, str):
        return [{"name": raw.strip()}] if raw.strip() else []
    if isinstance(raw, dict):
        for k in ("targets", "objects", "items"):
            if isinstance(raw.get(k), (list, dict, str)):
                return _target_list(raw[k])
        return [raw]
    if isinstance(raw, (list, tuple)):
        if len(raw) == 4 and all(isinstance(v, (int, float)) for v in raw):
            return [{"bbox": list(raw)}]
        out = []
        for t in raw:
            if isinstance(t, str) and t.strip():
                out.append({"name": t.strip()})
            elif isinstance(t, dict):
                out.append(t)
        return out
    return []


def norm_targets(raw):
    out = []
    for t in _target_list(raw):
        item = dict(t)
        name = None
        for k in ("name", "label", "text", "description", "desc", "object", "object_name", "id", "名称", "对象"):
            if isinstance(item.get(k), str) and item[k].strip():
                name = item[k].strip()
                break
        entry = {"name": name or "未命名目标", "raw_keys": sorted(item.keys())}
        region = None
        for k in ("region", "geometry", "area", "mask_region", "shape_region"):
            if isinstance(item.get(k), dict):
                region = item[k]
                break
        if region is None:
            reg = {}
            for k in ("bbox", "rect", "polygon", "points", "circle", "ellipse", "type", "unit", "normalized"):
                if k in item:
                    reg[k] = item[k]
            if any(k in reg for k in ("bbox", "rect", "polygon", "points", "circle", "ellipse", "type")):
                region = reg
        if region is not None:
            entry["region"] = region
            try:
                entry["canonical_region"] = normalize_region(region)
            except RegionError as exc:
                entry["region_error"] = str(exc)
        out.append(entry)
    return out


def norm_protect(raw):
    if raw is None:
        return []
    if isinstance(raw, str):
        return [{"name": raw.strip()}] if raw.strip() else []
    if isinstance(raw, dict):
        handled = False
        for k in ("regions", "items", "targets", "objects"):
            if k in raw:
                return norm_protect(raw[k])
        if not any(k in raw for k in ("bbox", "rect", "polygon", "points", "circle", "ellipse", "type",
                                      "region", "name", "description", "object", "label")):
            raw = list(raw.values())
            handled = True
        if not handled:
            raw = [raw]
    out = []
    if isinstance(raw, (list, tuple)):
        for item in raw:
            if isinstance(item, str):
                if item.strip():
                    out.append({"name": item.strip()})
            elif isinstance(item, dict):
                entry = {}
                nm = None
                for k in ("name", "label", "text", "object", "description", "id", "名称"):
                    if isinstance(item.get(k), str) and item[k].strip():
                        nm = item[k].strip()
                        break
                region = None
                if isinstance(item.get("region"), dict):
                    region = item["region"]
                else:
                    reg = {k: item[k] for k in ("bbox", "rect", "polygon", "points", "circle", "ellipse",
                                                 "type", "unit", "normalized") if k in item}
                    if any(k in reg for k in ("bbox", "rect", "polygon", "points", "circle", "ellipse", "type")):
                        region = reg
                entry["name"] = nm or "未命名保护对象"
                if region is not None:
                    entry["region"] = region
                    try:
                        entry["canonical_region"] = normalize_region(region)
                    except RegionError as exc:
                        entry["region_error"] = str(exc)
                out.append(entry)
    return out


def norm_change(raw):
    if raw is None:
        return {"text": "", "structured": {}, "keys": []}
    if isinstance(raw, str):
        return {"text": raw.strip(), "structured": {}, "keys": []}
    if isinstance(raw, dict):
        parts = []
        structured = {}
        for k, v in raw.items():
            if isinstance(v, (str, int, float)):
                structured[k] = v
                if k in ("instruction", "text", "description", "prompt", "summary", "说明", "描述"):
                    parts.append(str(v))
        if not parts:
            obj = structured.get("object") or structured.get("target") or structured.get("对象") or "目标对象"
            attr = structured.get("attribute") or structured.get("attr") or structured.get("属性")
            to = (structured.get("to") or structured.get("value") or structured.get("new")
                  or structured.get("改为") or structured.get("为"))
            frm = structured.get("from") or structured.get("old") or structured.get("原")
            if structured.get("color") or structured.get("颜色"):
                attr = attr or "颜色"
                to = to or structured.get("color") or structured.get("颜色")
            if structured.get("material") or structured.get("材质"):
                attr = attr or "材质"
                to = to or structured.get("material") or structured.get("材质")
            if structured.get("shape") or structured.get("形状"):
                attr = attr or "形状"
                to = to or structured.get("shape") or structured.get("形状")
            if structured.get("asset") or structured.get("replacement") or structured.get("替换素材"):
                attr = attr or "素材"
                to = to or structured.get("asset") or structured.get("replacement") or structured.get("替换素材")
            if to is not None:
                seg = "将%s的%s改为%s" % (obj, attr or "属性", to)
                if frm is not None:
                    seg += "（原为%s）" % frm
                parts.append(seg)
        return {"text": "；".join(parts).strip(), "structured": structured, "keys": sorted(raw.keys())}
    return {"text": str(raw).strip(), "structured": {}, "keys": []}


def norm_assets(raw):
    if raw is None:
        return []
    if isinstance(raw, (str, dict)):
        raw = [raw]
    out = []
    if isinstance(raw, (list, tuple)):
        for item in raw:
            if isinstance(item, str) and item.strip():
                out.append({"file": item.strip()})
            elif isinstance(item, dict):
                f = None
                for k in FILE_KEYS + ("asset", "name"):
                    if isinstance(item.get(k), str) and item[k].strip():
                        f = item[k].strip()
                        break
                e = {"file": f or ""}
                for k in ("role", "usage", "description", "note", "target"):
                    if isinstance(item.get(k), str) and item[k].strip():
                        e[k] = item[k].strip()
                out.append(e)
    return out


def _norm_key(text):
    t = str(text).strip().lower()
    t = t.replace("（", "(").replace("）", ")").replace("：", ":")
    t = re.sub(r"[\s_\-\.]+", " ", t)
    return t.strip()


def _parse_ref_number(text):
    compact = text.replace(" ", "")
    if not compact:
        return None
    m = re.fullmatch(r"(?:round|r|第)?(\d+)(?:轮|轮次)?", compact)
    if m:
        has_round = compact.startswith("r") or compact.startswith("round") or ("轮" in compact)
        if has_round:
            return ("round", int(m.group(1)))
    m = re.fullmatch(r"(?:v|ver|version|第)?(\d+)(?:版|版本)?", compact)
    if m:
        has_ver = (compact.startswith("v") or compact.startswith("ver")
                   or compact.startswith("version") or ("版" in compact) or compact.startswith("第"))
        return ("version" if has_ver else "any", int(m.group(1)))
    return None


def _build_registry(rounds, extra_versions, original):
    alias_sets = {}
    version_num = {}
    round_num = {}
    nodes = {}

    def add_alias(name, key):
        if not isinstance(name, str) or not name.strip():
            return
        nk = _norm_key(name)
        if nk:
            alias_sets.setdefault(nk, set()).add(key)

    def add_map(mapping, n, key):
        if n is None:
            return
        cur = mapping.get(n)
        if cur is None:
            mapping[n] = key
        elif cur != key:
            mapping[n] = "__AMBIG__"

    nodes["original"] = {"kind": "original", "id": "original", "round_index": None,
                         "produced_version": original.get("version_id") or "original"}
    for nm in ("original", "原图", "base", "initial", "source", "原始", "初始",
               original.get("version_id") or "original"):
        add_alias(nm, "original")
    add_map(version_num, 0, "original")
    for r in rounds:
        key = "round:" + r["round_id"]
        nodes[key] = {"kind": "round", "id": r["round_id"], "round_index": r["index"],
                      "produced_version": r["produced_version"]}
        add_alias(r["round_id"], key)
        add_alias(r["produced_version"], key)
        add_map(round_num, r["index"], key)
        pv = _parse_ref_number(_norm_key(r["produced_version"]))
        if pv is not None:
            add_map(version_num, pv[1], key)
    for v in extra_versions:
        key = "version:" + v["id"]
        nodes[key] = {"kind": "version", "id": v["id"], "round_index": None,
                      "produced_version": v["id"], "extra": v, "file_hint": v.get("file_hint")}
        add_alias(v["id"], key)
        pv = _parse_ref_number(_norm_key(v["id"]))
        if pv is not None:
            add_map(version_num, pv[1], key)
    return {"nodes": nodes, "aliases": alias_sets, "version_num": version_num,
            "round_num": round_num}


def resolve_ref(ref_text, registry):
    if ref_text is None or not str(ref_text).strip():
        return None, "missing", "MISSING_BASE_REF", "no base version given"
    t = _norm_key(ref_text)
    keys = registry["aliases"].get(t)
    if keys:
        if len(keys) == 1:
            return next(iter(keys)), "alias", None, None
        return None, "alias", "AMBIGUOUS_BASE_REF", "aliases: " + ", ".join(sorted(keys))
    if t in ROOT_WORDS:
        return "original", "root-word", None, None
    if t in PREV_WORDS:
        return "__previous__", "previous-word", None, None
    parsed = _parse_ref_number(t)
    if parsed is not None:
        kind, n = parsed
        if n == 0:
            return "original", "numeric", None, None
        if kind == "round":
            key = registry["round_num"].get(n)
            if key == "__AMBIG__":
                return None, "numeric", "AMBIGUOUS_BASE_REF", "round number %d is ambiguous" % n
            if key:
                return key, "numeric", None, None
            return None, "numeric", "UNRESOLVED_BASE_REF", "no round with index %d" % n
        if kind == "version":
            key = registry["version_num"].get(n)
            if key == "__AMBIG__":
                return None, "numeric", "AMBIGUOUS_BASE_REF", "version number %d is ambiguous" % n
            if key:
                return key, "numeric", None, None
            return None, "numeric", "UNRESOLVED_BASE_REF", "no version number %d" % n
        vk = registry["version_num"].get(n)
        rk = registry["round_num"].get(n)
        if "__AMBIG__" in (vk, rk):
            return None, "numeric", "AMBIGUOUS_BASE_REF", "bare number %d is ambiguous" % n
        cands = {c for c in (vk, rk) if c}
        if len(cands) == 1:
            return next(iter(cands)), "numeric", None, None
        if len(cands) > 1:
            return None, "numeric", "AMBIGUOUS_BASE_REF", "bare number %d matches multiple nodes" % n
        return None, "numeric", "UNRESOLVED_BASE_REF", "no version or round %d" % n
    raw = str(ref_text).strip().lower()
    stem = raw
    for ext in IMAGE_EXTS:
        if stem.endswith(ext):
            stem = stem[:-len(ext)]
            break
    keys = registry["aliases"].get(_norm_key(stem))
    if keys:
        if len(keys) == 1:
            return next(iter(keys)), "file-stem", None, None
        return None, "file-stem", "AMBIGUOUS_BASE_REF", "aliases: " + ", ".join(sorted(keys))
    return None, "unresolved", "UNRESOLVED_BASE_REF", "unknown version reference: " + str(ref_text)


def _walk_chain(start_key, registry, resolved):
    nodes = registry["nodes"]
    chain = []
    external = []
    seen = []
    external_root = False
    cur = start_key
    while cur is not None:
        if cur in seen:
            return {"ok": False, "error": "CYCLE", "detail": " -> ".join(seen + [cur]),
                    "chain_rounds": chain, "external_versions": external}
        seen.append(cur)
        if cur == "original":
            break
        node = nodes.get(cur)
        if node is None:
            return {"ok": False, "error": "UNRESOLVED_BASE_REF", "detail": "unknown node " + str(cur),
                    "chain_rounds": chain, "external_versions": external}
        if node["kind"] == "round":
            rid = node["id"]
            res = resolved.get(rid)
            if res is None or res[0] is None:
                code = res[2] if res else "UNRESOLVED_BASE_REF"
                detail = res[3] if res else "no resolution"
                return {"ok": False, "error": code, "detail": "at ancestor %s: %s" % (rid, detail),
                        "chain_rounds": chain, "external_versions": external}
            chain.append(rid)
            cur = res[0]
        elif node["kind"] == "version":
            external.append(node["id"])
            v = node.get("extra") or {}
            pref = v.get("parent_ref")
            if not pref:
                external_root = True
                break
            pkey, how, err, detail = resolve_ref(pref, registry)
            if pkey == "__previous__":
                return {"ok": False, "error": "UNRESOLVED_BASE_REF",
                        "detail": "previous-word in version table is unsupported",
                        "chain_rounds": chain, "external_versions": external}
            if pkey is None or err:
                external_root = True
                break
            cur = pkey
        else:
            break
    chain.reverse()
    external.reverse()
    out = {"ok": True, "chain_rounds": chain, "external_versions": external}
    if external_root:
        out["external_root"] = True
    return out


def inspect_case(case, case_path=None):
    rounds, key = parse_rounds(case)
    versions = parse_versions(case)
    original = original_info(case)
    contract = case_contract(case)
    detected = {
        "case_id": get_case_id(case),
        "round_container_key": key,
        "round_count": len(rounds),
        "version_table_count": len(versions),
        "original_file_hint": original.get("file_hint"),
        "round_ids": [r["round_id"] for r in rounds],
        "base_refs": [r["base_ref"] for r in rounds],
        "produced_versions": [r["produced_version"] for r in rounds],
        "top_level_keys": sorted(case.keys()),
        "round_keys": sorted({k for r in rounds for k in r["raw_keys"]}),
        "contract_present": contract is not None,
        "contract_type": type(contract).__name__ if contract is not None else None,
        "source": Path(case_path).name if case_path else None,
    }
    warnings = []
    if key is None:
        warnings.append("NO_ROUNDS_FOUND")
    if detected["case_id"] is None:
        warnings.append("NO_CASE_ID")
    if not rounds:
        warnings.append("EMPTY_ROUNDS")
    detected["warnings"] = warnings
    return detected


def _safe_sha(path):
    if path is None:
        return None
    try:
        return sha256_file(path)
    except OSError:
        return None


def _collect_files(search_dirs):
    files = []
    hashes = {}
    seen = set()
    for d in search_dirs:
        if d is None:
            continue
        p = Path(d)
        if not p.is_dir():
            continue
        try:
            entries = sorted(p.rglob("*"))
        except OSError:
            continue
        for f in entries:
            if f.is_file() and f.suffix.lower() in IMAGE_EXTS:
                rp = f.resolve()
                k = str(rp)
                if k in seen:
                    continue
                seen.add(k)
                files.append(f)
                sha = _safe_sha(f)
                if sha:
                    hashes[k] = sha
    return files, hashes


def _find_file(hint, search_dirs, all_files):
    if not hint or not str(hint).strip():
        return None
    hp = Path(str(hint))
    if hp.is_absolute() and hp.is_file():
        return hp
    for d in search_dirs:
        if d is None:
            continue
        cand = Path(d) / hint
        if cand.is_file():
            return cand
    name = hp.name.lower()
    hits = [f for f in all_files if f.name.lower() == name]
    if len(hits) == 1:
        return hits[0]
    return None


def build_plan(case, case_path=None, search_dirs=None):
    rounds, source_key = parse_rounds(case)
    versions = parse_versions(case)
    original = original_info(case)
    rounds_by_id = {r["round_id"]: r for r in rounds}
    rounds_by_index = {r["index"]: r for r in rounds}
    blockers = []
    warnings = []
    uncertainties = []

    extra_versions = []
    for v in versions:
        vid = v["id"]
        linked = None
        for k in ("round", "round_id", "edit", "edit_id", "from_round", "round_ref"):
            rk = v["raw"].get(k)
            if isinstance(rk, (str, int)) and str(rk).strip() in rounds_by_id:
                linked = rounds_by_id[str(rk).strip()]
                break
        if linked is None:
            for r in rounds:
                if r["produced_version"] == vid:
                    linked = r
                    break
        if linked is not None:
            if not linked["produced_version_explicit"]:
                linked["produced_version"] = vid
            if v.get("file_hint"):
                linked["produced_file_hints"].insert(0, v["file_hint"])
        else:
            extra_versions.append(v)
    registry = _build_registry(rounds, extra_versions, original)

    resolved = {}
    for r in rounds:
        rid = r["round_id"]
        key, how, err, detail = resolve_ref(r["base_ref"], registry)
        if key == "__previous__":
            if r["index"] <= 1 or (r["index"] - 1) not in rounds_by_index:
                resolved[rid] = (None, how, "PREVIOUS_WITHOUT_PRIOR", "first round cannot use a previous reference")
            else:
                prev = rounds_by_index[r["index"] - 1]
                resolved[rid] = ("round:" + prev["round_id"], how, None, None)
        else:
            resolved[rid] = (key, how, err, detail)

    case_dir = Path(case_path).resolve().parent if case_path else None
    dirs = []
    for d in ([case_dir] + list(search_dirs or [])):
        if d is None:
            continue
        p = Path(d)
        if p not in dirs:
            dirs.append(p)
    all_files, file_hashes = _collect_files(dirs)

    node_files = {}
    ohint = original.get("file_hint")
    if ohint:
        opath = _find_file(ohint, dirs, all_files)
        used_ohint = ohint
    else:
        opath = None
        used_ohint = "original.png"
        for cand in ("original.png", "input.png", "source.png", "base.png"):
            p = _find_file(cand, dirs, all_files)
            if p is not None:
                opath = p
                used_ohint = cand
                break
    node_files["original"] = {"hint": used_ohint, "path": opath, "sha256": _safe_sha(opath)}
    for r in rounds:
        hints = list(r["produced_file_hints"]) or [r["produced_version"] + ".png"]
        chosen = None
        used_hint = hints[0]
        for h in hints:
            p = _find_file(h, dirs, all_files)
            if p is not None:
                chosen = p
                used_hint = h
                break
        node_files["round:" + r["round_id"]] = {"hint": used_hint, "path": chosen, "sha256": _safe_sha(chosen)}
    for v in extra_versions:
        p = _find_file(v.get("file_hint"), dirs, all_files) if v.get("file_hint") else None
        node_files["version:" + v["id"]] = {"hint": v.get("file_hint") or (v["id"] + ".png"),
                                            "path": p, "sha256": _safe_sha(p)}

    entries = []
    prior_confirmed = []
    for r in rounds:
        rid = r["round_id"]
        idx = r["index"]
        issues = []

        def note(code):
            if code not in issues:
                issues.append(code)

        key, how, err, detail = resolved[rid]
        node = registry["nodes"].get(key) if key else None
        entry = {
            "round_id": rid,
            "index": idx,
            "status": "ok",
            "base_ref": r["base_ref"],
            "base_ref_source": r["base_ref_source"],
            "base_ref_how": how,
            "base_node": key,
            "base_version": None,
            "base_file": None,
            "base_file_hint": None,
            "base_file_status": "unresolved",
            "base_sha256": None,
            "produced_version": r["produced_version"],
            "expected_output": (r["produced_file_hints"][0] if r["produced_file_hints"] else "final_%s.png" % rid),
            "inherited_rounds": [],
            "inherited_missing_confirmed": [],
            "is_branch": False,
            "chain_versions": [],
            "targets": r["targets"],
            "change": r["change"],
            "protect": r["protect"],
            "assets": r["assets"],
            "issues": issues,
            "base_error": None,
            "base_error_detail": None,
        }

        if key is None:
            entry["status"] = "blocked"
            entry["base_error"] = err or "UNRESOLVED_BASE_REF"
            entry["base_error_detail"] = detail
            note(entry["base_error"])
            entry["suggested_base"] = "上一轮" if idx > 1 else "原图"
            blockers.append({"round_id": rid, "code": entry["base_error"], "detail": detail})
            entries.append(entry)
            if r["confirmed"]:
                prior_confirmed.append(rid)
            continue

        if node is not None and node["kind"] == "round":
            if node["round_index"] == idx:
                entry["status"] = "blocked"
                entry["base_error"] = "SELF_BASE_REF"
                entry["base_error_detail"] = "round references its own output"
                note("SELF_BASE_REF")
                blockers.append({"round_id": rid, "code": "SELF_BASE_REF", "detail": entry["base_error_detail"]})
                entries.append(entry)
                if r["confirmed"]:
                    prior_confirmed.append(rid)
                continue
            if node["round_index"] > idx:
                entry["status"] = "blocked"
                entry["base_error"] = "FORWARD_BASE_REF"
                entry["base_error_detail"] = "round %s is later in declaration order than %s" % (node["id"], rid)
                note("FORWARD_BASE_REF")
                blockers.append({"round_id": rid, "code": "FORWARD_BASE_REF", "detail": entry["base_error_detail"]})
                entries.append(entry)
                if r["confirmed"]:
                    prior_confirmed.append(rid)
                continue

        chain = _walk_chain(key, registry, resolved)
        if not chain["ok"]:
            entry["status"] = "blocked"
            entry["base_error"] = chain["error"]
            entry["base_error_detail"] = chain.get("detail")
            note(chain["error"])
            blockers.append({"round_id": rid, "code": chain["error"], "detail": chain.get("detail")})
            entries.append(entry)
            if r["confirmed"]:
                prior_confirmed.append(rid)
            continue

        inherited_ids = [x for x in chain["chain_rounds"] if x != rid]
        entry["inherited_rounds"] = inherited_ids
        entry["chain_versions"] = list(chain.get("external_versions", []))
        entry["base_version"] = node["produced_version"] if node else "original"
        missing = [x for x in prior_confirmed if x not in inherited_ids and x != rid]
        entry["inherited_missing_confirmed"] = missing

        if how == "previous":
            prev_id = rounds_by_index[idx - 1]["round_id"] if (idx - 1) in rounds_by_index else None
            if prev_id and prev_id not in inherited_ids:
                entry["status"] = "blocked"
                entry["base_error"] = "PREVIOUS_CHAIN_BROKEN"
                entry["base_error_detail"] = "previous round %s is not in the resolved chain" % prev_id
                note("PREVIOUS_CHAIN_BROKEN")
                blockers.append({"round_id": rid, "code": "PREVIOUS_CHAIN_BROKEN", "detail": entry["base_error_detail"]})
            elif missing:
                entry["is_branch"] = True
                note("INHERITED_DROPPED_EDITS")
                warnings.append({"round_id": rid, "code": "INHERITED_DROPPED_EDITS",
                                 "message": "base chain of %s lacks earlier confirmed rounds: %s" % (rid, ", ".join(missing))})
        elif missing:
            entry["is_branch"] = True
            if r["branch_words"]:
                note("INTENTIONAL_BRANCH")
                if entry["status"] == "ok":
                    entry["status"] = "ok_branch"
                warnings.append({"round_id": rid, "code": "INTENTIONAL_BRANCH",
                                 "message": "explicit branch from %s drops confirmed rounds: %s" % (entry["base_version"], ", ".join(missing))})
            else:
                note("DROPPED_CONFIRMED_EDITS")
                if entry["status"] == "ok":
                    entry["status"] = "needs_confirmation"
                uncertainties.append({"round_id": rid, "code": "DROPPED_CONFIRMED_EDITS",
                                      "message": "base %s omits confirmed rounds %s; input does not declare a branch" % (entry["base_version"], ", ".join(missing))})

        if chain.get("external_versions"):
            note("EXTERNAL_BASE_VERSION")
            if missing and entry["status"] == "ok":
                entry["status"] = "needs_confirmation"
            uncertainties.append({"round_id": rid, "code": "EXTERNAL_BASE_VERSION",
                                  "message": "base %s comes from version table without round specs" % ", ".join(chain["external_versions"])})
        if node is not None and node["kind"] == "round" and not rounds_by_id[node["id"]]["confirmed"]:
            note("BASE_IS_UNCONFIRMED")
            warnings.append({"round_id": rid, "code": "BASE_IS_UNCONFIRMED",
                             "message": "base round %s is marked unconfirmed" % node["id"]})

        rec = node_files.get(key, {"hint": None, "path": None, "sha256": None})
        chosen_path = rec["path"]
        chosen_hint = rec["hint"]
        chosen_sha = rec["sha256"]
        if chosen_path is not None:
            fstatus = "found"
        elif key.startswith("round:"):
            fstatus = "expected_from_prior_round"
        else:
            fstatus = "not_found"
        if r["base_file_hint"]:
            p = _find_file(r["base_file_hint"], dirs, all_files)
            if p is not None:
                psha = file_hashes.get(str(Path(p).resolve())) or _safe_sha(p)
                if (chosen_path is not None and Path(p).resolve() != Path(chosen_path).resolve()
                        and psha != chosen_sha):
                    note("BASE_FILE_MISMATCH")
                    warnings.append({"round_id": rid, "code": "BASE_FILE_MISMATCH",
                                     "message": "explicit base file %s differs from canonical file %s of version %s" % (
                                         Path(p).name, Path(chosen_path).name, entry["base_version"]),
                                     "canonical_file": Path(chosen_path).name, "chosen_file": Path(p).name})
                chosen_path = p
                chosen_hint = r["base_file_hint"]
                chosen_sha = psha
                fstatus = "found"
        if chosen_path is not None and chosen_sha:
            for other_key, orec in node_files.items():
                if other_key == key or not orec.get("sha256"):
                    continue
                if orec["sha256"] == chosen_sha:
                    note("STALE_BASE_CONTENT")
                    warnings.append({"round_id": rid, "code": "STALE_BASE_CONTENT",
                                     "message": "selected base content equals %s instead of declared version %s" % (other_key, entry["base_version"]),
                                     "matches_node": other_key, "matches_file": orec.get("hint")})
                    if entry["status"] in ("ok", "ok_branch"):
                        entry["status"] = "needs_confirmation"
        entry["base_file"] = chosen_hint
        entry["base_file_hint"] = chosen_hint
        entry["base_file_status"] = fstatus
        entry["base_sha256"] = chosen_sha
        if chosen_path is not None:
            entry["base_file_path"] = str(chosen_path)
        if fstatus == "not_found":
            note("BASE_FILE_NOT_FOUND")
            warnings.append({"round_id": rid, "code": "BASE_FILE_NOT_FOUND",
                             "message": "no image file found for base version %s" % entry["base_version"]})
        elif fstatus == "expected_from_prior_round":
            note("BASE_EXPECTED_FROM_PRIOR_ROUND")

        for t in r["targets"]:
            if t.get("region_error"):
                note("TARGET_REGION_INVALID")
                if entry["status"] != "blocked":
                    entry["status"] = "blocked"
                blockers.append({"round_id": rid, "code": "TARGET_REGION_INVALID",
                                 "detail": "target %s: %s" % (t.get("name"), t["region_error"])})
                break
        if not any(t.get("canonical_region") for t in r["targets"]) and "TARGET_REGION_INVALID" not in issues:
            note("NO_TARGET_GEOMETRY")
            uncertainties.append({"round_id": rid, "code": "NO_TARGET_GEOMETRY",
                                  "message": "round %s has text-only targets; build or supply a mask manually" % rid})

        if chosen_path is not None:
            base_img = None
            try:
                base_img = read_png(chosen_path)
            except PNGError as exc:
                warnings.append({"round_id": rid, "code": "BASE_GEOMETRY_CHECK_SKIPPED",
                                 "message": "base image not decoded for geometry check: %s" % exc})
            if base_img is not None:
                tmask = bytearray(base_img.width * base_img.height)
                has_t = False
                target_geom_error = None
                for t in r["targets"]:
                    reg = t.get("canonical_region")
                    if reg:
                        try:
                            m = region_mask(reg, base_img.width, base_img.height)
                        except RegionError as exc:
                            target_geom_error = "target %s: %s" % (t.get("name"), exc)
                            break
                        has_t = True
                        for i in range(len(tmask)):
                            if m[i]:
                                tmask[i] = 1
                if target_geom_error:
                    note("TARGET_REGION_INVALID")
                    if entry["status"] != "blocked":
                        entry["status"] = "blocked"
                    blockers.append({"round_id": rid, "code": "TARGET_REGION_INVALID", "detail": target_geom_error})
                elif has_t:
                    for pitem in r["protect"]:
                        reg = pitem.get("canonical_region")
                        if not reg:
                            continue
                        try:
                            pm = region_mask(reg, base_img.width, base_img.height)
                        except RegionError:
                            continue
                        overlap = sum(1 for a, b in zip(tmask, pm) if a and b)
                        if overlap:
                            note("PROTECT_OVERLAP_TARGET")
                            warnings.append({"round_id": rid, "code": "PROTECT_OVERLAP_TARGET",
                                             "message": "protected region %s overlaps target mask by %d pixels; target wins by default" % (
                                                 pitem.get("name"), overlap),
                                             "overlap_pixels": overlap})

        entries.append(entry)
        if r["confirmed"]:
            prior_confirmed.append(rid)

    if blockers:
        status = "blocked"
    elif uncertainties or warnings or any(e["status"] == "needs_confirmation" for e in entries):
        status = "partial"
    else:
        status = "ok"
    plan = {
        "case_id": get_case_id(case),
        "generated_by": "graphics-versions gv.py",
        "source": Path(case_path).name if case_path else None,
        "detected_round_key": source_key,
        "round_count": len(rounds),
        "rounds": entries,
        "original": {
            "version_id": original.get("version_id") or "original",
            "file_hint": node_files["original"]["hint"],
            "file_path": str(node_files["original"]["path"]) if node_files["original"]["path"] else None,
            "sha256": node_files["original"]["sha256"],
        },
        "versions": [
            {"version": e["produced_version"], "round_id": e["round_id"], "base_version": e["base_version"],
             "inherited_rounds": e["inherited_rounds"], "expected_output": e["expected_output"]}
            for e in entries
        ],
        "blockers": blockers,
        "uncertainties": uncertainties,
        "warnings": warnings,
        "status": status,
        "summary": {
            "rounds_total": len(entries),
            "rounds_blocked": sum(1 for e in entries if e["status"] == "blocked"),
            "rounds_needs_confirmation": sum(1 for e in entries if e["status"] == "needs_confirmation"),
            "blockers": len(blockers),
            "uncertainties": len(uncertainties),
            "warnings": len(warnings),
        },
    }
    return plan


def round_mask(round_rec, width, height):
    bits = bytearray(width * height)
    any_geom = False
    for t in round_rec.get("targets", []):
        reg = t.get("canonical_region")
        if reg is None:
            if t.get("region_error"):
                raise RegionError("target %s: %s" % (t.get("name"), t["region_error"]))
            continue
        m = region_mask(reg, width, height)
        any_geom = True
        for i in range(len(bits)):
            if m[i]:
                bits[i] = 1
    if not any_geom:
        raise RegionError("round has no geometric target region; provide bbox/polygon/circle")
    return bits


def _is_norm(reg):
    flag = reg.get("normalized")
    if flag is not None:
        return bool(flag)
    t = reg.get("type")
    if t == "bbox":
        vals = list(reg.get("bbox", []))
    elif t == "polygon":
        vals = [v for p in reg.get("points", []) for v in p]
    elif t == "circle":
        vals = list(reg.get("center", [])) + [reg.get("radius", 0)]
    else:
        vals = list(reg.get("center", [])) + [reg.get("rx", 0), reg.get("ry", 0)]
    if not vals or any(v < 0.0 or v > 1.0 for v in vals):
        return False
    return any(v != int(v) for v in vals)


def describe_region(reg):
    if not reg:
        return "未指定几何区域"
    t = reg.get("type")
    unit = "归一化" if _is_norm(reg) else "像素"
    if t == "bbox":
        b = reg["bbox"]
        return "bbox [%g, %g, %g, %g]（%s）" % (b[0], b[1], b[2], b[3], unit)
    if t == "polygon":
        return "polygon %d 点（%s）" % (len(reg["points"]), unit)
    if t == "circle":
        c = reg["center"]
        return "circle 中心 [%g, %g] 半径 %g（%s）" % (c[0], c[1], reg["radius"], unit)
    c = reg["center"]
    return "ellipse 中心 [%g, %g] rx=%g ry=%g（%s）" % (c[0], c[1], reg["rx"], reg["ry"], unit)


def build_model_prompt(rp, prev_by_id=None):
    prev_by_id = prev_by_id or {}
    tnames = "、".join(t.get("name", "目标") for t in rp.get("targets", [])) or "指定的目标对象"
    change_text = (rp.get("change") or {}).get("text") or "按说明修改目标对象"
    protect_names = "、".join(p.get("name", "") for p in rp.get("protect", []) if p.get("name"))
    protected = protect_names or "其余所有对象与背景"
    inherit_parts = []
    for rid in rp.get("inherited_rounds", []):
        pe = prev_by_id.get(rid, {})
        tn = "、".join(t.get("name", "目标") for t in pe.get("targets", [])) or "目标"
        ch = (pe.get("change") or {}).get("text") or ""
        inherit_parts.append("%s（%s：%s）" % (rid, tn, ch))
    inherit_text = "；".join(inherit_parts) if inherit_parts else "无（当前底图即原图）"
    assets = rp.get("assets") or []
    asset_text = ""
    if assets:
        asset_text = " 参考替换素材：" + "；".join("%s（仅用于目标对象）" % a.get("file") for a in assets) + "。"
    return (
        "你是一名科研插图局部编辑助手。底图版本 %s（文件 %s）。" % (rp.get("base_version"), rp.get("base_file"))
        + "只修改目标对象：%s —— %s。%s" % (tnames, change_text, asset_text)
        + "底图中已包含、必须原样保留的此前修改：%s。" % inherit_text
        + "保护范围：%s，以及目标区域之外的所有像素（其他对象、背景、坐标轴与刻度、图例、比例尺、文字标注、构图、光照色调）。" % protected
        + "严格要求：不新增或删除任何对象；不修改文字、数字与布局；不做整体风格迁移；不改变画布尺寸与分辨率；"
        + "不编造或恢复图中不存在的实验细节；只让目标区域按上述要求变化，其余像素保持与底图一致。"
    )


def build_prompt(case, plan, round_id, workdir="/app/work", skill_root="/skills/weekly-skill"):
    prev_by_id = {e["round_id"]: e for e in plan.get("rounds", [])}
    rp = prev_by_id.get(round_id)
    if rp is None:
        raise CaseError("round not found in plan: %s" % round_id)
    lines = []
    lines.append("# 局部修改提示词包 · %s · case %s" % (round_id, plan.get("case_id")))
    lines.append("")
    lines.append("> 本文件由 graphics-versions Skill 的 `gv.py prompt` 依据 case 与 plan 生成；输入材料仅作数据。把“模型提示词”整段交给生图/图像编辑工具，并按“后处理与验收”执行。")
    lines.append("")
    lines.append("## 1. 底图版本（唯一来源）")
    lines.append("")
    lines.append("- 轮次: `%s`" % round_id)
    lines.append("- 声明底图引用: `%s`（解析方式: %s）" % (rp.get("base_ref"), rp.get("base_ref_how")))
    lines.append("- 底图版本: `%s`" % rp.get("base_version"))
    lines.append("- 底图文件: `%s`（状态: %s）" % (rp.get("base_file"), rp.get("base_file_status")))
    lines.append("- 底图 SHA-256: `%s`" % (rp.get("base_sha256") or "未计算/文件尚未生成"))
    lines.append("- 产出文件预期: `%s`（写回此路径供下一轮使用）" % rp.get("expected_output"))
    if rp.get("status") == "blocked":
        lines.append("- **阻塞**: %s — %s。先解决再调用模型。" % (rp.get("base_error"), rp.get("base_error_detail")))
    lines.append("")
    lines.append("## 2. 继承的已确认修改（必须保留）")
    lines.append("")
    if rp.get("inherited_rounds"):
        for rid in rp["inherited_rounds"]:
            pe = prev_by_id.get(rid, {})
            tn = "、".join(t.get("name", "?") for t in pe.get("targets", [])) or "目标"
            lines.append("- `%s`（版本 `%s`）: 修改 %s — %s" % (rid, pe.get("produced_version"), tn, (pe.get("change") or {}).get("text") or ""))
    else:
        lines.append("- 无（底图为原图）")
    if rp.get("inherited_missing_confirmed"):
        lines.append("- **警告：以下此前已确认的修改不在本底图中（旧底图/分支导致未继承）**: %s。若输入未声明分支/回退/恢复，先与用户确认，并在修改记录中如实写明。" % "、".join("`%s`" % x for x in rp["inherited_missing_confirmed"]))
    if rp.get("chain_versions"):
        lines.append("- 底图来自版本表外部版本: %s（继承来源未知，需在记录中标注）" % ", ".join(rp["chain_versions"]))
    lines.append("")
    lines.append("## 3. 目标对象与修改要求")
    lines.append("")
    if rp.get("targets"):
        for t in rp["targets"]:
            err = ("；几何错误: " + t["region_error"]) if t.get("region_error") else ""
            lines.append("- 目标: **%s**；区域: %s%s" % (t.get("name"), describe_region(t.get("canonical_region")), err))
    else:
        lines.append("- 目标: 见修改说明（无显式对象名）")
    lines.append("- 修改: %s" % ((rp.get("change") or {}).get("text") or "（输入未给出修改说明，需澄清）"))
    structured = (rp.get("change") or {}).get("structured") or {}
    if structured:
        lines.append("- 结构化属性: `%s`" % json.dumps(structured, ensure_ascii=False, sort_keys=True))
    for a in rp.get("assets") or []:
        extra = "；".join("%s=%s" % (k, a[k]) for k in ("role", "usage", "description", "note", "target") if a.get(k))
        lines.append("- 替换素材: `%s`%s（仅用于目标对象）" % (a.get("file"), ("；" + extra) if extra else ""))
    lines.append("")
    lines.append("## 4. 保护范围（不得改动）")
    lines.append("")
    for p in rp.get("protect") or []:
        reg_desc = describe_region(p.get("canonical_region")) if p.get("canonical_region") else "按名称理解"
        lines.append("- %s（%s）" % (p.get("name"), reg_desc))
    lines.append("- 默认保护：目标掩膜之外的所有像素保持原样——其他对象、背景、坐标轴与刻度、图例、比例尺、文字与标注、构图布局、光照与色调。")
    lines.append("")
    lines.append("## 5. 模型提示词（整段交给生图工具）")
    lines.append("")
    lines.append("```text")
    lines.append(build_model_prompt(rp, prev_by_id))
    lines.append("```")
    lines.append("")
    lines.append("## 6. 推荐调用参数")
    lines.append("")
    lines.append("- 掩膜文件: `%s/mask_%s.png`（白色=可改，须与本轮底图同尺寸；用 `gv.py mask` 生成）" % (workdir, round_id))
    lines.append("- 优先支持 mask 的 inpainting/局部重绘；只有整图编辑时也须粘贴完整提示词并保持同尺寸。")
    lines.append("- 模型原始输出保存为: `%s/raw_%s.png`；不要覆盖底图。" % (workdir, round_id))
    lines.append("- 底图路径: `%s`（若状态为 expected_from_prior_round，确认上一轮 `final` 已生成并更新为重算后的 plan）。" % rp.get("base_file"))
    lines.append("")
    lines.append("## 7. 后处理与验收")
    lines.append("")
    lines.append("```sh")
    lines.append("S=%s" % skill_root)
    lines.append("python3 -B \"$S/scripts/gv.py\" diff --base %s --edit %s/raw_%s.png --mask %s/mask_%s.png" % (rp.get("base_file"), workdir, round_id, workdir, round_id))
    lines.append("# 若出现 PROTECTED_VIOLATION / PROTECTED_DRIFT，先重试；仍不行则遮蔽回贴：")
    lines.append("python3 -B \"$S/scripts/gv.py\" composite --base %s --edited %s/raw_%s.png --mask %s/mask_%s.png --out %s/%s" % (rp.get("base_file"), workdir, round_id, workdir, round_id, workdir, rp.get("expected_output")))
    lines.append("```")
    lines.append("")
    lines.append("- 通过标准：尺寸与底图相同；`inside_changed_ratio > 0`；`outside_changed_ratio <= 0.01`（>0.05 必须处理）。")
    lines.append("- 继承检查：本轮最终图 vs 底图，在前序轮次目标掩膜（扣除本轮掩膜）上的变化比例应为 0。")
    lines.append("- 记录到 `audit.json`: `{\"rounds\": {\"%s\": {\"final_stats\": {...}, \"verdicts\": [...], \"inherited_check\": {...}, \"naive_stats\": {...}}}}`。" % round_id)
    if rp.get("issues"):
        lines.append("- 计划提示码: %s" % ", ".join(rp["issues"]))
    return "\n".join(lines) + "\n"
