#!/usr/bin/env python3
'''Fictional synthetic candidate: composite 3-point Gauss-Legendre quadrature.

Usage: python -B gauss3.py INPUT.json OUTPUT.json
Input params: n_panels (integer >= 1).
'''
import json
import math
import sys

EXACT_EXP = 1.0 - math.exp(-1.0)
EXACT_SIN10 = (1.0 - math.cos(10.0)) / 10.0


def f_exp(x):
    return math.exp(-x)


def f_sin10(x):
    return math.sin(10.0 * x)


def integrate(func, n, a=0.0, b=1.0):
    node = math.sqrt(3.0 / 5.0)
    w_center = 8.0 / 9.0
    w_side = 5.0 / 9.0
    h = (b - a) / n
    total = 0.0
    for i in range(n):
        mid = a + (i + 0.5) * h
        half = h / 2.0
        total += half * (w_center * func(mid) + w_side * func(mid - half * node) + w_side * func(mid + half * node))
    return total


def main(argv):
    if len(argv) != 3:
        print('usage: gauss3.py INPUT.json OUTPUT.json', file=sys.stderr)
        return 2
    with open(argv[1], encoding='utf-8') as handle:
        payload = json.load(handle)
    params = payload.get('params') or {}
    try:
        n = int(params.get('n_panels', 32))
    except (TypeError, ValueError):
        print('n_panels must be an integer', file=sys.stderr)
        return 2
    if n < 1:
        print('n_panels must be >= 1, got %r' % n, file=sys.stderr)
        return 2
    integral_exp = integrate(f_exp, n)
    integral_sin10 = integrate(f_sin10, n)
    metrics = {
        'integral_exp': integral_exp,
        'integral_sin10': integral_sin10,
        'abs_error_exp': abs(integral_exp - EXACT_EXP),
        'abs_error_sin10': abs(integral_sin10 - EXACT_SIN10),
    }
    result = {'status': 'ok', 'metrics': metrics, 'notes': {'rule': 'composite_gauss_legendre_3', 'n_panels_used': n}}
    with open(argv[2], 'w', encoding='utf-8', newline='\n') as handle:
        json.dump(result, handle, ensure_ascii=False, sort_keys=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
