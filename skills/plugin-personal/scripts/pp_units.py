"""Unit symbol normalization and numeric cell parsing for plugin-personal.

Pure standard library, offline, deterministic. No I/O.
"""

import re
from decimal import Decimal, InvalidOperation

_SUP = str.maketrans({
    '⁰': '0', '¹': '1', '²': '2', '³': '3', '⁴': '4', '⁵': '5',
    '⁶': '6', '⁷': '7', '⁸': '8', '⁹': '9', '⁻': '-', '⁺': '+',
})

# Compact spelling (lowercase, no spaces / middle dots / carets, unicode minus -> '-')
# mapped to one canonical unit symbol per quantity.
ALIASES = {
    'mah/g': 'mAh/g', 'mahg-1': 'mAh/g',
    'ah/kg': 'Ah/kg', 'ahkg-1': 'Ah/kg',
    'wh/kg': 'Wh/kg', 'whkg-1': 'Wh/kg',
    'wh/l': 'Wh/L', 'whl-1': 'Wh/L',
    'j/g': 'J/g', 'jg-1': 'J/g',
    '°c': '°C', '℃': '°C', 'degc': '°C', 'celsius': '°C',
    'k': 'K', 'kelvin': 'K',
    '%': '%', 'pct': '%', 'percent': '%',
    'wt%': 'wt%', 'wt.%': 'wt%', 'at%': 'at%', 'at.%': 'at%',
    'vol%': 'vol%', 'vol.%': 'vol%',
    'h': 'h', 'hr': 'h', 'hrs': 'h', 'hour': 'h', 'hours': 'h',
    'min': 'min', 'mins': 'min', 'minute': 'min', 'minutes': 'min',
    's': 's', 'sec': 's', 'secs': 's', 'second': 's', 'seconds': 's',
    'nm': 'nm', 'µm': 'µm', 'um': 'µm', 'mm': 'mm', 'cm': 'cm', 'm': 'm',
    'mg': 'mg', 'g': 'g', 'kg': 'kg',
    'ma': 'mA', 'a': 'A',
    'ma/cm2': 'mA/cm²', 'macm-2': 'mA/cm²', 'ma/cm²': 'mA/cm²',
    'mg/cm2': 'mg/cm²', 'mgcm-2': 'mg/cm²', 'mg/cm²': 'mg/cm²',
    'c': 'C', '1c': 'C',
    'mol/l': 'mol/L', 'moll-1': 'mol/L',
    'mmol/l': 'mmol/L', 'mmoll-1': 'mmol/L',
    'mol/kg': 'mol/kg', 'molkg-1': 'mol/kg',
    'pa': 'Pa', 'kpa': 'kPa', 'mpa': 'MPa', 'gpa': 'GPa', 'bar': 'bar',
    'ω': 'Ω', 'ohm': 'Ω', 'ohms': 'Ω', 'ωcm2': 'Ω·cm²', 'ohmcm2': 'Ω·cm²',
    'v': 'V', 'mv': 'mV', 'kv': 'kV',
    'hz': 'Hz', 'khz': 'kHz', 'mhz': 'MHz',
}

DIMENSIONS = {
    'mAh/g': 'specific_capacity', 'Ah/kg': 'specific_capacity',
    'Wh/kg': 'specific_energy', 'J/g': 'specific_energy', 'Wh/L': 'energy_density',
    '°C': 'temperature', 'K': 'temperature',
    '%': 'percentage', 'wt%': 'percentage', 'at%': 'percentage', 'vol%': 'percentage',
    'h': 'time', 'min': 'time', 's': 'time',
    'nm': 'length', 'µm': 'length', 'mm': 'length', 'cm': 'length', 'm': 'length',
    'mg': 'mass', 'g': 'mass', 'kg': 'mass',
    'mA': 'current', 'A': 'current', 'mA/cm²': 'current_density',
    'mg/cm²': 'mass_loading', 'C': 'c_rate',
    'mol/L': 'concentration', 'mmol/L': 'concentration', 'mol/kg': 'concentration',
    'Pa': 'pressure', 'kPa': 'pressure', 'MPa': 'pressure', 'GPa': 'pressure', 'bar': 'pressure',
    'Ω': 'resistance', 'Ω·cm²': 'area_resistance',
    'V': 'voltage', 'mV': 'voltage', 'kV': 'voltage',
    'Hz': 'frequency', 'kHz': 'frequency', 'MHz': 'frequency',
}

_BRACKET_RE = re.compile(r'[\(\[]([^\(\)\[\]]{1,24})[\)\]]\s*$')
_SCI_RE = re.compile(
    r'^([+\-−]?\d+(?:\.\d+)?)\s*[×xX*]\s*10\s*(?:\^|\*\*)?\s*([+\-−]?\d+)\s*(.*)$')
_MAIN_RE = re.compile(
    r'^([+\-−]?\d[\d,]*(?:\.\d+)?|[+\-−]?\.\d+)(?:[eE]([+\-]?\d+))?'
    r'(?:\s*(?:±|\+/-|\+-)\s*(\d[\d,]*(?:\.\d+)?))?\s*(.*)$')


def _compact(text):
    s = str(text).translate(_SUP)
    s = s.replace('−', '-').replace('–', '-').replace('μ', 'µ')
    for ch in ('·', '⋅', '•', '^'):
        s = s.replace(ch, '')
    s = re.sub(r'\s+', '', s)
    return s.lower()


def normalize_unit(raw):
    """Return a dict describing the unit spelling and its canonical symbol."""
    text = '' if raw is None else str(raw).strip()
    if not text:
        return {'raw': '', 'canonical': None, 'known': False, 'dimension': 'unitless'}
    if text == 'M':
        canon = 'mol/L'
    else:
        canon = ALIASES.get(_compact(text))
    if canon:
        return {'raw': text, 'canonical': canon, 'known': True,
                'dimension': DIMENSIONS.get(canon, 'unknown')}
    cleaned = re.sub(r'\s+', ' ', str(text).translate(_SUP)).strip()
    return {'raw': text, 'canonical': cleaned, 'known': False, 'dimension': 'unknown'}


def parse_decimal(token):
    """Parse a numeric token (unicode minus, thousands commas, e-notation) or return None."""
    t = str(token).strip().replace('−', '-').replace('–', '-')
    t = t.replace(',', '').replace(' ', '').replace('\u00a0', '')
    if not t:
        return None
    try:
        d = Decimal(t)
    except InvalidOperation:
        return None
    if not d.is_finite():
        return None
    return d


def plain_decimal(d):
    """Exact plain-string form of a Decimal without trailing zeros or rounding."""
    if d == 0:
        return '0'
    s = format(d, 'f')
    if '.' in s:
        s = s.rstrip('0').rstrip('.')
    return s or '0'


def header_unit(header):
    """Extract a known unit from trailing parentheses/brackets of a column header."""
    if not header:
        return ''
    m = _BRACKET_RE.search(str(header).strip())
    if not m:
        return ''
    cand = m.group(1).strip()
    return cand if normalize_unit(cand)['known'] else ''


def header_base(header):
    """Header text without a trailing known-unit bracket group."""
    h = '' if header is None else str(header).strip()
    m = _BRACKET_RE.search(h)
    if m and normalize_unit(m.group(1).strip())['known']:
        return h[:m.start()].strip() or h
    return h


def parse_cell(raw_cell, hdr_unit=None):
    """Parse a table cell into value + canonical unit.

    If the cell carries no unit and the column header supplies one, the header
    unit is used and unit_from is 'header'.
    """
    raw = '' if raw_cell is None else str(raw_cell).strip()
    fail = {'ok': False, 'value_text': None, 'value_decimal': None, 'uncertainty': None,
            'unit_raw': '', 'unit_canonical': None, 'unit_known': False,
            'dimension': 'unknown', 'unit_from': 'none',
            'error': 'empty_cell' if raw == '' else 'non_numeric_cell'}
    if raw == '':
        return fail
    num_text = None
    unc_text = None
    unit_part = ''
    m = _SCI_RE.match(raw)
    if m:
        mant = parse_decimal(m.group(1))
        power = parse_decimal(m.group(2))
        if mant is None or power is None or power != power.to_integral_value():
            return fail
        try:
            d = mant * (Decimal(10) ** int(power))
        except InvalidOperation:
            return fail
        num_text = m.group(1).replace('−', '-')
        unc_text = None
        unit_part = m.group(3).strip()
    else:
        m = _MAIN_RE.match(raw)
        if not m:
            return fail
        mant = parse_decimal(m.group(1))
        if mant is None:
            return fail
        if m.group(2) is not None:
            exp = parse_decimal(m.group(2))
            if exp is None:
                return fail
            try:
                d = mant * (Decimal(10) ** int(exp))
            except InvalidOperation:
                return fail
        else:
            d = mant
        num_text = m.group(1).replace('−', '-')
        if m.group(3) is not None:
            u = parse_decimal(m.group(3))
            if u is None:
                return fail
            unc_text = plain_decimal(u)
        unit_part = m.group(4).strip()
    if unit_part and re.match(r'^[+\-−–]?\d', unit_part):
        return fail
    if unit_part in ('-', '—', '–'):
        unit_part = ''
    if unit_part == '' and hdr_unit:
        unit_part = str(hdr_unit).strip()
        unit_from = 'header'
    elif unit_part != '':
        unit_from = 'cell'
    else:
        unit_from = 'none'
    uinfo = normalize_unit(unit_part)
    return {'ok': True, 'value_text': num_text, 'value_decimal': plain_decimal(d),
            'uncertainty': unc_text, 'unit_raw': uinfo['raw'],
            'unit_canonical': uinfo['canonical'], 'unit_known': uinfo['known'],
            'dimension': uinfo['dimension'], 'unit_from': unit_from, 'error': None}
