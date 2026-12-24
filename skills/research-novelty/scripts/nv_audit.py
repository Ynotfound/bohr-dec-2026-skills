"""Audit core for research-novelty: deterministic novelty/feasibility assessment.

Pipeline: screening -> evidence backlinks + quote verification -> testability of
the research question -> claim-type classification and coverage verdicts ->
conflicting-evidence registry -> premise-level feasibility -> status/summary.
Also provides a clearly-labelled naive baseline for self-comparison.
"""
import re

from nv_policy import (
    NOVELTY_CLASSES, build_decision, build_deliverable_check, build_feasibility_plan,
    build_search_coverage, claim_confidence, followup_search, novelty_class,
    premise_next_step, resolve_contract,
)
from nv_text import (
    COMPONENTS, COMPONENT_LABELS, assumption_cue, build_idf, claim_type,
    cue_snippet, match_terms, polarity, premise_category, quote_found, quote_match,
    screen_hit, similarity, split_sentences, squash, tokens,
)

HIGH_SIM = 0.55
PARTIAL_SIM = 0.32
VERDICTS = ["covered", "partially_covered", "not_found_in_scope", "cannot_determine"]
PREMISE_STATUSES = ["supported_by_material", "assumption", "unsupported", "unverified"]
GROUNDED = {"verified", "locator_only", "not_verbatim"}
SCOPE_CAVEAT = "在给定证据范围内未找到覆盖，不等于全球首创；需在更广检索范围复核。"
DIMENSIONS = ["task", "method", "data", "evaluation", "conclusion"]


def natural_key(text):
    parts = re.split(r"(\d+)", str(text or ""))
    return [int(p) if p.isdigit() else p.casefold() for p in parts]


def source_full_text(source):
    parts = [source.get("title", ""), source.get("body", "")]
    parts.extend(str(v) for v in source.get("fields", {}).values())
    return "\n".join(p for p in parts if p)


def _pol_label(pol):
    if pol > 0:
        return "supports"
    if pol < 0:
        return "opposes"
    return "neutral"


def _explicit_status(raw):
    if not raw:
        return ""
    k = str(raw).strip().lower()
    if k in {"supported", "supported_by_material", "supported_by_source", "evidence_backed", "grounded",
             "verified", "available", "provided", "documented", "confirmed", "obtained", "secured",
             "有据", "有来源", "有证据", "已验证", "已支持", "成立", "有数据", "可获取", "已核实"}:
        return "supported"
    if k in {"assumption", "assumed", "assuming", "hypothesis", "assumed_condition", "suppose", "presumed",
             "presumed_condition", "bounded", "scope_limited", "conditional",
             "假设", "假定", "假设条件", "待验证假设", "前提假设", "假设性", "给定条件"}:
        return "assumption"
    if k in {"unsupported", "not_supported", "missing", "missing_evidence", "blocked", "unverified",
             "not_verified", "no_evidence", "no_source", "not_provided", "undocumented", "absent",
             "unsubstantiated", "无依据", "无来源", "未支持", "不成立", "未验证", "无证据",
             "缺失", "待核实", "待补充", "无材料"}:
        return "unsupported"
    return "unknown"


def _source_year(text):
    m = re.search(r"(?:19|20)\d{2}", str(text or ""))
    return m.group(0) if m else ""


def _date_in_range(year_text, date_range):
    y = _source_year(year_text)
    target = [int(x) for x in re.findall(r"(?:19|20)\d{2}", str(date_range or ""))]
    if not y:
        return "", None
    if not target:
        return y, None
    return y, min(target) <= int(y) <= max(target)


def _dims(claim_text, source):
    ctoks = set(tokens(claim_text))
    shared, diff, unknown = [], [], []
    for dim in DIMENSIONS:
        val = source.get("fields", {}).get(dim, "")
        if not val:
            unknown.append(dim)
            continue
        if ctoks & set(tokens(val)):
            shared.append(dim)
        else:
            diff.append(dim)
    return shared, diff, unknown


def _locate_evidence(claim_text, source, claim_rows, p_rows, idf, n):
    own = [r for r in claim_rows if r["source_id"] == source["id"]]
    grounded = [r for r in own if r["grounded"]]
    if grounded:
        cand = sorted(grounded, key=lambda r: (0 if r["quote_status"] == "verified" else 1, r["evidence_id"]))
        r = cand[0]
        loc = r["locator"] or (("quote:" + r["quote"][:40]) if r["quote"] else "source:" + source["id"])
        return {"locator": loc, "evidence_id": r["evidence_id"], "evidence_basis": "claim_ref",
                "matched_text": r["quote"] or r["note"] or r["locator"],
                "matched_field": r.get("field", "")}
    best = None
    for p, row in p_rows:
        if not p.get("quote"):
            continue
        sc = similarity(claim_text, "", p["quote"], idf, n) if claim_text else 0.0
        if best is None or sc > best[0] or (sc == best[0] and p["quote"] < best[1]["quote"]):
            best = (sc, p, row)
    if best is not None:
        p, row = best[1], best[2]
        return {"locator": p["locator"] or ("quote:" + p["quote"][:40]), "evidence_id": row["evidence_id"],
                "evidence_basis": "source_passage", "matched_text": p["quote"],
                "matched_field": p.get("field", "") or row.get("field", "")}
    sents = split_sentences(source["body"])
    if sents:
        scored = [(similarity(claim_text, "", s, idf, n), idx, s) for idx, s in enumerate(sents)]
        ranked = max(scored, key=lambda t: (t[0], -t[1]))
        return {"locator": "sentence#%d" % (ranked[1] + 1), "evidence_id": "",
                "evidence_basis": "matched_sentence", "matched_text": ranked[2], "matched_field": ""}
    if source["title"]:
        return {"locator": "title", "evidence_id": "", "evidence_basis": "title_only",
                "matched_text": source["title"], "matched_field": ""}
    return {"locator": "", "evidence_id": "", "evidence_basis": "none", "matched_text": "", "matched_field": ""}


def audit(case):
    issues = [dict(i) for i in case.get("issues", [])]

    def add_issue(code, detail, refs=None):
        entry = {"code": code, "detail": detail, "refs": list(refs or [])}
        issues.append(entry)
        return entry

    sources = sorted(case["sources"], key=lambda s: (natural_key(s["id"]), s.get("order", 0)))
    scope = case["scope"]
    inc_kw, exc_kw = scope["include_keywords"], scope["exclude_keywords"]

    # 1. idf over all sources (screening fallback + scoring)
    doc_tokens = [tokens(source_full_text(s)) for s in sources]
    idf, n_docs = build_idf(doc_tokens) if doc_tokens else ({}, 0)

    # 2. screening
    hits = []
    for s in sources:
        hay = source_full_text(s) + "\n" + "\n".join(p["quote"] for p in s["passages"])
        hits.append((match_terms(hay, inc_kw, idf, n_docs), match_terms(hay, exc_kw, idf, n_docs)))
    inc_ever = any(h[0] for h in hits)
    dispositions = {}
    screening_records = []
    for s, (inc_hits, exc_hits) in zip(sources, hits):
        if s["explicit_disposition"]:
            disp = s["explicit_disposition"]
            reason = s["explicit_reason"] or "explicit in input"
            matched = []
        elif exc_hits:
            disp, matched = "excluded", exc_hits
            reason = "matched exclusion keyword(s): " + ", ".join(exc_hits)
        elif not inc_kw:
            disp, matched = "included", []
            reason = "provided within evidence scope; no screening rule triggered"
        elif inc_hits:
            disp, matched = "included", inc_hits
            reason = "matched inclusion keyword(s): " + ", ".join(inc_hits)
        elif inc_ever:
            disp, matched = "unclear", []
            reason = "no inclusion keyword matched; kept for manual screening"
        else:
            disp, matched = "unclassified", []
            reason = "inclusion criteria produced no lexical match on any source; retained in evidence scope"
        dispositions[s["id"]] = disp
        yr, in_range = _date_in_range(s.get("year", ""), scope.get("date_range", ""))
        screening_records.append({"source_id": s["id"], "title": s["title"], "disposition": disp,
                                  "reason": reason, "matched_terms": matched,
                                  "year": yr, "date_in_range": in_range})
    if inc_kw and not inc_ever:
        add_issue("INCLUDE_CRITERIA_UNMATCHED",
                  "纳入关键词未在任何来源中产生词面命中；无法自动筛选，全部保留在证据范围并列入不确定性。", [])
    pool = [s for s in sources if dispositions[s["id"]] in ("included", "unclassified")]
    counts = {"included": 0, "excluded": 0, "unclear": 0, "unclassified": 0}
    for d in dispositions.values():
        counts[d] = counts.get(d, 0) + 1
    screening = {
        "criteria": {"include_keywords": inc_kw, "exclude_keywords": exc_kw,
                     "date_range": scope.get("date_range", ""),
                     "queries": list(scope.get("queries") or []),
                     "databases": list(scope.get("databases") or []),
                     "language": scope.get("language", ""),
                     "protocol_status": scope.get("protocol_status", "")},
        "records": screening_records,
        "counts": counts,
        "pool_size": len(pool),
        "note": "筛后状态决定覆盖判定候选池；excluded/unclear 不进入自动覆盖打分但保留在矩阵中。未给出纳排规则时，提供在证据范围内的来源默认纳入。长筛选标准句按词元覆盖率兜底匹配，并在 matched_terms 记原词。",
    }
    search_coverage = build_search_coverage(scope, screening, sources, DIMENSIONS)

    # 3. evidence matrix (source passages, claim refs, premise refs, orphan records)
    evidence_rows = []
    source_by_id = {s["id"]: s for s in sources}
    source_by_fold = {s["id"].casefold(): s for s in sources}
    used_ids = set()
    seq = [0]

    def next_eid():
        seq[0] += 1
        return "E%02d" % seq[0]

    def unique_eid(raw_id):
        eid = str(raw_id).strip() if raw_id else ""
        if not eid:
            eid = next_eid()
        while eid in used_ids:
            eid = next_eid()
        used_ids.add(eid)
        return eid

    def make_row(ref, source, linked_to, ref_kind):
        eid = unique_eid(ref.get("id"))
        quote = ref.get("quote", "")
        locator = ref.get("locator", "")
        field = ref.get("field", "")
        note = ref.get("note", "")
        polarity_raw = ref.get("polarity_raw")
        if polarity_raw in ("", None):
            polarity_raw = None
        pol = polarity((quote or "") + " " + note, polarity_raw)
        qmatch = ""
        if source is None:
            sid = ref.get("source", "")
            add_issue("UNKNOWN_SOURCE", "证据 %s 引用了不存在的来源 id：%s" % (eid, sid or "(空)"), [eid, sid])
            qstatus = "unknown_source"
            grounded = False
        else:
            sid = source["id"]
            hay = source_full_text(source)
            if ref.get("verbatim", True) and quote:
                if not hay.strip():
                    qstatus = "no_source_text"
                else:
                    qmatch = quote_match(hay, quote)
                    if qmatch in ("exact", "ellipsis_fragments"):
                        qstatus = "verified"
                    else:
                        qstatus = "mismatch"
                        add_issue("QUOTE_NOT_FOUND",
                                  "证据 %s 的引文未在来源 %s 原文中逐字匹配，需回看原文或标为转述。" % (eid, sid),
                                  [eid, sid])
            elif quote:
                qstatus = "not_verbatim"
            else:
                qstatus = "locator_only" if locator else "no_quote"
            grounded = qstatus in ("verified", "locator_only") or (qstatus == "not_verbatim" and bool(locator))
            if not locator and qstatus != "verified":
                add_issue("MISSING_LOCATOR", "证据 %s 缺少可回链的 locator（定位），需补充页码/章节/段落。" % eid, [eid, sid])
        row = {"evidence_id": eid, "source_id": sid, "locator": locator, "quote": quote, "field": field,
               "polarity": pol, "polarity_label": _pol_label(pol), "linked_to": linked_to,
               "ref_kind": ref_kind, "quote_status": qstatus, "quote_match": qmatch,
               "grounded": grounded, "verbatim": bool(ref.get("verbatim", True)),
               "contradicts": ref.get("contradicts", ""), "note": note}
        evidence_rows.append(row)
        return row

    passage_rows = {}
    for s in sources:
        rows = []
        for p in s["passages"]:
            row = make_row(p, s, "source:" + s["id"], "source_passage")
            rows.append((p, row))
        passage_rows[s["id"]] = rows

    claim_rows = {}
    for cl in case["claims"]:
        rows = []
        for ref in cl["refs"]:
            src = source_by_id.get(ref["source"]) or source_by_fold.get(ref["source"].casefold())
            rows.append(make_row(ref, src, "claim:" + cl["id"], "claim_ref"))
        claim_rows[cl["id"]] = rows

    premise_rows = {}
    for pm in case["premises"]:
        rows = []
        for ref in pm["refs"]:
            src = source_by_id.get(ref["source"]) or source_by_fold.get(ref["source"].casefold())
            rows.append(make_row(ref, src, "premise:" + pm["id"], "premise_ref"))
        premise_rows[pm["id"]] = rows

    for rec in case.get("orphan_evidence", []):
        src = source_by_id.get(rec.get("source", "")) or source_by_fold.get(rec.get("source", "").casefold())
        make_row(rec, src, "record", "orphan_record")

    # 4. research question decomposition / testability
    proposal = case["proposal"]
    comp_out = {}
    missing_components, weak_components = [], []
    for name in COMPONENTS:
        explicit_val = proposal["components"].get(name, "")
        if explicit_val:
            comp_out[name] = {"status": "explicit", "text": explicit_val}
        else:
            snippet = cue_snippet(name, proposal["text"])
            if snippet:
                comp_out[name] = {"status": "cue", "text": snippet}
                weak_components.append(name)
            else:
                comp_out[name] = {"status": "missing", "text": ""}
                missing_components.append(name)
    for name in missing_components:
        add_issue("UNTESTABLE_MISSING_COMPONENT",
                  "研究问题缺少可检验要素：%s（%s）。" % (COMPONENT_LABELS[name], name), [name])
    testable = len(missing_components) == 0 and bool(proposal["text"] or any(v["status"] != "missing" for v in comp_out.values()))
    if not proposal["text"] and not any(v["status"] != "missing" for v in comp_out.values()):
        testable = False

    def piece(name):
        entry = comp_out[name]
        if entry["status"] == "explicit":
            return entry["text"]
        return "【待补充：%s】" % COMPONENT_LABELS[name]

    rewrite = "在%s上，考察%s相对%s的变化；预期%s；若%s，则该设想被证伪。" % (
        piece("object"), piece("variables"), piece("baseline"), piece("expected"), piece("falsification"))
    research_question = {
        "original": proposal["question"] or proposal["text"],
        "components": comp_out,
        "missing": missing_components,
        "weak": weak_components,
        "testable": testable,
        "score": "%d/%d" % (5 - len(missing_components), 5),
        "rewrite": rewrite,
        "notes": [
            "可检验问题应同时给出研究对象、关键变量/指标、比较基线、预期结论与可证伪条件；",
            "status=explicit 来自输入字段；cue 表示在问题文本中检测到线索词（较弱，需人工确认）；missing 在 rewrite 中以【待补充】标出，未编造内容。",
        ],
        "boundaries": list(proposal.get("boundaries", [])),
        "boundary_note": (("设想自带边界声明：" + "；".join(proposal["boundaries"]))
                          if proposal.get("boundaries")
                          else "设想未显式给出边界声明；默认仅限给定证据范围，不外推为全球首创。"),
    }

    # 5. novelty assessment per claim
    claims_out = []
    verdict_summary = {v: 0 for v in VERDICTS}
    class_counts = {k: 0 for k in NOVELTY_CLASSES}
    type_counts = {}
    for cl in case["claims"]:
        cid, text = cl["id"], cl["text"]
        ctype, type_basis = claim_type(text, cl["type_explicit"])
        type_counts[ctype] = type_counts.get(ctype, 0) + 1
        crows = claim_rows.get(cid, [])
        pool_ids = {s["id"] for s in pool}
        verified_links = {}
        for r in crows:
            if r["quote_status"] == "verified" and r["source_id"] in pool_ids:
                verified_links.setdefault(r["source_id"], []).append(r["evidence_id"])
        claim_issues = [r["quote_status"] + ":" + r["evidence_id"] for r in crows
                        if r["quote_status"] in ("mismatch", "unknown_source", "no_source_text")]
        if ctype == "unspecified" and text.strip():
            add_issue("UNCLASSIFIED_CLAIM_TYPE",
                      "创新陈述 %s 未能自动归入 method/data/scenario_transfer/conclusion_revision，请人工标注类型。" % cid,
                      [cid])
        nearest_sources = []
        best_shared, best_diff, best_unknown = [], [], []
        caveat = ""
        boundary = ""
        if not text.strip():
            verdict, best_score = "cannot_determine", 0.0
            caveat = "创新陈述为空，无法判断是否被覆盖；请先写出可检验的增量陈述。"
            boundary = caveat
            add_issue("MISSING_CLAIM_TEXT", "创新陈述 %s 文本为空，标为无法确定。" % cid, [cid])
        elif not pool:
            verdict, best_score = "cannot_determine", 0.0
            caveat = "给定证据范围内没有可用文献，无法判断覆盖情况。"
            boundary = caveat
            add_issue("NO_SOURCES_IN_SCOPE", "创新陈述 %s 无可用文献可比对。" % cid, [cid])
        else:
            scored = []
            for s in pool:
                body = s["body"] + "\n" + "\n".join(s["fields"].values())
                scored.append((similarity(text, s["title"], body, idf, n_docs), s))
            scored.sort(key=lambda t: (-t[0], natural_key(t[1]["id"])))
            positive = [(sc, s) for sc, s in scored if sc > 0.0][:3]
            score_by_sid = {s["id"]: sc for sc, s in scored}
            if not positive and verified_links:
                linked_ids = sorted(verified_links, key=natural_key)
                linked_ev = [e for i in linked_ids for e in sorted(verified_links[i], key=natural_key)]
                first_src = next((s for _, s in scored if s["id"] == linked_ids[0]), None)
                nearest_sources.append({"source_id": linked_ids[0], "score": 0.0,
                                        "locator": "source:" + linked_ids[0], "evidence_id": linked_ev[0],
                                        "evidence_basis": "claim_ref", "matched_text": "",
                                        "source_title": first_src["title"] if first_src else "",
                                        "matched_field": ""})
                verdict, best_score = "partially_covered", 0.0
                caveat = ("低词面相似但引用了给定范围内已核实来源的逐字引文：按部分重合处理，"
                          "需人工确认引文是否支持该陈述的增量。")
                boundary = ("在给定 %d 篇证据内词面相似度为 0.0（低于部分阈值 %.2f），但陈述引用了已逐字核实的来源引文"
                            "（来源：%s；证据：%s）：不按“范围内未覆盖”处理，也不能当作独立创新点；"
                            "需说明引用段落与该陈述增量的关系并补充检索。"
                            % (len(pool), PARTIAL_SIM, "、".join(linked_ids), "、".join(linked_ev)))
            elif not positive:
                verdict, best_score = "not_found_in_scope", 0.0
                caveat = SCOPE_CAVEAT
                boundary = ("在给定 %d 篇证据内未发现词面相近的来源（最高相似度 0.0，低于部分阈值 %.2f）；%s"
                            % (len(pool), PARTIAL_SIM, SCOPE_CAVEAT))
            else:
                best_score = positive[0][0]
                for sc, s in positive:
                    ev = _locate_evidence(text, s, crows, passage_rows.get(s["id"], []), idf, n_docs)
                    nearest_sources.append({"source_id": s["id"], "score": sc, "locator": ev["locator"],
                                            "evidence_id": ev["evidence_id"], "evidence_basis": ev["evidence_basis"],
                                            "matched_text": ev["matched_text"][:180],
                                            "source_title": s["title"],
                                            "matched_field": ev.get("matched_field", "")})
                best_source = positive[0][1]
                best_shared, best_diff, best_unknown = _dims(text, best_source)
                if best_score >= HIGH_SIM:
                    verdict = "covered"
                    caveat = "覆盖判断基于给定证据范围内的词面相似与字段重合；不排除范围外工作。"
                    boundary = ("与 %s 相似度 %.3f，达到覆盖阈值 %.2f：该陈述在当前证据中已有对应工作，"
                                "不能直接当作独立创新点；如要坚持，需写出与之不同的实验条件或可检验差异，并补充最新文献。"
                                % (best_source["id"], best_score, HIGH_SIM))
                elif best_score >= PARTIAL_SIM:
                    near_ids = {x["source_id"] for x in nearest_sources if x["score"] >= PARTIAL_SIM}
                    linked = sorted({r["source_id"] for r in crows
                                     if r["quote_status"] == "verified" and r["source_id"] in near_ids})
                    if linked:
                        verdict = "covered"
                        caveat = "词面仅部分重合，但存在已逐字核实并回链到近似来源的引文，按覆盖处理；仍需人工确认引文是否支持该陈述的增量部分。"
                        boundary = ("与 %s 相似度 %.3f 处于部分区间（部分阈值 %.2f / 覆盖阈值 %.2f），但陈述引用了该来源的已核实逐字引文（来源：%s）："
                                    "当前证据下按覆盖处理，不能直接当作独立创新点；需说明与之不同的实验条件或可检验差异。重合维度 %s，差异维度 %s。"
                                    % (best_source["id"], best_score, PARTIAL_SIM, HIGH_SIM, "、".join(linked),
                                       "、".join(best_shared) or "无", "、".join(best_diff) or "无"))
                    else:
                        verdict = "partially_covered"
                        caveat = "部分重合提示需要明确增量边界；重合/差异维度来自词面匹配，需人工复核。"
                        boundary = ("与 %s 部分重合（相似度 %.3f，部分阈值 %.2f / 覆盖阈值 %.2f）：重合维度 %s，差异维度 %s；"
                                    "需说明增量类型（method/data/scenario_transfer/conclusion_revision）并给出差异维度的证据。"
                                    % (best_source["id"], best_score, PARTIAL_SIM, HIGH_SIM,
                                       "、".join(best_shared) or "无", "、".join(best_diff) or "无"))
                elif verified_links:
                    linked_ids = sorted(verified_links, key=lambda sid: (-score_by_sid.get(sid, 0.0), natural_key(sid)))
                    linked_ev = [e for i in linked_ids for e in sorted(verified_links[i], key=natural_key)]
                    linked_src = next((s for s in pool if s["id"] == linked_ids[0]), None)
                    nearest_sources.append({"source_id": linked_ids[0], "score": score_by_sid.get(linked_ids[0], 0.0),
                                            "locator": "source:" + linked_ids[0], "evidence_id": linked_ev[0],
                                            "evidence_basis": "claim_ref", "matched_text": "",
                                            "source_title": linked_src["title"] if linked_src else "",
                                            "matched_field": ""})
                    verdict = "partially_covered"
                    caveat = ("低词面相似但引用了给定范围内已核实来源的逐字引文：按部分重合处理，"
                              "需人工确认引文是否支持该陈述的增量。")
                    boundary = ("与给定范围内来源最高相似度 %.3f 低于部分阈值 %.2f（最接近：%s），但陈述引用了已逐字核实的来源引文"
                                "（来源：%s；证据：%s；对应相似度 %s）：按部分重合处理，不按“范围内未覆盖”处理；"
                                "需说明引用段落与该陈述增量的关系并补充检索。"
                                % (best_score, PARTIAL_SIM, best_source["id"], "、".join(linked_ids),
                                   "、".join(linked_ev),
                                   "、".join("%.3f" % score_by_sid.get(i, 0.0) for i in linked_ids)))
                else:
                    verdict = "not_found_in_scope"
                    caveat = SCOPE_CAVEAT
                    boundary = ("在给定 %d 篇证据内最高相似度 %.3f 低于部分阈值 %.2f（最接近：%s）；%s"
                                % (len(pool), best_score, PARTIAL_SIM, best_source["id"], SCOPE_CAVEAT))
        if ctype == "scenario_transfer" and verdict in ("covered", "partially_covered"):
            boundary += " 该陈述属于场景迁移：重合的是应用做法，不能表述为原理或方法创新。"
        if ctype == "data" and verdict in ("covered", "partially_covered"):
            boundary += " 数据类创新需核对数据范围（分辨率、样本量、许可、时间窗）是否与已有数据不同。"
        cls, cls_zh = novelty_class(ctype, verdict)
        conf = claim_confidence(verdict, best_score, best_shared, nearest_sources, claim_issues,
                                ctype, len(pool), False, HIGH_SIM, PARTIAL_SIM)
        nearest_id = nearest_sources[0]["source_id"] if nearest_sources else ""
        overlap_evidence = [{
            "source_id": ns["source_id"], "source_title": ns.get("source_title", ""),
            "locator": ns["locator"], "evidence_id": ns["evidence_id"],
            "basis": ns["evidence_basis"], "matched_field": ns.get("matched_field", ""),
            "matched_text": ns["matched_text"],
        } for ns in nearest_sources[:3]]
        overlap = {
            "nearest_source_id": nearest_id,
            "best_score": round(best_score, 6),
            "overlap_dimensions": list(best_shared),
            "difference_dimensions": list(best_diff),
            "unknown_dimensions": list(best_unknown),
            "evidence": overlap_evidence,
        }
        if verdict == "cannot_determine":
            diff_stmt = "无法确定与已有工作的差异：" + caveat
        elif verdict == "not_found_in_scope":
            diff_stmt = ("在给定 %d 篇证据内未找到直接覆盖来源；最近来源 %s（相似度 %.3f）。%s"
                         % (len(pool), nearest_id or "无", best_score, SCOPE_CAVEAT))
        else:
            diff_stmt = ("相对 %s（相似度 %.3f）：重合维度 %s；差异维度 %s；字段未知维度 %s。"
                         % (nearest_id, best_score,
                            "、".join(best_shared) or "无", "、".join(best_diff) or "无",
                            "、".join(best_unknown) or "无"))
        followup = followup_search(text, ctype, nearest_sources, idf, n_docs)
        claims_out.append({
            "claim_id": cid, "text": text, "type": ctype, "type_basis": type_basis,
            "declared_type": cl["type_explicit"], "verdict": verdict, "best_score": best_score,
            "novelty_class": cls, "novelty_class_zh": cls_zh,
            "nearest_sources": nearest_sources, "shared_dimensions": best_shared,
            "different_dimensions": best_diff, "unknown_dimensions": best_unknown,
            "overlap": overlap, "difference_statement": diff_stmt,
            "confidence": conf, "followup_search": followup,
            "boundary_note": boundary, "caveat": caveat, "contested": False,
            "contested_refs": [], "ref_issues": claim_issues,
        })
        verdict_summary[verdict] += 1
        class_counts[cls] += 1

    # 6. conflicting evidence registry
    conflicts = []
    seen_conflict_keys = set()
    field_groups = {}
    for row in evidence_rows:
        if row["field"] and row["polarity"] != 0:
            field_groups.setdefault(squash(row["field"]).lower(), []).append(row)
    for key in sorted(field_groups):
        rows = field_groups[key]
        if any(r["polarity"] > 0 for r in rows) and any(r["polarity"] < 0 for r in rows):
            positions = [{"source_id": r["source_id"], "evidence_id": r["evidence_id"],
                          "polarity": r["polarity_label"], "locator": r["locator"],
                          "quote": r["quote"], "quote_status": r["quote_status"]} for r in rows]
            conflicts.append({"field": key, "positions": positions, "resolution": "retained_both_no_average",
                              "note": "同一字段/口径出现方向相反的记录；保留双方，不按多数或平均值裁决，相关判断标为有争议。"})
            seen_conflict_keys.add(key)
    for row in evidence_rows:
        target = row.get("contradicts", "")
        if not target:
            continue
        tgt_rows = [r for r in evidence_rows if r["evidence_id"] == target]
        if not tgt_rows:
            tgt_rows = [r for r in evidence_rows if r["source_id"] == target]
        tgt_rows = [r for r in tgt_rows if r["evidence_id"] != row["evidence_id"]]
        if not tgt_rows:
            add_issue("DANGLING_CONTRADICTS",
                      "证据 %s 声明与 %s 相反，但未找到对应记录。" % (row["evidence_id"], target),
                      [row["evidence_id"], target])
            continue
        other = tgt_rows[0]
        key = "explicit:" + "|".join(sorted([row["evidence_id"], other["evidence_id"]]))
        if key in seen_conflict_keys:
            continue
        seen_conflict_keys.add(key)
        positions = [{"source_id": r["source_id"], "evidence_id": r["evidence_id"],
                      "polarity": r["polarity_label"], "locator": r["locator"],
                      "quote": r["quote"], "quote_status": r["quote_status"]} for r in (row, other)]
        conflicts.append({"field": row["field"] or "explicit_contradiction", "positions": positions,
                          "resolution": "retained_both_no_average",
                          "note": "证据显式声明互相矛盾；保留双方并交由材料质量与实验条件判断。"})

    conflicted_eids, conflicted_sources, conflicted_fields = set(), set(), set()
    for c in conflicts:
        conflicted_fields.add(squash(c["field"]).lower())
        for p in c["positions"]:
            conflicted_eids.add(p["evidence_id"])
            conflicted_sources.add(p["source_id"])
    for c in claims_out:
        refs_hit = [r["evidence_id"] for r in claim_rows.get(c["claim_id"], [])
                    if r["evidence_id"] in conflicted_eids or r["source_id"] in conflicted_sources
                    or (r["field"] and squash(r["field"]).lower() in conflicted_fields)]
        near_hit = [x["source_id"] for x in c["nearest_sources"][:1] if x["source_id"] in conflicted_sources]
        if (refs_hit or near_hit) and c["verdict"] in ("covered", "partially_covered"):
            c["contested"] = True
            c["contested_refs"] = sorted(set(refs_hit))
            if near_hit:
                c["boundary_note"] += " 最接近证据包含方向相反的记录（%s），该判断有争议。" % "、".join(sorted(set(near_hit)))
            else:
                c["boundary_note"] += " 所列证据包含方向相反的记录，该判断有争议。"
            c["confidence"] = claim_confidence(c["verdict"], c["best_score"], c["shared_dimensions"],
                                               c["nearest_sources"], c["ref_issues"], c["type"], len(pool),
                                               True, HIGH_SIM, PARTIAL_SIM)

    # 7. comparison matrix
    matrix = []
    for s in sources:
        miss_dims = [d for d in DIMENSIONS if not s["fields"].get(d)]
        notes = []
        if miss_dims:
            notes.append("比较字段缺失：%s；缺失维度不能直接比较。" % "、".join(miss_dims))
        extra = [k for k in s["fields"] if k not in DIMENSIONS]
        if extra:
            notes.append("附加字段：%s。" % "、".join(sorted(extra)))
        disp = dispositions[s["id"]]
        if disp == "excluded":
            notes.append("被纳排规则排除，不参与自动覆盖判定。")
        elif disp == "unclear":
            notes.append("未命中纳入关键词，待人工筛选。")
        elif disp == "unclassified":
            notes.append("纳排关键词未产生词面命中，暂保留。")
        if not s["passages"]:
            notes.append("无逐条证据记录（passages），回链只能定位到来源级。")
        hit_fields = sorted({c["field"] for c in conflicts if any(p["source_id"] == s["id"] for p in c["positions"])})
        if hit_fields:
            notes.append("涉及冲突字段：%s。" % "、".join(hit_fields))
        near_claims = [c["claim_id"] for c in claims_out
                       if any(x["source_id"] == s["id"] for x in c["nearest_sources"])]
        reason = next(r["reason"] for r in screening_records if r["source_id"] == s["id"])
        matrix.append({
            "source_id": s["id"], "title": s["title"], "year": s["year"], "venue": s["venue"],
            "task": s["fields"].get("task", ""), "method": s["fields"].get("method", ""),
            "data": s["fields"].get("data", ""), "evaluation": s["fields"].get("evaluation", ""),
            "conclusion": s["fields"].get("conclusion", ""),
            "extra_fields": {k: v for k, v in sorted(s["fields"].items()) if k not in DIMENSIONS},
            "disposition": disp, "disposition_reason": reason,
            "evidence_count": len(s["passages"]), "nearest_claims": near_claims,
            "comparability_notes": notes,
        })

    # 8. feasibility / premise audit
    premises_out = []
    p_status_counts = {"supported_by_material": 0, "assumption": 0, "unsupported": 0, "unverified": 0}
    p_category_counts = {}
    for pm in case["premises"]:
        pid, text = pm["id"], pm["text"]
        cat, cat_basis = premise_category(text, pm["category_explicit"])
        p_category_counts[cat] = p_category_counts.get(cat, 0) + 1
        rows = premise_rows.get(pid, [])
        verified = [r for r in rows if r["grounded"]]
        rejected = [r for r in rows if not r["grounded"]]
        raw = _explicit_status(pm["status_explicit"])
        p_issues = []
        if not text.strip():
            add_issue("MISSING_PREMISE_TEXT", "前提 %s 文本为空，无法核查。" % pid, [pid])
            p_issues.append("MISSING_PREMISE_TEXT")
        if raw == "supported":
            if verified:
                status, basis = "supported_by_material", "explicit supported status confirmed by grounded evidence"
            elif rows:
                status, basis = "unverified", "explicit supported status downgraded: evidence not grounded/verified"
                add_issue("PREMISE_EVIDENCE_UNVERIFIED",
                          "前提 %s 声称有据，但引文/定位未通过核实，降级为 unverified。" % pid, [pid])
                p_issues.append("PREMISE_EVIDENCE_UNVERIFIED")
            else:
                status, basis = "unsupported", "explicit supported status downgraded: no evidence reference"
                add_issue("PREMISE_SUPPORT_UNGROUNDED",
                          "前提 %s 声称有据但未给出任何来源，降级为 unsupported。" % pid, [pid])
                p_issues.append("PREMISE_SUPPORT_UNGROUNDED")
        elif raw == "assumption":
            status, basis = "assumption", "explicit assumption" + ("; also has grounded evidence" if verified else "")
        elif raw == "unsupported":
            status, basis = "unsupported", "explicit unsupported"
        else:
            if pm["status_explicit"]:
                add_issue("UNKNOWN_PREMISE_STATUS",
                          "前提 %s 的显式状态“%s”不在词表中，按缺省规则判定。" % (pid, pm["status_explicit"]), [pid])
            if verified:
                status, basis = "supported_by_material", "grounded evidence reference(s)"
            elif rows:
                status, basis = "unverified", "evidence reference present but not grounded/verified"
                add_issue("PREMISE_EVIDENCE_UNVERIFIED",
                          "前提 %s 的证据引用未通过核实（引文不匹配或来源不存在），标为 unverified。" % pid, [pid])
                p_issues.append("PREMISE_EVIDENCE_UNVERIFIED")
            else:
                cue = assumption_cue(text)
                if cue:
                    status, basis = "assumption", "assumption cue: " + cue
                else:
                    status, basis = "unsupported", "no evidence reference and no assumption cue"
        contested = any(r["evidence_id"] in conflicted_eids or
                        (r["field"] and squash(r["field"]).lower() in conflicted_fields) for r in rows)
        if contested:
            p_issues.append("CONTESTED_EVIDENCE")
        p_status_counts[status] += 1
        premises_out.append({
            "premise_id": pid, "text": text, "category": cat, "category_basis": cat_basis,
            "status": status, "basis": basis,
            "verified_evidence": [{"evidence_id": r["evidence_id"], "source_id": r["source_id"],
                                   "locator": r["locator"], "quote_status": r["quote_status"]} for r in verified],
            "rejected_evidence": [{"evidence_id": r["evidence_id"], "source_id": r["source_id"],
                                   "locator": r["locator"], "quote_status": r["quote_status"],
                                   "reason": "ungrounded evidence"} for r in rejected],
            "contested": contested, "issues": p_issues,
            "next_step": premise_next_step(cat, status),
        })
    supported = [p for p in premises_out if p["status"] == "supported_by_material"]
    assumptions = [p for p in premises_out if p["status"] == "assumption"]
    bad = [p for p in premises_out if p["status"] in ("unsupported", "unverified")]
    conditions = ["需在启动前核实的假设（%s）：%s" % (p["premise_id"], p["text"]) for p in assumptions]
    blocking = ["%s（%s）：%s — %s" % (p["premise_id"], p["status"], p["text"], p["basis"]) for p in bad]
    failure_risks = []
    for p in assumptions:
        failure_risks.append({"premise_id": p["premise_id"], "risk": "假设未成立将阻断计划：%s" % p["text"]})
    for p in bad:
        failure_risks.append({"premise_id": p["premise_id"],
                              "risk": "前提缺少有效材料支持（%s），需补齐来源或调整方案：%s" % (p["status"], p["text"])})
    for p in premises_out:
        if p["contested"]:
            failure_risks.append({"premise_id": p["premise_id"],
                                  "risk": "前提所引证据存在相反记录，结论有争议：" + p["text"]})
    if not premises_out:
        feas_verdict = "cannot_determine"
        add_issue("NO_PREMISES", "输入未提供可行性前提（数据/算力/实验/时间/人员），可行性结论标为无法确定。", [])
    elif bad:
        feas_verdict = "blocked_on_unverified_or_unsupported_premises"
    elif assumptions:
        feas_verdict = "feasible_conditional"
    else:
        feas_verdict = "feasible_evidence_backed"
    feasibility = {
        "verdict": feas_verdict, "premises": premises_out,
        "status_counts": p_status_counts, "category_counts": p_category_counts,
        "conditions": conditions, "blocking_premises": blocking, "failure_risks": failure_risks,
        "note": "supported_by_material 仅表示给定材料中存在可核实来源，不等于现实条件已获独立证实；assumption 必须作为条件显式写出。",
    }
    feasibility.update(build_feasibility_plan(premises_out))

    # 9. uncertainties, gaps, status, summary
    uncertainties = []

    def add_unc(code, detail, refs=None):
        uncertainties.append({"code": code, "detail": detail, "refs": list(refs or [])})

    for c in conflicts:
        add_unc("CONFLICTING_EVIDENCE",
                "字段 %s 存在方向相反的记录：%s；保留双方，未做多数裁决。"
                % (c["field"], "、".join(sorted({p["source_id"] for p in c["positions"]}))),
                [p["evidence_id"] for p in c["positions"]])
    for c in claims_out:
        if c["verdict"] == "not_found_in_scope":
            add_unc("SCOPE_BOUNDED_ABSENCE",
                    "创新陈述 %s 在给定证据范围内未找到覆盖；不能推断全球首创。" % c["claim_id"], [c["claim_id"]])
        elif c["verdict"] == "cannot_determine":
            add_unc("UNDETERMINED_CLAIM", "创新陈述 %s 无法判断：%s" % (c["claim_id"], c["caveat"]), [c["claim_id"]])
        if c["contested"]:
            add_unc("CONTESTED_CLAIM", "创新陈述 %s 的最接近证据/引用包含相反记录，判断有争议。" % c["claim_id"], [c["claim_id"]])
    for r in evidence_rows:
        if r["quote_status"] in ("mismatch", "no_source_text"):
            add_unc("UNVERIFIED_QUOTE", "证据 %s 的引文未能逐字核实（%s，来源 %s）。"
                    % (r["evidence_id"], r["quote_status"], r["source_id"]), [r["evidence_id"], r["source_id"]])
        elif r["quote_status"] == "unknown_source":
            add_unc("UNKNOWN_SOURCE_REFERENCE", "证据 %s 引用了不存在的来源 %s。"
                    % (r["evidence_id"], r["source_id"] or "(空)"), [r["evidence_id"]])
    for rec in screening_records:
        if rec["disposition"] == "unclear":
            add_unc("UNSCREENED_SOURCE", "来源 %s 未命中纳入关键词，未进入自动覆盖打分，需人工筛选。" % rec["source_id"], [rec["source_id"]])
    if counts.get("unclassified", 0):
        add_unc("INCLUDE_CRITERIA_UNMATCHED", "纳入关键词未命中任何来源，筛选按未分类保留处理。", [])
    if len(pool) < 3:
        add_unc("SMALL_EVIDENCE_BASE", "可用文献仅 %d 篇，覆盖判断不稳定，结论只具提示性。" % len(pool), [s["id"] for s in pool])
    if missing_components:
        add_unc("UNTESTABLE_QUESTION",
                "研究问题缺少可检验要素：%s；rewrite 中以【待补充】标出。"
                % "、".join(COMPONENT_LABELS[m] for m in missing_components), missing_components)
    if weak_components:
        add_unc("WEAK_QUESTION_COMPONENT",
                "以下要素仅由线索词识别，需人工确认：%s。" % "、".join(COMPONENT_LABELS[m] for m in weak_components), weak_components)
    if not case["case_id"]:
        add_unc("MISSING_CASE_ID", "输入缺少 case_id，结果中 case_id 为空。", [])
    if not case["contract"]["present"]:
        add_unc("NO_OUTPUT_CONTRACT", "输入未提供 output_contract；已输出规范结构，需按实际任务要求核对字段名。", [])
    _, contract_missing, contract_aliases = resolve_contract(case["contract"]["required_fields"])
    if contract_missing:
        add_issue("CONTRACT_FIELD_UNMAPPED",
                  "输出契约要求的字段无法映射到规范输出：%s；已写入 contract_check.missing 与缺口清单。"
                  % "、".join(contract_missing), contract_missing)
        add_unc("CONTRACT_FIELD_UNMAPPED",
                "输出契约字段无法映射：%s；需按输入要求补齐或人工映射。" % "、".join(contract_missing),
                contract_missing)
    for p in premises_out:
        if p["status"] == "assumption":
            add_unc("UNVERIFIED_ASSUMPTION", "可行性前提 %s 为假设，尚未由材料支持：%s" % (p["premise_id"], p["text"]), [p["premise_id"]])
        elif p["status"] in ("unsupported", "unverified"):
            add_unc("PREMISE_NOT_GROUNDED", "可行性前提 %s 状态为 %s：%s" % (p["premise_id"], p["status"], p["text"]), [p["premise_id"]])

    research_gaps = [{
        "claim_id": c["claim_id"], "text": c["text"], "type": c["type"],
        "nearest_source_id": c["nearest_sources"][0]["source_id"] if c["nearest_sources"] else "",
        "nearest_score": c["best_score"],
        "note": "仅在给定证据范围内未找到覆盖；作为候选空白，需扩展检索与概念复核后再立项。",
    } for c in claims_out if c["verdict"] == "not_found_in_scope"]

    partial_flags = {}
    if len(sources) == 0 or len(pool) == 0:
        status = "insufficient_evidence"
    else:
        partial_flags = {
            "missing_components": bool(missing_components),
            "missing_proposal_text": not bool(proposal["text"]),
            "undetermined_claims": any(c["verdict"] == "cannot_determine" for c in claims_out),
            "ungrounded_premises": any(p["status"] in ("unsupported", "unverified") for p in premises_out),
            "quote_issues": any(r["quote_status"] in ("mismatch", "unknown_source", "no_source_text") for r in evidence_rows),
            "unclear_sources": counts.get("unclear", 0) > 0,
            "unclassified_sources": counts.get("unclassified", 0) > 0,
            "missing_case_id": not bool(case["case_id"]),
            "contract_missing": bool(contract_missing),
        }
        status = "partial" if any(partial_flags.values()) else "complete"

    feas_zh = {
        "feasible_evidence_backed": "前提均有材料依据",
        "feasible_conditional": "有条件可行（含假设前提）",
        "blocked_on_unverified_or_unsupported_premises": "存在未核实或无依据前提，当前材料下不可行/需先补证",
        "cannot_determine": "无法判断（缺少前提）",
    }
    summary = ("案例 %s：给定证据 %d 篇，筛后可用 %d 篇（排除 %d、待定 %d、未分类 %d）；研究问题可检验性 %s（缺失：%s）；"
               "创新陈述 %d 条：covered %d、partially_covered %d、not_found_in_scope %d、cannot_determine %d；"
               "冲突 %d 组；可行性：%s（前提 %d 条：有据 %d、假设 %d、未支持/未核实 %d）；总体状态 %s。"
               "not_found_in_scope 仅表示给定证据范围内未见覆盖，不等于全球首创；"
               "supported_by_material 仅表示材料中有可核实来源，不代表现实条件已独立证实。") % (
        case["case_id"] or "(无 case_id)", len(sources), len(pool), counts.get("excluded", 0),
        counts.get("unclear", 0), counts.get("unclassified", 0), research_question["score"],
        "、".join(COMPONENT_LABELS[m] for m in missing_components) or "无",
        len(claims_out), verdict_summary["covered"], verdict_summary["partially_covered"],
        verdict_summary["not_found_in_scope"], verdict_summary["cannot_determine"],
        len(conflicts), feas_zh[feas_verdict], len(premises_out), p_status_counts["supported_by_material"],
        p_status_counts["assumption"], p_status_counts["unsupported"] + p_status_counts["unverified"], status)
    decision = build_decision(status, research_question, claims_out, feasibility, len(pool), conflicts,
                              contract_missing, research_gaps, class_counts)
    summary = summary + " 立项建议：%s（%s）。" % (decision["recommendation"], decision["recommendation_zh"])
    deliverable_check = build_deliverable_check(research_question, matrix, claims_out, conflicts, feasibility,
                                                evidence_rows, research_gaps, summary, search_coverage,
                                                contract_missing)

    type_summary = {k: type_counts[k] for k in sorted(type_counts)}
    input_summary = {
        "case_id": case["case_id"], "task": case["task"][:300],
        "sources_total": len(sources), "sources_in_pool": len(pool),
        "evidence_records_total": case.get("records_total", len(evidence_rows)),
        "evidence_rows": len(evidence_rows), "claims_total": len(claims_out), "premises_total": len(premises_out),
        "mapping": case.get("mapping", {}), "raw_top_keys": case.get("raw_top_keys", []),
        "contract_present": case["contract"]["present"],
        "contract_required_fields": case["contract"]["required_fields"],
        "contract_missing_fields": contract_missing,
        "contract_aliases": contract_aliases,
    }
    sources_meta = [{"source_id": s["id"], "title": s["title"], "year": s["year"], "venue": s["venue"],
                     "disposition": dispositions[s["id"]], "passage_count": len(s["passages"])} for s in sources]
    change_log = [
        {"step": "1", "note": "读取并规范化输入，记录字段映射与输入诊断（生成/重复 id 处理均写入 issues）。"},
        {"step": "2", "note": "按 scope 关键词或显式纳排状态筛选来源；未命中纳入关键词者标为 unclear/unclassified，不静默丢弃。"},
        {"step": "3", "note": "对每条证据回链做来源存在性与引文逐字校验；校验失败降级为 ungrounded，不计入前提支持。"},
        {"step": "4", "note": "用混合中英文词元 IDF 余弦（全文 + 最佳句/标题）给创新陈述打分，按固定阈值给出覆盖结论与边界说明。"},
        {"step": "5", "note": "同一字段上的相反极性证据全部保留并登记冲突；涉及判断标为 contested，不做多数裁决。"},
        {"step": "6", "note": "逐条核查可行性前提，区分 supported_by_material / assumption / unsupported / unverified，输出条件、阻断项与失败风险。"},
        {"step": "7", "note": "汇总状态、不确定性、研究空白与输出契约字段。"},
        {"step": "8", "note": "生成检索覆盖、每条陈述的置信度与补检方向、资源需求与前提后续动作。"},
        {"step": "9", "note": "按固定门槛生成立项建议、四项交付与六类内容自检；verify 可从头复算核对。"},
    ]
    limitations = [
        "覆盖与相似度为词面/字段层面的确定性启发式，不做语义推理；结论用于筛选与边界提示，须由领域研究者复核。",
        "未连接外部数据库：not_found_in_scope 仅代表给定证据范围内未见覆盖，不能推断全球首创。",
        "创新类型、可检验要素与前提类别部分依赖中英文线索词，跨语言或术语差异可能漏检；弱证据标记需人工确认。",
        "可行性 supported_by_material 仅表示材料中存在可核实引文/定位，不代表现实条件已经独立验证。",
        "未给出纳排关键词时默认将给定来源纳入；关键词为长句无法词面命中时保留为 unclassified 并标注。",
    ]
    return {
        "case_id": case["case_id"],
        "status": status,
        "status_flags": partial_flags,
        "input_summary": input_summary,
        "sources": sources_meta,
        "screening": screening,
        "search_coverage": search_coverage,
        "research_question": research_question,
        "comparison_matrix": matrix,
        "evidence_matrix": evidence_rows,
        "novelty_assessment": {
            "claims": claims_out,
            "summary": verdict_summary,
            "novelty_classes": class_counts,
            "by_type": type_summary,
            "thresholds": {"high_sim": HIGH_SIM, "partial_sim": PARTIAL_SIM},
            "scope_caveat": SCOPE_CAVEAT,
        },
        "research_gaps": research_gaps,
        "conflicts": conflicts,
        "feasibility": feasibility,
        "uncertainties": uncertainties,
        "issues": issues,
        "summary": summary,
        "decision": decision,
        "deliverable_check": deliverable_check,
        "method_meta": {
            "version": "1.1.0", "deterministic": True,
            "similarity": "0.5*idf_cosine(claim, title+body)+0.5*max_chunk_cosine",
            "thresholds": {"high_sim": HIGH_SIM, "partial_sim": PARTIAL_SIM},
            "tokenization": "latin alnum words len>=2 + CJK bigrams",
        },
        "change_log": change_log,
        "limitations": limitations,
    }


def naive_audit(case):
    """Naive baseline: substring coverage, trusts any ref, no conflict/quote checks."""
    texts = [squash(source_full_text(s)).lower() for s in case["sources"]]
    claims = []
    for cl in case["claims"]:
        t = squash(cl["text"]).lower()
        verdict = "covered" if (t and any(t in hay for hay in texts)) else "not_found_in_scope"
        claims.append({"claim_id": cl["id"], "verdict": verdict,
                       "declared_unique_without_boundary": verdict == "not_found_in_scope"})
    premises = []
    for pm in case["premises"]:
        raw = _explicit_status(pm["status_explicit"])
        if raw == "assumption":
            status = "assumption"
        elif raw == "supported":
            status = "supported_by_material"
        elif raw == "unsupported":
            status = "unsupported"
        elif pm["refs"]:
            status = "supported_by_material"
        elif assumption_cue(pm["text"]):
            status = "assumption"
        else:
            status = "unsupported"
        premises.append({"premise_id": pm["id"], "status": status})
    return {
        "name": "naive-baseline",
        "testable": bool((case["proposal"]["text"] or "").strip()),
        "missing_components": [],
        "screening": {s["id"]: "included" for s in case["sources"]},
        "claims": claims, "premises": premises,
        "conflicts": [], "quote_issues": [],
        "note": "朴素基线：整句子串匹配判覆盖（匹配不到即宣称全新），问题非空即视为可检验，信任任意证据引用，不登记冲突、不核查引文。",
    }


def compare_with_labels(case, analysis, naive, labels):
    def pct(ok, total):
        return round(ok / total, 4) if total else None

    expected_claims = labels.get("claims", {})
    full_claims = {c["claim_id"]: c for c in analysis["novelty_assessment"]["claims"]}
    naive_claims = {c["claim_id"]: c for c in naive["claims"]}
    claim_total = len(expected_claims)
    full_wrong = sorted(k for k, v in expected_claims.items() if full_claims.get(k, {}).get("verdict") != v)
    naive_wrong = sorted(k for k, v in expected_claims.items() if naive_claims.get(k, {}).get("verdict") != v)

    expected_premises = labels.get("premises", {})
    full_prem = {p["premise_id"]: p for p in analysis["feasibility"]["premises"]}
    naive_prem = {p["premise_id"]: p for p in naive["premises"]}
    prem_total = len(expected_premises)
    full_prem_wrong = sorted(k for k, v in expected_premises.items() if full_prem.get(k, {}).get("status") != v)
    naive_prem_wrong = sorted(k for k, v in expected_premises.items() if naive_prem.get(k, {}).get("status") != v)

    exp_conf = labels.get("conflicts", [])
    full_conf = [c["field"] for c in analysis["conflicts"]]
    naive_conf = []
    conf_matched_full = [f for f in exp_conf if f in full_conf]
    conf_matched_naive = [f for f in exp_conf if f in naive_conf]

    exp_qi = labels.get("quote_issues", [])
    bad_rows = [r for r in analysis["evidence_matrix"]
                if r["quote_status"] in ("mismatch", "unknown_source", "no_source_text")]

    def match_quote_issues(rows):
        used, matched, missed = set(), [], []
        for exp in exp_qi:
            hit = None
            for idx, r in enumerate(rows):
                if idx in used:
                    continue
                if r["source_id"] == exp.get("source_id", "") and exp.get("quote_contains", "") in (r.get("quote") or ""):
                    hit = idx
                    break
            if hit is None:
                missed.append(exp)
            else:
                used.add(hit)
                matched.append(exp)
        return matched, missed

    full_qi_matched, full_qi_missed = match_quote_issues(bad_rows)

    exp_test = labels.get("testable")
    exp_missing = sorted(labels.get("missing_components", []))
    rq = analysis["research_question"]

    exp_screen = labels.get("screening", {})
    full_screen = {r["source_id"]: r["disposition"] for r in analysis["screening"]["records"]}
    naive_screen = naive["screening"]

    def screen_acc(pred):
        ok = sum(1 for k, v in exp_screen.items() if pred.get(k) == v)
        return {"correct": ok, "total": len(exp_screen), "accuracy": pct(ok, len(exp_screen))}

    def novel_free(claims_dict, naive_mode=False):
        if naive_mode:
            return sum(1 for c in claims_dict.values() if c.get("declared_unique_without_boundary"))
        return sum(1 for c in claims_dict.values()
                   if c["verdict"] == "not_found_in_scope" and not str(c.get("caveat", "")).strip())

    return {
        "labels_source": labels.get("note", "synthetic self-test labels; not official"),
        "claims": {
            "total": claim_total,
            "full": {"correct": claim_total - len(full_wrong),
                     "accuracy": pct(claim_total - len(full_wrong), claim_total), "mismatched": full_wrong},
            "naive": {"correct": claim_total - len(naive_wrong),
                      "accuracy": pct(claim_total - len(naive_wrong), claim_total), "mismatched": naive_wrong},
            "novel_without_boundary": {"full": novel_free(full_claims), "naive": novel_free(naive_claims, True)},
        },
        "testability": {
            "expected_testable": exp_test,
            "full_testable_correct": rq["testable"] == exp_test,
            "naive_testable_correct": naive["testable"] == exp_test,
            "expected_missing": exp_missing,
            "full_missing": rq["missing"],
            "full_missing_match": sorted(rq["missing"]) == exp_missing,
            "naive_missing": naive["missing_components"],
            "naive_missing_match": sorted(naive["missing_components"]) == exp_missing,
        },
        "premises": {
            "total": prem_total,
            "full": {"correct": prem_total - len(full_prem_wrong),
                     "accuracy": pct(prem_total - len(full_prem_wrong), prem_total), "mismatched": full_prem_wrong},
            "naive": {"correct": prem_total - len(naive_prem_wrong),
                      "accuracy": pct(prem_total - len(naive_prem_wrong), prem_total), "mismatched": naive_prem_wrong},
        },
        "conflicts": {
            "expected": exp_conf, "full_detected": full_conf, "naive_detected": naive_conf,
            "full_recall": {"matched": len(conf_matched_full), "total": len(exp_conf),
                            "recall": pct(len(conf_matched_full), len(exp_conf))},
            "naive_recall": {"matched": len(conf_matched_naive), "total": len(exp_conf),
                             "recall": pct(len(conf_matched_naive), len(exp_conf))},
        },
        "quote_issues": {
            "expected": len(exp_qi),
            "full": {"matched": len(full_qi_matched), "recall": pct(len(full_qi_matched), len(exp_qi)),
                     "missed": full_qi_missed},
            "naive": {"matched": 0, "recall": pct(0, len(exp_qi)) if exp_qi else None},
        },
        "screening": {"full": screen_acc(full_screen), "naive": screen_acc(naive_screen)},
    }
