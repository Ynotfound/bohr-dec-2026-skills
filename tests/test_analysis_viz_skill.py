"""Tests for the analysis-viz skill (vizkit).

Offline, standard-library only, deterministic research-data visualization.
Run from the repository root:

    python -B -m unittest discover -s tests -p test_analysis_viz_skill.py -v
"""
import hashlib
import json
import math
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import date, timedelta

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
SKILL_DIR = os.path.join(REPO, 'skills', 'analysis-viz')
SCRIPTS = os.path.join(SKILL_DIR, 'scripts')
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import vk_io
import vk_style as S
import vk_plan
import vk_chart
import vk_check
import vk_stats
import vizkit


def write_text(path, text):
    d = os.path.dirname(path)
    if d and not os.path.isdir(d):
        os.makedirs(d)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
    return path


def write_csv(path, lines):
    return write_text(path, '\n'.join(lines) + '\n')


def read_bytes(path):
    with open(path, 'rb') as f:
        return f.read()


def read_json(path):
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)


def make_table(base_dir, name, lines):
    path = write_csv(os.path.join(base_dir, name), lines)
    header, rows, note = vk_io.load_delimited(path)
    return {'source': {'path': name}, 'display': name, 'header': header, 'rows': rows, 'note': note, 'profile': vk_io.profile_table(header, rows)}


class TestIO(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='viz_io_')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_missing_tokens(self):
        for tok in ('', '  ', 'NA', 'n/a', 'NaN', 'null', 'None', '-', '--', '?', '.', 'inf', 'ND'):
            self.assertTrue(vk_io.is_missing(tok), tok)
        for tok in ('0', 'NAx', 'nan1', '1e3'):
            self.assertFalse(vk_io.is_missing(tok), tok)
        self.assertTrue(vk_io.is_missing(None))

    def test_parse_number(self):
        self.assertEqual(vk_io.parse_number('1,234.5'), 1234.5)
        self.assertEqual(vk_io.parse_number('  42 '), 42.0)
        self.assertEqual(vk_io.parse_number('1.5e3'), 1500.0)
        self.assertEqual(vk_io.parse_number('12.5%'), 12.5)
        self.assertEqual(vk_io.parse_number('7.5 (mg/L)'), 7.5)
        self.assertIsNone(vk_io.parse_number('7.5 mg/L'))
        self.assertIsNone(vk_io.parse_number('<0.01'))
        self.assertIsNone(vk_io.parse_number('NA'))
        self.assertIsNone(vk_io.parse_number('abc'))
        self.assertIsNone(vk_io.parse_number(float('nan')))
        self.assertEqual(vk_io.parse_number(3), 3.0)
        self.assertIsNone(vk_io.parse_number(True))

    def test_split_unit(self):
        self.assertEqual(vk_io.split_unit('capacity (mAh)'), ('capacity', 'mAh'))
        self.assertEqual(vk_io.split_unit('resistance_mOhm [mOhm]'), ('resistance_mOhm', 'mOhm'))
        self.assertEqual(vk_io.split_unit('temp\uff08\u00b0C\uff09'), ('temp', '\u00b0C'))
        self.assertEqual(vk_io.split_unit('plain'), ('plain', None))

    def test_delimited_bom_semicolon_and_ragged(self):
        p = os.path.join(self.tmp, 'semi.csv')
        with open(p, 'w', encoding='utf-8-sig', newline='') as f:
            f.write('id;score;score;note\n')
            f.write('1;10.5;x;hello\n')
            f.write('2;NA;y;world\n')
            f.write('\n')
            f.write('3;12;z\n')
        header, rows, note = vk_io.load_delimited(p)
        self.assertEqual(header, ['id', 'score', 'score_1', 'note'])
        self.assertEqual(len(rows), 3)
        self.assertEqual(note['delimiter'], ';')
        self.assertEqual(note['ragged_rows'], 1)
        self.assertEqual(rows[1]['score'], 'NA')
        prof = vk_io.profile_table(header, rows)
        by = dict((c['name'], c) for c in prof['columns'])
        self.assertEqual(by['score']['kind'], 'numeric')
        self.assertEqual(by['score']['n_missing'], 1)
        self.assertEqual(by['score']['stats']['max'], 12.0)
        self.assertEqual(by['note']['kind'], 'categorical')
        self.assertEqual(by['score_1']['kind'], 'categorical')

    def test_tsv(self):
        p = os.path.join(self.tmp, 'tab.tsv')
        write_text(p, 'a\tb\n1\t2.5\n3\t4.5\n')
        header, rows, note = vk_io.load_delimited(p)
        self.assertEqual(header, ['a', 'b'])
        self.assertEqual(note['delimiter'], '\t')
        self.assertEqual(rows[1]['b'], '4.5')

    def test_json_table_layouts(self):
        p1 = write_text(os.path.join(self.tmp, 'a.json'), json.dumps([{'x': 1, 'y': 2}, {'x': 3, 'z': 4}]))
        h, r, n = vk_io.load_json_table(p1)
        self.assertEqual(h, ['x', 'y', 'z'])
        self.assertEqual(r[1], {'x': 3, 'y': '', 'z': 4})
        p2 = write_text(os.path.join(self.tmp, 'b.json'), json.dumps({'columns': ['a', 'b'], 'rows': [[1, 2], [3, 4]]}))
        h, r, n = vk_io.load_json_table(p2)
        self.assertEqual(h, ['a', 'b'])
        self.assertEqual(r[1]['b'], 4)
        p3 = write_text(os.path.join(self.tmp, 'c.json'), json.dumps({'t': [1, 2, 3], 'v': [4.5, 5.5, 6.5]}))
        h, r, n = vk_io.load_json_table(p3)
        self.assertEqual(h, ['t', 'v'])
        self.assertEqual(r[2], {'t': 3, 'v': 6.5})
        p4 = write_text(os.path.join(self.tmp, 'd.json'), json.dumps({'foo': 'bar'}))
        with self.assertRaises(vk_io.SourceError):
            vk_io.load_json_table(p4)

    def make_db(self, path):
        con = sqlite3.connect(path)
        try:
            con.execute('CREATE TABLE cycles (cycle INTEGER, chemistry TEXT, capacity REAL)')
            con.executemany('INSERT INTO cycles VALUES (?, ?, ?)', [(k, c, 100.0 - k + (0.0 if c == 'A' else 5.0)) for c in ('A', 'B') for k in range(1, 7)])
            con.commit()
        finally:
            con.close()
        return path

    def test_sqlite_loading(self):
        db = self.make_db(os.path.join(self.tmp, 'data.db'))
        self.assertTrue(vk_io.is_sqlite(db))
        self.assertFalse(vk_io.is_sqlite(os.path.join(self.tmp, 'missing.db')))
        tabs = vk_io.sqlite_tables(db)
        self.assertEqual([t['table'] for t in tabs], ['cycles'])
        self.assertEqual(tabs[0]['n_rows'], 12)
        h, r, note = vk_io.load_source({'path': db, 'table': 'cycles'})
        self.assertEqual(h, ['cycle', 'chemistry', 'capacity'])
        self.assertEqual(len(r), 12)
        self.assertEqual(note['format'], 'sqlite')
        h2, r2, note2 = vk_io.load_source({'path': db})
        self.assertEqual(len(r2), 12)
        h3, r3, note3 = vk_io.load_source({'path': db, 'query': 'SELECT chemistry, COUNT(*) AS n FROM cycles GROUP BY chemistry ORDER BY chemistry'})
        self.assertEqual([x['n'] for x in r3], [6, 6])
        with self.assertRaises(vk_io.SourceError):
            vk_io.load_source({'path': os.path.join(self.tmp, 'missing.csv')})
        db2 = os.path.join(self.tmp, 'two.db')
        con = sqlite3.connect(db2)
        try:
            con.execute('CREATE TABLE t1 (a INTEGER)')
            con.execute('CREATE TABLE t2 (b INTEGER)')
            con.commit()
        finally:
            con.close()
        with self.assertRaises(vk_io.NeedTable):
            vk_io.load_source({'path': db2})

    def test_quantiles_and_summary(self):
        vals = [1.0, 2.0, 3.0, 4.0]
        self.assertEqual(vk_io.quantile(vals, 0.5), 2.5)
        self.assertEqual(vk_io.quantile(vals, 0.25), 1.75)
        self.assertEqual(vk_io.quantile([5.0], 0.75), 5.0)
        s = vk_io.summarize(vals)
        self.assertEqual(s['n'], 4)
        self.assertAlmostEqual(s['mean'], 2.5)
        self.assertAlmostEqual(s['sd'], math.sqrt(5.0 / 3.0), places=9)
        self.assertAlmostEqual(s['sem'], s['sd'] / 2.0, places=9)
        self.assertEqual((s['min'], s['max']), (1.0, 4.0))
        self.assertEqual(vk_io.summarize([])['n'], 0)

    def test_error_magnitude(self):
        s = vk_io.summarize([1.0, 2.0, 3.0, 4.0])
        self.assertEqual(vk_io.t_crit95(1), 12.706)
        self.assertEqual(vk_io.t_crit95(3), 3.182)
        self.assertEqual(vk_io.t_crit95(30), 2.042)
        self.assertEqual(vk_io.t_crit95(500), 1.96)
        self.assertIsNone(vk_io.t_crit95(0))
        self.assertAlmostEqual(vk_io.error_magnitude(s, 'sd'), s['sd'])
        self.assertAlmostEqual(vk_io.error_magnitude(s, 'sem'), s['sem'])
        self.assertAlmostEqual(vk_io.error_magnitude(s, 'ci95'), 3.182 * s['sem'])
        self.assertIsNone(vk_io.error_magnitude(vk_io.summarize([1.0]), 'sd'))
        self.assertIsNone(vk_io.error_magnitude(s, 'bogus'))

    def test_correlation_and_regression(self):
        xs = [1.0, 2.0, 3.0, 4.0, 5.0]
        ys = [3.0, 5.0, 7.0, 9.0, 11.0]
        self.assertAlmostEqual(vk_io.pearson(xs, ys), 1.0, places=9)
        lr = vk_io.linreg(xs, ys)
        self.assertAlmostEqual(lr['slope'], 2.0, places=9)
        self.assertAlmostEqual(lr['intercept'], 1.0, places=9)
        self.assertEqual(lr['n'], 5)
        self.assertAlmostEqual(vk_io.pearson(xs, [11.0, 9.0, 7.0, 5.0, 3.0]), -1.0, places=9)
        self.assertAlmostEqual(vk_io.spearman(xs, [1.0, 4.0, 9.0, 16.0, 25.0]), 1.0, places=9)
        self.assertGreater(vk_io.spearman([1.0, 2.0, 3.0, 4.0], [10.0, 20.0, 20.0, 40.0]), 0.94)
        self.assertIsNone(vk_io.pearson([1.0, 2.0], [3.0, 4.0]))
        self.assertIsNone(vk_io.pearson([1.0, 1.0, 1.0], [2.0, 3.0, 4.0]))
        self.assertIsNone(vk_io.linreg([1.0, 1.0], [2.0, 3.0]))
        self.assertAlmostEqual(vk_io.pearson([1.0, None, 3.0, 4.0], [2.0, 5.0, 6.0, 8.0]), 1.0, places=9)

    def test_profile_and_id_like(self):
        lines = ['id,value (kg),grp,day,note']
        for i in range(1, 13):
            lines.append('%d,%s,%s,2024-01-%02d,ok' % (i, ('%.1f' % (i * 1.5)) if i % 4 else 'NA', 'A' if i % 2 else 'B', i))
        p = write_csv(os.path.join(self.tmp, 'prof.csv'), lines)
        header, rows, note = vk_io.load_delimited(p)
        prof = vk_io.profile_table(header, rows)
        cols = dict((c['name'], c) for c in prof['columns'])
        self.assertEqual(prof['n_rows'], 12)
        self.assertEqual(cols['id']['kind'], 'numeric')
        self.assertTrue(cols['id']['id_like'])
        self.assertFalse(cols['value (kg)']['id_like'])
        self.assertEqual(cols['value (kg)']['unit'], 'kg')
        self.assertEqual(cols['value (kg)']['label'], 'value')
        self.assertEqual(cols['value (kg)']['n_missing'], 3)
        self.assertEqual(cols['day']['kind'], 'datetime')
        self.assertEqual((cols['day']['min'], cols['day']['max']), ('2024-01-01', '2024-01-12'))
        self.assertEqual(cols['grp']['kind'], 'categorical')
        self.assertEqual(cols['grp']['top_values'], [['A', 6], ['B', 6]])

    def test_find_case_sources(self):
        d = os.path.join(self.tmp, 'inp')
        write_csv(os.path.join(d, 'a.csv'), ['x,y', '1,2', '3,4'])
        write_text(os.path.join(d, 'b.json'), json.dumps([{'k': 1, 'v': 2.5}]))
        self.make_db(os.path.join(d, 'c.db'))
        write_csv(os.path.join(d, 'scan.csv'), ['u,v', '1,2', '3,4'])
        case = {'input_files': ['a.csv', 'c.db'], 'note': 'see b.json'}
        items = vk_io.find_case_sources(case, d)
        self.assertEqual([it['display'] for it in items], ['a.csv', 'c.db', 'b.json', 'scan.csv'])
        self.assertEqual(items[1]['tables'][0]['table'], 'cycles')
        self.assertEqual(items[3]['origin'], 'input_dir scan')

    def test_output_contract_and_units(self):
        case = {'output_contract': {'chart_type': 'chart family', 'figure_files': 'list of paths', 'n': 'sample size'}, 'data_dictionary': {'height': {'unit': 'cm'}}, 'units': {'weight': 'kg'}}
        fields, raw = vk_io.extract_output_contract(case)
        self.assertEqual([f['name'] for f in fields], ['chart_type', 'figure_files', 'n'])
        self.assertEqual(fields[0]['spec'], 'chart family')
        self.assertEqual(vk_io.extract_output_contract({'x': 1}), ([], None))
        case2 = {'spec': {'output_contract': ['chart_type', {'name': 'caption', 'description': 'figure legend'}]}}
        fields2, raw2 = vk_io.extract_output_contract(case2)
        self.assertEqual([f['name'] for f in fields2], ['chart_type', 'caption'])
        self.assertEqual(fields2[1]['spec'], 'figure legend')
        hints = vk_io.extract_unit_hints(case)
        self.assertEqual(hints, {'height': 'cm', 'weight': 'kg'})
        text = vk_io.collect_text(case, 'task text here')
        self.assertIn('task text here', text)
        self.assertIn('chart family', text)

    def test_gbk_encoding_fallback(self):
        p = os.path.join(self.tmp, 'gbk.csv')
        with open(p, 'wb') as f:
            f.write('温度(℃),数值\n基础,1.5\n进阶,2.5\n'.encode('gb18030'))
        header, rows, note = vk_io.load_delimited(p)
        self.assertEqual(note['encoding'], 'gb18030')
        self.assertEqual(header[0], '温度(℃)')
        self.assertEqual(vk_io.split_unit(header[0]), ('温度', '℃'))
        self.assertEqual(vk_io.parse_number(rows[1]['数值']), 2.5)
        self.assertEqual(rows[0]['数值'], '1.5')

    def test_profile_duplicates_outliers_and_mixed(self):
        lines = ['g,v,mix']
        vals = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0, 100.0]
        for i, v in enumerate(vals):
            lines.append('%s,%.1f,%s' % ('A' if i % 2 else 'B', v, 'x' if i == 0 else str(i)))
        lines.append('A,2.0,1')
        p = write_csv(os.path.join(self.tmp, 'mix.csv'), lines)
        header, rows, note = vk_io.load_delimited(p)
        prof = vk_io.profile_table(header, rows)
        cols = dict((c['name'], c) for c in prof['columns'])
        self.assertEqual(prof['duplicate_rows'], 1)
        self.assertEqual(cols['v']['kind'], 'numeric')
        self.assertEqual(cols['v']['n_outliers_iqr'], 1)
        self.assertEqual(cols['mix']['kind'], 'categorical')
        self.assertTrue(cols['mix']['mixed_numeric'])
        self.assertEqual(cols['mix']['n_unparseable'], 1)

    def test_group_and_series_summary(self):
        rows = [{'g': 'B', 'v': '2'}, {'g': 'A', 'v': '1'}, {'g': 'B', 'v': '4'}, {'g': 'A', 'v': 'NA'}, {'g': '', 'v': '5'}]
        out, dropped = vk_io.group_summary(rows, 'g', 'v')
        self.assertEqual([d['group'] for d in out], ['B', 'A'])
        self.assertEqual(dropped, 2)
        self.assertEqual(out[0]['n'], 2)
        self.assertAlmostEqual(out[0]['mean'], 3.0)
        self.assertEqual(out[1]['n'], 1)
        by_mean, _ = vk_io.group_summary(rows, 'g', 'v', sort='value_desc')
        self.assertEqual([d['group'] for d in by_mean], ['B', 'A'])
        srows = [{'x': '1', 'y': '2', 's': 'p'}, {'x': '2', 'y': 'NA', 's': 'p'}, {'x': '1', 'y': '5', 's': ''}, {'x': '2', 'y': '6', 's': 'q'}]
        ser, dropped = vk_io.series_summary(srows, 'x', 'y', 's')
        self.assertEqual([d['series'] for d in ser], ['p', 'NA', 'q'])
        self.assertEqual(dropped, 1)
        self.assertEqual([d['y'] for d in ser[0]['points']], [2.0])

class TestStyle(unittest.TestCase):
    def test_color_roundtrip_and_lab(self):
        rgb = S.hex_to_rgb('#0072B2')
        self.assertEqual(rgb, (0, 114, 178))
        self.assertEqual(S.rgb_to_hex(rgb), '#0072B2')
        self.assertEqual(S.delta_e(rgb, rgb), 0.0)
        self.assertAlmostEqual(S.rel_luminance((255, 255, 255)), 1.0, places=6)
        self.assertAlmostEqual(S.rel_luminance((0, 0, 0)), 0.0, places=6)
        self.assertAlmostEqual(S.delta_l((255, 255, 255), (0, 0, 0)), 100.0, places=1)
        self.assertAlmostEqual(S.delta_e((0, 0, 0), (255, 255, 255)), 100.0, places=1)
        self.assertGreater(S.delta_e(S.hex_to_rgb('#0072B2'), S.hex_to_rgb('#E69F00')), 20.0)

    def test_palette_report_okabe_vs_naive(self):
        ok = S.palette_report(S.OKABE_ITO[:3])
        self.assertEqual(len(ok['pairs']), 3)
        self.assertGreaterEqual(ok['min_de_protan'], 12.0)
        self.assertGreaterEqual(ok['min_de_deutan'], 12.0)
        self.assertGreaterEqual(ok['min_de_tritan'], 12.0)
        self.assertIsNotNone(ok['weakest_pair'])
        naive = S.palette_report(['#D62728', '#2CA02C', '#1F77B4'])
        self.assertLess(naive['min_de_deutan'], 12.0)
        self.assertLess(naive['min_dl_star'], 10.0)
        single = S.palette_report(['#0072B2'])
        self.assertEqual(single['pairs'], [])
        self.assertIsNone(single['min_de_normal'])

    def test_diverging_color(self):
        self.assertEqual(S.diverging_color(-1.0), '#2166AC')
        self.assertEqual(S.diverging_color(1.0), '#B2182B')
        self.assertEqual(S.diverging_color(0.0), '#F7F7F7')
        self.assertGreater(S.delta_e(S.hex_to_rgb(S.diverging_color(0.5)), S.hex_to_rgb(S.diverging_color(-0.5))), 20.0)
        self.assertEqual(S.diverging_color(5.0), S.diverging_color(1.0))
        self.assertEqual(S.diverging_color(-9.0), S.diverging_color(-1.0))

    def test_ticks_and_bounds(self):
        self.assertEqual(S.nice_step(0.9, 6), 0.2)
        self.assertEqual(S.nice_step(10.0, 6), 2.0)
        self.assertEqual(S.nice_step(0.0), 1.0)
        self.assertEqual(S.decimals_for(0.05), 2)
        self.assertEqual(S.decimals_for(500.0), 0)
        self.assertEqual(S.tick_label(0.0, 5.0), '0')
        self.assertEqual(S.tick_label(1500.0, 500.0), '1500')
        self.assertEqual(S.tick_label(0.25, 0.05), '0.25')
        lo, hi, ticks, step = S.axis_bounds(95.0, 105.0, zero=True)
        self.assertEqual(lo, 0.0)
        self.assertEqual(ticks[0], 0.0)
        self.assertGreaterEqual(hi, 105.0)
        self.assertGreaterEqual(len(ticks), 3)
        for a, b in zip(ticks, ticks[1:]):
            self.assertAlmostEqual(b - a, step, places=9)
        lo2, hi2, ticks2, step2 = S.axis_bounds(95.0, 105.0, zero=False)
        self.assertLessEqual(lo2, 95.0)
        self.assertGreater(lo2, 0.0)
        self.assertGreaterEqual(hi2, 105.0)
        self.assertLess(hi2 - hi, step)

    def test_log_axis(self):
        lo, hi, ticks, minors = S.log_bounds(1.5, 85.0)
        self.assertEqual((lo, hi), (1.0, 100.0))
        self.assertEqual(ticks, [1.0, 10.0, 100.0])
        self.assertEqual(len(minors), 16)
        lo2, hi2, ticks2, minors2 = S.log_bounds(1.5, 850.0)
        self.assertEqual((lo2, hi2), (1.0, 1000.0))
        self.assertEqual(ticks2, [1.0, 10.0, 100.0, 1000.0])
        self.assertEqual(minors2, [])
        self.assertEqual(S.log_label(1e6), '1e6')
        self.assertEqual(S.log_label(1000.0), '1000')
        self.assertEqual(S.log_label(1e-4), '1e-4')
        self.assertEqual(S.log_label(0.5), '0.5')

    def test_scales_and_dates(self):
        lin = S.LinearScale(0.0, 10.0, 0.0, 100.0)
        self.assertAlmostEqual(lin.map(5.0), 50.0)
        self.assertAlmostEqual(lin.invert(50.0), 5.0)
        log = S.LogScale(1.0, 100.0, 0.0, 100.0)
        self.assertAlmostEqual(log.map(10.0), 50.0)
        self.assertAlmostEqual(log.invert(50.0), 10.0)
        band = S.BandScale(['a', 'b', 'c'], 0.0, 30.0)
        self.assertAlmostEqual(band.center_of('b'), 15.0)
        self.assertAlmostEqual(band.step, 10.0)
        self.assertEqual(band.index('c'), 2)
        o = S.parse_day('2024-01-05')
        self.assertEqual(S.day_label(o), '2024-01-05')
        self.assertEqual(S.day_label(S.parse_day('2024-02')), '2024-02-01')
        self.assertEqual(S.day_label(S.parse_day('2024')), '2024-01-01')
        self.assertIsNone(S.parse_day('2024-13-01'))
        self.assertIsNone(S.parse_day('not a date'))

    def test_esc(self):
        self.assertEqual(S.esc('a<b>&c'), 'a&lt;b&gt;&amp;c')
        self.assertEqual(S.esc_attr('"x" & y'), '&quot;x&quot; &amp; y')
        self.assertAlmostEqual(S.est_text_w('ab', 10.0), 11.2, places=9)
        self.assertGreater(S.est_text_w('\u6e29\u5ea6', 10.0), S.est_text_w('ab', 10.0))

class TestPlan(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='viz_plan_')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_intents_bilingual(self):
        zh = vk_plan.detect_intents('\u5bb9\u91cf\u968f\u5faa\u73af\u6b21\u6570\u53d8\u5316\u7684\u8d8b\u52bf\uff0c\u5e76\u6bd4\u8f83\u4e09\u79cd\u4f53\u7cfb\u7684\u5dee\u5f02')
        self.assertEqual(zh[0], 'trend')
        self.assertIn('comparison', zh)
        self.assertIn('correlation', vk_plan.detect_intents('What is the correlation between height and weight?'))
        self.assertEqual(vk_plan.detect_intents(''), [])
        self.assertEqual(vk_plan.detect_intents('\u8bf7\u7ed9\u51fa\u5404\u5730\u533a\u7684\u9500\u552e\u989d\u6392\u540d'), ['ranking'])
        self.assertIn('distribution', vk_plan.detect_intents('\u8bf7\u5c55\u793a\u6570\u636e\u5206\u5e03\u4e0e\u79bb\u6563\u7a0b\u5ea6'))

    def test_mentions(self):
        self.assertTrue(vk_plan._mentions('compare capacity over time', 'capacity_mAh'))
        self.assertTrue(vk_plan._mentions('weight_kg vs height', 'height'))
        self.assertTrue(vk_plan._mentions('compare mean yield across sites', 'site'))
        self.assertFalse(vk_plan._mentions('uncapacitated', 'capacity'))
        self.assertTrue(vk_plan._mentions('\u6e29\u5ea6\u968f\u65f6\u95f4\u53d8\u5316', '\u6e29\u5ea6'))
        self.assertFalse(vk_plan._mentions('', 'temp'))
        self.assertFalse(vk_plan._mentions('compare ash content across classes', 'alcalinity_of_ash'))
        self.assertTrue(vk_plan._mentions('compare ash content across classes', 'ash'))
        self.assertTrue(vk_plan._mentions('compare alcalinity of ash across classes', 'alcalinity_of_ash'))
        self.assertTrue(vk_plan._mentions('compare fly ash content', 'Fly Ash (component 3)(kg in a m^3 mixture)'))
        self.assertTrue(vk_plan._mentions('how does age affect strength', 'Age (day)'))
        self.assertTrue(vk_plan._mentions('show total phenols', 'total_phenols'))
        self.assertFalse(vk_plan._mentions('show total phenols', 'nonflavanoid_phenols'))
        self.assertFalse(vk_plan._mentions('show total phenols', 'Nonflavanoid phenols'))

    def test_identifier_columns_excluded(self):
        lines = ['id,sample_id,group,value']
        for i in range(1, 21):
            lines.append('%d,S%02d,%s,%.1f' % (i, i, 'A' if i % 2 else 'B', 10.0 + (i % 5) * 1.3))
        tab = make_table(self.tmp, 'ids.csv', lines)
        num, cat, dates, ordered = vk_plan.classify_columns(tab['profile'])
        self.assertNotIn('id', num)
        self.assertEqual(cat, ['group'])
        cands = vk_plan.candidates_for_table(tab, 'Compare the mean value between group A and group B')
        self.assertTrue(cands)
        for c in cands:
            enc = c['spec']['encoding']
            used = [enc.get('x'), enc.get('y'), enc.get('color')] + list((c['spec'].get('options') or {}).get('fields') or [])
            self.assertNotIn('id', used)
            self.assertNotIn('sample_id', used)

    def test_bar_rule_and_error_choices(self):
        lines = ['group,score']
        vals = {'A': [10.0, 12.0, 11.0, 13.0], 'B': [14.0, 16.0, 15.0, 17.0], 'C': [9.0, 11.0, 10.0, 12.0]}
        for g in ('A', 'B', 'C'):
            for v in vals[g]:
                lines.append('%s,%.1f' % (g, v))
        tab = make_table(self.tmp, 'bar.csv', lines)
        plan = vk_plan.build_plan([tab], text='Compare the mean score between the groups; which group is higher?')
        self.assertEqual(plan['chart'], 'bar')
        self.assertEqual(plan['plan']['rule'], 'R2')
        self.assertEqual(plan['encoding'], {'x': 'group', 'y': 'score'})
        self.assertEqual(plan['stats'], {'aggregate': 'mean', 'error_bar': 'sd'})
        self.assertTrue(plan['plan']['alternatives'])
        self.assertTrue(plan['plan']['avoid'])
        self.assertGreaterEqual(len(plan['plan_candidates']), 2)
        self.assertEqual(plan['plan']['intents'], ['comparison'])
        self.assertEqual(plan['title'], 'score by group')
        plan_m = vk_plan.build_plan([tab], text='Compare median score between groups, report SEM')
        self.assertEqual(plan_m['stats'], {'aggregate': 'median', 'error_bar': 'sem'})
        plan_c = vk_plan.build_plan([tab], text='Compare mean score between groups with 95% confidence intervals')
        self.assertEqual(plan_c['stats']['error_bar'], 'ci95')
        self.assertEqual(plan_c['stats']['aggregate'], 'mean')

    def test_grouped_bar_rule(self):
        lines = ['site,treatment,yield']
        for site in ('north', 'south'):
            for tr in ('ctrl', 'drug'):
                for k in range(3):
                    val = 20.1 + (1.7 if site == 'north' else 0.0) + (4.35 if tr == 'drug' else 0.0) + 0.37 * k
                    lines.append('%s,%s,%.2f' % (site, tr, val))
        tab = make_table(self.tmp, 'grp2.csv', lines)
        plan = vk_plan.build_plan([tab], text='Compare mean yield across sites for each treatment using a grouped bar chart')
        self.assertEqual(plan['chart'], 'grouped_bar')
        self.assertEqual(plan['plan']['rule'], 'R2')
        self.assertEqual(plan['encoding']['x'], 'site')
        self.assertEqual(plan['encoding']['y'], 'yield')
        self.assertEqual(plan['encoding']['color'], 'treatment')

    def test_scatter_rule(self):
        lines = ['height_cm,weight_kg']
        for i in range(16):
            h = 150.5 + 2.3 * i
            w = 48.2 + 0.62 * (h - 150.5) + 0.9 * math.sin(i * 1.9)
            lines.append('%.1f,%.1f' % (h, w))
        tab = make_table(self.tmp, 'sc.csv', lines)
        plan = vk_plan.build_plan([tab], text='What is the relationship between height_cm and weight_kg? Draw a scatter plot.')
        self.assertEqual(plan['chart'], 'scatter')
        self.assertEqual(plan['plan']['rule'], 'R3')
        self.assertTrue(plan['options'].get('regression'))
        self.assertEqual((plan['encoding']['x'], plan['encoding']['y']), ('height_cm', 'weight_kg'))
        self.assertEqual(set(plan['axes'].keys()), {'x', 'y'})

    def test_heatmap_rule(self):
        lines = ['a,b,c,d']
        for i in range(12):
            a = i * 0.7 + 1.1
            b = 0.8 * a + 0.5 * math.sin(i * 1.3) + 2.0
            c = -0.4 * a + 3.1 * i + math.cos(i * 0.7)
            d = 3.0 + 0.2 * i + 0.4 * math.sin(i * 2.1)
            lines.append('%.3f,%.3f,%.3f,%.3f' % (a, b, c, d))
        tab = make_table(self.tmp, 'hm.csv', lines)
        plan = vk_plan.build_plan([tab], text='Show the correlation matrix of the four measurements as a heatmap.')
        self.assertEqual(plan['chart'], 'heatmap_corr')
        self.assertEqual(plan['plan']['rule'], 'R4')
        self.assertEqual(plan['options']['fields'], ['a', 'b', 'c', 'd'])
        self.assertEqual(plan['title'], 'Correlation matrix')

    def test_line_rule(self):
        lines = ['date,sensor,temp']
        for si, s in enumerate(('ctrl', 'low', 'high')):
            for di in range(8):
                d = (date(2024, 1, 1) + timedelta(days=7 * di)).isoformat()
                lines.append('%s,%s,%.2f' % (d, s, 20.0 + si * 1.5 + 0.25 * di + math.sin(di + si) * 0.8))
        tab = make_table(self.tmp, 'line.csv', lines)
        plan = vk_plan.build_plan([tab], text='Show the trend over time of temp for each sensor.')
        self.assertEqual(plan['chart'], 'line')
        self.assertEqual(plan['plan']['rule'], 'R5')
        self.assertEqual(plan['encoding'], {'x': 'date', 'y': 'temp', 'color': 'sensor'})
        self.assertEqual(plan['title'], 'temp over date by sensor')

    def test_box_rule(self):
        lines = ['treatment,score']
        for ti, t in enumerate(('ctrl', 'low', 'high')):
            for i in range(8):
                v = 50.0 + ti * 6.0 + 4.0 * math.sin(i * 1.3 + ti) + (i - 3.5) * 0.9
                lines.append('%s,%.2f' % (t, v))
        tab = make_table(self.tmp, 'box.csv', lines)
        plan = vk_plan.build_plan([tab], text='Show the distribution of score for each treatment as a box plot.')
        self.assertEqual(plan['chart'], 'box')
        self.assertEqual(plan['plan']['rule'], 'R6')
        self.assertEqual(plan['encoding'], {'x': 'treatment', 'y': 'score'})

    def test_histogram_rule(self):
        lines = ['response']
        for i in range(24):
            lines.append('%.2f' % (12.5 + 3.1 * math.sin(i * 0.9) + 0.4 * i + (i % 3) * 0.7))
        tab = make_table(self.tmp, 'hist.csv', lines)
        plan = vk_plan.build_plan([tab], text='Show the distribution of response with a histogram.')
        self.assertEqual(plan['chart'], 'histogram')
        self.assertEqual(plan['plan']['rule'], 'R7')
        self.assertEqual(plan['encoding'], {'x': 'response'})

    def test_named_columns_prioritized_in_candidates(self):
        lines = ['group,n1,n2,n3,n4,n5']
        for i in range(16):
            g = 'A' if i % 2 else 'B'
            vals = [1.0 + 0.1 * i + 0.3 * k + (0.5 if g == 'A' else 0.0) for k in range(5)]
            lines.append('%s,%s' % (g, ','.join('%.3f' % v for v in vals)))
        tab = make_table(self.tmp, 'wide.csv', lines)
        box = vk_plan.build_plan([tab], text='Show the distribution of n5 for each group as a box plot.')
        self.assertEqual(box['chart'], 'box')
        self.assertEqual((box['encoding']['x'], box['encoding']['y']), ('group', 'n5'))
        bar = vk_plan.build_plan([tab], text='Compare the mean n4 between groups using a bar chart.')
        self.assertEqual(bar['chart'], 'bar')
        self.assertEqual(bar['encoding']['y'], 'n4')
        cands, _intents = vk_plan.list_candidates([tab], text='Compare the mean n4 between groups using a bar chart.')
        self.assertIn('n4', [c['spec']['encoding'].get('y') for c in cands if c['chart'] == 'bar'])

    def test_candidates_and_candidate_index(self):
        lines = ['group,score']
        for gi, g in enumerate(('A', 'B', 'C')):
            for k in range(5):
                lines.append('%s,%.2f' % (g, 10.0 + gi * 2.0 + 0.35 * k + 0.2 * gi * k))
        tab = make_table(self.tmp, 'cand.csv', lines)
        text = 'Compare the mean score between groups; also show the distribution of score and any correlation.'
        cands, intents = vk_plan.list_candidates([tab], text=text)
        self.assertGreaterEqual(len(cands), 3)
        scores = [c['score'] for c in cands]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertIn('comparison', intents)
        for c in cands:
            self.assertNotEqual(c['spec']['encoding'].get('y'), c['spec']['encoding'].get('x'))
        plan0 = vk_plan.build_plan([tab], text=text)
        self.assertEqual(plan0['chart'], cands[0]['chart'])
        self.assertEqual(plan0['plan']['candidate_index'], 0)
        plan1 = vk_plan.build_plan([tab], text=text, candidate_index=1)
        self.assertEqual(plan1['chart'], cands[1]['chart'])
        self.assertEqual(plan1['plan']['candidate_index'], 1)
        self.assertNotEqual(plan0['chart'], plan1['chart'])
        self.assertEqual(plan1['plan_candidates'][0]['chart'], cands[1]['chart'])
        self.assertNotIn(plan1['chart'], [a['chart'] for a in plan1['plan']['alternatives']])
        with self.assertRaises(ValueError):
            vk_plan.build_plan([tab], text=text, candidate_index=99)

    def test_integer_code_columns_act_as_groups(self):
        lines = ['class,alcohol,flavanoids,ash']
        for ci, cl in enumerate((1, 2, 3)):
            for i in range(6):
                lines.append('%d,%.2f,%.2f,%.2f' % (cl, 12.0 + cl + 0.1 * i, 1.5 + 0.9 * cl + 0.07 * i, 2.3 + 0.1 * ci * i))
        tab = make_table(self.tmp, 'wine.csv', lines)
        text = 'Compare the mean flavanoids across classes with a bar chart.'
        cands, _intents = vk_plan.list_candidates([tab], text=text)
        bars = [c for c in cands if c['chart'] == 'bar']
        self.assertTrue(any(c['spec']['encoding'] == {'x': 'class', 'y': 'flavanoids'} for c in bars))
        for c in cands:
            enc = c['spec']['encoding']
            if c['chart'] in ('scatter', 'line', 'histogram'):
                self.assertNotIn('class', (enc.get('x'), enc.get('y')), c['chart'])
            if c['chart'] == 'scatter':
                self.assertEqual(enc.get('color'), 'class')
            if c['chart'] == 'box':
                self.assertEqual(enc.get('x'), 'class')
        plan = vk_plan.build_plan([tab], text=text)
        self.assertEqual(plan['chart'], 'bar')
        self.assertEqual(plan['plan']['rule'], 'R2')
        self.assertEqual((plan['encoding']['x'], plan['encoding']['y']), ('class', 'flavanoids'))
        heat = [c for c in cands if c['chart'] == 'heatmap_corr']
        self.assertEqual(heat[0]['spec']['options']['fields'], ['class', 'alcohol', 'flavanoids', 'ash'])
        # an ordered integer x (monotonic per group) must stay a measurement, not a code
        lines2 = ['cycle,chemistry,capacity']
        for chem, base in (('LFP', 150.0), ('NMC', 170.0)):
            for k in range(1, 7):
                lines2.append('%d,%s,%.2f' % (k, chem, base - 1.1 * k))
        tab2 = make_table(self.tmp, 'cycles.csv', lines2)
        plan2 = vk_plan.build_plan([tab2], text='Show the trend of capacity over cycle for each chemistry.')
        self.assertEqual(plan2['chart'], 'line')
        self.assertEqual((plan2['encoding']['x'], plan2['encoding']['y'], plan2['encoding']['color']), ('cycle', 'capacity', 'chemistry'))

    def test_auto_title_and_match_field(self):
        self.assertEqual(vk_plan.auto_title({'chart': 'scatter', 'encoding': {'x': 'height_cm', 'y': 'weight_kg'}}), 'weight_kg vs height_cm')
        self.assertEqual(vk_plan.auto_title({'chart': 'grouped_bar', 'encoding': {'x': 'site', 'y': 'yield', 'color': 'treatment'}}), 'yield by site and treatment')
        self.assertEqual(vk_plan.auto_title({'chart': 'histogram', 'encoding': {'x': 'response'}}), 'Distribution of response')
        long = vk_plan.auto_title({'chart': 'bar', 'encoding': {'x': 'g' * 30, 'y': 'v' * 30}})
        self.assertLessEqual(len(long), 50)
        self.assertTrue(long.endswith('...'))
        self.assertEqual(vk_plan.match_field('chart_type'), 'chart')
        self.assertEqual(vk_plan.match_field('Figure Files'), 'artifacts')
        self.assertEqual(vk_plan.match_field('selection_rationale'), 'rationale')
        self.assertEqual(vk_plan.match_field('summary_statistics'), 'stats')
        self.assertEqual(vk_plan.match_field('chart_spec'), 'spec')
        self.assertEqual(vk_plan.match_field('sample_size'), 'n')
        self.assertEqual(vk_plan.match_field('verification'), 'verification')
        self.assertIsNone(vk_plan.match_field('thumbnail'))

    def test_map_contract(self):
        fields = [
            {'name': 'chart_type', 'spec': 'chart family'},
            {'name': 'figure_files', 'spec': 'paths of figure files'},
            {'name': 'caption', 'spec': 'caption'},
            {'name': 'selection_rationale', 'spec': 'why'},
            {'name': 'summary_statistics', 'spec': 'numbers'},
            {'name': 'verification', 'spec': 'checks'},
            {'name': 'thumbnail', 'spec': 'optional preview image'},
            {'name': 'data_sources', 'spec': 'input files used'},
        ]
        ctx = {'chart': 'line', 'artifacts': ['figure1.svg'], 'caption': 'cap', 'rationale': ['why'], 'stats': {'n': 5}, 'verification': {'ok': True}, 'narrative': 'summary'}
        mapped, unmapped = vk_plan.map_contract(fields, ctx)
        self.assertEqual(mapped['chart_type'], 'line')
        self.assertEqual(mapped['figure_files'], ['figure1.svg'])
        self.assertEqual(mapped['selection_rationale'], ['why'])
        self.assertEqual(mapped['summary_statistics'], {'n': 5})
        self.assertEqual(unmapped, ['thumbnail', 'data_sources'])
        self.assertEqual(mapped['thumbnail']['status'], 'unmapped')
        self.assertEqual(mapped['thumbnail']['spec'], 'optional preview image')
        self.assertEqual(mapped['thumbnail']['suggested'], 'summary')
        self.assertEqual(mapped['data_sources']['status'], 'unmapped')

class TestChartsAndChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='viz_chk_')
        cls.loader = staticmethod(vk_check.make_loader(cls.tmp))
        grp = ['group,value,sub']
        vals = {'A': [1.0, 2.0, 3.0, 2.5], 'B': [4.0, 5.0, 6.0, 5.5], 'C': [2.0, 2.5, 3.0, 7.5]}
        for k, vs in vals.items():
            for i, v in enumerate(vs):
                grp.append('%s,%s,%s' % (k, v, 'x' if i % 2 == 0 else 'y'))
        write_csv(os.path.join(cls.tmp, 'grp.csv'), grp)
        grp3 = ['group,value,sub']
        for gi, g in enumerate(('A', 'B', 'C')):
            for si, s in enumerate(('x', 'y', 'z')):
                for k in range(2):
                    grp3.append('%s,%.3f,%s' % (g, 10.0 + gi * 2.0 + si * 1.37 + 0.41 * k, s))
        write_csv(os.path.join(cls.tmp, 'grp3.csv'), grp3)
        ln = ['date,series,temp']
        days = [(date(2024, 1, 1) + timedelta(days=7 * i)).isoformat() for i in range(8)]
        for si, s in enumerate(('ctrl', 'low', 'high')):
            for di, dt in enumerate(days):
                ln.append('%s,%s,%.2f' % (dt, s, 20.0 + si * 1.5 + 0.25 * di + math.sin(di + si) * 0.8))
        write_csv(os.path.join(cls.tmp, 'line.csv'), ln)
        nm = ['grp,h,w,age']
        for i in range(24):
            t = (i % 6) / 5.0
            h = 150.0 + 20.0 * t + (i // 6) * 6.0 + 2.0 * math.sin(i * 1.7)
            w = 45.0 + 35.0 * t + (i // 6) * 4.0 + 1.5 * math.cos(i * 2.3)
            age = 20.0 + i + 3.0 * math.sin(i * 0.9)
            nm.append('%s,%.2f,%.2f,%.1f' % (['g1', 'g2', 'g3', 'g4'][i // 6], h, w, age))
        write_csv(os.path.join(cls.tmp, 'num.csv'), nm)
        bx = ['treat,score']
        for ti, t in enumerate(('ctrl', 'low', 'high')):
            for i in range(8):
                bx.append('%s,%.2f' % (t, 50.0 + ti * 6.0 + 4.0 * math.sin(i * 1.3 + ti) + (i - 3.5) * 0.9))
        write_csv(os.path.join(cls.tmp, 'box.csv'), bx)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def base_specs(self):
        return {
            'bar': {'figure_id': 'bar', 'title': 'Demo bar', 'chart': 'bar', 'source': {'path': 'grp.csv'}, 'encoding': {'x': 'group', 'y': 'value'}, 'stats': {'aggregate': 'mean', 'error_bar': 'sd'}},
            'grouped': {'figure_id': 'grouped', 'title': 'Demo grouped', 'chart': 'grouped_bar', 'source': {'path': 'grp.csv'}, 'encoding': {'x': 'group', 'y': 'value', 'color': 'sub'}, 'stats': {'aggregate': 'mean', 'error_bar': 'sem'}},
            'line': {'figure_id': 'line', 'title': 'Demo line', 'chart': 'line', 'source': {'path': 'line.csv'}, 'encoding': {'x': 'date', 'y': 'temp', 'color': 'series'}},
            'scatter': {'figure_id': 'scatter', 'title': 'Demo scatter', 'chart': 'scatter', 'source': {'path': 'num.csv'}, 'encoding': {'x': 'h', 'y': 'w', 'color': 'grp'}},
            'box': {'figure_id': 'box', 'title': 'Demo box', 'chart': 'box', 'source': {'path': 'box.csv'}, 'encoding': {'x': 'treat', 'y': 'score'}},
            'hist': {'figure_id': 'hist', 'title': 'Demo hist', 'chart': 'histogram', 'source': {'path': 'box.csv'}, 'encoding': {'x': 'score'}},
            'heatmap': {'figure_id': 'heatmap', 'title': 'Demo heatmap', 'chart': 'heatmap_corr', 'source': {'path': 'num.csv'}, 'options': {'fields': ['h', 'w', 'age']}},
        }

    def render(self, fig):
        r = vk_chart.render_figure(fig, vk_io.load_source, self.tmp)
        self.assertEqual(r['caption'], r['meta']['caption'])
        return r['svg'], vk_check.verify_figure(fig, r['svg'], self.loader)

    def failing(self, rep):
        return set(c['id'] for c in rep['checks'] if c['status'] == 'FAIL')

    def passed(self, rep):
        return set(c['id'] for c in rep['checks'] if c['status'] == 'PASS')

    def test_all_chart_types_render_and_verify(self):
        specs = self.base_specs()
        for name, fig in specs.items():
            svg, rep = self.render(fig)
            self.assertTrue(rep['ok'], (name, sorted(self.failing(rep))))
            self.assertEqual(rep['summary']['fail'], 0, name)
            self.assertGreaterEqual(rep['summary']['pass'], 15, name)
            self.assertTrue(svg.startswith('<?xml'), name)
            self.assertRegex(svg, r'width="89(\.0)?mm"', name)
            self.assertIn('<metadata id="vizkit-meta">', svg, name)
            ok = self.passed(rep)
            self.assertTrue({'V01', 'V05', 'V10', 'V11', 'V13', 'V14', 'V16', 'V17', 'V18', 'V19', 'V20'} <= ok, (name, sorted(ok)))
            if name in ('bar', 'grouped', 'box'):
                self.assertIn('V12', ok, name)
            if name == 'scatter':
                self.assertIn('V10f', ok, name)
            if name == 'heatmap':
                self.assertIn('V21', ok, name)

    def test_multipanel_and_html(self):
        specs = self.base_specs()
        fig = {'figure_id': 'multi', 'title': 'Two-panel figure', 'panels': [dict(specs['bar']), dict(specs['box'])]}
        r = vk_chart.render_figure(fig, vk_io.load_source, self.tmp)
        svg = r['svg']
        rep = vk_check.verify_figure(fig, svg, self.loader)
        self.assertTrue(rep['ok'], sorted(self.failing(rep)))
        self.assertRegex(svg, r'width="183(\.0)?mm"')
        self.assertGreaterEqual(rep['summary']['pass'], 25)
        meta = vk_check.svg_meta(vk_check.parse_svg_text(svg))
        self.assertEqual([p['chart'] for p in meta['panels']], ['bar', 'box'])
        self.assertEqual(len(meta['panels']), 2)
        html = vk_chart.html_wrapper(r, ['provenance note'])
        self.assertIn('<!DOCTYPE html>', html)
        self.assertIn('viewBox', html)
        self.assertIn('provenance note', html)
        self.assertNotIn('<?xml', html)

    def test_naive_bar_fails_three_checks(self):
        fig = {'figure_id': 'naive', 'title': 'Naive bar', 'chart': 'bar', 'source': {'path': 'grp.csv'}, 'encoding': {'x': 'group', 'y': 'value'}, 'stats': {'aggregate': 'mean', 'error_bar': 'none'}, 'options': {'zero_baseline': False}, 'caption': 'Average value per group.', 'font_pt': 5.0}
        svg, rep = self.render(fig)
        self.assertFalse(rep['ok'])
        self.assertEqual(self.failing(rep), {'V03', 'V14', 'V18'})
        self.assertEqual(rep['summary']['fail'], 3)

    def test_tampered_marks_and_geometry_detected(self):
        fig = self.base_specs()['bar']
        svg, rep = self.render(fig)
        self.assertTrue(rep['ok'])
        m = re.search(r'<rect [^>]*data-role="mark"[^>]*/>', svg)
        self.assertIsNotNone(m)
        el = m.group(0)
        self.assertIn('data-n="', el)
        el_bad = re.sub(r'data-n="\d+"', 'data-n="99"', el, count=1)
        svg_n = svg[:m.start()] + el_bad + svg[m.end():]
        rep_n = vk_check.verify_figure(fig, svg_n, self.loader)
        self.assertFalse(rep_n['ok'])
        self.assertTrue({'V10', 'V19'} <= self.failing(rep_n))
        self.assertNotIn('V11', self.failing(rep_n))
        el_geo = re.sub(r'height="([0-9.]+)"', lambda mm: 'height="%.2f"' % (float(mm.group(1)) + 4.0), el, count=1)
        self.assertNotEqual(el_geo, el)
        svg_g = svg[:m.start()] + el_geo + svg[m.end():]
        rep_g = vk_check.verify_figure(fig, svg_g, self.loader)
        self.assertFalse(rep_g['ok'])
        self.assertIn('V11', self.failing(rep_g))
        self.assertNotIn('V10', self.failing(rep_g))

    def test_grouped_naive_palette_fails_v17(self):
        fig = {'figure_id': 'pal', 'title': 'Palette test', 'chart': 'grouped_bar', 'source': {'path': 'grp3.csv'}, 'encoding': {'x': 'group', 'y': 'value', 'color': 'sub'}, 'stats': {'aggregate': 'mean', 'error_bar': 'sem'}}
        svg, rep = self.render(fig)
        self.assertTrue(rep['ok'], sorted(self.failing(rep)))
        bad = svg.replace('#0072B2', '#D62728').replace('#E69F00', '#2CA02C').replace('#009E73', '#1F77B4')
        self.assertNotEqual(bad, svg)
        rep_bad = vk_check.verify_figure(fig, bad, self.loader)
        self.assertFalse(rep_bad['ok'])
        self.assertEqual(self.failing(rep_bad), {'V17'})

    def test_missing_error_definition_fails_v15(self):
        fig = {'figure_id': 'v15', 'title': 'Error definition', 'chart': 'bar', 'source': {'path': 'grp.csv'}, 'encoding': {'x': 'group', 'y': 'value'}, 'stats': {'aggregate': 'mean', 'error_bar': 'sd'}, 'caption': 'Bar chart of value against group; bar height = mean; n = 12 valid observations across 3 bars.'}
        svg, rep = self.render(fig)
        self.assertTrue(rep['ok'], sorted(self.failing(rep)))
        stripped = svg.replace('SD', 'XX')
        self.assertNotEqual(stripped, svg)
        rep2 = vk_check.verify_figure(fig, stripped, self.loader)
        self.assertFalse(rep2['ok'])
        self.assertIn('V15', self.failing(rep2))
        self.assertNotIn('V18', self.failing(rep2))

    def test_zero_justification_warns_not_fails(self):
        fig = {'figure_id': 'just', 'title': 'Justified axis', 'chart': 'bar', 'source': {'path': 'grp.csv'}, 'encoding': {'x': 'group', 'y': 'value'}, 'stats': {'aggregate': 'mean', 'error_bar': 'sd'}, 'options': {'zero_baseline': False, 'zero_justification': 'values cluster tightly; axis starts above zero for readability'}}
        svg, rep = self.render(fig)
        self.assertTrue(rep['ok'], sorted(self.failing(rep)))
        st = dict((c['id'], c['status']) for c in rep['checks'] if c['id'] == 'V14')
        self.assertEqual(st.get('V14'), 'WARN')
        self.assertEqual(rep['summary']['fail'], 0)

    def test_bad_svg_container(self):
        rep = vk_check.verify_figure({'figure_id': 'x', 'chart': 'bar'}, '<svg></svg>', self.loader)
        self.assertFalse(rep['ok'])
        bad = self.failing(rep)
        self.assertTrue({'V01', 'V05', 'V06'} <= bad, sorted(bad))
        rep2 = vk_check.verify_figure({'chart': 'bar'}, '<svg>', self.loader)
        self.assertEqual(self.failing(rep2), {'V00'})

class TestVizkitPipeline(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='viz_run_')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_cli(self, *args):
        script = os.path.join(SCRIPTS, 'vizkit.py')
        env = dict(os.environ)
        env['PYTHONDONTWRITEBYTECODE'] = '1'
        r = subprocess.run([sys.executable, '-B', script] + list(args), capture_output=True, text=True, env=env)
        return r.returncode, (r.stdout or '') + (r.stderr or '')

    def test_inspect_and_plan_demo(self):
        inp = os.path.join(self.tmp, 'input')
        case_path, case = vizkit._demo_data(inp)
        info, tables = vizkit.inspect_case(case, case_path, inp)
        self.assertEqual([t['name'] for t in info['tables']], ['battery_cycles.csv'])
        self.assertEqual(info['errors'], [])
        self.assertEqual(info['intents'][0], 'trend')
        self.assertEqual(info['contract_fields'], ['chart_type', 'figure_files', 'caption', 'selection_rationale', 'summary_statistics', 'verification', 'thumbnail'])
        self.assertEqual(info['unit_hints'], {'capacity_mAh': 'mAh', 'resistance_mOhm': 'mOhm'})
        rec = info['recommended']
        self.assertEqual((rec['chart'], rec['rule']), ('line', 'R5'))
        fig0, tables2, errs = vizkit.plan_from_case(case, case_path, inp)
        self.assertEqual(fig0['chart'], 'line')
        self.assertEqual(fig0['plan']['rule'], 'R5')
        self.assertEqual(fig0['plan']['intents'][0], 'trend')
        self.assertEqual(fig0['encoding'], {'x': 'cycle', 'y': 'capacity_mAh', 'color': 'chemistry'})
        self.assertTrue(fig0['plan']['alternatives'])
        self.assertTrue(fig0['plan']['avoid'])
        self.assertEqual(len(tables2), 1)
        self.assertEqual(errs, [])

    def test_run_case_demo_and_determinism(self):
        inp = os.path.join(self.tmp, 'input')
        case_path, case = vizkit._demo_data(inp)
        out1 = os.path.join(self.tmp, 'out1')
        out2 = os.path.join(self.tmp, 'out2')
        res = vizkit.run_case(case, case_path, inp, out1)
        vizkit.run_case(case, case_path, inp, out2)
        self.assertEqual(res['status'], 'ok')
        self.assertEqual(res['case_id'], 'demo-battery-cycles')
        self.assertEqual(res['generator'], vk_chart.GENERATOR)
        self.assertEqual([a['path'] for a in res['artifacts']], ['figure1.svg', 'figure1.html', 'plan.json', 'verification.json'])
        for a in res['artifacts']:
            raw = read_bytes(os.path.join(out1, a['path']))
            self.assertEqual(len(raw), a['bytes'], a['path'])
            self.assertEqual(hashlib.sha256(raw).hexdigest(), a['sha256'], a['path'])
        v = res['verification']
        self.assertTrue(v['ok'])
        self.assertEqual(v['summary']['fail'], 0)
        self.assertGreaterEqual(v['summary']['pass'], 18)
        self.assertEqual(v['figure']['summary']['fail'], 0)
        warns = [c['id'] for c in v['result']['checks'] if c['status'] == 'WARN']
        self.assertIn('R05', warns)
        fig0 = res['figures'][0]
        self.assertEqual(fig0['chart'], 'line')
        self.assertEqual(fig0['plan']['rule'], 'R5')
        self.assertIn('n = 36', res['caption'])
        self.assertEqual(res['chart_type'], 'line')
        self.assertEqual([a['path'] for a in res['figure_files']], ['figure1.svg', 'figure1.html', 'plan.json', 'verification.json'])
        self.assertEqual(res['thumbnail']['status'], 'unmapped')
        self.assertEqual(res['contract']['unmapped'], ['thumbnail'])
        self.assertEqual(len(res['contract']['mapped']), 6)
        self.assertEqual(res['sources'][0]['path'], 'battery_cycles.csv')
        self.assertTrue(res['uncertainty'])
        self.assertTrue(res['notes'])
        for name in ('figure1.svg', 'figure1.html', 'plan.json', 'verification.json', 'result.json'):
            self.assertEqual(read_bytes(os.path.join(out1, name)), read_bytes(os.path.join(out2, name)), name)
        disk = read_json(os.path.join(out1, 'result.json'))
        self.assertEqual(disk['status'], 'ok')
        self.assertEqual(disk['verification']['summary'], v['summary'])
        self.assertEqual(len(read_json(os.path.join(out1, 'verification.json'))['figure']['checks']), len(v['figure']['checks']))

    def test_failure_path_writes_contract_shaped_result(self):
        inp = os.path.join(self.tmp, 'bad')
        write_csv(os.path.join(inp, 'notes.csv'), ['label,comment', 'a,hello', 'b,world', 'c,again'])
        case = {'case_id': 'bad-case', 'output_contract': {'chart_type': 'chart family', 'verification': 'checks', 'notes': 'caveats'}, 'input_files': ['notes.csv']}
        case_path = write_text(os.path.join(inp, 'case.json'), json.dumps(case))
        out = os.path.join(self.tmp, 'bad_out')
        res = vizkit.run_case(case, case_path, inp, out)
        self.assertEqual(res['status'], 'failed')
        self.assertIn('planning failed', res['error'])
        self.assertEqual(res['chart_type']['status'], 'unmapped')
        self.assertEqual(res['verification']['status'], 'unmapped')
        self.assertEqual(res['notes'], [])
        disk = read_json(os.path.join(out, 'result.json'))
        self.assertEqual(disk['status'], 'failed')
        self.assertEqual(disk['error'], res['error'])
        self.assertEqual(disk['chart_type']['status'], 'unmapped')

    def test_sqlite_case_end_to_end(self):
        inp = os.path.join(self.tmp, 'dbcase')
        os.makedirs(inp)
        db = os.path.join(inp, 'cycles.db')
        con = sqlite3.connect(db)
        try:
            con.execute('CREATE TABLE cycles (cycle INTEGER, chemistry TEXT, capacity_mAh REAL)')
            rows = []
            for ci, (chem, base, slope) in enumerate((('LFP', 150.0, 1.1), ('NMC', 170.0, 0.6))):
                for k in range(1, 7):
                    rows.append((k, chem, base - slope * k + 0.3 * ci))
            con.executemany('INSERT INTO cycles VALUES (?, ?, ?)', rows)
            con.commit()
        finally:
            con.close()
        write_text(os.path.join(inp, 'task.md'), 'Compare the mean capacity_mAh between the two chemistries; which chemistry is higher?')
        case = {'case_id': 'db-case', 'input_files': ['cycles.db'], 'output_contract': ['chart_type', 'figure_files', 'caption', 'summary_statistics', 'verification']}
        case_path = write_text(os.path.join(inp, 'case.json'), json.dumps(case))
        out = os.path.join(self.tmp, 'db_out')
        res = vizkit.run_case(case, case_path, inp, out)
        self.assertEqual(res['status'], 'ok', res.get('verification', {}).get('summary'))
        self.assertEqual(res['case_id'], 'db-case')
        self.assertEqual(res['sources'][0]['path'], 'cycles.db#cycles')
        self.assertEqual(res['figures'][0]['chart'], 'bar')
        self.assertEqual(res['figures'][0]['plan']['rule'], 'R2')
        self.assertEqual(res['contract']['unmapped'], [])
        self.assertEqual(res['verification']['summary']['fail'], 0)
        self.assertTrue(os.path.isfile(os.path.join(out, 'figure1.svg')))

    def test_json_and_sqlite_discovery(self):
        inp = os.path.join(self.tmp, 'mixed')
        write_text(os.path.join(inp, 'records.json'), json.dumps([{'x': 1, 'y': 2.5}, {'x': 2, 'y': 3.5}, {'x': 3, 'y': 4.5}]))
        db = os.path.join(inp, 'store.db')
        con = sqlite3.connect(db)
        try:
            con.execute('CREATE TABLE t1 (a INTEGER, b TEXT)')
            con.executemany('INSERT INTO t1 VALUES (?, ?)', [(1, 'p'), (2, 'q'), (3, 'p')])
            con.commit()
        finally:
            con.close()
        case = {'files': ['records.json', 'store.db']}
        tables, errors = vizkit.discover_tables(case, inp)
        self.assertEqual(errors, [])
        self.assertEqual([t['display'] for t in tables], ['records.json', 'store.db#t1'])
        self.assertEqual(tables[0]['rows'][2]['y'], 4.5)
        self.assertEqual(tables[1]['header'], ['a', 'b'])

    def test_evidence_sections_and_cleaning(self):
        inp = os.path.join(self.tmp, 'clean')
        lines = ['group,value,note']
        for i in range(12):
            g = 'A' if i % 2 else 'B'
            lines.append('%s,%.1f,ok' % (g, 10.0 + i + (0.4 if g == 'A' else 0.0)))
        lines.append('A,250.0,outlier')
        lines.append('B,12.0,ok')
        lines.append('B,NA,gap')
        csv_path = write_csv(os.path.join(inp, 't.csv'), lines)
        write_text(os.path.join(inp, 'task.md'), 'Compare the mean value between the groups.')
        case = {'case_id': 'clean-case', 'input_files': ['t.csv'], 'output_contract': {'chart_type': 'chart', 'cleaning_log': 'how missing and duplicate rows were handled', 'export_spec': 'journal export settings', 'summary_statistics': 'numbers'}}
        case_path = write_text(os.path.join(inp, 'case.json'), json.dumps(case))
        out = os.path.join(self.tmp, 'clean_out')
        res = vizkit.run_case(case, case_path, inp, out)
        self.assertEqual(res['status'], 'ok', res.get('verification', {}).get('summary'))
        raw = read_bytes(csv_path)
        self.assertEqual(res['sources'][0]['sha256'], hashlib.sha256(raw).hexdigest())
        self.assertEqual(res['sources'][0]['bytes'], len(raw))
        self.assertEqual(res['sources'][0]['format'], 'delimited')
        self.assertEqual(res['sources'][0]['encoding'], 'utf-8')
        self.assertEqual(res['cleaning']['sources'][0]['encoding'], 'utf-8')
        cl = res['cleaning']['sources'][0]
        self.assertEqual(cl['duplicate_rows'], 1)
        self.assertEqual([c['name'] for c in cl['columns_with_missing']], ['value'])
        self.assertEqual(cl['numeric_outliers_iqr'][0]['name'], 'value')
        self.assertEqual(cl['non_numeric_codes'], [])
        self.assertGreaterEqual(cl['numeric_outliers_iqr'][0]['n_outliers'], 1)
        self.assertTrue(any('duplicate' in n for n in res['notes']))
        self.assertTrue(any('outlier' in u.lower() for u in res['uncertainty']))
        self.assertEqual(res['export']['format'], 'svg')
        self.assertEqual(res['export']['width_mm'], 89.0)
        self.assertTrue(res['export']['vector'])
        self.assertEqual(res['export']['figure_id'], 'figure1')
        self.assertEqual(res['contract']['unmapped'], [])
        self.assertIn('cleaning_log', res)
        self.assertIn('export_spec', res)
        self.assertEqual(res['cleaning_log'], res['cleaning'])
        self.assertEqual(res['export_spec'], res['export'])

    def test_gbk_case_end_to_end_notes_encoding(self):
        inp = os.path.join(self.tmp, 'gbk')
        if not os.path.isdir(inp):
            os.makedirs(inp)
        lines = ['组别,得分']
        for g, base in (('甲', 10.0), ('乙', 14.0)):
            for k in range(4):
                lines.append('%s,%.1f' % (g, base + 0.5 * k))
        raw = ('\n'.join(lines) + '\n').encode('gb18030')
        with open(os.path.join(inp, 'data.csv'), 'wb') as f:
            f.write(raw)
        write_text(os.path.join(inp, 'task.md'), '比较各组得分，并画出柱状图。')
        case = {'case_id': 'gbk-case', 'input_files': ['data.csv'], 'output_contract': {'chart_type': 'chart', 'summary_statistics': 'stats'}}
        case_path = write_text(os.path.join(inp, 'case.json'), json.dumps(case, ensure_ascii=False))
        out = os.path.join(self.tmp, 'gbk_out')
        res = vizkit.run_case(case, case_path, inp, out)
        self.assertEqual(res['status'], 'ok', res.get('verification', {}).get('summary'))
        self.assertEqual(res['sources'][0]['encoding'], 'gb18030')
        self.assertEqual(res['cleaning']['sources'][0]['encoding'], 'gb18030')
        self.assertEqual(res['sources'][0]['sha256'], hashlib.sha256(raw).hexdigest())
        self.assertEqual(res['sources'][0]['bytes'], len(raw))
        self.assertTrue(any('encoding fallback' in n for n in res['notes']))
        self.assertEqual(res['figures'][0]['chart'], 'bar')
        svg = read_bytes(os.path.join(out, 'figure1.svg')).decode('utf-8')
        self.assertIn('组别', svg)

    def test_unexpected_pipeline_error_writes_failed_result(self):
        inp = os.path.join(self.tmp, 'boom')
        case_path, case = vizkit._demo_data(inp)
        out = os.path.join(self.tmp, 'boom_out')
        orig = vk_chart.html_wrapper
        def boom(*args, **kwargs):
            raise RuntimeError('forced wrapper failure')
        vk_chart.html_wrapper = boom
        try:
            res = vizkit.run_case(case, case_path, inp, out)
        finally:
            vk_chart.html_wrapper = orig
        self.assertEqual(res['status'], 'failed')
        self.assertIn('pipeline error', res['error'])
        self.assertIn('forced wrapper failure', res['error'])
        self.assertEqual(res['artifacts'], [])
        self.assertEqual(res['chart_type']['status'], 'unmapped')
        self.assertEqual(res['case_id'], 'demo-battery-cycles')
        disk = read_json(os.path.join(out, 'result.json'))
        self.assertEqual(disk['status'], 'failed')
        self.assertIn('pipeline error', disk['error'])

    def test_cli_candidates_and_candidate_option(self):
        inp = os.path.join(self.tmp, 'cli_cand')
        case_path, case = vizkit._demo_data(inp)
        rc, out = self.run_cli('candidates', case_path)
        self.assertEqual(rc, 0, out[:400])
        self.assertIn('[0]', out)
        rc, out = self.run_cli('candidates', case_path, '--json')
        self.assertEqual(rc, 0, out[:400])
        data = json.loads(out)
        self.assertGreaterEqual(len(data['candidates']), 3)
        self.assertEqual([c['index'] for c in data['candidates'][:3]], [0, 1, 2])
        self.assertEqual(data['intents'][0], 'trend')
        for c in data['candidates']:
            if c['encoding'].get('y') is not None:
                self.assertNotEqual(c['encoding'].get('y'), c['encoding'].get('x'))
        p2 = os.path.join(self.tmp, 'plan2.json')
        rc, out = self.run_cli('plan', case_path, '--candidate', '1', '--figure-id', 'figure2', '--out', p2)
        self.assertEqual(rc, 0, out[:400])
        self.assertEqual(json.loads(out)['chart'], data['candidates'][1]['chart'])
        pj = read_json(p2)
        self.assertEqual(pj['figure_id'], 'figure2')
        self.assertEqual(pj['plan']['candidate_index'], 1)
        od = os.path.join(self.tmp, 'fig2_out')
        rc, out = self.run_cli('render', p2, '--input-dir', inp, '--outdir', od)
        self.assertEqual(rc, 0, out[:400])
        self.assertTrue(os.path.isfile(os.path.join(od, 'figure2.svg')))
        full2 = os.path.join(self.tmp, 'cli_cand_run')
        rc, out = self.run_cli('run', case_path, '--outdir', full2, '--candidate', '1', '--figure-id', 'figure2')
        self.assertEqual(rc, 0, out[:400])
        res2 = read_json(os.path.join(full2, 'result.json'))
        self.assertEqual(res2['status'], 'ok')
        self.assertEqual(res2['figures'][0]['chart'], data['candidates'][1]['chart'])
        self.assertEqual(res2['figures'][0]['figure_id'], 'figure2')
        self.assertTrue(os.path.isfile(os.path.join(full2, 'figure2.svg')))
        rc, out = self.run_cli('plan', case_path, '--candidate', '99')
        self.assertEqual(rc, 2, out[:400])
        self.assertFalse(json.loads(out)['ok'])

    def test_cli_roundtrip(self):
        inp = os.path.join(self.tmp, 'cli_input')
        case_path, case = vizkit._demo_data(inp)
        rc, out = self.run_cli('inspect', case_path)
        self.assertEqual(rc, 0, out[:400])
        self.assertIn('recommended: line (R5', out)
        plan_path = os.path.join(self.tmp, 'cli_plan.json')
        rc, out = self.run_cli('plan', case_path, '--out', plan_path)
        self.assertEqual(rc, 0, out[:400])
        self.assertEqual(json.loads(out)['rule'], 'R5')
        od = os.path.join(self.tmp, 'cli_render')
        rc, out = self.run_cli('render', plan_path, '--input-dir', inp, '--outdir', od)
        self.assertEqual(rc, 0, out[:400])
        self.assertTrue(os.path.isfile(os.path.join(od, 'figure1.svg')))
        self.assertTrue(os.path.isfile(os.path.join(od, 'figure1.html')))
        rc, out = self.run_cli('verify', plan_path, '--input-dir', inp, '--outdir', od)
        self.assertEqual(rc, 0, out[:400])
        self.assertTrue(json.loads(out)['ok'])
        full = os.path.join(self.tmp, 'cli_full')
        rc, out = self.run_cli('run', case_path, '--outdir', full)
        self.assertEqual(rc, 0, out[:400])
        res = read_json(os.path.join(full, 'result.json'))
        self.assertEqual(res['status'], 'ok')
        rc, out = self.run_cli('verify', os.path.join(full, 'plan.json'), '--outdir', full, '--result', os.path.join(full, 'result.json'), '--case', case_path, '--input-dir', inp)
        self.assertEqual(rc, 0, out[:400])
        self.assertTrue(json.loads(out)['ok'])

    def test_demo_command(self):
        dd = os.path.join(self.tmp, 'demo')
        rc, out = self.run_cli('demo', '--outdir', dd)
        self.assertEqual(rc, 0, out[:400])
        self.assertIn('not an official score', out)
        rep = read_json(os.path.join(dd, 'demo_report.json'))
        self.assertTrue(rep['skill']['ok'])
        self.assertEqual(rep['skill']['chart'], 'line')
        self.assertEqual(rep['skill']['rule'], 'R5')
        self.assertEqual(rep['skill']['summary']['fail'], 0)
        self.assertEqual(sorted(rep['naive']['failing_checks']), ['V03', 'V14', 'V18'])
        self.assertFalse(rep['naive']['ok'])
        self.assertGreaterEqual(rep['palette']['okabe_ito_report']['min_de_deutan'], 12.0)
        self.assertLess(rep['palette']['naive_rgb_report']['min_de_deutan'], 12.0)
        self.assertTrue(os.path.isfile(os.path.join(dd, 'output', 'result.json')))
        self.assertTrue(os.path.isfile(os.path.join(dd, 'output', 'figure1.svg')))
        self.assertTrue(os.path.isfile(os.path.join(dd, 'naive', 'naive_bars.svg')))


class TestSignificanceStats(unittest.TestCase):
    def test_distribution_functions(self):
        self.assertAlmostEqual(vk_stats.t_two_sided_p(3.674, 4), 0.02132, places=4)
        self.assertAlmostEqual(vk_stats.chi2_sf(3.841, 1), 0.05, places=2)
        self.assertAlmostEqual(vk_stats.f_sf(4.0, 2, 10), 0.0529, places=3)
        self.assertAlmostEqual(vk_stats.betai(2.5, 3.5, 0.4) + vk_stats.betai(3.5, 2.5, 0.6), 1.0, places=9)

    def test_welch_anova_kruskal(self):
        w = vk_stats.welch_t([1.0, 2.0, 3.0], [4.0, 5.0, 6.0])
        self.assertAlmostEqual(w['t'], -3.6742, places=3)
        self.assertAlmostEqual(w['df'], 4.0, places=6)
        self.assertAlmostEqual(w['p'], 0.02131, places=4)
        self.assertAlmostEqual(w['diff'], -3.0)
        self.assertEqual((w['n_a'], w['n_b']), (3, 3))
        self.assertLess(w['ci95'][0], w['diff'])
        self.assertGreater(w['ci95'][1], w['diff'])
        a = vk_stats.anova_oneway([[1.0, 2.0, 3.0], [4.0, 5.0, 6.0], [7.0, 8.0, 9.0]])
        self.assertEqual(a['method'], 'one_way_anova')
        self.assertAlmostEqual(a['F'], 27.0, places=6)
        self.assertEqual((a['df1'], a['df2'], a['k'], a['n']), (2, 6, 3, 9))
        self.assertAlmostEqual(a['eta2'], 0.9, places=6)
        self.assertAlmostEqual(a['p'], 0.001, places=4)
        kw = vk_stats.kruskal([[1.0, 2.0, 3.0], [4.0, 5.0, 6.0], [7.0, 8.0, 9.0]])
        self.assertEqual(kw['method'], 'kruskal_wallis')
        self.assertAlmostEqual(kw['H'], 7.2, places=6)
        self.assertEqual(kw['df'], 2)
        self.assertAlmostEqual(kw['p'], 0.02732, places=4)

    def test_holm_stars_and_letters(self):
        self.assertEqual([round(x, 6) for x in vk_stats.holm([0.01, 0.04, 0.03])], [0.03, 0.06, 0.06])
        self.assertEqual(vk_stats.holm([]), [])
        self.assertEqual(vk_stats.stars(0.0001), '***')
        self.assertEqual(vk_stats.stars(0.004), '**')
        self.assertEqual(vk_stats.stars(0.03), '*')
        self.assertEqual(vk_stats.stars(0.4), 'ns')
        self.assertEqual(vk_stats.stars(0.03, alpha=0.01), 'ns')
        self.assertEqual(vk_stats.compact_letters(['A', 'B', 'C'], {'A': 1.0, 'B': 3.0, 'C': 2.0}, {frozenset(('A', 'C')), frozenset(('B', 'C'))}), {'A': 'a', 'B': 'a', 'C': 'b'})
        self.assertEqual(vk_stats.compact_letters(['A', 'B', 'C'], {'A': 1.0, 'B': 2.0, 'C': 3.0}, set()), {'A': 'a', 'B': 'a', 'C': 'a'})

    def test_compare_groups(self):
        self.assertIsNone(vk_stats.compare_groups(['A'], {'A': [1.0, 2.0, 3.0]}))
        groups = {'Control': [9.8, 10.1, 10.3, 9.9, 10.0], 'Low': [10.1, 10.3, 10.2, 10.4, 10.0], 'High': [14.1, 14.6, 14.3, 14.0, 14.8, 14.4], 'Tiny': [9.0, 9.2]}
        rec = vk_stats.compare_groups(['Control', 'Low', 'High', 'Tiny'], groups, alpha=0.05)
        self.assertTrue(rec['performed'])
        self.assertEqual(rec['method'], 'welch_t')
        self.assertEqual(rec['method_label'], 'two-sided Welch t-test on raw observations')
        self.assertEqual(rec['correction'], 'Holm')
        self.assertEqual(rec['n_pairs'], 3)
        self.assertEqual(rec['groups'], ['Control', 'Low', 'High'])
        self.assertEqual(rec['untested'], ['Tiny'])
        self.assertEqual(len(rec['pairs']), 3)
        for p in rec['pairs']:
            for k in ('diff', 'se', 't', 'df', 'p_raw', 'p_adj', 'ci95', 'cohen_d', 'stars', 'significant'):
                self.assertIn(k, p)
            self.assertEqual(p['significant'], p['p_adj'] < 0.05)
        self.assertIn(('Control', 'High'), set((p['a'], p['b']) for p in rec['pairs'] if p['significant']))
        self.assertEqual(rec['letters']['Control'], rec['letters']['Low'])
        self.assertNotEqual(rec['letters']['High'], rec['letters']['Control'])
        self.assertEqual(rec['omnibus']['method'], 'one_way_anova')
        self.assertIn('kruskal_wallis', rec['omnibus'])
        two = vk_stats.compare_groups(['A', 'B'], {'A': [1.0, 1.2, 1.1, 0.9], 'B': [5.0, 5.4, 5.1, 5.2]})
        self.assertEqual(two['omnibus']['method'], 'welch_t')
        self.assertEqual(two['n_pairs'], 1)
        self.assertEqual(two['untested'], [])

class TestContractAndPlanning(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='viz_plan_')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_contract_synonyms_and_containers(self):
        fields, _raw = vk_io.extract_output_contract({'output_schema': {'type': 'object', 'properties': {'chart': {'type': 'string', 'description': 'chart family'}, 'code': {'description': 'reproduction script'}, 'tests': 'p-values'}}})
        self.assertEqual(fields, [{'name': 'chart', 'spec': 'chart family (type: string)'}, {'name': 'code', 'spec': 'reproduction script'}, {'name': 'tests', 'spec': 'p-values'}])
        fields, _raw = vk_io.extract_output_contract({'output_contract': {'required_fields': ['chart_type', 'code'], 'notes': 'caveats'}})
        self.assertEqual([f['name'] for f in fields], ['chart_type', 'code', 'notes'])
        self.assertEqual(fields[2]['spec'], 'caveats')
        fields, _raw = vk_io.extract_output_contract({'required_outputs': ['chart_type: chart family', {'field': 'caption', 'spec': 'figure legend'}, 'tests']})
        self.assertEqual([(f['name'], f['spec']) for f in fields], [('chart_type', 'chart family'), ('caption', 'figure legend'), ('tests', '')])
        fields, _raw = vk_io.extract_output_contract({'output_contract': ['Deliver a heatmap with a long sentence that is not a field name.', 'tests']})
        self.assertEqual([f['name'] for f in fields], ['tests'])

    def test_contract_tests_enable_significance_text(self):
        text = vk_io.collect_text({'output_contract': {'tests': 'p-values from hypothesis tests'}})
        self.assertIn('significance tests', text)
        self.assertTrue(vk_plan.wants_significance(text))
        self.assertFalse(vk_plan.wants_significance(vk_io.collect_text({'output_contract': {'caption': 'figure caption'}})))

    def test_contract_field_mapping_and_spec_fallback(self):
        self.assertEqual(vk_plan.match_field('tests'), 'significance')
        self.assertEqual(vk_plan.match_field('hypothesis_tests'), 'significance')
        self.assertEqual(vk_plan.match_field('effect_sizes'), 'significance')
        self.assertEqual(vk_plan.match_field('confidence_intervals'), 'significance')
        self.assertEqual(vk_plan.match_field('code'), 'code')
        self.assertEqual(vk_plan.match_field('charts'), 'charts')
        self.assertEqual(vk_plan.match_field('interpretation'), 'interpretation')
        self.assertIsNone(vk_plan.match_field('thumbnail'))
        ctx = {'significance': {'performed': True}, 'code': {'entry_point': 'x'}, 'charts': [{'figure_id': 'figure1'}], 'interpretation': {'summary': 's'}}
        self.assertEqual(vk_plan.match_field_from_spec('p-values from hypothesis tests', ctx), 'significance')
        self.assertEqual(vk_plan.match_field_from_spec('reproduction script', ctx), 'code')
        self.assertEqual(vk_plan.match_field_from_spec('list of figures', ctx), 'charts')
        self.assertEqual(vk_plan.match_field_from_spec('short conclusion', ctx), 'interpretation')
        self.assertIsNone(vk_plan.match_field_from_spec('optional preview image', ctx))
        mapped, unmapped = vk_plan.map_contract([{'name': 'field_x', 'spec': 'p-values from hypothesis tests'}, 'code_output_extra'], ctx)
        self.assertEqual(unmapped, [])
        self.assertEqual(mapped['field_x'], ctx['significance'])
        self.assertEqual(mapped['code_output_extra'], ctx['code'])

    def test_reproduce_command_matches_cli(self):
        ctx = vizkit.contract_context({})
        cmd = ctx['code']['reproduce_command']
        self.assertIn('vizkit.py run /input/case.json', cmd)
        self.assertNotIn('--case', cmd)
        args = vizkit.build_parser().parse_args(cmd.split()[2:])
        self.assertEqual(args.cmd, 'run')
        self.assertEqual(args.case, '/input/case.json')
        self.assertEqual(args.outdir, '/app/output')

    def test_significance_wording_and_requested_charts(self):
        self.assertTrue(vk_plan.wants_significance('Report significance tests for each group.'))
        self.assertTrue(vk_plan.wants_significance(u'请标注显著性差异并添加字母标记'))
        self.assertFalse(vk_plan.wants_significance('Compare mean yield across sites'))
        self.assertFalse(vk_plan.wants_significance('battery ageing test results'))
        self.assertAlmostEqual(vk_plan.sig_alpha('Use alpha = 0.01 for all tests.'), 0.01)
        self.assertAlmostEqual(vk_plan.sig_alpha(u'显著性水平 0.01'), 0.01)
        self.assertAlmostEqual(vk_plan.sig_alpha('no alpha here'), 0.05)
        self.assertAlmostEqual(vk_plan.sig_alpha('alpha = 9'), 0.05)
        req = vk_plan.requested_charts('Draw a heatmap, a scatter plot and a grouped bar chart.')
        self.assertEqual([r['family'] for r in req], ['heatmap_corr', 'scatter', 'bar'])
        self.assertEqual(req[2]['prefer'], 'grouped_bar')
        self.assertEqual(vk_plan.requested_charts('Summarise the table.'), [])

    def test_planner_enables_significance_for_bar_and_box(self):
        grp = ['group,value']
        for g, m in (('A', 10.0), ('B', 10.5), ('C', 14.0)):
            for k in range(6):
                grp.append('%s,%.2f' % (g, m + 0.1 * (k - 2.5)))
        t = make_table(self.tmp, 'g.csv', grp)
        p1 = vk_plan.build_plan([t], text='Compare value across group and add significance letters (alpha = 0.01).', unit_hints={})
        self.assertEqual(p1['chart'], 'bar')
        self.assertTrue(p1['stats'].get('significance'))
        self.assertAlmostEqual(p1['stats'].get('alpha'), 0.01)
        self.assertTrue(any('asterisk' in w for w in p1['plan']['avoid']))
        p2 = vk_plan.build_plan([t], text='Draw a box plot comparing value across group with significance tests.', unit_hints={})
        self.assertEqual(p2['chart'], 'box')
        self.assertTrue(p2['stats'].get('significance'))
        p3 = vk_plan.build_plan([t], text='Compare value across group.', unit_hints={})
        self.assertEqual(p3['chart'], 'bar')
        self.assertFalse((p3.get('stats') or {}).get('significance'))

    def test_tiny_lookup_table_deprioritised(self):
        big = ['grp,val']
        for i in range(30):
            big.append('%s,%.2f' % (['A', 'B', 'C'][i % 3], 10.0 + (i % 3) * 3.0 + (i % 5) * 0.4))
        tiny = ['grp,val', 'A,1.0', 'B,2.0']
        t1 = make_table(self.tmp, 'measurements.csv', big)
        t2 = make_table(self.tmp, 'lookup.csv', tiny)
        cands, _intents = vk_plan.list_candidates([t1, t2], text='Compare val across grp.', unit_hints={})
        self.assertEqual(cands[0]['display'], 'measurements.csv')
        lookup = [c for c in cands if c['display'] == 'lookup.csv']
        self.assertTrue(lookup)
        self.assertLess(lookup[0]['score'], cands[0]['score'])
        self.assertTrue(any('lookup/metadata' in w for w in lookup[0]['why']))

    def test_heatmap_plan_widens_canvas_and_caps_fields(self):
        cols = ['v%d' % i for i in range(1, 14)]
        lines = [','.join(cols)]
        for k in range(10):
            lines.append(','.join('%.3f' % (k * (i + 1) * 0.31 + ((i + k) % 4) * 0.17) for i in range(13)))
        t = make_table(self.tmp, 'wide.csv', lines)
        plan = vk_plan.build_plan([t], text='Show a correlation heatmap of all numeric variables.', unit_hints={})
        self.assertEqual(plan['chart'], 'heatmap_corr')
        self.assertEqual(plan.get('width_mm'), 183.0)
        self.assertEqual(plan.get('height_mm'), 175.0)
        self.assertEqual(plan['options']['fields'], cols)
        fig = vk_chart.render_figure(plan, vk_io.load_source, self.tmp)
        self.assertAlmostEqual(fig['meta']['width_mm'], 183.0)
        self.assertAlmostEqual(fig['meta']['height_mm'], 175.0)
        rep = vk_check.verify_figure(plan, fig['svg'], vk_check.make_loader(self.tmp))
        self.assertTrue(rep['ok'], [c for c in rep['checks'] if c['status'] == 'FAIL'])
        spec17 = dict(plan)
        spec17['options'] = {'fields': cols + ['v14', 'v15', 'v16', 'v17']}
        with self.assertRaises(vk_chart.ChartError):
            vk_chart.render_figure(spec17, vk_io.load_source, self.tmp)

    def test_planned_family_chain_for_named_charts(self):
        big = ['grp,val']
        for i in range(30):
            big.append('%s,%.2f' % (['A', 'B', 'C'][i % 3], 10.0 + (i % 3) * 3.0 + (i % 5) * 0.4))
        t = make_table(self.tmp, 'm.csv', big)
        chain = vk_plan.build_family_chain([t], text='Draw a box plot and a scatter plot.', unit_hints={}, family='box', figure_id='figure2', limit=2)
        self.assertTrue(chain)
        self.assertTrue(all(f['chart'] == 'box' for f in chain))
        self.assertTrue(all(f['figure_id'] == 'figure2' for f in chain))
        self.assertTrue(all(f['plan']['rule'] == 'R6' for f in chain))


class TestSignificanceRenderAndVerify(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='viz_sig_')
        self.groups = {
            'Control': [9.8, 10.1, 10.3, 9.9, 10.0, 10.2, 9.7, 10.4],
            'Low': [10.1, 10.3, 10.2, 10.4, 10.0, 10.25, 9.95, 10.35],
            'High': [14.1, 14.6, 14.3, 14.0, 14.8, 14.4, 14.2, 14.7],
            'Tiny': [9.0, 9.2],
        }
        lines = ['group,value,sub']
        for g, vs in self.groups.items():
            for i, v in enumerate(vs):
                lines.append('%s,%.2f,%s' % (g, v, 'A' if i % 2 == 0 else 'B'))
        write_csv(os.path.join(self.tmp, 'sig.csv'), lines)
        self.loader = vk_check.make_loader(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def sig_spec(self, **kw):
        spec = {'figure_id': 'figure1', 'title': 'Yield by group', 'chart': 'bar', 'source': {'path': 'sig.csv'}, 'encoding': {'x': 'group', 'y': 'value'}, 'stats': {'aggregate': 'mean', 'error_bar': 'sd', 'significance': True}, 'options': {'zero_baseline': True}, 'axes': {}}
        spec.update(kw)
        return spec

    def test_bar_significance_annotations_and_v22(self):
        spec = self.sig_spec()
        fig = vk_chart.render_figure(spec, vk_io.load_source, self.tmp)
        pm = fig['meta']['panels'][0]
        sig = pm['significance']
        self.assertTrue(sig['performed'])
        self.assertEqual(sig['method_label'], 'two-sided Welch t-test on raw observations')
        self.assertEqual(sig['correction'], 'Holm')
        self.assertEqual(sig['groups'], ['Control', 'Low', 'High'])
        self.assertEqual(sig['untested'], ['Tiny'])
        self.assertEqual(len(sig['pairs']), 3)
        self.assertEqual(sig['omnibus']['method'], 'one_way_anova')
        self.assertIn('kruskal_wallis', sig['omnibus'])
        rec = vk_stats.compare_groups(['Control', 'Low', 'High', 'Tiny'], self.groups, alpha=0.05)
        self.assertEqual(sig['letters'], dict(rec['letters']))
        self.assertEqual(sig['letters']['Control'], sig['letters']['Low'])
        self.assertNotEqual(sig['letters']['High'], sig['letters']['Control'])
        for pr, qr in zip(sig['pairs'], rec['pairs']):
            self.assertEqual((pr['a'], pr['b']), (qr['a'], qr['b']))
            self.assertAlmostEqual(pr['p_adj'], qr['p_adj'], places=12)
            self.assertAlmostEqual(pr['t'], qr['t'], places=12)
            self.assertEqual(pr['stars'], qr['stars'])
        svg = fig['svg']
        for role in ('sig-letter', 'sig-bracket', 'sig-stars'):
            self.assertIn('data-role="%s"' % role, svg)
        cap = fig['meta']['caption']
        self.assertIn('Welch t-tests', cap)
        self.assertIn('Holm-adjusted', cap)
        self.assertIn('sharing a letter do not differ', cap)
        self.assertIn('not tested (n < 3): Tiny', cap)
        rep = vk_check.verify_figure(spec, svg, self.loader)
        self.assertTrue(rep['ok'], [c for c in rep['checks'] if c['status'] == 'FAIL'])
        self.assertEqual(rep['summary']['warn'], 0)
        v22 = [c for c in rep['checks'] if c['id'] == 'V22']
        self.assertEqual([c['status'] for c in v22], ['PASS'])
        self.assertIn('3 pairwise Welch t-tests with Holm adjustment', v22[0]['detail'])

    def test_grouped_bar_significance_uses_letters_only(self):
        spec = self.sig_spec(chart='grouped_bar', encoding={'x': 'group', 'y': 'value', 'color': 'sub'})
        fig = vk_chart.render_figure(spec, vk_io.load_source, self.tmp)
        sig = fig['meta']['panels'][0]['significance']
        self.assertTrue(sig['performed'])
        self.assertEqual(len(sig['groups']), 6)
        self.assertEqual(sorted(sig['untested']), ['Tiny|A', 'Tiny|B'])
        self.assertEqual(sig['n_pairs'], 15)
        self.assertIn('Control|A', sig['letters'])
        self.assertNotIn('Tiny|A', sig['letters'])
        self.assertIn('data-role="sig-letter"', fig['svg'])
        self.assertNotIn('data-role="sig-bracket"', fig['svg'])
        rep = vk_check.verify_figure(spec, fig['svg'], self.loader)
        self.assertTrue(rep['ok'], [c for c in rep['checks'] if c['status'] == 'FAIL'])
        self.assertEqual([c['status'] for c in rep['checks'] if c['id'] == 'V22'], ['PASS'])

    def test_box_significance_respects_alpha(self):
        spec = {'figure_id': 'figure1', 'title': 'Score by group', 'chart': 'box', 'source': {'path': 'sig.csv'}, 'encoding': {'x': 'group', 'y': 'value'}, 'stats': {'significance': True, 'alpha': 0.01}, 'options': {}, 'axes': {}}
        fig = vk_chart.render_figure(spec, vk_io.load_source, self.tmp)
        sig = fig['meta']['panels'][0]['significance']
        self.assertTrue(sig['performed'])
        self.assertAlmostEqual(sig['alpha'], 0.01)
        self.assertIn('alpha = 0.01', fig['meta']['caption'])
        self.assertIn('data-role="sig-letter"', fig['svg'])
        self.assertNotIn('data-role="sig-bracket"', fig['svg'])
        rep = vk_check.verify_figure(spec, fig['svg'], self.loader)
        self.assertTrue(rep['ok'], [c for c in rep['checks'] if c['status'] == 'FAIL'])
        self.assertEqual([c['status'] for c in rep['checks'] if c['id'] == 'V22'], ['PASS'])

    def test_tampered_significance_metadata_fails_v22(self):
        spec = self.sig_spec()
        fig = vk_chart.render_figure(spec, vk_io.load_source, self.tmp)
        svg = fig['svg']
        self.assertRegex(svg, r'"p_adj":')
        bad = re.sub(r'("p_adj":\s*)[0-9.eE+-]+', r'\g<1>0.99', svg, count=1)
        self.assertNotEqual(bad, svg)
        rep = vk_check.verify_figure(spec, bad, self.loader)
        self.assertFalse(rep['ok'])
        fails = [c for c in rep['checks'] if c['status'] == 'FAIL']
        self.assertEqual([c['id'] for c in fails], ['V22'])
        self.assertIn('recomputes to', fails[0]['detail'])

    def test_missing_significance_block_and_caption_warn(self):
        spec = self.sig_spec()
        nosig = self.sig_spec(stats={'aggregate': 'mean', 'error_bar': 'sd'})
        fig = vk_chart.render_figure(nosig, vk_io.load_source, self.tmp)
        self.assertNotIn('data-role="sig-letter"', fig['svg'])
        rep = vk_check.verify_figure(spec, fig['svg'], self.loader)
        self.assertFalse(rep['ok'])
        fails = [c for c in rep['checks'] if c['status'] == 'FAIL']
        self.assertEqual([c['id'] for c in fails], ['V22'])
        self.assertIn('no significance block', fails[0]['detail'])
        custom = self.sig_spec(caption='Average value per group.')
        fig2 = vk_chart.render_figure(custom, vk_io.load_source, self.tmp)
        rep2 = vk_check.verify_figure(custom, fig2['svg'], self.loader)
        v22 = [c for c in rep2['checks'] if c['id'] == 'V22']
        self.assertEqual([c['status'] for c in v22], ['WARN'])
        self.assertIn('does not define', v22[0]['detail'])


class TestMultiFigurePipeline(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='viz_multi_')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_multi_figure_task_and_contract(self):
        inp = os.path.join(self.tmp, 'input')
        lines = ['group,value,x']
        vals = {'Control': [9.8, 10.1, 10.3, 9.9, 10.0, 10.2, 9.7, 10.4], 'Low': [10.7, 10.9, 10.5, 11.0, 10.8, 10.6, 11.1, 10.4], 'High': [14.1, 14.6, 14.3, 14.0, 14.8, 14.4, 14.2, 14.7]}
        k = 0
        for g, vs in vals.items():
            for v in vs:
                k += 1
                lines.append('%s,%.2f,%.3f' % (g, v, 0.5 * v + 0.1 * k + (k % 3) * 0.2))
        write_csv(os.path.join(inp, 'trial.csv'), lines)
        task = ('Compare value across the three groups with a bar chart and report significance tests. '
                'Also draw a scatter plot of value against x with a regression line. Deliver SVG figures, captions and result.json.')
        write_text(os.path.join(inp, 'task.md'), task)
        case = {'case_id': 'multi-1', 'input_files': ['trial.csv'], 'output_contract': ['figure_files', 'chart_type', 'caption', 'charts', 'code', 'tests', 'interpretation']}
        case_path = write_text(os.path.join(inp, 'case.json'), json.dumps(case))
        out = os.path.join(self.tmp, 'out')
        res = vizkit.run_case(case, case_path, inp, out)
        self.assertEqual(res['status'], 'ok', res.get('error'))
        self.assertEqual([f['figure_id'] for f in res['figures']], ['figure1', 'figure2'])
        self.assertEqual([f['chart'] for f in res['figures']], ['bar', 'scatter'])
        self.assertEqual(res['figures'][0]['plan']['rule'], 'R2')
        self.assertEqual(res['figures'][1]['plan']['rule'], 'R3')
        self.assertEqual([a['path'] for a in res['artifacts']], ['figure1.svg', 'figure1.html', 'plan.json', 'figure2.svg', 'figure2.html', 'plan2.json', 'verification.json'])
        for a in res['artifacts']:
            raw = read_bytes(os.path.join(out, a['path']))
            self.assertEqual(len(raw), a['bytes'], a['path'])
            self.assertEqual(hashlib.sha256(raw).hexdigest(), a['sha256'], a['path'])
        self.assertTrue(res['verification']['ok'])
        self.assertEqual(res['verification']['summary']['fail'], 0)
        figver = res['verification']['figure']
        self.assertEqual([f['figure_id'] for f in figver['figures']], ['figure1', 'figure2'])
        self.assertEqual(figver['summary']['total'], len(figver['checks']))
        self.assertTrue(any(c.get('figure') == 'figure2' for c in figver['checks']))
        self.assertFalse(any(c['status'] == 'FAIL' for c in figver['checks']))
        self.assertTrue(any(c.get('panel') == 'figure2/p1' and c['status'] == 'PASS' for c in figver['checks']))
        self.assertIsNone(res.get('error'))
        sig = res.get('significance')
        self.assertIsInstance(sig, dict)
        self.assertTrue(sig['performed'])
        self.assertEqual(sig['panels'][0]['figure_id'], 'figure1')
        self.assertEqual(sig['panels'][0]['method'], 'welch_t')
        self.assertEqual(len(sig['panels'][0]['pairs']), 3)
        self.assertEqual(sig['panels'][0]['omnibus']['method'], 'one_way_anova')
        self.assertTrue(any(p['significant'] for p in sig['panels'][0]['pairs']))
        self.assertTrue(all('ci95' in p and 'cohen_d' in p for p in sig['panels'][0]['pairs']))
        self.assertIn('data-role="sig-letter"', read_bytes(os.path.join(out, 'figure1.svg')).decode('utf-8'))
        self.assertEqual(res['contract']['unmapped'], [])
        self.assertEqual(res['contract']['mapped'], ['figure_files', 'chart_type', 'caption', 'charts', 'code', 'tests', 'interpretation'])
        self.assertEqual([c['figure_id'] for c in res['charts']], ['figure1', 'figure2'])
        self.assertEqual(res['charts'][0]['files'], ['figure1.svg', 'figure1.html'])
        self.assertEqual(res['charts'][1]['files'], ['figure2.svg', 'figure2.html'])
        self.assertEqual(res['chart_type'], 'bar')
        self.assertTrue(res['code']['stdlib_only'])
        self.assertEqual(len(res['code']['modules']), 7)
        self.assertTrue(res['tests']['performed'])
        self.assertEqual(res['tests']['summary'], sig['summary'])
        self.assertEqual(res['interpretation']['summary'], res['summary_text'])
        self.assertIn('Bar chart of value against group', res['summary_text'])
        self.assertIn('Scatter plot of ', res['summary_text'])
        self.assertEqual([x['figure_id'] for x in res['export']['figures']], ['figure1', 'figure2'])
        self.assertEqual([x['width_mm'] for x in res['export']['figures']], [89.0, 89.0])
        self.assertTrue(any('Significance markers' in u for u in res['uncertainty']))
        self.assertTrue(any('Multi-figure task' in m for m in res['method']))
        self.assertTrue(any('figure2' in n for n in res['notes']))
        disk = read_json(os.path.join(out, 'result.json'))
        self.assertEqual(disk['status'], 'ok')
        self.assertEqual(len(disk['figures']), 2)
        self.assertEqual(len(disk['artifacts']), 7)
        self.assertTrue(os.path.isfile(os.path.join(out, 'plan2.json')))
        out2 = os.path.join(self.tmp, 'out2')
        vizkit.run_case(case, case_path, inp, out2)
        for nm in ('figure1.svg', 'figure1.html', 'plan.json', 'figure2.svg', 'figure2.html', 'plan2.json', 'verification.json', 'result.json'):
            self.assertEqual(read_bytes(os.path.join(out, nm)), read_bytes(os.path.join(out2, nm)), nm)

    def test_single_figure_result_has_no_extra_keys(self):
        inp = os.path.join(self.tmp, 'single')
        case_path, case = vizkit._demo_data(inp)
        res = vizkit.run_case(case, case_path, inp, os.path.join(self.tmp, 'single_out'))
        self.assertEqual(res['status'], 'ok')
        self.assertEqual(len(res['figures']), 1)
        self.assertEqual([a['path'] for a in res['artifacts']], ['figure1.svg', 'figure1.html', 'plan.json', 'verification.json'])
        self.assertNotIn('significance', res)
        self.assertNotIn('figures', res['verification']['figure'])
        self.assertNotIn('figures', res['export'])
        self.assertNotIn('charts', res['contract']['mapped'])


class TestRobustPlanningAndCanvas(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='viz_hard_')
        self.loader = vk_check.make_loader(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_header_comma_inside_brackets_is_repaired(self):
        p = write_csv(os.path.join(self.tmp, 'mix.csv'), [
            'group,age,strength (MPa, megapascals)',
            'A,7,32.5', 'A,14,41.0', 'B,7,28.0', 'B,14,36.5'])
        header, rows, note = vk_io.load_delimited(p)
        self.assertEqual(header, ['group', 'age', 'strength (MPa, megapascals)'])
        self.assertEqual(note['ragged_rows'], 0)
        self.assertEqual(len(note['header_repairs']), 1)
        hr = note['header_repairs'][0]
        self.assertEqual(hr['merged_from'], ['strength (MPa', 'megapascals)'])
        self.assertEqual(hr['merged_name'], 'strength (MPa, megapascals)')
        self.assertEqual((hr['header_cells'], hr['data_fields']), (4, 3))
        self.assertEqual(rows[0]['strength (MPa, megapascals)'], '32.5')
        p2 = write_csv(os.path.join(self.tmp, 'quoted.csv'), ['"x, y",b', '1,2', '3,4'])
        header2, rows2, note2 = vk_io.load_delimited(p2)
        self.assertEqual(header2, ['x, y', 'b'])
        self.assertFalse(note2.get('header_repairs'))

    def test_short_label_and_auto_title(self):
        self.assertEqual(S.short_label('Cement (component 1)(kg in a m^3 mixture)'), 'Cement')
        self.assertEqual(S.short_label('Concrete compressive strength(MPa, megapascals)'), 'Concrete compressive strength')
        self.assertEqual(S.short_label('od280/od315_of_diluted_wines'), 'od280/od315_of_diluted_wines')
        self.assertEqual(S.short_label('temp\uff08\u00b0C\uff09'), 'temp')
        cut = S.short_label('x' * 40, 12)
        self.assertEqual(len(cut), 12)
        self.assertTrue(cut.endswith(chr(0x2026)))
        title = vk_plan.auto_title({'chart': 'bar', 'encoding': {'x': 'Age (day)', 'y': 'Concrete compressive strength(MPa, megapascals)'}})
        self.assertEqual(title, 'Concrete compressive strength by Age')
        self.assertEqual(vk_plan.auto_title({'chart': 'grouped_bar', 'encoding': {'x': 'class', 'series': ['alcohol', 'flavanoids']}}), 'alcohol, flavanoids by class')

    def test_target_aware_scatter_keeps_response_on_y(self):
        lines = ['Age,Cement,Strength']
        for i in range(20):
            age = 5 + (i * 7) % 17
            lines.append('%d,%.2f,%.2f' % (age, (i * 11) % 13 + 0.1 * i, 2.0 * age + (i % 3) * 0.3))
        t = make_table(self.tmp, 'mix3.csv', lines)
        text = 'Plot Strength against Age and Cement as a scatter plot.'
        self.assertEqual(vk_plan.find_target(text, ['Age', 'Cement', 'Strength']), 'Strength')
        self.assertEqual(vk_plan.find_target('Show how Age and Cement affect Strength.', ['Age', 'Cement', 'Strength']), 'Strength')
        self.assertEqual(vk_plan.find_target('Strength is the outcome; plot Age versus Strength.', ['Age', 'Cement', 'Strength']), 'Strength')
        plan = vk_plan.build_plan([t], text=text, unit_hints={})
        self.assertEqual(plan['chart'], 'scatter')
        self.assertEqual(plan['encoding']['y'], 'Strength')
        self.assertEqual(plan['encoding']['x'], 'Age')
        self.assertEqual(plan['title'], 'Strength vs Age')
        sc = [c for c in plan['plan_candidates'] if c['chart'] == 'scatter']
        self.assertEqual(len(sc), 2)
        self.assertTrue(all(c['encoding']['y'] == 'Strength' for c in sc))

    def test_target_scatter_prefers_explicitly_named_predictor(self):
        lines = ['Cement,Water,Strength']
        for i in range(30):
            c = 100.0 + (i % 10) * 5.0
            w = 150.0 + ((i * 3) % 10) * 4.0
            s = 20.0 + 0.4 * ((i % 10) * 5.0) - 0.55 * (((i * 3) % 10) * 4.0) + (i % 5) * 0.1
            lines.append('%.1f,%.1f,%.2f' % (c, w, s))
        t = make_table(self.tmp, 'mix4.csv', lines)
        text = 'Draw a scatter plot of Strength against Cement.'
        self.assertEqual(vk_plan.find_target(text, ['Cement', 'Water', 'Strength']), 'Strength')
        plan = vk_plan.build_plan([t], text=text, unit_hints={})
        self.assertEqual(plan['chart'], 'scatter')
        self.assertEqual(plan['encoding']['y'], 'Strength')
        self.assertEqual(plan['encoding']['x'], 'Cement')
        plan2 = vk_plan.build_plan([t], text='Draw a scatter plot of Strength against Water.', unit_hints={})
        self.assertEqual(plan2['encoding']['x'], 'Water')

    def test_mentioned_counts_exclude_integer_group_code(self):
        self.assertEqual(vk_plan.mentioned_counts('Show a correlation heatmap of the three chemical features across class.'), {3})
        self.assertEqual(vk_plan.mentioned_counts('heatmap of 13 chemical features'), {13})
        self.assertEqual(vk_plan.mentioned_counts('heatmap of all numeric variables'), set())
        lines = ['class,a1,a2,a3']
        for i in range(12):
            lines.append('%d,%.3f,%.3f,%.3f' % (1 + i % 3, 0.5 * i + 0.1, 3.0 - 0.2 * i, 1.0 + (i % 4) * 0.7))
        t = make_table(self.tmp, 'wineish.csv', lines)
        p1 = vk_plan.build_plan([t], text='Show a correlation heatmap of the three numeric features across class.', unit_hints={})
        self.assertEqual(p1['chart'], 'heatmap_corr')
        self.assertEqual(p1['options']['fields'], ['a1', 'a2', 'a3'])
        p2 = vk_plan.build_plan([t], text='Show a correlation heatmap of all numeric variables.', unit_hints={})
        self.assertEqual(p2['chart'], 'heatmap_corr')
        self.assertEqual(p2['options']['fields'], ['class', 'a1', 'a2', 'a3'])

    def test_heatmap_canvas_adapts_to_labels_and_size(self):
        self.assertEqual(vk_plan._heatmap_canvas(['a', 'b', 'c', 'd']), (89.0, 82.0))
        self.assertEqual(vk_plan._heatmap_canvas(['v%d' % i for i in range(13)]), (183.0, 175.0))
        conc = ['Cement', 'Blast Furnace Slag', 'Fly Ash', 'Water', 'Superplasticizer', 'Coarse Aggregate', 'Fine Aggregate', 'Age', 'Concrete compressive strength']
        self.assertEqual(vk_plan._heatmap_canvas(conc), (183.0, 110.0))
        long_names = ['very_long_measurement_name_%d' % i for i in range(9)]
        self.assertEqual(vk_plan._heatmap_canvas(long_names)[0], 183.0)


class TestWideSeriesVerificationAndCanvas(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='viz_wide_')
        self.loader = vk_check.make_loader(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_wide_grouped_bar_significance_and_verify(self):
        lines = ['group,alpha,beta,gamma']
        for i in range(12):
            g = ['G1', 'G2', 'G3'][i % 3]
            lines.append('%s,%.2f,%.2f,%.2f' % (g, 10.0 + (i % 3) * 2.0 + 0.05 * (i % 4), 5.0 + (i % 3) * 0.4 + 0.02 * (i % 5), 2.0 + (i % 2) * 1.5 + 0.03 * (i % 4)))
        write_csv(os.path.join(self.tmp, 'wide.csv'), lines)
        spec = {'figure_id': 'figure1', 'title': 'Measures by group', 'chart': 'grouped_bar', 'source': {'path': 'wide.csv'},
                'encoding': {'x': 'group', 'y': 'alpha', 'series': ['alpha', 'beta', 'gamma']},
                'stats': {'aggregate': 'mean', 'error_bar': 'sd', 'significance': True}, 'options': {'zero_baseline': True}, 'axes': {},
                'width_mm': 183.0, 'height_mm': 95.0}
        fig = vk_chart.render_figure(spec, vk_io.load_source, self.tmp)
        pm = fig['meta']['panels'][0]
        self.assertEqual(pm['chart'], 'grouped_bar')
        self.assertEqual(pm['series_list'], ['alpha', 'beta', 'gamma'])
        self.assertEqual(pm['encoding'], {'x': 'group', 'y': 'alpha', 'series': ['alpha', 'beta', 'gamma']})
        sig = pm['significance']
        self.assertTrue(sig['performed'])
        self.assertEqual(sig['structure'], 'within_series')
        self.assertEqual(len(sig['pairs']), 9)
        self.assertEqual([p['series'] for p in sig['per_series']], ['alpha', 'beta', 'gamma'])
        self.assertTrue(all(p['performed'] for p in sig['per_series']))
        self.assertIn('G3|alpha', sig['letters'])
        adj = vk_stats.holm([q['p_raw'] for q in sig['pairs']])
        self.assertTrue(all(abs(a - q['p_adj']) < 1e-12 for a, q in zip(adj, sig['pairs'])))
        svg = fig['svg']
        self.assertEqual(svg.count('data-role="mark"'), 9)
        self.assertEqual(svg.count('data-role="errorbar"'), 9)
        self.assertEqual(svg.count('data-role="sig-letter"'), 9)
        self.assertEqual(svg.count('data-role="sig-bracket"'), 0)
        self.assertIn('within each series', fig['meta']['caption'])
        rep = vk_check.verify_figure(spec, svg, self.loader)
        self.assertTrue(rep['ok'], [c for c in rep['checks'] if c['status'] == 'FAIL'])
        self.assertEqual([c['status'] for c in rep['checks'] if c['status'] != 'PASS'], [])
        v22 = [c for c in rep['checks'] if c['id'] == 'V22']
        self.assertEqual([c['status'] for c in v22], ['PASS'])
        self.assertIn('within-series Welch t-tests', v22[0]['detail'])
        self.assertTrue(any(c['id'] == 'V23' and c['status'] == 'PASS' for c in rep['checks']))
        bad = re.sub(r'("p_adj":\s*)[0-9.eE+-]+', r'\g<1>0.99', svg, count=1)
        self.assertNotEqual(bad, svg)
        rep_bad = vk_check.verify_figure(spec, bad, self.loader)
        self.assertEqual([c['id'] for c in rep_bad['checks'] if c['status'] == 'FAIL'], ['V22'])

    def test_planned_wide_grouped_bar_uses_double_column_canvas(self):
        lines = ['site,alpha,beta,gamma']
        for i in range(15):
            lines.append('%s,%.2f,%.2f,%.2f' % (['S1', 'S2', 'S3'][i % 3], 4.0 + (i % 3) * 1.2 + 0.1 * (i % 4), 2.0 + (i % 3) * 0.5 + 0.05 * (i % 5), 1.0 + (i % 2) * 0.8 + 0.07 * (i % 4)))
        t = make_table(self.tmp, 'wideplan.csv', lines)
        plan = vk_plan.build_plan([t], text='Draw a grouped bar chart of alpha, beta and gamma by site.', unit_hints={})
        self.assertEqual(plan['chart'], 'grouped_bar')
        self.assertEqual(plan['encoding']['x'], 'site')
        self.assertEqual(plan['encoding']['series'], ['alpha', 'beta', 'gamma'])
        self.assertEqual((plan.get('width_mm'), plan.get('height_mm')), (183.0, 95.0))
        self.assertEqual(plan['title'], 'alpha, beta, gamma by site')
        fig = vk_chart.render_figure(plan, vk_io.load_source, self.tmp)
        rep = vk_check.verify_figure(plan, fig['svg'], self.loader)
        self.assertTrue(rep['ok'], [c for c in rep['checks'] if c['status'] == 'FAIL'])
        self.assertTrue(any(c['id'] == 'V23' and c['status'] == 'PASS' for c in rep['checks']))

    def test_heatmap_short_labels_keep_full_names_in_metadata(self):
        header = '"Cement (component 1)(kg in a m^3 mixture)","Water (kg/m^3)","Strength (MPa)"'
        lines = [header]
        for i in range(8):
            lines.append('%.2f,%.2f,%.2f' % (100 + i * 3.0, 180 - i * 2.5, 20 + i * 2.0 + (i % 3) * 1.5))
        t = make_table(self.tmp, 'conc.csv', lines)
        full = ['Cement (component 1)(kg in a m^3 mixture)', 'Water (kg/m^3)', 'Strength (MPa)']
        plan = vk_plan.build_plan([t], text='Show a correlation heatmap of all numeric variables.', unit_hints={})
        self.assertEqual(plan['chart'], 'heatmap_corr')
        self.assertEqual(plan['options']['fields'], full)
        fig = vk_chart.render_figure(plan, vk_io.load_source, self.tmp)
        pm = fig['meta']['panels'][0]
        self.assertEqual(pm['stats']['fields'], full)
        self.assertEqual(pm['display_labels'], ['Cement', 'Water', 'Strength'])
        ticks = dict(re.findall(r'data-role="tick-label" data-axis="y" data-value="([^"]+)" data-panel="[^"]*">([^<]+)<', fig['svg']))
        self.assertEqual(ticks[full[0]], 'Cement')
        self.assertEqual(ticks[full[1]], 'Water')
        self.assertEqual(ticks[full[2]], 'Strength')
        self.assertIn('labels abbreviated', fig['meta']['caption'])
        rep = vk_check.verify_figure(plan, fig['svg'], self.loader)
        self.assertTrue(rep['ok'], [c for c in rep['checks'] if c['status'] == 'FAIL'])

    def test_v23_canvas_bounds_detects_overflow(self):
        lines = ['group,value']
        for i in range(12):
            lines.append('%s,%.2f' % (['A', 'B', 'C'][i % 3], 10.0 + (i % 3) * 3.0 + 0.1 * (i % 4)))
        write_csv(os.path.join(self.tmp, 'grp.csv'), lines)
        spec = {'figure_id': 'figure1', 'title': 'Value by group', 'chart': 'bar', 'source': {'path': 'grp.csv'}, 'encoding': {'x': 'group', 'y': 'value'}, 'stats': {'aggregate': 'mean', 'error_bar': 'sd'}, 'options': {'zero_baseline': True}, 'axes': {}}
        fig = vk_chart.render_figure(spec, vk_io.load_source, self.tmp)
        rep = vk_check.verify_figure(spec, fig['svg'], self.loader)
        self.assertTrue(rep['ok'])
        self.assertTrue(any(c['id'] == 'V23' and c['status'] == 'PASS' for c in rep['checks']))
        bad = fig['svg'].replace('</svg>', '<rect x="900" y="12" width="40" height="10" fill="#333333"></rect></svg>')
        rep_bad = vk_check.verify_figure(spec, bad, self.loader)
        self.assertFalse(rep_bad['ok'])
        fails = [c for c in rep_bad['checks'] if c['status'] == 'FAIL']
        self.assertEqual([c['id'] for c in fails], ['V23'])
        self.assertIn('overflows', fails[0]['detail'])
        bg = fig['svg'].replace('</svg>', '<rect x="-80" y="-40" width="900" height="700" data-role="background" fill="none"></rect></svg>')
        rep_bg = vk_check.verify_figure(spec, bg, self.loader)
        self.assertTrue(rep_bg['ok'], [c for c in rep_bg['checks'] if c['status'] == 'FAIL'])

    def test_pipeline_header_repair_wide_bars_and_heatmap(self):
        inp = os.path.join(self.tmp, 'input')
        lines = ['group,alpha,beta,score (pts, raw)']
        for i in range(12):
            g = ['G1', 'G2', 'G3'][i % 3]
            lines.append('%s,%.2f,%.2f,%.2f' % (g, 8.0 + (i % 3) * 2.5 + 0.1 * (i % 4), 4.0 + (i % 3) * 0.8 + 0.05 * (i % 5), 50.0 + (i % 3) * 9.0 + 0.7 * (i % 4)))
        write_csv(os.path.join(inp, 'trial.csv'), lines)
        task = 'Show a grouped bar chart of alpha and beta by group, and a correlation heatmap of the numeric variables. Report significance tests.'
        write_text(os.path.join(inp, 'task.md'), task)
        case = {'case_id': 'wide-1', 'input_files': ['trial.csv'], 'output_contract': ['figure_files', 'chart_type', 'caption', 'summary_statistics', 'verification']}
        case_path = write_text(os.path.join(inp, 'case.json'), json.dumps(case))
        out = os.path.join(self.tmp, 'out')
        res = vizkit.run_case(case, case_path, inp, out)
        self.assertEqual(res['status'], 'ok', res.get('error'))
        self.assertEqual([f['chart'] for f in res['figures']], ['grouped_bar', 'heatmap_corr'])
        self.assertEqual(res['figures'][0]['encoding']['series'], ['alpha', 'beta'])
        self.assertEqual([(f['width_mm'], f['height_mm']) for f in res['export']['figures']], [(183.0, 95.0), (89.0, 82.0)])
        self.assertEqual(read_json(os.path.join(out, 'plan2.json'))['options']['fields'], ['alpha', 'beta', 'score (pts, raw)'])
        self.assertEqual(len(res['sources'][0]['header_repairs']), 1)
        self.assertEqual(res['cleaning']['sources'][0]['header_repairs'][0]['merged_name'], 'score (pts, raw)')
        self.assertTrue(any('comma-separated cells' in n for n in res['notes']))
        self.assertTrue(any('within a measure series' in u for u in res['uncertainty']))
        self.assertTrue(any('within each measure series' in u for u in res['uncertainty']))
        sigp = res['significance']['panels'][0]
        self.assertEqual(sigp.get('structure'), 'within_series')
        self.assertEqual(sorted(ps['series'] for ps in sigp.get('per_series') or []), ['alpha', 'beta'])
        self.assertEqual(res['figures'][0]['significance'][0].get('structure'), 'within_series')
        self.assertTrue(res['verification']['ok'], res['verification']['summary'])

if __name__ == '__main__':
    unittest.main()
