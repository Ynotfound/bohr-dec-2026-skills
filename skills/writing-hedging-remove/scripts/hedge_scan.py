#!/usr/bin/env python3
# Entry point for writing-hedging-remove tools (run with -B to avoid bytecode).
import sys
from hx_cli import main

if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
