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


# ---------------------------------------------------------------------------
# Auto runner and new material adapters (all fixtures below are fictional)
# ---------------------------------------------------------------------------
import struct  # noqa: E402

import sources as S  # noqa: E402
import analyze as AN  # noqa: E402

FIVE = ['结果趋势', '异常点', '可能原因', '复核步骤', '后续实验建议']


def run_analyze(*args, cwd=None):
    cmd = [sys.executable, '-B', str(SCRIPTS / 'analyze.py')] + [str(a) for a in args]
    return subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace',
                          cwd=str(cwd) if cwd else None)


def xlsx_sheets_bytes(sheets):
    def colname(i):
        s = ''
        i += 1
        while i:
            i, r = divmod(i - 1, 26)
            s = chr(65 + r) + s
        return s

    parts = []
    for sname, rows in sheets:
        row_xml = []
        for r, row in enumerate(rows, 1):
            cells = []
            for c, v in enumerate(row):
                ref = '%s%d' % (colname(c), r)
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    cells.append('<c r="%s"><v>%s</v></c>' % (ref, v))
                elif v is not None and str(v) != '':
                    esc = str(v).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
                    cells.append('<c r="%s" t="inlineStr"><is><t>%s</t></is></c>' % (ref, esc))
            row_xml.append('<row r="%d">%s</row>' % (r, ''.join(cells)))
        parts.append((sname, ''.join(row_xml)))
    ns = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
    rel = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
    wb = '<workbook xmlns="%s" xmlns:r="%s"><sheets>%s</sheets></workbook>' % (
        ns, rel, ''.join('<sheet name="%s" sheetId="%d" r:id="rId%d"/>' % (n, i, i) for i, (n, _x) in enumerate(parts, 1)))
    rels = '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">%s</Relationships>' % ''.join(
        '<Relationship Id="rId%d" Type="%s/worksheet" Target="worksheets/sheet%d.xml"/>' % (i, rel, i) for i in range(1, len(parts) + 1))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('xl/workbook.xml', wb)
        z.writestr('xl/_rels/workbook.xml.rels', rels)
        for i, (_n, xml) in enumerate(parts, 1):
            z.writestr('xl/worksheets/sheet%d.xml' % i,
                       '<worksheet xmlns="%s"><sheetData>%s</sheetData></worksheet>' % (ns, xml))
    return buf.getvalue()


def mat_v5_bytes(name, matrix):
    """Minimal little-endian MAT v5 file holding one miDOUBLE matrix (fictional fixture)."""
    rows, cols = len(matrix), len(matrix[0])
    flat = [float(matrix[r][c]) for c in range(cols) for r in range(rows)]

    def el(tag, payload):
        pad = (8 - len(payload) % 8) % 8
        return struct.pack('<II', tag, len(payload)) + payload + b'\x00' * pad

    content = el(6, struct.pack('<II', 6, 0)) + el(5, struct.pack('<ii', rows, cols)) + \
        el(1, name.encode('ascii')) + el(9, struct.pack('<%dd' % len(flat), *flat))
    head = bytearray(128)
    txt = b'MATLAB 5.0 MAT-file, synthetic fictional test fixture'
    head[:len(txt)] = txt
    head[124:128] = b'\x00\x01IM'
    return bytes(head) + struct.pack('<II', 14, len(content)) + content + b'\x00' * ((8 - len(content) % 8) % 8)


class MaterialReaderTests(SkillTestBase):
    def test_deep_json_variants_and_inline_case_fallback(self):
        obj = {
            'traces': {'cols': ['t0', 't1', 't2', 't3'], 'values': [[1, 2, 3, 4], [1.1, 2.2, 3.3, 4.4]]},
            'records': [{'sample': 'A', 'x': 0, 'y': 1.0}, {'sample': 'A', 'x': 1, 'y': 1.5}],
            'groups': {'g1': {'x': [0, 1, 2], 'y': [2.0, 2.1, 2.4]}, 'g2': {'x': [0, 1, 2], 'y': [1.0, 1.1, 1.2]}},
            'matrix': [[0, 10.0, 20.0], [1, 11.0, 21.0], [2, 12.5, 22.0]],
        }
        tabs, _notes = S.deep_json_tables(obj, 'inline_fixture.json')
        self.assertGreaterEqual(len(tabs), 3)
        self.assertTrue(any(t['sheet'] == 'traces' and t['columns'] == ['t0', 't1', 't2', 't3'] for t in tabs))
        self.assertTrue(any(t['sheet'] == 'records' and len(t['rows']) == 2 for t in tabs))
        self.assertTrue(any(t['sheet'] == 'matrix' and t['columns'][0] == 'x' for t in tabs))
        # inline case.json data is used when no external numeric table exists
        d = self.make_tmp()
        rows = [{'time_s': t, 'signal': round(2.0 + 0.1 * t + (5.0 if t == 7 else 0.0), 3)} for t in range(12)]
        case = {'case_id': 'inline-fictional-001', 'title': 'fictional inline case',
                'records': rows, 'output_contract': {'fields': ['case_id', 'status', 'trends', 'anomalies', 'possible_causes']}}
        cp = d / 'case.json'
        cp.write_text(json.dumps(case, ensure_ascii=False), encoding='utf-8')
        out = d / 'out'
        res = run_analyze('auto', '--case', cp, '--outdir', out, '--workdir', d / 'work')
        self.assertEqual(res.returncode, 0, msg=(res.stdout + res.stderr)[-500:])
        r = read_json(out / 'result.json')
        self.assertEqual(r['status'], 'partial')
        self.assertTrue(any(a['source'] == 'case.json' and a['sheet'] == 'records' for a in r['anomalies']))
        self.assertEqual(r['output_contract']['missing_fields'], [])
        chk = run_analyze('check', out / 'result.json', cp)
        self.assertEqual(chk.returncode, 0, msg=chk.stdout[-400:])
        self.assertTrue(json.loads(chk.stdout)['ok'])

    def test_matlab_m_and_mat_v5_readers(self):
        d = self.make_tmp()
        mfile = d / 'fixture.m'
        mfile.write_text('// fictional fixture only\nsignal = [0 1.2; 1 1.4; 2 1.9; 3 2.4];\nnoise = 0.5; // scalar ignored\n', encoding='utf-8')
        mm = S.read_material(mfile)
        self.assertIn(mm['kind'], ('text', 'mat'))
        self.assertEqual(len(mm['tables']), 1)
        self.assertEqual(mm['tables'][0]['sheet'], 'matlab:signal')
        self.assertEqual(len(mm['tables'][0]['rows']), 4)
        self.assertIn('x', mm['tables'][0]['columns'])
        mat = d / 'fixture.mat'
        mat.write_bytes(mat_v5_bytes('amp', [[1.0, 2.0], [3.0, 4.0], [5.0, 6.0]]))
        rm = S.read_material(mat)
        self.assertEqual(rm['kind'], 'mat')
        self.assertIsNone(rm['error'])
        self.assertEqual(len(rm['tables']), 1)
        t = rm['tables'][0]
        self.assertEqual(t['sheet'], 'mat:amp')
        self.assertEqual(len(t['rows']), 3)
        self.assertEqual(t['columns'][0], 'x')
        self.assertEqual([row[t['columns'][1]] for row in t['rows']], [2.0, 4.0, 6.0])

    def test_text_markdown_whitespace_and_smart_csv(self):
        d = self.make_tmp()
        mdfile = d / 'notes.md'
        mdfile.write_text('# Fictional notes\n\n| time | temp |\n|---|---|\n| 0 | 20.0 |\n| 1 | 20.4 |\n\n'
                          '## block\nx value\n0 10.0\n1 10.5\n2 11.2\n', encoding='utf-8')
        rm = S.read_material(mdfile)
        self.assertEqual(rm['kind'], 'text')
        sheets = {t['sheet']: t for t in rm['tables']}
        self.assertIn('md@L3', sheets)
        self.assertEqual(len(sheets['md@L3']['rows']), 2)
        self.assertIn('block@L10', sheets)
        self.assertEqual(len(sheets['block@L10']['rows']), 3)
        csvp = d / 'readings.csv'
        csvp.write_text('# fictional comment\nTitle row\nsample;time_s;strain_ue\nS1;0;10.5\nS1;1;11.5\nS1;2;12.0\n', encoding='utf-8')
        tabs = S.smart_csv_tables(csvp)
        self.assertEqual(len(tabs), 1)
        self.assertEqual(tabs[0]['columns'][:3], ['sample', 'time_s', 'strain_ue'])
        self.assertEqual(len(tabs[0]['rows']), 3)
        self.assertEqual(tabs[0]['rows'][0]['_row'], 4)

    def test_xlsx_preamble_sheets_and_zip_extraction(self):
        d = self.make_tmp()
        book = d / 'plate.xlsx'
        book.write_bytes(xlsx_sheets_bytes([
            ('Preamble', [['Fictional workbook title'], ['note', 'treated vs control']]),
            ('Readings', [['Synthetic readout (fictional)'], [], ['well', 'group', 'replicate', 'signal_mV'],
                          ['W1', 'control', 1, 100.0], ['W1', 'control', 2, 100.4], ['W2', 'treated', 1, 130.2],
                          ['W2', 'treated', 2, 131.0], ['W2', 'treated', 3, 130.5]]),
        ]))
        rm = S.read_material(book)
        self.assertEqual(rm['kind'], 'spreadsheet')
        self.assertTrue(any(t['columns'][:4] == ['well', 'group', 'replicate', 'signal_mV'] and len(t['rows']) == 5 for t in rm['tables']))
        # zip archive is extracted into work/extracted and parsed in the same run
        arc = d / 'bundle.zip'
        with zipfile.ZipFile(arc, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr('inner.csv', 'time_s,sample,value\n0,S1,1.0\n1,S1,1.2\n2,S1,1.9\n3,S1,2.4\n')
        case = {'case_id': 'zip-fictional-001', 'inputs': ['bundle.zip'],
                'output_contract': {'fields': ['case_id', 'status', 'trends', 'anomalies', 'review_steps']}}
        cp = d / 'case.json'
        cp.write_text(json.dumps(case, ensure_ascii=False), encoding='utf-8')
        out = d / 'out'
        res = run_analyze('auto', '--case', cp, '--outdir', out, '--workdir', d / 'work')
        self.assertEqual(res.returncode, 0, msg=(res.stdout + res.stderr)[-500:])
        r = read_json(out / 'result.json')
        inv = {e['file']: e for e in r['materials_inventory']}
        self.assertEqual(inv['bundle.zip']['status'], 'extracted')
        self.assertTrue(any(k.endswith('inner.csv') and v['status'] == 'parsed' for k, v in inv.items()))
        self.assertGreaterEqual(r['summary']['n_rows'], 4)
        self.assertTrue((d / 'work' / 'extracted' / '_zip_bundle' / 'inner.csv').is_file())

    def test_pdf_docx_ipynb_best_effort(self):
        d = self.make_tmp()
        stream = 'BT /F1 12 Tf 72 720 Td (Fictional drift remark: signal 42 mV at batch B2) Tj ET'.encode('ascii')
        pdf = d / 'note.pdf'
        pdf.write_bytes(b'%PDF-1.4\n1 0 obj\n<< /Length ' + str(len(stream)).encode() + b' >>\nstream\n' + stream + b'\nendstream\nendobj\n%%EOF\n')
        rp = S.read_material(pdf)
        self.assertEqual(rp['kind'], 'pdf')
        self.assertIn('Fictional drift', rp['text'])
        docx = d / 'note.docx'
        xml = ('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
               '<w:p><w:r><w:t>Fictional note: replicate W3 looks saturated.</w:t></w:r></w:p>'
               '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>time</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>value</w:t></w:r></w:p></w:tc></w:tr>'
               '<w:tr><w:tc><w:p><w:r><w:t>0</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>1.5</w:t></w:r></w:p></w:tc></w:tr>'
               '<w:tr><w:tc><w:p><w:r><w:t>1</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>1.9</w:t></w:r></w:p></w:tc></w:tr>'
               '</w:tbl></w:body></w:document>')
        with zipfile.ZipFile(docx, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr('word/document.xml', xml)
        rd = S.read_material(docx)
        self.assertEqual(rd['kind'], 'docx')
        self.assertIn('replicate W3 looks saturated', rd['text'])
        self.assertGreaterEqual(len(rd['tables']), 1)
        nb = d / 'run.ipynb'
        nb.write_text(json.dumps({'cells': [{'cell_type': 'code', 'source': ['x = [0, 1, 2, 3]\n', 'y = [2.0, 2.2, 2.9, 3.1]\n']},
                                           {'cell_type': 'markdown', 'source': ['Fictional notebook note: drift seen after epoch 5.']}]}),
                      encoding='utf-8')
        rn = S.read_material(nb)
        self.assertEqual(rn['kind'], 'notebook')
        self.assertIn('drift seen', rn['text'])


class AutoRunnerTests(SkillTestBase):
    def _fictional_case_a(self, root):
        inp = root / 'inputs'
        inp.mkdir(parents=True, exist_ok=True)
        traces, summary = [], []
        for k in range(12):
            arr = [round(2.0 * t + 5 + 0.8 * math.sin(0.5 * t + 0.3 * k), 3) for t in range(30)]
            if k == 1:
                arr[10] += 80.0
            traces.append(arr)
        obj = {'description': 'Fictional synthetic traces for self-test only.',
               'traces': {'cols': ['t%d' % i for i in range(30)], 'values': traces},
               'summary': [{'estimator': 'A', 'split': 0, 'score': 0.91}, {'estimator': 'A', 'split': 1, 'score': 0.905},
                           {'estimator': 'B', 'split': 0, 'score': 0.90}, {'estimator': 'B', 'split': 1, 'score': 0.902}]}
        (inp / 'curves.json').write_text(json.dumps(obj), encoding='utf-8')
        (inp / 'readings.csv').write_text('# fictional readings\ntime_s,sample,strain_ue\n0,S1,10.0\n1,S1,10.1\n2,S1,,\n3,S1,10.3\n', encoding='utf-8')
        case = {'case_id': 'fictional-trace-case-101', 'title': 'Fictional nested trace case',
                'task': 'Interpret the fictional traces in curves.json and readings.csv and return the required sections.',
                'inputs': ['curves.json', 'readings.csv'],
                'output_contract': {'fields': ['case_id', 'status', 'trends', 'anomalies', 'possible_causes', 'review_steps',
                                                'follow_up_experiments', 'experiment_plan', 'basis_and_risks', 'confirmation_items',
                                                'five_sections', 'effort_note']}}
        (root / 'case.json').write_text(json.dumps(case, ensure_ascii=False), encoding='utf-8')
        return root / 'case.json', inp

    def _fictional_case_b(self, root):
        inp = root / 'inputs'
        inp.mkdir(parents=True, exist_ok=True)
        rows = [['Fictional batch measurement workbook'], [],
                ['well', 'group', 'replicate', 'signal_mV'],
                ['W1', 'control', 1, 100.0], ['W1', 'control', 2, 100.4], ['W1', 'control', 3, 99.8],
                ['W2', 'treated', 1, 130.2], ['W2', 'treated', 2, 131.0], ['W2', 'treated', 3, 130.5],
                ['W3', 'treated', 1, 160.1], ['W3', 'treated', 2, 190.0], ['W3', 'treated', 3, 159.5]]
        (inp / 'plate.xlsx').write_bytes(xlsx_sheets_bytes([('Preamble', [['Fictional workbook for self-test only']]), ('Readings', rows)]))
        (inp / 'notes.md').write_text('# Fictional lab notes\n\n| time | temp |\n|---|---|\n| 0 | 20.0 |\n| 1 | 20.2 |\n| 2 | 20.1 |\n| 3 | 20.3 |\n\n'
                                      'Signal units are mV; the amplifier saturation threshold was 180 mV.\n', encoding='utf-8')
        case = {'case_id': 'fictional-plate-case-202', 'title': 'Fictional plate workbook case',
                'task_text': 'Explain the treated versus control shift and anomalies in plate.xlsx using the notes; five sections required.'}
        (root / 'case.json').write_text(json.dumps(case, ensure_ascii=False), encoding='utf-8')
        return root / 'case.json', inp

    def test_auto_runner_two_distinct_cases_contract_and_check(self):
        base = self.make_tmp()
        cwd = base / 'unrelated_cwd'
        cwd.mkdir()
        outs = {}
        for tag, builder in (('a', self._fictional_case_a), ('b', self._fictional_case_b)):
            root = base / ('work_' + tag)
            root.mkdir()
            cp, inp = builder(root)
            out = root / 'out'
            res = run_analyze('auto', '--case', cp, '--outdir', out, '--workdir', root / 'work', '--extra-dir', inp, cwd=cwd)
            self.assertEqual(res.returncode, 0, msg=(res.stdout + res.stderr)[-600:])
            summ = json.loads(res.stdout)
            self.assertTrue(summ['ok'])
            r = read_json(out / 'result.json')
            self.assertTrue((out / 'report.md').is_file())
            self.assertTrue((out / 'evidence.json').is_file())
            self.assertEqual(list(r['five_sections'].keys()), FIVE)
            for sec in FIVE:
                self.assertTrue(r['five_sections'][sec] and all(isinstance(x, str) and x.strip() for x in r['five_sections'][sec]), msg=sec)
            self.assertEqual(r['case_id'], 'fictional-trace-case-101' if tag == 'a' else 'fictional-plate-case-202')
            self.assertEqual(r['output_contract']['missing_fields'], [])
            self.assertTrue(r['evidence'])
            chk = run_analyze('check', out / 'result.json', cp, '--extra-dir', inp, cwd=cwd)
            self.assertEqual(chk.returncode, 0, msg=chk.stdout[-600:])
            self.assertTrue(json.loads(chk.stdout)['ok'])
            outs[tag] = (r, out)
        ra, out_a = outs['a']
        rb, out_b = outs['b']
        self.assertNotEqual(ra['case_id'], rb['case_id'])
        self.assertEqual(ra['output_contract']['fields_present']['possible_causes'], 'cause_candidates')
        self.assertEqual(ra['output_contract']['filled_fields'].get('effort_note'), 'generic_fallback')
        self.assertIn('possible_causes', ra)
        self.assertIn('follow_up_experiments', ra)
        self.assertTrue(any(a['source'] == 'curves.json' and a['kind'] == 'series_point' for a in ra['anomalies']), msg=str(ra['anomalies'])[:300])
        self.assertTrue(any(a['severity'] in ('high', 'medium') for a in ra['anomalies']))
        self.assertEqual(ra['status'], 'partial')
        inv_b = {e['file']: e for e in rb['materials_inventory']}
        self.assertEqual(inv_b['plate.xlsx']['status'], 'parsed')
        self.assertEqual(inv_b['notes.md']['status'], 'parsed')
        self.assertTrue(rb['document_evidence'])
        self.assertTrue(any(t['source'] == 'notes.md' for t in rb['trends'] + rb['group_summaries']))
        self.assertNotEqual(out_a.joinpath('result.json').stat().st_size, 0)
        self.assertNotEqual(ra['five_sections'], rb['five_sections'])
        self.assertNotEqual(ra['status'], 'complete')

    def test_missing_and_broken_inputs_write_honest_results(self):
        base = self.make_tmp()
        miss = base / 'missing'
        miss.mkdir()
        res = run_analyze('auto', '--case', miss / 'nope.json', '--outdir', miss / 'out', '--workdir', miss / 'work')
        self.assertEqual(res.returncode, 0, msg=(res.stdout + res.stderr)[-400:])
        r = read_json(miss / 'out' / 'result.json')
        self.assertEqual(r['status'], 'insufficient_data')
        self.assertTrue(r['input_errors'])
        self.assertEqual(list(r['five_sections'].keys()), FIVE)
        for sec in FIVE:
            self.assertTrue(r['five_sections'][sec])
        self.assertTrue(any('case' in str(x).lower() or '输入' in str(x) or '材料' in str(x) for x in r['limitations']))
        chk = run_analyze('check', miss / 'out' / 'result.json')
        self.assertEqual(chk.returncode, 0, msg=chk.stdout[-400:])
        self.assertTrue(json.loads(chk.stdout)['ok'])
        brk = base / 'broken'
        brk.mkdir()
        (brk / 'case.json').write_text('{not valid json', encoding='utf-8')
        res2 = run_analyze('auto', '--case', brk / 'case.json', '--outdir', brk / 'out', '--workdir', brk / 'work')
        self.assertEqual(res2.returncode, 0, msg=(res2.stdout + res2.stderr)[-400:])
        r2 = read_json(brk / 'out' / 'result.json')
        self.assertEqual(r2['status'], 'insufficient_data')
        self.assertTrue(any('parse error' in str(e.get('error', '')) for e in r2['input_errors']))
        self.assertEqual(list(r2['five_sections'].keys()), FIVE)
        chk2 = run_analyze('check', brk / 'out' / 'result.json', brk / 'case.json')
        c2 = json.loads(chk2.stdout)
        self.assertFalse(c2['ok'])
        self.assertTrue(all(e.startswith('case_json_readable') for e in c2['errors']), msg=c2['errors'])

    def test_zero_arg_defaults_and_workdir_case_fallback(self):
        base = self.make_tmp()
        inp = base / 'input_sim'
        inp.mkdir()
        (inp / 'data.csv').write_text('time_s,sample,signal\n' + NL.join('%d,S1,%.2f' % (t, 1.0 + 0.2 * t + (2.5 if t == 5 else 0.0)) for t in range(10)) + NL,
                                      encoding='utf-8')
        (inp / 'case.json').write_text(json.dumps({'case_id': 'zero-arg-fictional-001', 'inputs': ['data.csv'],
                                                    'output_contract': {'fields': ['case_id', 'status', 'five_sections']}}), encoding='utf-8')
        old = (AN.DEFAULT_CASE_CANDIDATES, AN.DEFAULT_OUTDIR, AN.DEFAULT_WORKDIR)
        try:
            AN.DEFAULT_CASE_CANDIDATES = (str(inp / 'case.json'),)
            AN.DEFAULT_OUTDIR = str(base / 'app_out')
            AN.DEFAULT_WORKDIR = str(base / 'app_work')
            rc = AN.main([])
            self.assertEqual(rc, 0)
            r = read_json(base / 'app_out' / 'result.json')
            self.assertEqual(r['case_id'], 'zero-arg-fictional-001')
            self.assertEqual(r['skill']['entry'], 'scripts/analyze.py auto')
            self.assertTrue(r['five_sections'])
            self.assertEqual(r['output_contract']['missing_fields'], [])
            # fallback to WORKDIR/case.json when no /input candidate exists
            AN.DEFAULT_CASE_CANDIDATES = ()
            wd = base / 'wd_case'
            wd.mkdir()
            (wd / 'case.json').write_text(json.dumps({'case_id': 'wd-fallback-fictional-002'}), encoding='utf-8')
            self.assertEqual(AN.find_default_case(wd).resolve(), (wd / 'case.json').resolve())
            self.assertIsNone(AN.find_default_case(base / 'no_such_dir_xyz'))
        finally:
            AN.DEFAULT_CASE_CANDIDATES, AN.DEFAULT_OUTDIR, AN.DEFAULT_WORKDIR = old

    def test_agent_notes_merge_claims_and_status_direction(self):
        base = self.make_tmp()
        case = {'case_id': 'notes-fictional-301', 'inputs': ['data.csv'],
                'output_contract': {'fields': ['case_id', 'status', 'anomalies', 'cause_candidates', 'five_sections']}}
        cp = base / 'case.json'
        cp.write_text(json.dumps(case), encoding='utf-8')
        vals = [round(1.0 + 0.1 * t + (4.0 if t == 6 else 0.0), 3) for t in range(12)]
        (base / 'data.csv').write_text('time_s,sample,signal\n' + NL.join('%d,S1,%s' % (t, v) for t, v in enumerate(vals)) + NL, encoding='utf-8')
        out = base / 'out'
        work = base / 'work'
        res = run_analyze('auto', '--case', cp, '--outdir', out, '--workdir', work)
        self.assertEqual(res.returncode, 0, msg=(res.stdout + res.stderr)[-500:])
        r0 = read_json(out / 'result.json')
        self.assertEqual(r0['status'], 'partial')
        n0 = len(r0['anomalies'])
        self.assertGreaterEqual(n0, 1)
        # notes that try to upgrade status must NOT upgrade it
        notes = {'status': 'complete', 'status_reason': 'agent thinks it is complete',
                 'five_sections': {'可能原因': ['Fictional agent note: check batch log around t=6.']}}
        (work / 'agent_notes.json').write_text(json.dumps(notes, ensure_ascii=False), encoding='utf-8')
        res1 = run_analyze('auto', '--case', cp, '--outdir', out, '--workdir', work)
        self.assertEqual(res1.returncode, 0, msg=(res1.stdout + res1.stderr)[-500:])
        r1 = read_json(out / 'result.json')
        self.assertEqual(r1['status'], 'partial')
        self.assertTrue(r1['five_sections']['可能原因'][0].startswith('Fictional agent note:'))
        self.assertTrue(r1['agent_synthesis']['provided'])
        self.assertNotIn('status', r1['agent_synthesis']['applied'])
        # stricter status + claims with valid and invalid sources + confirmation items
        notes2 = {'status': 'insufficient_data', 'status_reason': 'fictional agent says only partial coverage',
                  'five_sections': {'可能原因': ['Fictional agent note two.']},
                  'claims': [{'id': 'CLM-01', 'claim': 'Fictional claim backed by data.csv', 'sources': ['data.csv']},
                             {'id': 'CLM-02', 'claim': 'Fictional claim citing a missing file', 'sources': ['missing_file.pdf']}],
                  'uncertainties': ['Fictional uncertainty about unit calibration'],
                  'confirmation_items': ['Ask the experimenter whether batch B2 changed sensor']}
        (work / 'agent_notes.json').write_text(json.dumps(notes2, ensure_ascii=False), encoding='utf-8')
        res2 = run_analyze('auto', '--case', cp, '--outdir', out, '--workdir', work)
        self.assertEqual(res2.returncode, 0, msg=(res2.stdout + res2.stderr)[-500:])
        r2 = read_json(out / 'result.json')
        self.assertEqual(r2['status'], 'insufficient_data')
        self.assertTrue(any('agent_notes' in x for x in r2['status_reasons']))
        cl = {c['id']: c for c in r2['agent_claims']}
        self.assertTrue(cl['CLM-01']['all_sources_found'])
        self.assertFalse(cl['CLM-02']['all_sources_found'])
        self.assertTrue(all(c['agent_authored'] for c in r2['agent_claims']))
        self.assertTrue(any(u.get('agent_authored') for u in r2['uncertainties']))
        self.assertTrue(any(c.get('agent_authored') for c in r2['confirmation_items']))
        self.assertTrue(any(e.get('kind') == 'agent_claim' for e in r2['evidence']))
        self.assertTrue(any(x.startswith('five_sections') for x in r2['agent_synthesis']['applied']))
        self.assertTrue(any('supplement' == c.get('step') for c in r2['change_log']))
        chk = run_analyze('check', out / 'result.json', cp)
        cc = json.loads(chk.stdout)
        self.assertTrue(cc['ok'], msg=cc['errors'])
        self.assertTrue(any('missing_file.pdf' in w for w in cc['warnings']))
        # supplement passed explicitly overrides an auto five-section entry
        explicit = base / 'explicit_notes.json'
        explicit.write_text(json.dumps({'five_sections': {'复核步骤': ['Explicit fictional review note.']}}, ensure_ascii=False), encoding='utf-8')
        out2 = base / 'out2'
        res3 = run_analyze('auto', '--case', cp, '--outdir', out2, '--workdir', base / 'work_empty', '--supplement', explicit)
        self.assertEqual(res3.returncode, 0, msg=(res3.stdout + res3.stderr)[-500:])
        r3 = read_json(out2 / 'result.json')
        self.assertEqual(r3['five_sections']['复核步骤'][0], 'Explicit fictional review note.')
        self.assertEqual(r3['agent_synthesis']['source'], 'explicit_notes.json')

    def test_unparsed_materials_hints_and_honesty(self):
        base = self.make_tmp()
        (base / 'case.json').write_text(json.dumps({'case_id': 'unparsed-fictional-401', 'inputs': ['curve.png', 'old.xls']}), encoding='utf-8')
        (base / 'curve.png').write_bytes(b'\x89PNG\r\n\x1a\n' + b'fictional image bytes')
        (base / 'old.xls').write_bytes(b'fictional legacy spreadsheet bytes')
        out = base / 'out'
        res = run_analyze('auto', '--case', base / 'case.json', '--outdir', out, '--workdir', base / 'work')
        self.assertEqual(res.returncode, 0, msg=(res.stdout + res.stderr)[-500:])
        r = read_json(out / 'result.json')
        self.assertEqual(r['status'], 'insufficient_data')
        inv = {e['file']: e for e in r['materials_inventory']}
        self.assertEqual(inv['curve.png']['kind'], 'image')
        self.assertEqual(inv['curve.png']['status'], 'unparsed')
        self.assertIn(inv['old.xls']['kind'], ('legacy_spreadsheet', 'unparsed', 'text_only'))
        hint_files = {h['file'] for h in r['conversion_hints']}
        self.assertIn('curve.png', hint_files)
        self.assertTrue(all(h['target'] == '/app/work/extracted/' for h in r['conversion_hints']))
        self.assertTrue(any('ocr-tool' in h['action'] for h in r['conversion_hints'] if h['file'] == 'curve.png'))
        self.assertTrue(any('curve.png' in str(x) for x in r['limitations'] + r['uncertainties']))
        self.assertTrue({sec: len(r['five_sections'][sec]) for sec in FIVE})
        chk = run_analyze('check', out / 'result.json', base / 'case.json')
        self.assertEqual(chk.returncode, 0, msg=chk.stdout[-500:])
        self.assertTrue(json.loads(chk.stdout)['ok'])

    def test_deterministic_rerun_and_tamper_detection(self):
        base = self.make_tmp()
        (base / 'case.json').write_text(json.dumps({'case_id': 'deterministic-fictional-501', 'inputs': ['data.csv']}), encoding='utf-8')
        vals = [round(2.0 + 0.15 * t + (3.0 if t == 8 else 0.0), 3) for t in range(14)]
        (base / 'data.csv').write_text('time_s,sample,signal\n' + NL.join('%d,S1,%s' % (t, v) for t, v in enumerate(vals)) + NL, encoding='utf-8')
        outs = []
        for tag in ('one', 'two'):
            out = base / ('out_' + tag)
            res = run_analyze('auto', '--case', base / 'case.json', '--outdir', out, '--workdir', base / ('work_' + tag))
            self.assertEqual(res.returncode, 0, msg=(res.stdout + res.stderr)[-400:])
            outs.append(out)
        b1 = (outs[0] / 'result.json').read_bytes()
        b2 = (outs[1] / 'result.json').read_bytes()
        self.assertEqual(b1, b2)
        self.assertEqual((outs[0] / 'report.md').read_bytes(), (outs[1] / 'report.md').read_bytes())
        r = read_json(outs[0] / 'result.json')
        self.assertTrue(r['anomalies'])
        a = r['anomalies'][0]
        tampered = json.loads(b1.decode('utf-8'))
        tampered['anomalies'][0]['y_raw'] = float(a['y_raw']) + 123.0
        tp = base / 'tampered.json'
        tp.write_text(json.dumps(tampered, ensure_ascii=False), encoding='utf-8')
        chk = run_analyze('check', tp, base / 'case.json')
        self.assertEqual(chk.returncode, 1)
        c = json.loads(chk.stdout)
        self.assertFalse(c['ok'])
        self.assertTrue(any('evidence_value_match' in e for e in c['errors']), msg=c['errors'])
        # removing a required section must also fail check
        tampered2 = json.loads(b1.decode('utf-8'))
        del tampered2['five_sections']
        tp2 = base / 'tampered2.json'
        tp2.write_text(json.dumps(tampered2, ensure_ascii=False), encoding='utf-8')
        chk2 = run_analyze('check', tp2, base / 'case.json')
        self.assertEqual(chk2.returncode, 1)
        self.assertFalse(json.loads(chk2.stdout)['ok'])

    def test_adaptive_performance_options_and_mk_subsampling(self):
        tables = []
        for k in range(120):
            rows = [{'x_index': t, 'y': float(t) + 0.1 * k, '_row': t + 1, '_data_index': t + 1} for t in range(40)]
            tables.append(T._table_from_dicts('bench_%d' % k, 'sheet', 'json', rows, ['x_index', 'y']))
        kept, roles, opts, est = AN.prepare_tables(tables, dict(E.DEFAULTS))
        self.assertEqual(len(kept), 120)
        self.assertGreater(est, 4000)
        self.assertLessEqual(opts['max_change_points'], 12)
        self.assertLessEqual(opts['max_slope_points'], 150)
        self.assertTrue(any(r.get('metrics') for r in roles))
        self.assertEqual(opts['max_mk_points'] if 'max_mk_points' in opts else 500, 500)
        self.assertEqual(E.merged_options({'max_mk_points': 50})['max_mk_points'], 50)
        series = {'series_id': 'S-X', 'source': 'x.csv', 'sheet': None, 'metric': 'y', 'base': 'y',
                  'x_column': 'x', 'x_kind': 'time', 'dims': {}, 'unit_original': None, 'unit_canonical': None,
                  'quantity': None, 'gaps': [],
                  'points': [{'x': float(i), 'y': float(i) + 0.2 * math.sin(i), 'row': i + 2} for i in range(120)]}
        out = E.analyze_series(series, E.merged_options({'max_mk_points': 40}))
        self.assertIn('subsampled', out['trend']['method'])
        self.assertIn('max_mk_points=40', out['trend']['method'])
        self.assertGreater(out['trend']['mk_S'], 0)
        out_full = E.analyze_series(series, E.merged_options({}))
        self.assertNotIn('subsampled', out_full['trend']['method'])

# ---------------------------------------------------------------------------
# v3 regression tests: factor/design comparisons, annotation links, input
# tolerance and scale behaviour (all fixtures below are fictional)
# ---------------------------------------------------------------------------
import contextlib  # noqa: E402


class FactorPipelineTests(SkillTestBase):
    def test_factor_level_difference_from_long_csv(self):
        base = self.make_tmp()
        lines = ['estimator,split,rmse']
        for s in range(6):
            a = round(1.00 + 0.01 * s + 0.002 * ((s * 3) % 3), 4)
            lines.append('est_a,%d,%.4f' % (s, a))
            lines.append('est_b,%d,%.4f' % (s, round(a + 0.10 + 0.003 * ((s * 2) % 3), 4)))
        (base / 'comparison.csv').write_text(NL.join(lines) + NL, encoding='utf-8')
        case = {'case_id': 'factor-level-fictional-601', 'inputs': ['comparison.csv'],
                'task': 'Compare the two estimators across splits and explain any anomalies.',
                'output_contract': {'fields': ['case_id', 'status', 'trends', 'factor_comparison', '实验方案', 'mystery_field']}}
        cp = base / 'case.json'
        cp.write_text(json.dumps(case, ensure_ascii=False), encoding='utf-8')
        out = base / 'out'
        res = run_analyze('auto', '--case', cp, '--outdir', out, '--workdir', base / 'work')
        self.assertEqual(res.returncode, 0, msg=(res.stdout + res.stderr)[-500:])
        r = read_json(out / 'result.json')
        fa = r['factor_analysis']
        self.assertEqual(fa['n_factors'], 1)
        self.assertEqual(fa['n_comparisons'], 1)
        self.assertEqual(fa['n_notable'], 1)
        self.assertEqual(fa['verdict_counts'].get('level_difference'), 1)
        fc = fa['comparisons_notable'][0]
        self.assertEqual(fc['dimension'], 'sample')
        self.assertEqual(fc['levels'], ['est_a', 'est_b'])
        self.assertEqual(fc['design'], 'shared_x_blocks')
        self.assertEqual(fc['n_blocks'], 6)
        self.assertTrue(-0.12 <= fc['median_diff'] <= -0.09, msg=fc['median_diff'])
        self.assertEqual(fc['verdict'], 'level_difference')
        self.assertLessEqual(fc['sign_test_p'], 0.05)
        summ = r['summary']
        self.assertEqual((summ['n_factors'], summ['n_factor_comparisons'], summ['n_factor_notable']), (1, 1, 1))
        f_ev = [e for e in r['evidence'] if e.get('kind') == 'factor_comparison']
        self.assertTrue(any(e.get('factor_id') == fc['id'] and e.get('verdict') == 'level_difference' for e in f_ev))
        trend_txt = ' '.join(r['five_sections']['结果趋势'])
        self.assertIn('因子/设计对比', trend_txt)
        self.assertIn(fc['id'], trend_txt)
        oc = r['output_contract']
        self.assertEqual(oc['fields_present'].get('factor_comparison'), 'factor_analysis')
        self.assertEqual(oc['fields_present'].get('实验方案'), 'experiment_plan')
        self.assertEqual(oc['missing_fields'], [])
        self.assertEqual(oc['filled_fields'].get('mystery_field'), 'generic_fallback')
        self.assertIn('factor_comparison', r)
        fb = r['mystery_field']
        for key in ('summary', 'five_sections', 'evidence_ids', 'factor_highlights', 'result_trends', 'result_anomalies'):
            self.assertIn(key, fb)
        self.assertTrue(fb['evidence_ids'])
        report = (out / 'report.md').read_text(encoding='utf-8')
        self.assertIn('## 15. 因子/设计对比摘要', report)
        self.assertIn(fc['id'], report)
        chk = run_analyze('check', out / 'result.json', cp)
        self.assertEqual(chk.returncode, 0, msg=chk.stdout[-500:])
        self.assertTrue(json.loads(chk.stdout)['ok'])

    def test_nested_json_block_outlier_and_anomaly_narrative(self):
        base = self.make_tmp()
        obj = {'results': {'est_a': {'rmse': [1.00, 1.01, 0.99, 1.00, 2.60]},
                           'est_b': {'rmse': [1.10, 1.11, 1.09, 1.10, 1.10]}}}
        (base / 'results.json').write_text(json.dumps(obj), encoding='utf-8')
        tabs, _notes = S.deep_json_tables(obj, 'results.json')
        self.assertEqual(len(tabs), 1)
        self.assertEqual(tabs[0]['sheet'], 'results')
        self.assertEqual(tabs[0]['columns'], ['estimator', 'split', 'rmse'])
        self.assertEqual(len(tabs[0]['rows']), 10)
        self.assertEqual({row['estimator'] for row in tabs[0]['rows']}, {'est_a', 'est_b'})
        self.assertTrue(all(isinstance(row['rmse'], (int, float)) for row in tabs[0]['rows']))
        case = {'case_id': 'factor-outlier-fictional-602', 'inputs': ['results.json'],
                'task': 'Compare estimators across splits and identify the anomalous split.',
                'output_contract': {'fields': ['case_id', 'status', 'trends', 'anomalies', 'factor_analysis', 'five_sections']}}
        cp = base / 'case.json'
        cp.write_text(json.dumps(case, ensure_ascii=False), encoding='utf-8')
        out = base / 'out'
        res = run_analyze('auto', '--case', cp, '--outdir', out, '--workdir', base / 'work')
        self.assertEqual(res.returncode, 0, msg=(res.stdout + res.stderr)[-500:])
        r = read_json(out / 'result.json')
        fa = r['factor_analysis']
        self.assertEqual(fa['n_notable'], 1)
        self.assertEqual(fa['verdict_counts'].get('block_specific_outlier'), 1)
        fc = fa['comparisons_notable'][0]
        self.assertEqual(fc['verdict'], 'block_specific_outlier')
        self.assertEqual(fc['n_blocks'], 5)
        blocks = fc.get('outlier_blocks') or []
        self.assertTrue(blocks)
        self.assertEqual(blocks[0]['x'], 5.0)
        self.assertAlmostEqual(blocks[0]['diff'], 1.5, places=6)
        self.assertTrue(blocks[0]['rows_a'] and blocks[0]['rows_b'])
        self.assertEqual(blocks[0]['rows_a'][0][0], 'results.json')
        anomaly_txt = ' '.join(r['five_sections']['异常点'])
        self.assertIn('区组特异离群', anomaly_txt)
        self.assertIn(fc['id'], anomaly_txt)
        f_ev = [e for e in r['evidence'] if e.get('kind') == 'factor_comparison']
        self.assertTrue(any(e.get('factor_id') == fc['id'] and e.get('verdict') == 'block_specific_outlier' for e in f_ev))
        chk = run_analyze('check', out / 'result.json', cp)
        self.assertEqual(chk.returncode, 0, msg=chk.stdout[-500:])
        self.assertTrue(json.loads(chk.stdout)['ok'])

# === end appended tests batch 119 ===

class AnnotationAndContractTests(SkillTestBase):
    def test_metadata_annotation_linking_and_json_schema_contract(self):
        base = self.make_tmp()
        meta = [['specimen_id', 'batch', 'thickness_mm']]
        for i in range(6):
            meta.append(['SP%02d' % i, 'B1' if i < 3 else 'B2', 1.0 + 0.1 * i])
        wide = [['time_s'] + ['c%02d' % i for i in range(1, 7)]]
        for t in range(8):
            row = [t]
            for i in range(6):
                row.append(round(10 + 2.0 * t + (3.0 if i >= 3 else 0.0) + 0.1 * i + 0.05 * ((t * 7 + i * 3) % 5), 4))
            wide.append(row)
        (base / 'workbook.xlsx').write_bytes(xlsx_sheets_bytes([('Metadata', meta), ('Wide', wide)]))
        case = {'case_id': 'meta-contract-fictional-603', 'inputs': ['workbook.xlsx'],
                'task': 'Analyse workbook.xlsx; the Metadata sheet describes specimens in the Wide sheet.',
                'output_contract': {'type': 'object', 'required': ['case_id', 'factor_analysis', 'annotation_links'],
                                    'properties': {'case_id': {'type': 'string'}, 'factor_analysis': {'type': 'object'},
                                                   'annotation_links': {'type': 'object'}, '实验方案': {'type': 'object'},
                                                   'notes_summary': {'type': 'string'}}}}
        cp = base / 'case.json'
        cp.write_text(json.dumps(case, ensure_ascii=False), encoding='utf-8')
        out = base / 'out'
        res = run_analyze('auto', '--case', cp, '--outdir', out, '--workdir', base / 'work')
        self.assertEqual(res.returncode, 0, msg=(res.stdout + res.stderr)[-500:])
        r = read_json(out / 'result.json')
        al = r['annotation_links']
        self.assertEqual(al['n_metadata_tables'], 1)
        self.assertEqual(al['n_linked'], 6)
        link = al['links'][0]
        self.assertEqual(link['metadata_sheet'], 'Metadata')
        self.assertEqual(link['method'], 'numeric-suffix')
        self.assertEqual(link['n_linked'], 6)
        self.assertTrue(any(str(f).startswith('batch') for f in link['fields_added']))
        inv = {e['sheet']: e for e in r['data_inventory'] if e.get('sheet')}
        self.assertTrue(inv['Metadata'].get('annotation'))
        self.assertFalse(inv['Wide'].get('annotation'))
        summ = r['summary']
        self.assertEqual(summ['n_annotation_tables'], 1)
        self.assertEqual(summ['n_metadata_linked'], 6)
        fa = r['factor_analysis']
        self.assertGreaterEqual(fa['n_comparisons'], 1)
        batch_cmp = [c for c in fa['comparisons'] if c.get('dimension') == 'batch']
        self.assertTrue(batch_cmp)
        bc = batch_cmp[0]
        self.assertEqual(bc['levels'], ['B1', 'B2'])
        self.assertEqual(bc['design'], 'wide_columns_shared_x')
        self.assertEqual(bc['verdict'], 'level_difference')
        oc = r['output_contract']
        self.assertEqual(oc['missing_fields'], [])
        self.assertEqual(oc['fields_present'].get('annotation_links'), 'annotation_links')
        self.assertEqual(oc['fields_present'].get('实验方案'), 'experiment_plan')
        self.assertIn('case_id', oc['required_fields'])
        self.assertIn('实验方案', oc['required_fields'])
        report = (out / 'report.md').read_text(encoding='utf-8')
        self.assertIn('## 15. 因子/设计对比摘要', report)
        chk = run_analyze('check', out / 'result.json', cp)
        self.assertEqual(chk.returncode, 0, msg=chk.stdout[-500:])
        self.assertTrue(json.loads(chk.stdout)['ok'])

    def test_contract_shapes_and_context_aware_percent_units(self):
        self.assertEqual(
            S._contract_from_value({'fields': [{'name': 'case_id', 'required': True}, {'name': 'trends'}, {'name': '实验方案'}]}),
            ['case_id', 'trends', '实验方案'])
        self.assertEqual(
            S._contract_from_value({'type': 'object', 'required': ['case_id', 'five_sections'],
                                    'properties': {'case_id': {'type': 'string'}, 'five_sections': {'type': 'object'},
                                                   'factor_analysis': {'type': 'object'}, '实验方案': {'type': 'object'}}}),
            ['case_id', 'five_sections', 'factor_analysis', '实验方案'])
        self.assertEqual(S._contract_from_value('case_id, status, trends, 实验方案'), ['case_id', 'status', 'trends', '实验方案'])
        self.assertEqual(S._contract_from_value(['case_id', 'status', 'factor_comparison']),
                         ['case_id', 'status', 'factor_comparison'])
        base = self.make_tmp()
        case = {'case_id': 'contract-shape-fictional-604', 'inputs': [],
                'output_contract': {'outputs': [{'name': 'case_id', 'required': True}, {'name': 'trends'}, {'name': '因子对比'}]}}
        cp = base / 'case.json'
        cp.write_text(json.dumps(case, ensure_ascii=False), encoding='utf-8')
        info = S.extract_case_info(case, cp)
        self.assertEqual(info['contract_fields'], ['case_id', 'trends', '因子对比'])
        # '%' stays percent on generic columns but remains strain percent on strain columns
        u_rec = T.resolve_unit('%', 'recovery')
        self.assertEqual((u_rec['quantity'], u_rec['factor']), ('percent', 1.0))
        u_strain = T.resolve_unit('%', 'strain')
        self.assertEqual((u_strain['quantity'], u_strain['factor']), ('strain', 10000.0))
        self.assertEqual(T.split_header('strain (%)')[1]['factor'], 10000.0)
        self.assertEqual(T.split_header('recovery (%)')[1]['factor'], 1.0)
        lines = ['time_s,sample,recovery (%)']
        for t in range(10):
            lines.append('%d,S1,%.2f' % (t, 95.0 + 0.2 * t + (3.0 if t == 6 else 0.0)))
        cbase = self.make_tmp()
        (cbase / 'recovery.csv').write_text(NL.join(lines) + NL, encoding='utf-8')
        case2 = {'case_id': 'percent-fictional-605', 'inputs': ['recovery.csv'],
                 'output_contract': {'fields': ['case_id', 'status', 'trends', 'anomalies']}}
        cp2 = cbase / 'case_percent.json'
        cp2.write_text(json.dumps(case2), encoding='utf-8')
        out = cbase / 'out'
        res = run_analyze('auto', '--case', cp2, '--outdir', out, '--workdir', cbase / 'work')
        self.assertEqual(res.returncode, 0, msg=(res.stdout + res.stderr)[-500:])
        r = read_json(out / 'result.json')
        self.assertTrue(r['trends'])
        tr = r['trends'][0]
        self.assertEqual(tr['quantity'], 'percent')
        self.assertEqual(tr['unit_canonical'], 'percent')
        self.assertEqual(tr['unit_original'], '%')
        self.assertTrue(r['anomalies'])
        raw_vals = [float(a['y_raw']) for a in r['anomalies'] if a.get('y_raw') is not None]
        self.assertTrue(raw_vals)
        self.assertTrue(all(90.0 <= v <= 110.0 for v in raw_vals), msg=raw_vals)
        self.assertLess((out / 'result.json').stat().st_size, 200000)

# === end appended tests batch 120 ===

class ParsingAndScaleTests(SkillTestBase):
    def test_stacked_xlsx_split_and_single_value_flag_suppression(self):
        xbase = self.make_tmp()
        stack = [['Fictional stacked sheet title'],
                 ['time_s', 'sample', 'signal_mV'],
                 [0, 'S1', 1.0], [1, 'S1', 1.2], [2, 'S1', 1.5],
                 [],
                 ['estimator', 'split', 'rmse'],
                 ['est_a', 0, 1.00], ['est_a', 1, 1.01], ['est_b', 0, 1.10], ['est_b', 1, 1.11],
                 [],
                 ['specimen_id', 'batch', 'thickness_mm'],
                 ['SP01', 'B1', 1.0], ['SP02', 'B1', 1.1], ['SP03', 'B2', 1.2]]
        book = xbase / 'stacked.xlsx'
        book.write_bytes(xlsx_sheets_bytes([('All', stack)]))
        m = S.read_material(book)
        self.assertIsNone(m.get('error'))
        self.assertEqual([t['sheet'] for t in m['tables']], ['All', 'All#2', 'All#3'])
        got = {t['sheet']: t for t in m['tables']}
        self.assertEqual(got['All']['columns'], ['time_s', 'sample', 'signal_mV'])
        self.assertEqual(got['All#2']['columns'], ['estimator', 'split', 'rmse'])
        self.assertEqual(got['All#3']['columns'], ['specimen_id', 'batch', 'thickness_mm'])
        self.assertEqual([len(got[k]['rows']) for k in ('All', 'All#2', 'All#3')], [3, 4, 3])
        self.assertEqual([got[k]['header_line'] for k in ('All', 'All#2', 'All#3')], [2, 7, 13])
        self.assertTrue(any('stacked table #2' in n for n in got['All#2'].get('notes', [])))
        # one reading per sample: one scope flag instead of a flood of per-group shortfall flags
        base = self.make_tmp()
        lines = ['sample,group,score']
        for i in range(6):
            lines.append('S%02d,ctrl,%.3f' % (i, 10 + 0.5 * i + 0.05 * ((i * 7) % 3)))
            lines.append('S%02d,trt,%.3f' % (i, 12.0 + 0.5 * i + 0.05 * ((i * 5) % 3)))
        (base / 'scores.csv').write_text(NL.join(lines) + NL, encoding='utf-8')
        case = {'case_id': 'single-value-fictional-606', 'inputs': ['scores.csv'],
                'task': 'Compare the two groups across paired samples.',
                'output_contract': {'fields': ['case_id', 'status', 'factor_analysis', 'five_sections']}}
        cp = base / 'case.json'
        cp.write_text(json.dumps(case, ensure_ascii=False), encoding='utf-8')
        out = base / 'out'
        res = run_analyze('auto', '--case', cp, '--outdir', out, '--workdir', base / 'work')
        self.assertEqual(res.returncode, 0, msg=(res.stdout + res.stderr)[-500:])
        r = read_json(out / 'result.json')
        self.assertEqual(r['status'], 'complete')
        self.assertEqual(r['summary']['n_tab_groups'], 12)
        self.assertEqual(r['summary']['n_quality_flags'], 1)
        flags = [f.get('flag') for f in r['data_quality']['flags']]
        self.assertEqual(flags, ['single_value_per_sample'])
        fa = r['factor_analysis']
        self.assertEqual((fa['n_factors'], fa['n_comparisons'], fa['n_notable']), (1, 1, 1))
        fc = fa['comparisons_notable'][0]
        self.assertEqual(fc['levels'], ['ctrl', 'trt'])
        self.assertEqual(fc['design'], 'paired_blocks_categorical')
        self.assertEqual(fc['n_blocks'], 6)
        self.assertEqual(fc['verdict'], 'level_difference')
        self.assertEqual(r['output_contract']['missing_fields'], [])
        self.assertLess((out / 'result.json').stat().st_size, 150000)
        chk = run_analyze('check', out / 'result.json', cp)
        self.assertEqual(chk.returncode, 0, msg=chk.stdout[-500:])
        self.assertTrue(json.loads(chk.stdout)['ok'])

    def test_discovery_not_truncated_beyond_180(self):
        base = self.make_tmp()
        inp = base / 'inputs'
        tr = inp / 'traces'
        tr.mkdir(parents=True)
        for k in range(190):
            (tr / ('trace_%03d.csv' % k)).write_text('x,y' + NL + '0,1.0' + NL + '1,2.0' + NL, encoding='utf-8')
        cp = base / 'case.json'
        cp.write_text('{}', encoding='utf-8')
        found = S.discover_files({'referenced': []}, cp, extra_dirs=[str(inp)])
        names = [p.name for p in found if p.name.startswith('trace_')]
        self.assertEqual(len(names), 190)
        self.assertIn('trace_189.csv', names)
        self.assertEqual(len(set(names)), 190)
        capped = S.discover_files({'referenced': []}, cp, extra_dirs=[str(inp)], limit=50)
        self.assertEqual(len(capped), 50)

# === end appended tests batch 121 ===

class ZeroArgFactorTests(SkillTestBase):
    def test_zero_arg_flow_with_nested_factor_case_and_utf8_stdout(self):
        base = self.make_tmp()
        inp = base / 'input_sim'
        inp.mkdir()
        obj = {'results': {'est_a': {'rmse': [1.00, 1.01, 0.99, 1.00, 2.60]},
                           'est_b': {'rmse': [1.10, 1.11, 1.09, 1.10, 1.10]}}}
        (inp / 'results.json').write_text(json.dumps(obj), encoding='utf-8')
        case = {'case_id': 'zero-factor-fictional-701', 'inputs': ['results.json'],
                'output_contract': {'fields': ['case_id', 'status', 'trends', 'factor_comparison', 'five_sections']}}
        cp = inp / 'case.json'
        cp.write_text(json.dumps(case, ensure_ascii=False), encoding='utf-8')
        old = (AN.DEFAULT_CASE_CANDIDATES, AN.DEFAULT_OUTDIR, AN.DEFAULT_WORKDIR)
        buf = io.StringIO()
        try:
            AN.DEFAULT_CASE_CANDIDATES = (str(cp),)
            AN.DEFAULT_OUTDIR = str(base / 'app_out')
            AN.DEFAULT_WORKDIR = str(base / 'app_work')
            with contextlib.redirect_stdout(buf):
                rc = AN.main([])
        finally:
            AN.DEFAULT_CASE_CANDIDATES, AN.DEFAULT_OUTDIR, AN.DEFAULT_WORKDIR = old
        self.assertEqual(rc, 0, msg=buf.getvalue()[-500:])
        summ = json.loads(buf.getvalue())
        self.assertTrue(summ['ok'])
        self.assertEqual(summ['case_id'], 'zero-factor-fictional-701')
        self.assertEqual(summ['n_factors'], 1)
        self.assertEqual(summ['n_factor_comparisons'], 1)
        self.assertEqual(summ['n_factor_notable'], 1)
        self.assertEqual(summ['contract_missing'], [])
        out = base / 'app_out'
        r = read_json(out / 'result.json')
        self.assertEqual(r['factor_analysis']['verdict_counts'].get('block_specific_outlier'), 1)
        self.assertIn('factor_comparison', r)
        self.assertEqual(r['output_contract']['missing_fields'], [])
        self.assertTrue(r['five_sections'])
        chk = run_analyze('check', out / 'result.json', cp)
        self.assertEqual(chk.returncode, 0, msg=chk.stdout[-500:])
        self.assertTrue(json.loads(chk.stdout)['ok'])

# === end appended tests batch 122 ===


class OutputBudgetTests(SkillTestBase):
    def _stress_inputs(self, base):
        inp = base / 'inputs'
        inp.mkdir(parents=True, exist_ok=True)
        for k in range(36):
            lines = ['time_s,sample,batch,channel,signal_mV,strain_ue']
            for t in range(16):
                sig = 10.0 + 0.8 * t + 0.4 * math.sin(1.3 * t + k)
                strain = 5.0 + 0.3 * t + 0.2 * math.cos(0.9 * t + k)
                if k % 3 == 0 and t == 6:
                    sig += 45.0
                if k % 5 == 0 and t == 11:
                    strain += 18.0
                lines.append('%d,S%d,B%d,CH%02d,%.3f,%.3f' % (t, k % 4 + 1, k % 2 + 1, k, sig, strain))
            (inp / ('channel_%02d.csv' % k)).write_text(NL.join(lines) + NL, encoding='utf-8')
        obj = {'description': 'Fictional calibration stress input for output-budget tests.', 'results': {}}
        for e in range(4):
            vals = [round(1.0 + 0.05 * e + 0.01 * s, 3) for s in range(9)]
            if e == 1:
                vals[-1] = 2.4
            obj['results']['est_%d' % e] = {'rmse': vals}
        (inp / 'results.json').write_text(json.dumps(obj), encoding='utf-8')
        case = {'case_id': 'budget-stress-fictional-901',
                'title': 'Fictional multi-file stress case for output budget',
                'task': 'Explain the fictional channel traces in the 36 CSV files and the nested results.json; five sections required.',
                'inputs': ['channel_%02d.csv' % k for k in range(36)] + ['results.json'],
                'output_contract': {'fields': ['case_id', 'status', 'trends', 'anomalies', 'possible_causes', 'review_steps',
                                                'follow_up_experiments', 'experiment_plan', 'basis_and_risks',
                                                'confirmation_items', 'five_sections', 'factor_comparison']}}
        cp = base / 'case.json'
        cp.write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding='utf-8')
        return cp, inp

    def _assert_budget_invariants(self, r, out, budget):
        self.assertLessEqual((out / 'result.json').stat().st_size, budget)
        self.assertLessEqual((out / 'report.md').stat().st_size, 70000)
        self.assertLessEqual((out / 'evidence.json').stat().st_size, 40000)
        ob = r['output_budget']
        self.assertEqual(ob['result_budget_bytes'], budget)
        self.assertEqual(ob['report_budget_bytes'], 70000)
        self.assertEqual(ob['evidence_budget_bytes'], 40000)
        self.assertTrue(ob['truncated'])
        self.assertTrue(ob['steps'])
        self.assertTrue(ob['omitted'])
        s = r['summary']
        self.assertEqual(s['n_anomalies'], len(r['anomalies']))
        self.assertEqual(s['n_clusters'], len(r['clusters']))
        self.assertEqual(s['n_cause_candidates'], len(r['cause_candidates']))
        self.assertEqual(s['n_review_steps'], len(r['review_steps']))
        self.assertEqual(s['n_next_experiments'], len(r['next_experiments']))
        self.assertEqual(r['possible_causes'], r['cause_candidates'])
        self.assertEqual(r['follow_up_experiments'], r['next_experiments'])
        self.assertEqual(r['change_records'], r['change_log'])
        aids = {a['id'] for a in r['anomalies']}
        for a in r['anomalies']:
            self.assertIsInstance(a.get('attribution'), dict)
            self.assertTrue(a['attribution'].get('label'))
            self.assertTrue(a.get('source'))
            self.assertNotIn(a.get('row'), (None, ''))
            self.assertTrue(a.get('metric'))
        cids = {c['id'] for c in r['cause_candidates']}
        stepped = {st.get('cause_id') for st in r['review_steps']}
        self.assertTrue(cids <= stepped)
        for c in r['cause_candidates']:
            self.assertTrue(c.get('support'))
            self.assertIsInstance(c.get('against'), list)
            self.assertTrue(c.get('confound_risk'))
            self.assertTrue(c.get('requires_expert_confirmation'))
            for ref in c.get('target_anomalies') or []:
                self.assertIn(ref, aids)
        self.assertTrue(any('预算' in str(x) or 'budget' in str(x).lower() for x in r['limitations']))
        self.assertTrue(any(isinstance(u, dict) and u.get('topic') == 'output_truncation' for u in r['uncertainties']))

    def test_multi_file_stress_stays_within_budget(self):
        base = self.make_tmp()
        cp, inp = self._stress_inputs(base)
        out = base / 'out'
        res = run_analyze('auto', '--case', cp, '--outdir', out, '--workdir', base / 'work')
        self.assertEqual(res.returncode, 0, msg=(res.stdout + res.stderr)[-600:])
        self.assertLessEqual(len(res.stdout.encode('utf-8')), 4000)
        summ = json.loads(res.stdout)
        self.assertTrue(summ['ok'])
        self.assertTrue(summ['output_budget']['truncated'])
        self.assertEqual(summ['output_budget']['result_budget_bytes'], 120000)
        self.assertLessEqual(summ['output_budget']['result_bytes'], 120000)
        r = read_json(out / 'result.json')
        self.assertEqual(r['output_contract']['missing_fields'], [])
        self.assertTrue(all(r['five_sections'].get(sec) for sec in FIVE))
        self._assert_budget_invariants(r, out, 120000)
        chk = run_analyze('check', out / 'result.json', cp, '--extra-dir', inp)
        self.assertEqual(chk.returncode, 0, msg=chk.stdout[-600:])
        cj = json.loads(chk.stdout)
        self.assertTrue(cj['ok'])
        self.assertTrue(cj['stats']['truncated'])
        self.assertTrue(any(c['name'] == 'output_within_budget' and c['ok'] for c in cj['checks']))
        # deterministic bytes on rerun
        out2 = base / 'out2'
        res2 = run_analyze('auto', '--case', cp, '--outdir', out2, '--workdir', base / 'work2')
        self.assertEqual(res2.returncode, 0, msg=(res2.stdout + res2.stderr)[-400:])
        for rel in ('result.json', 'report.md', 'evidence.json'):
            self.assertEqual((out / rel).read_bytes(), (out2 / rel).read_bytes(), msg=rel)
        # a tighter custom budget is honored and the result still verifies
        out3 = base / 'out3'
        res3 = run_analyze('auto', '--case', cp, '--outdir', out3, '--workdir', base / 'work3', '--max-bytes', '60000')
        self.assertEqual(res3.returncode, 0, msg=(res3.stdout + res3.stderr)[-400:])
        r3 = read_json(out3 / 'result.json')
        self._assert_budget_invariants(r3, out3, 60000)
        chk3 = run_analyze('check', out3 / 'result.json', cp)
        self.assertEqual(chk3.returncode, 0, msg=chk3.stdout[-600:])
        self.assertTrue(json.loads(chk3.stdout)['ok'])

    def test_small_case_not_truncated_and_report_cap(self):
        base = self.make_tmp()
        vals = [round(1.0 + 0.2 * t + (2.5 if t == 5 else 0.0), 2) for t in range(10)]
        (base / 'data.csv').write_text('time_s,sample,signal\n' + NL.join('%d,S1,%.2f' % (t, v) for t, v in enumerate(vals)) + NL, encoding='utf-8')
        cp = base / 'case.json'
        cp.write_text(json.dumps({'case_id': 'budget-small-fictional-902', 'inputs': ['data.csv'],
                                  'output_contract': {'fields': ['case_id', 'status', 'five_sections']}}), encoding='utf-8')
        out = base / 'out'
        res = run_analyze('auto', '--case', cp, '--outdir', out, '--workdir', base / 'work')
        self.assertEqual(res.returncode, 0, msg=(res.stdout + res.stderr)[-500:])
        self.assertLessEqual(len(res.stdout.encode('utf-8')), 3000)
        r = read_json(out / 'result.json')
        ob = r['output_budget']
        self.assertFalse(ob['truncated'])
        self.assertEqual(ob['steps'], [])
        self.assertEqual(ob['omitted'], {})
        self.assertLessEqual((out / 'result.json').stat().st_size, 120000)
        self.assertEqual(r['possible_causes'], r['cause_candidates'])
        self.assertEqual(r['follow_up_experiments'], r['next_experiments'])
        chk = run_analyze('check', out / 'result.json', cp)
        self.assertEqual(chk.returncode, 0, msg=chk.stdout[-500:])
        self.assertTrue(json.loads(chk.stdout)['ok'])
        out2 = base / 'out_cap'
        res2 = run_analyze('auto', '--case', cp, '--outdir', out2, '--workdir', base / 'work_cap', '--max-report-bytes', '3000')
        self.assertEqual(res2.returncode, 0, msg=(res2.stdout + res2.stderr)[-400:])
        rep = (out2 / 'report.md').read_text('utf-8')
        self.assertLessEqual((out2 / 'report.md').stat().st_size, 3000)
        self.assertIn('报告超过输出预算', rep)
        r2 = read_json(out2 / 'result.json')
        self.assertEqual(r2['output_budget']['report_budget_bytes'], 3000)
        self.assertFalse(r2['output_budget']['truncated'])

# === end appended tests batch 131 ===


class WideTableAndPeerV5Tests(SkillTestBase):
    def _run(self, files, extra=None):
        d, cp = self.make_case(files, extra)
        out = d / 'out'
        res = run_analyze('auto', '--case', cp, '--outdir', out, '--workdir', d / 'work')
        self.assertEqual(res.returncode, 0, msg=(res.stdout + res.stderr)[-500:])
        r = read_json(out / 'result.json')
        chk = run_analyze('check', out / 'result.json', cp)
        self.assertEqual(chk.returncode, 0, msg=chk.stdout[-500:])
        self.assertTrue(json.loads(chk.stdout)['ok'])
        return r, out, cp

    def test_wide_table_role_detection_and_series(self):
        header = 'disp_mm,' + ','.join('trace_%03d' % k for k in range(1, 9))
        rows = []
        for i in range(12):
            cells = ['%.4f' % (5.0 * i + 0.3 * k + wobble(i, k)) for k in range(1, 9)]
            rows.append(['%.2f' % (0.5 * i)] + cells)
        r, out, cp = self._run({'bending.csv': csv_text(header, rows)})
        s = r['summary']
        self.assertEqual(s['n_tables'], 1)
        self.assertEqual(s['n_metrics'], 8)
        self.assertEqual(s['n_series_total'], 8)
        self.assertEqual(s['n_series_analysed'], 8)
        self.assertEqual(s['n_tab_groups'], 0)
        self.assertEqual(s['n_series_outlier_groups'], 1)
        self.assertEqual(s['n_series_outliers'], 0)
        cm = r['column_mapping'][0]
        self.assertEqual(cm['roles']['time'], 'disp_mm')
        self.assertIsNone(cm['roles']['sample'])
        self.assertEqual([m['column'] for m in cm['metrics']], ['trace_%03d' % k for k in range(1, 9)])
        self.assertEqual(cm.get('other_columns'), [])
        # wide treatment table: numeric columns stay metrics, time_s is the axis
        header = 'time_s,control,treatment_low,treatment_high'
        rows = [['%.1f' % (0.5 * i), '%.3f' % (1 + 0.1 * i + wobble(i)), '%.3f' % (2 + 0.25 * i + wobble(i, 1)),
                 '%.3f' % (3 + 0.4 * i + wobble(i, 2))] for i in range(12)]
        r2, _, _ = self._run({'runs.csv': csv_text(header, rows)})
        self.assertEqual(r2['summary']['n_metrics'], 3)
        self.assertEqual(r2['summary']['n_series_analysed'], 3)
        self.assertEqual(r2['summary']['n_tab_groups'], 0)
        cm2 = r2['column_mapping'][0]
        self.assertEqual(cm2['roles']['time'], 'time_s')
        self.assertIsNone(cm2['roles']['sample'])
        self.assertEqual([m['column'] for m in cm2['metrics']], ['control', 'treatment_low', 'treatment_high'])
        self.assertEqual(cm2.get('other_columns'), [])

    def test_deep_json_trace_flattening(self):
        xs = list(range(1, 21))
        obj = {'x': xs, 'traces': {'trace_%02d' % k: [round(4.0 * i + 0.5 * k + wobble(i, k), 3) for i in xs]
                                   for k in range(1, 7)}}
        r, _, _ = self._run({'traces.json': json.dumps(obj)})
        s = r['summary']
        self.assertEqual(s['n_tables'], 1)
        self.assertEqual(s['n_metrics'], 6)
        self.assertEqual(s['n_series_total'], 6)
        self.assertEqual(s['n_series_analysed'], 6)
        cm = r['column_mapping'][0]
        self.assertEqual(cm['roles']['time'], 'x')
        self.assertEqual([m['column'] for m in cm['metrics']], ['trace_%02d' % k for k in range(1, 7)])
        self.assertEqual(cm.get('other_columns'), [])
        # list of trace records with x/y arrays flattens to one long table with metadata dims
        recs = []
        for est, sp, gain in (('ols', 'A', 1.0), ('ridge', 'A', 1.05), ('ols', 'B', 1.1), ('ridge', 'B', 1.15)):
            gx = [0, 1, 2, 3, 4]
            recs.append({'estimator': est, 'split': sp, 'x': gx,
                         'y': [round(gain * (1 + 0.5 * x) + wobble(x), 3) for x in gx]})
        r2, _, _ = self._run({'runs.json': json.dumps({'runs': recs})})
        s2 = r2['summary']
        self.assertEqual(s2['n_tables'], 1)
        self.assertEqual(s2['n_metrics'], 1)
        self.assertEqual(s2['n_series_total'], 4)
        self.assertEqual(s2['n_series_analysed'], 4)
        cm2 = r2['column_mapping'][0]
        self.assertEqual(cm2['roles']['time'], 'x')
        self.assertEqual(cm2['roles']['sample'], 'estimator')
        self.assertEqual(cm2['roles']['group'], 'split')
        self.assertEqual([m['column'] for m in cm2['metrics']], ['y'])
        self.assertEqual(cm2.get('other_columns'), [])

    def test_series_peer_outlier_screening(self):
        header = 'disp_mm,' + ','.join('trace_%03d' % k for k in range(1, 11))
        rows = []
        for i in range(30):
            vals = ['%.4f' % ((16.0 if k == 7 else 10.0) * i + 0.3 * k + wobble(i, k)) for k in range(1, 11)]
            rows.append(['%.2f' % (0.5 * i)] + vals)
        r, out, cp = self._run({'bending.csv': csv_text(header, rows)})
        s = r['summary']
        self.assertEqual(s['n_series_outlier_groups'], 1)
        so = r['series_outliers']
        self.assertTrue(so)
        self.assertEqual(s['n_series_outliers'], len(so))
        self.assertTrue(all(x['kind'] == 'series_peer' for x in so))
        top = so[0]
        self.assertEqual(top['metric'], 'trace_007')
        self.assertEqual(top['series_id'], 'S-007')
        self.assertEqual(top['peer_group'], 'bending.csv/trace')
        self.assertEqual(top['n_peers'], 10)
        self.assertEqual(top['x_column'], 'disp_mm')
        self.assertEqual(top['severity'], 'high')
        self.assertEqual(top['features']['peak_row'], 31)
        self.assertEqual(top['n_flags'], len(top['flags']))
        self.assertEqual(s['n_series_outliers'], 1)
        self.assertTrue(all(f.get('rel_gap', 0) >= 0.10 for f in top['flags']))
        feats = [f['feature'] for f in top['flags']]
        self.assertIn('peak_y', feats)
        self.assertIn('median_y', feats)
        self.assertNotIn('series_peer', [a.get('kind') for a in r['anomalies']])
        fs = r['five_sections']
        self.assertIn('整曲线同侪离群', json.dumps(fs['异常点'], ensure_ascii=False))
        self.assertIn('同侪离群曲线复核', json.dumps(fs['复核步骤'], ensure_ascii=False))
        self.assertTrue(any(u.get('topic') == 'series_peer_outliers' for u in r['uncertainties']))
        self.assertTrue(any('同侪' in str(x) for x in r['limitations']))
        self.assertIn('peer_screen', [c.get('step') for c in r['change_log']])
        self.assertEqual(read_json(out / 'result.json')['series_outliers'][0]['metric'], 'trace_007')

    def test_change_point_narrative_and_review_row_refs(self):
        vals = [round(1.0 + 0.2 * t + (8.0 if t >= 9 else 0.0) + wobble(t), 3) for t in range(18)]
        rows = [[t, 'S1', '%.3f' % v] for t, v in enumerate(vals)]
        r, _, _ = self._run({'d.csv': csv_text('time_s,sample,signal', rows)})
        fs = r['five_sections']
        trends = json.dumps(fs['结果趋势'], ensure_ascii=False)
        self.assertIn('外推差', trends)
        self.assertIn('中位数差', trends)
        self.assertIn('拐点', trends)
        self.assertNotIn('[[', json.dumps(fs, ensure_ascii=False))
        self.assertIn(' 第 ', json.dumps(fs['复核步骤'], ensure_ascii=False))



class NoiseFloorAndRoleGuardV6Tests(SkillTestBase):
    def _run(self, files, extra=None):
        d, cp = self.make_case(files, extra)
        out = d / 'out'
        res = run_analyze('auto', '--case', cp, '--outdir', out, '--workdir', d / 'work')
        self.assertEqual(res.returncode, 0, msg=(res.stdout + res.stderr)[-500:])
        r = read_json(out / 'result.json')
        chk = run_analyze('check', out / 'result.json', cp)
        self.assertEqual(chk.returncode, 0, msg=chk.stdout[-500:])
        self.assertTrue(json.loads(chk.stdout)['ok'])
        return r, out, cp

    def test_near_zero_noise_series_not_flagged(self):
        rows = [['%.2f' % (0.25 * i), '%.4f' % (0.02 + 0.001 * i), '%.4f' % (0.8 + 0.1 * math.log(i + 1))]
                for i in range(1, 9)]
        r, _, _ = self._run({'assay.csv': csv_text('Concentration (ug/mL),SD,Mean', rows)})
        s = r['summary']
        self.assertEqual(s['n_metrics'], 2)
        self.assertEqual(s['n_series_analysed'], 2)
        self.assertEqual(r['anomalies'], [])
        self.assertNotIn('R08_CHANGE_POINT', [c['rule'] for c in r['cause_candidates']])
        by_metric = {t['metric']: t for t in r['trends']}
        sd = by_metric['SD']
        self.assertTrue(sd['stats']['scale_zero'])
        self.assertFalse(sd['change_point']['significant'])
        self.assertEqual(sd['change_point']['z'], 0.0)
        self.assertEqual(sd['change_point']['p_value'], 1.0)
        mean = by_metric['Mean']
        self.assertFalse(mean['change_point']['significant'])
        self.assertGreater(mean['change_point']['p_value'], 0.05)
        # a real spike on an otherwise noise-free linear series is still detected
        line = [['%d' % (t + 1), '5.0' if t == 7 else '%.4f' % (0.5 + 0.1 * t)] for t in range(12)]
        r2, _, _ = self._run({'spike.csv': csv_text('time_s,value', line)})
        self.assertTrue(r2['anomalies'])
        self.assertTrue(any(abs(a.get('modified_z') or 0) > 3.5 for a in r2['anomalies']))
        self.assertEqual(r2['anomalies'][0]['row'], 9)

    def test_dimension_table_does_not_hijack_first_metric_as_axis(self):
        header = 'Sample,' + ','.join('trace_%03d' % k for k in range(1, 5))
        rows = [['S%02d' % i] + ['%.3f' % (8.0 * i + 0.4 * k + wobble(i, k)) for k in range(1, 5)]
                for i in range(20)]
        r, _, _ = self._run({'samples.csv': csv_text(header, rows)})
        cm = r['column_mapping'][0]
        self.assertIsNone(cm['roles']['time'])
        self.assertEqual(cm['roles']['sample'], 'Sample')
        self.assertEqual([m['column'] for m in cm['metrics']], ['trace_001', 'trace_002', 'trace_003', 'trace_004'])
        self.assertEqual(r['summary']['n_metrics'], 4)
