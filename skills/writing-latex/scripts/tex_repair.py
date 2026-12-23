"""Deterministic, source-preserving repair of fixable LaTeX issues.

Every change is recorded as an invertible edit on the ORIGINAL line numbers of
its file, so the repair can be replayed backwards and checked.
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

from latex_io import dump_json, encode_lines, read_text_meta, sha256_bytes, sha256_file
from tex_rules import SCHEMA_CHANGES, SCHEMA_MANIFEST, package_rank, split_keys
from tex_scan import audit_project, summarize

SCHEMA_REPAIR = "writing-latex/repair-report/1"
TEXT_EXTS = (".tex", ".bib", ".sty", ".cls", ".bst", ".def", ".clo")
COPY_EXTS = TEXT_EXTS + (".pdf", ".png", ".jpg", ".jpeg", ".eps")
BS = chr(92)
_PURE_USEPKG_RE = re.compile(r"^" + re.escape(BS) + r"usepackage(\[[^\]]*\])?\{([^}]*)\}$")
_USEPKG_PREFIX_RE = re.compile(r"^\s*" + re.escape(BS) + r"(usepackage|RequirePackage)(?![A-Za-z@])")
_DOCCLASS_RE = re.compile(re.escape(BS) + r"documentclass(?![A-Za-z@])")
_BEGIN_DOC_RE = re.compile(re.escape(BS) + r"begin\s*\{document\}")


def strip_line_comment(line):
    out = []
    i = 0
    while i < len(line):
        ch = line[i]
        if ch == BS and i + 1 < len(line):
            out.append(line[i:i + 2])
            i += 2
            continue
        if ch == "%":
            break
        out.append(ch)
        i += 1
    return "".join(out)


def pure_usepackage_names(line):
    """Return package names when the whole line is one usepackage command, else None."""
    code = strip_line_comment(line).strip()
    m = _PURE_USEPKG_RE.match(code)
    if not m:
        return None
    return split_keys(m.group(2))


class EditBook:
    def __init__(self, root, report):
        self.root = Path(root)
        self.report = report
        self.main = report["main"]
        self.metas = {}
        self.lines = {}
        self.edits = {}
        self.changes = []
        self.unapplied = []
        self.seq = 0
        self.added_packages = {}
        for rel in report["project_files"]:
            if not rel.lower().endswith(TEXT_EXTS):
                continue
            try:
                meta = read_text_meta(self.root / rel)
            except ValueError:
                continue
            self.metas[rel] = meta
            self.lines[rel] = meta["text"].split("\n")

    def lines_of(self, rel):
        return self.lines.get(rel, [])

    def _add_edit(self, rel, start, end, new):
        self.seq += 1
        orig = self.lines_of(rel)[start - 1:end] if end >= start else []
        edit = {"seq": self.seq, "start": int(start), "end": int(end), "new": list(new), "orig": list(orig)}
        self.edits.setdefault(rel, []).append(edit)
        return edit

    def change(self, rule, file, line, before, after, reason, resolves, edit_objs, detail=None):
        idxs = [self.edits[file].index(e) for e in edit_objs]
        rec = {"id": "C%03d" % (len(self.changes) + 1), "rule": rule, "file": file, "line": int(line),
               "before": list(before), "after": list(after), "reason": reason, "resolves": resolves,
               "edits": idxs}
        if detail:
            rec["detail"] = detail
        self.changes.append(rec)
        return rec

    def _skip(self, issue, why):
        self.unapplied.append({"issue": issue["id"], "rule": issue["fix"].get("rule"),
                               "file": issue["file"], "line": issue["line"], "reason": why})
        return False

    def fix_remove_duplicate(self, issue):
        fx = issue["fix"]
        rel, ln, pkg = fx.get("file"), fx.get("line"), fx.get("package")
        lines = self.lines_of(rel)
        if not rel or not isinstance(ln, int) or not (1 <= ln <= len(lines)):
            return self._skip(issue, "line out of range")
        names = pure_usepackage_names(lines[ln - 1])
        if names is None or pkg not in names:
            return self._skip(issue, "line is not a standalone usepackage command")
        if len(names) > 1:
            return self._skip(issue, "line loads several packages; edit it manually")
        e = self._add_edit(rel, ln, ln, [])
        self.change("remove_duplicate_package", rel, ln, [lines[ln - 1]], [], issue["message"],
                    issue["id"], [e])
        return True

    def fix_move_after_hyperref(self, issue):
        fx = issue["fix"]
        rel, ln = fx.get("file"), fx.get("line")
        lines = self.lines_of(rel)
        if not rel or not isinstance(ln, int) or not (1 <= ln <= len(lines)):
            return self._skip(issue, "line out of range")
        if pure_usepackage_names(lines[ln - 1]) != [fx.get("package")]:
            return self._skip(issue, "package line is not a standalone usepackage command")
        hyp_line = None
        for p in self.report["info"]["packages"]:
            if p["name"] == "hyperref" and p["file"] == rel:
                hyp_line = p["line"]
                break
        if hyp_line is None:
            return self._skip(issue, "hyperref line not found in the same file")
        hyp_names = pure_usepackage_names(lines[hyp_line - 1])
        if hyp_names is None or "hyperref" not in hyp_names:
            return self._skip(issue, "hyperref line is not a standalone usepackage command")
        if hyp_line <= ln:
            return self._skip(issue, "hyperref already precedes this package line")
        moved = lines[ln - 1]
        e_del = self._add_edit(rel, ln, ln, [])
        e_ins = self._add_edit(rel, hyp_line + 1, hyp_line, [moved])
        self.change("move_after_hyperref", rel, ln, [moved], [moved], issue["message"], issue["id"],
                    [e_del, e_ins], detail="line %d removed and re-inserted after line %d" % (ln, hyp_line))
        return True

    def package_anchor(self):
        rel = self.main
        lines = self.lines_of(rel)
        last_use, docclass, begin = None, None, None
        for idx, line in enumerate(lines, 1):
            code = strip_line_comment(line)
            if _USEPKG_PREFIX_RE.match(code):
                last_use = idx
            elif _DOCCLASS_RE.search(code):
                docclass = idx
            elif _BEGIN_DOC_RE.search(code):
                begin = idx
                break
        gap = last_use or docclass or ((begin - 1) if begin else None)
        return (rel, gap) if gap and gap >= 1 else None

    def fix_add_package(self, issue):
        fx = issue["fix"]
        pkg = fx.get("package")
        if pkg in self.added_packages:
            first = self.added_packages[pkg]
            self.change("add_package", first["file"], first["line"], [], [], issue["message"], issue["id"], [],
                        detail="satisfied by the existing insertion of %s from change %s (no extra edit)" % (pkg, first["id"]))
            return True
        anchor = self.package_anchor()
        if anchor is None:
            return self._skip(issue, "no usepackage/documentclass line in the main file to anchor the insertion")
        rel, gap = anchor
        new = [BS + "usepackage{" + pkg + "}"]
        e = self._add_edit(rel, gap + 1, gap, new)
        rec = self.change("add_package", rel, gap, [], new, issue["message"], issue["id"], [e],
                          detail="inserted after line %d (provides %s)" % (gap, fx.get("provides", "")))
        self.added_packages[pkg] = {"file": rel, "line": gap, "id": rec["id"]}
        return True

    def fix_append_end_document(self, issue):
        fx = issue["fix"]
        rel = fx.get("file") or issue["file"]
        lines = self.lines_of(rel)
        if not lines:
            return self._skip(issue, "file is empty")
        last = None
        for idx in range(len(lines), 0, -1):
            if lines[idx - 1].strip():
                last = idx
                break
        if last is None:
            return self._skip(issue, "file is empty")
        new = [BS + "end{document}"]
        e = self._add_edit(rel, last + 1, last, new)
        self.change("append_end_document", rel, last, [], new, issue["message"], issue["id"], [e],
                    detail="appended after the last non-blank line (%d)" % last)
        return True

    def apply_fix(self, issue):
        rule = issue["fix"].get("rule")
        fn = {"remove_duplicate_package": self.fix_remove_duplicate,
              "move_after_hyperref": self.fix_move_after_hyperref,
              "add_package": self.fix_add_package,
              "append_end_document": self.fix_append_end_document}.get(rule)
        if fn is None:
            return self._skip(issue, "unknown fix rule")
        return fn(issue)

    def _line_start(self, rel, ln):
        return sum(len(x) + 1 for x in self.lines_of(rel)[:ln - 1])

    def apply_escape_fixes(self, fixable):
        groups = {}
        for issue in fixable:
            fx = issue.get("fix") or {}
            if fx.get("rule") not in ("escape_text_special", "escape_alignment_tab"):
                continue
            rel, ln, off = fx.get("file"), fx.get("line"), fx.get("offset")
            if not rel or not isinstance(ln, int) or not isinstance(off, int):
                self._skip(issue, "missing file/line/offset for escape repair")
                continue
            groups.setdefault((rel, ln), []).append((off, issue))
        for (rel, ln), items in sorted(groups.items()):
            lines = self.lines_of(rel)
            if not (1 <= ln <= len(lines)):
                for _off, issue in items:
                    self._skip(issue, "line out of range")
                continue
            line = lines[ln - 1]
            start = self._line_start(rel, ln)
            picks = {}
            for off, issue in items:
                col = off - start
                if 0 <= col < len(line) and line[col] in "_^&":
                    picks.setdefault(col, (line[col], issue))
                else:
                    self._skip(issue, "offset does not point at a raw special character on this line")
            if not picks:
                continue
            new_line = line
            for col in sorted(picks, reverse=True):
                ch = new_line[col]
                new_line = new_line[:col] + BS + ch + new_line[col + 1:]
            if new_line == line:
                continue
            e = self._add_edit(rel, ln, ln, [new_line])
            first = None
            for col in sorted(picks):
                _ch, issue = picks[col]
                rule = (issue.get("fix") or {}).get("rule") or "escape_text_special"
                if first is None:
                    first = self.change(rule, rel, ln, [line], [new_line], issue["message"],
                                        issue["id"], [e])
                else:
                    self.change(rule, rel, ln, [line], [new_line], issue["message"], issue["id"], [],
                                detail="covered by the same line edit as change " + first["id"])

    def apply_all(self):
        fixable = [i for i in self.report["issues"] if i["fixable"] and i.get("fix")]
        escape_rules = {"escape_text_special", "escape_alignment_tab"}
        self.apply_escape_fixes(fixable)
        order = {"remove_duplicate_package": 0, "move_after_hyperref": 1, "append_end_document": 2,
                 "add_package": 3}
        adds = [i for i in fixable if i["fix"].get("rule") == "add_package"]
        adds.sort(key=lambda i: (package_rank(i["fix"].get("package", "")), i["fix"].get("package", ""), i["id"]))
        rest = [i for i in fixable if i["fix"].get("rule") != "add_package"
                and i["fix"].get("rule") not in escape_rules]
        rest.sort(key=lambda i: (order.get(i["fix"].get("rule"), 9), i["file"], i["line"], i["id"]))
        # move_after_hyperref must be collected before add_package so that a moved
        # cleveref lands directly after hyperref and ahead of inserted packages
        for issue in rest + adds:
            if issue["fix"].get("rule") == "move_after_hyperref":
                continue
            self.apply_fix(issue)
        for issue in rest:
            if issue["fix"].get("rule") == "move_after_hyperref":
                self.apply_fix(issue)
        return self


def _apply_edits(lines, edits):
    out = list(lines)
    for e in sorted(edits, key=lambda e: (e["start"], e["end"], e["seq"]), reverse=True):
        out[e["start"] - 1:e["end"]] = list(e["new"])
    return out


def issue_fingerprint(issue):
    extra = issue.get("extra") or issue.get("detail") or {}
    key = (extra.get("key") or extra.get("cmd") or extra.get("env") or extra.get("value")
           or extra.get("package") or "")
    return "|".join([issue["code"], issue.get("file") or "", str(key)])


def _error_counts(report):
    counts = {}
    for item in report["issues"]:
        if item["severity"] == "error":
            fp = issue_fingerprint(item)
            counts[fp] = counts.get(fp, 0) + 1
    return dict(sorted(counts.items()))


def repair_project(root, main=None, spec=None, out_dir=None):
    root = Path(root)
    if not root.is_dir():
        raise ValueError("project path is not a directory: " + root.name)
    pre = audit_project(str(root), main=main, spec=spec)
    main_rel = pre.get("main")
    if not main_rel:
        raise ValueError("no main LaTeX document found; add " + BS + "documentclass or pass --main")
    if out_dir is None:
        raise ValueError("out_dir is required")
    out = Path(out_dir)
    rr, oo = root.resolve(), out.resolve()
    if oo == rr or rr in oo.parents:
        raise ValueError("output directory must be outside the project root")
    if out.exists() and any(out.iterdir()):
        raise ValueError("output directory exists and is not empty: " + out.name)

    book = EditBook(root, pre).apply_all()
    repaired = out / "repaired"
    repaired.mkdir(parents=True, exist_ok=True)
    files_meta = {}
    skipped = []
    for rel in pre["project_files"]:
        src = root / rel
        dst = repaired / rel
        low = rel.lower()
        if low.endswith(TEXT_EXTS):
            meta = book.metas.get(rel)
            if meta is None:
                skipped.append({"path": rel, "reason": "not valid UTF-8 text"})
                continue
            lines_orig = book.lines[rel]
            if rel in book.edits:
                lines_new = _apply_edits(lines_orig, book.edits[rel])
                data = encode_lines(lines_new, newline=meta["newline"], bom=meta["bom"])
            else:
                lines_new = lines_orig
                data = meta["bytes"]
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(data)
            files_meta[rel] = {"sha256_original": sha256_bytes(meta["bytes"]),
                               "sha256_repaired": sha256_bytes(data),
                               "lines_original": len(lines_orig), "lines_repaired": len(lines_new),
                               "modified": rel in book.edits}
        else:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
            files_meta[rel] = {"sha256_original": sha256_file(src), "sha256_repaired": sha256_file(dst),
                               "lines_original": None, "lines_repaired": None, "modified": False,
                               "copied_verbatim": low not in COPY_EXTS}

    post = audit_project(str(repaired), main=main_rel, spec=pre.get("spec") or None)
    manifest = {
        "schema": SCHEMA_MANIFEST, "main": main_rel, "file_count": len(files_meta),
        "total_bytes": sum((repaired / rel).stat().st_size for rel in files_meta),
        "files": [{"path": rel, "bytes": (repaired / rel).stat().st_size,
                   "sha256": files_meta[rel]["sha256_repaired"], "modified": files_meta[rel]["modified"]}
                  for rel in sorted(files_meta)],
        "skipped": skipped,
    }
    edits_out = {rel: [dict(e) for e in book.edits[rel]] for rel in sorted(book.edits)}
    changes_doc = {
        "schema": SCHEMA_CHANGES, "main": main_rel, "spec": pre.get("spec"),
        "edits": edits_out, "changes": book.changes, "unapplied": book.unapplied,
        "files": files_meta, "pre_summary": summarize(pre), "post_summary": summarize(post),
        "pre_error_counts": _error_counts(pre),
    }
    report_doc = {"schema": SCHEMA_REPAIR, "main": main_rel, "pre": summarize(pre),
                  "post": summarize(post), "changes": book.changes, "unapplied": book.unapplied,
                  "skipped_files": skipped}
    dump_json(out / "changes.json", changes_doc)
    dump_json(out / "manifest.json", manifest)
    dump_json(out / "report.json", report_doc)
    return {"out_dir": str(out), "main": main_rel, "pre": pre, "post": post, "changes": book.changes,
            "unapplied": book.unapplied, "manifest": manifest, "skipped": skipped}


def replay_repair(repaired_dir, rel, edits, sha_original):
    meta = read_text_meta(Path(repaired_dir) / rel)
    lines = meta["text"].split("\n")
    delta = 0
    problems = []
    for e in sorted(edits, key=lambda e: (e["start"], e["end"], e["seq"])):
        s = e["start"]
        k = len(e["new"])
        if s < 1 or s - 1 + k > len(lines):
            problems.append("edit seq %d falls outside the repaired file" % e["seq"])
            break
        cur = lines[s - 1:s - 1 + k]
        if cur != list(e["new"]):
            problems.append("edit seq %d does not match repaired content at line %d" % (e["seq"], s))
            break
        lines[s - 1:s - 1 + k] = list(e["orig"])
    raw = encode_lines(lines, newline=meta["newline"], bom=meta["bom"])
    got = sha256_bytes(raw)
    if not problems and sha_original and got != sha_original:
        problems.append("reconstructed bytes do not hash to sha256_original")
    return {"ok": not problems, "sha256_reconstructed": got, "sha256_original": sha_original,
            "problems": problems}


def verify_repair(out_dir, spec=None):
    from latex_io import load_json
    out = Path(out_dir)
    changes_doc = load_json(out / "changes.json")
    manifest = load_json(out / "manifest.json")
    repaired = out / "repaired"
    if not repaired.is_dir():
        raise ValueError("repaired/ directory is missing from the repair output")
    errors = []
    checks = {"manifest_match": False, "replay_match": False, "no_remaining_fixable": False,
              "no_introduced_errors": False}

    man_files = {f["path"]: f for f in manifest.get("files", [])}
    actual = {}
    for p in sorted(repaired.rglob("*")):
        if p.is_file():
            rel = p.relative_to(repaired).as_posix()
            actual[rel] = {"bytes": p.stat().st_size, "sha256": sha256_file(p)}
    man_problems = []
    if sorted(actual) != sorted(man_files):
        man_problems.append("file set differs from manifest")  # details kept out to stay deterministic
    for rel in sorted(set(actual) & set(man_files)):
        if actual[rel]["sha256"] != man_files[rel].get("sha256") or actual[rel]["bytes"] != man_files[rel].get("bytes"):
            man_problems.append("hash or size mismatch for " + rel)
    if manifest.get("total_bytes") != sum(v["bytes"] for v in actual.values()):
        man_problems.append("total_bytes in manifest does not match repaired files")
    checks["manifest_match"] = not man_problems
    errors.extend(man_problems)

    replay_problems = []
    edits = changes_doc.get("edits", {})
    files_meta = changes_doc.get("files", {})
    for rel in sorted(edits):
        fm = files_meta.get(rel, {})
        if not (repaired / rel).is_file():
            replay_problems.append(rel + ": repaired file missing")
            continue
        rep = replay_repair(repaired, rel, edits[rel], fm.get("sha256_original"))
        if not rep["ok"]:
            replay_problems.append(rel + ": " + "; ".join(rep["problems"]))
        if fm.get("sha256_repaired") and actual.get(rel, {}).get("sha256") != fm.get("sha256_repaired"):
            replay_problems.append(rel + ": repaired hash differs from changes.json")
    for rel in sorted(files_meta):
        if files_meta[rel].get("modified") and rel not in edits:
            replay_problems.append(rel + ": marked modified but has no recorded edits")
        if rel in edits and not files_meta[rel].get("modified"):
            replay_problems.append(rel + ": has edits but is not marked modified")
    checks["replay_match"] = not replay_problems
    errors.extend(replay_problems)

    spec_use = spec if spec is not None else changes_doc.get("spec")
    post = audit_project(str(repaired), main=changes_doc.get("main"), spec=spec_use)
    rem = [i for i in post["issues"] if i["fixable"]]
    checks["no_remaining_fixable"] = not rem
    if rem:
        errors.append("repaired tree still has %d fixable issue(s): %s"
                      % (len(rem), ", ".join(i["id"] + ":" + i["code"] for i in rem[:10])))

    pre_counts = changes_doc.get("pre_error_counts", {})
    post_counts = _error_counts(post)
    introduced = []
    for fp in sorted(post_counts):
        if post_counts[fp] > pre_counts.get(fp, 0):
            introduced.append({"fingerprint": fp, "pre": pre_counts.get(fp, 0), "post": post_counts[fp]})
    checks["no_introduced_errors"] = not introduced
    if introduced:
        errors.append("repair introduced %d new error fingerprint(s): %s"
                      % (len(introduced), ", ".join(x["fingerprint"] for x in introduced[:10])))
    return {"schema": "writing-latex/verify/1", "ok": all(checks.values()), "checks": checks,
            "errors": errors, "pre_summary": changes_doc.get("pre_summary"),
            "post_summary": summarize(post),
            "remaining_fixable": [{"id": i["id"], "code": i["code"], "file": i["file"], "line": i["line"]}
                                  for i in rem],
            "introduced_errors": introduced}
