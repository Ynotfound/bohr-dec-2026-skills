"""Unit and integration tests for the library-classify skill (stdlib unittest)."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1] / 'skills' / 'library-classify'
CLI = SKILL_DIR / 'scripts' / 'library_classify.py'


def run_cli(*args):
    cmd = [sys.executable, '-B', str(CLI)] + [str(a) for a in args]
    return subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace', cwd=str(SKILL_DIR))


def write_case(root, case, files=None):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    for rel, content in (files or {}).items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, str):
            content = content.encode('utf-8')
        p.write_bytes(content)
    cp = root / 'case.json'
    cp.write_text(json.dumps(case, ensure_ascii=False, indent=1), encoding='utf-8')
    return cp


def apply_ok(test, case_path, outdir, *extra):
    cp = run_cli('apply', case_path, outdir, *extra)
    test.assertEqual(cp.returncode, 0, cp.stderr + cp.stdout)
    return json.loads((Path(outdir) / 'result.json').read_text('utf-8'))


def by_path(result):
    return {p['original_path']: p for p in result['library']}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class LibraryClassifyTests(unittest.TestCase):
    def test_01_demo_end_to_end_and_baseline(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / 'demo'
            cp = run_cli('demo', out)
            self.assertEqual(cp.returncode, 0, cp.stderr + cp.stdout)
            rep = json.loads((out / 'demo-report.json').read_text('utf-8'))
            self.assertTrue(rep['synthetic'])
            self.assertTrue(rep['verification']['ok'])
            self.assertEqual(rep['verification']['summary']['failed_checks'], 0)
            self.assertGreaterEqual(rep['verification']['summary']['checks'], 15)
            comp = rep['comparison_vs_naive_baseline']
            self.assertEqual(comp['ours']['kind_correct'], comp['ours']['kind_total'])
            self.assertEqual(comp['ours']['topic_correct'], comp['ours']['topic_total'])
            self.assertEqual(comp['ours']['meta_correct'], comp['ours']['meta_total'])
            self.assertEqual(comp['ours']['status_correct'], comp['ours']['status_total'])
            self.assertEqual(comp['ours']['collisions_lost'], 0)
            self.assertGreater(comp['ours']['kind_correct'], comp['baseline']['kind_correct'])
            self.assertGreater(comp['ours']['topic_correct'], comp['baseline']['topic_correct'])
            self.assertGreater(comp['ours']['meta_correct'], comp['baseline']['meta_correct'])
            self.assertEqual(rep['summary']['input_files'], 16)
            self.assertEqual(rep['summary']['duplicates'], 1)
            self.assertEqual(rep['summary']['versions_archived'], 2)
            self.assertEqual(rep['summary']['conflict_retained'], 2)
            self.assertEqual(rep['summary']['related_material'], 1)
            self.assertEqual(rep['summary']['skipped'], 1)
            res = json.loads((out / 'result.json').read_text('utf-8'))
            self.assertEqual(res['case_id'], 'SYNTH-LIB-001')
            self.assertEqual(res['status'], 'partial')
            self.assertTrue((out / 'library').is_dir())
            self.assertTrue((out / 'operations.jsonl').is_file())
            self.assertTrue((out / 'rollback.json').is_file())

    def test_02_bad_inputs_give_readable_errors(self):
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / 'bad.json'
            bad.write_text('{not json', encoding='utf-8')
            cp = run_cli('inspect', bad)
            self.assertEqual(cp.returncode, 2)
            self.assertIn('error:', cp.stderr)
            self.assertNotIn('Traceback', cp.stderr)
            cp = run_cli('inspect', Path(td) / 'missing.json')
            self.assertEqual(cp.returncode, 2)
            self.assertIn('error:', cp.stderr)
            lst = Path(td) / 'list.json'
            lst.write_text('[1, 2]', encoding='utf-8')
            cp = run_cli('plan', lst)
            self.assertEqual(cp.returncode, 2)
            self.assertIn('JSON object', cp.stderr)
            cdir = Path(td) / 'rules-case'
            case_path = write_case(cdir, {'case_id': 'E1', 'files': [], 'rules': {'max_tags': 'many'}})
            cp_run = run_cli('inspect', case_path)
            self.assertEqual(cp_run.returncode, 2)
            self.assertIn('max_tags', cp_run.stderr)
            self.assertNotIn('Traceback', cp_run.stderr)

    def test_03_metadata_parsers_kv_zh_bibtex_ris_jats_filename(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / 'meta'
            files = {
                'kv.txt': 'Title: Graphene Electrodes for Catalysis\nAuthors: Alice Smith; Bob Lee\nYear: 2021\nJournal: Journal of Catalysis\nDOI: 10.1000/ABC.123\nKeywords: catalysis; graphene\nAbstract: Graphene electrodes enable catalysis.\n',
                'zh.txt': '标题：二维材料稳定性研究\n作者：王明；李华\n年份：2022\n期刊：材料学报\n关键词：二维材料；稳定性\n摘要：研究二维材料的稳定性。\n',
                'ref.bib': '@article{smith2020,\n  title = {Colloidal Quantum Dots for Solar Cells},\n  author = {Muller, Anna and Chen, Wei},\n  year = {2020},\n  journal = {Nano Energy},\n  doi = {10.1000/NE.2020.7},\n  keywords = {quantum dots, solar cells}\n}\n',
                'cite.ris': 'TY  - CONF\nTI  - Neuromorphic Computing Workshop Paper\nAU  - Park, Jihoon\nPY  - 2019\nT2  - NeurIPS\nDO  - 10.1000/CONF.2019.1\nKW  - neuromorphic\nER  - \n',
                'meta.xml': '<article><front><journal-meta><journal-title>Journal of Biophysics</journal-title></journal-meta><article-meta><title-group><article-title>Protein Folding Kinetics</article-title></title-group><contrib-group><contrib contrib-type="author"><name><surname>Zhang</surname><given-names>Wei</given-names></name></contrib></contrib-group><pub-date><year>2018</year></pub-date><article-id pub-id-type="doi">10.1000/BP.2018.2</article-id><kwd-group><kwd>protein folding</kwd></kwd-group></article-meta></front></article>',
                'Smith-2021-filename-only.txt': 'No structured metadata here.',
            }
            cp = write_case(root, {'case_id': 'META-1', 'files': sorted(files)}, files)
            res = apply_ok(self, cp, Path(td) / 'out')
            items = by_path(res)
            kv = items['kv.txt']['metadata']
            self.assertEqual(kv['title'], 'Graphene Electrodes for Catalysis')
            self.assertEqual(kv['authors'], ['Alice Smith', 'Bob Lee'])
            self.assertEqual(kv['year'], 2021)
            self.assertEqual(kv['journal'], 'Journal of Catalysis')
            self.assertEqual(kv['doi'], '10.1000/abc.123')
            self.assertIn('catalysis', kv['keywords'])
            self.assertEqual(items['kv.txt']['kind'], 'article')
            self.assertEqual(items['kv.txt']['metadata_sources']['title'], 'text')
            self.assertIn('Title:', items['kv.txt']['metadata_evidence']['title'])
            zh = items['zh.txt']['metadata']
            self.assertEqual(zh['title'], '二维材料稳定性研究')
            self.assertEqual(zh['authors'], ['王明', '李华'])
            self.assertEqual(zh['year'], 2022)
            self.assertEqual(zh['journal'], '材料学报')
            bib = items['ref.bib']['metadata']
            self.assertEqual(bib['title'], 'Colloidal Quantum Dots for Solar Cells')
            self.assertEqual(bib['authors'], ['Muller, Anna', 'Chen, Wei'])
            self.assertEqual(bib['doi'], '10.1000/ne.2020.7')
            self.assertEqual(items['ref.bib']['kind'], 'article')
            ris = items['cite.ris']
            self.assertEqual(ris['metadata']['title'], 'Neuromorphic Computing Workshop Paper')
            self.assertEqual(ris['metadata']['authors'], ['Park, Jihoon'])
            self.assertEqual(ris['metadata']['year'], 2019)
            self.assertEqual(ris['kind'], 'conference')
            jats = items['meta.xml']
            self.assertEqual(jats['metadata']['title'], 'Protein Folding Kinetics')
            self.assertEqual(jats['metadata']['authors'], ['Wei Zhang'])
            self.assertEqual(jats['metadata']['doi'], '10.1000/bp.2018.2')
            fn = items['Smith-2021-filename-only.txt']
            self.assertEqual(fn['metadata']['year'], 2021)
            self.assertEqual(fn['metadata_sources']['year'], 'filename')
            self.assertIn('smith', str(fn['metadata'].get('authors', [])).lower())
            vp = run_cli('verify', cp, Path(td) / 'out')
            self.assertEqual(vp.returncode, 0, vp.stderr + vp.stdout)

    def test_04_thesis_regex_does_not_match_synthesis(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / 'kinds'
            files = {
                'syn.txt': 'Title: Catalytic synthesis of graphene electrodes\nAuthors: Alice Smith\nYear: 2021\nJournal: Journal of Catalysis\nDOI: 10.1000/syn.1\n',
                'phd.txt': 'Title: Adaptive Numerical Methods for Quantum Dots\nAuthors: Wei Chen\nYear: 2019\nType: Doctoral thesis\n',
                'photo.txt': 'Title: Methods for Photosynthesis Imaging\nAuthors: Li Hua\nYear: 2018\n',
                'cn.txt': '标题：钙钛矿薄膜制备研究\n作者：王明\n年份：2022\n类型：学位论文\n',
            }
            cp = write_case(root, {'case_id': 'KIND-REG', 'files': sorted(files)}, files)
            res = apply_ok(self, cp, Path(td) / 'out')
            items = by_path(res)
            self.assertEqual(items['syn.txt']['kind'], 'article')
            self.assertNotEqual(items['photo.txt']['kind'], 'thesis')
            self.assertEqual(items['phd.txt']['kind'], 'thesis')
            self.assertEqual(items['cn.txt']['kind'], 'thesis')

    def test_05_kind_detection_signals(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / 'signals'
            files = {
                'supp.txt': 'Title: Supplementary Information for Catalytic Graphene\nAuthors: A Smith\nYear: 2021\nDOI: 10.1000/main.1\n',
                'erratum.txt': 'Title: Erratum: Size Effects in Nanoparticle Catalysis\nAuthors: A Smith\nYear: 2021\n',
                'conf.txt': 'Title: Deep Models for Protein Folding\nAuthors: Wei Zhang\nYear: 2020\nVenue: NeurIPS\n',
                'pre.txt': 'Title: Preprint on Graphene Electrodes\nAuthors: A Smith\nYear: 2021\narXiv: 2107.12345v2\n',
                'data.csv': 'x,y\n1,2\n',
                'readme.txt': 'plain readme without any metadata keywords\n',
            }
            cp = write_case(root, {'case_id': 'KIND-SIG', 'files': sorted(files)}, files)
            res = apply_ok(self, cp, Path(td) / 'out')
            items = by_path(res)
            self.assertEqual(items['supp.txt']['kind'], 'supplement')
            self.assertEqual(items['erratum.txt']['kind'], 'erratum')
            self.assertEqual(items['conf.txt']['kind'], 'conference')
            self.assertEqual(items['pre.txt']['kind'], 'preprint')
            self.assertEqual(items['pre.txt']['metadata']['arxiv_id'], '2107.12345v2')
            self.assertEqual(items['data.csv']['kind'], 'dataset')
            self.assertEqual(items['readme.txt']['kind'], 'misc')
            self.assertEqual(res['status'], 'ok')

    def test_06_topics_tie_priority_tags_synonyms_cap(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / 'topics'
            rules = {
                'dir_template': '{topic}/{kind}/{year}',
                'name_template': '{first_author}-{year}-{short_title}',
                'topics': {'catalysis': ['catalysis', 'catalyst'], 'materials': ['graphene', 'perovskite'], 'energy': ['solar cell', 'battery']},
                'topic_priority': ['catalysis', 'materials', 'energy'],
                'tag_synonyms': {'catalysts': 'catalysis', 'graphene materials': 'graphene', 'solar cells': 'solar cell'},
                'max_tags': 6,
                'truncate_title_words': 4,
                'unknown_topic': 'general',
            }
            files = {
                'tie.txt': 'Title: Graphene Catalysis for Solar Cells\nAuthors: Alice Smith\nYear: 2021\nKeywords: Catalysts; Graphene Materials; Solar Cells; Extra Keyword\nAbstract: catalysis graphene solar cell\n',
                'none.txt': 'Title: General Observations\nAuthors: Bob Lee\nYear: 2020\n',
            }
            cp = write_case(root, {'case_id': 'TOPIC-1', 'files': sorted(files), 'rules': rules}, files)
            res = apply_ok(self, cp, Path(td) / 'out')
            items = by_path(res)
            tie = items['tie.txt']
            self.assertEqual(tie['primary_topic'], 'catalysis')
            self.assertEqual(tie['topics'][:3], ['catalysis', 'materials', 'energy'])
            self.assertLessEqual(len(tie['tags']), 6)
            self.assertIn('graphene', tie['tags'])
            self.assertIn('solar cell', tie['tags'])
            self.assertNotIn('catalysts', tie['tags'])
            self.assertNotIn('graphene materials', tie['tags'])
            self.assertTrue(tie['final_path'].startswith('catalysis/article/2021/'))
            self.assertEqual(items['none.txt']['primary_topic'], 'general')
            self.assertEqual(items['none.txt']['topics'], [])
            self.assertEqual(items['none.txt']['kind'], 'article')
            self.assertEqual(items['none.txt']['tags'], ['article'])
            self.assertEqual(items['none.txt']['directory'], 'general/article/2020')
            self.assertIn(tie['id'], res['tags']['graphene'])

    def test_07_naming_fallback_cjk_safe_and_truncation(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / 'names'
            rules = {
                'dir_template': '{topic}/{kind}/{year}',
                'name_template': '{first_author}-{year}-{short_title}',
                'max_name_length': 24,
                'truncate_title_words': 3,
                'topics': {},
                'unknown_topic': 'general',
            }
            files = {'zh/raw.txt': 'ignored body text', 'long.txt': 'no metadata', 'plain.txt': 'hello without metadata', 'huge.txt': 'body', 'bad.txt': 'body'}
            entries = [
                {'path': 'zh/raw.txt', 'metadata': {'标题': '钙钛矿太阳能电池的稳定性研究', '作者': '王明；李华', '年份': 2022, '类型': '期刊论文'}},
                {'path': 'long.txt', 'metadata': {'title': 'A Very Long Title About Many Different Things In Catalytic Materials Science', 'authors': ['Maria Garcia'], 'year': 2023}},
                {'path': 'plain.txt'},
                {'path': 'huge.txt', 'metadata': {'title': 'supercalifragilisticexpialidociousmaterialsscience', 'authors': ['Maria Garcia'], 'year': 2023}},
                {'path': 'bad.txt', 'metadata': {'title': 'Bad <Name> "Quoted" | Title?', 'authors': ['Dr. Jane Doe'], 'year': 2024}},
            ]
            cp = write_case(root, {'case_id': 'NAME-1', 'files': entries, 'rules': rules}, files)
            res = apply_ok(self, cp, Path(td) / 'out')
            items = by_path(res)
            zh = items['zh/raw.txt']
            self.assertEqual(zh['metadata']['authors'], ['王明', '李华'])
            self.assertTrue(zh['final_path'].startswith('general/article/2022/王明-2022-'))
            self.assertTrue(zh['final_path'].endswith('.txt'))
            long_item = items['long.txt']
            self.assertEqual(long_item['filename'], 'garcia-2023-a-very-long.txt')
            self.assertIn('title_shortened_to_words:3', long_item['name_notes'])
            plain = items['plain.txt']
            self.assertEqual(plain['filename'], 'anon-nd-untitled.txt')
            self.assertIn('missing_authors->anon', plain['name_notes'])
            self.assertIn('missing_year->nd', plain['name_notes'])
            self.assertIn('missing_title->untitled', plain['name_notes'])
            self.assertEqual(plain['directory'], 'general/misc/unknown')
            huge = items['huge.txt']
            stem = huge['filename'].rsplit('.', 1)[0]
            self.assertLessEqual(len(stem), 24)
            self.assertTrue(huge['filename'].endswith('.txt'))
            bad = items['bad.txt']
            for ch in '<>"|?*':
                self.assertNotIn(ch, bad['filename'])
            self.assertTrue(bad['filename'].startswith('doe-2024-bad-name'))
            self.assertLessEqual(len(bad['filename'].rsplit('.', 1)[0]), 24)
            for p in res['library']:
                for part in (p['final_path'] or '').split('/'):
                    self.assertNotIn('..', part)
                    self.assertTrue(part)

    def test_08_collisions_get_suffixes_without_overwrite(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / 'collide'
            rules = {'truncate_title_words': 2, 'max_tags': 8}
            files = {'inbox/a.txt': 'alpha', 'inbox/b.txt': 'beta', 'inbox/c.txt': 'gamma'}
            entries = [
                {'path': 'inbox/a.txt', 'metadata': {'title': 'Same Study of Catalysis', 'authors': ['Alice Smith'], 'year': 2021}},
                {'path': 'inbox/b.txt', 'metadata': {'title': 'Same Study on Graphene', 'authors': ['Alice Smith'], 'year': 2021}},
                {'path': 'inbox/c.txt', 'metadata': {'title': 'Same Study for Energy', 'authors': ['Alice Smith'], 'year': 2021}},
            ]
            cp = write_case(root, {'case_id': 'COLL-1', 'files': entries, 'rules': rules}, files)
            out = Path(td) / 'out'
            res = apply_ok(self, cp, out)
            items = by_path(res)
            names = [items[k]['final_path'] for k in sorted(items)]
            self.assertEqual(names, ['article/2021/smith-2021-same-study.txt', 'article/2021/smith-2021-same-study-2.txt', 'article/2021/smith-2021-same-study-3.txt'])
            self.assertIn('collision_resolved:-2', items['inbox/b.txt']['name_notes'])
            self.assertIn('collision_resolved:-3', items['inbox/c.txt']['name_notes'])
            for k in items:
                self.assertTrue(items[k]['canonical'])
                self.assertEqual(sha(out / 'library' / items[k]['final_path']), sha(root / k))
            self.assertEqual(res['status'], 'ok')
            self.assertEqual(len({sha(out / 'library' / n) for n in names}), 3)
            vp = run_cli('verify', cp, out)
            self.assertEqual(vp.returncode, 0, vp.stderr + vp.stdout)

    def test_09_exact_duplicate_archived_and_original_kept(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / 'dups'
            text = 'Title: Graphene Catalyst Stability\nAuthors: Alice Smith\nYear: 2021\nJournal: Journal of Catalysis\nDOI: 10.1000/dup.1\n'
            files = {'paper/Smith-2021-graphene-catalyst.txt': text, 'paper/Smith-2021-graphene-catalyst (1).txt': text}
            cp = write_case(root, {'case_id': 'DUP-1', 'files': sorted(files)}, files)
            out = Path(td) / 'out'
            res = apply_ok(self, cp, out)
            items = by_path(res)
            orig = items['paper/Smith-2021-graphene-catalyst.txt']
            copy = items['paper/Smith-2021-graphene-catalyst (1).txt']
            self.assertEqual(orig['status'], 'canonical')
            self.assertTrue(orig['canonical'])
            self.assertEqual(copy['status'], 'duplicate')
            self.assertEqual(copy['duplicate_of'], orig['id'])
            self.assertFalse(copy['canonical'])
            self.assertTrue(copy['archive_path'].startswith('_archive/duplicates/paper/'))
            self.assertTrue((out / 'library' / copy['archive_path']).is_file())
            self.assertEqual(sha(out / 'library' / copy['archive_path']), sha(root / 'paper/Smith-2021-graphene-catalyst (1).txt'))
            self.assertEqual(sha(root / 'paper/Smith-2021-graphene-catalyst (1).txt'), sha(root / 'paper/Smith-2021-graphene-catalyst.txt'))
            self.assertEqual(len(res['versions']), 1)
            grp = res['versions'][0]
            self.assertEqual(grp['canonical_id'], orig['id'])
            self.assertEqual(grp['archived'], [copy['id']])
            self.assertIn('sha256:' + orig['sha256'][:12], grp['basis'])
            ops = {o['id']: o for o in res['operations']}
            self.assertEqual(ops[copy['id']]['action'], 'archive')
            self.assertEqual(ops[orig['id']]['action'], 'place')
            self.assertTrue(all(o['reversible'] for o in res['operations']))
            vp = run_cli('verify', cp, out)
            self.assertEqual(vp.returncode, 0, vp.stderr + vp.stdout)

    def test_10_preprint_old_version_supplement_group(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / 'versions'
            entries = [
                {'path': 'downloads/2107.12345v1.pdf', 'render': 'pdf', 'text': 'Title: Catalytic Graphene Electrodes\nAuthors: Alice Smith\nYear: 2021\nJournal: arXiv\nDOI: 10.1000/jsc.2021.1\narXiv: 2107.12345v1\n'},
                {'path': 'published/smith-2021.txt', 'text': 'Title: Catalytic Graphene Electrodes for Artificial Photosynthesis\nAuthors: Alice Smith\nYear: 2021\nJournal: Journal of Synthetic Catalysis\nDOI: 10.1000/jsc.2021.1\n'},
                {'path': 'inbox/old-version.txt', 'text': 'Title: Catalytic Graphene Electrodes for Artificial Photosynthesis\nAuthors: Alice Smith\nYear: 2019\nJournal: Journal of Synthetic Catalysis\nDOI: 10.1000/jsc.2021.1\n'},
                {'path': 'supp/SI.txt', 'text': 'Title: Supplementary Information for Catalytic Graphene Electrodes\nAuthors: Alice Smith\nYear: 2021\nRelated DOI: 10.1000/jsc.2021.1\n'},
            ]
            cp = write_case(root, {'case_id': 'VER-1', 'files': entries})
            out = Path(td) / 'out'
            res = apply_ok(self, cp, out)
            items = by_path(res)
            pub = items['published/smith-2021.txt']
            pre = items['downloads/2107.12345v1.pdf']
            old = items['inbox/old-version.txt']
            sup = items['supp/SI.txt']
            self.assertEqual(pre['kind'], 'preprint')
            self.assertEqual(pre['metadata']['doi'], '10.1000/jsc.2021.1')
            self.assertEqual(pre['metadata']['arxiv_id'], '2107.12345v1')
            self.assertEqual(pub['kind'], 'article')
            self.assertEqual(old['kind'], 'article')
            self.assertEqual(sup['kind'], 'supplement')
            self.assertEqual(pub['status'], 'canonical')
            self.assertTrue(pub['canonical'])
            self.assertEqual(pre['status'], 'archived_version')
            self.assertEqual(pre['related_to'], pub['id'])
            self.assertTrue(pre['archive_path'].startswith('_archive/versions/downloads/'))
            self.assertEqual(old['status'], 'archived_version')
            self.assertEqual(old['related_to'], pub['id'])
            self.assertTrue(old['archive_path'].startswith('_archive/versions/inbox/'))
            self.assertEqual(sup['status'], 'related_material')
            self.assertEqual(sup['related_to'], pub['id'])
            self.assertTrue(sup['final_path'].startswith('supplement/2021/'))
            self.assertEqual(len(res['versions']), 1)
            grp = res['versions'][0]
            self.assertEqual(grp['canonical_id'], pub['id'])
            self.assertFalse(grp['conflict'])
            self.assertEqual(sorted(grp['kept']), sorted([pub['id'], sup['id']]))
            self.assertEqual(sorted(grp['archived']), sorted([pre['id'], old['id']]))
            self.assertIn('doi:10.1000/jsc.2021.1', grp['basis'])
            for rel in (pre['archive_path'], old['archive_path']):
                self.assertTrue((out / 'library' / rel).is_file())
            vp = run_cli('verify', cp, out)
            self.assertEqual(vp.returncode, 0, vp.stderr + vp.stdout)

    def test_11_version_conflict_retains_both(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / 'conflict'
            base = 'Title: Size Effects in Nanoparticle Catalysis\nAuthors: Jihoon Park\nYear: 2021\nJournal: Journal of Catalysis\nDOI: 10.1000/conf.2021.9\n'
            files = {'v1/Park-2021-size-effects.txt': base + 'Content variant A\n', 'v2/Park-2021-size-effects.txt': base + 'Content variant B with extra data\n'}
            cp = write_case(root, {'case_id': 'CONF-1', 'files': sorted(files)}, files)
            out = Path(td) / 'out'
            res = apply_ok(self, cp, out)
            items = by_path(res)
            a = items['v1/Park-2021-size-effects.txt']
            b = items['v2/Park-2021-size-effects.txt']
            self.assertEqual(a['status'], 'conflict_retained')
            self.assertEqual(b['status'], 'conflict_retained')
            self.assertFalse(a['canonical'])
            self.assertFalse(b['canonical'])
            self.assertNotEqual(a['final_path'], b['final_path'])
            self.assertTrue((out / 'library' / a['final_path']).is_file())
            self.assertTrue((out / 'library' / b['final_path']).is_file())
            self.assertEqual(res['summary']['conflicts'], 1)
            self.assertEqual(res['summary']['conflict_retained'], 2)
            self.assertEqual(len(res['conflicts']), 1)
            self.assertEqual(res['conflicts'][0]['kind'], 'version_conflict')
            self.assertEqual(sorted(res['conflicts'][0]['members']), sorted([a['id'], b['id']]))
            self.assertEqual(res['status'], 'partial')
            issues = {(u['id'], u['issue']) for u in res['uncertainty']}
            self.assertIn((a['id'], 'version_conflict_both_retained'), issues)
            self.assertIn((b['id'], 'version_conflict_both_retained'), issues)
            grp = res['versions'][0]
            self.assertTrue(grp['conflict'])
            self.assertIsNone(grp['canonical_id'])
            vp = run_cli('verify', cp, out)
            self.assertEqual(vp.returncode, 0, vp.stderr + vp.stdout)

    def test_12_pdf_modes_and_docx_extraction(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / 'pdfdocx'
            entries = [
                {'path': 'broken.pdf', 'render': 'pdf_corrupt', 'text': 'Title: Corrupt Sample\n'},
                {'path': 'enc.pdf', 'render': 'pdf_encrypted', 'text': 'Title: Encrypted Sample\n'},
                {'path': 'paper.docx', 'render': 'docx', 'text': 'Title: Graphene Catalyst Performance\nAuthors: Alice Smith\nYear: 2021\nJournal: Journal of Catalysis\nDOI: 10.1000/docx.1\n'},
                {'path': 'scan.pdf', 'render': 'pdf_no_text', 'text': 'Title: Invisible Text\n'},
            ]
            cp = write_case(root, {'case_id': 'PDF-1', 'files': sorted(entries, key=lambda e: e['path'])})
            out = Path(td) / 'out'
            res = apply_ok(self, cp, out)
            items = by_path(res)
            for rel in ('broken.pdf', 'enc.pdf', 'scan.pdf'):
                self.assertEqual(items[rel]['kind'], 'scanned', rel)
                self.assertTrue(items[rel]['needs_review'], rel)
                self.assertEqual(items[rel]['status'], 'canonical')
            self.assertIn('no_text_layer', items['scan.pdf']['warnings'])
            self.assertIn('no_text_layer', items['broken.pdf']['warnings'])
            self.assertIn('encrypted_pdf', items['enc.pdf']['warnings'])
            doc = items['paper.docx']
            self.assertEqual(doc['text_source'], 'docx')
            self.assertEqual(doc['kind'], 'article')
            self.assertEqual(doc['metadata']['title'], 'Graphene Catalyst Performance')
            self.assertEqual(doc['metadata']['authors'], ['Alice Smith'])
            self.assertEqual(doc['metadata']['year'], 2021)
            self.assertEqual(doc['metadata']['doi'], '10.1000/docx.1')
            self.assertFalse(doc['needs_review'])
            self.assertTrue((out / 'library' / doc['final_path']).is_file())
            vp = run_cli('verify', cp, out)
            self.assertEqual(vp.returncode, 0, vp.stderr + vp.stdout)

    def test_13_encodings_binary_empty_and_garbled(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / 'enc'
            files = {
                'gbk.txt': '标题：中文编码稳定性研究\n作者：李华\n年份：2021\n期刊：中文期刊\n'.encode('gb18030'),
                'utf16.txt': 'Title: UTF16 Metadata Paper\nAuthors: Wei Chen\nYear: 2020\n'.encode('utf-16'),
                'binary.txt': b'\x00\x01\x02\xff\xfe\x00binary',
                'empty.txt': b'',
                'latin.txt': b'Title: Caf\xe9 Study\nAuthors: Ren\xe9 Doe\nYear: 2019\n',
                'matrix.h5': b'\x00\x01\x89HDF\x00data',
            }
            cp = write_case(root, {'case_id': 'ENC-1', 'files': sorted(files)}, files)
            out = Path(td) / 'out'
            res = apply_ok(self, cp, out)
            items = by_path(res)
            gbk = items['gbk.txt']
            self.assertEqual(gbk['metadata']['title'], '中文编码稳定性研究')
            self.assertEqual(gbk['metadata']['authors'], ['李华'])
            self.assertEqual(gbk['metadata']['year'], 2021)
            self.assertEqual(gbk['kind'], 'article')
            self.assertIn('legacy_encoding:gb18030', gbk['warnings'])
            self.assertFalse(gbk['needs_review'])
            u16 = items['utf16.txt']
            self.assertEqual(u16['metadata']['title'], 'UTF16 Metadata Paper')
            self.assertEqual(u16['metadata']['authors'], ['Wei Chen'])
            self.assertEqual(u16['metadata']['year'], 2020)
            lat = items['latin.txt']
            self.assertTrue(lat['metadata']['title'].startswith('Caf'))
            self.assertIn('garbled_text', lat['warnings'])
            self.assertTrue(lat['needs_review'])
            empty = items['empty.txt']
            self.assertIn('empty_file', empty['warnings'])
            self.assertTrue(empty['needs_review'])
            self.assertEqual(empty['status'], 'canonical')
            h5 = items['matrix.h5']
            self.assertEqual(h5['kind'], 'dataset')
            self.assertIn('binary_dataset', h5['warnings'])
            self.assertTrue(h5['needs_review'])
            binary = items['binary.txt']
            self.assertEqual(binary['status'], 'skipped')
            self.assertEqual(binary['skip_reason'], 'unreadable_binary')
            skipped = {s['original_path']: s['reason'] for s in res['skipped']}
            self.assertEqual(skipped.get('binary.txt'), 'unreadable_binary')
            fails = {f['original_path']: f for f in res['failures']}
            self.assertEqual(fails['binary.txt']['stage'], 'extract')
            self.assertEqual(res['status'], 'partial')
            vp = run_cli('verify', cp, out)
            self.assertEqual(vp.returncode, 0, vp.stderr + vp.stdout)

    def test_14_bad_entries_are_skipped_with_reasons(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / 'badentries'
            root.mkdir(parents=True)
            (root / 'ok.txt').write_text('Title: Valid Paper\nAuthors: Alice Smith\nYear: 2021\nJournal: Journal of Catalysis\n', encoding='utf-8')
            (root / 'secret.txt').write_text('Title: Secret Paper\n', encoding='utf-8')
            entries = [
                'missing.pdf',
                {'path': '../escape.txt'},
                {'path': '/etc/passwd'},
                {'path': 'secret.txt', 'readable': False},
                {'path': 'ok.txt'},
            ]
            try:
                os.symlink('ok.txt', root / 'link.txt')
                entries.append({'path': 'link.txt'})
            except (OSError, NotImplementedError):
                pass
            entries = sorted(entries, key=lambda e: e if isinstance(e, str) else e['path'])
            cp = root / 'case.json'
            cp.write_text(json.dumps({'case_id': 'BAD-1', 'files': entries}, ensure_ascii=False, indent=1), encoding='utf-8')
            out = Path(td) / 'out'
            res = apply_ok(self, cp, out)
            items = by_path(res)
            reasons = {s['original_path']: s['reason'] for s in res['skipped']}
            self.assertEqual(reasons.get('missing.pdf'), 'missing_file')
            self.assertEqual(reasons.get('../escape.txt'), 'unsafe_or_empty_path')
            self.assertEqual(reasons.get('/etc/passwd'), 'unsafe_or_empty_path')
            self.assertEqual(reasons.get('secret.txt'), 'permission_denied')
            if 'link.txt' in items:
                self.assertEqual(reasons.get('link.txt'), 'symlink_not_followed')
            self.assertEqual(items['ok.txt']['status'], 'canonical')
            self.assertTrue((out / 'library' / items['ok.txt']['final_path']).is_file())
            self.assertGreaterEqual(res['summary']['skipped'], 4)
            self.assertEqual(res['status'], 'partial')
            self.assertTrue(all(o['reversible'] for o in res['operations']))
            self.assertEqual(len(res['operations']), len(res['library']))
            for p in res['library']:
                if p['status'] == 'skipped':
                    self.assertIsNone(p['final_path'])
            self.assertFalse((out / 'library' / 'etc').exists())
            vp = run_cli('verify', cp, out)
            self.assertEqual(vp.returncode, 0, vp.stderr + vp.stdout)

    def test_15_apply_idempotent_and_deterministic(self):
        with tempfile.TemporaryDirectory() as td:
            case = SKILL_DIR / 'assets' / 'synthetic_case.json'
            case_sha = sha(case)
            out1 = Path(td) / 'out1'
            out2 = Path(td) / 'out2'
            r1 = apply_ok(self, case, out1)
            r2 = apply_ok(self, case, out2)
            self.assertEqual(r1, r2)
            files1 = sorted(p.relative_to(out1).as_posix() for p in out1.rglob('*') if p.is_file())
            files2 = sorted(p.relative_to(out2).as_posix() for p in out2.rglob('*') if p.is_file())
            self.assertEqual(files1, files2)
            for rel in files1:
                self.assertEqual(sha(out1 / rel), sha(out2 / rel), rel)
            before = {rel: sha(out1 / rel) for rel in files1}
            apply_ok(self, case, out1)
            after = {p.relative_to(out1).as_posix(): sha(p) for p in out1.rglob('*') if p.is_file()}
            self.assertEqual(before, after)
            self.assertEqual(sha(case), case_sha)
            self.assertNotIn(str(out1), (out1 / 'result.json').read_text('utf-8'))
            self.assertNotIn(str(Path(td)), (out1 / 'manifest.json').read_text('utf-8'))
            vp = run_cli('verify', case, out1)
            self.assertEqual(vp.returncode, 0, vp.stderr + vp.stdout)

    def test_16_verify_detects_tampering(self):
        with tempfile.TemporaryDirectory() as td:
            case = SKILL_DIR / 'assets' / 'synthetic_case.json'
            out = Path(td) / 'out'
            res = apply_ok(self, case, out)
            vp = run_cli('verify', case, out)
            self.assertEqual(vp.returncode, 0, vp.stderr + vp.stdout)
            report = json.loads(vp.stdout)
            self.assertTrue(report['ok'])
            target = out / 'library' / res['manifest'][0]['output_path']
            target.write_bytes(target.read_bytes() + b'tamper')
            vp = run_cli('verify', case, out)
            self.assertEqual(vp.returncode, 1)
            report = json.loads(vp.stdout)
            self.assertFalse(report['ok'])
            self.assertTrue(any(e.startswith('library_hashes_match') for e in report['errors']))
            apply_ok(self, case, out)
            self.assertEqual(run_cli('verify', case, out).returncode, 0)
            rp = out / 'result.json'
            stored = json.loads(rp.read_text('utf-8'))
            stored['case_id'] = 'WRONG-CASE'
            rp.write_text(json.dumps(stored, ensure_ascii=False), encoding='utf-8')
            vp = run_cli('verify', case, out)
            self.assertEqual(vp.returncode, 1)
            report = json.loads(vp.stdout)
            self.assertTrue(any(e.startswith('case_id_matches') for e in report['errors']))
            apply_ok(self, case, out)
            (out / 'manifest.json').unlink()
            vp = run_cli('verify', case, out)
            self.assertEqual(vp.returncode, 1)
            report = json.loads(vp.stdout)
            self.assertTrue(any(e.startswith('required_output_files') for e in report['errors']))

    def test_17_rollback_removes_only_unmodified_copies(self):
        with tempfile.TemporaryDirectory() as td:
            case = SKILL_DIR / 'assets' / 'synthetic_case.json'
            out = Path(td) / 'out'
            res = apply_ok(self, case, out)
            manifest = res['manifest']
            self.assertGreaterEqual(len(manifest), 10)
            victim = manifest[0]
            victim_path = out / 'library' / victim['output_path']
            victim_path.write_bytes(victim_path.read_bytes() + b'edited')
            cp = run_cli('rollback', out)
            self.assertEqual(cp.returncode, 0, cp.stderr + cp.stdout)
            rb = json.loads((out / 'rolled_back.json').read_text('utf-8'))
            self.assertTrue(rb['rolled_back'])
            self.assertEqual(rb['removed'], len(manifest) - 1)
            self.assertEqual(rb['missing'], 0)
            self.assertEqual(rb['kept_modified'], [victim['output_path']])
            self.assertTrue(rb['inputs_untouched'])
            self.assertTrue(victim_path.is_file())
            for m in manifest[1:]:
                self.assertFalse((out / 'library' / m['output_path']).exists())
            again = apply_ok(self, case, out)
            self.assertEqual(len(again['manifest']), len(manifest))
            vp = run_cli('verify', case, out)
            self.assertEqual(vp.returncode, 0, vp.stderr + vp.stdout)
            plain = Path(td) / 'plain'
            plain.mkdir()
            (plain / 'keep.txt').write_text('do not delete', encoding='utf-8')
            cp = run_cli('apply', case, plain)
            self.assertEqual(cp.returncode, 2)
            self.assertIn('not managed', cp.stderr)
            self.assertTrue((plain / 'keep.txt').is_file())
            cp = run_cli('rollback', plain)
            self.assertEqual(cp.returncode, 2)

    def test_18_contract_overlays_sidecar_and_queries(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / 'contract'
            files = {'docs/paper.txt': 'Title: Placeholder Title\n'}
            contract = {'fields': {'case_id': 'string', 'files': 'list', 'version_groups': 'list', 'custom_unmapped': 'string', 'status': 'string'}}
            case = {
                'case_id': 'CONTRACT-1',
                'files': ['docs/paper.txt', {'path': 'scan.pdf', 'render': 'pdf_no_text', 'text': 'hidden'}],
                'metadata': {'docs/paper.txt': {'title': 'Alias Driven Catalysis Study', 'authors': ['Alice Smith'], 'year': 2021, 'journal': 'Journal of Catalysis', 'doi': '10.1000/alias.1'}},
                'aliases': {'docs/paper.txt': 'old name: Smith et al. draft.txt'},
                'version_notes': {'docs/paper.txt': 'checked against publisher page'},
                'administrative_notes': {'docs/paper.txt': 'superseded scan kept for audit'},
                'sidecars': {'scan.pdf': 'Title: Sidecar Recovered Paper\nAuthors: Wei Zhang\nYear: 2020\nJournal: Journal of Catalysis\nDOI: 10.1000/side.1\n'},
                'queries': ['Which paper studies catalysis?', 'sidecar recovered'],
                'output_contract': contract,
            }
            cp = write_case(root, case, files)
            out = Path(td) / 'out'
            res = apply_ok(self, cp, out)
            self.assertEqual(res['case_id'], 'CONTRACT-1')
            self.assertEqual(res['output_contract'], contract)
            self.assertEqual(res['files'], res['library'])
            self.assertEqual(res['version_groups'], res['versions'])
            self.assertIn('custom_unmapped', res)
            self.assertIsNone(res['custom_unmapped'])
            self.assertIn('custom_unmapped', res.get('contract_notes', {}).get('unmapped_contract_fields', []))
            items = by_path(res)
            paper = items['docs/paper.txt']
            self.assertEqual(paper['metadata']['title'], 'Alias Driven Catalysis Study')
            self.assertEqual(paper['metadata']['authors'], ['Alice Smith'])
            self.assertEqual(paper['metadata']['doi'], '10.1000/alias.1')
            self.assertEqual(paper['kind'], 'article')
            notes = paper['entry_notes']
            self.assertTrue(any(n.startswith('alias:') for n in notes), notes)
            self.assertTrue(any(n.startswith('version_note:') for n in notes), notes)
            self.assertTrue(any(n.startswith('admin_note:') for n in notes), notes)
            scan = items['scan.pdf']
            self.assertEqual(scan['text_source'], 'sidecar')
            self.assertEqual(scan['metadata']['title'], 'Sidecar Recovered Paper')
            self.assertEqual(scan['kind'], 'article')
            self.assertEqual(scan['metadata']['doi'], '10.1000/side.1')
            self.assertTrue(scan['needs_review'])
            self.assertEqual(res['status'], 'partial')
            self.assertEqual(len(res['query_results']), 2)
            q1, q2 = res['query_results']
            self.assertEqual(q1['query_id'], 'Q001')
            self.assertTrue(q1['matches'])
            self.assertEqual(q1['matches'][0]['id'], paper['id'])
            self.assertEqual(q1['matches'][0]['path'], paper['final_path'])
            self.assertTrue(q2['matches'])
            self.assertEqual(q2['matches'][0]['id'], scan['id'])
            ctx = res.get('case_context') or {}
            self.assertNotIn('queries', ctx)
            vp = run_cli('verify', cp, out)
            self.assertEqual(vp.returncode, 0, vp.stderr + vp.stdout)


if __name__ == '__main__':
    unittest.main()
