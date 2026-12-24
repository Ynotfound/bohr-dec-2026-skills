"""Regression tests for the plugin-personal skill (all inputs are synthetic self-made samples)."""

import csv
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SKILL = REPO / 'skills' / 'plugin-personal'
SCRIPTS = SKILL / 'scripts'
ASSETS = SKILL / 'assets'
EXPECTED = ASSETS / 'expected_output'
SCRIPT = SCRIPTS / 'plugin_personal.py'
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import pp_check  # noqa: E402
import pp_core  # noqa: E402
import pp_tables  # noqa: E402
import pp_units  # noqa: E402
import plugin_personal  # noqa: E402

RUN_OUTPUTS = ['ledger.json', 'compare.csv', 'compare.md', 'provenance.md',
               'draft_check.json', 'result.json']


def run_cli(*args, cwd=None):
    return subprocess.run([sys.executable, '-B', '-X', 'utf8', str(SCRIPT)] + [str(a) for a in args],
                          capture_output=True, text=True, encoding='utf8',
                          cwd=str(cwd) if cwd else None)


def write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf8', newline='\n')
    return path


def copy_sample(dst):
    dst = Path(dst)
    shutil.copytree(ASSETS / 'tables', dst / 'tables')
    shutil.copyfile(ASSETS / 'draft.md', dst / 'draft.md')
    shutil.copyfile(ASSETS / 'sample_case.json', dst / 'case.json')
    return dst / 'case.json'


def entries_of(result):
    return {e['id']: e for e in result['entries']}


def check_map(result):
    return {c['id']: c['passed'] for c in result['checks']}


class TestUnitsAndTables(unittest.TestCase):
    def test_normalize_unit_aliases(self):
        cases = {
            'mAh g-1': 'mAh/g', 'mA h g^-1': 'mAh/g', 'mAh/g': 'mAh/g', 'mAh·g-1': 'mAh/g',
            '℃': '°C', 'degC': '°C', '°C': '°C', 'um': 'µm', 'μm': 'µm', 'µm': 'µm',
            'mA cm-2': 'mA/cm²', 'mg cm-2': 'mg/cm²', 'M': 'mol/L', 'm': 'm', 'mol L-1': 'mol/L',
            'wt.%': 'wt%', 'pct': '%', '%': '%', 'hr': 'h', 'Ah kg-1': 'Ah/kg',
            'Wh kg-1': 'Wh/kg', 'mA h/g': 'mAh/g',
        }
        for raw, canon in cases.items():
            info = pp_units.normalize_unit(raw)
            self.assertEqual(info['canonical'], canon, raw)
            self.assertTrue(info['known'], raw)
        self.assertEqual(pp_units.normalize_unit('mAh g-1')['dimension'], 'specific_capacity')
        self.assertEqual(pp_units.normalize_unit('M')['dimension'], 'concentration')
        unk = pp_units.normalize_unit('furlong')
        self.assertFalse(unk['known'])
        self.assertEqual(unk['canonical'], 'furlong')
        self.assertEqual(unk['dimension'], 'unknown')
        emp = pp_units.normalize_unit('')
        self.assertIsNone(emp['canonical'])
        self.assertEqual(emp['dimension'], 'unitless')

    def test_parse_cell_variants(self):
        p = pp_units.parse_cell('312 ± 3 mAh g-1')
        self.assertTrue(p['ok'])
        self.assertEqual(p['value_decimal'], '312')
        self.assertEqual(p['uncertainty'], '3')
        self.assertEqual(p['unit_raw'], 'mAh g-1')
        self.assertEqual(p['unit_canonical'], 'mAh/g')
        self.assertEqual(p['unit_from'], 'cell')
        p = pp_units.parse_cell('84.6%')
        self.assertEqual((p['value_decimal'], p['unit_canonical']), ('84.6', '%'))
        p = pp_units.parse_cell('−20', '°C')
        self.assertEqual((p['value_decimal'], p['unit_canonical'], p['unit_from']), ('-20', '°C', 'header'))
        p = pp_units.parse_cell('1,200.50 mg')
        self.assertEqual((p['value_decimal'], p['unit_canonical'], p['uncertainty']), ('1200.5', 'mg', None))
        p = pp_units.parse_cell('1.2e-3 M')
        self.assertEqual((p['value_decimal'], p['unit_canonical']), ('0.0012', 'mol/L'))
        p = pp_units.parse_cell('3.1×10^2 Wh/kg')
        self.assertEqual((p['value_decimal'], p['unit_canonical']), ('310', 'Wh/kg'))
        p = pp_units.parse_cell('1.20')
        self.assertEqual((p['value_decimal'], p['unit_canonical'], p['unit_from']), ('1.2', None, 'none'))
        self.assertEqual(pp_units.parse_cell('  ')['error'], 'empty_cell')
        for bad in ('n.d.', '10-20 nm', '<0.1 nm', '(312) mAh/g', 'abc'):
            q = pp_units.parse_cell(bad, 'mAh/g')
            self.assertFalse(q['ok'], bad)
            self.assertEqual(q['error'], 'non_numeric_cell', bad)
            self.assertIsNone(q['value_decimal'])

    def test_header_unit_and_base(self):
        self.assertEqual(pp_units.header_unit('Capacity (mAh g-1)'), 'mAh g-1')
        self.assertEqual(pp_units.header_unit('Pressure [MPa]'), 'MPa')
        self.assertEqual(pp_units.header_unit('Cycles'), '')
        self.assertEqual(pp_units.header_unit('Sample name'), '')
        self.assertEqual(pp_units.header_base('Capacity (mAh g-1)'), 'Capacity')
        self.assertEqual(pp_units.header_base('Cycles'), 'Cycles')

    def test_delimited_table_with_quoted_multiline_cell(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = write(Path(tmp) / 'q.csv',
                      'name,note,value (mV)\n"a,1","line1\nline2",12\nb,plain,7\n')
            t = pp_tables.load_table(p)
            self.assertEqual(t['format'], 'csv')
            self.assertEqual(t['header'], ['name', 'note', 'value (mV)'])
            self.assertEqual(t['n_rows'], 2)
            self.assertEqual(t['rows'][0][0], 'a,1')
            self.assertEqual(t['rows'][0][1], 'line1\nline2')
            self.assertEqual(t['row_lines'], [3, 4])
            self.assertEqual(t['row_start_lines'], [2, 4])
            self.assertEqual(len(t['sha256']), 64)

    def test_semicolon_tsv_markdown_json_tables(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            semi = pp_tables.load_table(write(tmp / 's.csv', 'Sample;Value (h)\nA;2.5\nB;3.5\n'))
            self.assertEqual(semi['format'], 'semicolon')
            self.assertEqual(semi['header'], ['Sample', 'Value (h)'])
            tsv = pp_tables.load_table(write(tmp / 't.tsv', 'Sample\tRate (C)\nA\t0.5\n'))
            self.assertEqual(tsv['format'], 'tsv')
            self.assertEqual(tsv['rows'], [['A', '0.5']])
            md = pp_tables.load_table(write(tmp / 'm.md', '| Sample | Note |\n| --- | --- |\n| A \\| B | 1 |\n| C | 2 |\n'))
            self.assertEqual(md['format'], 'markdown')
            self.assertEqual(md['rows'][0], ['A | B', '1'])
            self.assertEqual(md['row_lines'], [3, 4])
            js = pp_tables.load_table(write(tmp / 'j1.json', json.dumps(
                {'columns': ['Sample', 'P'], 'rows': [['A', '1'], {'Sample': 'B', 'P': '2'}]})))
            self.assertEqual(js['format'], 'json')
            self.assertEqual(js['rows'], [['A', '1'], ['B', '2']])
            self.assertEqual(js['row_lines'], [None, None])
            js2 = pp_tables.load_table(write(tmp / 'j2.json', json.dumps(
                [{'Sample': 'A', 'T': '25'}, {'Sample': 'B', 'T': '30'}])))
            self.assertEqual(js2['header'], ['Sample', 'T'])
            self.assertEqual(js2['rows'], [['A', '25'], ['B', '30']])

    def test_table_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            for name, text in (('empty.csv', ''), ('headonly.csv', 'a,b\n'),
                               ('bad.json', '{not json'), ('obj.json', '{"x": 1}')):
                p = write(tmp / name, text)
                with self.assertRaises(pp_tables.TableError):
                    pp_tables.load_table(p)
            with self.assertRaises(pp_tables.TableError):
                pp_tables.load_table(tmp / 'missing.csv')
            binary = tmp / 'bin.csv'
            binary.write_bytes(b'\xff\xfe\x00\x81')
            with self.assertRaises(pp_tables.TableError):
                pp_tables.load_table(binary)

    def test_column_and_row_resolution(self):
        table = {'header': ['Sample', 'Capacity (mAh g-1)', 'Rate (C)'], 'n_rows': 2,
                 'rows': [['A', '312', '0.2'], ['B', '287', '0.2']]}
        self.assertEqual(pp_tables.col_letter(0), 'A')
        self.assertEqual(pp_tables.col_letter(25), 'Z')
        self.assertEqual(pp_tables.col_letter(26), 'AA')
        self.assertEqual(pp_tables.resolve_column(table, 'Capacity (mAh g-1)'), 1)
        self.assertEqual(pp_tables.resolve_column(table, 'capacity (mah g-1)'), 1)
        self.assertEqual(pp_tables.resolve_column(table, 'C'), 2)
        self.assertEqual(pp_tables.resolve_column(table, '#2'), 1)
        self.assertEqual(pp_tables.resolve_column(table, 3), 2)
        with self.assertRaises(pp_tables.TableError):
            pp_tables.resolve_column(table, 'Missing')
        with self.assertRaises(pp_tables.TableError):
            pp_tables.resolve_column(table, 'Z')
        self.assertEqual(pp_tables.resolve_row(table, row=1), 0)
        self.assertEqual(pp_tables.resolve_row(table, row='2'), 1)
        with self.assertRaises(pp_tables.TableError):
            pp_tables.resolve_row(table, row=3)
        with self.assertRaises(pp_tables.TableError):
            pp_tables.resolve_row(table, row=0)
        dup = {'header': ['Sample', 'V'], 'n_rows': 2, 'rows': [['A', '1'], ['A', '2']]}
        with self.assertRaises(pp_tables.TableError):
            pp_tables.resolve_row(dup, row_key={'Sample': 'A'})
        with self.assertRaises(pp_tables.TableError):
            pp_tables.resolve_row(dup, row_key={'Sample': 'Z'})


class TestSampleRun(unittest.TestCase):
    def test_expected_output_matches_fresh_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = plugin_personal.run_case(ASSETS / 'sample_case.json', Path(tmp) / 'out')
            self.assertEqual(result['status'], 'complete')
            for name in RUN_OUTPUTS:
                fresh = (Path(tmp) / 'out' / name).read_bytes()
                stored = (EXPECTED / name).read_bytes()
                self.assertEqual(fresh, stored, name)
            ledger = json.loads((EXPECTED / 'ledger.json').read_text('utf8'))
            rep = pp_core.verify_ledger(ledger, ledger_dir=EXPECTED)
            self.assertTrue(rep['verified'])
            self.assertEqual(json.dumps(rep, ensure_ascii=False, indent=2) + '\n',
                             (EXPECTED / 'verify_report.json').read_text('utf8'))

    def test_sample_run_entries_and_provenance(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_path = copy_sample(Path(tmp) / 'in')
            result = plugin_personal.run_case(case_path, Path(tmp) / 'out')
            self.assertEqual(result['case_id'], 'plugin-personal-sample')
            self.assertEqual(result['status'], 'complete')
            self.assertEqual([e['id'] for e in result['entries']],
                             ['E01', 'E02', 'E03', 'E04', 'E05', 'E06', 'E07', 'E08', 'E09', 'E10', 'E11'])
            self.assertTrue(all(check_map(result).values()))
            self.assertEqual(len(result['checks']), 10)
            self.assertTrue(result['verification']['verified'])
            self.assertEqual(result['issues'], [])
            self.assertEqual(result['uncertainty'], [])
            e = entries_of(result)
            p = e['E01']['provenance']
            self.assertEqual(e['E01']['value_decimal'], '312')
            self.assertEqual(e['E01']['value_text'], '312')
            self.assertEqual(e['E01']['uncertainty'], '3')
            self.assertEqual(e['E01']['unit_raw'], 'mAh g-1')
            self.assertEqual(e['E01']['unit_canonical'], 'mAh/g')
            self.assertEqual(e['E01']['unit_from'], 'header')
            self.assertEqual(e['E01']['raw_cell'], '312 ± 3')
            self.assertEqual((p['file'], p['row'], p['row_line'], p['row_start_line']), ('tables/capacity.csv', 1, 2, 2))
            self.assertEqual((p['column'], p['column_index'], p['header']), ('E', 5, 'Capacity (mAh g-1)'))
            self.assertEqual(len(p['sha256']), 64)
            self.assertEqual((e['E03']['value_decimal'], e['E03']['raw_cell'], e['E03']['unit_canonical']),
                             ('-20', '−20', '°C'))
            self.assertEqual((e['E07']['value_text'], e['E07']['value_decimal'], e['E07']['unit_canonical']),
                             ('1.20', '1.2', 'MPa'))
            self.assertIsNone(e['E07']['provenance']['row_line'])
            self.assertEqual((e['E07']['provenance']['row'], e['E07']['provenance']['column']), (1, 'B'))
            self.assertEqual((e['E11']['unit_raw'], e['E11']['unit_canonical'], e['E11']['quantity']),
                             ('mA h g^-1', 'mAh/g', 'specific_capacity'))
            self.assertEqual((e['E05']['provenance']['row_line'], e['E05']['provenance']['column']), (3, 'B'))
            m = result['metrics']
            self.assertEqual(m['entries'], 11)
            self.assertEqual(m['entries_with_provenance'], 11)
            self.assertEqual(m['unit_from_header'], 11)
            self.assertEqual(m['verified_entries'], 11)
            self.assertEqual(set(m['raw_unit_spellings']), {'%', 'C', 'MPa', 'mA h g^-1', 'mAh g-1', '°C', 'µm'})
            self.assertEqual(set(m['canonical_units']), {'%', 'C', 'MPa', 'mAh/g', '°C', 'µm'})
            self.assertEqual(m['variant_entries_normalized'], 4)
            self.assertEqual((m['draft_citations'], m['draft_ok'], m['draft_problems'], m['draft_untraced']),
                             (11, 11, 0, 0))
            naive, method = result['naive_comparison']['naive'], result['naive_comparison']['method']
            self.assertEqual(naive['distinct_unit_spellings'], 7)
            self.assertEqual(method['distinct_unit_spellings'], 6)
            self.assertEqual(naive['traceable_entries'], 0)
            self.assertEqual(method['traceable_entries'], 11)
            self.assertEqual(naive['verified_against_source'], 0)
            self.assertEqual(method['verified_against_source'], 11)
            self.assertEqual(naive['uncertainty_captured'], 0)
            self.assertEqual(method['uncertainty_captured'], 3)
            self.assertTrue(method['draft_mismatch_detectable'])

    def test_deterministic_outputs_across_dirs(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = Path(tmp) / 'a'
            b = Path(tmp) / 'b' / 'nested'
            plugin_personal.run_case(copy_sample(Path(tmp) / 'in1'), a)
            plugin_personal.run_case(copy_sample(Path(tmp) / 'in2'), b)
            for name in RUN_OUTPUTS:
                self.assertEqual((a / name).read_bytes(), (b / name).read_bytes(), name)
                self.assertEqual((a / name).read_bytes(), (EXPECTED / name).read_bytes(), name)

    def test_compare_and_provenance_reports(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'out'
            plugin_personal.run_case(copy_sample(Path(tmp) / 'in'), out)
            rows = list(csv.reader((out / 'compare.csv').read_text('utf8').splitlines()))
            self.assertEqual(rows[0][0], 'id')
            self.assertEqual(len(rows), 12)
            idx = {name: i for i, name in enumerate(rows[0])}
            e01 = rows[1]
            self.assertEqual(e01[idx['id']], 'E01')
            self.assertEqual(e01[idx['unit_canonical']], 'mAh/g')
            self.assertEqual(e01[idx['raw_cell']], '312 ± 3')
            self.assertEqual((e01[idx['file']], e01[idx['row']], e01[idx['column']], e01[idx['line']]),
                             ('tables/capacity.csv', '1', 'E', '2'))
            md = (out / 'compare.md').read_text('utf8')
            self.assertIn('| E11 |', md)
            self.assertIn('mAh/g', md)
            self.assertIn('mA h g^-1', md)
            prov = (out / 'provenance.md').read_text('utf8')
            self.assertIn('### E01 ', prov)
            self.assertIn('L2: A,S-101,diglyme,−20,312 ± 3,0.2,1000', prov)
            self.assertIn('### E07 ', prov)
            self.assertIn('rows[0]', prov)
            self.assertNotIn('文件第 N/A', prov)
            dc = json.loads((out / 'draft_check.json').read_text('utf8'))
            self.assertTrue(dc['passed'])
            self.assertEqual((dc['citations_total'], dc['ok'], dc['problems'], dc['untraced_total']), (11, 11, 0, 0))
            self.assertEqual(dc['problem_counts'], {})
            self.assertEqual(dc['draft_file'], 'draft.md')
            self.assertEqual(dc['line_count'], len((ASSETS / 'draft.md').read_text('utf8').split('\n')))

    def test_verify_cli_variants(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            r = run_cli('verify', '--ledger', EXPECTED / 'ledger.json')
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn('verified=True entries=11 ok=11 failed=0', r.stdout)
            out_json = tmp / 'verify.json'
            r2 = run_cli('verify', '--ledger', EXPECTED / 'ledger.json', '--source-dir', ASSETS, '--out', out_json)
            self.assertEqual(r2.returncode, 0)
            rep = json.loads(out_json.read_text('utf8'))
            self.assertTrue(rep['verified'])
            self.assertEqual((rep['ok'], rep['hash_ok'], rep['raw_ok'], rep['value_ok']), (11, 11, 11, 11))
            self.assertTrue(all(x['status'] == 'ok' for x in rep['results']))
            iso = tmp / 'iso'
            iso.mkdir()
            shutil.copyfile(EXPECTED / 'ledger.json', iso / 'ledger.json')
            r3 = run_cli('verify', '--ledger', iso / 'ledger.json')
            self.assertEqual(r3.returncode, 2)
            self.assertIn('source_missing', r3.stdout)

    def test_lookup_cli_cards(self):
        r = run_cli('lookup', '--ledger', EXPECTED / 'ledger.json', '--id', 'E05', '--source-dir', ASSETS)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        for frag in ('回查卡片 E05', '84.6', 'tables/retention.md', '第 3 行', '复核: ok', '| A | 84.6 | 99.8 | 0.20 | 310 |'):
            self.assertIn(frag, r.stdout)
        r2 = run_cli('lookup', '--ledger', EXPECTED / 'ledger.json', '--id', 'E11', '--json')
        self.assertEqual(r2.returncode, 0)
        card = json.loads(r2.stdout)
        self.assertEqual((card['id'], card['unit_canonical'], card['provenance']['column']), ('E11', 'mAh/g', 'E'))
        self.assertEqual(card['recheck']['status'], 'ok')
        self.assertGreaterEqual(len(card['source_excerpt']), 3)
        r3 = run_cli('lookup', '--ledger', EXPECTED / 'ledger.json', '--id', 'E07')
        self.assertEqual(r3.returncode, 0)
        self.assertIn('JSON 表', r3.stdout)
        r4 = run_cli('lookup', '--ledger', EXPECTED / 'ledger.json', '--id', 'E99')
        self.assertEqual(r4.returncode, 2)
        self.assertIn('未找到', r4.stdout)
        r5 = run_cli('lookup', '--ledger', EXPECTED / 'ledger.json', '--id', 'e0')
        self.assertEqual(r5.returncode, 2)
        self.assertIn('候选', r5.stdout)

    def test_draft_mismatch_detection_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            draft = write(Path(tmp) / 'bad.md', 'Sample A delivered 399 ± 3 mAh g-1 [@E01].\n')
            out_json = Path(tmp) / 'report.json'
            r = run_cli('checktext', '--ledger', EXPECTED / 'ledger.json', '--draft', draft, '--out', out_json)
            self.assertEqual(r.returncode, 2)
            self.assertIn('value_mismatch', r.stdout)
            rep = json.loads(out_json.read_text('utf8'))
            self.assertFalse(rep['passed'])
            self.assertEqual(rep['problems'], 1)
            self.assertEqual(rep['untraced_total'], 0)
            self.assertEqual(rep['citations'][0]['status'], 'value_mismatch')
            self.assertEqual(rep['citations'][0]['found']['value'], '399')
            clean = write(Path(tmp) / 'good.md', 'Retention was 84.6% [@E05].\n')
            r2 = run_cli('checktext', '--ledger', EXPECTED / 'ledger.json', '--draft', clean)
            self.assertEqual(r2.returncode, 0)
            self.assertIn('draft_passed=True', r2.stdout)

    def test_draft_edge_statuses(self):
        ledger = json.loads((EXPECTED / 'ledger.json').read_text('utf8'))
        entries = ledger['entries']

        def status(line, allow=None):
            rep = pp_core.check_draft(line, entries, allow)
            if rep['citations']:
                return rep['citations'][0]['status']
            return 'untraced' if rep['untraced_total'] else ('empty' if not rep['citations'] else 'ok')

        self.assertEqual(status('It reached 312 ± 3 [@E01].'), 'unit_missing')
        self.assertEqual(status('It reached 312 mAh g-1 [@E01].'), 'uncertainty_omitted')
        self.assertEqual(status('It reached 312 ± 9 mAh g-1 [@E01].'), 'uncertainty_mismatch')
        self.assertEqual(status('It reached 312 ± 3 Ah/kg [@E01].'), 'unit_mismatch')
        self.assertEqual(status('It reached 312 ± 3 mAh g-1 [@E03].'), 'value_mismatch')
        self.assertEqual(status('It reached 312 ± 3 mAh g-1 [@E99].'), 'unknown_entry')
        self.assertEqual(status('See [@E01] for the value.'), 'missing_value_token')
        self.assertEqual(status('Thickness was 45 ± 1 µm [@E06].'), 'uncertainty_extra')
        self.assertEqual(status('Thickness was 45 µm [@E06].'), 'ok')
        self.assertEqual(status('The value was 310 mAh/g [@E11].'), 'ok')
        self.assertEqual(status('The value was 310 mA h g^-1 [@E11].'), 'ok')
        self.assertEqual(status('It reached 312 ± 3 mAh g-1.'), 'untraced')
        rep = pp_core.check_draft('It reached 312 ± 3 mAh g-1 [@E01].\nHeated at 60 °C overnight.', entries)
        self.assertFalse(rep['passed'])
        self.assertEqual(rep['untraced_total'], 1)
        self.assertEqual(rep['untraced'][0]['token'], '60 °C')
        self.assertEqual(rep['untraced'][0]['line'], 2)
        rep2 = pp_core.check_draft('It reached 312 ± 3 mAh g-1 [@E01].\nHeated at 60 °C overnight.', entries, ['60 °C'])
        self.assertTrue(rep2['passed'])
        self.assertEqual(rep2['untraced_total'], 0)

    def test_demo_cli_reproduces_expected_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            demo = Path(tmp) / 'demo'
            r = run_cli('demo', '--out', demo, cwd=tmp)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn('demo status=complete entries=11 checks=10/10 verified=True draft_passed=True', r.stdout)
            self.assertTrue((demo / 'input' / 'case.json').is_file())
            self.assertTrue((demo / 'input' / 'tables' / 'capacity.csv').is_file())
            for name in RUN_OUTPUTS:
                self.assertEqual((demo / 'output' / name).read_bytes(), (EXPECTED / name).read_bytes(), name)


class TestVerifyTamper(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.inp = self.tmp / 'in'
        self.case = copy_sample(self.inp)
        self.out = self.tmp / 'out'
        self.result = plugin_personal.run_case(self.case, self.out)
        self.ledger = json.loads((self.out / 'ledger.json').read_text('utf8'))

    def test_tampered_source_cell_flagged(self):
        cap = self.inp / 'tables' / 'capacity.csv'
        txt = cap.read_text('utf8').replace('312 ± 3', '300 ± 3')
        cap.write_text(txt, encoding='utf8', newline='\n')
        rep_path = self.tmp / 'rep.json'
        r = run_cli('verify', '--ledger', self.out / 'ledger.json',
                    '--source-dir', self.inp, '--out', rep_path)
        self.assertEqual(r.returncode, 2)
        self.assertIn('E01: raw_mismatch', r.stdout)
        self.assertIn('verified=False entries=11 ok=5 failed=6', r.stdout)
        rep = json.loads(rep_path.read_text('utf8'))
        st = {x['id']: x for x in rep['results']}
        self.assertFalse(rep['verified'])
        self.assertEqual((rep['ok'], rep['failed'], rep['hash_ok'], rep['raw_ok'], rep['value_ok']),
                         (5, 6, 5, 10, 10))
        self.assertEqual(st['E01']['status'], 'raw_mismatch')
        self.assertFalse(st['E01']['hash_match'])
        self.assertFalse(st['E01']['value_match'])
        for eid in ('E02', 'E03', 'E04', 'E08', 'E09'):
            self.assertEqual(st[eid]['status'], 'source_modified_cell_ok', eid)
            self.assertFalse(st[eid]['hash_match'])
            self.assertTrue(st[eid]['raw_match'] and st[eid]['value_match'])
        for eid in ('E05', 'E06', 'E07', 'E10', 'E11'):
            self.assertEqual(st[eid]['status'], 'ok', eid)
            self.assertTrue(st[eid]['hash_match'])

    def test_tampered_ledger_fields_flagged(self):
        before = json.dumps(self.ledger, ensure_ascii=False, sort_keys=True)
        led = json.loads(before)
        by = {e['id']: e for e in led['entries']}
        by['E05']['value_decimal'] = '99.9'
        by['E11']['raw_cell'] = '311'
        by['E03']['provenance']['row'] = 99
        rep = pp_core.verify_ledger(led, source_dir=self.inp)
        st = {x['id']: x for x in rep['results']}
        self.assertEqual(st['E05']['status'], 'value_mismatch')
        self.assertTrue(st['E05']['hash_match'] and st['E05']['raw_match'])
        self.assertFalse(st['E05']['value_match'])
        self.assertEqual(st['E11']['status'], 'raw_mismatch')
        self.assertEqual(st['E03']['status'], 'cell_missing')
        self.assertEqual((rep['ok'], rep['failed']), (8, 3))
        self.assertFalse(rep['verified'])
        lp = write(self.tmp / 'led_bad.json', json.dumps(led, ensure_ascii=False, indent=2) + '\n')
        r = run_cli('verify', '--ledger', lp, '--source-dir', self.inp)
        self.assertEqual(r.returncode, 2)
        self.assertIn('E05: value_mismatch', r.stdout)
        self.assertIn('E03: cell_missing', r.stdout)
        self.assertEqual(json.dumps(self.ledger, ensure_ascii=False, sort_keys=True), before)

    def test_missing_and_unreadable_sources(self):
        in2 = self.tmp / 'in2'
        shutil.copytree(self.tmp / 'in', in2)
        (in2 / 'tables' / 'samples.json').unlink()
        write(in2 / 'tables' / 'retention.md', 'not a table at all\n')
        rep = pp_core.verify_ledger(self.ledger, source_dir=in2)
        st = {x['id']: x['status'] for x in rep['results']}
        for eid in ('E05', 'E10', 'E11'):
            self.assertEqual(st[eid], 'source_unreadable', eid)
        for eid in ('E06', 'E07'):
            self.assertEqual(st[eid], 'source_missing', eid)
        for eid in ('E01', 'E02', 'E03', 'E04', 'E08', 'E09'):
            self.assertEqual(st[eid], 'ok', eid)
        self.assertEqual((rep['ok'], rep['failed']), (6, 5))
        self.assertFalse(rep['verified'])
        r = run_cli('verify', '--ledger', self.out / 'ledger.json', '--source-dir', in2)
        self.assertEqual(r.returncode, 2)
        self.assertIn('source_missing', r.stdout)
        self.assertIn('source_unreadable', r.stdout)

    def test_verify_report_shape_and_ledger_fallback(self):
        rep = pp_core.verify_ledger(self.ledger, ledger_dir=self.out)
        self.assertFalse(rep['verified'])
        self.assertEqual(rep['failed'], 11)
        self.assertTrue(all(x['status'] == 'source_missing' for x in rep['results']))
        rep2 = pp_core.verify_ledger(self.ledger, source_dir=self.inp)
        self.assertTrue(rep2['verified'])
        self.assertEqual([x['id'] for x in rep2['results']],
                         ['E%02d' % i for i in range(1, 12)])
        for x in rep2['results']:
            self.assertEqual(sorted(x.keys()),
                             ['column', 'detail', 'file', 'hash_match', 'id', 'raw_match', 'row', 'status', 'value_match'])

    def test_corrupt_ledger_and_inputs_cli(self):
        bad = write(self.tmp / 'bad.json', '{oops')
        lst = write(self.tmp / 'list.json', '[1, 2]')
        for path in (bad, lst):
            r = run_cli('verify', '--ledger', path)
            self.assertEqual(r.returncode, 2)
            self.assertIn('cannot read ledger', r.stdout)
            r = run_cli('lookup', '--ledger', path, '--id', 'E01')
            self.assertEqual(r.returncode, 2)
            self.assertIn('cannot read ledger', r.stdout)
        r = run_cli('checktext', '--ledger', self.out / 'ledger.json', '--draft', self.tmp / 'nope.md')
        self.assertEqual(r.returncode, 2)
        self.assertIn('cannot read input', r.stdout)
        r = run_cli('checktext', '--ledger', bad, '--draft', ASSETS / 'draft.md')
        self.assertEqual(r.returncode, 2)
        self.assertIn('cannot read input', r.stdout)


class TestOtherMaterialsAndEdges(unittest.TestCase):
    def test_second_material_semicolon_and_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            write(d / 'tables' / 'zn.csv',
                  'Sample;Thickness (um);Current density (mA cm-2);Cycle life (h)\n'
                  'X;12.5;0.8 ± 0.05;120\nY;18;1.2;95\n')
            write(d / 'tables' / 'cond.json', json.dumps([
                {'Sample': 'X', 'Conductivity': '3.4 mS cm-1'},
                {'Sample': 'Y', 'Conductivity': '2.9 mS cm-1'}], ensure_ascii=False))
            case = {'case_id': 'second-material',
                    'sources': {'s_zn': 'tables/zn.csv', 's_cond': {'path': 'tables/cond.json'}},
                    'selections': [
                        {'id': 'F01', 'source': 's_zn', 'row': 1, 'column': 'Current density (mA cm-2)'},
                        {'id': 'F02', 'source': 's_zn', 'row_key': {'Sample': 'Y'}, 'column': 'Cycle life (h)'},
                        {'id': 'F03', 'source': 's_zn', 'row': 2, 'column': 'Thickness (um)'},
                        {'id': 'F04', 'source': 's_cond', 'row': 1, 'column': 'Conductivity'}]}
            cp = write(d / 'case.json', json.dumps(case, ensure_ascii=False))
            r = run_cli('run', '--case', cp, '--out', d / 'out')
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn('status=complete entries=4 checks=10/10 verified=True draft=none', r.stdout)
            res = json.loads((d / 'out' / 'result.json').read_text('utf8'))
            self.assertEqual(res['status'], 'complete')
            self.assertTrue(all(check_map(res).values()))
            self.assertIsNone(res['draft_check'])
            self.assertFalse((d / 'out' / 'draft_check.json').exists())
            self.assertTrue(any('kept verbatim' in u and 'F04' in u for u in res['uncertainty']))
            self.assertIn('no draft supplied; manuscript consistency not checked', res['uncertainty'])
            e = entries_of(res)
            f1 = e['F01']
            self.assertEqual((f1['raw_cell'], f1['value_decimal'], f1['uncertainty'], f1['unit_raw'],
                              f1['unit_canonical'], f1['unit_from']),
                             ('0.8 ± 0.05', '0.8', '0.05', 'mA cm-2', 'mA/cm²', 'header'))
            p = f1['provenance']
            self.assertEqual((p['file'], p['format'], p['row'], p['row_line'], p['row_start_line'],
                              p['column'], p['header']),
                             ('tables/zn.csv', 'semicolon', 1, 2, 2, 'C', 'Current density (mA cm-2)'))
            self.assertEqual((e['F02']['value_decimal'], e['F02']['unit_canonical'],
                              e['F02']['provenance']['row'], e['F02']['provenance']['row_line']),
                             ('95', 'h', 2, 3))
            self.assertEqual((e['F03']['value_decimal'], e['F03']['unit_raw'],
                              e['F03']['unit_canonical'], e['F03']['provenance']['column']),
                             ('18', 'um', 'µm', 'B'))
            f4 = e['F04']
            self.assertEqual((f4['value_decimal'], f4['unit_raw'], f4['unit_canonical'],
                              f4['unit_known'], f4['dimension'], f4['unit_from']),
                             ('3.4', 'mS cm-1', 'mS cm-1', False, 'unknown', 'cell'))
            self.assertIsNone(f4['provenance']['row_line'])
            self.assertEqual(f4['provenance']['format'], 'json')
            m = res['metrics']
            self.assertEqual((m['entries'], m['unit_from_header'], m['unit_from_cell'],
                              m['entries_with_uncertainty'], m['entries_parsed'],
                              m['variant_entries_normalized']), (4, 3, 1, 1, 4, 2))
            nc = res['naive_comparison']
            self.assertEqual(nc['naive']['header_unit_entries_lost'], 3)
            self.assertEqual(nc['method']['header_unit_entries_recovered'], 3)
            self.assertEqual(nc['naive']['uncertainty_captured'], 0)
            self.assertEqual(nc['method']['uncertainty_captured'], 1)
            self.assertEqual(nc['naive']['verified_against_source'], 0)
            self.assertEqual(nc['method']['verified_against_source'], 4)
            prov = (d / 'out' / 'provenance.md').read_text('utf8')
            self.assertIn('JSON 表（无物理行号）', prov)
            self.assertIn('rows[0]', prov)
            self.assertIn('L2: X;12.5;0.8 ± 0.05;120', prov)

    def test_header_cell_conflict_and_unit_conflict(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            write(d / 'tables' / 'conf.csv',
                  'Sample,Capacity (mAh g-1),Cycle life (h)\nA,280 mAh/g,1000\nB,0.29 Ah/kg,1200\n')
            case = {'case_id': 'conflict', 'sources': {'t': 'tables/conf.csv'},
                    'selections': [
                        {'id': 'G01', 'source': 't', 'row': 1, 'column': 'Capacity (mAh g-1)'},
                        {'id': 'G02', 'source': 't', 'row': 2, 'column': 'Capacity (mAh g-1)'},
                        {'id': 'G03', 'source': 't', 'row': 1, 'column': 'Cycle life (h)'}]}
            cp = write(d / 'case.json', json.dumps(case, ensure_ascii=False))
            r = run_cli('run', '--case', cp, '--out', d / 'out')
            self.assertEqual(r.returncode, 2)
            self.assertIn('failed V04', r.stdout)
            res = json.loads((d / 'out' / 'result.json').read_text('utf8'))
            self.assertEqual(res['status'], 'partial')
            cm = check_map(res)
            self.assertFalse(cm['V04'])
            self.assertEqual(sum(cm.values()), 9)
            self.assertTrue(res['verification']['verified'])
            e = entries_of(res)
            self.assertEqual(e['G01']['status'], 'ok')
            self.assertTrue(e['G01']['unit_conflict'])
            self.assertEqual((e['G01']['unit_canonical'], e['G01']['unit_raw'], e['G01']['unit_from']),
                             ('mAh/g', 'mAh/g', 'cell'))
            self.assertEqual(e['G02']['status'], 'unit_mismatch_cell_header')
            self.assertEqual((e['G02']['value_decimal'], e['G02']['unit_raw'], e['G02']['unit_canonical']),
                             ('0.29', 'Ah/kg', 'Ah/kg'))
            self.assertTrue(e['G02']['unit_conflict'])
            self.assertFalse(e['G03']['unit_conflict'])
            self.assertEqual(res['unit_conflict_groups'],
                             [{'quantity': 'Capacity', 'units': ['Ah/kg', 'mAh/g'], 'entry_ids': ['G01', 'G02']}])
            codes = [i['code'] for i in res['issues']]
            self.assertEqual(codes.count('cell_header_unit_mismatch'), 1)
            self.assertEqual(codes.count('unit_conflict'), 1)
            self.assertEqual(res['metrics']['cell_header_unit_mismatches'], 1)
            self.assertEqual(res['metrics']['unit_conflict_groups'], 1)
            self.assertTrue(any('unit conflict' in u and 'not auto-converted' in u for u in res['uncertainty']))
            self.assertTrue(any('cell unit differs from column header unit for: G02' in u for u in res['uncertainty']))
            self.assertIn('0.29 Ah/kg', (d / 'out' / 'provenance.md').read_text('utf8'))

    def test_unparsed_cells_partial(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            write(d / 'tables' / 'edge.csv',
                  'Sample,Thickness (nm),Note\nA,10-20 nm,range\nB,n.d.,missing\n'
                  'C,12 nm,ok\nD,<5 nm,limit\nE,,empty\n')
            sels = [{'id': 'H01', 'row': 1, 'column': 'Thickness (nm)', 'quantity': 'Thickness'},
                    {'id': 'H02', 'row': 2, 'column': 'Thickness (nm)', 'quantity': 'Thickness'},
                    {'id': 'H03', 'row': 3, 'column': 'Thickness (nm)', 'quantity': 'Reference thickness'},
                    {'id': 'H04', 'row': 4, 'column': 'Thickness (nm)', 'quantity': 'Thickness'},
                    {'id': 'H05', 'row': 5, 'column': 'Thickness (nm)', 'quantity': 'Thickness'}]
            case = {'case_id': 'unparsed', 'sources': {'t': 'tables/edge.csv'}, 'selections': sels}
            cp = write(d / 'case.json', json.dumps(case, ensure_ascii=False))
            res = plugin_personal.run_case(cp, d / 'out')
            self.assertEqual(res['status'], 'partial')
            cm = check_map(res)
            self.assertFalse(cm['V03'])
            self.assertEqual(sum(cm.values()), 9)
            self.assertTrue(res['verification']['verified'])
            e = entries_of(res)
            for eid, raw in (('H01', '10-20 nm'), ('H02', 'n.d.'), ('H04', '<5 nm'), ('H05', '')):
                self.assertEqual(e[eid]['status'], 'unparsed', eid)
                self.assertEqual(e[eid]['raw_cell'], raw, eid)
                self.assertIsNone(e[eid]['value_decimal'], eid)
                self.assertIsNone(e[eid]['unit_canonical'], eid)
            self.assertEqual((e['H03']['status'], e['H03']['value_decimal'], e['H03']['value_text'],
                              e['H03']['unit_raw'], e['H03']['unit_canonical'], e['H03']['unit_from']),
                             ('ok', '12', '12', 'nm', 'nm', 'cell'))
            self.assertEqual(res['metrics']['non_numeric_cells'], 4)
            self.assertEqual(res['metrics']['entries_parsed'], 1)
            self.assertEqual([i['code'] for i in res['issues']].count('non_numeric_cell'), 4)
            self.assertIn('4 cell(s) could not be parsed into value+unit', res['uncertainty'])
            led = json.loads((d / 'out' / 'ledger.json').read_text('utf8'))
            rep = pp_core.verify_ledger(led, source_dir=d)
            self.assertTrue(rep['verified'])

    def test_duplicate_ids_and_bad_selections(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            shutil.copytree(ASSETS / 'tables', d / 'tables')
            case = {'case_id': 'dup-test', 'sources': {'s': 'tables/capacity.csv'},
                    'selections': [
                        {'id': 'X1', 'source': 's', 'row': 1, 'column': 'Sample'},
                        {'id': 'X1', 'source': 's', 'row': 2, 'column': 'Sample'},
                        {'id': 'X2', 'source': 'nope', 'row': 1, 'column': 'Sample'},
                        {'id': 'X3', 'source': 's', 'row': 1, 'column': 'NoSuchColumn'},
                        'oops',
                        {'id': 'X4', 'source': 's', 'row': 99, 'column': 'Sample'}]}
            cp = write(d / 'case.json', json.dumps(case, ensure_ascii=False))
            res = plugin_personal.run_case(cp, d / 'out')
            self.assertEqual(res['status'], 'partial')
            codes = [i['code'] for i in res['issues']]
            self.assertEqual(codes.count('duplicate_entry_id'), 1)
            self.assertEqual(codes.count('selection_unresolved'), 3)
            self.assertEqual(codes.count('bad_selection'), 1)
            self.assertEqual([x['id'] for x in res['entries']], ['X1', 'X1-2'])
            self.assertEqual([x['raw_cell'] for x in res['entries']], ['A', 'B'])
            self.assertEqual(res['metrics']['selection_issues'], 4)
            cm = check_map(res)
            self.assertFalse(cm['V03'])
            self.assertEqual(sum(cm.values()), 9)
            self.assertTrue(res['verification']['verified'])

    def test_bad_sources_rejected_without_crash(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            shutil.copytree(ASSETS / 'tables', d / 'tables')
            case = {'case_id': 'bad-src', 'sources': [
                {'id': 'abs', 'path': '/tmp/x.csv'},
                {'id': 'up', 'path': '../x.csv'},
                {'id': 'dup', 'path': 'tables/capacity.csv'},
                {'id': 'dup', 'path': 'tables/capacity.csv'},
                {'id': 'nopath'},
                {'id': 'gone', 'path': 'tables/missing.csv'}],
                'selections': [
                    {'id': 'K01', 'source': 'dup', 'row': 1, 'column': 'Sample'},
                    {'id': 'K02', 'source': 'abs', 'row': 1, 'column': 'Sample'}]}
            cp = write(d / 'case.json', json.dumps(case, ensure_ascii=False))
            res = plugin_personal.run_case(cp, d / 'out')
            codes = [i['code'] for i in res['issues']]
            self.assertEqual(codes.count('absolute_path_rejected'), 2)
            self.assertEqual(codes.count('duplicate_source'), 1)
            self.assertEqual(codes.count('source_missing_path'), 1)
            self.assertEqual(codes.count('source_unreadable'), 1)
            self.assertEqual(codes.count('selection_unresolved'), 1)
            self.assertEqual(codes.count('non_numeric_cell'), 1)
            self.assertEqual(len(res['sources']), 1)
            self.assertEqual([e['id'] for e in res['entries']], ['K01'])
            self.assertEqual(res['entries'][0]['provenance']['file'], 'tables/capacity.csv')
            self.assertEqual(res['status'], 'partial')
            cm = check_map(res)
            self.assertFalse(cm['V03'])
            self.assertTrue(cm['V10'])
            self.assertEqual(sum(cm.values()), 9)
            self.assertTrue(res['verification']['verified'])
            abs_file = [i for i in res['issues'] if i.get('source_id') == 'abs'][0]['file']
            self.assertEqual(abs_file, '/tmp/x.csv')
            led = pp_core.build_ledger({'case_id': 'w', 'selections': [], 'sources': [
                {'id': 'win', 'path': 'C' + ':' + '/tmp/x.csv'},
                {'id': 'unc', 'path': '\\\\' + 'srv' + '/share/x.csv'}]}, d)
            self.assertEqual([i['code'] for i in led['issues'] if i['code'] == 'absolute_path_rejected'].__len__(), 2)
            self.assertEqual(led['sources'], [])
            led2 = pp_core.build_ledger({'sources': {'a': 123}, 'selections': []}, d)
            self.assertEqual([i['code'] for i in led2['issues']], ['bad_source', 'no_selections'])
            led3 = pp_core.build_ledger({'sources': [42], 'selections': []}, d)
            self.assertEqual([i['code'] for i in led3['issues']], ['bad_source', 'no_selections'])
            led4 = pp_core.build_ledger({'sources': 5, 'selections': 'nope'}, d)
            self.assertEqual([i['code'] for i in led4['issues']], ['bad_sources', 'bad_selections', 'no_selections'])
            led5 = pp_core.build_ledger({'sources': ['tables/capacity.csv'],
                                         'selections': [{'row': 1, 'column': 'Capacity (mAh g-1)'}]}, d)
            self.assertEqual((led5['sources'][0]['id'], led5['entries'][0]['id'],
                              led5['entries'][0]['value_decimal']), ('S1', 'E01', '312'))

    def test_needs_input_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            res = plugin_personal.run_case(d / 'missing_case.json', d / 'out')
            self.assertEqual(res['status'], 'needs_input')
            self.assertEqual(res['summary'], {'entries': 0, 'sources': 0, 'checks_passed': 0,
                                              'checks_total': 0, 'verified': False})
            self.assertEqual(res['issues'][0]['code'], 'input_error')
            self.assertEqual(res['deliverables'], ['result.json'])
            saved = json.loads((d / 'out' / 'result.json').read_text('utf8'))
            self.assertEqual(saved['status'], 'needs_input')
            self.assertIn('cannot read case JSON', res['issues'][0]['detail'])
            r = run_cli('run', '--case', d / 'missing_case.json', '--out', d / 'out2')
            self.assertEqual(r.returncode, 2)
            self.assertIn('status=needs_input entries=0 checks=0/0 verified=False draft=none', r.stdout)
            bad = write(d / 'bad.json', '{oops')
            self.assertEqual(plugin_personal.run_case(bad, d / 'out3')['status'], 'needs_input')
            lst = write(d / 'list.json', '[]')
            res4 = plugin_personal.run_case(lst, d / 'out4')
            self.assertEqual(res4['status'], 'needs_input')
            self.assertIn('cannot read case JSON', res4['issues'][0]['detail'])
            empty = write(d / 'empty.json', json.dumps({'case_id': 'empty'}))
            res5 = plugin_personal.run_case(empty, d / 'out5')
            self.assertEqual(res5['status'], 'needs_input')
            self.assertFalse(res5['verification']['verified'])
            cm = check_map(res5)
            self.assertEqual(sorted(k for k, v in cm.items() if v), ['V04', 'V06', 'V09', 'V10'])
            self.assertEqual([i['code'] for i in res5['issues']], ['no_selections'])
            self.assertEqual(res5['uncertainty'],
                             ['no readable source table; nothing could be extracted',
                              'no draft supplied; manuscript consistency not checked'])
            self.assertEqual(res5['deliverables'], ['ledger.json', 'compare.csv', 'compare.md',
                                                    'provenance.md', 'result.json'])

    def test_source_root_nesting_and_source_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'proj'
            write(root / 'data' / 'tables' / 'x.csv', 'Sample,Voltage (mV)\nA,3.45\nB,3.60\n')
            case = {'case_id': 'nested', 'source_root': 'data', 'sources': {'t': 'tables/x.csv'},
                    'selections': [{'id': 'K01', 'source': 't', 'row': 1, 'column': 'Voltage (mV)'}]}
            write(root / 'case.json', json.dumps(case, ensure_ascii=False))
            res = plugin_personal.run_case(root / 'case.json', root / 'out')
            self.assertEqual(res['status'], 'complete')
            self.assertEqual(res['summary']['checks_passed'], 10)
            self.assertTrue(res['verification']['verified'])
            self.assertEqual(res['sources'][0]['file'], 'tables/x.csv')
            e = res['entries'][0]
            self.assertEqual((e['value_decimal'], e['unit_canonical'], e['unit_raw'], e['unit_from']),
                             ('3.45', 'mV', 'mV', 'header'))
            self.assertEqual((e['provenance']['row_line'], e['provenance']['row_start_line']), (2, 2))
            prov = (root / 'out' / 'provenance.md').read_text('utf8')
            self.assertIn('L2: A,3.45', prov)
            r = run_cli('verify', '--ledger', root / 'out' / 'ledger.json', '--source-dir', root)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn('verified=True entries=1 ok=1 failed=0', r.stdout)
            r2 = run_cli('lookup', '--ledger', root / 'out' / 'ledger.json', '--id', 'K01',
                         '--source-dir', root)
            self.assertEqual(r2.returncode, 0)
            self.assertIn('2 | A,3.45', r2.stdout)
            r3 = run_cli('verify', '--ledger', root / 'out' / 'ledger.json')
            self.assertEqual(r3.returncode, 2)
            self.assertIn('source_missing', r3.stdout)

    def test_draft_override_and_missing_draft(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            case = copy_sample(d / 'in')
            bad = write(d / 'bad.md', 'Sample A delivered 399 ± 3 mAh g-1 [@E01].\n')
            out1 = d / 'out1'
            r = run_cli('run', '--case', case, '--out', out1, '--draft', bad)
            self.assertEqual(r.returncode, 2)
            self.assertIn('status=partial entries=11 checks=9/10 verified=True draft=issues', r.stdout)
            res = json.loads((out1 / 'result.json').read_text('utf8'))
            self.assertEqual(res['status'], 'partial')
            dc = res['draft_check']
            self.assertFalse(dc['passed'])
            self.assertEqual(dc['draft_file'], 'bad.md')
            self.assertEqual(dc['problem_counts'], {'value_mismatch': 1})
            cm = check_map(res)
            self.assertFalse(cm['V09'])
            self.assertEqual(sum(cm.values()), 9)
            self.assertTrue(any('draft citation problem' in u for u in res['uncertainty']))
            case2 = json.loads(case.read_text('utf8'))
            case2['draft'] = 'missing_draft.md'
            cp2 = write(d / 'in' / 'case2.json', json.dumps(case2, ensure_ascii=False))
            out2 = d / 'out2'
            res2 = plugin_personal.run_case(cp2, out2)
            self.assertEqual(res2['status'], 'partial')
            self.assertIsNone(res2['draft_check'])
            self.assertFalse((out2 / 'draft_check.json').exists())
            self.assertNotIn('draft_check.json', res2['deliverables'])
            cm2 = check_map(res2)
            self.assertFalse(cm2['V09'])
            self.assertEqual(sum(cm2.values()), 9)
            self.assertIn('draft file could not be read', res2['uncertainty'])
            self.assertEqual(next(c for c in res2['checks'] if c['id'] == 'V09')['detail'],
                             'draft file could not be read')

    def test_version_help_and_missing_args(self):
        r = run_cli('version')
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stdout.strip(), 'plugin-personal 1.0.0')
        r2 = run_cli('run')
        self.assertEqual(r2.returncode, 2)
        r3 = run_cli()
        self.assertEqual(r3.returncode, 0)
        self.assertIn('usage', r3.stdout.lower())


class TestSkillPackaging(unittest.TestCase):
    REQUIRED = ['SKILL.md', 'references/rules.md', 'references/contract.md',
                'scripts/pp_units.py', 'scripts/pp_tables.py', 'scripts/pp_core.py',
                'scripts/pp_check.py', 'scripts/plugin_personal.py',
                'assets/sample_case.json', 'assets/draft.md',
                'assets/tables/capacity.csv', 'assets/tables/retention.md', 'assets/tables/samples.json',
                'assets/expected_output/ledger.json', 'assets/expected_output/compare.csv',
                'assets/expected_output/compare.md', 'assets/expected_output/provenance.md',
                'assets/expected_output/draft_check.json', 'assets/expected_output/result.json',
                'assets/expected_output/verify_report.json',
                'GITHUB_URL.txt', 'LICENSE.txt', 'agents/openai.yaml']

    def test_skill_frontmatter_strict(self):
        text = (SKILL / 'SKILL.md').read_text('utf8')
        self.assertTrue(text.startswith('---\n'))
        end = text.find('\n---\n', 3)
        self.assertGreater(end, 0)
        fm = text[4:end]
        self.assertNotIn('\t', fm)
        keys = {}
        for line in fm.split('\n'):
            if not line.strip() or line.startswith(' '):
                continue
            k, sep, v = line.partition(':')
            self.assertEqual(sep, ':', line)
            keys[k.strip()] = v.strip()
        self.assertEqual(keys.get('name'), 'plugin-personal')
        desc = keys.get('description', '')
        self.assertGreater(len(desc), 20)
        self.assertEqual(desc[0], '"')
        self.assertEqual(desc[-1], '"')
        self.assertTrue(any('\u4e00' <= ch <= '\u9fff' for ch in desc))
        body = text[end + 5:]
        self.assertIn('scripts/plugin_personal.py', body)
        self.assertIn('demo', body)
        self.assertIn('V01', body)

    def test_skill_layout_and_budget(self):
        for rel in self.REQUIRED:
            self.assertTrue((SKILL / rel).is_file(), rel)
        files = [p for p in SKILL.rglob('*') if p.is_file()]
        allowed = {'md', 'txt', 'json', 'yaml', 'yml', 'csv', 'py', 'sh', 'toml', 'tex', 'js', 'html', 'css', 'svg'}
        total = 0
        for p in files:
            rel = p.relative_to(SKILL).as_posix()
            self.assertNotIn('__pycache__', rel)
            suffix = p.suffix.lower().lstrip('.')
            self.assertIn(suffix, allowed, rel)
            raw = p.read_bytes()
            self.assertLessEqual(len(raw), 500 * 1024, rel)
            self.assertFalse(raw.startswith(b'\xef\xbb\xbf'), rel)
            raw.decode('utf8')
            total += len(raw)
        self.assertLessEqual(len(files), 50)
        self.assertLessEqual(total, 2 * 1024 * 1024)
        self.assertEqual(pp_check.privacy_hits((SKILL / 'GITHUB_URL.txt').read_text('utf8')), [])
        self.assertIn('plugin-personal', (SKILL / 'agents' / 'openai.yaml').read_text('utf8'))
        self.assertIn('MIT License', (SKILL / 'LICENSE.txt').read_text('utf8'))
        self.assertIn('skills/plugin-personal', (SKILL / 'GITHUB_URL.txt').read_text('utf8'))

    def test_scripts_stdlib_only_and_static_hygiene(self):
        import ast
        stdlib = set(sys.stdlib_module_names)
        local = {'pp_units', 'pp_tables', 'pp_core', 'pp_check', 'plugin_personal'}
        for name in sorted(local):
            path = SCRIPTS / (name + '.py')
            src = path.read_text('utf8')
            tree = ast.parse(src)
            mods = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for a in node.names:
                        mods.add(a.name.split('.')[0])
                elif isinstance(node, ast.ImportFrom):
                    self.assertEqual(node.level, 0, name)
                    if node.module:
                        mods.add(node.module.split('.')[0])
            self.assertTrue(mods <= (stdlib | local), (name, sorted(mods - stdlib - local)))
            self.assertEqual(pp_check.privacy_hits(src), [], name)
            compile(src, str(path), 'exec')
            for bad in ('import random', 'import time', 'import datetime', 'uuid', 'os.environ',
                        'getenv', 'urlopen', 'requests', 'socket', '__pycache__'):
                self.assertNotIn(bad, src, (name, bad))

    def test_outputs_and_docs_privacy_clean(self):
        for name in RUN_OUTPUTS + ['verify_report.json']:
            text = (EXPECTED / name).read_text('utf8')
            self.assertEqual(pp_check.privacy_hits(text), [], name)
            self.assertNotIn('\ufeff', text)
        self.assertEqual(pp_check.privacy_hits((SKILL / 'SKILL.md').read_text('utf8')), [])
        for f in sorted((SKILL / 'references').glob('*.md')):
            self.assertEqual(pp_check.privacy_hits(f.read_text('utf8')), [], f.name)
        case = json.loads((ASSETS / 'sample_case.json').read_text('utf8'))
        self.assertEqual(case['case_id'], 'plugin-personal-sample')
        self.assertIn('synthetic', (ASSETS / 'draft.md').read_text('utf8').lower())
        self.assertIn('synthetic', (ASSETS / 'tables' / 'samples.json').read_text('utf8').lower())

    def test_privacy_hits_helper(self):
        self.assertEqual(pp_check.privacy_hits('clean text 312 mAh/g tables/capacity.csv'), [])
        self.assertTrue(pp_check.privacy_hits('path ' + '/' + 'ho' + 'me/' + 'u'))
        self.assertTrue(pp_check.privacy_hits('x ' + 'C' + ':' + '/tmp/x.csv'))
        self.assertTrue(pp_check.privacy_hits('mail a' + '@' + 'example.org'))
        self.assertTrue(pp_check.privacy_hits('x ' + '/us' + 'ers/' + 'bob'))
