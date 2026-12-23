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
        self.assertEqual((v['passed'], v['failed'], v['total']), (15, 0, 15))
        names = [d['file'] for d in r['deliverables']]
        for f in ('deck.pptx', 'outline.json', 'evidence_map.json', 'paper_index.json', 'analysis.json',
                  'naive_compare.json', 'render_record.json', 'paper_normalized.txt', 'result.json'):
            self.assertIn(f, names)
            self.assertTrue(os.path.isfile(os.path.join(self.demo_out, f)), f)
        on_disk = rj(os.path.join(self.demo_out, 'result.json'))
        self.assertEqual(on_disk['case_id'], 'synthetic-slides-001')
        rr = r['render_record']
        pv = rr['previews'] or {}
        if rr['mode'] == 'html_fallback':
            self.assertFalse(rr['is_office_render'])
            self.assertEqual(pv.get('html_fallback'), 'preview.html')
            self.assertIn('preview.html', names)
            self.assertTrue(os.path.isfile(os.path.join(self.demo_out, 'preview.html')))
        else:
            self.assertEqual(rr['mode'], 'office_pdf')
            self.assertTrue(rr['is_office_render'])
            self.assertTrue(os.path.isfile(os.path.join(self.demo_out, 'preview.pdf')))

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
        self.assertEqual((r2['status'], r2['error']['code']), ('needs_input', 'template_missing'))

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
        self.assertIn('template_pptx_adapted', [c['code'] for c in res['changes']])
        rr = rj(os.path.join(out, 'render_record.json'))
        self.assertEqual(rr['template']['source_kind'], 'pptx-baseline')
        self.assertTrue(rr['template'].get('baseline'))
        self.assertGreaterEqual(len(rr['template']['baseline'].get('layout_names') or []), 1)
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
        names = ['result.json', 'outline.json', 'evidence_map.json', 'paper_index.json', 'analysis.json',
                 'naive_compare.json', 'render_record.json', 'paper_normalized.txt']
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
