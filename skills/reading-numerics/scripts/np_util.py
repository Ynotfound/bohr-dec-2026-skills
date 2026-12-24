'''Deterministic IO and numeric helpers shared by the numrepro tools.'''
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from fractions import Fraction
from hashlib import sha256
import json
import math
import os

TOOL = 'numrepro'
VERSION = '1.1.0'
SCHEMA = 'numrepro-report/1'


class NumReproError(Exception):
    '''Readable input or contract error carrying structured diagnostics.'''

    def __init__(self, message, diagnostics=None):
        super().__init__(message)
        self.message = message
        self.diagnostics = list(diagnostics or [])


def diag(code, message, where=''):
    item = {'code': code, 'message': message}
    if where:
        item['where'] = where
    return item


def read_text(path):
    try:
        with open(path, 'rb') as handle:
            raw = handle.read()
    except OSError as exc:
        raise NumReproError('cannot read file', [diag('io_error', 'cannot open ' + str(path) + ' (' + exc.__class__.__name__ + ')', str(path))])
    try:
        return raw.decode('utf-8-sig')
    except UnicodeDecodeError as exc:
        raise NumReproError('file is not valid UTF-8', [diag('encoding_error', str(exc), str(path))])


def load_json(path, what='JSON'):
    text = read_text(path)
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise NumReproError(what + ' is not valid JSON', [diag('json_error', 'line %d column %d: %s' % (exc.lineno, exc.colno, exc.msg), os.path.basename(str(path)))])


def as_fraction(value):
    '''Exact decimal fraction from int, float, Decimal or str; None if not numeric.'''
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return Fraction(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            return None
        return Fraction(repr(value))
    if isinstance(value, Decimal):
        if not value.is_finite():
            return None
        return Fraction(value)
    if isinstance(value, str):
        text = value.strip().replace('_', '').replace(' ', '')
        if not text:
            return None
        try:
            return Fraction(text)
        except (ValueError, ZeroDivisionError):
            try:
                number = Decimal(text)
            except InvalidOperation:
                return None
            if not number.is_finite():
                return None
            return Fraction(number)
    return None


def finite_float(value):
    '''Float64 view of a numeric value; None when not numeric, not finite or outside the float64 range.'''
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, str):
        fraction = as_fraction(value)
        return finite_float(fraction) if fraction is not None else None
    if isinstance(value, Fraction):
        if value == 0:
            return 0.0
        if value.numerator.bit_length() > 1100 or value.denominator.bit_length() > 1100:
            return None
        try:
            number = float(value)
        except (OverflowError, ValueError):
            return None
        if number == 0.0 or not math.isfinite(number):
            return None
        return number
    if isinstance(value, int):
        if value == 0:
            return 0.0
        if value.bit_length() > 1100:
            return None
        try:
            number = float(value)
        except (OverflowError, ValueError):
            return None
        return number if math.isfinite(number) else None
    if isinstance(value, Decimal):
        if not value.is_finite():
            return None
        if value == 0:
            return 0.0
        number = float(value)
        if number == 0.0 or not math.isfinite(number):
            return None
        return number
    return None


def as_float(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float, str, Fraction, Decimal)):
        return finite_float(value)
    return None


def canonical_json(obj, pretty=False):
    try:
        if pretty:
            text = json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        else:
            text = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise NumReproError('value cannot be serialized deterministically', [diag('serialize_error', str(exc))])
    return text


def sha256_text(text):
    return sha256(text.encode('utf-8')).hexdigest()


def write_text(path, text):
    folder = os.path.dirname(os.path.abspath(path))
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='\n') as handle:
        handle.write(text)


def write_json(path, obj, pretty=True):
    write_text(path, canonical_json(obj, pretty=pretty) + '\n')


def pick(mapping, names, default=None):
    if not isinstance(mapping, dict):
        return default
    for name in names:
        if name in mapping and mapping[name] is not None:
            return mapping[name]
    return default


def clean_text(value, limit=500):
    if value is None:
        return ''
    text = str(value).replace('\r\n', '\n').replace('\r', '\n')
    text = ''.join(ch if ch == '\n' or ch >= ' ' else ' ' for ch in text)
    if len(text) > limit:
        return text[-limit:]
    return text


def replace_prefix(text, prefix, label):
    if not prefix or not text:
        return text
    variants = {prefix, prefix.replace('\\', '/'), prefix.replace('/', '\\')}
    for item in sorted(variants, key=len, reverse=True):
        if item:
            text = text.replace(item, label)
    return text


def fmt(value, digits=10):
    if value is None:
        return '-'
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if value == 0:
            return '0'
        if value == int(value) and abs(value) < 1e15:
            return str(int(value))
        return format(value, '.%dg' % digits)
    return str(value)


def locator_label(locator):
    if not locator:
        return ''
    if isinstance(locator, str):
        return ' '.join(locator.split())
    if isinstance(locator, dict):
        parts = []
        leading = ['source', 'paper', 'doc', 'kind']
        middle = ['page', 'section', 'table', 'figure', 'path', 'line', 'row', 'column', 'paragraph', 'field']
        for key in leading:
            if key in locator and locator[key] not in (None, ''):
                parts.append(str(locator[key]))
        for key in middle:
            if key in locator and locator[key] not in (None, ''):
                parts.append('%s %s' % (key, locator[key]))
        for key in sorted(k for k in locator if k not in leading and k not in middle):
            if locator[key] not in (None, ''):
                parts.append('%s %s' % (key, locator[key]))
        return '; '.join(parts)
    return str(locator)
