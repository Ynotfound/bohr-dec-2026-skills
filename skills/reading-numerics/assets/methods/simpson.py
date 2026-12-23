#!/usr/bin/env python3
'''Fictional synthetic candidate: composite Simpson quadrature (stdlib only).

Usage: python -B simpson.py INPUT.json OUTPUT.json
Input params: n_panels (even integer >= 2).
'''
import json
import math
import sys


def f_exp(x):
    return math.exp(-x)


def f_sin10(x):
    return math.sin(10.0 * x)


def integrate(func, n, a=0.0, b=1.0):
    h = (b - a) / n
    total = func(a) + func(b)
    for i in range(1, n):
        total += (4.0 if i % 2 else 2.0) * func(a + i * h)
    return total * h / 3.0


def main(argv):
    if len(argv) != 3:
        print('usage: simpson.py INPUT.json OUTPUT.json', file=sys.stderr)
        return 2
    with open(argv[1], encoding='utf-8') as handle:
        payload = json.load(handle)
    params = payload.get('params') or {}
    try:
        n = int(params.get('n_panels', 32))
    except (TypeError, ValueError):
        print('n_panels must be an integer', file=sys.stderr)
        return 2
    if n < 2 or n % 2 != 0:
        print('n_panels must be even and >= 2, got %r' % n, file=sys.stderr)
        return 2
    metrics = {
        'integral_exp': integrate(f_exp, n),
        'integral_sin10': integrate(f_sin10, n),
    }
    result = {'status': 'ok', 'metrics': metrics, 'notes': {'rule': 'composite_simpson', 'n_panels_used': n}}
    with open(argv[2], 'w', encoding='utf-8', newline='\n') as handle:
        json.dump(result, handle, ensure_ascii=False, sort_keys=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
