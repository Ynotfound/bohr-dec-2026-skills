"""reading-synthesis: unit normalization, canonical keys, comparability (stdlib only)."""
import re
from decimal import Decimal, InvalidOperation


def _dec(v):
    try:
        return Decimal(str(v).replace(',', '').strip())
    except (InvalidOperation, ValueError, AttributeError):
        return None


def _num(d, places=6):
    if d is None:
        return None
    q = d.quantize(Decimal(1).scaleb(-places))
    if q == q.to_integral_value():
        return int(q)
    return float(q)


def _fstr(d):
    q = d.normalize()
    s = format(q, 'f')
    if '.' in s and len(s.split('.')[1]) > 10:
        s = format(q.quantize(Decimal(1).scaleb(-10)).normalize(), 'f')
    return s if s not in ('', '-0') else '0'


def _clean_unit(u):
    u = str(u or '').strip()
    for a, b in (('−', '-'), ('–', '-'), ('‐', '-'), ('⁻', '-'), ('¹', '1'), ('·', ' '), ('•', ' '), ('∙', ' '),
                 ('⋅', ' '), ('℃', '°c')):
        u = u.replace(a, b)
    return u.lower().strip()


def _compact(u):
    return re.sub(r'\s+', '', _clean_unit(u))


_T_FRAC = Decimal(1) / Decimal(60)
_PCT = {'%': 1, 'percent': 1, 'pct': 1, 'percentage': 1}
_RATE = {'min-1': ('min^-1', Decimal(1)), 'min^-1': ('min^-1', Decimal(1)), '/min': ('min^-1', Decimal(1)),
         '1/min': ('min^-1', Decimal(1)), 'h-1': ('min^-1', _T_FRAC), 'h^-1': ('min^-1', _T_FRAC),
         '/h': ('min^-1', _T_FRAC), '1/h': ('min^-1', _T_FRAC), 's-1': ('min^-1', Decimal(60)),
         's^-1': ('min^-1', Decimal(60)), '/s': ('min^-1', Decimal(60)), '1/s': ('min^-1', Decimal(60))}
_CAP = {'mg/g': 1, 'mgg-1': 1, 'mgg^-1': 1, 'mgg-¹': 1}
_CONC = {'mg/l': ('mg/L', Decimal(1), ''), 'mgl-1': ('mg/L', Decimal(1), ''), 'mg/liter': ('mg/L', Decimal(1), ''),
         'g/l': ('mg/L', Decimal(1000), 'g/L to mg/L: multiply by 1000'),
         'gl-1': ('mg/L', Decimal(1000), 'g/L to mg/L: multiply by 1000'),
         'ug/ml': ('mg/L', Decimal(1), ''), 'µg/ml': ('mg/L', Decimal(1), ''), 'μg/ml': ('mg/L', Decimal(1), ''),
         'ppm': ('mg/L', Decimal(1), 'ppm treated as mg/L for dilute aqueous solutions (approximate)')}
_MOLAR = {'mm': 'mM', 'millimolar': 'mM', 'um': 'µM', 'µm': 'µM', 'μm': 'µM'}
_TIME = {'min': ('min', Decimal(1), ''), 'mins': ('min', Decimal(1), ''), 'minute': ('min', Decimal(1), ''),
         'minutes': ('min', Decimal(1), ''), 'h': ('min', Decimal(60), 'h to min: multiply by 60'),
         'hr': ('min', Decimal(60), 'h to min: multiply by 60'), 'hrs': ('min', Decimal(60), 'h to min: multiply by 60'),
         'hour': ('min', Decimal(60), 'h to min: multiply by 60'), 'hours': ('min', Decimal(60), 'h to min: multiply by 60'),
         's': ('min', _T_FRAC, 's to min: divide by 60'), 'sec': ('min', _T_FRAC, 's to min: divide by 60'),
         'secs': ('min', _T_FRAC, 's to min: divide by 60'), 'second': ('min', _T_FRAC, 's to min: divide by 60'),
         'seconds': ('min', _T_FRAC, 's to min: divide by 60'),
         'd': ('min', Decimal(1440), 'd to min: multiply by 1440'), 'day': ('min', Decimal(1440), 'd to min: multiply by 1440'),
         'days': ('min', Decimal(1440), 'd to min: multiply by 1440')}
_CURRENCY = {'usd': 'USD', 'us$': 'USD', '$': 'USD', 'dollar': 'USD', 'dollars': 'USD',
             'cny': 'CNY', 'rmb': 'CNY', 'yuan': 'CNY', '元': 'CNY', '¥': 'CNY', 'eur': 'EUR', '€': 'EUR'}
_TEMP = {'°c': ('°C', Decimal(1), Decimal(0), ''), 'c': ('°C', Decimal(1), Decimal(0), ''),
         'degc': ('°C', Decimal(1), Decimal(0), ''), 'degreesc': ('°C', Decimal(1), Decimal(0), ''),
         'degrees': ('°C', Decimal(1), Decimal(0), ''), 'k': ('°C', Decimal(1), Decimal('-273.15'), 'K to °C: subtract 273.15'),
         'kelvin': ('°C', Decimal(1), Decimal('-273.15'), 'K to °C: subtract 273.15')}


def _map_unit(field, key, exchange_rates):
    """Return (unit, factor, offset, note) or None when unit is unknown."""
    ex = exchange_rates or {}
    if field == 'condition_ph':
        return 'pH', Decimal(1), Decimal(0), ''
    if field == 'sample_size':
        return ('count:' + key if key else 'count'), Decimal(1), Decimal(0), ''
    if field == 'budget':
        cur = _CURRENCY.get(key)
        if not cur:
            return None
        if cur != 'USD' and cur in ex and _dec(ex[cur]) is not None:
            return 'USD', _dec(ex[cur]), Decimal(0), f'{cur} to USD at workorder rate {ex[cur]}'
        note = '' if cur == 'USD' else f'{cur} kept as {cur}; no exchange rate supplied, currency not converted'
        return cur, Decimal(1), Decimal(0), note
    if field == 'condition_temperature' and key in _TEMP:
        return _TEMP[key]
    if field in ('condition_concentration', 'condition_dosage'):
        if key in _CONC:
            u, f, note = _CONC[key]
            return u, f, Decimal(0), note
        if key in _MOLAR:
            return _MOLAR[key], Decimal(1), Decimal(0), 'molar unit kept; converting to mg/L needs molar mass'
        if field == 'condition_dosage':
            if key in ('%', 'wt%', 'wt-%'):
                return 'wt%', Decimal(1), Decimal(0), 'mass percent kept; converting to mg/L needs suspension density'
            if key in ('mg', 'g'):
                return key, Decimal(1), Decimal(0), 'absolute mass kept; converting to mg/L needs volume'
        return None
    if field == 'condition_time' and key in _TIME:
        u, f, note = _TIME[key]
        return u, f, Decimal(0), note
    if field == 'condition_energy':
        if key in ('w', 'watt', 'watts'):
            return 'W', Decimal(1), Decimal(0), ''
        if key == 'kw':
            return 'W', Decimal(1000), Decimal(0), 'kW to W: multiply by 1000'
        if key == 'nm':
            return 'nm', Decimal(1), Decimal(0), ''
        return None
    if key in _PCT:
        return 'percent', Decimal(1), Decimal(0), ''
    if key in _RATE:
        u, f = _RATE[key]
        return u, f, Decimal(0), ''
    if key in _CAP:
        return 'mg/g', Decimal(1), Decimal(0), ''
    if key in _CONC:
        u, f, note = _CONC[key]
        return u, f, Decimal(0), note
    if key in _TIME:
        u, f, note = _TIME[key]
        return u, f, Decimal(0), note
    return None


def normalize_value(raw_value, raw_unit, field, exchange_rates=None, raw_literal=None):
    d = _dec(raw_value)
    res = {'numeric': False, 'raw_value': str(raw_value), 'raw_unit': str(raw_unit or ''),
           'raw_literal': raw_literal if raw_literal is not None else str(raw_value),
           'factor': '1', 'offset': '0', 'note': ''}
    if d is None:
        res['note'] = 'non-numeric value; no normalization applied'
        return res
    key = _compact(raw_unit)
    mapped = _map_unit(field, key, exchange_rates)
    if not mapped:
        res['note'] = f'unit {raw_unit!r} not recognized for field {field}; raw value kept'
        res['normalized_value'] = _num(d)
        res['normalized_unit'] = str(raw_unit or '').strip()
        res['normalization_applied'] = False
        return res
    unit, factor, offset, note = mapped
    value = d * factor + offset
    res.update({'numeric': True, 'normalized_value': _num(value), 'normalized_unit': unit,
                'factor': _fstr(factor), 'offset': _fstr(offset), 'note': note,
                'value_dec': _num(value, 12)})
    lit = res['raw_literal']
    parts = [f'{lit} {raw_unit}'.strip()]
    if factor != 1:
        parts.append(f'x {_fstr(factor)}')
    if offset != 0:
        parts.append(f'+ ({_fstr(offset)})')
    parts.append(f'-> {res["normalized_value"]} {unit}')
    res['formula'] = ' '.join(parts)
    return res


NUMERIC_FIELDS = {'value', 'condition_ph', 'condition_temperature', 'condition_concentration',
                  'condition_dosage', 'condition_time', 'budget', 'sample_size'}


def normalize_cell(cell, exchange_rates=None):
    field = cell.get('canonical_field') or cell.get('field')
    if field in NUMERIC_FIELDS and isinstance(cell.get('value'), (int, float)) and not isinstance(cell.get('value'), bool):
        n = normalize_value(cell['value'], cell.get('unit', ''), field, exchange_rates, cell.get('raw_literal'))
        cell['normalization'] = n
        if n.get('numeric'):
            cell['normalized_value'] = n['normalized_value']
            cell['normalized_unit'] = n['normalized_unit']
            if n.get('note') and not n.get('normalization_applied') is False:
                cell['normalization_note'] = n['note']
    return cell


MATERIAL_ALIASES = {
    'tio2': 'tio2', 'tio₂': 'tio2', 'titanium dioxide': 'tio2', 'titanium(iv) oxide': 'tio2',
    'zno': 'zno', 'zinc oxide': 'zno',
    'g-c3n4': 'g-c3n4', 'g-c₃n₄': 'g-c3n4', 'graphitic carbon nitride': 'g-c3n4', 'c3n4': 'g-c3n4',
    'bivo4': 'bivo4', 'bi2wo6': 'bi2wo6', 'wo3': 'wo3', 'fe2o3': 'fe2o3', 'fe3o4': 'fe3o4',
    'cuo': 'cuo', 'cu2o': 'cu2o', 'sno2': 'sno2', 'cds': 'cds', 'zns': 'zns', 'mos2': 'mos2',
    'ag3po4': 'ag3po4', 'activated carbon': 'activated_carbon', 'biochar': 'biochar',
    'graphene oxide': 'graphene_oxide', 'go': 'graphene_oxide', 'rgo': 'rgo', 'cnt': 'cnt',
    'carbon nanotube': 'cnt', 'carbon nanotubes': 'cnt', 'zeolite': 'zeolite', 'uio-66': 'uio-66',
    'mil-101': 'mil-101', 'hydrogel': 'hydrogel', 'membrane': 'membrane',
    'p25': 'tio2', 'tio2 p25': 'tio2', 'titania': 'tio2', 'anatase': 'tio2', 'rutile': 'tio2',
    'carbon nitride': 'g-c3n4', 'magnetite': 'fe3o4', 'chitosan': 'chitosan', 'alginate': 'alginate',
    'mxene': 'mxene', 'zif-8': 'zif-8', 'mil-88': 'mil-88', 'mof': 'mof', 'cu': 'cu', 'fe': 'fe', 'ni': 'ni',
    'reduced graphene oxide': 'rgo', 'titanium(iv) oxide': 'tio2',
    'bismuth vanadate': 'bivo4', 'bismuth tungstate': 'bi2wo6', 'bismuth oxybromide': 'biobr',
    'bismuth oxychloride': 'biocl', 'bismuth oxyiodide': 'bioi', 'bismuth oxide': 'bi2o3', 'bismuth sulfide': 'bi2s3',
    'tungsten trioxide': 'wo3', 'tungsten disulfide': 'ws2', 'molybdenum disulfide': 'mos2',
    'manganese dioxide': 'mno2', 'cerium oxide': 'ceo2', 'ceria': 'ceo2', 'nickel oxide': 'nio',
    'cobalt oxide': 'co3o4', 'strontium titanate': 'srtio3', 'tin dioxide': 'sno2', 'tin oxide': 'sno2',
    'zinc sulfide': 'zns', 'cadmium sulfide': 'cds', 'silver bromide': 'agbr', 'silver chloride': 'agcl',
    'silver iodide': 'agi', 'silver carbonate': 'ag2co3', 'zinc indium sulfide': 'znin2s4',
    'carbon dots': 'carbon_dots', 'metal-organic framework': 'mof', 'metal organic framework': 'mof',
    'mofs': 'mof', 'nh2-mil-125': 'nh2-mil-125', 'mil-125': 'mil-125', 'mil-88a': 'mil-88', 'mil-53': 'mil-53',
    'mil-100': 'mil-100', 'zif-67': 'zif-67', 'hkust-1': 'hkust-1', 'uio-66-nh2': 'uio-66',
    'biobr': 'biobr', 'biocl': 'biocl', 'bioi': 'bioi', 'bi2o3': 'bi2o3', 'bi2s3': 'bi2s3', 'znin2s4': 'znin2s4',
    'agbr': 'agbr', 'agcl': 'agcl', 'agi': 'agi', 'ag2co3': 'ag2co3', 'ceo2': 'ceo2', 'mno2': 'mno2',
    'co3o4': 'co3o4', 'nio': 'nio', 'srtio3': 'srtio3', 'ws2': 'ws2', 'nb2o5': 'nb2o5', 'in2o3': 'in2o3',
    'v2o5': 'v2o5', 'cus': 'cus', 'cdse': 'cdse',
}


def canon_material(s):
    t = str(s or '').strip().lower()
    for a, b in (('₂', '2'), ('₃', '3'), ('₄', '4'), ('−', '-')):
        t = t.replace(a, b)
    t = re.sub(r'\s+', ' ', t)
    if t in MATERIAL_ALIASES:
        return MATERIAL_ALIASES[t]
    t2 = re.sub(r'\b(nanoparticles?|nanorods?|nanotubes?|nanosheets?|nanocomposites?|quantum\s+dots?|microspheres?|'
                r'microspheres|particles?|composite|catalyst|photocatalyst|adsorbent|material|samples?|films?)\b',
                '', t)
    t2 = re.sub(r'\s+', ' ', t2).strip(' -,')
    if t2 in MATERIAL_ALIASES:
        return MATERIAL_ALIASES[t2]
    if t2:
        tok = t2.split(' ')[0]
        if tok in MATERIAL_ALIASES:
            return MATERIAL_ALIASES[tok]
    return t2 or t


TARGET_ALIASES = {
    'methylene blue': 'mb', 'methylene-blue': 'mb', '亚甲基蓝': 'mb', 'mb': 'mb',
    'methyl orange': 'mo', '甲基橙': 'mo', 'mo': 'mo',
    'rhodamine b': 'rhb', 'rhodamine-b': 'rhb', '罗丹明b': 'rhb', 'rhb': 'rhb',
    'rhodamine 6g': 'rh6g', 'rh6g': 'rh6g', 'congo red': 'cr', '刚果红': 'cr', 'cr': 'cr',
    'malachite green': 'mg', '孔雀石绿': 'mg', 'crystal violet': 'cv', '结晶紫': 'cv',
    'acid orange 7': 'ao7', 'reactive blue 19': 'rb19', 'tetracycline': 'tc', '四环素': 'tc', 'tc': 'tc',
    'ciprofloxacin': 'cipro', 'sulfamethoxazole': 'smx', 'phenol': 'phenol', '苯酚': 'phenol',
    'bisphenol a': 'bpa', 'bpa': 'bpa', '4-chlorophenol': '4cp', 'cr(vi)': 'cr6', 'cr6': 'cr6',
    'hexavalent chromium': 'cr6', '六价铬': 'cr6', 'pb(ii)': 'pb2', 'cd(ii)': 'cd2', 'hg(ii)': 'hg2',
    'as(iii)': 'as3', 'amoxicillin': 'amox', 'ibuprofen': 'ibu', 'diclofenac': 'dic',
    'nitrate': 'nitrate', 'phosphate': 'phosphate',
    'methyl red': 'mr', '甲基红': 'mr', 'brilliant green': 'bg', '亮绿': 'bg', 'eosin y': 'eosin_y',
    'sulfadiazine': 'sdz', '磺胺嘧啶': 'sdz', 'norfloxacin': 'nor', '诺氟沙星': 'nor',
    'ofloxacin': 'ofl', '氧氟沙星': 'ofl', 'doxycycline': 'doxy', '多西环素': 'doxy',
    'lead': 'pb2', 'lead(ii)': 'pb2', '铅': 'pb2', 'copper': 'cu2', 'copper(ii)': 'cu2', '铜': 'cu2',
    'zinc': 'zn2', '锌': 'zn2', 'nickel': 'ni2', '镍': 'ni2', 'cadmium': 'cd2', '镉': 'cd2',
    'atrazine': 'atr', '阿特拉津': 'atr', 'carbamazepine': 'cbz', '卡马西平': 'cbz',
    '2,4-dichlorophenol': '24dcp', '2,4-二氯酚': '24dcp', 'tetracycline hydrochloride': 'tc',
    '盐酸四环素': 'tc', 'methylene blue dye': 'mb', 'methyl orange dye': 'mo',
}


def canon_target(s):
    t = str(s or '').strip().lower()
    t = re.sub(r'\s+', ' ', t).strip(' .,;:')
    if t in TARGET_ALIASES:
        return TARGET_ALIASES[t]
    for k in sorted(TARGET_ALIASES, key=len, reverse=True):
        if t.startswith(k + ' ') or t.endswith(' ' + k):
            return TARGET_ALIASES[k]
    return t


METRIC_TERMS = [
    ('photocatalytic degradation efficiency', 'removal_efficiency', 'degradation'),
    ('degradation efficiency', 'removal_efficiency', 'degradation'),
    ('removal efficiency', 'removal_efficiency', 'removal'),
    ('degradation rate', 'removal_efficiency', 'degradation'),
    ('removal rate', 'removal_efficiency', 'removal'),
    ('decolorization efficiency', 'removal_efficiency', 'decolorization'),
    ('discoloration efficiency', 'removal_efficiency', 'decolorization'),
    ('decolorisation efficiency', 'removal_efficiency', 'decolorization'),
    ('elimination efficiency', 'removal_efficiency', 'elimination'),
    ('removal percentage', 'removal_efficiency', 'removal'),
    ('degradation percentage', 'removal_efficiency', 'degradation'),
    ('toc removal', 'mineralization', 'toc_removal'),
    ('mineralization', 'mineralization', 'mineralization'),
    ('cod removal', 'mineralization', 'cod_removal'),
    ('pseudo-first-order rate constant', 'rate_constant', 'rate_constant'),
    ('pseudo first order rate constant', 'rate_constant', 'rate_constant'),
    ('apparent rate constant', 'rate_constant', 'rate_constant'),
    ('rate constant', 'rate_constant', 'rate_constant'),
    ('equilibrium adsorption capacity', 'adsorption_capacity', 'adsorption_capacity'),
    ('adsorption capacity', 'adsorption_capacity', 'adsorption_capacity'),
    ('conversion', 'conversion', 'conversion'), ('yield', 'yield', 'yield'),
    ('selectivity', 'selectivity', 'selectivity'), ('sensitivity', 'sensitivity', 'sensitivity'),
    ('specificity', 'specificity', 'specificity'), ('accuracy', 'accuracy', 'accuracy'),
    ('auc', 'auc', 'auc'), ('f1', 'f1', 'f1'), ('rmse', 'rmse', 'rmse'), ('mae', 'mae', 'mae'),
    ('half-life', 'half_life', 'half_life'),
    ('photocatalytic degradation rate', 'removal_efficiency', 'degradation'),
    ('photocatalytic removal efficiency', 'removal_efficiency', 'removal'),
    ('removal ratio', 'removal_efficiency', 'removal'), ('degradation ratio', 'removal_efficiency', 'degradation'),
    ('colour removal', 'removal_efficiency', 'decolorization'), ('color removal', 'removal_efficiency', 'decolorization'),
    ('total organic carbon removal', 'mineralization', 'toc_removal'),
    ('chemical oxygen demand removal', 'mineralization', 'cod_removal'),
    ('pseudo-first-order kinetic constant', 'rate_constant', 'rate_constant'),
    ('observed rate constant', 'rate_constant', 'rate_constant'),
    ('k_obs', 'rate_constant', 'rate_constant'), ('kapp', 'rate_constant', 'rate_constant'),
]


def canon_metric(term):
    t = str(term or '').lower().strip()
    t = re.sub(r'\s+', ' ', t)
    for label, fam, sub in METRIC_TERMS:
        if t == label:
            return {'metric': label, 'metric_family': fam, 'metric_term': sub}
    for label, fam, sub in METRIC_TERMS:
        if label in t:
            return {'metric': label, 'metric_family': fam, 'metric_term': sub}
    return {'metric': t, 'metric_family': t, 'metric_term': t}


DATASET_ALIASES = {
    'deionized water': 'di_water', 'di water': 'di_water', 'ultrapure water': 'di_water', 'pure water': 'di_water',
    'municipal wastewater': 'municipal_wastewater', 'real wastewater': 'municipal_wastewater',
    'real water': 'real_water', 'synthetic wastewater': 'synthetic_wastewater',
    'synthetic solution': 'synthetic_solution', 'synthetic water': 'synthetic_wastewater',
    'batch experiment': 'batch', 'batch experiments': 'batch', 'lab-scale': 'batch', 'lab scale': 'batch',
    'pilot-scale': 'pilot_scale', 'pilot scale': 'pilot_scale', 'field samples': 'field_samples',
    'soil samples': 'soil_samples', 'activated sludge': 'activated_sludge',
    'milli-q water': 'di_water', 'milliq water': 'di_water', '去离子水': 'di_water', '超纯水': 'di_water',
    '实际废水': 'municipal_wastewater', '模拟废水': 'synthetic_wastewater', '中试': 'pilot_scale',
    'lake water': 'lake_water', 'river water': 'river_water', 'tap water': 'tap_water',
    'groundwater': 'groundwater', 'seawater': 'seawater', 'secondary effluent': 'secondary_effluent',
    'wastewater effluent': 'wastewater_effluent', 'wwtp effluent': 'wastewater_effluent',
}


def canon_dataset(s):
    t = str(s or '').lower().strip()
    t = re.sub(r'\s+', ' ', t)
    m = re.search(r'\b(?:version|v)\s*(\d+(?:\.\d+)?)', t)
    version = m.group(1) if m else ''
    clean = re.sub(r'\b(?:version|v)\s*\d+(?:\.\d+)?', '', t)
    clean = re.sub(r'\s+', ' ', clean).strip(' ,;')
    family = DATASET_ALIASES.get(clean, clean)
    return {'dataset_family': family, 'dataset_version': version, 'dataset_raw': str(s or '')}


def canon_baseline(s):
    t = str(s or '').lower().strip()
    t = re.sub(r'\s+', ' ', t)
    t = re.sub(r'^(?:the|a|an)\s+', '', t)
    if 'p25' in t:
        return 'tio2_p25'
    if 'commercial tio2' in t:
        return 'tio2_p25'
    if t in ('tio2', 'tio2 control', 'pure tio2'):
        return 'tio2'
    words = t.split(' ')
    if 'zno' in words[:3]:
        return 'zno'
    if 'tio2' in words[:3]:
        return 'tio2'
    cleaned = re.sub(r'\b(reference|control|blank|catalyst|catalysts|adsorbents?|materials?|previously|reported)\b', '', t)
    cleaned = re.sub(r'\s+', ' ', cleaned).strip()
    return cleaned or t


def close_enough(a, b, abs_tol=0.0, rel_tol=0.10):
    if a is None or b is None:
        return None
    if abs(a - b) <= abs_tol + 1e-12:
        return True
    m = max(abs(a), abs(b), 1e-12)
    return abs(a - b) / m <= rel_tol


def _cond(analysis, field):
    cell = analysis['primary'].get(field)
    if not cell:
        return None
    if cell.get('normalized_value') is None:
        return None
    return {'value': cell.get('normalized_value'), 'unit': cell.get('normalized_unit'),
            'raw': cell.get('value'), 'raw_unit': cell.get('unit'),
            'para': cell.get('paragraph_id'), 'ev': cell.get('evidence_id')}


def compare_conditions(an_a, an_b, tol):
    details = {}
    for key, field in (('ph', 'condition_ph'), ('temperature', 'condition_temperature'),
                       ('concentration', 'condition_concentration'), ('dosage', 'condition_dosage'),
                       ('time', 'condition_time')):
        ta, tb = _cond(an_a, field), _cond(an_b, field)
        if ta is None or tb is None:
            details[key] = {'status': 'unreported', 'a': ta, 'b': tb}
        elif ta['unit'] != tb['unit']:
            details[key] = {'status': 'divergent', 'a': ta, 'b': tb, 'note': f'unit mismatch {ta["unit"]} vs {tb["unit"]}'}
        else:
            if key == 'temperature':
                ok = close_enough(ta['value'], tb['value'], abs_tol=tol.get('temperature', 2.0), rel_tol=0.0)
                note = '' if ok else f'differs beyond {tol.get("temperature", 2.0)} degC tolerance'
            elif key == 'ph':
                ok = close_enough(ta['value'], tb['value'], abs_tol=tol.get('ph', 0.3), rel_tol=0.0)
                note = '' if ok else f'differs beyond {tol.get("ph", 0.3)} pH tolerance'
            else:
                rel = tol.get('relative', 0.10)
                ok = close_enough(ta['value'], tb['value'], abs_tol=0.0, rel_tol=rel)
                note = '' if ok else f'differs beyond {int(rel * 100)}% relative tolerance'
            details[key] = {'status': 'aligned' if ok else 'divergent', 'a': ta, 'b': tb, 'note': note}
    ea = an_a['primary'].get('condition_energy')
    eb = an_b['primary'].get('condition_energy')
    if ea is None and eb is None:
        details['energy'] = {'status': 'unreported', 'a': None, 'b': None}
    elif ea is None or eb is None:
        details['energy'] = {'status': 'unreported', 'a': ea.get('energy') if ea else None,
                             'b': eb.get('energy') if eb else None}
    else:
        sa, sb = ea.get('energy') or {}, eb.get('energy') or {}
        if not sa or not sb:
            details['energy'] = {'status': 'aligned' if (ea.get('value') == eb.get('value')) else 'conditional',
                                 'a': sa or ea.get('value'), 'b': sb or eb.get('value')}
        else:
            lamp_ok = sa.get('lamp') == sb.get('lamp')
            pw_ok = close_enough(sa.get('power_w'), sb.get('power_w'), rel_tol=0.10) if (sa.get('power_w') is not None and sb.get('power_w') is not None) else None
            ca, cb = sa.get('cutoff_nm'), sb.get('cutoff_nm')
            if ca is not None and cb is not None:
                cut = 'aligned' if ca == cb else 'divergent'
            elif ca is None and cb is None:
                cut = 'aligned'
            else:
                cut = 'conditional'
            if not lamp_ok or pw_ok is False or cut == 'divergent':
                st, note = 'divergent', 'light source differs'
            elif cut == 'conditional' or pw_ok is None:
                st, note = 'conditional', 'cutoff wavelength or power reported by one side only'
            else:
                st, note = 'aligned', ''
            details['energy'] = {'status': st, 'a': sa, 'b': sb, 'note': note}
    statuses = [d['status'] for d in details.values()]
    if 'divergent' in statuses:
        st = 'divergent'
    elif 'conditional' in statuses:
        st = 'conditional'
    elif 'aligned' in statuses:
        st = 'aligned'
    else:
        st = 'unreported'
    critical = ('ph', 'concentration', 'dosage', 'time')
    critical_div = [k for k in critical if details[k]['status'] in ('divergent', 'conditional')]
    return {'status': st, 'details': details, 'critical_divergent': critical_div}


def same_study(an_a, an_b):
    ka = str(an_a['canon'].get('study_key') or '').strip().lower()
    kb = str(an_b['canon'].get('study_key') or '').strip().lower()
    return bool(ka) and ka == kb and an_a['doc_id'] != an_b['doc_id']
