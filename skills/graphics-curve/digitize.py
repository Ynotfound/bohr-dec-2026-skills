#!/usr/bin/env python3
"""Root entry point for the graphics-curve skill (same behaviour as scripts/digitize.py).

Runtime contract (works from any working directory):
    python3 -B digitize.py <image> <meta.json> <output_dir>
    python3 -B digitize.py --input-dir <dir> --out <output_dir>
    python3 -B digitize.py            auto-find image + meta under GC_INPUT_DIR, /input,
                                      /app/input, /data/input, ./input or cwd; write
                                      data.csv, figure.svg and result.json to --out,
                                      GC_OUTPUT_DIR, /app/output or ./output
Extra helper: verify <out_dir>
"""
import os
import runpy
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, 'scripts')
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

if __name__ == '__main__':
    runpy.run_path(os.path.join(SCRIPTS, 'digitize.py'), run_name='__main__')
