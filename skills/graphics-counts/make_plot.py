#!/usr/bin/env python3
"""Create figure.svg, figure.png (600 dpi) and caption.txt from raw.csv + design.json.

Usage:
    python -X utf8 make_plot.py <raw.csv> <design.json> <output_dir>

Exit codes: 0 ok, 1 rendering error, 2 usage or design/input error.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import plot_core  # noqa: E402


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 3:
        print("usage: python -X utf8 make_plot.py <raw.csv> <design.json> <output_dir>", file=sys.stderr)
        return 2
    raw_path, design_path, out_dir = argv
    try:
        stats = plot_core.compute(raw_path, design_path)
    except plot_core.DesignError as exc:
        print("design error: %s" % exc, file=sys.stderr)
        return 2
    except Exception as exc:
        print("design error: input could not be processed (%s: %s)" % (type(exc).__name__, exc), file=sys.stderr)
        return 2
    out = Path(out_dir)
    try:
        out.mkdir(parents=True, exist_ok=True)
        caption = plot_core.build_caption(stats)
        (out / "caption.txt").write_text(caption, encoding="utf-8", newline="\n")
    except Exception as exc:
        print("output error: %s: %s" % (type(exc).__name__, exc), file=sys.stderr)
        return 1
    try:
        import render_mpl

        render_mpl.render(stats, out)
    except Exception as exc:
        print("render error: %s: %s" % (type(exc).__name__, exc), file=sys.stderr)
        return 1
    payload = {
        "status": "ok",
        "files": ["figure.svg", "figure.png", "caption.txt"],
        "summary": plot_core.summary(stats),
    }
    print(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
