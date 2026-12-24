"""Environment tool discovery and optional external converters for slides-paper.

Reads environment/resources.yaml when present (the runtime provides it),
resolves declared tools plus common converter binaries, and runs them with
short timeouts. Every external step is optional: callers fall back to the
built-in PDF layout preview and pure-stdlib parsing when nothing is available.
"""
import glob
import os
import re
import shlex
import shutil
import subprocess

TOOL_SCHEMA = "slides-paper.env-tools/1"
KNOWN_TOOLS = ("office-renderer", "pdf-render-tool", "pdf-text-tool", "ocr-tool", "font-discovery",
               "browser-automation", "libreoffice", "soffice", "pdftoppm", "pdftocairo", "pdftotext",
               "mutool", "gs", "unoconv", "pptx2pdf")
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
_PATH_RE = re.compile(r"(/[A-Za-z0-9_.\-/]+)")


def _split_cmd(s):
    try:
        toks = shlex.split(s, posix=(os.name != "nt"))
    except ValueError:
        toks = s.split()
    out = []
    for t in toks:
        if len(t) >= 2 and t[0] == t[-1] and t[0] in "\"'":
            t = t[1:-1]
        out.append(t)
    return out


def _read_text(path):
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            return fh.read()
    except OSError:
        return ""


def _candidate_files(case_dir=None):
    out = []
    envp = os.environ.get("SLIDES_PAPER_RESOURCES")
    if envp:
        out.append(envp)
    out += ["/input/environment/resources.yaml", "/input/resources.yaml", "/app/work/environment/resources.yaml"]
    if case_dir:
        out += [os.path.join(case_dir, "environment", "resources.yaml"), os.path.join(case_dir, "resources.yaml")]
    cwd = os.getcwd()
    out += [os.path.join(cwd, "environment", "resources.yaml"), os.path.join(cwd, "resources.yaml")]
    seen, uniq = set(), []
    for p in out:
        if p and p not in seen:
            seen.add(p)
            uniq.append(p)
    return uniq


def _parse_resources(text):
    entries = {}
    cur = None
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = re.match(r"^\s*[-*]?\s*(?:name|tool|id)\s*:\s*[\"']?([A-Za-z0-9_.-]+)[\"']?\s*$", line, re.I)
        if m:
            cur = m.group(1).strip().lower()
            entries.setdefault(cur, {"name": cur, "commands": [], "paths": [], "mentions": []})
            continue
        m = re.match(r"^\s*([A-Za-z0-9][A-Za-z0-9_.-]*)\s*:\s*$", line)
        if m and m.group(1).lower() in KNOWN_TOOLS:
            cur = m.group(1).lower()
            entries.setdefault(cur, {"name": cur, "commands": [], "paths": [], "mentions": []})
            continue
        m = re.match(r"^\s*([A-Za-z0-9][A-Za-z0-9_.-]*)\s*:\s*(.+?)\s*$", line)
        if m:
            key = m.group(1).lower()
            val = m.group(2).strip().strip("\"'")
            if key in ("name", "tool", "id") and _NAME_RE.match(val):
                cur = val.lower()
                entries.setdefault(cur, {"name": cur, "commands": [], "paths": [], "mentions": []})
                continue
            if cur:
                ent = entries[cur]
                if key in ("command", "cmd", "usage", "entry", "entrypoint", "bin", "executable", "path", "script", "run",
                           "invocation", "invoke", "call", "cli", "program", "binary", "location", "exec", "exe"):
                    if val and val not in ent["commands"]:
                        ent["commands"].append(val)
                elif key in ("description", "desc", "purpose", "note"):
                    ent["mentions"].append(val[:160])
        for tok in _PATH_RE.findall(line):
            base = tok.rsplit("/", 1)[-1].lower()
            hit = None
            for nm in KNOWN_TOOLS:
                if base == nm or base.startswith(nm + ".") or base.startswith(nm + "-") or nm.replace("-", "") in base.replace("-", ""):
                    hit = nm
                    break
            if hit:
                ent = entries.setdefault(hit, {"name": hit, "commands": [], "paths": [], "mentions": []})
                if tok not in ent["paths"]:
                    ent["paths"].append(tok)
            elif cur and ("/" in tok) and tok not in entries[cur]["paths"] and len(entries[cur]["paths"]) < 8:
                entries[cur]["paths"].append(tok)
    return entries


def _resolve_candidate(tok):
    if not tok or "$" in tok or tok.startswith("-"):
        return None
    tok = tok.strip().strip("\"'")
    if not tok:
        return None
    try:
        if ("/" in tok or "\\" in tok) and os.path.isfile(tok) and os.access(tok, os.F_OK | os.X_OK):
            return tok
    except OSError:
        return None
    if "/" not in tok and "\\" not in tok:
        try:
            w = shutil.which(tok)
            return w if w else None
        except Exception:
            return None
    return None


def discover_environment(case_dir=None):
    found_file = None
    for p in _candidate_files(case_dir):
        if p and os.path.isfile(p):
            found_file = p
            break
    text = _read_text(found_file) if found_file else ""
    entries = _parse_resources(text) if text else {}
    tools = {}
    for nm, ent in sorted(entries.items()):
        exes = []
        for cmd in ent.get("commands") or []:
            toks = _split_cmd(cmd)
            r = _resolve_candidate(toks[0]) if toks else None
            if r and r not in exes:
                exes.append(r)
        for p in ent.get("paths") or []:
            try:
                if os.path.isfile(p) and os.access(p, os.F_OK | os.X_OK) and p not in exes:
                    exes.append(p)
            except OSError:
                continue
        if exes or ent.get("commands") or ent.get("paths"):
            tools[nm] = {"exe": exes, "commands": ent.get("commands") or []}
    for nm in ("soffice", "libreoffice", "pdftoppm", "pdftocairo", "pdftotext", "mutool", "gs", "unoconv",
               "office-renderer", "pdf-render-tool", "pdf-text-tool"):
        try:
            w = shutil.which(nm)
        except Exception:
            w = None
        if w:
            tools.setdefault(nm, {"exe": [], "commands": []})["exe"].append(w)
    resolved = {nm: sorted({p for p in (v.get("exe") or [])}) for nm, v in sorted(tools.items())}
    return {"schema": TOOL_SCHEMA, "resources_yaml_found": bool(found_file), "declared_tools": sorted(entries.keys()),
            "resolved": resolved,
            "commands": {nm: v.get("commands") for nm, v in sorted(tools.items()) if v.get("commands")}}


def environment_summary(env):
    res = (env or {}).get("resolved") or {}
    return {"resources_yaml_found": bool((env or {}).get("resources_yaml_found")),
            "declared_tools": (env or {}).get("declared_tools") or [],
            "resolved_tools": sorted(k for k, v in res.items() if v),
            "office_renderer_available": bool(res.get("office-renderer") or res.get("soffice") or res.get("libreoffice")),
            "rasterizer_available": bool(any(res.get(k) for k in ("pdftoppm", "pdftocairo", "mutool", "gs", "pdf-render-tool"))),
            "pdf_text_tool_available": bool(res.get("pdf-text-tool") or res.get("pdftotext") or res.get("ocr-tool"))}


def _run(cmd, timeout=75):
    env = os.environ.copy()
    env.setdefault("PATH", os.defpath)
    try:
        cp = subprocess.run(cmd, capture_output=True, timeout=timeout, env=env)
        return {"code": cp.returncode, "stdout": cp.stdout, "stderr": cp.stderr}
    except Exception as exc:
        return {"code": -1, "error": type(exc).__name__}


def _expand(template, mapping):
    argv, used = [], False
    for p in _split_cmd(template):
        q = p
        for k, v in mapping.items():
            for form in ("{%s}" % k, "<%s>" % k):
                if form in q:
                    q = q.replace(form, v)
                    used = True
        argv.append(q)
    return argv, used


def _office_commands(env, pptx, out_dir, out_pdf):
    res = (env or {}).get("resolved") or {}
    templates = (env or {}).get("commands") or {}
    cmds = []
    for nm in ("office-renderer", "libreoffice", "soffice"):
        for tmpl in templates.get(nm) or []:
            argv, used = _expand(tmpl, {"input": pptx, "pptx": pptx, "output": out_pdf, "output_dir": out_dir,
                                         "outdir": out_dir, "format": "pdf"})
            if used and argv:
                cmds.append((nm + "-template", argv))
    for nm in ("soffice", "libreoffice"):
        for exe in res.get(nm) or []:
            cmds.append((nm, [exe, "--headless", "--norestore", "--convert-to", "pdf", "--outdir", out_dir, pptx]))
    for exe in res.get("office-renderer") or []:
        cmds.append(("office-renderer", [exe, "--input", pptx, "--output", out_pdf]))
        cmds.append(("office-renderer", [exe, pptx, out_pdf]))
        cmds.append(("office-renderer", [exe, pptx, out_dir]))
        cmds.append(("office-renderer", [exe, "--format", "pdf", "--output-dir", out_dir, pptx]))
    for exe in res.get("unoconv") or []:
        cmds.append(("unoconv", [exe, "-f", "pdf", "-o", out_pdf, pptx]))
    for exe in res.get("pptx2pdf") or []:
        cmds.append(("pptx2pdf", [exe, pptx, out_pdf]))
    return cmds


def convert_pptx_to_pdf(pptx_path, out_dir, env):
    target = os.path.join(out_dir, "preview.pdf")
    rec = {"attempted": False, "ok": False, "engine": None, "error": None, "attempts": [], "pdf_bytes": None}
    cmds = _office_commands(env, pptx_path, out_dir, target)
    if not cmds:
        rec["error"] = "no_office_renderer"
        return rec
    before = set(os.listdir(out_dir)) if os.path.isdir(out_dir) else set()
    stem_pdf = os.path.join(out_dir, os.path.splitext(os.path.basename(pptx_path))[0] + ".pdf")
    for nm, argv in cmds[:6]:
        rec["attempted"] = True
        r = _run(argv, timeout=75)
        rec["attempts"].append({"tool": nm, "code": r.get("code")})
        rec["error"] = r.get("error") or ("no_pdf_exit_%s" % r.get("code"))
        cands = []
        for c in [target, stem_pdf]:
            if os.path.isfile(c) and os.path.getsize(c) > 200:
                cands.append(c)
        try:
            for fn in sorted(os.listdir(out_dir)):
                p = os.path.join(out_dir, fn)
                if fn.lower().endswith(".pdf") and fn not in before and p not in cands and os.path.getsize(p) > 200:
                    cands.append(p)
        except OSError:
            pass
        for c in cands:
            try:
                with open(c, "rb") as fh:
                    head = fh.read(5)
            except OSError:
                continue
            if not head.startswith(b"%PDF-"):
                continue
            if os.path.abspath(c) != os.path.abspath(target):
                try:
                    shutil.copyfile(c, target)
                except OSError:
                    continue
                try:
                    os.remove(c)
                except OSError:
                    pass
            rec.update({"ok": True, "engine": nm, "error": None, "pdf_bytes": os.path.getsize(target)})
            return rec
    return rec


def _png_key(path):
    m = re.search(r"-(\d+)\.png$", path)
    return int(m.group(1)) if m else 0


def rasterize_pdf(pdf_path, out_dir, env, max_pages=24):
    rec = {"attempted": False, "ok": False, "engine": None, "pngs": [], "error": None}
    for fn in glob.glob(os.path.join(out_dir, "preview-*.png")):
        try:
            os.remove(fn)
        except OSError:
            pass
    res = (env or {}).get("resolved") or {}
    templates = (env or {}).get("commands") or {}
    stem = os.path.join(out_dir, "preview")
    cmds = []
    for nm in ("pdf-render-tool",):
        for tmpl in templates.get(nm) or []:
            argv, used = _expand(tmpl, {"input": pdf_path, "pdf": pdf_path, "output_dir": out_dir, "outdir": out_dir,
                                         "output": stem, "format": "png"})
            if used and argv:
                cmds.append((nm + "-template", argv))
        for exe in res.get(nm) or []:
            cmds.append((nm, [exe, pdf_path, "--output-dir", out_dir, "--format", "png"]))
            cmds.append((nm, [exe, pdf_path, stem]))
    for nm in ("pdftoppm", "pdftocairo"):
        for exe in res.get(nm) or []:
            cmds.append((nm, [exe, "-png", "-r", "72", pdf_path, stem]))
    for exe in res.get("mutool") or []:
        cmds.append(("mutool", [exe, "draw", "-o", os.path.join(out_dir, "preview-%d.png"), "-r", "72", pdf_path]))
    for exe in res.get("gs") or []:
        cmds.append(("gs", [exe, "-q", "-dNOPAUSE", "-dBATCH", "-sDEVICE=png16m", "-r72",
                            "-sOutputFile=" + os.path.join(out_dir, "preview-%d.png"), pdf_path]))
    for nm, argv in cmds[:6]:
        rec["attempted"] = True
        r = _run(argv, timeout=90)
        pngs = sorted(glob.glob(os.path.join(out_dir, "preview-*.png")), key=_png_key)
        good = []
        for p in pngs:
            try:
                with open(p, "rb") as fh:
                    if fh.read(8) == b"\x89PNG\r\n\x1a\n":
                        good.append(p)
            except OSError:
                continue
        if good:
            final = []
            for i, p in enumerate(good[:max_pages], 1):
                dst = os.path.join(out_dir, "preview-%d.png" % i)
                if os.path.abspath(p) != os.path.abspath(dst):
                    try:
                        os.replace(p, dst)
                    except OSError:
                        continue
                final.append(os.path.basename(dst))
            if final:
                rec.update({"ok": True, "engine": nm, "pngs": final, "error": None})
                return rec
        rec["error"] = r.get("error") or ("no_png_exit_%s" % r.get("code"))
    return rec


def extract_pdf_text(pdf_path, env, work_dir, timeout=60):
    """Return (text, engine) using a declared pdf-text-tool/ocr-tool/pdftotext, else ('', None)."""
    res = (env or {}).get("resolved") or {}
    templates = (env or {}).get("commands") or {}
    out_txt = os.path.join(work_dir, "_pdf_extract.txt")
    cmds = []
    for nm in ("pdf-text-tool", "ocr-tool"):
        for tmpl in templates.get(nm) or []:
            argv, used = _expand(tmpl, {"input": pdf_path, "pdf": pdf_path, "output": out_txt,
                                         "output_dir": work_dir, "outdir": work_dir})
            if used and argv:
                cmds.append((nm + "-template", argv))
        for exe in res.get(nm) or []:
            cmds.append((nm, [exe, pdf_path, "--output", out_txt]))
            cmds.append((nm, [exe, pdf_path, out_txt]))
    for exe in res.get("pdftotext") or []:
        cmds.append(("pdftotext", [exe, "-layout", pdf_path, "-"]))
    for nm, argv in cmds[:6]:
        r = _run(argv, timeout=timeout)
        stdout = (r.get("stdout") or b"").decode("utf-8", "replace").strip()
        txt = ""
        if os.path.isfile(out_txt):
            txt = _read_text(out_txt).strip()
            try:
                os.remove(out_txt)
            except OSError:
                pass
        text = txt if len(txt) >= len(stdout) else stdout
        if len(text) >= 20:
            return text, nm
    return "", None
