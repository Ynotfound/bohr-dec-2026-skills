"""Canonical flat-line icon library: one geometry per semantic category."""
import hashlib
import json

ICONS = {}


def _icon(key, aliases, prims):
    ICONS[key] = {'aliases': aliases, 'prims': prims}


_icon('droplet', ['droplet', 'drop', 'liquid', 'solution', 'water', 'solvent', 'reagent', 'buffer', 'electrolyte', 'ink', '液滴', '溶液', '液体', '水滴', '前驱体', '前驱体溶液', '墨水', '溶剂', '试剂', '缓冲液', '电解液'], [
    ('poly', [(0, -42), (14, -16), (26, 2), (26, 18), (16, 32), (0, 38), (-16, 32), (-26, 18), (-26, 2), (-14, -16)], True, 't'),
    ('line', -8, 8, -8, 22, 's'),
])
_icon('electrode', ['electrode', 'probe', 'anode', 'cathode', 'current collector', '电极', '探针', '导电', '金电极', '对电极', '工作电极', '参比电极', '阳极', '阴极', '正极', '负极', '集流体', '导电玻璃'], [
    ('rect', -26, 4, 52, 14, 4, 't'),
    ('line', 0, 4, 0, -32, 's'),
    ('circle', 0, -36, 6, 'f'),
])
_icon('battery', ['battery', 'cell', 'power', 'accumulator', '电池', '电芯', '储能', '电源', '蓄电池', '锂电池', '锂离子电池', '电池组'], [
    ('rect', -22, -30, 44, 58, 8, 't'),
    ('rect', -9, -40, 18, 10, 3, 't'),
    ('rect', -12, -4, 24, 24, 3, 'f'),
])
_icon('molecule', ['molecule', 'molecular', 'compound', 'chemical', 'polymer', 'ligand', 'dna', '分子', '分子结构', '化合物', '配体', '化学', '化学式', '聚合物', '高分子', '球棍模型', '分子模型'], [
    ('line', -20, -10, 18, -16, 's'),
    ('line', 18, -16, 4, 18, 's'),
    ('line', 4, 18, -20, -10, 's'),
    ('circle', -22, -12, 10, 't'),
    ('circle', 20, -18, 8, 't'),
    ('circle', 4, 22, 9, 't'),
])
_icon('crystal', ['crystal', 'lattice', 'film', 'thin film', 'crystalline', 'grain', 'single crystal', 'layered', 'absorber', 'structure', '薄膜', '晶体', '晶格', '晶膜', '钙钛矿薄膜', '钙钛矿', 'perovskite', '结晶', '晶粒', '晶界', '单晶', '多晶', '层状', '吸收层', '二维材料'], [
    ('poly', [(0, -38), (32, 0), (0, 38), (-32, 0)], True, 't'),
    ('line', -16, -19, 16, 19, 's'),
    ('line', 16, -19, -16, 19, 's'),
    ('circle', 0, 0, 6, 'f'),
])
_icon('catalyst', ['catalyst', 'particle', 'nanoparticle', 'powder', 'catalysis', 'catalytic', '催化剂', '颗粒', '纳米颗粒', '粉末', '载体', '催化', '催化层', '催化剂层', '纳米催化', '活性位点'], [
    ('circle', 0, 0, 14, 't'),
    ('circle', -24, 12, 8, 't'),
    ('circle', 20, -18, 9, 't'),
    ('circle', 24, 18, 7, 't'),
    ('circle', 2, -28, 6, 't'),
])
_icon('reactor', ['reactor', 'chamber', 'vessel', 'furnace', 'autoclave', 'glovebox', 'glove box', 'tube furnace', '反应器', '反应腔', '腔体', '反应釜', '炉体', '高压釜', '手套箱', '管式炉', '反应炉', '反应室', '腔室'], [
    ('rect', -28, -30, 56, 62, 10, 't'),
    ('line', -40, -12, -28, -12, 's'),
    ('line', 28, -12, 40, -12, 's'),
    ('circle', 0, 2, 10, 's'),
    ('line', 0, -18, 0, 2, 's'),
])
_icon('membrane', ['membrane', 'separator', 'filter', 'barrier', 'exchange membrane', 'nafion', 'pem', '膜', '隔膜', '薄膜分离', '过滤', '阻挡层', '分离膜', '离子交换膜', '质子交换膜', '多孔膜', '滤膜'], [
    ('rect', -24, -32, 10, 64, 3, 't'),
    ('rect', -5, -32, 10, 64, 3, 'f'),
    ('rect', 14, -32, 10, 64, 3, 't'),
    ('line', -34, 0, -24, 0, 's'),
    ('line', 24, 0, 34, 0, 's'),
])
_icon('pump', ['pump', 'compressor', 'fan', 'vacuum pump', 'peristaltic pump', 'syringe pump', '泵', '气泵', '水泵', '压缩机', '风机', '真空泵', '蠕动泵', '循环泵', '输液泵', '注射泵', '增压泵', '流体泵'], [
    ('circle', 0, 2, 22, 't'),
    ('poly', [(0, 2), (18, -8), (18, 12)], True, 'f'),
    ('line', -42, 2, -22, 2, 's'),
    ('line', 22, 2, 42, 2, 's'),
])
_icon('valve', ['valve', 'switch', 'gate', 'solenoid valve', 'check valve', '阀门', '阀', '开关', '闸门', '电磁阀', '球阀', '针阀', '单向阀', '换向阀', '三通阀'], [
    ('poly', [(-32, -18), (-32, 18), (0, 0)], True, 't'),
    ('poly', [(32, -18), (32, 18), (0, 0)], True, 't'),
    ('line', 0, -32, 0, -8, 's'),
])
_icon('laser', ['laser', 'light', 'beam', 'light source', 'led', 'uv', 'ultraviolet', 'lamp', 'illumination', '激光', '光源', '光束', '光照', '照射', '紫外', '紫外光', '紫外灯', '发光二极管', '氙灯', '氘灯', '照明'], [
    ('rect', -38, -12, 16, 24, 4, 't'),
    ('poly', [(12, -24), (38, -34), (38, 34), (12, 24)], True, 't'),
    ('line', -22, 0, 10, 0, 's'),
])
_icon('detector', ['detector', 'sensor', 'monitor', 'detection', 'ccd', 'cmos', 'photodetector', 'photodiode', '探测器', '传感器', '检测器', '监测', '检测', '光电探测器', '光电二极管', '读出'], [
    ('rect', -28, -20, 56, 40, 8, 't'),
    ('circle', 0, 0, 12, 's'),
    ('circle', 0, 0, 4, 'f'),
    ('line', 28, -8, 38, -8, 's'),
    ('line', 28, 8, 38, 8, 's'),
])
_icon('computer', ['computer', 'gpu', 'cpu', 'chip', 'model', 'ai', 'computing', 'inference', 'workstation', 'hpc', 'simulation', 'dft', '计算机', '芯片', '模型', '计算', '算法', '人工智能', '服务器', '工作站', '计算节点', '模拟', '仿真', '计算化学', '机器学习', '深度学习', '神经网络'], [
    ('rect', -14, -14, 28, 28, 4, 't'),
    ('rect', -6, -6, 12, 12, 2, 'f'),
    ('line', -4, -22, -4, -14, 's'),
    ('line', 4, -22, 4, -14, 's'),
    ('line', -4, 14, -4, 22, 's'),
    ('line', 4, 14, 4, 22, 's'),
    ('line', -22, -4, -14, -4, 's'),
    ('line', -22, 4, -14, 4, 's'),
    ('line', 14, -4, 22, -4, 's'),
    ('line', 14, 4, 22, 4, 's'),
])
_icon('database', ['database', 'data', 'dataset', 'storage', 'archive', 'data table', 'library', '数据库', '数据', '数据集', '存储', '档案', '数据表', '数据文件', '素材库', '知识库'], [
    ('poly', [(-26, -26), (0, -38), (26, -26), (26, 26), (0, 38), (-26, 26)], True, 't'),
    ('poly', [(-26, -8), (0, 4), (26, -8)], False, 's'),
    ('poly', [(-26, 8), (0, 20), (26, 8)], False, 's'),
])
_icon('vial', ['vial', 'tube', 'sample', 'bottle', 'container', 'centrifuge tube', 'sample vial', 'sample tube', 'cuvette', '试管', '样品', '取样', '瓶', '容器', '离心管', '样品瓶', '试剂瓶', '样品管', '西林瓶', '安瓿瓶', '比色皿'], [
    ('rect', -13, -26, 26, 58, 10, 't'),
    ('rect', -7, -40, 14, 14, 3, 't'),
    ('rect', -9, 6, 18, 20, 6, 'f'),
])
_icon('microscope', ['microscope', 'characterization', 'imaging', 'xrd', 'sem', 'tem', 'spectroscopy', 'afm', 'raman', 'ftir', 'xps', '显微镜', '表征', '成像', '测试', '光谱', '衍射', '电镜', '电子显微镜', '光学显微镜', '拉曼', '红外光谱', '原子力显微镜', '形貌'], [
    ('line', -28, 34, 28, 34, 's'),
    ('poly', [(-16, 34), (-16, 10), (0, -4)], False, 's'),
    ('rect', -6, -38, 14, 30, 4, 't'),
    ('circle', 10, 0, 8, 't'),
    ('line', -14, 14, 20, 14, 's'),
])
_icon('heat', ['heat', 'heating', 'temperature', 'thermal', 'annealing', 'anneal', 'oven', 'hotplate', 'hot plate', 'baking', 'sintering', 'calcination', '加热', '退火', '温度', '热处理', '高温', '热', '烘箱', '干燥箱', '马弗炉', '热台', '烘烤', '烧结', '煅烧', '升温', '温控', '热压'], [
    ('poly', [(0, -38), (15, -12), (22, 8), (12, 28), (-10, 30), (-22, 12), (-16, -8), (-6, 2), (0, -14)], True, 't'),
    ('circle', 0, 16, 8, 'f'),
])
_icon('magnet', ['magnet', 'magnetic', 'magnets', '磁体', '磁场', '磁控', '磁性', '磁铁', '磁性材料'], [
    ('poly', [(-30, -30), (-30, 4), (-18, 20), (0, 24), (18, 20), (30, 4), (30, -30), (12, -30), (12, 2), (6, 8), (-6, 8), (-12, 2), (-12, -30)], True, 't'),
    ('rect', -30, -34, 18, 8, 1, 'f'),
    ('rect', 12, -34, 18, 8, 1, 'f'),
])
_icon('charge', ['charge', 'electron', 'ion', 'carrier', 'hole', 'electron-ion', 'cation', 'anion', '电子', '离子', '电荷', '载流子', '空穴', '质子', '阳离子', '阴离子', '正电荷', '负电荷', '带电粒子', '电子传输', '离子传输'], [
    ('circle', 0, 0, 26, 't'),
    ('line', -11, 0, 11, 0, 's'),
    ('line', 0, -11, 0, 11, 's'),
])
_icon('wave', ['wave', 'photon', 'signal', 'pulse', 'radiation', 'electromagnetic', 'microwave', 'thz', 'ultrasound', 'vibration', 'waveform', '光子', '光波', '波动', '信号', '脉冲', '辐射', '电磁波', '微波', '太赫兹', '声波', '超声', '振动', '波长', '波形'], [
    ('poly', [(-38, 2), (-26, -16), (-14, 16), (-2, -16), (10, 16), (22, -16), (34, 16), (40, 2)], False, 's'),
    ('circle', 40, 2, 3, 'f'),
])
_icon('process', ['process', 'workflow', 'step', 'stage', 'procedure', 'operation', '流程', '步骤', '工艺', '工序', '流程节点', '环节', '工艺流程', '工艺步骤', '单元操作'], [
    ('rect', -38, -26, 22, 22, 5, 't'),
    ('rect', 8, -26, 22, 22, 5, 't'),
    ('rect', -15, 6, 30, 24, 5, 't'),
    ('line', -16, -15, 8, -15, 's'),
    ('line', -19, 5, -19, -4, 's'),
    ('line', -19, -4, 19, -4, 's'),
    ('line', 19, -4, 19, 5, 's'),
    ('line', 0, -4, 0, 6, 's'),
])
_icon('document', ['document', 'report', 'record', 'log', 'note', 'paper', 'protocol', 'manual', 'notebook', '文档', '记录', '报告', '日志', '论文', '清单', '说明书', '手册', '协议', '方案', '计划', '实验记录', '记录本', '表单'], [
    ('rect', -24, -34, 48, 68, 6, 't'),
    ('line', -12, -16, 12, -16, 's'),
    ('line', -12, 0, 12, 0, 's'),
    ('line', -12, 16, 6, 16, 's'),
])
_icon('coating', ['coating', 'spin', 'spin-coating', 'deposition', 'printer', 'printing', 'sputtering', 'sputter', 'evaporation', 'blade coating', 'slot-die', 'slot die', 'cvd', 'pvd', 'ald', '旋涂', '涂覆', '成膜', '沉积', '打印', '喷墨', '印刷', '镀膜', '溅射', '磁控溅射', '蒸镀', '蒸发镀膜', '刮涂', '涂布', '喷涂', '旋涂仪'], [
    ('circle', 0, 0, 30, 't'),
    ('line', -36, 0, 36, 0, 's'),
    ('line', 0, -36, 0, 36, 's'),
    ('circle', 0, 0, 8, 'f'),
])
_icon('beaker', ['beaker', 'flask', 'round bottom flask', '烧杯', '烧瓶', '锥形瓶', '量瓶', '反应瓶', '三口烧瓶', '反应烧瓶', '圆底烧瓶', '三口瓶', '容量瓶'], [
    ('poly', [(-26, -34), (26, -34), (20, 34), (0, 38), (-20, 34)], True, 't'),
    ('line', -26, -20, 26, -20, 's'),
    ('poly', [(-19, 8), (19, 8), (16, 30), (0, 34), (-16, 30)], True, 'f'),
])
_icon('cell', ['cell-culture', 'cellculture', 'biology', 'biological', 'bacteria', 'stem cell', 'viability', '细胞', '细胞培养', '生物', '细胞系', '细菌', '菌落', '培养细胞', '干细胞', '活细胞', '细胞实验', '细胞活力'], [
    ('circle', 0, 0, 34, 't'),
    ('circle', 2, 2, 12, 'f'),
    ('circle', -18, 12, 5, 's'),
    ('circle', 16, -16, 4, 's'),
])
_icon('wafer', ['wafer', 'substrate', 'silicon', 'semiconductor', 'silicon wafer', 'glass substrate', '晶圆', '衬底', '硅片', '基底', '芯片基底', '半导体', '硅衬底', '硅基底', '硅晶圆', '玻璃衬底', '玻璃基底'], [
    ('circle', 0, 0, 34, 't'),
    ('line', -34, 10, 34, 10, 's'),
    ('line', -16, -20, 16, -20, 's'),
    ('line', -12, -6, -12, 10, 's'),
    ('line', 0, -6, 0, 10, 's'),
    ('line', 12, -6, 12, 10, 's'),
])
_icon('gear', ['gear', 'equipment', 'apparatus', 'system', 'device', 'machine', 'hardware', '模块', '设备', '装置', '系统', '仪器', '机械', '硬件'], [
    ('circle', 0, 0, 22, 't'),
    ('circle', 0, 0, 8, 'f'),
    ('rect', -5, -38, 10, 14, 2, 'f'),
    ('rect', -5, 24, 10, 14, 2, 'f'),
    ('rect', -38, -5, 14, 10, 2, 'f'),
    ('rect', 24, -5, 14, 10, 2, 'f'),
])
_icon('user', ['user', 'person', 'people', 'researcher', 'patient', 'student', 'author', 'volunteer', 'clinician', '用户', '研究者', '人员', '受试者', '学生', '作者', '团队', '人物', '志愿者', '患者', '医生', '临床'], [
    ('circle', 0, -18, 14, 't'),
    ('poly', [(-26, 34), (-22, 12), (-8, 2), (8, 2), (22, 12), (26, 34)], True, 't'),
])
_icon('cloud', ['cloud', 'network', 'internet', 'online', 'cloud computing', 'remote', 'edge computing', '云', '云平台', '网络', '互联网', '在线服务', '云端', '云计算', '远程', '边缘计算'], [
    ('poly', [(-34, 14), (-38, 0), (-28, -12), (-14, -14), (-4, -26), (14, -28), (28, -16), (34, -2), (30, 12), (18, 18), (-20, 18)], True, 't'),
    ('line', -14, 4, 14, 4, 's'),
])
_icon('chart', ['chart', 'graph', 'plot', 'histogram', 'diagram', 'barchart', 'curve', 'line chart', 'bar chart', 'scatter plot', 'distribution', 'visualization', '统计图', '图表', '曲线图', '柱状图', '折线图', '散点图', '谱图', '图谱', '数据图', '曲线', '折线', '柱状', '散点', '趋势', '分布', '可视化', '统计'], [
    ('line', -34, -30, -34, 32, 's'),
    ('line', -34, 34, 34, 34, 's'),
    ('rect', -24, 16, 10, 18, 2, 'f'),
    ('rect', -8, 6, 10, 28, 2, 'f'),
    ('rect', 8, 22, 10, 12, 2, 'f'),
    ('rect', 22, -4, 10, 38, 2, 't'),
])
_icon('plate', ['plate', 'wellplate', 'microplate', 'well plate', 'dish', 'petri', '孔板', '培养板', '培养皿', '微孔板', '96孔板', '酶标板', '多孔板', '培养孔板', '6孔板', '12孔板', '24孔板', '384孔板'], [
    ('rect', -34, -26, 68, 52, 8, 't'),
    ('circle', -18, -10, 5, 's'),
    ('circle', 0, -10, 5, 's'),
    ('circle', 18, -10, 5, 's'),
    ('circle', -18, 10, 5, 's'),
    ('circle', 0, 10, 5, 's'),
    ('circle', 18, 10, 5, 's'),
])
_icon('generic', ['generic', 'object', 'item', 'other', '未知', '其他', '对象', '默认', '通用'], [
    ('rect', -26, -26, 52, 52, 12, 't'),
    ('circle', -11, -11, 6, 'f'),
    ('circle', 11, 11, 6, 'f'),
    ('line', -11, -11, 11, 11, 's'),
])
def _norm(s):
    return ''.join(ch for ch in str(s).lower() if ch.isalnum())


def _is_ascii(s):
    return all(ord(c) < 128 for c in s)


def _words(text):
    return [w for w in ''.join(ch if ch.isalnum() else ' ' for ch in str(text).lower()).split() if w]


EXACT = {}
for _k, _spec in ICONS.items():
    for _name in [_k] + list(_spec['aliases']):
        _n = _norm(_name)
        if _n and _n not in EXACT:
            EXACT[_n] = _k

ICON_KEYS = list(ICONS.keys())


def match_icon(text):
    if text is None:
        return 'generic'
    raw = str(text)
    n = _norm(raw)
    if not n:
        return 'generic'
    if n in EXACT:
        return EXACT[n]
    words = set(_words(raw))
    best = None
    best_len = 0
    for key, spec in ICONS.items():
        for name in [key] + list(spec['aliases']):
            a = _norm(name)
            if len(a) < 2:
                continue
            if _is_ascii(a) and len(a) <= 4:
                hit = a in words
            else:
                hit = (a in n) or (n in a and len(n) >= 2)
            if hit and len(a) > best_len:
                best_len = len(a)
                best = key
    return best or 'generic'


def get_icon(icon_key):
    return ICONS.get(icon_key) or ICONS['generic']


def resolve_icon_key(icon_key):
    return icon_key if icon_key in ICONS else 'generic'


def icon_fingerprint(icon_key, variant=''):
    key = resolve_icon_key(icon_key)
    payload = key + '|' + str(variant) + '|' + json.dumps(ICONS[key]['prims'], ensure_ascii=False, separators=(',', ':'))
    return hashlib.sha256(payload.encode('utf8')).hexdigest()[:12]


def icon_extent(icon_key):
    xs = []
    ys = []
    for prim in get_icon(icon_key)['prims']:
        kind = prim[0]
        if kind == 'rect':
            _, x, y, w, h, r, m = prim
            xs += [x, x + w]
            ys += [y, y + h]
        elif kind == 'circle':
            _, cx, cy, r, m = prim
            xs += [cx - r, cx + r]
            ys += [cy - r, cy + r]
        elif kind == 'line':
            _, x1, y1, x2, y2, m = prim
            xs += [x1, x2]
            ys += [y1, y2]
        elif kind == 'poly':
            _, pts, closed, m = prim
            for px, py in pts:
                xs.append(px)
                ys.append(py)
    return min(xs), min(ys), max(xs), max(ys)
