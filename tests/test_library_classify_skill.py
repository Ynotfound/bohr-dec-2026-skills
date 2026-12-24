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

    def test_19_directory_mode_root_overlays_questions_and_contract_aliases(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / 'dirmode'
            lib = root / 'library'
            docs = lib / 'docs'
            docs.mkdir(parents=True)
            body = 'Plain reading notes about catalysis experiments.\n'
            (docs / 'smith-2021-catalysis.txt').write_text(body, encoding='utf-8')
            (docs / 'smith-2021-catalysis (1).txt').write_text(body, encoding='utf-8')
            (docs / 'scan.pdf').write_bytes(b'%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n')
            (lib / 'metadata.json').write_text(json.dumps({'docs/scan.pdf': {'title': 'Recovered Scanning Study', 'authors': ['Wei Zhang'], 'year': 2020, 'journal': 'Journal of Catalysis', 'doi': '10.1000/dir.1'}}), encoding='utf-8')
            (lib / 'aliases.json').write_text(json.dumps({'old-scan-name.pdf': 'docs/scan.pdf'}), encoding='utf-8')
            (lib / 'version_notes.json').write_text(json.dumps({'scan.pdf': 'superseded scan kept for audit'}), encoding='utf-8')
            (lib / 'admin_notes.json').write_text(json.dumps({'docs/scan.pdf': 'administrative hold for audit'}), encoding='utf-8')
            contract = ['case_id', 'files', 'search_index', 'inventory', 'renames', 'questions', 'recovery_operations', 'duplicate_files', 'unknown_xyz']
            case = {
                'case_id': 'DIR-1',
                'library_dir': 'library',
                'questions': {'Q-A': 'Which item studies catalysis?', 'Q-B': {'id': 'audit-followup', 'question': 'superseded scan audit'}},
                'output_contract': contract,
            }
            cp = write_case(root, case)
            out = Path(td) / 'out'
            res = apply_ok(self, cp, out)
            self.assertEqual(res['skill'], {'name': 'library-classify', 'version': '1.3.1'})
            self.assertEqual(res['input']['discovery_mode'], 'library_dir')
            self.assertEqual(res['summary']['input_files'], 3)
            self.assertEqual(res['summary']['duplicates'], 1)
            self.assertEqual(res['summary']['skipped'], 0)
            self.assertEqual(res['summary']['needs_review'], 1)
            self.assertEqual(res['status'], 'partial')
            items = by_path(res)
            self.assertEqual(sorted(items), ['docs/scan.pdf', 'docs/smith-2021-catalysis (1).txt', 'docs/smith-2021-catalysis.txt'])
            scan = items['docs/scan.pdf']
            self.assertEqual(scan['metadata']['title'], 'Recovered Scanning Study')
            self.assertEqual(scan['metadata']['authors'], ['Wei Zhang'])
            self.assertEqual(scan['metadata']['doi'], '10.1000/dir.1')
            self.assertEqual(scan['kind'], 'article')
            self.assertTrue(scan['needs_review'])
            self.assertIn('no_text_layer', scan['warnings'])
            self.assertIn('alias: old-scan-name.pdf', scan['entry_notes'])
            self.assertIn('version_note: superseded scan kept for audit', scan['entry_notes'])
            self.assertIn('admin_note: administrative hold for audit', scan['entry_notes'])
            dup = items['docs/smith-2021-catalysis (1).txt']
            canon = items['docs/smith-2021-catalysis.txt']
            self.assertEqual(dup['status'], 'duplicate')
            self.assertEqual(dup['duplicate_of'], canon['id'])
            self.assertEqual(canon['status'], 'canonical')
            self.assertEqual(canon['metadata']['title'], 'catalysis')
            self.assertEqual(canon['metadata']['authors'], ['smith'])
            self.assertEqual(canon['metadata']['year'], 2021)
            inv = {x['id']: x for x in res['inventory']}
            self.assertEqual(len(inv), 3)
            self.assertEqual(inv[canon['id']]['source'], 'file')
            self.assertRegex(inv[canon['id']]['permissions'], r'^[0-7]{4}$')
            self.assertTrue(inv[canon['id']]['readable'])
            all_ids = sorted([scan['id'], dup['id'], canon['id']])
            self.assertEqual(res['index']['terms'].get('catalysis'), all_ids)
            self.assertEqual(res['index']['by_kind'].get('article'), all_ids)
            self.assertEqual(len(res['duplicates']), 1)
            self.assertEqual(res['duplicates'][0]['id'], dup['id'])
            self.assertEqual(res['file_types'], {'.pdf': 1, '.txt': 2})
            events = [(e.get('event'), e.get('id')) for e in res['recovery_log']]
            self.assertIn(('duplicate_archived', dup['id']), events)
            self.assertIn(('needs_review', scan['id']), events)
            self.assertIn('rollback_available', [e.get('event') for e in res['recovery_log']])
            self.assertEqual(len(res['query_results']), 2)
            q1, q2 = res['query_results']
            self.assertEqual(q1['query_id'], 'Q-A')
            self.assertIn('catalysis', q1['matched_terms'])
            self.assertEqual(q1['status'], 'matched')
            self.assertEqual(q1['total_matches'], 3)
            self.assertIn(canon['id'], [m['id'] for m in q1['matches']])
            self.assertEqual(q2['query_id'], 'audit-followup')
            self.assertEqual(q2['status'], 'matched')
            self.assertEqual([m['id'] for m in q2['matches']], [scan['id']])
            self.assertEqual(q2['matches'][0]['path'], scan['final_path'])
            self.assertEqual(res['files'], res['library'])
            self.assertEqual(res['search_index'], res['index'])
            self.assertEqual(res['renames'], res['path_changes'])
            self.assertEqual(res['questions'], res['query_results'])
            self.assertEqual(res['recovery_operations'], res['recovery_log'])
            self.assertEqual(res['duplicate_files'], res['duplicates'])
            self.assertIn('unknown_xyz', res)
            self.assertIsNone(res['unknown_xyz'])
            self.assertEqual(res['contract_notes']['unmapped_contract_fields'], ['unknown_xyz'])
            cov = res['contract_coverage']
            self.assertEqual(cov['files'], 'aliased_from:library')
            self.assertEqual(cov['search_index'], 'aliased_from:index')
            self.assertEqual(cov['recovery_operations'], 'aliased_from:recovery_log')
            self.assertEqual(cov['unknown_xyz'], 'null_unmapped')
            self.assertEqual(cov['case_id'], 'direct')
            self.assertEqual(res['contract_aliases'], sorted(['files', 'search_index', 'renames', 'questions', 'recovery_operations', 'duplicate_files']))
            vp = run_cli('verify', cp, out)
            self.assertEqual(vp.returncode, 0, vp.stderr + vp.stdout)

    def test_20_filename_patterns_and_pdf_hex_xmp_metadata(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / 'patterns'
            xmp = ('<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF><rdf:Description>'
                   '<dc:subject><rdf:Bag><rdf:li>catalysis</rdf:li><rdf:li>graphene</rdf:li></rdf:Bag></dc:subject>'
                   '<prism:doi>10.1000/XMP.9</prism:doi>'
                   '</rdf:Description></rdf:RDF></x:xmpmeta>').encode('utf-8')
            pdf = (b'%PDF-1.4\n1 0 obj\n<< /Title <FEFF00480065007800610067006F006E002000530074007500640079> /Author (M\\374ller, Anna) /Subject (raw notes) >>\nendobj\n'
                   b'2 0 obj\n<< /Type /Metadata /Subtype /XML >>\nstream\n' + xmp + b'\nendstream\nendobj\n'
                   b'3 0 obj\n<< /Length 78 >>\nstream\nBT /F1 12 Tf (Graphene electrodes enable efficient catalysis in fuel cells.) Tj ET\nendstream\nendobj\n'
                   b'%%EOF\n')
            files = {
                'names/Smith (2020) Graphene Study.txt': 'Reading notes without structured fields.',
                'names/2021-Jones-Catalyst Paper.txt': 'Reading notes without structured fields.',
                'names/Wang2022.txt': 'Reading notes without structured fields.',
                'names/Lee-2019-Network Study (1).txt': 'Reading notes without structured fields.',
                'names/data-2020.csv': 'x,y\n1,2\n',
                'pdf/xmp-hex.pdf': pdf,
            }
            cp = write_case(root, {'case_id': 'PAT-1', 'files': sorted(files)}, files)
            out = Path(td) / 'out'
            res = apply_ok(self, cp, out)
            items = by_path(res)
            a = items['names/Smith (2020) Graphene Study.txt']
            self.assertEqual(a['metadata']['authors'], ['Smith'])
            self.assertEqual(a['metadata']['year'], 2020)
            self.assertEqual(a['metadata']['title'], 'Graphene Study')
            self.assertEqual(a['metadata_sources']['authors'], 'filename')
            b = items['names/2021-Jones-Catalyst Paper.txt']
            self.assertEqual(b['metadata']['authors'], ['Jones'])
            self.assertEqual(b['metadata']['year'], 2021)
            self.assertEqual(b['metadata']['title'], 'Catalyst Paper')
            c = items['names/Wang2022.txt']
            self.assertEqual(c['metadata']['authors'], ['Wang'])
            self.assertEqual(c['metadata']['year'], 2022)
            d = items['names/Lee-2019-Network Study (1).txt']
            self.assertEqual(d['metadata']['authors'], ['Lee'])
            self.assertEqual(d['metadata']['year'], 2019)
            self.assertEqual(d['metadata']['title'], 'Network Study')
            e = items['names/data-2020.csv']
            self.assertEqual(e['metadata']['year'], 2020)
            self.assertNotIn('authors', e['metadata'])
            self.assertEqual(e['kind'], 'dataset')
            p = items['pdf/xmp-hex.pdf']
            self.assertEqual(p['metadata']['title'], 'Hexagon Study')
            self.assertEqual(p['metadata']['authors'], ['Müller, Anna'])
            self.assertEqual(p['metadata']['doi'], '10.1000/xmp.9')
            self.assertEqual(p['metadata']['keywords'], ['catalysis', 'graphene'])
            self.assertIn('notes', p['metadata'])
            self.assertEqual(p['text_source'], 'pdf_stream')
            self.assertEqual(p['metadata_sources']['title'], 'pdf_meta')

    def test_21_run_command_failure_result_and_rollback_path_safety(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            root = td / 'run-case'
            files = {'note.txt': 'Title: Run Command Study\nAuthors: Alice Smith\nYear: 2021\nJournal: Journal of Testing\nDOI: 10.1000/run.1\n'}
            contract = {'fields': ['case_id', 'files', 'summary', 'status']}
            cp = write_case(root, {'case_id': 'RUN-1', 'files': ['note.txt'], 'output_contract': contract}, files)
            outdir = td / 'work' / 'library'
            result_p = td / 'final' / 'result.json'
            report_p = td / 'work' / 'verify-report.json'
            cp_run = run_cli('run', '--case', cp, '--outdir', outdir, '--result', result_p, '--report', report_p)
            self.assertEqual(cp_run.returncode, 0, cp_run.stderr + cp_run.stdout)
            stdout = json.loads(cp_run.stdout)
            self.assertTrue(stdout['verify_ok'])
            self.assertEqual(stdout['status'], 'ok')
            self.assertTrue(report_p.is_file())
            self.assertTrue(result_p.is_file())
            self.assertEqual(result_p.read_bytes(), (outdir / 'result.json').read_bytes())
            res = json.loads(result_p.read_text('utf-8'))
            self.assertEqual(res['case_id'], 'RUN-1')
            self.assertEqual(res['status'], 'ok')
            self.assertEqual(res['files'], res['library'])
            self.assertEqual(res['contract_coverage']['files'], 'aliased_from:library')
            rep = json.loads(report_p.read_text('utf-8'))
            self.assertTrue(rep['ok'])
            self.assertEqual(rep['summary']['checks'], 23)
            self.assertEqual(rep['summary']['failed_checks'], 0)
            f1 = td / 'fail1' / 'result.json'
            cp_fail = run_cli('run', '--case', td / 'nope.json', '--outdir', td / 'w2', '--result', f1, '--report', td / 'fail1' / 'report.json')
            self.assertEqual(cp_fail.returncode, 2)
            self.assertIn('error:', cp_fail.stderr)
            self.assertNotIn('Traceback', cp_fail.stderr)
            d1 = json.loads(f1.read_text('utf-8'))
            self.assertEqual(d1['status'], 'failed')
            self.assertIsNone(d1['case_id'])
            self.assertEqual(d1['error']['type'], 'run_failed')
            self.assertEqual(d1['library'], [])
            self.assertEqual(d1['recovery']['strategy'], 'not_started')
            r1 = json.loads((td / 'fail1' / 'report.json').read_text('utf-8'))
            self.assertFalse(r1['ok'])
            plain = td / 'plain'
            plain.mkdir()
            (plain / 'keep.txt').write_text('keep', encoding='utf-8')
            f2 = td / 'fail2' / 'result.json'
            cp_fail2 = run_cli('run', '--case', cp, '--outdir', plain, '--result', f2, '--report', td / 'fail2' / 'report.json')
            self.assertEqual(cp_fail2.returncode, 2)
            self.assertIn('not managed', cp_fail2.stderr)
            self.assertTrue((plain / 'keep.txt').is_file())
            d2 = json.loads(f2.read_text('utf-8'))
            self.assertEqual(d2['case_id'], 'RUN-1')
            self.assertEqual(d2['status'], 'failed')
            self.assertEqual(d2['files'], d2['library'])
            self.assertEqual(d2['summary']['input_files'], 0)
            self.assertIn('not managed', d2['failures'][0]['reason'])
            self.assertTrue(d2['contract_coverage'])
            rb = json.loads((outdir / 'rollback.json').read_text('utf-8'))
            n_good = len(rb)
            decoy = outdir / 'outside.txt'
            decoy.write_text('do not delete', encoding='utf-8')
            rb_bad = rb + [
                {'id': 'X1', 'path': '../outside.txt', 'sha256': '0' * 64},
                {'id': 'X2', 'path': 'C:/Windows/win.ini', 'sha256': '0' * 64},
                {'id': 'X3', 'path': '/etc/passwd', 'sha256': '0' * 64},
            ]
            (outdir / 'rollback.json').write_text(json.dumps(rb_bad), encoding='utf-8')
            cp_rb = run_cli('rollback', outdir)
            self.assertEqual(cp_rb.returncode, 0, cp_rb.stderr + cp_rb.stdout)
            rec = json.loads((outdir / 'rolled_back.json').read_text('utf-8'))
            self.assertEqual(rec['removed'], n_good)
            self.assertEqual(rec['kept_modified'], ['../outside.txt', '/etc/passwd', 'C:/Windows/win.ini'])
            self.assertTrue(decoy.is_file())

    def test_22_explicit_relations_alias_lookup_and_cjk_queries(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / 'rel'
            files = {
                'preprint-v1.txt': 'Title: Molecular Graph Networks\nAuthors: Alice Smith\nYear: 2020\nJournal: arXiv\nKeywords: graph neural networks; molecules\n',
                'journal-v2.txt': 'Title: Molecular Graph Networks for Drug Discovery\nAuthors: Alice Smith\nYear: 2021\nJournal: Nature Chemistry\nDOI: 10.1000/mol.2\nKeywords: graph neural networks; molecules\n',
                'notes-a.txt': 'Title: Laboratory Safety Checklist\nAuthors: Carol Wu\nYear: 2020\n',
                'notes-b.txt': 'Title: Laboratory Safety Checklist Old\nAuthors: Carol Wu\nYear: 2018\n',
                'zh-paper.txt': '标题：分子图神经网络在药物发现中的应用\n作者：王明；李华\n年份：2022\n期刊：计算机学报\n关键词：图神经网络；药物发现\n摘要：研究图神经网络用于药物发现。\n',
            }
            case = {
                'case_id': 'REL-1',
                'files': sorted(files),
                'metadata': {'journal-v2.txt': {'supersedes': 'preprint-v1.txt'}, 'notes-b.txt': {'same_as': 'notes-a.txt', 'identical_to': 'notes-a.txt'}},
                'aliases': {'journal-v2.txt': 'was submitted as journal-submission-final.txt', 'legacy-preprint-name.txt': 'preprint-v1.txt'},
                'queries': ['图神经网络 药物发现', '有哪些关于分子图的论文？'],
            }
            cp = write_case(root, case, files)
            out = Path(td) / 'out'
            res = apply_ok(self, cp, out)
            items = by_path(res)
            j = items['journal-v2.txt']
            p = items['preprint-v1.txt']
            self.assertEqual(j['status'], 'canonical')
            self.assertEqual(p['status'], 'archived_version')
            self.assertEqual(p['related_to'], j['id'])
            self.assertIn('alias: was submitted as journal-submission-final.txt', j['entry_notes'])
            self.assertIn('alias: legacy-preprint-name.txt', p['entry_notes'])
            na = items['notes-a.txt']
            nb = items['notes-b.txt']
            self.assertEqual(na['status'], 'canonical')
            self.assertEqual(nb['status'], 'archived_version')
            self.assertEqual(nb['related_to'], na['id'])
            groups = {tuple(sorted(m['id'] for m in g['members'])): g for g in res['versions']}
            self.assertIn(tuple(sorted([j['id'], p['id']])), groups)
            self.assertIn(tuple(sorted([na['id'], nb['id']])), groups)
            zh = items['zh-paper.txt']
            self.assertEqual(zh['metadata']['title'], '分子图神经网络在药物发现中的应用')
            self.assertEqual(zh['metadata']['authors'], ['王明', '李华'])
            self.assertEqual(zh['metadata']['year'], 2022)
            self.assertEqual(zh['kind'], 'article')
            q1, q2 = res['query_results']
            self.assertEqual(q1['terms'], ['图神经网络', '药物发现'])
            self.assertEqual(q1['status'], 'matched')
            self.assertEqual(q1['matches'][0]['id'], zh['id'])
            self.assertGreaterEqual(q1['matches'][0]['score'], 2)
            self.assertEqual(q2['status'], 'matched')
            self.assertEqual(q2['matches'][0]['id'], zh['id'])
            self.assertNotIn('论文', q2['terms'])
            self.assertNotIn('哪些', q2['terms'])
            self.assertNotIn('关于', q2['terms'])

    def test_23_nested_input_contract_forms_permissions_and_edge_cases(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            root = td / 'nest'
            files = {
                'm1.txt': 'No structured metadata in this body text.',
                'locked.txt': 'Title: Secret Locked Study\nAuthors: Eve Adams\nYear: 2016\n',
            }
            contract = {'required_fields': ['case_id', {'name': 'documents'}, 'stats', 'evidence', 'catalog'], 'notes': 'ignored key'}
            case = {
                'task_id': 'NEST-1',
                'library': {
                    'files': [{'path': 'm1.txt', 'body': 'Reading copy without structured fields.'}, 'locked.txt', 'missing/gone.txt'],
                    'metadata': [{'file': 'm1.txt', 'title': 'Nested Shelf Study', 'authors': [{'given': 'Ivy', 'family': 'Chen'}], 'year': 2017, 'journal': 'Journal of Testing'}],
                    'aliases': {'m1.txt': 'alias-note-from-nested'},
                    'permissions': {'locked.txt': 'denied'},
                    'output_contract': contract,
                },
            }
            cp = write_case(root, case, files)
            out = td / 'out'
            res = apply_ok(self, cp, out)
            self.assertEqual(res['case_id'], 'NEST-1')
            self.assertEqual(res['output_contract'], contract)
            self.assertEqual(res['documents'], res['library'])
            self.assertEqual(res['stats'], res['summary'])
            self.assertEqual(res['evidence'], res['sources'])
            self.assertEqual(res['catalog'], res['index'])
            self.assertEqual(res['contract_aliases'], sorted(['documents', 'stats', 'evidence', 'catalog']))
            self.assertEqual(res['summary']['input_files'], 3)
            self.assertEqual(res['summary']['skipped'], 2)
            items = by_path(res)
            m1 = items['m1.txt']
            self.assertEqual(m1['metadata']['title'], 'Nested Shelf Study')
            self.assertEqual(m1['metadata']['authors'], ['Ivy Chen'])
            self.assertEqual(m1['metadata']['year'], 2017)
            self.assertEqual(m1['kind'], 'article')
            self.assertIn('alias: alias-note-from-nested', m1['entry_notes'])
            locked = items['locked.txt']
            self.assertEqual(locked['status'], 'skipped')
            self.assertEqual(locked['skip_reason'], 'permission_denied')
            self.assertEqual(locked['metadata'], {})
            gone = items['missing/gone.txt']
            self.assertEqual(gone['skip_reason'], 'missing_file')
            self.assertEqual(res['status'], 'partial')
            self.assertEqual(len(res['failures']), 2)
            inv = {x['original_path']: x for x in res['inventory']}
            self.assertEqual(inv['m1.txt']['source'], 'inline')
            self.assertEqual(inv['m1.txt']['permissions'], 'inline')
            self.assertTrue(inv['m1.txt']['readable'])
            self.assertFalse(inv['locked.txt']['readable'])
            self.assertEqual(inv['locked.txt']['source'], 'unavailable')
            self.assertEqual(inv['missing/gone.txt']['source'], 'unavailable')
            events = [(e.get('event'), e.get('id'), e.get('recommended_action')) for e in res['recovery_log']]
            self.assertIn(('skipped', locked['id'], 'grant_read_permission_or_supply_copy'), events)
            self.assertIn(('skipped', gone['id'], 'provide_file_or_remove_from_manifest'), events)
            self.assertEqual(res['query_results'], [])
            vp = run_cli('verify', cp, out)
            self.assertEqual(vp.returncode, 0, vp.stderr + vp.stdout)
            root2 = td / 'strcontract'
            files2 = {'solo.txt': 'Title: Contract Forms Study\nAuthors: Mia Lin\nYear: 2020\nJournal: Journal of Testing\n'}
            cp2 = write_case(root2, {'case_id': 'STR-1', 'files': ['solo.txt'], 'output_contract': 'case_id, files; version_groups'}, files2)
            res2 = apply_ok(self, cp2, td / 'out2')
            self.assertEqual(res2['files'], res2['library'])
            self.assertEqual(res2['version_groups'], res2['versions'])
            self.assertEqual(res2['contract_aliases'], ['files', 'version_groups'])
            root3 = td / 'dictcontract'
            cp3 = write_case(root3, {'case_id': 'DICT-1', 'files': [], 'output_contract': {'case_id': 'id string', 'files': 'list', 'custom_extra': 'anything'}})
            out3 = td / 'out3'
            res3 = apply_ok(self, cp3, out3)
            self.assertEqual(res3['status'], 'failed')
            self.assertEqual(res3['files'], [])
            self.assertIsNone(res3['custom_extra'])
            self.assertTrue(any('no input files found' in n for n in res3['notes']))
            self.assertEqual(res3['contract_coverage']['files'], 'aliased_from:library')
            self.assertEqual(res3['contract_coverage']['custom_extra'], 'null_unmapped')
            vp3 = run_cli('verify', cp3, out3)
            self.assertEqual(vp3.returncode, 0, vp3.stderr + vp3.stdout)

    def test_24_entry_level_metadata_alias_forms_sidecar_dir_and_schema_contract(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            root = td / 'extra'
            files = {'scan.pdf': b'%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n'}
            (root / 'sidecar_texts').mkdir(parents=True)
            (root / 'sidecar_texts' / 'scan.pdf.txt').write_text('Title: Sidecar Folder Study\nAuthors: Owen Park\nYear: 2019\nJournal: Journal of Catalysis\nDOI: 10.1000/sd.1\n', encoding='utf-8')
            case = {
                'case_id': 'EXTRA-1',
                'files': [
                    {'path': 'inline-meta.txt', 'text': 'body without structured fields', 'title': 'Inline Field Study', 'authors': ['Nora Kim'], 'year': 2018, 'journal': 'Journal of Catalysis', 'doi': '10.1000/in.1'},
                    'scan.pdf',
                ],
                'sidecar_dir': 'sidecar_texts',
                'aliases': [{'old': 'legacy-inline.txt', 'new': 'inline-meta.txt'}],
                'version_notes': {'inline-meta.txt': {'note': 'author confirmed preprint', 'version': 'v2'}},
                'question': 'Which item studies sidecar?',
                'output_contract': {'schema': {'properties': {'case_id': {}, 'documents': {}, 'stats': {}}}},
            }
            cp = write_case(root, case, files)
            out = td / 'out'
            res = apply_ok(self, cp, out)
            items = by_path(res)
            m = items['inline-meta.txt']
            self.assertEqual(m['metadata']['title'], 'Inline Field Study')
            self.assertEqual(m['metadata']['authors'], ['Nora Kim'])
            self.assertEqual(m['metadata']['year'], 2018)
            self.assertEqual(m['metadata']['doi'], '10.1000/in.1')
            self.assertEqual(m['metadata']['declared_version'], 'v2')
            self.assertIn('version_note: author confirmed preprint', m['entry_notes'])
            self.assertIn('alias: legacy-inline.txt', m['entry_notes'])
            s = items['scan.pdf']
            self.assertEqual(s['text_source'], 'sidecar')
            self.assertEqual(s['metadata']['title'], 'Sidecar Folder Study')
            self.assertEqual(s['metadata']['doi'], '10.1000/sd.1')
            self.assertEqual(res['documents'], res['library'])
            self.assertEqual(res['contract_coverage']['documents'], 'aliased_from:library')
            self.assertEqual(len(res['query_results']), 1)
            self.assertEqual(res['query_results'][0]['status'], 'matched')
            self.assertEqual([x['id'] for x in res['query_results'][0]['matches']], [s['id']])
            ctx = res.get('case_context') or {}
            self.assertNotIn('query', ctx)
            self.assertNotIn('question', ctx)
            vp = run_cli('verify', cp, out)
            self.assertEqual(vp.returncode, 0, vp.stderr + vp.stdout)


    def test_25_task_hints_note_relations_queries_and_contract_heuristics(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / 'taskcase'
            files = {
                'pre-v1.txt': 'Title: Graph Learning for Molecules\nAuthors: Alice Smith\nYear: 2020\nJournal: arXiv\nKeywords: graph learning; molecules\n',
                'final-v2.txt': 'Title: Graph Learning for Molecules\nAuthors: Alice Smith\nYear: 2021\nJournal: Nature Chemistry\nDOI: 10.1000/gl.1\nKeywords: graph learning; molecules\n',
                'survey-original.txt': 'Title: Catalysis Survey\nAuthors: Bob Lee\nYear: 2019\nJournal: Journal of Catalysis\nDOI: 10.1000/cat.1\nKeywords: catalysis\n',
                'survey-copy.txt': 'Title: Catalysis Survey Copy\nAuthors: Bob Lee\nYear: 2018\nKeywords: catalysis\n',
            }
            task = ('# Workorder\n\nUse name template {first_author}_{year}_{short_title} and directory '
                    'template {topic}/{kind}.\n\n## Questions\n- Which item is a preprint about graph learning?\n'
                    '- Which file is a copy duplicate of the catalysis survey?\n')
            case = {
                'case_id': 'TASK-1',
                'files': sorted(files),
                'task': task,
                'version_notes': ['pre-v1.txt is the preprint version of final-v2.txt',
                                  'survey-copy.txt is a duplicate copy of survey-original.txt'],
                'output_contract': {'fields': ['case_id', 'document_inventory', 'search_answers',
                                               'version_relationships', 'recovery_history', 'unknown_qq']},
            }
            cp = write_case(root, case, files)
            out = Path(td) / 'out'
            res = apply_ok(self, cp, out)
            items = by_path(res)
            pre = items['pre-v1.txt']
            final = items['final-v2.txt']
            scopy = items['survey-copy.txt']
            sorig = items['survey-original.txt']
            self.assertEqual(pre['status'], 'archived_version')
            self.assertEqual(pre['related_to'], final['id'])
            self.assertEqual(final['status'], 'canonical')
            self.assertIn(pre['id'], [m['id'] for g in res['versions'] for m in g['members']])
            self.assertIn(scopy['status'], ('archived_version', 'duplicate'))
            self.assertEqual(scopy['related_to'], sorig['id'])
            self.assertTrue(any('note_relation' in n for n in scopy['entry_notes']))
            self.assertIsNone(pre['organized_path'])
            self.assertEqual(pre['archive_path'], '_archive/versions/pre-v1.txt')
            self.assertTrue(final['organized_path'].startswith('general/article/smith_2021_'))
            tc = res['task_context']
            self.assertEqual(tc['source'], 'case.task')
            self.assertEqual(tc['queries_extracted'], 2)
            self.assertEqual(tc['template_hints'].get('name_template'), '{first_author}_{year}_{short_title}')
            self.assertEqual(tc['template_hints'].get('dir_template'), '{topic}/{kind}')
            self.assertIn('Questions', tc['excerpt'])
            self.assertEqual(len(res['query_results']), 2)
            q1, q2 = res['query_results']
            self.assertEqual(q1['status'], 'matched')
            self.assertEqual(q1['matches'][0]['id'], pre['id'])
            self.assertIn('preprint', q1['matches'][0]['matched_terms'])
            self.assertTrue(q1['answer'].startswith('Top match '))
            self.assertTrue(q1['citations'])
            self.assertEqual(q2['status'], 'matched')
            self.assertEqual(q2['matches'][0]['id'], scopy['id'])
            self.assertIn('duplicate', q2['matched_terms'])
            cov = res['contract_coverage']
            self.assertEqual(cov['document_inventory'], 'heuristic_alias_from:inventory')
            self.assertEqual(cov['search_answers'], 'aliased_from:query_results')
            self.assertEqual(cov['version_relationships'], 'heuristic_alias_from:versions')
            self.assertEqual(cov['recovery_history'], 'heuristic_alias_from:recovery_log')
            self.assertEqual(res['document_inventory'], res['inventory'])
            self.assertEqual(res['search_answers'], res['query_results'])
            self.assertEqual(cov['unknown_qq'], 'null_unmapped')
            self.assertIn('unknown_qq', res['contract_notes']['unmapped_contract_fields'])
            self.assertEqual(res['artifacts']['library_dir'], 'library')
            self.assertEqual(res['aliases'], {})
            self.assertEqual(res['version_notes'], case['version_notes'])
            self.assertEqual(res['administrative_notes'], {})
            vp = run_cli('verify', cp, out)
            self.assertEqual(vp.returncode, 0, vp.stderr + vp.stdout)

    def test_26_output_artifacts_and_compressed_late_pdf_metadata(self):
        import zlib
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            root = td / 'pdfcase'
            info_stream = zlib.compress(b'1 0 obj\n<< /Title (Hidden Info Title) /Author (Zed Young) >>\nendobj\n')
            content_stream = zlib.compress(b'BT /F1 12 Tf (Luminescence of perovskite films) Tj ET')
            xmp = ('<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF><rdf:Description>'
                   '<dc:subject><rdf:Bag><rdf:li>catalysis</rdf:li></rdf:Bag></dc:subject>'
                   '<prism:doi>10.1000/LATE.1</prism:doi>'
                   '</rdf:Description></rdf:RDF></x:xmpmeta>').encode('utf-8')
            pdf = (b'%PDF-1.5\n' + b'%' + b'x' * 700000 + b'\n'
                   b'2 0 obj\n<< /Filter /FlateDecode >>\nstream\n' + info_stream + b'\nendstream\nendobj\n'
                   b'3 0 obj\n<< /Filter /FlateDecode >>\nstream\n' + content_stream + b'\nendstream\nendobj\n'
                   b'4 0 obj\n<< /Type /Metadata >>\nstream\n' + xmp + b'\nendstream\nendobj\n%%EOF\n')
            cp = write_case(root, {'case_id': 'PDF-1', 'files': ['deep/scan.pdf'],
                                   'output_contract': {'fields': ['case_id', 'library', 'artifacts']}}, {'deep/scan.pdf': pdf})
            outdir = td / 'work' / 'library'
            result_p = td / 'final' / 'result.json'
            report_p = td / 'work' / 'verify-report.json'
            cp_run = run_cli('run', '--case', cp, '--outdir', outdir, '--result', result_p, '--report', report_p)
            self.assertEqual(cp_run.returncode, 0, cp_run.stderr + cp_run.stdout)
            stdout = json.loads(cp_run.stdout)
            self.assertTrue(stdout['verify_ok'])
            self.assertIn('artifact_files', stdout)
            for name in ('manifest.json', 'operations.jsonl', 'rollback.json', 'rules.snapshot.json'):
                self.assertEqual((td / 'final' / name).read_bytes(), (outdir / name).read_bytes(), name)
            res = json.loads(result_p.read_text('utf-8'))
            self.assertEqual(res['case_id'], 'PDF-1')
            self.assertEqual(res['artifacts']['library_dir'], 'library')
            self.assertEqual(res['task_context']['characters'], 0)
            self.assertIsNone(res['task_context']['source'])
            item = by_path(res)['deep/scan.pdf']
            self.assertEqual(item['text_source'], 'pdf_stream')
            self.assertEqual(item['metadata']['title'], 'Hidden Info Title')
            self.assertEqual(item['metadata']['authors'], ['Zed Young'])
            self.assertEqual(item['metadata']['doi'], '10.1000/late.1')
            self.assertIn('catalysis', item['metadata']['keywords'])
            self.assertIn('perovskite', item['metadata']['abstract'] if item['metadata'].get('abstract') else 'Luminescence of perovskite films')
            rep = json.loads(report_p.read_text('utf-8'))
            self.assertTrue(rep['ok'])
    def test_27_pdf_cmap_list_case_workorder_aliases_queries_and_derived_files(self):
        import zlib
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            head = 'Title: Graph Network Catalysis Study'
            bf = []
            codes = []
            for i, ch in enumerate(head):
                code = 0x0100 + i
                bf.append('<%04X> <%04X>' % (code, ord(ch)))
                codes.append('%04X' % code)
            cmap = ('/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n'
                    '1 begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n'
                    + str(len(bf)) + ' beginbfchar\n' + '\n'.join(bf) + '\nendbfchar\n'
                    '1 beginbfrange\n<0001> <0004> <0041>\nendbfrange\n'
                    'endcmap\nend end\n').encode('ascii')
            content = ('BT /F1 12 Tf <' + ('0001000200030004' * 8) + '> Tj 0 -14 Td <'
                       + ''.join(codes) + '> Tj ET').encode('ascii')
            pdf = (b'%PDF-1.5\n'
                   b'1 0 obj\n<< /Filter /FlateDecode >>\nstream\n' + zlib.compress(cmap) + b'\nendstream\nendobj\n'
                   b'2 0 obj\n<< /Filter /FlateDecode >>\nstream\n' + zlib.compress(content) + b'\nendstream\nendobj\n%%EOF\n')
            lroot = td / 'listcase'
            write_case(lroot, ['papers/scan-cid.pdf', 'notes.txt'],
                       {'papers/scan-cid.pdf': pdf, 'notes.txt': 'Reading note without fields.\n'})
            lout = td / 'listwork' / 'library'
            lres_p = td / 'listfinal' / 'result.json'
            lrep_p = td / 'listwork' / 'verify-report.json'
            cp = run_cli('run', '--case', lroot / 'case.json', '--outdir', lout, '--result', lres_p, '--report', lrep_p, '--rules', SKILL_DIR / 'assets' / 'example_rules.json')
            self.assertEqual(cp.returncode, 0, cp.stderr + cp.stdout)
            stdout = json.loads(cp.stdout)
            self.assertTrue(stdout['verify_ok'])
            for name in ('index.json', 'inventory.json', 'versions.json', 'recovery_log.json'):
                self.assertIn(name, stdout['artifact_files'])
                self.assertTrue((lout / name).is_file(), name)
                self.assertEqual((lout / name).read_bytes(), (td / 'listfinal' / name).read_bytes(), name)
            lres = json.loads(lres_p.read_text('utf-8'))
            self.assertEqual(lres['case_id'], 'case')
            litems = by_path(lres)
            scan = litems['papers/scan-cid.pdf']
            self.assertEqual(scan['text_source'], 'pdf_stream')
            self.assertEqual(scan['metadata']['title'], 'Graph Network Catalysis Study')
            self.assertNotIn('no_text_layer', scan['warnings'])
            self.assertEqual(scan['aliases'], [])
            self.assertEqual(lres['topics'].get('catalysis'), [scan['id']])
            self.assertEqual(lres['topics'].get('general'), [litems['notes.txt']['id']])
            self.assertIn('catalysis', scan['tags'])
            self.assertEqual(lres['artifacts']['index_json'], 'index.json')
            self.assertEqual(lres['artifacts']['recovery_log_json'], 'recovery_log.json')
            self.assertEqual(json.loads((lout / 'index.json').read_text('utf-8')), lres['index'])
            self.assertEqual(json.loads((lout / 'inventory.json').read_text('utf-8')), lres['inventory'])
            self.assertEqual(json.loads((lout / 'versions.json').read_text('utf-8')), lres['versions'])
            self.assertEqual(json.loads((lout / 'recovery_log.json').read_text('utf-8')), lres['recovery_log'])
            rroot = td / 'richcase'
            files = {
                'preprint-old.txt': 'Title: Quantum Catalysis Networks\nAuthors: Alice Smith\nYear: 2020\nJournal: arXiv\nDOI: 10.1000/q.1\nKeywords: catalysis; quantum\n',
                'published-new.txt': 'Title: Quantum Catalysis Networks\nAuthors: Alice Smith\nYear: 2022\nJournal: Nature Catalysis\nDOI: 10.1000/q.2\nKeywords: catalysis; quantum\n',
                'plain.txt': 'Plain reading notes without structured fields.\n',
            }
            case = {
                'case_id': 'R4-1',
                'files': sorted(files),
                'administrative_version_notes': ['The older arXiv record of Quantum Catalysis Networks is the preprint version of the published article.'],
                'metadata': {'preprint-old.txt': {'title': 'Quantum Catalysis Networks'}, 'published-new.txt': {'title': 'Quantum Catalysis Networks'}},
                'old_names': {'published-new.txt': 'legacy-published-v2.txt'},
                'workorder': {'instructions': 'Repair the research library and answer the follow-up questions.',
                              'questions': ['Which item is the preprint version of the quantum catalysis paper?', 'Where is the legacy published file?']},
                'name_template': '{first_author}_{year}_{short_title}',
                'dir_template': '{topic}/{kind}',
                'rules': {'topics': {'catalysis': ['catalysis', 'quantum']}, 'tag_synonyms': {'qcat': 'catalysis'}},
                'output_contract': {'fields': ['case_id', 'files', 'topic_index', 'renamed_files', 'question_answers', 'organized_library', 'unknown_zzz']},
            }
            cp2 = write_case(rroot, case, files)
            out2 = td / 'richout'
            res = apply_ok(self, cp2, out2)
            ritems = by_path(res)
            pre = ritems['preprint-old.txt']
            pub = ritems['published-new.txt']
            plain = ritems['plain.txt']
            self.assertEqual(pre['status'], 'archived_version')
            self.assertEqual(pre['related_to'], pub['id'])
            self.assertEqual(pub['status'], 'canonical')
            self.assertTrue(any('note_relation' in n for n in pre['entry_notes']))
            self.assertEqual(pub['aliases'], ['legacy-published-v2.txt'])
            self.assertIn('alias: legacy-published-v2.txt', pub['entry_notes'])
            self.assertEqual(res['task_context']['source'], 'case.workorder.instructions')
            self.assertEqual(res['task_context']['template_hints']['name_template'], '{first_author}_{year}_{short_title}')
            self.assertEqual(res['task_context']['template_hints']['dir_template'], '{topic}/{kind}')
            self.assertTrue(pub['organized_path'].startswith('catalysis/article/smith_2022_'), pub['organized_path'])
            q1, q2 = res['query_results']
            self.assertEqual(q1['status'], 'matched')
            self.assertTrue(q1['answer'].startswith('Top match '))
            self.assertIn('; stored at ', q2['answer'])
            self.assertEqual(q2['matches'][0]['id'], pub['id'])
            self.assertEqual(q2['top_match']['path'], pub['final_path'])
            self.assertIn('DOI 10.1000/q.2', q2['answer'])
            self.assertEqual(q2['top_match']['doi'], '10.1000/q.2')
            cov = res['contract_coverage']
            self.assertEqual(cov['topic_index'], 'aliased_from:topics')
            self.assertEqual(cov['renamed_files'], 'aliased_from:path_changes')
            self.assertEqual(cov['question_answers'], 'aliased_from:query_results')
            self.assertEqual(cov['organized_library'], 'aliased_from:library')
            self.assertIsNone(res['unknown_zzz'])
            self.assertEqual(res['topic_index'], res['topics'])
            self.assertEqual(res['topics'].get('catalysis'), sorted([pre['id'], pub['id']]))
            self.assertEqual(res['topics'].get('general'), [plain['id']])
            self.assertEqual(res['renamed_files'], res['path_changes'])
            for nm in ('index.json', 'inventory.json', 'versions.json', 'recovery_log.json'):
                self.assertTrue((out2 / nm).is_file(), nm)
            self.assertEqual(json.loads((out2 / 'versions.json').read_text('utf-8')), res['versions'])
            vp = run_cli('verify', cp2, out2)
            self.assertEqual(vp.returncode, 0, vp.stderr + vp.stdout)


    def test_28_multifont_cmap_negated_note_and_single_token_template(self):
        sys.path.insert(0, str(SKILL_DIR / 'scripts'))
        import lc_core
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            cmap_a = ('1 begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n'
                      '2 beginbfchar\n<0001> <0041>\n<0002> <0042>\nendbfchar\n').encode('ascii')
            cmap_b = ('1 begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n'
                      '2 beginbfchar\n<0001> <0058>\n<0002> <0059>\nendbfchar\n').encode('ascii')
            content = b'BT /F1 12 Tf <00010002> Tj ET'
            pdf_amb = (b'%PDF-1.5\n'
                       b'1 0 obj\n<< >>\nstream\n' + cmap_a + b'\nendstream\nendobj\n'
                       b'2 0 obj\n<< >>\nstream\n' + cmap_b + b'\nendstream\nendobj\n'
                       b'3 0 obj\n<< >>\nstream\n' + content + b'\nendstream\nendobj\n%%EOF\n')
            info = lc_core.extract_pdf(pdf_amb)
            self.assertNotIn('AB', info['text'])
            self.assertNotIn('XY', info['text'])
            self.assertTrue(info['text_layer_missing'])
            pdf_one = (b'%PDF-1.5\n1 0 obj\n<< >>\nstream\n' + cmap_a + b'\nendstream\nendobj\n'
                       b'2 0 obj\n<< >>\nstream\n' + content + b'\nendstream\nendobj\n%%EOF\n')
            self.assertEqual(lc_core.extract_pdf(pdf_one)['text'], 'AB')
            ascii_pdf = lc_core.make_simple_pdf('x').replace(b'(x) Tj', b'<48656C6C6F20576F726C64> Tj')
            self.assertEqual(lc_core.extract_pdf(ascii_pdf)['text'].strip(), 'Hello World')
            cid_pdf = lc_core.make_simple_pdf('x').replace(b'(x) Tj', b'<0001000200030004> Tj')
            self.assertEqual(lc_core.extract_pdf(cid_pdf)['text'], '')
            root = td / 'neg'
            files = {
                'a-first.txt': 'Title: Ambient Pressure Synthesis of Ceramic Catalysts\nAuthors: Alice Smith\nYear: 2021\nKeywords: ceramics; catalysts\n',
                'b-second.txt': 'Title: Cryogenic Electron Microscopy of Alloy Films\nAuthors: Bob Lee\nYear: 2019\nKeywords: alloy; films\n',
            }
            case = {
                'case_id': 'T28-1',
                'files': sorted(files),
                'version_notes': ['Administrative note: Ambient Pressure Synthesis of Ceramic Catalysts and Cryogenic Electron Microscopy of Alloy Films are unrelated studies; the second is not a new version of the first.'],
                'name_template': '{year}',
                'rules': {'topics': {'materials': ['ceramics', 'catalysts', 'alloy', 'films']}},
            }
            cp = write_case(root, case, files)
            res = apply_ok(self, cp, td / 'negout')
            items = by_path(res)
            self.assertEqual(items['a-first.txt']['status'], 'canonical')
            self.assertEqual(items['b-second.txt']['status'], 'canonical')
            self.assertEqual(res['versions'], [])
            for p in res['library']:
                self.assertFalse(any('note_relation' in n for n in p['entry_notes']), p['entry_notes'])
            self.assertEqual(res['task_context']['template_hints']['name_template'], '{year}')
            self.assertEqual(items['a-first.txt']['filename'], '2021.txt')
            bad = write_case(td / 'bad-tpl', {'case_id': 'T28-2', 'files': ['a-first.txt'], 'name_template': '{bogus}'}, files)
            res2 = apply_ok(self, bad, td / 'badtplout')
            self.assertIsNone(res2['task_context']['template_hints'].get('name_template'))
            self.assertTrue(res2['library'][0]['filename'].startswith('smith-2021-'))


if __name__ == '__main__':
    unittest.main()
