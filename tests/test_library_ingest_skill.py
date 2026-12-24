"""Regression tests for the library-ingest skill (stdlib only).

Run from the repository root:  python -B -m unittest tests.test_library_ingest_skill
or directly:                   python -B tests/test_library_ingest_skill.py
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / 'skills' / 'library-ingest'
CLI = SKILL / 'scripts' / 'library_ingest.py'
DEMO = SKILL / 'assets' / 'demo_case.json'
if str(SKILL / 'scripts') not in sys.path:
    sys.path.insert(0, str(SKILL / 'scripts'))
import adapt  # noqa: E402
import common  # noqa: E402
import organize  # noqa: E402
import versioning  # noqa: E402
import library_ingest as li  # noqa: E402

_STATE = {}

def cli(*args, cwd=None, env=None):
    full_env = dict(os.environ)
    if env:
        full_env.update(env)
    return subprocess.run([sys.executable, '-B', '-X', 'utf8', str(CLI)] + [str(a) for a in args],
                          capture_output=True, text=True, cwd=cwd, env=full_env)

def jload(path):
    return json.loads(Path(path).read_text(encoding='utf8'))

def sha(text):
    return hashlib.sha256(text.encode('utf8')).hexdigest()

def write_text(path, text):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding='utf8', newline='\n')

def minimal_case(files, **extra):
    case = {'case_id': 't-001', 'as_of': '2026-12-01', 'files': files}
    case.update(extra)
    return case

def setUpModule():
    tmp = tempfile.mkdtemp(prefix='li-demo-')
    _STATE['tmp'] = tmp
    out = Path(tmp) / 'demo'
    p = cli('demo', '--dir', out)
    if p.returncode != 0:
        raise RuntimeError('demo failed: ' + p.stderr[:500] + p.stdout[:500])
    _STATE['dir'] = out
    _STATE['report'] = json.loads(p.stdout)
    _STATE['res'] = jload(out / 'output' / 'result.json')

def tearDownModule():
    shutil.rmtree(_STATE.get('tmp', ''), ignore_errors=True)

class Base(unittest.TestCase):
    _n = 0

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='li-t-')
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def run_case(self, case, args=(), env=None, name=None):
        Base._n += 1
        name = name or ('c%02d' % Base._n)
        d = Path(self.tmp) / name
        d.mkdir(parents=True, exist_ok=True)
        cp = d / 'case.json'
        cp.write_text(json.dumps(case, ensure_ascii=False), encoding='utf8')
        out = d / 'out'
        p = cli('run', cp, '--out', out, *args, env=env)
        res = None
        if (out / 'result.json').exists():
            res = jload(out / 'result.json')
        return p, out, res

class TestUnits(unittest.TestCase):
    def test_normalize_filename(self):
        n = common.normalize_filename
        self.assertEqual(n('PRJ-2024_报告_终稿.md'), 'prj-2024_报告_终稿.md')
        self.assertEqual(n('xrd_raw_scan - 副本.csv'), 'xrd_raw_scan_副本.csv')
        self.assertEqual(n('My File (v2).CSV'), 'my_file_v2.csv')
        self.assertEqual(n('  spaced   name .TXT '), 'spaced_name_txt')
        self.assertEqual(n('***', 'file-x'), 'file-x')
        self.assertEqual(n('report/summary .md'), 'summary.md')

    def test_version_tokens(self):
        t = versioning.parse_version_tokens('experiment_notes_v2')
        self.assertEqual((t['base_key'], t['version_num'], t['version_raw'], t['rank']), ('experimentnotes', 2.0, 'v2', 2.0))
        self.assertTrue(t['version_signal'])
        t = versioning.parse_version_tokens('experiment_notes_final')
        self.assertEqual((t['base_key'], t['marker'], t['rank']), ('experimentnotes', 'final', 10 ** 9))
        self.assertTrue(t['version_signal'])
        t = versioning.parse_version_tokens('PRJ-2024_report_2024')
        self.assertEqual((t['base_key'], t['version_num'], t['version_signal']), ('prj2024report2024', None, False))
        t = versioning.parse_version_tokens('draft plan')
        self.assertEqual((t['base_key'], t['marker'], t['rank']), ('plan', 'draft', -2.0))
        t = versioning.parse_version_tokens('notes copy')
        self.assertEqual((t['marker'], t['rank'], t['version_signal']), ('copy', 0.5, False))
        t = versioning.parse_version_tokens('实验记录 第2版')
        self.assertEqual((t['base_key'], t['version_num'], t['rank']), ('实验记录', 2.0, 2.0))

    def test_diff_summary(self):
        d = versioning.diff_summary(b'a\nb\nc\n', b'a\nx\nc\nd\n')
        self.assertTrue(d['available'])
        self.assertTrue(d['changed'])
        self.assertEqual((d['lines_added'], d['lines_removed'], d['content_mode']), (2, 1, 'text'))
        self.assertLess(d['similarity'], 1)
        same = versioning.diff_summary(b'a\n', b'a\n')
        self.assertFalse(same['changed'])

class TestPipeline(Base):
    def test_alias_by_hash(self):
        content = 'sample,value\na,1\nb,2\n'
        case = minimal_case([
            {'id': 'F01', 'path': 'raw/scan.csv', 'content': content},
            {'id': 'F02', 'path': 'raw/scan - 副本.csv', 'content': content},
            {'id': 'F03', 'path': 'notes/readme.md', 'content': '# Notes\nhello\n'},
        ], metadata=[{'file': 'F01', 'project': 'PRJ-2024', 'year': 2024, 'doc_type': 'data', 'date': '2024-05-01'},
                     {'file': 'F03', 'project': 'PRJ-2024', 'year': 2024, 'doc_type': 'document'}])
        p, out, res = self.run_case(case)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(res['status'], 'complete')
        self.assertEqual(res['summary']['aliases'], 1)
        self.assertEqual(res['summary']['stored_files'], 2)
        self.assertEqual(len(res['duplicates']), 1)
        g = res['duplicates'][0]
        self.assertEqual(g['primary_file'], 'F01')
        self.assertEqual(g['alias_files'], ['F02'])
        self.assertEqual(g['reason'], 'identical_sha256')
        inv = {r['file_id']: r for r in res['inventory']}
        self.assertEqual(inv['F02']['status'], 'alias')
        self.assertEqual(inv['F02']['alias_of'], 'F01')
        self.assertFalse(inv['F02']['stored'])
        self.assertTrue(any(s['reason'] == 'alias_of_primary' for s in res['skipped']))
        self.assertEqual(set(e['file_id'] for e in res['archive']['entries']), {'F01', 'F03'})

    def test_notes_relations_en_zh(self):
        case = minimal_case([
            {'id': 'F01', 'path': 'notes/exp_v1.md', 'content': 'step one\nstep two\n'},
            {'id': 'F02', 'path': 'notes/exp_v2.md', 'content': 'step one\nstep two updated\nstep three\n'},
            {'id': 'F03', 'path': 'notes/exp_final.md', 'content': 'step one\nfinal\n'},
            {'id': 'F04', 'path': 'report/old_report.md', 'content': 'draft report body\n'},
            {'id': 'F05', 'path': 'report/报告终稿.md', 'content': 'final report body\n'},
        ], metadata=[{'file': f, 'project': 'PRJ-2024', 'year': 2024} for f in ('F01', 'F02', 'F03', 'F04', 'F05')],
           notes=['exp_v2.md 替代 exp_v1.md', 'exp_final.md 是 exp_v2.md 的新版本', 'report/报告终稿.md replaces old_report.md'])
        p, out, res = self.run_case(case)
        self.assertEqual(p.returncode, 0, p.stderr)
        chains = {}
        for d in res['versions']:
            ids = tuple(c['primary_file'] for c in d['chain'])
            if len(ids) > 1:
                chains[ids] = d
        self.assertEqual(set(chains), {('F01', 'F02', 'F03'), ('F04', 'F05')})
        d = chains[('F01', 'F02', 'F03')]
        self.assertFalse(d['chain'][0]['is_latest'])
        self.assertTrue(d['chain'][-1]['is_latest'])
        self.assertEqual(d['chain'][1]['supersedes'], 'F01')
        self.assertEqual(d['chain'][2]['supersedes'], 'F02')
        self.assertTrue(d['chain'][1]['evidence'])
        self.assertEqual(d['latest_file'], 'F03')
        self.assertEqual(chains[('F04', 'F05')]['chain'][1]['supersedes'], 'F04')
        self.assertEqual(res['summary']['version_links'], 3)

    def test_chain_order_and_diff(self):
        case = minimal_case([
            {'id': 'F01', 'path': 'notes/exp_final.md', 'content': 'a\nc\n'},
            {'id': 'F02', 'path': 'notes/exp_v1.md', 'content': 'a\nb\n'},
            {'id': 'F03', 'path': 'notes/exp_v2.md', 'content': 'a\nb\nc\n'},
        ], metadata=[{'file': f, 'project': 'PRJ-2024', 'year': 2024} for f in ('F01', 'F02', 'F03')])
        p, out, res = self.run_case(case)
        self.assertEqual(p.returncode, 0, p.stderr)
        multi = [d for d in res['versions'] if d['version_count'] > 1]
        self.assertEqual(len(multi), 1)
        d = multi[0]
        self.assertEqual([c['primary_file'] for c in d['chain']], ['F02', 'F03', 'F01'])
        self.assertEqual([c['version_label'] for c in d['chain']], ['v1', 'v2', 'final'])
        self.assertEqual(d['chain'][1]['diff_from_previous']['lines_added'], 1)
        self.assertTrue(d['chain'][2]['diff_from_previous']['changed'])
        self.assertEqual(d['chain'][2]['diff_from_previous']['lines_removed'], 1)
        self.assertEqual(d['latest_file'], 'F01')

    def test_name_collision_not_version(self):
        case = minimal_case([
            {'id': 'F01', 'path': 'report/Summary.md', 'content': '# Report A\ncurrent numbers\n'},
            {'id': 'F02', 'path': 'report/summary .md', 'content': '# Report B\ndifferent numbers\n'},
        ], metadata=[{'file': 'F01', 'title': 'Report A', 'project': 'PRJ-2024', 'year': 2024, 'doc_type': 'document'},
                     {'file': 'F02', 'title': 'Report B', 'project': 'PRJ-2024', 'year': 2024, 'doc_type': 'document'}])
        p, out, res = self.run_case(case)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(res['summary']['documents'], 2)
        self.assertEqual(res['summary']['duplicate_groups'], 0)
        self.assertEqual(res['summary']['collisions'], 1)
        self.assertEqual(res['summary']['stored_files'], 2)
        conf = [c for c in res['conflicts'] if c['type'] == 'name_collision'][0]
        self.assertEqual(conf['status'], 'resolved')
        self.assertEqual(conf['kept_file'], 'F01')
        self.assertEqual(conf['renamed_files'], ['F02'])
        paths = sorted(e['archive_path'] for e in res['archive']['entries'])
        self.assertEqual(paths[0], 'PRJ-2024/2024/document/summary.md')
        self.assertTrue(paths[1].startswith('PRJ-2024/2024/document/summary__'))
        self.assertTrue(paths[1].endswith('.md'))
        self.assertEqual(res['status'], 'complete')
        self.assertTrue(any(c['action'] == 'path_disambiguated' for c in res['change_log']))

    def test_metadata_precedence_provenance(self):
        content = '---\nTitle: FM Title\nAuthor: FrontAuthor\nYear: 2023\nAccess: public\nKeywords: a, b\n---\nbody\n'
        case = minimal_case([
            {'id': 'F01', 'path': 'docs/note.md', 'content': content},
        ], metadata=[{'file': 'F01', 'title': 'Table Title', 'author': 'Table_Author', 'date': '2024-03-05',
                     'project': 'PRJ-2024', 'doc_type': 'document', 'keywords': 'x; y'}])
        p, out, res = self.run_case(case)
        self.assertEqual(p.returncode, 0, p.stderr)
        e = res['metadata_catalog']['entries'][0]
        f = e['fields']
        prov = e['provenance']
        self.assertEqual(f['title'], 'Table Title')
        self.assertEqual(prov['title']['source'], 'case.metadata_table')
        self.assertEqual(f['authors'], ['Table_Author'])
        self.assertEqual(prov['authors']['source'], 'case.metadata_table')
        self.assertEqual(f['year'], 2023)
        self.assertEqual(prov['year']['source'], 'front_matter')
        self.assertEqual(f['access'], 'public')
        self.assertEqual(prov['access']['source'], 'front_matter')
        self.assertEqual(sorted(f['keywords']), ['x', 'y'])
        self.assertEqual(prov['keywords']['source'], 'case.metadata_table')
        self.assertEqual(f['date'], '2024-03-05')
        self.assertEqual(f['project'], 'PRJ-2024')
        self.assertGreaterEqual(res['metadata_catalog']['fields_with_explicit_provenance'], 8)
        self.assertEqual(e['missing_fields'][:1], ['instrument'])
        self.assertEqual(res['status'], 'complete')

    def test_retention_rules(self):
        case = minimal_case([
            {'id': 'F01', 'path': 'data/old.csv', 'content': 'x,y\n1,2\n'},
            {'id': 'F02', 'path': 'docs/new.md', 'content': '# new\n'},
            {'id': 'F03', 'path': 'misc/blob.txt', 'content': 'unknown date\n'},
            {'id': 'F04', 'path': 'docs/conf.md', 'content': '# restricted\n'},
        ], metadata=[
            {'file': 'F01', 'project': 'PRJ-2024', 'doc_type': 'data', 'date': '2015-01-01', 'title': 'Old data'},
            {'file': 'F02', 'project': 'PRJ-2024', 'doc_type': 'document', 'year': 2024, 'title': 'New doc'},
            {'file': 'F03', 'project': 'PRJ-2024', 'doc_type': 'other', 'title': 'Undated blob'},
            {'file': 'F04', 'project': 'PRJ-2024', 'doc_type': 'document', 'date': '2024-06-01', 'access': 'confidential', 'title': 'Secret doc'},
        ])
        p, out, res = self.run_case(case)
        self.assertEqual(p.returncode, 0, p.stderr)
        rows = {r['title']: r for r in res['retention']}
        r1 = rows['Old data']
        self.assertEqual((r1['retention_class'], r1['retention_years'], r1['retain_until'], r1['status'], r1['expired']), ('long', 10, '2025-01-01', 'expired', True))
        r2 = rows['New doc']
        self.assertEqual((r2['retention_class'], r2['retention_years'], r2['retain_until'], r2['status']), ('standard', 5, '2029-12-31', 'active'))
        self.assertEqual(r2['basis_source'], 'metadata.year')
        r3 = rows['Undated blob']
        self.assertEqual((r3['retention_class'], r3['retain_until'], r3['status'], r3['review_after']), ('short', None, 'undetermined', None))
        r4 = rows['Secret doc']
        self.assertEqual((r4['access_scope'], r4['access_basis'], r4['retain_until']), ('restricted', 'case.metadata_table', '2029-06-01'))
        self.assertEqual(res['status'], 'partial')
        self.assertTrue(any(i['code'] == 'retention_date_undetermined' and i['severity'] == 'warn' for i in res['uncertainty']))
        self.assertEqual(res['summary']['warnings'], 1)

    def test_custom_template_and_safe_components(self):
        case = minimal_case([
            {'id': 'F01', 'path': 'in/report final.md', 'content': '# Annual\nbody\n'},
            {'id': 'F02', 'path': 'in/raw.csv', 'content': 'a,b\n1,2\n'},
        ], metadata=[
            {'file': 'F01', 'title': 'Annual report', 'project': 'PRJ 9/9', 'doc_type': 'document', 'year': 2024, 'access': 'restricted'},
            {'file': 'F02', 'title': 'Raw data', 'project': 'PRJ 9/9', 'doc_type': 'data', 'year': 2024},
        ], rules={'directory_template': '{project}/{access}/{doc_type}/{filename}'})
        p, out, res = self.run_case(case)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(res['directory_tree']['template'], '{project}/{access}/{doc_type}/{filename}')
        paths = sorted(e['archive_path'] for e in res['archive']['entries'])
        self.assertEqual(paths, ['PRJ_9_9/internal/data/raw.csv', 'PRJ_9_9/restricted/document/report_final.md'])
        self.assertEqual(common.sanitize_component('a/b\\c..d e'), 'a_b_c_d_e')
        self.assertNotIn('..', ' '.join(paths))
        self.assertEqual(res['status'], 'complete')

class TestDemo(Base):
    def test_demo_deterministic_artifacts(self):
        rep = _STATE['report']
        self.assertTrue(rep['ok'])
        self.assertEqual(rep['status'], 'partial')
        self.assertIn('result_sha256', rep)
        d2 = Path(self.tmp) / 'demo2'
        p = cli('demo', '--dir', d2)
        self.assertEqual(p.returncode, 0, p.stderr)
        r2 = json.loads(p.stdout)
        self.assertEqual(r2['result_sha256'], rep['result_sha256'])
        for rel in ('output/result.json', 'output/manifest.json', 'output/checksums.sha256', 'output/archive.tar', 'output/index.json'):
            a = (_STATE['dir'] / rel).read_bytes()
            b = (d2 / rel).read_bytes()
            self.assertEqual(a, b, rel)

    def test_demo_archive_manifest_and_checksums(self):
        out = _STATE['dir'] / 'output'
        res = _STATE['res']
        arch = res['archive']
        mf = jload(out / 'manifest.json')
        self.assertEqual(mf['entries'], arch['entries'])
        self.assertEqual(common.sha256_bytes(common.canonical_json(mf).encode('utf8')), arch['manifest_sha256'])
        lines = (out / 'checksums.sha256').read_text(encoding='utf8').splitlines()
        self.assertEqual(len(lines), arch['entries_count'])
        self.assertEqual([l.split('  ')[0] for l in lines], [e['sha256'] for e in arch['entries']])
        self.assertEqual([l.split('  ')[1] for l in lines], sorted(e['archive_path'] for e in arch['entries']))
        self.assertEqual(common.sha256_file(out / 'archive.tar'), arch['tar_sha256'])
        with tarfile.open(out / 'archive.tar', 'r') as tf:
            members = tf.getmembers()
            self.assertEqual([m.name for m in members], [e['archive_path'] for e in arch['entries']])
            self.assertTrue(all(m.mtime == 0 and m.uid == 0 and m.gid == 0 and m.mode == 0o644 for m in members))
        self.assertEqual(res['summary']['archive_entries'], 11)
        self.assertEqual(res['summary']['archive_total_bytes'], sum(e['size_bytes'] for e in arch['entries']))
        self.assertEqual(arch['entries_count'], res['summary']['stored_files'])

    def test_verify_ok_and_tamper_detection(self):
        rep = _STATE['report']
        self.assertTrue(rep['verify']['ok'])
        self.assertEqual(rep['verify']['failed'], [])
        self.assertGreaterEqual(rep['verify']['checks_passed'], 50)
        out = _STATE['dir'] / 'output'
        p = cli('verify', out / 'result.json')
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue(json.loads(p.stdout)['ok'])
        copy = Path(self.tmp) / 'tampered'
        shutil.copytree(out, copy)
        target = next((copy / 'organized').rglob('*.md'))
        target.write_text(target.read_text(encoding='utf8') + 'tampered', encoding='utf8')
        p2 = cli('verify', copy / 'result.json')
        self.assertEqual(p2.returncode, 1)
        v = json.loads(p2.stdout)
        self.assertFalse(v['ok'])
        self.assertTrue(any(c['check'].startswith('materialized_') and not c['ok'] for c in v['failed']))
        copy2 = Path(self.tmp) / 'tampered2'
        shutil.copytree(out, copy2)
        rp = copy2 / 'result.json'
        r = jload(rp)
        r['archive']['manifest_sha256'] = '0' * 64
        rp.write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding='utf8')
        p3 = cli('verify', rp)
        self.assertEqual(p3.returncode, 1)
        self.assertIn('manifest_sha256_matches', [c['check'] for c in json.loads(p3.stdout)['failed']])

    def test_demo_queries_operations_recovery(self):
        res = _STATE['res']
        self.assertEqual([q['kind'] for q in res['query_results']], ['duplicates', 'versions', 'access', 'archive', 'search'])
        self.assertEqual([q['status'] for q in res['query_results']], ['answered', 'answered', 'answered', 'answered', 'not_found'])
        q = {x['query_id']: x for x in res['query_results']}
        self.assertEqual(q['Q5']['matches'], [])
        self.assertIn('experiment_notes_final.md', q['Q2']['answer'])
        self.assertEqual(q['Q1']['details']['total_groups'], 2)
        self.assertEqual(q['Q3']['details']['filter'], 'restricted')
        self.assertTrue(any(r['access_scope'] == 'restricted' for r in q['Q3']['details']['rows']))
        self.assertEqual(q['Q4']['details']['manifest_sha256'], res['archive']['manifest_sha256'])
        ops = res['operations']
        self.assertEqual([o['op'] for o in ops], ['ingest', 'rebuild_index', 'verify_archive', 'search', 'recover'])
        self.assertTrue(all(o['status'] == 'ok' for o in ops))
        idx_path = _STATE['dir'] / 'output' / 'index.json'
        self.assertTrue(idx_path.exists())
        idx = jload(idx_path)
        self.assertEqual(idx['doc_count'], res['summary']['documents'])
        self.assertEqual(res['search_index']['sha256'], common.sha256_file(idx_path))
        acts = {a['file_id']: a['action'] for a in res['recovery']}
        self.assertEqual(acts, {'F01': 'confirmed_existing', 'F04': 'recovered_incomplete', 'F06': 'still_incomplete',
                                'F07': 'recovered_incomplete', 'F09': 'recovered_incomplete'})
        self.assertEqual(res['summary']['queries_not_found'], 1)
        self.assertEqual(res['summary']['operations'], 5)
        self.assertEqual(res['summary']['contract_fields_missing'], 0)
        self.assertEqual(set(res['contract']['fields']) <= set(res), True)

    def test_demo_naive_comparison_metrics(self):
        comp = _STATE['report']['comparison']
        self.assertEqual(comp['duplicates']['truth'], ['F01+F02', 'F03+F11'])
        self.assertEqual(comp['duplicates']['tool']['f1'], 1.0)
        self.assertEqual(comp['duplicates']['naive_flagged'], ['F13+F14'])
        self.assertEqual(comp['duplicates']['naive']['f1'], 0.0)
        self.assertEqual(comp['version_links']['truth'], ['F03->F04', 'F04->F05', 'F08->F09'])
        self.assertEqual(comp['version_links']['tool']['f1'], 1.0)
        self.assertEqual((comp['version_links']['naive']['tp'], comp['version_links']['naive']['fp']), (1, 1))
        self.assertEqual(comp['version_links']['naive']['f1'], 0.4)
        integ = comp['integrity']
        self.assertEqual((integ['tool_status'], integ['naive_status_claimed']), ('partial', 'complete'))
        self.assertEqual((integ['tool_missing_detected'], integ['tool_hash_mismatch_detected']), (1, 1))
        self.assertEqual((integ['naive_missing_detected'], integ['naive_hash_mismatch_detected']), (0, 0))
        self.assertEqual((integ['tool_stored_files'], integ['naive_stored_files'], integ['naive_overwritten_files']), (11, 13, 1))
        self.assertEqual(integ['tool_conflicts_recorded'], 2)
        meta = comp['metadata']
        self.assertEqual(meta['naive_fields_filled'], 0)
        self.assertGreaterEqual(meta['tool_fields_with_explicit_provenance'], 100)
        self.assertEqual(meta['tool_files_with_any_metadata'], 15)
        self.assertEqual(comp['recovery']['tool_recovery_actions'], 5)

class TestContractAndEdges(Base):
    def test_contract_mapping_and_unmapped_field(self):
        case = minimal_case([
            {'id': 'F01', 'path': 'data/a.csv', 'content': 'a,b\n1,2\n'},
        ], metadata=[{'file': 'F01', 'project': 'PRJ-2024', 'year': 2024, 'doc_type': 'data'}],
           output_contract={'fields': ['case_id', 'files', 'queries', 'custom_blob']})
        p, out, res = self.run_case(case)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(res['case_id'], 't-001')
        self.assertEqual(res['files'], res['inventory'])
        self.assertEqual(res['queries'], res['query_results'])
        self.assertIsNone(res['custom_blob'])
        self.assertEqual(res['contract']['mapping']['files'], 'inventory')
        self.assertEqual(res['contract']['mapping']['queries'], 'query_results')
        self.assertEqual(res['contract']['missing'], ['custom_blob'])
        self.assertEqual(res['status'], 'partial')
        self.assertTrue(any(i['code'] == 'contract_field_unmapped' and i['scope'] == 'custom_blob' for i in res['uncertainty']))
        p2, out2, res2 = self.run_case(case, args=('--map-field', 'custom_blob=summary'), name='mapped')
        self.assertEqual(p2.returncode, 0, p2.stderr)
        self.assertEqual(res2['contract']['missing'], [])
        self.assertEqual(res2['custom_blob'], res2['summary'])
        self.assertEqual(res2['status'], 'complete')

    def test_disk_files_and_roots(self):
        ws = Path(self.tmp) / 'disk'
        case_dir = ws / 'input'
        write_text(case_dir / 'data' / 'a.txt', 'alpha file\n')
        write_text(case_dir / 'data' / 'sub' / 'b.txt', 'beta file\n')
        ext_dir = ws / 'extra'
        write_text(ext_dir / 'nested' / 'c.csv', 'c1,c2\n1,2\n')
        write_text(ws / 'outside.txt', 'should not be read\n')
        case = minimal_case([
            {'id': 'F01', 'path': 'data/a.txt'},
            {'id': 'F02', 'path': 'b.txt'},
            {'id': 'F03', 'path': 'c.csv'},
            {'id': 'F04', 'path': '../outside.txt'},
            {'id': 'F05', 'path': 'data/not_there.txt'},
        ], metadata=[{'file': f, 'project': 'PRJ-2024', 'year': 2024} for f in ('F01', 'F02', 'F03', 'F04', 'F05')])
        cp = case_dir / 'case.json'
        cp.write_text(json.dumps(case, ensure_ascii=False), encoding='utf8')
        out = ws / 'out'
        p = cli('run', cp, '--out', out, env={'LIBRARY_INGEST_ROOTS': str(ext_dir)})
        self.assertEqual(p.returncode, 0, p.stderr)
        res = jload(out / 'result.json')
        inv = {r['file_id']: r for r in res['inventory']}
        self.assertEqual(inv['F01']['status'], 'verified')
        self.assertEqual(inv['F01']['source_kind'], 'disk')
        self.assertEqual(inv['F01']['resolved_from'], 'direct')
        self.assertEqual(inv['F01']['sha256'], sha('alpha file\n'))
        self.assertEqual(inv['F02']['status'], 'verified')
        self.assertEqual(inv['F02']['resolved_from'], 'basename_search')
        self.assertEqual(inv['F03']['status'], 'verified')
        self.assertEqual(inv['F03']['sha256'], sha('c1,c2\n1,2\n'))
        self.assertEqual(inv['F04']['status'], 'missing')
        self.assertEqual(inv['F05']['status'], 'missing')
        self.assertEqual(res['status'], 'partial')
        self.assertEqual(res['summary']['verified'], 3)
        self.assertEqual(res['summary']['missing'], 2)
        self.assertTrue(all((out / 'organized').rglob('*')))
        stored = sorted(e['archive_path'] for e in res['archive']['entries'])
        self.assertEqual(len(stored), 3)
        for rel in stored:
            self.assertTrue((out / 'organized' / rel).exists())

    def test_empty_case_failed_status(self):
        case = minimal_case([])
        p, out, res = self.run_case(case)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(res['status'], 'failed')
        self.assertEqual(res['summary']['input_files'], 0)
        self.assertEqual(res['inventory'], [])
        self.assertEqual(res['archive']['entries_count'], 0)
        vp = cli('verify', out / 'result.json')
        self.assertEqual(vp.returncode, 0, vp.stderr)
        self.assertTrue(json.loads(vp.stdout)['ok'])

    def test_invalid_case_json_nonzero_exit(self):
        bad = Path(self.tmp) / 'bad' / 'case.json'
        bad.parent.mkdir(parents=True, exist_ok=True)
        bad.write_text('{not json', encoding='utf8')
        p = cli('run', bad, '--out', bad.parent / 'out')
        self.assertNotEqual(p.returncode, 0)

    def test_only_missing_files_failed_status(self):
        case = minimal_case([{'id': 'F01', 'path': 'nope/gone.pdf'}])
        p, out, res = self.run_case(case)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(res['status'], 'failed')
        self.assertEqual(res['summary']['missing'], 1)
        self.assertEqual(res['skipped'][0]['reason'], 'file_not_found')
        self.assertEqual(res['archive']['entries_count'], 0)

    def test_unsupported_operation_reported(self):
        case = minimal_case([
            {'id': 'F01', 'path': 'data/a.csv', 'content': 'a,b\n1,2\n'},
        ], metadata=[{'file': 'F01', 'project': 'PRJ-2024', 'year': 2024, 'doc_type': 'data'}],
           operations=[{'op': 'teleport'}, {'op': 'dedupe'}])
        p, out, res = self.run_case(case)
        self.assertEqual(p.returncode, 0, p.stderr)
        ops = {o['op']: o for o in res['operations']}
        self.assertEqual(ops['teleport']['status'], 'unsupported')
        self.assertEqual(ops['dedupe']['status'], 'ok')
        self.assertTrue(any(i['code'] == 'operation_unsupported' for i in res['uncertainty']))
        self.assertEqual(res['status'], 'complete')


class TestRobustness(Base):
    def test_exception_fallback_writes_honest_result(self):
        d = Path(self.tmp) / 'bad2'
        d.mkdir(parents=True, exist_ok=True)
        cp = d / 'case.json'
        cp.write_text('{broken', encoding='utf8')
        out = d / 'out'
        p = cli('run', cp, '--out', out)
        self.assertNotEqual(p.returncode, 0)
        self.assertTrue((out / 'result.json').exists())
        res = jload(out / 'result.json')
        self.assertEqual(res['status'], 'failed')
        self.assertEqual(res['uncertainty'][0]['code'], 'pipeline_exception')
        self.assertEqual(res['inventory'], [])
        self.assertIn('JSON', res['error']['type'])
        self.assertEqual(res['archive']['entries'], [])

    def test_absolute_path_and_metadata_file(self):
        ws = Path(self.tmp) / 'abs'
        case_dir = ws / 'input'
        ext = ws / 'external'
        write_text(ext / 'abs.csv', 'a,b\n1,2\n')
        write_text(case_dir / 'meta.csv',
                   'file,title,project,year,doc_type,date,access\n'
                   'F01,Abs data,PRJ-2024,2024,document,2024\u5e745\u67081\u65e5,\u5185\u90e8\u516c\u5f00\n')
        case = minimal_case([{'id': 'F01', 'path': str((ext / 'abs.csv').resolve())}])
        case['metadata_file'] = 'meta.csv'
        case['required_output_fields'] = ['case_id', 'files', 'metadata', 'custom_unknown']
        cp = case_dir / 'case.json'
        cp.write_text(json.dumps(case, ensure_ascii=False), encoding='utf8')
        out = ws / 'out'
        p = cli('run', cp, '--out', out)
        self.assertEqual(p.returncode, 0, p.stderr)
        res = jload(out / 'result.json')
        inv = res['inventory'][0]
        self.assertEqual(inv['status'], 'verified')
        self.assertEqual(inv['resolved_from'], 'absolute_path')
        e = res['metadata_catalog']['entries'][0]
        self.assertEqual(e['fields']['title'], 'Abs data')
        self.assertEqual(e['fields']['date'], '2024-05-01')
        self.assertEqual(e['fields']['access'], 'internal')
        self.assertEqual(e['provenance']['title']['source'], 'case.metadata_table')
        self.assertEqual(res['retention'][0]['retain_until'], '2029-05-01')
        self.assertEqual(res['files'], res['inventory'])
        self.assertEqual(res['metadata'], res['metadata_catalog'])
        self.assertIsNone(res['custom_unknown'])
        self.assertEqual(res['status'], 'partial')

    def test_chinese_contract_note_file_and_query_kinds(self):
        notes = '- report_v2.md \u66ff\u4ee3 report_v1.md\n'
        case = minimal_case([
            {'id': 'F01', 'path': 'notes/report_v1.md', 'content': '# v1\nline one\n'},
            {'id': 'F02', 'path': 'notes/report_v2.md', 'content': '# v2\nline one\nline two\n'},
            {'id': 'F03', 'path': 'admin/version_notes.txt', 'content': notes},
        ], metadata=[{'file': f, 'project': 'PRJ-2024', 'year': 2024, 'doc_type': 'document'} for f in ('F01', 'F02', 'F03')],
           queries=['\u54ea\u4e9b\u6587\u4ef6\u7f3a\u5931\u6216\u65e0\u6cd5\u8bfb\u53d6\uff1f',
                    '\u6709\u54ea\u4e9b\u540c\u540d\u51b2\u7a81\uff1f',
                    '\u5148\u524d\u8fdb\u5ea6\u6062\u590d\u4e86\u54ea\u4e9b\u6587\u4ef6\uff1f'],
           prior_state=[{'file': 'F01', 'status': '\u5df2\u5b8c\u6210'}, {'file': 'F02', 'status': 'pending'}],
           output_contract={'fields': ['\u6587\u4ef6\u6e05\u5355', '\u5143\u6570\u636e\u6e05\u5355', '\u76ee\u5f55\u6811',
                                       '\u91cd\u590d\u6587\u4ef6', '\u7248\u672c\u5173\u7cfb', '\u6743\u9650\u6e05\u5355',
                                       '\u5f52\u6863\u6e05\u5355', '\u4fdd\u7559\u671f\u9650', '\u67e5\u8be2\u7ed3\u679c',
                                       '\u64cd\u4f5c\u65e5\u5fd7', '\u8df3\u8fc7\u6587\u4ef6', '\u51b2\u7a81\u8bb0\u5f55',
                                       '\u6062\u590d\u8bb0\u5f55', '\u6765\u6e90\u8bc1\u636e', '\u4e0d\u786e\u5b9a\u9879', '\u7edf\u8ba1\u6458\u8981']})
        p, out, res = self.run_case(case)
        self.assertEqual(p.returncode, 0, p.stderr)
        multi = [d for d in res['versions'] if d['version_count'] > 1]
        self.assertEqual(len(multi), 1)
        self.assertEqual([c['primary_file'] for c in multi[0]['chain']], ['F01', 'F02'])
        self.assertTrue(any('note_file:' in e.get('source', '') for e in multi[0]['chain'][1]['evidence']))
        m = res['contract']['mapping']
        self.assertEqual((m['\u6587\u4ef6\u6e05\u5355'], m['\u5143\u6570\u636e\u6e05\u5355'], m['\u5f52\u6863\u6e05\u5355']), ('inventory', 'metadata_catalog', 'archive'))
        self.assertEqual((m['\u7248\u672c\u5173\u7cfb'], m['\u91cd\u590d\u6587\u4ef6'], m['\u76ee\u5f55\u6811']), ('versions', 'duplicates', 'directory_tree'))
        self.assertEqual(res['contract']['missing'], [])
        self.assertEqual([q['kind'] for q in res['query_results']], ['skipped', 'conflicts', 'recovery'])
        self.assertTrue(all(q['status'] == 'answered' for q in res['query_results']))
        acts = {a['file_id']: a['action'] for a in res['recovery']}
        self.assertEqual(acts, {'F01': 'confirmed_existing', 'F02': 'recovered_incomplete'})
        self.assertEqual(res['status'], 'complete')

    def test_binary_file_does_not_inject_metadata(self):
        ws = Path(self.tmp) / 'bin'
        write_text(ws / 'case.json', '{}')
        (ws / 'doc.pdf').write_bytes(b'%PDF-1.4\nTitle: Injected\nAuthor: Ghost\n')
        case = minimal_case([{'id': 'F01', 'path': 'doc.pdf'}],
                            metadata=[{'file': 'F01', 'project': 'PRJ-2024', 'year': 2024, 'doc_type': 'pdf'}])
        cp = ws / 'case2.json'
        cp.write_text(json.dumps(case, ensure_ascii=False), encoding='utf8')
        out = ws / 'out'
        p = cli('run', cp, '--out', out)
        self.assertEqual(p.returncode, 0, p.stderr)
        res = jload(out / 'result.json')
        e = res['metadata_catalog']['entries'][0]
        self.assertEqual(e['provenance']['title']['source'], 'filename_stem')
        self.assertNotIn('authors', e['fields'])
        self.assertEqual(res['inventory'][0]['status'], 'verified')


class TestV3(Base):
    def test_access_negation_and_retention_fuzzy(self):
        self.assertEqual(organize.norm_access('不公开'), 'restricted')
        self.assertEqual(organize.norm_access('非公开'), 'restricted')
        self.assertEqual(organize.norm_access('不对外'), 'restricted')
        self.assertEqual(organize.norm_access('公开'), 'public')
        self.assertEqual(organize.norm_access('内部'), 'internal')
        self.assertEqual(organize.norm_retention('5 年'), 'standard')
        self.assertEqual(organize.norm_retention('10 years'), 'long')
        self.assertEqual(organize.norm_retention('3 年'), 'short')
        self.assertEqual(organize.norm_retention('长期保存'), 'long')
        self.assertEqual(organize.norm_retention('24个月'), 'short')

    def test_query_kind_priority_and_cjk_kind_fallback(self):
        case = minimal_case([
            {'id': 'F01', 'path': 'notes/exp_v1.md', 'content': '# v1\nline one\n'},
            {'id': 'F02', 'path': 'notes/exp_v2.md', 'content': '# v2\nline one\nline two\n'},
        ], metadata=[{'file': f, 'project': 'PRJ-2024', 'year': 2024, 'doc_type': 'document'} for f in ('F01', 'F02')],
           queries=[
               '有哪些重复副本或同名冲突？',
               {'question': '哪个是最新版本？', 'kind': '版本'},
               '哪些文件无权限读取失败？',
               '哪些文件是机密受限的？',
               '归档清单校验结果如何？',
               '保留期是否过期？',
               '先前进度恢复了哪些文件？',
               '有哪些同名冲突？',
               '检索碳化硅的文献',
           ])
        p, out, res = self.run_case(case)
        self.assertEqual(p.returncode, 0, p.stderr)
        kinds = [q['kind'] for q in res['query_results']]
        self.assertEqual(kinds, ['duplicates', 'versions', 'skipped', 'access', 'archive', 'retention', 'recovery', 'conflicts', 'search'])
        self.assertEqual(res['status'], 'complete')

    def test_metadata_list_refs_access_retention(self):
        case = minimal_case([
            {'id': 'F01', 'path': 'data/a.csv', 'content': 'a,b\n1,2\n'},
            {'id': 'F02', 'path': 'data/b.csv', 'content': 'a,b\n3,4\n'},
            {'id': 'F03', 'path': 'data/c.csv', 'content': 'a,b\n5,6\n'},
        ], metadata=[
            {'files': ['F01', 'F02'], 'project': 'PRJ-2024', 'year': 2024, 'doc_type': 'data', 'access': '不公开', 'retention_class': '5 年', 'title': 'Conf data'},
            {'file': 'F03', 'project': 'PRJ-2024', 'year': 2024, 'doc_type': 'data', 'access': '公开', 'retention_class': '10 years', 'title': 'Open data'},
        ])
        p, out, res = self.run_case(case)
        self.assertEqual(p.returncode, 0, p.stderr)
        rows = {r['title']: r for r in res['retention']}
        self.assertEqual((rows['Conf data']['access_scope'], rows['Conf data']['retention_class']), ('restricted', 'standard'))
        self.assertEqual((rows['Open data']['access_scope'], rows['Open data']['retention_class']), ('public', 'long'))
        self.assertEqual(res['status'], 'complete')

    def test_state_sections_and_non_status_scalars(self):
        self.assertEqual(adapt.collect_state({'index': {'path': 'idx.json', 'schema': 'v1', 'generated': '2026-01-01'}}), [])
        st = adapt.collect_state({'index': {'path': 'idx.json'}, 'prior_state': {'F01': '已完成', 'F02': 'pending'}})
        self.assertEqual([(e['ref'], e['status']) for e in st], [('F01', '已完成'), ('F02', 'pending')])
        st = adapt.collect_state({'prior_state': {'ent': {'F01': {'status': 'complete', 'sha256': 'a' * 64}}}})
        self.assertEqual([(e['ref'], e['status'], e['sha256']) for e in st], [('F01', 'complete', 'a' * 64)])
        st = adapt.collect_state({'recovery': {'files': {'a.txt': 'complete', 'b.txt': 'pending'}}})
        self.assertEqual([(e['ref'], e['status']) for e in st], [('a.txt', 'complete'), ('b.txt', 'pending')])
        st = adapt.collect_state({'prior_state': ['report_v1.md', 'see admin notes']})
        self.assertEqual([e['ref'] for e in st], ['report_v1.md'])
        case = minimal_case([
            {'id': 'F01', 'path': 'notes/report_v1.md', 'content': '# v1\nbody\n'},
            {'id': 'F02', 'path': 'notes/report_v2.md', 'content': '# v2\nbody\nmore\n'},
        ], metadata=[{'file': f, 'project': 'PRJ-2024', 'year': 2024, 'doc_type': 'document'} for f in ('F01', 'F02')],
           index={'path': 'index.json', 'schema': 'v1', 'generated': '2026-01-01'},
           prior_state={'F01': '已完成', 'F02': 'pending'})
        p, out, res = self.run_case(case)
        self.assertEqual(p.returncode, 0, p.stderr)
        acts = {a['file_id']: a['action'] for a in res['recovery']}
        self.assertEqual(acts, {'F01': 'confirmed_existing', 'F02': 'recovered_incomplete'})
        self.assertEqual(res['summary']['warnings'], 0)
        self.assertEqual(res['status'], 'complete')

    def test_dict_notes_key_and_sentence_clause_split(self):
        case = minimal_case([
            {'id': 'F01', 'path': 'notes/report_draft.md', 'content': '# draft\nline one\n'},
            {'id': 'F02', 'path': 'notes/report_final.md', 'content': '# final\nline one\nline two\n'},
            {'id': 'F03', 'path': 'lab/exp_v1.md', 'content': 'exp one\n'},
            {'id': 'F04', 'path': 'lab/exp_v2.md', 'content': 'exp two\n'},
            {'id': 'F05', 'path': 'misc/old.txt', 'content': 'old content\n'},
            {'id': 'F06', 'path': 'misc/old_copy.txt', 'content': 'old content copy\n'},
        ], metadata=[{'file': f, 'project': 'PRJ-2024', 'year': 2024, 'doc_type': 'document'} for f in ('F01', 'F02', 'F03', 'F04', 'F05', 'F06')],
           notes={'report_final.md': 'supersedes report_draft.md',
                  'relations': 'exp_v2.md replaces exp_v1.md. old_copy.txt is a copy of old.txt'})
        p, out, res = self.run_case(case)
        self.assertEqual(p.returncode, 0, p.stderr)
        groups = sorted(sorted(d['members']) for d in res['versions'])
        self.assertEqual(groups, [['F01', 'F02'], ['F03', 'F04'], ['F05', 'F06']])
        chains = {tuple(c['primary_file'] for c in d['chain']): d for d in res['versions']}
        self.assertIn(('F01', 'F02'), chains)
        self.assertIn(('F03', 'F04'), chains)
        ev02 = chains[('F01', 'F02')]['chain'][1]['evidence']
        self.assertTrue(any('report_final.md' in e['evidence'] and e['source'].startswith('note:') for e in ev02))
        ev04 = chains[('F03', 'F04')]['chain'][1]['evidence']
        self.assertTrue(any('exp_v2.md replaces exp_v1.md' in e['evidence'] for e in ev04))
        self.assertEqual(res['status'], 'complete')

    def test_operation_aliases_and_cjk_contract(self):
        case = minimal_case([{'id': 'F01', 'path': 'docs/plan.md', 'content': '# Plan\nbody\n'}],
                            metadata=[{'file': 'F01', 'project': 'PRJ-2024', 'year': 2024, 'doc_type': 'document'}],
                            operations=['repair_index', 'verify_checksums', 'recover_incomplete', 'find_duplicate_files', 'search_documents', 'ingest_files', 'unknown_thing'],
                            output_contract={'fields': ['变更记录', '缺失项', '文件列表']})
        p, out, res = self.run_case(case)
        self.assertEqual(p.returncode, 0, p.stderr)
        statuses = {o['op']: o['status'] for o in res['operations']}
        self.assertEqual(statuses.pop('unknown_thing'), 'unsupported')
        self.assertTrue(all(v == 'ok' for v in statuses.values()))
        idx = [o for o in res['operations'] if o['op'] == 'repair_index'][0]
        self.assertIn('built search index', idx['detail'])
        m = res['contract']['mapping']
        self.assertEqual((m['变更记录'], m['缺失项'], m['文件列表']), ('change_log', 'skipped', 'inventory'))
        self.assertEqual(res['contract']['missing'], [])
        self.assertEqual(res['status'], 'complete')
    def test_search_intent_and_skipped_focus(self):
        case = minimal_case([
            {'id': 'F01', 'path': 'docs/a.txt', 'content': 'alpha confidential plan\n'},
            {'id': 'F02', 'path': 'docs/missing.txt'},
            {'id': 'F03', 'path': 'docs/a_copy.txt', 'content': 'alpha confidential plan\n'},
        ], metadata=[{'file': f, 'project': 'PRJ-2024', 'year': 2024, 'doc_type': 'document'} for f in ('F01', 'F03')],
           queries=['检索 confidential plan', '哪些文件缺失或无法读取？'])
        p, out, res = self.run_case(case)
        self.assertEqual(p.returncode, 0, p.stderr)
        q1, q2 = res['query_results']
        self.assertEqual((q1['kind'], q1['status']), ('search', 'answered'))
        self.assertTrue(q1['matches'])
        self.assertEqual(q2['kind'], 'skipped')
        rows = q2['details']['rows']
        self.assertEqual([r['file_id'] for r in rows], ['F02'])
        self.assertEqual(rows[0]['reason'], 'file_not_found')
        self.assertGreaterEqual(q2['details']['alias_suppressed'], 1)
        self.assertNotIn('alias_of_primary', q2['answer'])

class TestV4(Base):
    def test_query_intent_strips_search_payload(self):
        import queries as qm
        infer = qm._infer_kind
        cases = [
            ('哪些文件提到关键词 missing？', 'search'),
            ('哪些文件提到关键词 version？', 'search'),
            ("Which files mention the keyword 'version'?", 'search'),
            ('搜索包含关键词“版本”的文件', 'search'),
            ('检索无权限的文件', 'search'),
            ('find duplicate files', 'duplicates'),
            ('查找包含重复内容的文件', 'duplicates'),
            ('Which files failed checksum verification?', 'archive'),
            ('哪些文件无权限读取失败？', 'skipped'),
            ('哪些文件无法访问是因为机密？', 'access'),
            ('哪些文件是内部公开的？', 'access'),
            ('哪个是最新版本？', 'versions'),
        ]
        for text, want in cases:
            self.assertEqual(infer({'text': text, 'kind': None}), want, text)

    def test_content_search_scope_and_low_weight(self):
        case = minimal_case([
            {'id': 'F01', 'path': 'notes/report_v1.md', 'content': '---\nTitle: Experiment Notes\n---\nalpha trial data\nline one\n'},
            {'id': 'F02', 'path': 'notes/report_v2.md', 'content': '---\nTitle: Experiment Notes\n---\nalpha trial data\nline one\nline two\n'},
            {'id': 'F03', 'path': 'admin/version_notes.txt', 'content': 'experiment notes 最新版本 版本链 version chain; missing keyword appears here\n'},
        ], metadata=[{'file': f, 'project': 'PRJ-2024', 'year': 2024, 'doc_type': 'document'} for f in ('F01', 'F02', 'F03')],
           queries=['experiment notes 最新版本 版本链是什么？', '哪些文件提到关键词 missing？', '检索 alpha trial',
                    '哪些文件提到关键词 version？', '哪些文件提到关键词 report_v2.md？'])
        p, out, res = self.run_case(case)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(res['status'], 'complete')
        self.assertEqual(res['summary']['warnings'], 0)
        q1, q2, q3, q4, q5 = res['query_results']
        self.assertEqual([q['kind'] for q in (q1, q2, q3, q4, q5)], ['versions', 'search', 'search', 'search', 'search'])
        self.assertEqual(q1['matches'][0]['title'], 'Experiment Notes')
        self.assertEqual(q1['matches'][0]['score'], 6.0)
        self.assertEqual(q1['matches'][1]['score'], 3.0)
        for m in q1['matches']:
            self.assertFalse(any(e.get('field') == 'content' for e in m.get('evidence', [])))
        self.assertEqual(q2['matches'][0]['title'], 'version notes')
        self.assertEqual([e['field'] for e in q2['matches'][0]['evidence'] if e.get('field') == 'content'], ['content'])
        self.assertEqual((q3['status'], q3['matches'][0]['title']), ('answered', 'Experiment Notes'))
        self.assertEqual((q4['status'], q4['kind']), ('answered', 'search'))
        self.assertEqual(q5['matches'][0]['title'], 'Experiment Notes')

    def test_access_phrase_and_negation_filters(self):
        case = minimal_case([
            {'id': 'F01', 'path': 'docs/pub.md', 'content': 'public doc\n'},
            {'id': 'F02', 'path': 'docs/restricted.md', 'content': 'restricted doc\n'},
            {'id': 'F03', 'path': 'docs/internal.md', 'content': 'internal doc\n'},
        ], metadata=[
            {'file': 'F01', 'project': 'PRJ-2024', 'year': 2024, 'doc_type': 'document', 'access': '公开'},
            {'file': 'F02', 'project': 'PRJ-2024', 'year': 2024, 'doc_type': 'document', 'access': '不公开'},
            {'file': 'F03', 'project': 'PRJ-2024', 'year': 2024, 'doc_type': 'document', 'access': '内部公开'},
        ], queries=['哪些文件是内部公开的？', '哪些文件是非公开的？', '哪些文件是公开的？', '哪些文件是机密受限的？'])
        p, out, res = self.run_case(case)
        self.assertEqual(p.returncode, 0, p.stderr)
        scopes = {r['title']: r['access_scope'] for r in res['retention']}
        self.assertEqual(scopes, {'pub': 'public', 'restricted': 'restricted', 'internal': 'internal'})
        q1, q2, q3, q4 = res['query_results']
        got = [(q['details']['filter'], sorted(r['access_scope'] for r in q['details']['rows'])) for q in (q1, q2, q3, q4)]
        self.assertEqual(got, [('internal', ['internal']), ('restricted', ['restricted']), ('public', ['public']), ('restricted', ['restricted'])])
        self.assertEqual({q['kind'] for q in (q1, q2, q3, q4)}, {'access'})

    def test_demo_structural_matches_clean(self):
        res = _STATE['res']
        qs = {q['query_id']: q for q in res['query_results']}
        self.assertEqual(len(qs['Q1']['matches']), 2)
        self.assertEqual(qs['Q2']['matches'][0]['title'], 'Photovoltaic film annealing notes')
        self.assertEqual(qs['Q3']['details']['filter'], 'restricted')
        for qid in ('Q1', 'Q2', 'Q3', 'Q4'):
            for m in qs[qid].get('matches', []):
                self.assertFalse(any(e.get('field') == 'content' for e in m.get('evidence', [])), qid)

    def test_extensionless_file_front_matter_title(self):
        case = minimal_case([
            {'id': 'F01', 'path': 'docs/README', 'content': '---\nTitle: Repo Guide\nProject: PRJ-2024\n---\nbody text\n'},
        ], metadata=[{'file': 'F01', 'project': 'PRJ-2024', 'year': 2024, 'doc_type': 'document'}])
        p, out, res = self.run_case(case)
        self.assertEqual(p.returncode, 0, p.stderr)
        e = res['metadata_catalog']['entries'][0]
        self.assertEqual(e['title'], 'Repo Guide')
        self.assertEqual(e['provenance']['title']['source'], 'front_matter')
        self.assertEqual(res['status'], 'complete')

class TestV5(Base):
    def test_intent_v5_inventory_and_explicit_kinds(self):
        import queries as qm
        infer = qm._infer_kind
        cases = [
            ('哪些文件内容相同？', 'duplicates'),
            ('哪些文件内容完全一致？', 'duplicates'),
            ('哪些文件名相同但内容不同？', 'conflicts'),
            ('哪些文件哈希不匹配？', 'conflicts'),
            ('哪些文件没有读取权限？', 'skipped'),
            ('哪些文件不是公开的？', 'access'),
            ('哪个文件是终稿？', 'versions'),
            ('Which file replaced the draft?', 'versions'),
            ('有哪些文件？', 'inventory'),
            ('列出所有文件', 'inventory'),
            ('文件清单是什么？', 'inventory'),
            ('list all files', 'inventory'),
            ('哪些文件提到关键词 version？', 'search'),
            ('检索无权限的文件', 'search'),
        ]
        for text, want in cases:
            self.assertEqual(infer({'text': text, 'kind': None}), want, text)
        for kind, want in [('integrity', 'archive'), ('expired', 'retention'), ('expiry', 'retention'),
                           ('collision', 'conflicts'), ('name_clash', 'conflicts'), ('hash_mismatch', 'conflicts'),
                           ('revision', 'versions')]:
            self.assertEqual(infer({'text': 'x', 'kind': kind}), want, kind)

    def test_inventory_duplicates_and_dict_queries(self):
        case = minimal_case([
            {'id': 'F01', 'path': 'docs/a.md', 'content': 'same\n'},
            {'id': 'F02', 'path': 'docs/b.md', 'content': 'same\n'},
        ], metadata=[{'file': f, 'project': 'PRJ-2024', 'year': 2024, 'doc_type': 'document'} for f in ('F01', 'F02')],
           queries={'Q1': '有哪些文件？', 'Q2': {'question': '哪些文件内容相同？'}, 'Q3': {'question': 'checks', 'type': 'integrity'}})
        p, out, res = self.run_case(case)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(res['status'], 'complete')
        qs = res['query_results']
        self.assertEqual([q['query_id'] for q in qs], ['Q1', 'Q2', 'Q3'])
        self.assertEqual([q['kind'] for q in qs], ['inventory', 'duplicates', 'archive'])
        det = qs[0]['details']
        self.assertEqual((det['total'], det['stored']), (2, 1))
        self.assertEqual(sorted(r['file_id'] for r in det['rows']), ['F01', 'F02'])
        self.assertEqual(qs[1]['status'], 'answered')
        self.assertEqual(qs[1]['details']['total_groups'], 1)
        self.assertEqual(qs[1]['details']['groups'][0]['alias_files'], ['F02'])

    def test_notes_final_draft_revised_arrow_and_cjk_version(self):
        t = versioning.parse_version_tokens('实验记录 第二版')
        self.assertEqual((t['base_key'], t['version_num'], t['version_signal']), ('实验记录', 2.0, True))
        t = versioning.parse_version_tokens('数据_版本三')
        self.assertEqual((t['base_key'], t['version_num']), ('数据', 3.0))
        needles = versioning.build_needles([{'file_id': 'F1', 'path': 'x.md', 'id_hint': None},
                                            {'file_id': 'F2', 'path': 'y.txt', 'id_hint': None}])
        def rel_of(text):
            edges, _ = versioning.parse_text_note(text, needles, 'note')
            return [(e['type'], e['newer'], e['older']) for e in edges]
        self.assertEqual(rel_of('x.md is a revised version of y.txt'), [('supersedes', 'F1', 'F2')])
        self.assertEqual(rel_of('y.txt 的终稿是 x.md'), [('supersedes', 'F1', 'F2')])
        self.assertEqual(rel_of('x.md 是 y.txt 的别名'), [('alias', 'F1', 'F2')])
        files = [
            {'id': 'F01', 'path': 'a.md', 'content': 'alpha v1\n'},
            {'id': 'F02', 'path': 'z.md', 'content': 'alpha v1\nimproved\n'},
            {'id': 'F03', 'path': 'b.md', 'content': 'beta draft\n'},
            {'id': 'F04', 'path': 'c.md', 'content': 'beta draft\nmore\n'},
            {'id': 'F05', 'path': 'p1.md', 'content': 'p1 line\n'},
            {'id': 'F06', 'path': 'p2.md', 'content': 'p1 line\np2 line\n'},
            {'id': 'F07', 'path': 'p3.md', 'content': 'p1 line\np2 line\np3 line\n'},
        ]
        case = minimal_case(files,
            metadata=[{'file': f['id'], 'project': 'PRJ-2024', 'year': 2024, 'doc_type': 'document'} for f in files],
            notes=['z.md 是 a.md 的终稿', 'b.md 是 c.md 的草稿', 'p1.md -> p2.md -> p3.md'],
            queries=['哪些文件是终稿？'])
        p, out, res = self.run_case(case)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(res['status'], 'complete')
        self.assertEqual(res['summary']['warnings'], 0)
        chains = {d['members'][0]: [c['primary_file'] for c in d['chain']] for d in res['versions']}
        self.assertEqual(chains, {'F01': ['F01', 'F02'], 'F03': ['F03', 'F04'], 'F05': ['F05', 'F06', 'F07']})
        ev = {c['primary_file']: c['evidence'] for d in res['versions'] for c in d['chain'] if c.get('evidence')}
        self.assertTrue(any(e['source'].startswith('note') and '终稿' in e['evidence'] for e in ev['F02']))
        self.assertTrue(any(e['source'].startswith('note') and '草稿' in e['evidence'] for e in ev['F04']))
        self.assertTrue(any(e['source'].startswith('note') and '->' in e['evidence'] for e in ev['F07']))
        q = res['query_results'][0]
        self.assertEqual((q['kind'], q['status']), ('versions', 'answered'))
        for name in ('z.md', 'c.md', 'p3.md'):
            self.assertIn(name, q['answer'])

    def test_organize_v5_field_aliases_policy_and_quotes(self):
        self.assertEqual(organize.render_template('{type}/{project}/{year}/{name}',
            {'doc_type': 'data', 'project': 'PRJ-1', 'year': 2025, 'filename': 'a.csv'}), 'data/PRJ-1/2025/a.csv')
        self.assertEqual(organize.split_list('["Ann Lee", "Bob Chen"]'), ['Ann Lee', 'Bob Chen'])
        self.assertEqual(organize.parse_front_matter('---\nTitle: "My Report"\n---\n'), [('Title', 'My Report', 'front_matter')])
        self.assertEqual(organize.norm_access('not public'), 'restricted')
        self.assertEqual(organize.norm_retention('7'), 'standard')
        case = minimal_case([
            {'id': 'F01', 'path': 'data/exp.csv', 'content': 'a,b\n1,2\n'},
            {'id': 'F02', 'path': 'docs/note.md', 'content': '---\nTitle: "Quarterly Report"\nAuthors: ["Ann Lee", "Bob Chen"]\n---\nbody\n'},
        ], metadata=[{'文件': 'F01', '项目编号': 'PRJ-2024', '年份': 2024, '文件类型': '数据', '密级': '不公开', '保留期': '7 年'},
                     {'文件': 'F02', '项目编号': 'PRJ-2024', '年份': 2024, '文件类型': '文档'}],
           rules={'directory_template': '{type}/{project}/{year}/{name}', 'retention_policy': {'data': '10y', 'default': 3},
                  'access_default': '不公开'})
        p, out, res = self.run_case(case)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(res['status'], 'complete')
        ent = {e['file_id']: e for e in res['metadata_catalog']['entries']}
        f1, f2 = ent['F01']['fields'], ent['F02']['fields']
        self.assertEqual((f1['project'], f1['year'], f1['doc_type'], f1['access'], f1['retention_class']),
                         ('PRJ-2024', 2024, 'data', 'restricted', 'standard'))
        self.assertEqual(ent['F01']['provenance']['access']['field_key'], '密级')
        self.assertEqual((f2['title'], f2['authors'], f2['access']), ('Quarterly Report', ['Ann Lee', 'Bob Chen'], 'restricted'))
        self.assertEqual(ent['F02']['provenance']['access']['source'], 'default_policy')
        self.assertEqual(ent['F02']['provenance']['title']['source'], 'front_matter')
        rows = {r['title']: r for r in res['retention']}
        self.assertEqual((rows['exp']['retention_class'], rows['exp']['retention_years'], rows['exp']['access_scope']),
                         ('standard', 5, 'restricted'))
        self.assertEqual((rows['Quarterly Report']['retention_class'], rows['Quarterly Report']['retention_years']),
                         ('short', 3))
        paths = {f['file_id']: f['path'] for f in res['directory_tree']['files']}
        self.assertEqual(paths, {'F01': 'data/PRJ-2024/2024/exp.csv', 'F02': 'document/PRJ-2024/2024/note.md'})

    def test_adapt_v5_dict_ops_mapping_and_state_shapes(self):
        self.assertEqual(adapt.collect_operations({'operations': {'repair_index': {'target': 'i.json'}, 'verify_checksums': True}}),
                         [{'op': 'repair_index', 'args': {'target': 'i.json'}}, {'op': 'verify_checksums', 'args': {}}])
        self.assertEqual(adapt.collect_operations({'operations': ['repair_index']}), [{'op': 'repair_index', 'args': {}}])
        self.assertEqual(adapt.collect_operations({'operations': [{'action': 'repair_index', 'x': 1}]}),
                         [{'op': 'repair_index', 'args': {'x': 1}}])
        st = adapt.collect_state({'prior_state': ['F01 complete', 'F02: pending', 'bare_id', 'see admin notes']})
        self.assertEqual([(e['ref'], e['status']) for e in st], [('F01', 'complete'), ('F02', 'pending'), ('bare_id', 'complete')])
        st = adapt.collect_state({'prior_state': {'completed': [{'file': 'a.md'}], 'pending': [{'path': 'b.md'}]}})
        self.assertEqual([(e['ref'], e['status']) for e in st], [('a.md', 'completed'), ('b.md', 'pending')])
        st = adapt.collect_state({'prior_state': {'a.md': 'partially_uploaded', 'b.md': '已修复'}})
        self.assertEqual([(e['ref'], e['status']) for e in st], [('a.md', 'partially_uploaded'), ('b.md', '已修复')])
        case = minimal_case([
            {'id': 'F01', 'path': 'docs/a.md', 'content': 'alpha\n'},
            {'id': 'F02', 'path': 'docs/b.md', 'content': 'beta\n'},
        ], metadata=[{'file': f, 'project': 'PRJ-2024', 'year': 2024, 'doc_type': 'document'} for f in ('F01', 'F02')],
           prior_state={'completed': [{'file': 'F01'}], 'pending': ['F02']},
           operations=['入库', '修复索引', '校验归档', '恢复', '去重', '版本', '检索', '查询', '未知操作'])
        p, out, res = self.run_case(case)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(res['status'], 'complete')
        self.assertEqual(res['summary']['warnings'], 0)
        statuses = {o['op']: o['status'] for o in res['operations']}
        self.assertEqual(statuses.pop('未知操作'), 'unsupported')
        self.assertTrue(all(v == 'ok' for v in statuses.values()), statuses)
        idx = [o for o in res['operations'] if o['op'] == '修复索引'][0]
        self.assertIn('built search index', idx['detail'])
        acts = {a['file_id']: a['action'] for a in res['recovery']}
        self.assertEqual(acts, {'F01': 'confirmed_existing', 'F02': 'recovered_incomplete'})


if __name__ == '__main__':
    unittest.main(verbosity=2)
