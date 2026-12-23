"""Tests for the experiment-anomalies skill: offline, stdlib only, deterministic.

All synthetic data used here is fictional and only exercises the pipeline.
"""
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.dont_write_bytecode = True

REPO = Path(__file__).resolve().parent.parent
SKILL = REPO / 'skills' / 'experiment-anomalies'
SCRIPTS = SKILL / 'scripts'
sys.path.insert(0, str(SCRIPTS))

import tables as T  # noqa: E402
import engine as E  # noqa: E402
import anomaly_audit as A  # noqa: E402

NL = chr(10)
BSL = chr(92)
Q = chr(34)
RX_BSL = re.escape(BSL)


def run_cli(*args):
    cmd = [sys.executable, '-B', str(SCRIPTS / 'anomaly_audit.py')] + [str(a) for a in args]
    return subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace')


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def csv_text(header, rows):
    return header + NL + NL.join(','.join('' if c is None else str(c) for c in r) for r in rows) + NL


def wobble(i, j=0):
    """Smooth bounded deterministic pseudo-noise (fictional, for tests only)."""
    return 0.5 * math.sin(1.7 * i + 0.9 * j) + 0.25 * math.sin(2.9 * i + 0.4 * j)


def xlsx_bytes(header, rows, sheet='SheetOne'):
    """Build a minimal XLSX (inline strings + numbers) with the standard library only."""

    def col(idx):
        s = ''
        idx += 1
        while idx:
            idx, rem = divmod(idx - 1, 26)
            s = chr(65 + rem) + s
        return s

    def cell(ref, val):
        if isinstance(val, str):
            return '<c r=%s%s%s t=%sinlineStr%s><is><t>%s</t></is></c>' % (Q, ref, Q, Q, Q, val)
        return '<c r=%s%s%s><v>%s</v></c>' % (Q, ref, Q, val)

    sheet_rows = []
    for rnum, row in enumerate([header] + list(rows), 1):
        cells = ''.join(cell('%s%d' % (col(j), rnum), v) for j, v in enumerate(row))
        sheet_rows.append('<row r=%s%d%s>%s</row>' % (Q, rnum, Q, cells))
    ns_main = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
    ns_rel = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
    sheet_xml = '<worksheet xmlns=%s%s%s><sheetData>%s</sheetData></worksheet>' % (Q, ns_main, Q, ''.join(sheet_rows))
    wb_xml = ('<workbook xmlns=%s%s%s xmlns:r=%s%s%s><sheets><sheet name=%s%s%s sheetId=%s1%s r:id=%srId1%s/>'
              '</sheets></workbook>') % (Q, ns_main, Q, Q, ns_rel, Q, Q, sheet, Q, Q, Q, Q, Q)
    rels_xml = ('<Relationships xmlns=%shttp://schemas.openxmlformats.org/package/2006/relationships%s>'
                '<Relationship Id=%srId1%s Type=%s%s/worksheet%s Target=%sworksheets/sheet1.xml%s/></Relationships>') % (Q, Q, Q, Q, Q, ns_rel, Q, Q, Q)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('xl/workbook.xml', wb_xml)
        z.writestr('xl/_rels/workbook.xml.rels', rels_xml)
        z.writestr('xl/worksheets/sheet1.xml', sheet_xml)
    return buf.getvalue()


class SkillTestBase(unittest.TestCase):
    def make_tmp(self):
        base = os.environ.get('PUBLIC_TMP') or tempfile.gettempdir()
        os.makedirs(base, exist_ok=True)
        d = tempfile.mkdtemp(prefix='ea_test_', dir=base)
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        return Path(d)

    def write(self, directory, files):
        d = Path(directory)
        for name, content in files.items():
            p = d / name
            p.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(content, bytes):
                p.write_bytes(content)
            else:
                p.write_text(content, encoding='utf-8', newline=NL)
        return d

    def make_case(self, files, case_extra=None):
        d = self.make_tmp()
        self.write(d, files)
        case = {'case_id': 'unit-test-case', 'inputs': sorted(files.keys())}
        if case_extra:
            case.update(case_extra)
        cp = d / 'case.json'
        cp.write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding='utf-8')
        return d, cp

    def run_ok(self, case_path, outdir):
        res = run_cli('run', case_path, outdir)
        self.assertEqual(res.returncode, 0, msg=(res.stdout + res.stderr)[-600:])
        outdir = Path(outdir)
        self.assertTrue((outdir / 'result.json').is_file())
        self.assertTrue((outdir / 'report.md').is_file())
        return read_json(outdir / 'result.json')


class SkillContractTests(SkillTestBase):
    def test_layout_limits_and_hygiene(self):
        files = sorted(p for p in SKILL.rglob('*') if p.is_file())
        rels = [p.relative_to(SKILL).as_posix() for p in files]
        self.assertLessEqual(len(files), 50)
        self.assertLessEqual(sum(p.stat().st_size for p in files), 2 * 1024 * 1024)
        banned_suffix = {'.jsonl', '.zip', '.png', '.pdf', '.docx', '.pptx', '.xlsx', '.pyc', '.pyo'}
        banned_patterns = ['[A-Za-z]:' + RX_BSL, '/m' + 'nt/', 'paid' + '-web', '/ho' + 'me/', '/us' + 'ers/', '.local' + '/share/',
                           '@hot' + 'mail', '@out' + 'look', 'TOKEN' + '=', 'PASSWORD' + '=', 'github' + '_pat_', 'gh' + 'p_',
                           'PRIVATE' + ' KEY', RX_BSL + 'Users' + RX_BSL, RX_BSL + 'document' + RX_BSL]
        for p in files:
            rel = p.relative_to(SKILL).as_posix()
            self.assertNotIn('__pycache__', rel)
            self.assertLessEqual(p.stat().st_size, 500 * 1024, msg=rel)
            self.assertNotIn(p.suffix.lower(), banned_suffix, msg=rel)
            text = p.read_bytes().decode('utf-8')
            for pat in banned_patterns:
                self.assertIsNone(re.search(pat, text), msg='%s matches %r' % (rel, pat))
        for must in ['SKILL.md', 'SUBMISSION.md', 'GITHUB_URL.txt', 'LICENSE.txt', 'agents/openai.yaml',
                     'references/rules.md', 'references/cause_rules.md', 'references/output_contract.md',
                     'scripts/tables.py', 'scripts/engine.py', 'scripts/anomaly_audit.py',
                     'assets/README.md', 'assets/sample_case.json', 'assets/sample_readings.csv', 'assets/sample_curves.json']:
            self.assertIn(must, rels)

    def test_skill_md_submission_and_metadata_docs(self):
        md = (SKILL / 'SKILL.md').read_text(encoding='utf-8')
        self.assertTrue(md.startswith('---' + NL))
        fm = md.split('---' + NL, 2)[1]
        self.assertIn('name: experiment-anomalies', fm)
        self.assertIn('description:', fm)
        self.assertTrue(any(0x4e00 <= ord(ch) <= 0x9fff for ch in fm))
        low = md.lower()
        for kw in ['结果趋势', '异常点', '可能原因', '复核步骤', '后续实验建议', '实验方案', '依据与风险', '确认项']:
            self.assertIn(kw, md)
        for kw in ['anomal', 'outlier', 'review', 'experiment']:
            self.assertIn(kw, low)
        sub = (SKILL / 'SUBMISSION.md').read_text(encoding='utf-8')
        for h in ['## 好任务', '## 好作品', '## 好效果']:
            self.assertIn(h, sub)
        self.assertIn('自造样例，不代表官方评分', sub)
        gh = (SKILL / 'GITHUB_URL.txt').read_text(encoding='utf-8').splitlines()
        self.assertEqual(gh[0], 'https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/experiment-anomalies')
        self.assertEqual(gh[1], 'SKILL.md')
        lic = (SKILL / 'LICENSE.txt').read_text(encoding='utf-8')
        self.assertIn('MIT License', lic)
        self.assertIn('Copyright (c) 2026 Ynotfound', lic)
        yml = (SKILL / 'agents/openai.yaml').read_text(encoding='utf-8')
        for key in ['name: experiment-anomalies', 'display_name:', 'short_description:', 'default_prompt:']:
            self.assertIn(key, yml)

    def test_inspect_roles_and_xlsx_reader(self):
        d = self.make_tmp()
        csv = d / 'r.csv'
        csv.write_text(csv_text('time_s,sample,channel,strain_ue,flag', [
            [0, 'S1', 'CH1', 1.5, 'ok'], [1, 'S1', 'CH1', 2.5, 'ok'], [2, 'S1', 'CH1', 'NA', 'check'],
            [3, 'S1', 'CH1', -999, 'ok'], [4, 'S1', 'CH1', 5.5, 'ok']]), encoding='utf-8')
        res = run_cli('inspect', csv)
        self.assertEqual(res.returncode, 0, msg=res.stderr[-300:])
        info = json.loads(res.stdout)[0]
        self.assertEqual(info['roles']['time'], 'time_s')
        self.assertEqual(info['roles']['sample'], 'sample')
        self.assertEqual(info['roles']['channel'], 'channel')
        self.assertEqual(info['roles']['flag'], 'flag')
        self.assertEqual([m['column'] for m in info['metrics']], ['strain_ue'])
        prof = info['profiles']['strain_ue']
        self.assertEqual(prof['missing'], 1)
        self.assertEqual(prof['sentinel'], 1)
        self.assertEqual(prof['numeric'], 4)
        xp = d / 'book.xlsx'
        xp.write_bytes(xlsx_bytes(['time_s', 'sample', 'strain_ue'],
                                  [[0, 'S1', 10.0], [1, 'S1', 11.0], [2, 'S1', 12.0], [3, 'S1', 13.0]]))
        res2 = run_cli('inspect', xp)
        self.assertEqual(res2.returncode, 0, msg=res2.stderr[-300:])
        xinfo = json.loads(res2.stdout)[0]
        self.assertEqual(xinfo['format'], 'xlsx')
        self.assertEqual(xinfo['sheet'], 'SheetOne')
        self.assertEqual(xinfo['n_rows'], 4)
        self.assertEqual(xinfo['columns'], ['time_s', 'sample', 'strain_ue'])
        self.assertEqual(xinfo['roles']['time'], 'time_s')
        self.assertEqual(xinfo['metrics'][0]['column'], 'strain_ue')
        self.assertAlmostEqual(xinfo['profiles']['strain_ue']['numeric'], 4.0)

    def test_unit_normalization_and_number_parsing(self):
        u = T.normalize_unit('uE')
        self.assertEqual((u['quantity'], u['canonical'], u['factor']), ('strain', 'microstrain', 1.0))
        u = T.normalize_unit('m' + chr(0x3b5))
        self.assertEqual((u['quantity'], u['factor']), ('strain', 1000.0))
        u = T.normalize_unit('%')
        self.assertEqual((u['quantity'], u['canonical'], u['factor']), ('strain', 'percent', 10000.0))
        u = T.normalize_unit('K')
        self.assertEqual((u['quantity'], u['canonical'], u['offset']), ('temperature', 'degC', -273.15))
        u = T.normalize_unit('mV')
        self.assertEqual((u['quantity'], u['canonical'], u['factor']), ('voltage', 'V', 0.001))
        self.assertIsNone(T.normalize_unit('furlong'))
        self.assertEqual(T.parse_number(' -1.5e3 '), (-1500.0, None))
        self.assertEqual(T.parse_number('12.5 mV'), (12.5, 'mV'))
        self.assertEqual(T.parse_number(''), (None, None))
        self.assertEqual(T.parse_number('-999'), (-999.0, None))
        base, info = T.split_header('strain (uE)')
        self.assertEqual(base, 'strain')
        self.assertEqual(info['canonical'], 'microstrain')
        base, info = T.split_header('load_kN')
        self.assertEqual(info['quantity'], 'force')
        self.assertEqual(T.split_header('plain'), ('plain', None))
        rows = [{'a': '1.5'}, {'a': ''}, {'a': '-999'}, {'a': 'bad'}, {'a': '2.5 mV'}]
        p = T.column_profile(rows, 'a')
        self.assertEqual((p['numeric'], p['missing'], p['sentinel'], p['nonnumeric']), (3, 1, 1, 1))
        self.assertEqual(p['unit_counts'], {'mV': 1})
        self.assertEqual(p['nonnumeric_samples'], ['bad'])

    def _cluster_case(self, spikes, samples=('S1', 'S2', 'S3', 'S4'), batches=None, n_t=16):
        batches = batches or {'S1': 'B1', 'S2': 'B1', 'S3': 'B2', 'S4': 'B2'}
        rows = []
        for si, s in enumerate(samples):
            for ci, ch in enumerate(('CH1', 'CH2')):
                for t in range(n_t):
                    y = 20.0 * t + 100.0 + 5.0 * si + wobble(t, si * 3 + ci)
                    sp = spikes.get((s, ch))
                    if sp and sp[0] == t:
                        y += sp[1]
                    rows.append([t, s, batches[s], ch, round(y, 4)])
        return self.make_case({'curves.csv': csv_text('time_s,sample,batch,channel,strain_ue', rows)})

    def test_trend_linear_up_and_down(self):
        rows = [[t, 'S1', 'B1', 'CH1', 20 * t + 100] for t in range(12)]
        rows += [[t, 'S2', 'B1', 'CH2', round(-5 * t + 80 + wobble(t), 4)] for t in range(12)]
        d, cp = self.make_case({'curves.csv': csv_text('time_s,sample,batch,channel,strain_ue', rows)})
        r = self.run_ok(cp, d / 'out')
        trends = {t['dims'].get('sample'): t for t in r['trends']}
        s1, s2 = trends['S1'], trends['S2']
        self.assertAlmostEqual(s1['trend']['slope_per_x'], 20.0, places=6)
        self.assertEqual(s1['trend']['direction'], 'increasing')
        self.assertTrue(s1['trend']['significant'])
        self.assertFalse(s1['change_point']['significant'])
        self.assertEqual(s2['trend']['direction'], 'decreasing')
        self.assertAlmostEqual(s2['trend']['slope_per_x'], -5.0, delta=0.5)
        self.assertTrue(s2['trend']['significant'])
        self.assertEqual(r['anomalies'], [])
        self.assertEqual(r['status'], 'partial')

    def test_change_point_detects_step_but_not_linear(self):
        rows = []
        for t in range(18):
            step = 10 * t + (35 if t > 8 else 0)
            rows.append([t, 'S1', 'B1', 'CH1', step])
            rows.append([t, 'S2', 'B1', 'CH2', 10 * t + 50])
        d, cp = self.make_case({'cp.csv': csv_text('time_s,sample,batch,channel,strain_ue', rows)})
        r = self.run_ok(cp, d / 'out')
        trends = {t['dims'].get('sample'): t for t in r['trends']}
        cp1 = trends['S1']['change_point']
        self.assertTrue(cp1['significant'])
        self.assertEqual(cp1['x'], 8)
        self.assertAlmostEqual(cp1['jump'], 35.0, delta=2.0)
        self.assertLess(cp1['p_value'], 0.01)
        cp2 = trends['S2']['change_point']
        self.assertFalse(cp2['significant'])
        self.assertGreater(cp2['p_value'], 0.05)
        rules = [c['rule'] for c in r['cause_candidates']]
        self.assertIn('R08_CHANGE_POINT', rules)
        r08 = [s for s in r['review_steps'] if s['rule'] == 'R08_CHANGE_POINT']
        self.assertTrue(r08)
        self.assertIn('cp.csv', r08[0]['targets']['files'])
        self.assertTrue(r08[0]['targets']['rows'])

    def test_anomalies_cluster_by_channel_across_batches(self):
        spikes = {('S1', 'CH2'): (4, 150.0), ('S2', 'CH2'): (9, -140.0), ('S3', 'CH2'): (13, 160.0), ('S4', 'CH2'): (6, 155.0)}
        d, cp = self._cluster_case(spikes)
        r = self.run_ok(cp, d / 'out')
        self.assertEqual(len(r['anomalies']), 4)
        labels = {(a['attribution']['label'], a['attribution']['value']) for a in r['anomalies']}
        self.assertEqual(labels, {('channel_cluster', 'CH2')})
        self.assertTrue(all(a['severity'] == 'high' for a in r['anomalies']))
        self.assertTrue(all(a['channel'] == 'CH2' for a in r['anomalies']))
        ids = [a['id'] for a in r['anomalies']]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(aid.startswith('AN-') for aid in ids))
        cl = [c for c in r['clusters'] if c['dimension'] == 'channel' and c['value'] == 'CH2']
        self.assertEqual(len(cl), 1)
        self.assertEqual(cl[0]['size'], 4)
        self.assertEqual(cl[0]['share'], 1.0)
        self.assertEqual(sorted(cl[0]['anomaly_ids']), sorted(ids))
        rules = [c['rule'] for c in r['cause_candidates']]
        self.assertIn('R04_CHANNEL_FACTOR', rules)
        self.assertNotIn('R03_BATCH_FACTOR', rules)
        self.assertNotIn('R12_UNEXPLAINED', rules)
        self.assertEqual(r['cause_candidates'][0]['rule'], 'R04_CHANNEL_FACTOR')
        self.assertEqual(r['summary']['top_cause'], 'R04_CHANNEL_FACTOR')

    def test_anomalies_cluster_by_batch(self):
        spikes = {('S3', 'CH1'): (5, 160.0), ('S3', 'CH2'): (7, -150.0), ('S4', 'CH1'): (9, 155.0), ('S4', 'CH2'): (11, -145.0)}
        d, cp = self._cluster_case(spikes)
        r = self.run_ok(cp, d / 'out')
        self.assertEqual(len(r['anomalies']), 4)
        labels = {(a['attribution']['label'], a['attribution']['value']) for a in r['anomalies']}
        self.assertEqual(labels, {('batch_cluster', 'B2')})
        self.assertTrue(all(a['batch'] == 'B2' for a in r['anomalies']))
        rules = [c['rule'] for c in r['cause_candidates']]
        self.assertIn('R03_BATCH_FACTOR', rules)
        self.assertNotIn('R04_CHANNEL_FACTOR', rules)
        self.assertEqual(r['cause_candidates'][0]['rule'], 'R03_BATCH_FACTOR')

    def test_saturation_sentinel_and_missing_are_flagged_not_anomalies(self):
        rows = []
        for t in range(16):
            if t in (13, 14, 15):
                y = 900.0
            else:
                y = round(10.0 * t + 50.0 + wobble(t, 1), 4)
            cell = '' if t == 5 else (-999 if t == 7 else y)
            rows.append([t, 'S1', 'B1', 'CH1', cell])
        d, cp = self.make_case({'sat.csv': csv_text('time_s,sample,batch,channel,strain_ue', rows)})
        r = self.run_ok(cp, d / 'out')
        self.assertEqual(r['anomalies'], [])
        tr = r['trends'][0]
        self.assertEqual(tr['stats']['n_saturated'], 3)
        self.assertEqual(r['data_quality']['n_gaps'], 2)
        self.assertEqual(r['data_quality']['gap_reasons'], {'missing': 1, 'sentinel_suspect': 1})
        got_gaps = {(g['row'], g['reason']) for g in r['data_quality']['gaps']}
        self.assertEqual(got_gaps, {(7, 'missing'), (9, 'sentinel_suspect')})
        flags = {f['flag'] for f in r['data_quality']['flags']}
        self.assertIn('saturated', flags)
        self.assertIn('series_gaps', flags)
        rules = [c['rule'] for c in r['cause_candidates']]
        self.assertIn('R01_SATURATION_OR_CLIPPING', rules)
        self.assertIn('R02_DATA_QUALITY', rules)
        self.assertEqual(r['status'], 'partial')
        self.assertTrue(any('sentinel' in s for s in r['status_reasons']))
        sat_flag = [f for f in r['data_quality']['flags'] if f['flag'] == 'saturated'][0]
        self.assertEqual(sorted(sat_flag['rows']), [15, 16, 17])

    def test_replicates_without_control_and_shortfall(self):
        groups = {'G1': [10.0, 10.1, 9.9, 10.2], 'G2': [10.05, 9.95, 10.0, 10.1, 10.02],
                  'G3': [20.0, 20.2, 19.8, 20.1, 15.0], 'G4': [10.0, 10.1]}
        rows = [[g, i, v] for g, vals in groups.items() for i, v in enumerate(vals, 1)]
        d, cp = self.make_case({'replicates.csv': csv_text('group,replicate,reading_mV', rows)})
        r = self.run_ok(cp, d / 'out')
        rules = [c['rule'] for c in r['cause_candidates']]
        self.assertIn('R10_REPLICATE_SHORTFALL', rules)
        self.assertNotIn('R11_GROUP_SHIFT_VS_CONTROL', rules)
        self.assertFalse(r['summary']['control_present'])
        self.assertTrue(r['no_control_scopes'])
        self.assertEqual(r['status'], 'partial')
        self.assertTrue(any('control' in x.lower() for x in r['status_reasons']))
        self.assertTrue(any('fewer than min_replicates' in x for x in r['status_reasons']))
        self.assertGreaterEqual(len(r['anomalies']), 1)
        self.assertTrue(any((a.get('group') or '') == 'G3' for a in r['anomalies']))

    def test_replicates_with_control_flag_group_shift(self):
        groups = {'control': [99.8, 100.2, 100.0, 100.3, 99.9], 'T1': [100.6, 100.9, 100.4, 100.8, 100.7],
                  'T2': [118.2, 118.6, 118.0, 118.4, 95.0]}
        rows = [[g, i, v] for g, vals in groups.items() for i, v in enumerate(vals, 1)]
        d, cp = self.make_case({'replicates.csv': csv_text('group,replicate,reading_mV', rows)},
                               {'options': {'control_names': ['control'], 'min_replicates': 3}})
        r = self.run_ok(cp, d / 'out')
        rules = [c['rule'] for c in r['cause_candidates']]
        self.assertIn('R11_GROUP_SHIFT_VS_CONTROL', rules)
        self.assertIn('R05_GROUP_LEVEL', rules)
        self.assertNotIn('R10_REPLICATE_SHORTFALL', rules)
        self.assertNotIn('R12_UNEXPLAINED', rules)
        self.assertTrue(r['summary']['control_present'])
        kinds = {a['kind'] for a in r['anomalies']}
        self.assertIn('group_shift', kinds)
        self.assertIn('replicate_outlier', kinds)
        labels = {(a['attribution']['label'], a['attribution']['value']) for a in r['anomalies'] if (a.get('group') or '') == 'T2'}
        self.assertEqual(labels, {('group_cluster', 'T2')})
        self.assertEqual(r['status'], 'complete')

    def test_empty_and_missing_inputs_are_insufficient_data(self):
        d, cp = self.make_case({'empty.csv': 'time_s,value_mV' + NL})
        r = self.run_ok(cp, d / 'out')
        self.assertEqual(r['status'], 'insufficient_data')
        self.assertEqual(r['summary']['n_points_analysed'], 0)
        self.assertEqual(r['anomalies'], [])
        self.assertTrue(r['status_reasons'])
        d2 = self.make_tmp()
        cp2 = d2 / 'case.json'
        cp2.write_text(json.dumps({'case_id': 'missing-inputs', 'inputs': ['nope.csv']}), encoding='utf-8')
        r2 = self.run_ok(cp2, d2 / 'out')
        self.assertEqual(r2['status'], 'insufficient_data')
        self.assertEqual(r2['case_id'], 'missing-inputs')
        self.assertEqual(r2['summary']['n_points_analysed'], 0)
        self.assertTrue(r2['input_errors'])

    def test_sample_asset_case_contract_echo(self):
        d = self.make_tmp()
        for name in ('sample_case.json', 'sample_readings.csv', 'sample_curves.json'):
            shutil.copyfile(SKILL / 'assets' / name, d / name)
        case = read_json(d / 'sample_case.json')
        self.assertEqual(case['case_id'], 'sample-synthetic-001')
        r = self.run_ok(d / 'sample_case.json', d / 'out')
        self.assertEqual(r['case_id'], 'sample-synthetic-001')
        self.assertIn(r['status'], ('complete', 'partial'))
        self.assertEqual(len(r['trends']), 6)
        self.assertGreaterEqual(len(r['anomalies']), 1)
        oc = r['output_contract']
        self.assertTrue(oc['present'])
        self.assertEqual(oc['missing_fields'], [])
        self.assertEqual(oc['fields_present'].get('possible_causes'), 'cause_candidates')
        self.assertEqual(oc['fields_present'].get('follow_up_experiments'), 'next_experiments')
        self.assertEqual(r.get('possible_causes'), r['cause_candidates'])
        self.assertEqual(r.get('follow_up_experiments'), r['next_experiments'])
        for k in ('trends', 'anomalies', 'review_steps', 'experiment_plan', 'basis_and_risks', 'confirmation_items', 'status', 'case_id', 'change_log'):
            self.assertIn(k, r)
        cps = {t['dims'].get('sample'): t['change_point'] for t in r['trends'] if t['dims'].get('sample') in ('P1', 'P2')}
        self.assertTrue(cps['P1']['significant'])
        self.assertFalse(cps['P2']['significant'])

    def test_demo_method_beats_naive_baseline(self):
        d = self.make_tmp()
        res = run_cli('demo', d)
        self.assertEqual(res.returncode, 0, msg=(res.stdout + res.stderr)[-500:])
        s = read_json(d / 'demo_summary.json')
        m = s['method']['anomaly_detection']
        nb = s['naive_baseline']['anomaly_detection']
        self.assertEqual((m['tp'], m['fp'], m['fn']), (7, 0, 0))
        self.assertEqual((m['precision'], m['recall'], m['f1']), (1.0, 1.0, 1.0))
        self.assertEqual((nb['tp'], nb['fp'], nb['fn']), (0, 3, 7))
        self.assertEqual(nb['f1'], 0.0)
        self.assertGreater(m['f1'], nb['f1'])
        self.assertEqual(s['inputs']['injected_anomalies'], 7)
        self.assertEqual(s['inputs']['saturated_points'], 3)
        self.assertEqual(s['method']['attribution']['correct'], 7)
        self.assertEqual(s['method']['attribution']['total'], 7)
        self.assertEqual(s['method']['attribution']['accuracy'], 1.0)
        self.assertEqual(s['method']['saturated_points_flagged'], 3)
        self.assertEqual(s['method']['review_steps'], s['method']['executable_review_steps'])
        self.assertGreaterEqual(s['method']['review_steps'], 5)
        self.assertEqual(s['naive_baseline']['saturated_rows_flagged_as_anomalies'], 3)
        self.assertFalse(s['naive_baseline']['attribution_available'])
        self.assertEqual(s['method']['status'], 'partial')
        self.assertEqual(s['method']['top_cause'], 'R01_SATURATION_OR_CLIPPING')
        self.assertTrue(s['verify']['ok'])
        self.assertEqual(s['verify']['n_failed'], 0)
        self.assertEqual(s['verify']['anomaly_rows_checked'], 7)
        self.assertIn('虚构', s['note'])

    def test_demo_verify_passes_and_detects_tampering(self):
        d = self.make_tmp()
        self.assertEqual(run_cli('demo', d).returncode, 0)
        rp = d / 'method' / 'result.json'
        cp = d / 'inputs' / 'case.json'
        out = run_cli('verify', rp, cp, '--extra-dir', d / 'inputs')
        self.assertEqual(out.returncode, 0, msg=out.stdout[-600:])
        v = json.loads(out.stdout)
        self.assertTrue(v['ok'])
        self.assertGreaterEqual(v['stats']['n_checks'], 20)
        self.assertEqual(v['stats']['n_failed_checks'], 0)
        self.assertEqual(v['stats']['anomaly_rows_checked'], 7)
        r = read_json(rp)
        r['anomalies'][0]['row'] = int(r['anomalies'][0]['row']) + 1
        bad = d / 'bad_result.json'
        bad.write_text(json.dumps(r, ensure_ascii=False), encoding='utf-8')
        out_bad = run_cli('verify', bad, cp, '--extra-dir', d / 'inputs')
        self.assertEqual(out_bad.returncode, 1)
        vb = json.loads(out_bad.stdout)
        self.assertFalse(vb['ok'])
        self.assertTrue([c['name'] for c in vb['checks'] if not c['ok']])
        r2 = read_json(rp)
        r2.pop('review_steps')
        bad2 = d / 'bad_result2.json'
        bad2.write_text(json.dumps(r2, ensure_ascii=False), encoding='utf-8')
        out_bad2 = run_cli('verify', bad2, cp, '--extra-dir', d / 'inputs')
        vb2 = json.loads(out_bad2.stdout)
        self.assertEqual(out_bad2.returncode, 1)
        self.assertFalse(vb2['ok'])
        self.assertIn('required_keys', [c['name'] for c in vb2['checks'] if not c['ok']])

    def test_cause_ranking_review_steps_plan_and_report(self):
        d = self.make_tmp()
        self.assertEqual(run_cli('demo', d).returncode, 0)
        r = read_json(d / 'method' / 'result.json')
        causes = r['cause_candidates']
        self.assertGreaterEqual(len(causes), 5)
        strengths = [c['evidence_strength'] for c in causes]
        self.assertEqual(strengths, sorted(strengths, reverse=True))
        rules = [c['rule'] for c in causes]
        self.assertEqual(len(rules), len(set(rules)))
        for c in causes:
            self.assertTrue(re.match('^C-[0-9][0-9]$', c['id']), msg=c['id'])
            self.assertTrue(c['statement'])
            self.assertIn('against', c)
            self.assertTrue(c['what_would_confirm'])
            self.assertTrue(c['requires_expert_confirmation'])
            self.assertGreaterEqual(c['evidence_strength'], 0.0)
            self.assertLessEqual(c['evidence_strength'], 1.0)
            self.assertTrue(c['support'], msg=c['rule'])
            for sp in c['support']:
                self.assertTrue(sp.get('rows'), msg=c['rule'])
        step_rules = {s['rule'] for s in r['review_steps']}
        for rule in rules:
            self.assertIn(rule, step_rules, msg=rule)
        for s in r['review_steps']:
            self.assertTrue(re.match('^RV-[0-9][0-9]$', s['id']), msg=s['id'])
            self.assertTrue(s['instruction'])
            self.assertTrue(s['pass_criterion'])
            self.assertTrue(s['fail_action'])
            tg = s['targets']
            self.assertTrue(tg['files'])
            self.assertEqual(len(tg['row_refs']), len(tg['rows']))
            self.assertTrue(tg['rows'])
            self.assertTrue(tg['fields'])
            self.assertGreater(s['estimated_minutes'], 0)
        cause_ids = {c['id'] for c in causes}
        self.assertTrue(r['next_experiments'])
        for nx in r['next_experiments']:
            self.assertTrue(re.match('^NX-[0-9][0-9]$', nx['id']), msg=nx['id'])
            self.assertTrue(nx['change'])
            self.assertTrue(set(nx['linked_causes']) <= cause_ids)
            self.assertTrue(nx['linked_evidence'])
        plan = r['experiment_plan']
        self.assertTrue(plan['hypotheses'])
        for h in plan['hypotheses']:
            for k in ('id', 'statement', 'test', 'outcome'):
                self.assertTrue(h.get(k))
            self.assertTrue(re.match('^H[0-9]$', h['id']), msg=h['id'])
        for k in ('independent', 'dependent', 'grouping_factors', 'controlled'):
            self.assertIn(k, plan['variables'])
        self.assertTrue(plan['steps'])
        self.assertTrue(plan['controls'])
        self.assertTrue(plan['parameters'])
        self.assertTrue(plan['resources'])
        self.assertTrue(plan['decision_criteria'])
        br = r['basis_and_risks']
        self.assertTrue(br['basis'] and br['risks'] and br['anomaly_handling'])
        self.assertTrue(r['confirmation_items'])
        for cf in r['confirmation_items']:
            self.assertTrue(re.match('^CF-[0-9][0-9]$', cf['id']), msg=cf['id'])
            for k in ('item', 'why', 'owner', 'priority'):
                self.assertTrue(cf.get(k))
        self.assertTrue(r['uncertainties'])
        self.assertTrue(r['limitations'])
        self.assertTrue(r['change_log'])
        self.assertEqual(len(r['trends']), 9)
        self.assertEqual(r['summary']['n_tab_groups'], 5)
        rep = (d / 'method' / 'report.md').read_text(encoding='utf-8')
        for h in ('## 1. 数据清单', '## 2. 趋势', '## 3. 异常点', '## 4. 原因候选', '## 5. 复核步骤', '## 6. 后续实验建议', '## 7. 实验方案要点', '## 8. 数据质量标记', '## 9. 不确定性'):
            self.assertIn(h, rep)
        self.assertIn('demo-synthetic-001', rep)
        self.assertIn(r['status'], rep)

    def test_demo_is_deterministic(self):
        d1, d2 = self.make_tmp(), self.make_tmp()
        self.assertEqual(run_cli('demo', d1).returncode, 0)
        self.assertEqual(run_cli('demo', d2).returncode, 0)
        for rel in ('method/result.json', 'method/report.md', 'naive/baseline.json', 'demo_summary.json', 'truth.json', 'inputs/bending_readings.csv', 'inputs/case.json'):
            self.assertEqual((d1 / rel).read_bytes(), (d2 / rel).read_bytes(), msg=rel)


if __name__ == '__main__':
    unittest.main()
