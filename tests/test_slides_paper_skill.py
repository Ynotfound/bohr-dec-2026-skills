#!/usr/bin/env python3
"""Self-tests for the slides-paper skill. All fixtures are synthetic and fictional."""
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
import zipfile
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.normpath(os.path.join(HERE, '..', 'skills', 'slides-paper'))
SCRIPTS = os.path.join(SKILL, 'scripts')
ASSETS = os.path.join(SKILL, 'assets')
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import slides_paper as S
import sp_check as C
import sp_extract as E
import sp_plan as P
import sp_pptx as X

SAMPLE_CASE = os.path.join(ASSETS, 'sample_case.json')
SAMPLE_PAPER = os.path.join(ASSETS, 'sample_paper.md')
SAMPLE_TEMPLATE = os.path.join(ASSETS, 'sample_template.json')
DRIVE_RE = re.compile(r'(?<![A-Za-z0-9])[A-Za-z]:' + r'[\\/]')
BANNED = ['/' + 'home/', '/' + 'users/', '/mnt/' + 'e/', 'PRIVATE' + ' KEY', 'TOKEN' + '=', 'PASSWORD' + '=',
          'gh' + 'p_', 'github' + '_pat_']


def rj(path):
    with open(path, 'r', encoding='utf-8') as fh:
        return json.load(fh)


def wj(path, obj):
    with open(path, 'w', encoding='utf-8', newline='\n') as fh:
        json.dump(obj, fh, ensure_ascii=False)


def wt(path, text):
    with open(path, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(text)


def all_text(obj, out=None):
    if out is None:
        out = []
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            out.append(str(k))
            all_text(v, out)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            all_text(v, out)
    return out


class SlidesPaperTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='sp-test-')
        cls.demo_out = os.path.join(cls.tmp, 'demo')
        cls.res = S.run_pipeline(SAMPLE_CASE, cls.demo_out, renderer='auto')
        cls.outline = rj(os.path.join(cls.demo_out, 'outline.json'))
        cls.evmap = rj(os.path.join(cls.demo_out, 'evidence_map.json'))
        cls.index = rj(os.path.join(cls.demo_out, 'paper_index.json'))
        cls.rr = rj(os.path.join(cls.demo_out, 'render_record.json'))
        cls.deck = os.path.join(cls.demo_out, 'deck.pptx')
        cls.paper_text = E.load_paper_source(SAMPLE_PAPER)['text']

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def newdir(self, name):
        d = os.path.join(self.tmp, name)
        os.makedirs(d, exist_ok=True)
        return d

    def make_case(self, name, paper_name=None, paper_text=None, **extra):
        d = self.newdir(name)
        if paper_text is not None:
            wt(os.path.join(d, paper_name), paper_text)
        case = {'case_id': extra.pop('case_id', name)}
        if paper_name is not None:
            case['paper'] = paper_name
        case.update(extra)
        cp = os.path.join(d, 'case.json')
        wj(cp, case)
        return cp, os.path.join(d, 'out')

    def test_01_demo_complete(self):
        r = self.res
        self.assertEqual(r['status'], 'complete', r.get('status_detail'))
        v = r['verification']
        self.assertTrue(v['ok'])
        self.assertEqual((v['passed'], v['failed'], v['total']), (16, 0, 16))
        names = [d['file'] for d in r['deliverables']]
        for f in ('deck.pptx', 'outline.json', 'evidence_map.json', 'evidence_map.md', 'version_record.json',
                  'paper_index.json', 'analysis.json', 'naive_compare.json', 'render_record.json',
                  'paper_normalized.txt', 'result.json'):
            self.assertIn(f, names)
            self.assertTrue(os.path.isfile(os.path.join(self.demo_out, f)), f)
        on_disk = rj(os.path.join(self.demo_out, 'result.json'))
        self.assertEqual(on_disk['case_id'], 'synthetic-slides-001')
        rr = r['render_record']
        pv = rr['previews'] or {}
        self.assertIn(rr['mode'], ('office_pdf', 'builtin_pdf', 'html_fallback'))
        self.assertTrue(os.path.isfile(os.path.join(self.demo_out, 'preview.pdf')))
        if rr['mode'] == 'office_pdf':
            self.assertTrue(rr['is_office_render'])
            self.assertIn('preview.pdf', names)
        elif rr['mode'] == 'builtin_pdf':
            self.assertFalse(rr['is_office_render'])
            self.assertIn('preview.pdf', names)
            self.assertTrue(any('not a Microsoft Office render' in n for n in rr.get('notes', [])))
            self.assertTrue(C.sp_pdf.validate_pdf(os.path.join(self.demo_out, 'preview.pdf'),
                                                 expected_pages=len(self.outline['pages']))['ok'])
        else:
            self.assertFalse(rr['is_office_render'])
            self.assertEqual(pv.get('html_fallback'), 'preview.html')
            self.assertIn('preview.html', names)
            self.assertTrue(os.path.isfile(os.path.join(self.demo_out, 'preview.html')))

    def test_02_pptx_package_valid(self):
        with zipfile.ZipFile(self.deck) as z:
            self.assertIsNone(z.testzip())
            names = z.namelist()
            self.assertIn('[Content_Types].xml', names)
            self.assertEqual(len(names), len(set(names)))
            for n in names:
                self.assertTrue(n.endswith('.xml') or n.endswith('.rels'), n)
                ET.fromstring(z.read(n))
                self.assertEqual(z.getinfo(n).date_time, (2026, 1, 1, 0, 0, 0))
            slides = [n for n in names if re.match(r'ppt/slides/slide\d+\.xml$', n)]
            notes = [n for n in names if re.match(r'ppt/notesSlides/notesSlide\d+\.xml$', n)]
            self.assertEqual(len(slides), len(self.outline['pages']))
            self.assertEqual(len(notes), len(self.outline['pages']))
            ct = z.read('[Content_Types].xml').decode('utf-8')
            self.assertIn('presentationml.slide+xml', ct)
            self.assertIn('presentationml.notesSlide+xml', ct)
            for n in names:
                if not n.endswith('.rels'):
                    continue
                base = '' if n == '_rels/.rels' else n.split('/_rels/')[0]
                for rel in ET.fromstring(z.read(n)):
                    if rel.get('TargetMode') == 'External':
                        continue
                    tgt = os.path.normpath(os.path.join(base, rel.get('Target'))).replace('\\', '/')
                    self.assertIn(tgt, names, n + ' -> ' + rel.get('Target'))

    def test_03_deterministic_bytes(self):
        out2 = os.path.join(self.newdir('det'), 'out')
        res2 = S.run_pipeline(SAMPLE_CASE, out2, renderer='none')
        self.assertTrue(res2['verification']['ok'], res2['verification'].get('failures'))
        for fn in ('deck.pptx', 'outline.json', 'evidence_map.json', 'paper_index.json', 'analysis.json',
                   'naive_compare.json', 'paper_normalized.txt'):
            with open(os.path.join(self.demo_out, fn), 'rb') as a, open(os.path.join(out2, fn), 'rb') as b:
                self.assertEqual(a.read(), b.read(), fn)

    def test_04_evidence_spans_and_quotes(self):
        paras = {p['id']: p for p in self.index['paragraphs']}
        checked = 0
        for pg in self.outline['pages']:
            srcs = []
            if pg.get('claim_source'):
                srcs.append(pg['claim_source'])
            srcs += [b['source'] for b in pg.get('bullets', []) if b.get('source')]
            for src in srcs:
                p = paras[src['para_id']]
                a, b = src['span']
                self.assertTrue(p['start'] <= a <= b <= p['end'], (pg['id'], src['para_id'], src['span']))
                self.assertIn(src['quote'], self.paper_text)
                self.assertIn(src['quote'], self.paper_text[a:b])
                checked += 1
        self.assertGreaterEqual(checked, 10)
        audit = self.evmap['audit']
        self.assertEqual(audit['pages_total'], 10)
        self.assertEqual(audit['numbers_on_pages'], audit['numbers_traced'])
        self.assertEqual(audit['evidence_refs'], self.res['metrics']['evidence_refs'])
        self.assertEqual(audit['quotes_recorded'], self.res['metrics']['quotes_linked'])

    def test_05_schematic_guard(self):
        figs = self.index['figures_tables']
        self.assertEqual(figs['fig:1']['kind'], 'schematic')
        self.assertEqual(figs['fig:2']['kind'], 'data')
        self.assertEqual(figs['table:1']['kind'], 'data')
        for pg in self.outline['pages']:
            for ev in pg.get('evidence', []):
                if ev.get('key') == 'fig:1':
                    self.assertIn(ev.get('role'), ('method_illustration', 'index'), pg['id'])
                    self.assertNotIn('claim', ev.get('used_for', []))
        method = [p for p in self.outline['pages'] if p['kind'] == 'method'][0]
        self.assertTrue(any(w.startswith('schematic_illustration') for w in method.get('warnings', [])))
        self.assertTrue(any(b.get('meta') for b in method['bullets']))
        self.assertEqual(self.res['metrics']['schematic_misuse'], 0)
        risks = self.res['analysis']['risks']
        self.assertTrue(any(r.get('code') == 'schematic_item' and r.get('key') == 'fig:1' for r in risks))
        self.assertTrue(any(r.get('code') == 'supplementary_ref' and 'S2' in str(r.get('label')) for r in risks))

    def test_06_density_budget_notes(self):
        m = self.res['metrics']
        self.assertEqual(m['slides_over_budget'], 0)
        self.assertEqual(m['density_violations'], 0)
        self.assertEqual(m['notes_missing'], 0)
        self.assertEqual(m['notes_duplicate'], 0)
        self.assertEqual(m['pages'], 10)
        self.assertLessEqual(m['pages'], m['budget'])
        dens = self.outline['density']
        tpl_d = self.rr['template']['density']
        for k in ('max_title_units', 'max_claim_units', 'max_bullet_units', 'max_bullets', 'notes_min_chars', 'notes_max_trigram_dup'):
            self.assertEqual(dens[k], tpl_d[k])
        notes = []
        for pg in self.outline['pages']:
            self.assertLessEqual(E.display_units(pg['title']), dens['max_title_units'])
            self.assertLessEqual(len(pg['bullets']), dens['max_bullets'])
            self.assertGreaterEqual(pg['notes_stats']['chars'], dens['notes_min_chars'])
            self.assertLessEqual(pg['notes_stats']['trigram_dup'], dens['notes_max_trigram_dup'])
            self.assertTrue(pg['notes_parts'].get('explain'))
            self.assertIn('%d/10' % pg['index'], pg['footer'])
            notes.append(pg['notes'])
        self.assertEqual(len(set(notes)), len(notes))

    def test_07_naive_baseline_worse(self):
        ours = self.res['naive_comparison']['ours']
        naive = self.res['naive_comparison']['naive']
        self.assertEqual(ours['schema'], 'slides-paper.metrics/1')
        self.assertGreater(naive['density_violations'], ours['density_violations'])
        self.assertEqual(naive['evidence_refs'], 0)
        self.assertEqual(naive['quotes_linked'], 0)
        self.assertGreater(naive['notes_duplicate'], ours['notes_duplicate'])
        self.assertGreater(ours['trace_rate'], naive['trace_rate'])
        self.assertGreater(ours['quotes_linked'], 0)

    def test_08_constraints_override_and_truncation(self):
        d = self.newdir('short')
        cp = os.path.join(d, 'case.json')
        wj(cp, {'case_id': 'short-case', 'paper': SAMPLE_PAPER, 'template': SAMPLE_TEMPLATE, 'constraints': {'minutes': 10}})
        out = os.path.join(d, 'out')
        res = S.run_pipeline(cp, out, overrides={'minutes': 5, 'max_slides': 6}, renderer='none')
        o = rj(os.path.join(out, 'outline.json'))
        self.assertLessEqual(len(o['pages']), 6)
        self.assertEqual(o['constraints']['budget'], 6)
        self.assertTrue(res['verification']['ok'], res['verification'].get('failures'))
        self.assertTrue(o.get('dropped_pages'))
        codes = [u['code'] for u in res['uncertainty']]
        self.assertIn('slide_budget_truncation', codes)

    def test_09_bad_inputs_are_graceful(self):
        d = self.newdir('bad')
        r1 = S.run_pipeline(os.path.join(d, 'nope.json'), os.path.join(d, 'o1'), renderer='none')
        self.assertEqual(r1['status'], 'needs_input')
        self.assertEqual(r1['error']['code'], 'case_missing')
        self.assertTrue(os.path.isfile(os.path.join(d, 'o1', 'result.json')))
        bad = os.path.join(d, 'bad.json')
        wt(bad, '{not json')
        r2 = S.run_pipeline(bad, os.path.join(d, 'o2'), renderer='none')
        self.assertEqual((r2['status'], r2['error']['code']), ('needs_input', 'case_invalid_json'))
        cp, out = self.make_case('emptypaper', 'empty.md', '   \n\n')
        r3 = S.run_pipeline(cp, out, renderer='none')
        self.assertEqual((r3['status'], r3['error']['code']), ('needs_input', 'paper_empty'))
        rd = rj(os.path.join(out, 'result.json'))
        self.assertEqual(rd['status'], 'needs_input')
        self.assertIn('paper_empty', [u['code'] for u in rd['uncertainty']])
        cp4, out4 = self.make_case('bin', 'data.bin', None)
        with open(os.path.join(os.path.dirname(cp4), 'data.bin'), 'wb') as fh:
            fh.write(b'\x00\x01\x02binary' * 10)
        r4 = S.run_pipeline(cp4, out4, renderer='none')
        self.assertEqual((r4['status'], r4['error']['code']), ('needs_input', 'binary_input'))

    def test_10_missing_paper_and_template(self):
        cp, out = self.make_case('nopaper', 'ghost.md', None)
        r = S.run_pipeline(cp, out, renderer='none')
        self.assertEqual((r['status'], r['error']['code']), ('needs_input', 'paper_missing'))
        cp2, out2 = self.make_case('notpl', 'p.md', '# T\n\nSome text with 42 units.\n\n## Conclusion\n\nWe conclude 42 units work.\n',
                                   template='ghost_template.json')
        r2 = S.run_pipeline(cp2, out2, renderer='none')
        self.assertIn(r2['status'], ('partial', 'complete'), r2.get('status_detail'))
        self.assertTrue(r2['verification']['ok'], r2['verification'].get('failures'))
        self.assertIn('template_missing', [u['code'] for u in r2['uncertainty']])
        self.assertIn('template_json_missing_fallback', [c['code'] for c in r2['changes']])
        self.assertEqual(r2['render_record']['template_mode'], 'synthetic')

    def test_11_paper_formats(self):
        cp, out = self.make_case('tex', 'paper.tex', paper_tex(EN_SECS))
        r = S.run_pipeline(cp, out, renderer='none')
        self.assertIn(r['status'], ('complete', 'partial'), r.get('status_detail'))
        self.assertTrue(r['verification']['ok'], r['verification'].get('failures'))
        self.assertEqual(rj(os.path.join(out, 'paper_index.json'))['source']['parse_mode'], 'latex')
        self.assertGreaterEqual(len(r['slide_outline']['pages']), 3)
        cp2, out2 = self.make_case('txt', 'paper.txt', paper_txt(EN_SECS))
        r2 = S.run_pipeline(cp2, out2, renderer='none')
        self.assertIn(r2['status'], ('complete', 'partial'), r2.get('status_detail'))
        self.assertTrue(r2['verification']['ok'], r2['verification'].get('failures'))
        self.assertEqual(rj(os.path.join(out2, 'paper_index.json'))['source']['parse_mode'], 'text')
        cp3, out3 = self.make_case('jsonp', 'paper.json', json.dumps({'text': paper_md(EN_SECS)}))
        r3 = S.run_pipeline(cp3, out3, renderer='none')
        self.assertIn(r3['status'], ('complete', 'partial'), r3.get('status_detail'))
        self.assertTrue(r3['verification']['ok'], r3['verification'].get('failures'))
        self.assertEqual(rj(os.path.join(out3, 'paper_index.json'))['source']['parse_mode'], 'json')

    def test_12_zh_paper(self):
        cp, out = self.make_case('zh', 'paper.md', paper_md(ZH_SECS))
        r = S.run_pipeline(cp, out, renderer='none')
        o = rj(os.path.join(out, 'outline.json'))
        self.assertEqual(o['language'], 'zh')
        self.assertIn(r['status'], ('complete', 'partial'), r.get('status_detail'))
        self.assertTrue(r['verification']['ok'], r['verification'].get('failures'))
        self.assertGreaterEqual(len(o['pages']), 4)
        zh_pages = [p for p in o['pages'] if re.search(r'[\u4e00-\u9fff]', p['title'] or '')]
        self.assertGreaterEqual(len(zh_pages), 2)
        self.assertTrue(any(re.search(r'[\u4e00-\u9fff]', p['notes']) for p in o['pages']))

    def test_13_template_pptx_adaptation(self):
        d = self.newdir('adapt')
        cp = os.path.join(d, 'case.json')
        wj(cp, {'case_id': 'adapt', 'paper': SAMPLE_PAPER, 'template': SAMPLE_TEMPLATE, 'template_pptx': self.deck})
        out = os.path.join(d, 'out')
        res = S.run_pipeline(cp, out, renderer='none')
        self.assertIn(res['status'], ('complete', 'partial'), res.get('status_detail'))
        self.assertTrue(res['verification']['ok'], res['verification'].get('failures'))
        codes = [c['code'] for c in res['changes']]
        self.assertIn('template_pptx_adapted', codes)
        self.assertIn('template_pptx_preserved', codes)
        rr = rj(os.path.join(out, 'render_record.json'))
        self.assertEqual(rr['template']['source_kind'], 'pptx-baseline')
        self.assertTrue(rr['template'].get('baseline'))
        self.assertGreaterEqual(len(rr['template']['baseline'].get('layout_names') or []), 1)
        rp = rr['pptx']
        self.assertEqual(rp['template_mode'], 'preserved')
        self.assertTrue(str(rp.get('preserved_theme') or '').startswith('ppt/theme/'))
        self.assertGreaterEqual(rp.get('layout_parts_count') or 0, 1)
        bad = os.path.join(d, 'junk.pptx')
        wt(bad, 'not a zip')
        cp2 = os.path.join(d, 'case2.json')
        wj(cp2, {'case_id': 'adapt-bad', 'paper': SAMPLE_PAPER, 'template': SAMPLE_TEMPLATE, 'template_pptx': bad})
        res2 = S.run_pipeline(cp2, os.path.join(d, 'out2'), renderer='none')
        codes = [u['code'] for u in res2['uncertainty']]
        self.assertTrue(any(c.startswith('pptx_') or c.startswith('baseline') for c in codes), codes)
        self.assertIn('template_pptx_fallback', [c['code'] for c in res2['changes']])
        self.assertTrue(res2['verification']['ok'], res2['verification'].get('failures'))

    def test_14_template_gaps_and_font_risk(self):
        d = self.newdir('tplgap')
        tpl = rj(SAMPLE_TEMPLATE)
        tpl['fonts'] = {k: 'Comic Sans MS' for k in tpl['fonts']}
        tpl['placeholders'].pop('footer', None)
        tpl['required_placeholders'] = ['title', 'body', 'footer']
        cp = os.path.join(d, 'case.json')
        wj(cp, {'case_id': 'tplgap', 'paper': SAMPLE_PAPER, 'template': tpl})
        out = os.path.join(d, 'out')
        res = S.run_pipeline(cp, out, renderer='none')
        self.assertEqual(res['status'], 'partial')
        codes = [u['code'] for u in res['uncertainty']]
        self.assertIn('font_substitution_risk', codes)
        self.assertTrue(any(u['code'] == 'placeholder_missing' and 'footer' in u['detail'] for u in res['uncertainty']))
        self.assertEqual(res['template']['font_substitution_risk'], 'high')
        self.assertIn('Comic Sans MS', res['template']['font_risky'])
        self.assertTrue(res['template']['gaps'])
        self.assertIn('template_gaps', res['status_detail']['degradations'])
        self.assertTrue(res['verification']['ok'], res['verification'].get('failures'))

    def test_15_verify_tamper_detection(self):
        d = os.path.join(self.newdir('tamper'), 'copy')
        shutil.copytree(self.demo_out, d, ignore=shutil.ignore_patterns('result.json'))
        self.assertTrue(S.verify_dir(d)['ok'], S.verify_dir(d).get('failures'))
        with open(os.path.join(d, 'deck.pptx'), 'wb') as fh:
            fh.write(b'PKbroken-not-a-zip')
        v = S.verify_dir(d)
        self.assertFalse(v['ok'])
        self.assertIn('V01', [c['id'] for c in v['checks'] if c['status'] == 'fail'])
        shutil.copyfile(self.deck, os.path.join(d, 'deck.pptx'))
        o = rj(os.path.join(d, 'outline.json'))
        for pg in o['pages']:
            if pg.get('claim_source'):
                pg['claim_source']['quote'] = 'A fabricated sentence that is not in the paper.'
                pg['claim_source']['span'] = [0, 10]
                break
        wj(os.path.join(d, 'outline.json'), o)
        v2 = S.verify_dir(d)
        self.assertFalse(v2['ok'])
        self.assertIn('V05', [c['id'] for c in v2['checks'] if c['status'] == 'fail'])
        shutil.copyfile(os.path.join(self.demo_out, 'outline.json'), os.path.join(d, 'outline.json'))
        vr = rj(os.path.join(d, 'version_record.json'))
        vr['outputs']['deck.pptx']['sha256'] = '0' * 64
        wj(os.path.join(d, 'version_record.json'), vr)
        v3 = S.verify_dir(d)
        self.assertFalse(v3['ok'])
        self.assertIn('V15', [c['id'] for c in v3['checks'] if c['status'] == 'fail'])

    def test_16_output_contract_alias_and_unmapped(self):
        d = self.newdir('contract')
        cp = os.path.join(d, 'case.json')
        wj(cp, {'case_id': 'contract', 'paper': SAMPLE_PAPER, 'template': SAMPLE_TEMPLATE,
                'output_contract': {'required_fields': ['case_id', 'status', 'outline', 'compare', 'custom_xyz'], 'format_note': 'keep-me'}})
        out = os.path.join(d, 'out')
        res = S.run_pipeline(cp, out, renderer='none')
        self.assertEqual(res['format_note'], 'keep-me')
        self.assertEqual(res['outline']['file'], 'outline.json')
        self.assertEqual(res['compare']['file'], 'naive_compare.json')
        self.assertIsNone(res['custom_xyz'])
        rep = res['output_contract_report']
        self.assertEqual(rep['unmapped'], ['custom_xyz'])
        self.assertFalse(rep['all_present'])
        self.assertIn('format_note', rep['preserved_contract_keys'])
        self.assertTrue(any(u['code'] == 'contract_field_unmapped' for u in res['uncertainty']))
        self.assertEqual(res['status'], 'complete')

    def test_17_outputs_have_no_private_paths(self):
        names = ['result.json', 'outline.json', 'evidence_map.json', 'evidence_map.md', 'version_record.json',
                 'paper_index.json', 'analysis.json', 'naive_compare.json', 'render_record.json',
                 'paper_normalized.txt']
        if os.path.isfile(os.path.join(self.demo_out, 'preview.html')):
            names.append('preview.html')
        for fn in names:
            p = os.path.join(self.demo_out, fn)
            self.assertTrue(os.path.isfile(p), fn)
            with open(p, 'r', encoding='utf-8') as fh:
                blob = fh.read()
            self.assertIsNone(DRIVE_RE.search(blob), fn)
            for frag in BANNED:
                self.assertNotIn(frag, blob, fn + ' contains forbidden fragment')
        with zipfile.ZipFile(self.deck) as z:
            for n in z.namelist():
                blob = z.read(n).decode('utf-8')
                self.assertIsNone(DRIVE_RE.search(blob), n)
                for frag in BANNED:
                    self.assertNotIn(frag, blob, n)

    def test_18_cli_inspect_verify(self):
        import contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = S.main(['inspect', '--paper', SAMPLE_PAPER])
        self.assertEqual(code, 0)
        out = json.loads(buf.getvalue())
        self.assertTrue(out['ok'])
        self.assertIn('fig:1', [f['key'] for f in out['figures_tables']])
        self.assertEqual(out['mainline_gaps'], [])
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = S.main(['verify', '--dir', self.demo_out])
        self.assertEqual(code, 0, buf.getvalue()[:600])
        self.assertTrue(json.loads(buf.getvalue())['ok'])
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = S.main(['version'])
        self.assertEqual(code, 0)
        self.assertIn('slides-paper/', buf.getvalue())
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = S.main(['run'])
        self.assertEqual(code, 2)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = S.main(['inspect', '--paper', os.path.join(self.tmp, 'no-such.md')])
        self.assertEqual(code, 2)
        self.assertFalse(json.loads(buf.getvalue())['ok'])

    def test_19_numeric_traceability(self):
        m = self.res['metrics']
        self.assertEqual(m['numeric_claims_checked'], m['numeric_claims_traced'])
        self.assertGreaterEqual(m['numeric_claims_checked'], 10)
        self.assertEqual(m['trace_rate'], 1.0)
        kq = self.res['analysis']['key_quantities']
        self.assertTrue(any(str(q.get('value')) == '312' for q in kq))
        self.assertTrue(all(isinstance(q.get('unit'), str) for q in kq))
        self.assertTrue(any('mah' in q['unit'] for q in kq))

    def test_20_notes_parts_and_pptx_inspect(self):
        for pg in self.outline['pages']:
            parts = pg['notes_parts']
            self.assertTrue(parts.get('transition'))
            self.assertTrue(parts.get('explain'))
            self.assertTrue(parts.get('qa'))
            self.assertEqual(pg['notes'], parts['transition'] + '\n' + parts['explain'] + '\n' + parts['qa'])
        insp = C.inspect_pptx(self.deck, self.outline)
        self.assertTrue(insp['zip_ok'])
        self.assertEqual(insp['slides'], 10)
        self.assertEqual(insp['notes_slides'], 10)
        self.assertEqual(insp['issues'], [])

    def test_21_analysis_and_mainline(self):
        self.assertEqual(self.res['mainline']['roles_found'], 6)
        self.assertEqual(self.res['mainline']['gaps'], [])
        adm = rj(os.path.join(self.demo_out, 'analysis.json'))
        self.assertTrue(adm.get('evidence_profile'))
        self.assertTrue(isinstance(adm.get('key_quantities'), list))
        self.assertTrue(any(r.get('code') == 'schematic_item' for r in adm.get('risks') or []))
        self.assertEqual(self.res['analysis']['file'], 'analysis.json')
        self.assertEqual(self.res['sources']['paper']['parse_mode'], 'markdown')
        self.assertEqual(self.res['sources']['template']['source_kind'], 'json')


    def test_22_task_md_slide_targets(self):
        def md():
            return ('# Salt-Templated Carbon Electrodes for Low-Temperature Sodium Storage\n\n'
                    'Alice Zhang, Bob Li\n\n'
                    + '\n\n'.join('## %s\n\n%s' % (h, b) for h, b in EN_SECS) + '\n')
        cp, out = self.make_case('target8', 'paper.md', md(), template=SAMPLE_TEMPLATE)
        wt(os.path.join(os.path.dirname(cp), 'task.md'), '目标：固定为 8 页。听众：研究生。')
        r = S.run_pipeline(cp, out, renderer='none')
        self.assertEqual(r['status'], 'complete', r.get('status_detail'))
        self.assertTrue(r['verification']['ok'], r['verification'].get('failures'))
        so = r['slide_outline']
        self.assertEqual(so['target_slides'], 8)
        self.assertEqual(len(so['pages']), 8)
        self.assertTrue(so['slide_count_satisfied'])
        self.assertEqual(so['constraint_sources']['target_slides'], 'task_md')
        self.assertIn('研究生', so['audience'])
        o = rj(os.path.join(out, 'outline.json'))
        self.assertEqual(o['constraints']['budget'], 8)
        self.assertEqual(o['constraints']['target_slides'], 8)
        idx = rj(os.path.join(out, 'paper_index.json'))
        self.assertEqual(idx.get('authors'), 'Alice Zhang, Bob Li')
        cp2, out2 = self.make_case('target12', None, None, paper=SAMPLE_PAPER, template=SAMPLE_TEMPLATE)
        wt(os.path.join(os.path.dirname(cp2), 'task.md'),
           'The talk must contain exactly 12 slides. Audience: graduate students.\n')
        r2 = S.run_pipeline(cp2, out2, renderer='none')
        so2 = r2['slide_outline']
        self.assertEqual(len(so2['pages']), 12)
        self.assertEqual(so2['target_slides'], 12)
        self.assertTrue(so2['slide_count_satisfied'])
        self.assertEqual(so2['constraint_sources']['target_slides'], 'task_md')
        kinds = [p['kind'] for p in so2['pages']]
        self.assertEqual(kinds[0], 'title')
        self.assertIn('agenda', kinds)
        self.assertTrue(r2['verification']['ok'], r2['verification'].get('failures'))

    def test_23_preview_modes_builtin_and_html(self):
        d = self.newdir('preview')
        cp = os.path.join(d, 'case.json')
        wj(cp, {'case_id': 'preview', 'paper': SAMPLE_PAPER, 'template': SAMPLE_TEMPLATE})
        out_b = os.path.join(d, 'builtin')
        r = S.run_pipeline(cp, out_b, renderer='builtin')
        rr = r['render_record']
        self.assertEqual(rr['mode'], 'builtin_pdf')
        self.assertFalse(rr['is_office_render'])
        self.assertIn('preview.pdf', [x['file'] for x in r['deliverables']])
        pdf = os.path.join(out_b, 'preview.pdf')
        self.assertTrue(os.path.isfile(pdf))
        v = C.sp_pdf.validate_pdf(pdf, expected_pages=len(r['slide_outline']['pages']))
        self.assertTrue(v['ok'], v)
        self.assertTrue(any('not a Microsoft Office render' in n for n in rr.get('notes', [])))
        self.assertTrue(r['verification']['ok'], r['verification'].get('failures'))
        vr = rj(os.path.join(out_b, 'version_record.json'))
        self.assertEqual(vr['schema'], 'slides-paper.version-record/1')
        self.assertEqual(vr['render_mode'], 'builtin_pdf')
        self.assertEqual(vr['outputs']['deck.pptx']['sha256'], rr['pptx_sha256'])
        out_h = os.path.join(d, 'html')
        rh = S.run_pipeline(cp, out_h, renderer='html')
        rrh = rh['render_record']
        self.assertEqual(rrh['mode'], 'html_fallback')
        self.assertFalse(rrh['is_office_render'])
        self.assertTrue(os.path.isfile(os.path.join(out_h, 'preview.html')))
        self.assertTrue(rh['verification']['ok'], rh['verification'].get('failures'))
        out_n = os.path.join(d, 'none')
        rn = S.run_pipeline(cp, out_n, renderer='none')
        self.assertEqual(rn['render_record']['mode'], 'none')
        self.assertFalse(os.path.exists(os.path.join(out_n, 'preview.pdf')))
        self.assertTrue(rn['verification']['ok'], rn['verification'].get('failures'))

    def test_24_author_and_special_title_robustness(self):
        at = chr(64)
        email_line = 'Contact: ' + 'alice' + at + 'example.org'
        md = ('# Fast & Robust <Na+> Storage: "Porous" Electrodes (2026)\n\n'
              'Alice Zhang, Bob Li, Carol Wu\n\n'
              'Department of Materials Science, Example University\n\n' + email_line + '\n\n'
              + '\n\n'.join('## %s\n\n%s' % (h, b) for h, b in EN_SECS) + '\n')
        cp, out = self.make_case('authors', 'paper.md', md)
        r = S.run_pipeline(cp, out, renderer='none')
        self.assertIn(r['status'], ('complete', 'partial'), r.get('status_detail'))
        self.assertTrue(r['verification']['ok'], r['verification'].get('failures'))
        idx = rj(os.path.join(out, 'paper_index.json'))
        self.assertEqual(idx.get('authors'), 'Alice Zhang, Bob Li, Carol Wu')
        self.assertNotIn(at, idx.get('authors') or '')
        with zipfile.ZipFile(os.path.join(out, 'deck.pptx')) as z:
            for n in z.namelist():
                if n.endswith('.xml') or n.endswith('.rels'):
                    ET.fromstring(z.read(n))
        long_title = ('# ' + ('Very Long Synthetic Title About Porous Carbon Electrodes and Low Temperature Sodium Storage ' * 2)
                      + '2026\n\nAlice Zhang, Bob Li\n\n'
                      + '\n\n'.join('## %s\n\n%s' % (h, b) for h, b in EN_SECS) + '\n')
        cp2, out2 = self.make_case('longtitle', 'paper.md', long_title)
        r2 = S.run_pipeline(cp2, out2, renderer='none')
        self.assertIn(r2['status'], ('complete', 'partial'), r2.get('status_detail'))
        self.assertTrue(r2['verification']['ok'], r2['verification'].get('failures'))
        self.assertIn('title_shortened', [c['code'] for c in r2['changes']])
        self.assertGreaterEqual(len(r2['slide_outline']['pages']), 4)
        zh = ('# 盐模板多孔碳电极的低温储钠研究\n\n张三、李四、王五\n\n'
              '## 摘要\n\n' + ZH_SECS[0][1] + '\n\n## 结论\n\n' + ZH_SECS[5][1] + '\n')
        cp3, out3 = self.make_case('zhauthors', 'paper.md', zh)
        r3 = S.run_pipeline(cp3, out3, renderer='none')
        self.assertTrue(r3['verification']['ok'], r3['verification'].get('failures'))
        self.assertEqual(rj(os.path.join(out3, 'paper_index.json')).get('authors'), '张三、李四、王五')


    def test_25_template_preservation_and_writer_fallback(self):
        d = self.newdir('preserve')
        starter = os.path.join(d, 'starter.pptx')
        shutil.copyfile(self.deck, starter)
        cp = os.path.join(d, 'case.json')
        wj(cp, {'case_id': 'preserve', 'paper': SAMPLE_PAPER, 'template': 'starter.pptx'})
        out = os.path.join(d, 'out')
        r = S.run_pipeline(cp, out, renderer='none')
        self.assertEqual(r['status'], 'complete', r.get('status_detail'))
        self.assertTrue(r['verification']['ok'], r['verification'].get('failures'))
        rr = rj(os.path.join(out, 'render_record.json'))
        rp = rr['pptx']
        self.assertEqual(rp['template_mode'], 'preserved')
        self.assertTrue(str(rp.get('preserved_theme') or '').startswith('ppt/theme/'))
        self.assertGreaterEqual(rp.get('layout_parts_count') or 0, 1)
        codes = [c['code'] for c in r['changes']]
        self.assertIn('template_pptx_adapted', codes)
        self.assertIn('template_pptx_preserved', codes)
        self.assertNotIn('template_gaps_recorded', codes)
        with zipfile.ZipFile(starter) as a, zipfile.ZipFile(os.path.join(out, 'deck.pptx')) as b:
            na = {n for n in a.namelist() if n.startswith(('ppt/slideMasters/', 'ppt/slideLayouts/', 'ppt/theme/'))}
            self.assertTrue(na.issubset(set(b.namelist())))
            self.assertEqual(a.read('ppt/theme/theme1.xml'), b.read('ppt/theme/theme1.xml'))
        cp2 = os.path.join(d, 'case2.json')
        wj(cp2, {'case_id': 'preserve-fail', 'paper': SAMPLE_PAPER, 'template': SAMPLE_TEMPLATE,
                 'template_pptx': 'starter.pptx'})
        orig = S.sp_tpl.build_from_template
        def boom(*args, **kwargs):
            raise S.sp_tpl.TemplateError('forced_writer_failure')
        S.sp_tpl.build_from_template = boom
        try:
            r2 = S.run_pipeline(cp2, os.path.join(d, 'out2'), renderer='none')
        finally:
            S.sp_tpl.build_from_template = orig
        self.assertIn(r2['status'], ('partial', 'complete'), r2.get('status_detail'))
        self.assertTrue(r2['verification']['ok'], r2['verification'].get('failures'))
        ch = {c['code']: c for c in r2['changes']}
        self.assertIn('template_pptx_fallback', ch)
        self.assertTrue(str(ch['template_pptx_fallback'].get('reason', '')).startswith('preserve_failed'))
        self.assertIn('template_preserve_failed', [u['code'] for u in r2['uncertainty']])
        self.assertEqual(r2['render_record']['template_mode'], 'synthetic')

    def test_26_inline_paper_and_auto_discovery(self):
        md = ('# Inline Salt-Template Study\n\nAlice Zhang, Bob Li\n\n'
              + '\n\n'.join('## %s\n\n%s' % (h, b) for h, b in EN_SECS) + '\n')
        d = self.newdir('inline')
        cp = os.path.join(d, 'case.json')
        wj(cp, {'case_id': 'inline', 'paper_text': md, 'template': SAMPLE_TEMPLATE})
        out = os.path.join(d, 'out')
        r = S.run_pipeline(cp, out, renderer='none')
        self.assertIn(r['status'], ('complete', 'partial'), r.get('status_detail'))
        self.assertTrue(r['verification']['ok'], r['verification'].get('failures'))
        self.assertIn('paper_inline_text_used', [c['code'] for c in r['changes']])
        self.assertEqual(rj(os.path.join(out, 'paper_index.json'))['source']['parse_mode'], 'markdown')
        self.assertGreaterEqual(len(r['slide_outline']['pages']), 4)
        d2 = self.newdir('auto')
        wt(os.path.join(d2, 'paper.md'), md)
        cp2 = os.path.join(d2, 'case.json')
        wj(cp2, {'case_id': 'auto', 'template': SAMPLE_TEMPLATE})
        out2 = os.path.join(d2, 'out')
        r2 = S.run_pipeline(cp2, out2, renderer='none')
        self.assertIn(r2['status'], ('complete', 'partial'), r2.get('status_detail'))
        self.assertTrue(r2['verification']['ok'], r2['verification'].get('failures'))
        self.assertIn('paper_auto_discovered', [c['code'] for c in r2['changes']])
        self.assertEqual(rj(os.path.join(out2, 'paper_index.json'))['source']['name'], 'paper.md')

    def test_27_environment_discovery_and_office_renderer(self):
        d = self.newdir('env')
        fake = os.path.join(d, 'fake_office.py')
        line = chr(10)
        fake_src = (
            'import sys, zipfile' + line +
            'src, dst = sys.argv[1], sys.argv[2]' + line +
            'with zipfile.ZipFile(src) as z:' + line +
            '    n = len([x for x in z.namelist() if x.startswith("ppt/slides/slide") and x.endswith(".xml")])' + line +
            'pages = "".join(str(i) + " 0 obj" + chr(10) + "<< /Type /Page >>" + chr(10) + "endobj" + chr(10) for i in range(1, n + 1))' + line +
            'data = "%PDF-1.4" + chr(10) + pages + "trailer" + chr(10) + "<< /Root 1 0 R >>" + chr(10) + "%%EOF" + chr(10)' + line +
            'open(dst, "wb").write(data.encode("ascii"))' + line)
        wt(fake, fake_src)
        py = sys.executable if ' ' not in sys.executable else 'python'
        rp = os.path.join(d, 'resources.yaml')
        wt(rp, 'tools:' + line + '  - name: office-renderer' + line + '    command: ' + py + ' "' + fake + '" {input} {output}' + line)
        old = os.environ.get('SLIDES_PAPER_RESOURCES')
        os.environ['SLIDES_PAPER_RESOURCES'] = rp
        try:
            env = S.sp_tools.discover_environment(d)
            self.assertTrue(env['resources_yaml_found'])
            self.assertIn('office-renderer', env['declared_tools'])
            self.assertTrue(env['commands'].get('office-renderer'))
            self.assertTrue(S.sp_tools.environment_summary(env)['office_renderer_available'])
            cp = os.path.join(d, 'case.json')
            wj(cp, {'case_id': 'fake-office', 'paper': SAMPLE_PAPER, 'template': SAMPLE_TEMPLATE})
            out = os.path.join(d, 'out')
            r = S.run_pipeline(cp, out, renderer='auto')
            rr = r['render_record']
            self.assertEqual(rr['mode'], 'office_pdf')
            self.assertTrue(rr['is_office_render'])
            self.assertTrue(rr['office_ok'])
            self.assertTrue(rr.get('environment', {}).get('office_renderer_available'))
            self.assertTrue(r['verification']['ok'], r['verification'].get('failures'))
            val = C.sp_pdf.validate_pdf(os.path.join(out, 'preview.pdf'),
                                        expected_pages=len(r['slide_outline']['pages']))
            self.assertTrue(val['ok'], val)
        finally:
            if old is None:
                os.environ.pop('SLIDES_PAPER_RESOURCES', None)
            else:
                os.environ['SLIDES_PAPER_RESOURCES'] = old

    def test_28_contract_files_and_determinism(self):
        d = self.newdir('contract2')
        cp = os.path.join(d, 'case.json')
        wj(cp, {'case_id': 'contract2', 'paper': SAMPLE_PAPER, 'template': SAMPLE_TEMPLATE,
                'output_contract': {'fields': {'custom_flag': True},
                                    'files': ['deck.pptx', 'evidence_map.md', 'ghost.bin']}})
        out = os.path.join(d, 'out')
        r = S.run_pipeline(cp, out, renderer='builtin')
        self.assertTrue(r.get('custom_flag'))
        rep = r['output_contract_report']
        self.assertEqual(rep['required_fields'], [])
        self.assertEqual(rep['required_files'], ['deck.pptx', 'evidence_map.md', 'ghost.bin'])
        self.assertEqual(rep['missing_files'], ['ghost.bin'])
        self.assertIn('contract_file_missing', [u['code'] for u in r['uncertainty']])
        self.assertTrue(r['verification']['ok'], r['verification'].get('failures'))
        d2 = self.newdir('det2')
        outa = os.path.join(d2, 'a')
        outb = os.path.join(d2, 'b')
        ra = S.run_pipeline(SAMPLE_CASE, outa, renderer='none')
        rb = S.run_pipeline(SAMPLE_CASE, outb, renderer='none')
        self.assertTrue(ra['verification']['ok'])
        self.assertTrue(rb['verification']['ok'])
        for fn in ('deck.pptx', 'outline.json', 'evidence_map.json', 'evidence_map.md',
                   'version_record.json', 'analysis.json', 'paper_normalized.txt'):
            with open(os.path.join(outa, fn), 'rb') as fa, open(os.path.join(outb, fn), 'rb') as fb:
                self.assertEqual(fa.read(), fb.read(), fn)


    def test_29_cross_cwd_cli_and_degenerate_inputs(self):
        import subprocess
        proj = self.newdir('cwdproj')
        case_dir = os.path.join(proj, 'case')
        os.makedirs(case_dir, exist_ok=True)
        shutil.copyfile(SAMPLE_PAPER, os.path.join(case_dir, 'paper.md'))
        shutil.copyfile(SAMPLE_TEMPLATE, os.path.join(case_dir, 'tpl.json'))
        wj(os.path.join(case_dir, 'case.json'),
           {'case_id': 'cwd', 'paper': 'paper.md', 'template': 'tpl.json'})
        env = dict(os.environ)
        env['PYTHONDONTWRITEBYTECODE'] = '1'
        cp = subprocess.run([sys.executable, '-B', '-X', 'utf8', os.path.join(SCRIPTS, 'slides_paper.py'),
                             'run', '--case', 'case/case.json', '--out', 'out', '--renderer', 'none'],
                            cwd=proj, capture_output=True, text=True, timeout=120, env=env)
        self.assertEqual(cp.returncode, 0, cp.stderr[:400])
        summ = json.loads(cp.stdout)
        self.assertEqual(summ['status'], 'complete')
        res = rj(os.path.join(proj, 'out', 'result.json'))
        self.assertEqual(res['case_id'], 'cwd')
        self.assertTrue(res['verification']['ok'], res['verification'].get('failures'))
        md = '# Empty Sections Demo\n\n## Abstract\n\n## Introduction\n\n## Methods\n\n## Results\n\n## Conclusion\n\n'
        cp2, out2 = self.make_case('emptysec', 'paper.md', md, template=SAMPLE_TEMPLATE)
        r = S.run_pipeline(cp2, out2, renderer='none')
        self.assertIn(r['status'], ('partial', 'complete'), r.get('status_detail'))
        self.assertTrue(r['verification']['ok'], r['verification'].get('failures'))
        self.assertGreaterEqual(len(r['slide_outline']['pages']), 1)
        d3 = self.newdir('badtpl')
        wt(os.path.join(d3, 'p.md'), '# Weird & <Title>\n\n## Abstract\n\nWe report 42 units at 10 C.\n')
        wt(os.path.join(d3, 't.json'), '{not valid json')
        cp3 = os.path.join(d3, 'case.json')
        wj(cp3, {'case_id': 'badtpl', 'paper': 'p.md', 'template': 't.json'})
        r3 = S.run_pipeline(cp3, os.path.join(d3, 'out'), renderer='none')
        self.assertIn(r3['status'], ('partial', 'complete'), r3.get('status_detail'))
        self.assertTrue(r3['verification']['ok'], r3['verification'].get('failures'))
        self.assertIn('template_invalid_json', [u['code'] for u in r3['uncertainty']])
        self.assertIn('template_json_invalid_fallback', [c['code'] for c in r3['changes']])
        with zipfile.ZipFile(os.path.join(d3, 'out', 'deck.pptx')) as z:
            for n in z.namelist():
                if n.endswith('.xml') or n.endswith('.rels'):
                    ET.fromstring(z.read(n))

    def test_30_task_md_language_and_contract_on_failure(self):
        d = self.newdir('zhtask')
        wt(os.path.join(d, 'task.md'), '请用中文汇报，听众：本科生，时长 6 分钟，固定为 8 页。\n')
        wj(os.path.join(d, 'case.json'), {'case_id': 'zhtask', 'paper': SAMPLE_PAPER, 'template': SAMPLE_TEMPLATE})
        out = os.path.join(d, 'out')
        r = S.run_pipeline(os.path.join(d, 'case.json'), out, renderer='none')
        self.assertEqual(r['status'], 'complete', r.get('status_detail'))
        self.assertTrue(r['verification']['ok'], r['verification'].get('failures'))
        so = r['slide_outline']
        self.assertEqual(so['language'], 'zh')
        self.assertEqual(so['minutes'], 6.0)
        self.assertIn('本科', so['audience'])
        self.assertEqual(so['target_slides'], 8)
        self.assertEqual(len(so['pages']), 8)
        self.assertEqual(so['constraint_sources'].get('language'), 'task_md')
        self.assertEqual(so['constraint_sources'].get('audience'), 'task_md')
        o = rj(os.path.join(out, 'outline.json'))
        self.assertTrue(any(re.search(r'[\u4e00-\u9fff]', p['notes']) for p in o['pages']))
        self.assertIn('下一页', o['pages'][0]['notes_parts']['transition'])
        d2 = self.newdir('failcontract')
        wj(os.path.join(d2, 'case.json'), {'case_id': 'failcontract', 'paper': 'ghost.md',
                                           'output_contract': {'required_fields': ['slide_outline', 'mystery_field'],
                                                               'files': ['deck.pptx']}})
        r2 = S.run_pipeline(os.path.join(d2, 'case.json'), os.path.join(d2, 'out'), renderer='none')
        self.assertEqual(r2['status'], 'needs_input')
        self.assertEqual(r2['error']['code'], 'paper_missing')
        rep = r2['output_contract_report']
        self.assertEqual(rep['required_fields'], ['slide_outline', 'mystery_field'])
        self.assertIn('mystery_field', rep['unmapped'])
        self.assertEqual(rep['required_files'], ['deck.pptx'])
        self.assertEqual(rep['missing_files'], ['deck.pptx'])
        self.assertIn('contract_file_missing', [u['code'] for u in r2['uncertainty']])
        self.assertTrue(os.path.isfile(os.path.join(d2, 'out', 'result.json')))

    def test_31_input_aliases_nested_contract_and_analysis_sections(self):
        d = self.newdir('aliases')
        shutil.copyfile(self.deck, os.path.join(d, 'starter.pptx'))
        wj(os.path.join(d, 'case.json'), {
            'case_id': 'aliases',
            'inputs': {'paper_file': SAMPLE_PAPER},
            'template_file': SAMPLE_TEMPLATE,
            'starting_deck': 'starter.pptx',
            'output_contract': {'result': {'required_fields': ['slides_outline', 'audit', 'ghost_key'], 'marker': 'nested'},
                                'outer_note': 'kept'}})
        out = os.path.join(d, 'out')
        r = S.run_pipeline(os.path.join(d, 'case.json'), out, renderer='none')
        self.assertEqual(r['status'], 'complete', r.get('status_detail'))
        self.assertTrue(r['verification']['ok'], r['verification'].get('failures'))
        self.assertEqual(r.get('marker'), 'nested')
        self.assertEqual(r.get('outer_note'), 'kept')
        self.assertNotIn('result', r)
        self.assertEqual(r.get('slides_outline'), r['slide_outline'])
        self.assertIsNotNone(r.get('audit'))
        rep = r['output_contract_report']
        self.assertEqual(rep['unmapped'], ['ghost_key'])
        self.assertIn('marker', rep['preserved_contract_keys'])
        self.assertEqual(r['render_record']['template_mode'], 'preserved')
        adm = rj(os.path.join(out, 'analysis.json'))
        self.assertTrue(adm['paper']['sections'])
        self.assertIn('Introduction', ' '.join(adm['paper']['sections']))
        d2 = self.newdir('inlinealias')
        wj(os.path.join(d2, 'case.json'), {'case_id': 'inlinealias', 'paper_content': '# Inline Alias Study\n\n'
                                                                                 + EN_SECS[0][1] + '\n\n## Conclusion\n\n' + EN_SECS[5][1] + '\n',
                                           'template': SAMPLE_TEMPLATE})
        r2 = S.run_pipeline(os.path.join(d2, 'case.json'), os.path.join(d2, 'out'), renderer='none')
        self.assertTrue(r2['verification']['ok'], r2['verification'].get('failures'))
        self.assertIn('paper_inline_text_used', [c['code'] for c in r2['changes']])

    def test_32_support_bullets_fragments_and_next_slide_notes(self):
        pages = self.outline['pages']
        cont = ('and', 'or', 'but', 'which', 'that', 'whereas', 'while', 'although', 'because', 'with', 'to', 'of',
                'in', 'for', 'by', 'as', 'than', 'then', 'also', 'however')
        for pg in pages:
            for b in pg['bullets']:
                if b.get('meta'):
                    continue
                m = re.match(r'[A-Za-z]+', b['text'])
                if m:
                    self.assertFalse(m.group(0).islower() and m.group(0) in cont, (pg['id'], b['text']))
                self.assertNotIn('...', b['text'] if not b.get('trimmed') else '')
            self.assertTrue(pg['notes_parts'].get('explain'))
            self.assertEqual(pg['notes'], pg['notes_parts']['transition'] + '\n' + pg['notes_parts']['explain'] + '\n' + pg['notes_parts']['qa'])
        dens = self.outline['density']
        for pg in pages[:-1]:
            self.assertIn('Next slide:', pg['notes_parts']['transition'])
            self.assertLessEqual(pg['notes_stats']['trigram_dup'], dens['notes_max_trigram_dup'])
        self.assertNotIn('Next slide:', pages[-1]['notes_parts']['transition'])
        zh_md = ('# 盐模板多孔碳电极的低温储钠研究\n\n张三、李四、王五\n\n'
                 + '\n\n'.join('## %s\n\n%s' % (h, b) for h, b in ZH_SECS) + '\n')
        cp, out = self.make_case('zhnext', 'paper.md', zh_md, template=SAMPLE_TEMPLATE)
        rz = S.run_pipeline(cp, out, renderer='none')
        self.assertTrue(rz['verification']['ok'], rz['verification'].get('failures'))
        self.assertEqual(rz['slide_outline']['language'], 'zh')
        oz = rj(os.path.join(out, 'outline.json'))
        self.assertIn('\u4e0b\u4e00\u9875', oz['pages'][0]['notes_parts']['transition'])
        self.assertGreaterEqual(len(rz['slide_outline']['pages']), 4)

    def test_33_gap_role_and_author_prefix(self):
        gap = [pg for pg in self.outline['pages'] if pg['kind'] == 'gap'][0]
        self.assertNotRegex(gap['claim'], r'^(?:This|These|Such)\s+gap\b')
        self.assertTrue('remains poorly understood' in gap['claim'] or 'few studies' in gap['claim'], gap['claim'])
        self.assertEqual(self.index.get('authors'), 'A. Example, B. Sample')
        self.assertEqual(self.index.get('authors_quote'), 'A. Example, B. Sample')
        title_pg = self.outline['pages'][0]
        self.assertEqual(title_pg['bullets'][0]['text'], 'A. Example, B. Sample')
        self.assertNotIn('Journal', title_pg['bullets'][0]['text'])

    def test_34_bullet_boundaries_role_and_claim_dedupe(self):
        prob = [pg for pg in self.outline['pages'] if pg['kind'] == 'problem'][0]
        self.assertGreaterEqual(len(prob['bullets']), 1)
        for b in prob['bullets']:
            if b.get('meta'):
                continue
            self.assertFalse(P._RESULT_CUE_RE.search(b['text']), b['text'])
        lim = [pg for pg in self.outline['pages'] if pg['kind'] == 'limitations'][0]
        for b in lim['bullets']:
            if b.get('meta'):
                continue
            self.assertNotIn(b['text'].rstrip('. '), lim['claim'])
        for pg in self.outline['pages']:
            for b in pg['bullets']:
                if b.get('meta'):
                    continue
                t = b['text']
                self.assertFalse(t.startswith('\u2026') or t.startswith('...'), (pg['id'], t))
                if b.get('trimmed'):
                    self.assertIn('\u2026', t, (pg['id'], t))
                else:
                    self.assertNotIn('\u2026', t, (pg['id'], t))
                core = t.rstrip('\u2026 .;)')
                words = core.split()
                last = words[-1] if words else ''
                if last and last.isalpha() and last.isascii():
                    self.assertNotIn(last.lower(), P._DANGLE_EN, (pg['id'], t))

    def test_35_result_json_notes_and_evidence_map_pages(self):
        r = self.res
        pages = r['slide_outline']['pages']
        ol = self.outline['pages']
        self.assertEqual(len(pages), len(ol))
        dens = self.outline['density']
        for rp, op in zip(pages, ol):
            self.assertEqual(rp.get('notes'), op.get('notes'))
            self.assertTrue(rp.get('notes'))
            self.assertGreaterEqual(len(rp['notes'].strip()), dens['notes_min_chars'])
            parts = rp.get('notes_parts') or {}
            self.assertEqual(rp['notes'], parts['transition'] + '\n' + parts['explain'] + '\n' + parts['qa'])
        evp = r['evidence_map'].get('pages') or []
        self.assertEqual(len(evp), len(pages))
        self.assertEqual(evp, self.evmap['pages'])
        for rp, e in zip(pages, evp):
            self.assertEqual(rp['index'], e['page'])
            self.assertEqual(rp['id'], e['slide_id'])
            self.assertEqual(rp['claim'], e['claim'])

    def test_36_pdf_hex_cmap_and_docx_extract(self):
        import zlib
        cmap = (b'/CIDInit /ProcSet findresource begin begincmap 4 beginbfchar '
                b'<0048> <0048> <0065> <0065> <006C> <006C> <006F> <006F> endbfchar '
                b'1 beginbfrange <0057> <005A> <0057> endbfrange endcmap')
        cs1 = b'BT <00480065006C006C006F> Tj ET'
        cs2 = b'BT [<0057> -20 <0058>] TJ (Plain text 123.) Tj ET'
        pdf = (b'%PDF-1.4\n1 0 obj << /Filter /FlateDecode >> stream\n' + zlib.compress(cmap) + b'\nendstream endobj\n'
               b'2 0 obj << >> stream\n' + zlib.compress(cs1) + b'\nendstream endobj\n'
               b'3 0 obj << >> stream\n' + zlib.compress(cs2) + b'\nendstream endobj\n')
        text, info = E.pdf_extract(pdf)
        self.assertEqual(info.get('cmap_entries'), 8)
        self.assertIn('Hello', text)
        self.assertIn('WX', text)
        self.assertIn('Plain text 123.', text)
        self.assertGreater(E.text_quality('This synthetic paragraph contains enough readable words to score high on quality.'), 0.55)
        self.assertLess(E.text_quality('\x01\x02\x03\x04' * 40), 0.45)
        doc = ('<?xml version="1.0"?><w:document xmlns:w="x"><w:body>'
               '<w:p><w:pPr><w:pStyle w:val="Title"/></w:pPr><w:r><w:t>Synthetic Docx Paper</w:t></w:r></w:p>'
               '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Abstract</w:t></w:r></w:p>'
               '<w:p><w:r><w:t>Porous carbon electrodes suffer from sluggish transport at low temperature and few studies report cold operation.</w:t></w:r></w:p>'
               '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Conclusions</w:t></w:r></w:p>'
               '<w:p><w:r><w:t>We conclude that the synthetic route is simple &amp; scalable for demonstration.</w:t></w:r></w:p>'
               '</w:body></w:document>')
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as zf:
            zf.writestr('word/document.xml', doc)
        d = self.newdir('docxcase')
        dp = os.path.join(d, 'paper.docx')
        with open(dp, 'wb') as fh:
            fh.write(buf.getvalue())
        load = E.load_paper_source(dp)
        self.assertEqual(load['parse_mode'], 'docx_markdown')
        self.assertIn('Synthetic Docx Paper', load['text'])
        self.assertIn('# Abstract', load['text'])
        self.assertIn('& scalable', load['text'])
        idx = E.build_index(load)
        self.assertIn('Synthetic Docx Paper', idx.get('title') or '')
        self.assertTrue(any(s.get('canonical') == 'abstract' for s in idx.get('sections', [])))

    def test_37_safe_fonts_potx_content_type_and_tool_keys(self):
        import sp_tpl as T
        import sp_tools as TOOLS
        for f in ('Calibri Light', 'Aptos', 'Aptos Display', 'Consolas', 'Segoe UI Semibold'):
            self.assertIn(f, P.SAFE_FONTS)
        ct = ('<Types xmlns="x"><Override PartName="/ppt/presentation.xml" '
              'ContentType="application/vnd.openxmlformats-officedocument.presentationml.template.main+xml"/>'
              '<Override PartName="/ppt/slides/slide1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/></Types>')
        out = T._update_content_types(ct, 2, True)
        self.assertIn('presentation.main+xml', out)
        self.assertNotIn('template.main+xml', out)
        self.assertIn('/ppt/slides/slide2.xml', out)
        self.assertEqual(out.count('/ppt/presentation.xml'), 1)
        ent = TOOLS._parse_resources('name: pdf-text-tool\ninvocation: pdf-text-tool {input} --out {output}\nsummary: extracts text\n')
        self.assertIn('pdf-text-tool', ent)
        self.assertTrue(ent['pdf-text-tool']['commands'])

    def test_38_preserve_deck_without_notes_master_and_vertical_layout_skip(self):
        import sp_tpl as T
        d = self.newdir('tplreal')
        starter = os.path.join(d, 'starter.pptx')
        _realistic_starter(self.deck, starter)
        with zipfile.ZipFile(starter) as zf:
            tmap = T._template_map(zf, set(zf.namelist()))
            cover_l, content_l = T._choose_layouts(tmap['layouts'])
        self.assertEqual(content_l['name'], 'Title and Content')
        self.assertEqual(content_l['type'], 'obj')
        self.assertEqual(cover_l['name'], 'Title Slide')
        self.assertTrue(T._is_vertical_layout({'type': 'vertTx', 'name': 'Title and Content', 'slots': {}}))
        self.assertTrue(T._is_vertical_layout({'type': '', 'name': 'Custom', 'slots': {'body': {'attrs': {'orient': 'vert'}}}}))
        self.assertTrue(T._is_vertical_layout({'type': 'obj', 'name': 'Title and Vertical Text', 'slots': {}}))
        self.assertFalse(T._is_vertical_layout({'type': 'obj', 'name': 'Title and Content', 'slots': {'body': {'attrs': {}}}}))
        cp = os.path.join(d, 'case.json')
        wj(cp, {'case_id': 'tpl-real', 'paper': SAMPLE_PAPER, 'template': 'starter.pptx'})
        out = os.path.join(d, 'out')
        r = S.run_pipeline(cp, out, renderer='none')
        self.assertEqual(r['status'], 'complete', r.get('status_detail'))
        self.assertTrue(r['verification']['ok'], r['verification'].get('failures'))
        self.assertEqual((r['verification']['passed'], r['verification']['total']), (16, 16))
        self.assertIn('template_pptx_preserved', [c['code'] for c in r['changes']])
        self.assertNotIn('template_preserve_failed', [u['code'] for u in r['uncertainty']])
        self.assertEqual(r['render_record']['template_mode'], 'preserved')
        out_deck = os.path.join(out, 'deck.pptx')
        with zipfile.ZipFile(out_deck) as zo, zipfile.ZipFile(starter) as zi:
            zn = set(zo.namelist())
            self.assertIn('ppt/notesMasters/notesMaster1.xml', zn)
            prels = zo.read('ppt/_rels/presentation.xml.rels').decode('utf-8')
            self.assertIn("Target='notesMasters/notesMaster1.xml'", prels)
            self.assertNotIn('../notesMasters', prels)
            self.assertIn('<p:notesMasterIdLst>', zo.read('ppt/presentation.xml').decode('utf-8'))
            ct = zo.read('[Content_Types].xml').decode('utf-8')
            self.assertIn('/ppt/notesMasters/notesMaster1.xml', ct)
            self.assertIn('/ppt/slides/slide1.xml', ct)
            self.assertIn('../theme/theme1.xml', zo.read('ppt/notesMasters/_rels/notesMaster1.xml.rels').decode('utf-8'))
            self.assertEqual(zi.read('ppt/theme/theme1.xml'), zo.read('ppt/theme/theme1.xml'))
            self.assertEqual(zi.read('ppt/slideLayouts/slideLayout9.xml'), zo.read('ppt/slideLayouts/slideLayout9.xml'))
            slides = sorted(n for n in zn if re.fullmatch(r'ppt/slides/slide[0-9]+\.xml', n))
            self.assertEqual(len(slides), len(r['slide_outline']['pages']))
            for sn in slides:
                sxml = zo.read(sn).decode('utf-8')
                self.assertNotIn("orient='vert'", sxml)
                srels = zo.read(sn.replace('slides/', 'slides/_rels/') + '.rels').decode('utf-8')
                tm = re.search(r"Type='[^']*/slideLayout' Target='([^']+)'", srels)
                self.assertIsNotNone(tm, sn)
                if sn.endswith('slide1.xml'):
                    self.assertEqual(tm.group(1), '../slideLayouts/slideLayout2.xml')
                else:
                    self.assertEqual(tm.group(1), '../slideLayouts/slideLayout1.xml')
                for m in re.finditer(r'<p:sp><p:nvSpPr>.*?</p:sp>', sxml, re.S):
                    if '<p:ph' in m.group(0):
                        self.assertIn('<a:xfrm>', m.group(0), sn)
            notes = sorted(n for n in zn if re.fullmatch(r'ppt/notesSlides/notesSlide[0-9]+\.xml', n))
            self.assertEqual(len(notes), len(slides))
            nm_rels = zo.read('ppt/notesSlides/_rels/notesSlide1.xml.rels').decode('utf-8')
            self.assertIn('../notesMasters/notesMaster1.xml', nm_rels)
            self.assertIn('../slides/slide1.xml', nm_rels)
        cp2 = os.path.join(d, 'case2.json')
        wj(cp2, {'case_id': 'tpl-real-deck', 'paper': SAMPLE_PAPER, 'template_pptx': 'starter.pptx'})
        out2 = os.path.join(d, 'out2')
        r2 = S.run_pipeline(cp2, out2, renderer='none')
        self.assertEqual(r2['status'], 'complete', r2.get('status_detail'))
        self.assertTrue(r2['verification']['ok'], r2['verification'].get('failures'))
        self.assertNotIn('template_defaulted', [u['code'] for u in r2['uncertainty']])
        self.assertEqual(r2['render_record']['template_mode'], 'preserved')
        self.assertEqual(r2['template']['source_kind'], 'pptx-baseline')
        with zipfile.ZipFile(os.path.join(out2, 'deck.pptx')) as zo2:
            self.assertIn('ppt/notesMasters/notesMaster1.xml', set(zo2.namelist()))
            self.assertIn("Target='notesMasters/notesMaster1.xml'", zo2.read('ppt/_rels/presentation.xml.rels').decode('utf-8'))

    def test_39_baseline_layout_geometry_deck_alias_and_overlap_guard(self):
        d = self.newdir('minideck')
        mini = os.path.join(d, 'mini.pptx')
        _mini_deck(mini)
        b = X.read_pptx_baseline(mini)
        self.assertEqual(b['layout_names'], ['Title and Vertical Text', 'Title Slide', 'Title and Content'])
        tb = b['boxes']['title']
        bb = b['boxes']['body']
        self.assertEqual((tb['x'], tb['y'], tb['w'], tb['h']), (400000, 300000, 8400000, 900000))
        self.assertEqual((bb['x'], bb['y'], bb['w'], bb['h']), (400000, 1300000, 8400000, 4300000))
        cp = os.path.join(d, 'case.json')
        wj(cp, {'case_id': 'mini', 'paper': SAMPLE_PAPER, 'template_pptx': 'mini.pptx',
                'output_contract': {'required_fields': ['case_id', 'status', 'deck', 'pptx_path', 'outline_path',
                                                       'evidence_path', 'render_json', 'version_json', 'preview_pdf',
                                                       'artifacts', 'stats', 'findings']}})
        out = os.path.join(d, 'out')
        r = S.run_pipeline(cp, out, renderer='none')
        self.assertEqual(r['status'], 'complete', r.get('status_detail'))
        self.assertTrue(r['verification']['ok'], r['verification'].get('failures'))
        self.assertEqual((r['verification']['passed'], r['verification']['total']), (16, 16))
        self.assertEqual(r['render_record']['template_mode'], 'preserved')
        rp = rj(os.path.join(out, 'render_record.json'))['pptx']
        self.assertEqual(rp['layouts'], ['Title and Content', 'Title Slide'])
        self.assertIn('evidence_panel_repositioned_for_body_overlap', rp['warnings'])
        self.assertNotIn('template_defaulted', [u['code'] for u in r['uncertainty']])
        rep = r['output_contract_report']
        self.assertEqual(rep['unmapped'], [])
        self.assertTrue(rep['all_present'])
        self.assertEqual(r['deck']['file'], 'deck.pptx')
        self.assertEqual(r['deck']['template_mode'], 'preserved')
        self.assertTrue(r['deck']['editable'])
        self.assertEqual(r['deck']['slide_count'], len(r['slide_outline']['pages']))
        self.assertEqual(r['pptx_path'], r['deck'])
        self.assertEqual(r['outline_path'], r['slide_outline'])
        self.assertEqual(r['evidence_path'], r['evidence_map'])
        self.assertEqual(r['render_json'], r['render_record'])
        self.assertEqual(r['version_json'], r['version_record'])
        self.assertEqual(r['preview_pdf'], r['preview'])
        self.assertEqual(r['artifacts'], r['deliverables'])
        self.assertEqual(r['stats'], r['metrics'])
        self.assertEqual(r['findings'], r['mainline'])
        geo = rj(os.path.join(out, 'render_record.json'))['pptx']['geometry']
        self.assertLess(geo['bullets'][2], 8400000)
        self.assertGreaterEqual(geo['evidence'][0], geo['bullets'][0] + geo['bullets'][2])
        found = {}
        with zipfile.ZipFile(os.path.join(out, 'deck.pptx')) as zo:
            for sn in sorted(n for n in zo.namelist() if re.fullmatch(r'ppt/slides/slide[0-9]+\.xml', n)):
                sxml = zo.read(sn).decode('utf-8')
                for m in re.finditer(r'<p:sp>.*?</p:sp>', sxml, re.S):
                    blk = m.group(0)
                    xf = re.search(r"<a:off x='(\d+)' y='(\d+)'/><a:ext cx='(\d+)' cy='(\d+)'/>", blk)
                    if not xf:
                        continue
                    box = [int(xf.group(i)) for i in range(1, 5)]
                    if "name='Evidence Panel'" in blk and 'evidence' not in found:
                        found['evidence'] = box
                    if '<p:ph' in blk and "type='body'" in blk and 'bullets' not in found:
                        found['bullets'] = box
        self.assertEqual(found.get('evidence'), geo['evidence'])
        self.assertEqual(found.get('bullets'), geo['bullets'])
        self.assertLessEqual(found['bullets'][0] + found['bullets'][2], found['evidence'][0])



def _realistic_starter(src, dst):
    """Derive a deck like another tool would export: no notesMaster/notesSlides, empty theme ea, extra vertical layout."""
    rt = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
    with zipfile.ZipFile(src) as zin:
        items = {}
        for n in zin.namelist():
            if n.startswith(('ppt/notesMasters/', 'ppt/notesSlides/')):
                continue
            data = zin.read(n)
            if n == 'ppt/presentation.xml':
                x = data.decode('utf-8')
                x = re.sub(r'<p:notesMasterIdLst>.*?</p:notesMasterIdLst>', '', x, flags=re.S)
                data = x.encode('utf-8')
            elif n == 'ppt/_rels/presentation.xml.rels':
                x = data.decode('utf-8')
                x = re.sub(r"<Relationship [^>]*notesMaster[^>]*/>", '', x)
                data = x.encode('utf-8')
            elif n == '[Content_Types].xml':
                x = data.decode('utf-8')
                x = re.sub(r"<Override [^>]*PartName='/ppt/notes(?:Masters|Slides)/[^']*'[^>]*/>", '', x)
                data = x.encode('utf-8')
            elif re.fullmatch(r'ppt/slides/_rels/slide[0-9]+\.xml\.rels', n):
                x = data.decode('utf-8')
                x = re.sub(r"<Relationship [^>]*notesSlide[^>]*/>", '', x)
                data = x.encode('utf-8')
            elif n == 'ppt/slideLayouts/slideLayout2.xml':
                x = data.decode('utf-8')
                x = x.replace("<p:ph type='title'/>", "<p:ph type='ctrTitle'/>", 1)
                x = x.replace("<p:ph type='body' idx='1'/>", "<p:ph type='subTitle' idx='1'/>", 1)
                data = x.encode('utf-8')
            elif n == 'ppt/theme/theme1.xml':
                x = data.decode('utf-8')
                x = x.replace("<a:ea typeface='Microsoft YaHei'/>", "<a:ea typeface=''/>")
                data = x.encode('utf-8')
            elif n == 'ppt/slideMasters/_rels/slideMaster1.xml.rels':
                x = data.decode('utf-8')
                add = ("<Relationship Id='rId0' Type='" + rt + "slideLayout' "
                       "Target='../slideLayouts/slideLayout9.xml'/>")
                x = x.replace('</Relationships>', add + '</Relationships>')
                data = x.encode('utf-8')
            items[n] = data
        lay1 = zin.read('ppt/slideLayouts/slideLayout1.xml').decode('utf-8')
        l1rels = zin.read('ppt/slideLayouts/_rels/slideLayout1.xml.rels')
    vert = lay1.replace("type='obj' preserve='1'", "type='vertTx' preserve='1'", 1)
    vert = vert.replace("name='Title and Content'", "name='Title and Vertical Text'", 1)
    vert = vert.replace("<p:ph type='body' idx='1'/>", "<p:ph type='body' idx='1' orient='vert'/>", 1)
    assert vert != lay1 and "orient='vert'" in vert and "vertTx" in vert
    items['ppt/slideLayouts/slideLayout9.xml'] = vert.encode('utf-8')
    items['ppt/slideLayouts/_rels/slideLayout9.xml.rels'] = l1rels
    with zipfile.ZipFile(dst, 'w', zipfile.ZIP_DEFLATED) as zout:
        for n in sorted(items):
            zout.writestr(n, items[n])


def _mini_deck(dst):
    """Minimal 4:3 python-pptx-like package: vertical layout first, Title Slide second, content layout without explicit boxes."""
    rto = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
    hdr = "<?xml version='1.0' encoding='UTF-8' standalone='yes'?>"
    ns = ("xmlns:a='http://schemas.openxmlformats.org/drawingml/2006/main' "
          "xmlns:r='http://schemas.openxmlformats.org/officeDocument/2006/relationships' "
          "xmlns:p='http://schemas.openxmlformats.org/presentationml/2006/main'")

    def ph(sid, nm, phattr, box=None, sz=None):
        if box:
            sppr = ("<p:spPr><a:xfrm><a:off x='%d' y='%d'/><a:ext cx='%d' cy='%d'/></a:xfrm>"
                    "<a:prstGeom prst='rect'><a:avLst/></a:prstGeom><a:noFill/><a:ln><a:noFill/></a:ln></p:spPr>") % tuple(box)
        else:
            sppr = "<p:spPr/>"
        lst = ("<a:lstStyle><a:lvl1pPr><a:defRPr sz='%d'/></a:lvl1pPr></a:lstStyle>" % int(sz * 100)) if sz else "<a:lstStyle/>"
        return ("<p:sp><p:nvSpPr><p:cNvPr id='%d' name='%s'/><p:cNvSpPr><a:spLocks noGrp='1'/></p:cNvSpPr>"
                "<p:nvPr><p:ph %s/></p:nvPr></p:nvSpPr>%s<p:txBody><a:bodyPr wrap='square'/>%s"
                "<a:p><a:endParaRPr lang='en-US'/></a:p></p:txBody></p:sp>") % (sid, nm, phattr, sppr, lst)

    tree = ("<p:spTree><p:nvGrpSpPr><p:cNvPr id='1' name=''/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>")
    master = (hdr + "<p:sldMaster " + ns + "><p:cSld>" + tree +
              ph(2, "Title", "type='title'", (400000, 300000, 8400000, 900000), 30) +
              ph(3, "Body", "type='body' idx='1'", (400000, 1300000, 8400000, 4300000), 16) +
              ph(4, "Footer", "type='ftr' sz='quarter' idx='11'", (400000, 6200000, 4000000, 300000), 10) +
              ph(5, "Slide Number", "type='sldNum' sz='quarter' idx='12'", (8000000, 6200000, 700000, 300000), 10) +
              "</p:spTree></p:cSld><p:clrMap bg1='lt1' tx1='dk1' bg2='lt2' tx2='dk2' accent1='accent1' accent2='accent2' "
              "accent3='accent3' accent4='accent4' accent5='accent5' accent6='accent6' hlink='hlink' folHlink='folHlink'/>"
              "<p:sldLayoutIdLst><p:sldLayoutId id='2147483649' r:id='rId1'/><p:sldLayoutId id='2147483650' r:id='rId2'/>"
              "<p:sldLayoutId id='2147483651' r:id='rId3'/></p:sldLayoutIdLst></p:sldMaster>")

    def layout(ltype, name, body_xml):
        return (hdr + "<p:sldLayout " + ns + " type='%s' preserve='1'><p:cSld name='%s'>%s%s</p:spTree></p:cSld>"
                "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>") % (ltype, name, tree, body_xml)

    lay1 = layout('vertTx', 'Title and Vertical Text',
                  ph(2, "Title", "type='title'", (400000, 300000, 4000000, 900000), 30) +
                  ph(3, "Body", "type='body' idx='1' orient='vert'", (400000, 1300000, 4000000, 4300000), 16))
    lay2 = layout('title', 'Title Slide',
                  ph(2, "Title", "type='ctrTitle'", (1000000, 1000000, 5000000, 1200000), 36) +
                  ph(3, "Subtitle", "type='subTitle' idx='1'", (1000000, 2500000, 5000000, 900000), 18))
    lay3 = layout('obj', 'Title and Content', ph(2, "Title", "type='title'") + ph(3, "Body", "type='body' idx='1'"))
    cm = ("<a:clrScheme name='s'><a:dk1><a:sysClr val='windowText' lastClr='000000'/></a:dk1><a:lt1><a:sysClr val='window' lastClr='FFFFFF'/></a:lt1>"
          "<a:dk2><a:srgbClr val='333333'/></a:dk2><a:lt2><a:srgbClr val='EEF1F5'/></a:lt2><a:accent1><a:srgbClr val='1F3864'/></a:accent1>"
          "<a:accent2><a:srgbClr val='2E75B6'/></a:accent2><a:accent3><a:srgbClr val='548235'/></a:accent3><a:accent4><a:srgbClr val='BF8F00'/></a:accent4>"
          "<a:accent5><a:srgbClr val='C55A11'/></a:accent5><a:accent6><a:srgbClr val='7030A0'/></a:accent6><a:hlink><a:srgbClr val='0563C1'/></a:hlink>"
          "<a:folHlink><a:srgbClr val='954F72'/></a:folHlink></a:clrScheme>")
    fs = ("<a:fontScheme name='s'><a:majorFont><a:latin typeface='Georgia'/><a:ea typeface=''/><a:cs typeface=''/></a:majorFont>"
          "<a:minorFont><a:latin typeface='Arial'/><a:ea typeface=''/><a:cs typeface=''/></a:minorFont></a:fontScheme>")
    fill = "<a:solidFill><a:schemeClr val='phClr'/></a:solidFill>"
    fmt = ("<a:fmtScheme name='m'><a:fillStyleLst>" + fill * 3 + "</a:fillStyleLst><a:lnStyleLst><a:ln w='6350'>" + fill + "</a:ln>"
           "<a:ln w='6350'>" + fill + "</a:ln><a:ln w='6350'>" + fill + "</a:ln></a:lnStyleLst><a:effectStyleLst>"
           "<a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle>"
           "<a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst><a:bgFillStyleLst>" + fill * 3 + "</a:bgFillStyleLst></a:fmtScheme>")
    theme = (hdr + "<a:theme xmlns:a='http://schemas.openxmlformats.org/drawingml/2006/main' name='mini'><a:themeElements>" +
             cm + fs + fmt + "</a:themeElements></a:theme>")

    def rels(entries):
        body = "".join("<Relationship Id='%s' Type='%s%s' Target='%s'/>" % (rid, rto, typ, tgt) for rid, typ, tgt in entries)
        return hdr + "<Relationships xmlns='http://schemas.openxmlformats.org/package/2006/relationships'>" + body + "</Relationships>"

    pres = (hdr + "<p:presentation " + ns + "><p:sldMasterIdLst><p:sldMasterId id='2147483648' r:id='rId1'/></p:sldMasterIdLst>"
            "<p:sldSz cx='9144000' cy='6858000'/><p:notesSz cx='6858000' cy='9144000'/></p:presentation>")
    pm = 'application/vnd.openxmlformats-officedocument.presentationml.'
    ct_xml = (hdr + "<Types xmlns='http://schemas.openxmlformats.org/package/2006/content-types'>"
              "<Default Extension='rels' ContentType='application/vnd.openxmlformats-package.relationships+xml'/>"
              "<Default Extension='xml' ContentType='application/xml'/>"
              "<Override PartName='/ppt/presentation.xml' ContentType='" + pm + "presentation.main+xml'/>"
              "<Override PartName='/ppt/slideMasters/slideMaster1.xml' ContentType='" + pm + "slideMaster+xml'/>"
              "<Override PartName='/ppt/slideLayouts/slideLayout1.xml' ContentType='" + pm + "slideLayout+xml'/>"
              "<Override PartName='/ppt/slideLayouts/slideLayout2.xml' ContentType='" + pm + "slideLayout+xml'/>"
              "<Override PartName='/ppt/slideLayouts/slideLayout3.xml' ContentType='" + pm + "slideLayout+xml'/>"
              "<Override PartName='/ppt/theme/theme1.xml' ContentType='application/vnd.openxmlformats-officedocument.theme+xml'/></Types>")
    lrel = rels([('rId1', 'slideMaster', '../slideMasters/slideMaster1.xml')])
    items = {
        '[Content_Types].xml': ct_xml,
        '_rels/.rels': rels([('rId1', 'officeDocument', 'ppt/presentation.xml')]),
        'ppt/presentation.xml': pres,
        'ppt/_rels/presentation.xml.rels': rels([('rId1', 'slideMaster', 'slideMasters/slideMaster1.xml')]),
        'ppt/slideMasters/slideMaster1.xml': master,
        'ppt/slideMasters/_rels/slideMaster1.xml.rels': rels([
            ('rId1', 'slideLayout', '../slideLayouts/slideLayout1.xml'),
            ('rId2', 'slideLayout', '../slideLayouts/slideLayout2.xml'),
            ('rId3', 'slideLayout', '../slideLayouts/slideLayout3.xml'),
            ('rId4', 'theme', '../theme/theme1.xml')]),
        'ppt/slideLayouts/slideLayout1.xml': lay1,
        'ppt/slideLayouts/slideLayout2.xml': lay2,
        'ppt/slideLayouts/slideLayout3.xml': lay3,
        'ppt/slideLayouts/_rels/slideLayout1.xml.rels': lrel,
        'ppt/slideLayouts/_rels/slideLayout2.xml.rels': lrel,
        'ppt/slideLayouts/_rels/slideLayout3.xml.rels': lrel,
        'ppt/theme/theme1.xml': theme,
    }
    with zipfile.ZipFile(dst, 'w', zipfile.ZIP_DEFLATED) as zout:
        for n in sorted(items):
            zout.writestr(n, items[n])


EN_SECS = [
    ('Abstract', 'Porous carbon electrodes are promising for low-temperature energy storage. We report a salt-templated porous carbon electrode that delivers 191 mAh g-1 at 0.5 C at -20 C. The electrode retained 88 percent of its initial capacity after 500 cycles in a synthetic test.'),
    ('Introduction', 'Sodium-ion batteries suffer from sluggish sodium transport at low temperature. Prior work focused on liquid electrolytes and rarely examined self-standing carbon anodes. The open question is whether salt templating can widen ion channels without blocking active sites.'),
    ('Methods', 'Sodium chloride crystals of 2 um were mixed with a resorcinol precursor and carbonized at 700 C for 2 h. The resulting powder was washed with water to remove the template. Coin cells were assembled in an inert atmosphere with a diglyme-based electrolyte.'),
    ('Results', 'The optimized electrode delivered 312 mAh g-1 at 0.2 C and 171 mAh g-1 at 5 C. The capacity remained 88 percent after 500 cycles at 1 C. These values are synthetic and fictional.'),
    ('Limitations', 'Our study is limited to two electrolyte formulations and 48 electrodes. The mechanism was not tested by spectroscopy. Future work should test larger cells and longer cycling.'),
    ('Conclusion', 'We conclude that salt-templated porous carbon electrodes provide fast sodium storage at -20 C. The route supports 500 cycles with 88 percent retention and is simple to scale.'),
]

ZH_SECS = [
    ('摘要', '多孔碳电极在低温储能领域受到广泛关注。本文报道一种盐模板法制备的多孔碳电极，在零下20摄氏度、0.5 C 条件下可释放 191 mAh g-1 的比容量。该电极在 500 次循环后容量保持率为 88%，相关数据均为自造样例。'),
    ('引言', '钠离子电池在低温环境下存在钠离子传输缓慢的问题。已有工作多关注液态电解液，较少研究自支撑碳负极。盐模板法能否拓宽离子通道而不堵塞活性位点，仍是一个开放问题。'),
    ('方法', '将粒径 2 微米的氯化钠晶体与间苯二酚前驱体混合，并在 700 摄氏度下碳化 2 小时。所得粉末经去离子水洗涤以去除模板。扣式电池在惰性气氛手套箱中组装，并使用二甘醇二甲醚基电解液。'),
    ('结果', '优化后的电极在 0.2 C 下比容量达到 312 mAh g-1，在 5 C 下仍保持 171 mAh g-1。电极在 1 C 下循环 500 次后容量保持率为 88%，所有数值均来自虚构样例。'),
    ('局限', '本研究仅涉及两种电解液配方和 48 个电极。光谱表征尚未开展，机理仍有待验证。未来工作需要测试更大尺寸的电池以及更长的循环时间。'),
    ('结论', '综上所述，盐模板多孔碳电极能够在零下20摄氏度实现快速储钠。该路线在 500 次循环后保持 88% 的容量，工艺简单，具备放大潜力。'),
]


def paper_md(secs):
    out = []
    for h, body in secs:
        out += ['# ' + h, '', body, '']
    return '\n'.join(out)


def paper_txt(secs):
    out = []
    for h, body in secs:
        out += [h, '', body, '']
    return '\n'.join(out)


def paper_tex(secs):
    out = []
    for h, body in secs:
        out += ['\\section{' + h + '}', body, '']
    return '\n'.join(out)


if __name__ == '__main__':
    unittest.main()
