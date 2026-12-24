'''Tests for the search-tracking skill (fictional, synthetic data only).'''
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / 'skills' / 'search-tracking'
SCRIPTS = SKILL / 'scripts'
ASSETS = SKILL / 'assets'
CLI = SCRIPTS / 'tracking.py'
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import track_core  # noqa: E402
import track_io  # noqa: E402
import track_naive  # noqa: E402
import track_run  # noqa: E402

W1 = {'start': '2025-04-01T00:00:00Z', 'end': '2025-04-08T00:00:00Z'}
W2 = {'start': '2025-04-08T00:00:00Z', 'end': '2025-04-15T00:00:00Z'}
W3 = {'start': '2025-04-15T00:00:00Z', 'end': '2025-04-22T00:00:00Z'}
W4 = {'start': '2025-04-22T00:00:00Z', 'end': '2025-04-29T00:00:00Z'}
OK = {'crossref': 'ok', 'europepmc': 'ok', 'arxiv': 'ok'}


def load(name):
    return json.loads((ASSETS / name).read_text(encoding='utf-8'))


def run_cli(*args):
    cmd = [sys.executable, '-B', '-X', 'utf8', str(CLI)] + [str(a) for a in args]
    return subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8')


def tmpdir():
    return tempfile.mkdtemp(prefix='st_test_')


def rec(doi, title, family='Doe', published='2025-04-02', created='2025-04-03T09:00:00Z',
        venue='Fictional Journal', typ='journal-article', **extra):
    out = {'DOI': doi, 'title': [title], 'author': [{'family': family, 'given': 'A'}],
           'container-title': [venue], 'published': published, 'created': created, 'type': typ}
    out.update(extra)
    return out


def rnd(rid, wid, span, records, status=None):
    out = {'round_id': rid, 'window_id': wid,
           'window': {'window_id': wid, 'start': span['start'], 'end': span['end']},
           'records': records}
    if status is not None:
        out['source_status'] = status
    return out


def mini(rounds, **sub):
    subscription = {'topic': 'lithium interphase', 'timezone': 'UTC'}
    subscription.update(sub)
    return {'case_id': 'fictional-test', 'subscription': subscription, 'rounds': rounds}


def disp(res):
    return {row['ref']: row['disposition'] for row in res['ledger']}


class SkillPackageTests(unittest.TestCase):
    def test_skill_files_and_frontmatter(self):
        names = sorted(str(p.relative_to(SKILL)).replace('\\', '/') for p in SKILL.rglob('*') if p.is_file())
        self.assertTrue(names)
        banned_ext = ('.pyc', '.jsonl', '.zip', '.png', '.jpg', '.jpeg', '.pdf', '.docx', '.pptx', '.xlsx')
        for name in names:
            self.assertFalse(name.endswith(banned_ext), name)
            self.assertNotIn('__pycache__', name)
            raw = (SKILL / name).read_bytes()
            self.assertFalse(raw.startswith(b'\xef\xbb\xbf'), name)
            raw.decode('utf-8')
        for required in ('SKILL.md', 'SUBMISSION.md', 'GITHUB_URL.txt', 'LICENSE.txt',
                         'references/rules.md', 'references/contract.md',
                         'assets/demo_case.json', 'assets/demo_truth.json', 'scripts/tracking.py'):
            self.assertIn(required, names)
        text = (SKILL / 'SKILL.md').read_text(encoding='utf-8')
        self.assertTrue(text.startswith('---\n'))
        front = text.split('---', 2)[1]
        self.assertRegex(front, r'(?m)^name:\s*search-tracking\s*$')
        desc = [ln for ln in front.splitlines() if ln.startswith('description:')]
        self.assertEqual(len(desc), 1)
        self.assertTrue(re.search(r'[\u4e00-\u9fff]', desc[0]))
        kw = [ln for ln in front.splitlines() if ln.startswith('keywords:')]
        self.assertEqual(len(kw), 1)
        self.assertIn('literature-tracking', kw[0])
        urls = (SKILL / 'GITHUB_URL.txt').read_text(encoding='utf-8').split('\n')
        self.assertEqual(urls[0], 'https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/search-tracking')
        self.assertEqual(urls[1], 'SKILL.md')
        lic = (SKILL / 'LICENSE.txt').read_text(encoding='utf-8')
        self.assertIn('MIT License', lic)
        self.assertIn('Copyright (c) 2026 Ynotfound', lic)
        case = load('demo_case.json')
        truth = load('demo_truth.json')
        self.assertIn('invented', case['note'].lower())
        self.assertIn('real publications', case['note'].lower())
        self.assertIn('fictional', truth['note'].lower())
        self.assertIn('SYNTHETIC FICTIONAL', case['title'])

    def test_io_parsers_and_timezone(self):
        tz, label, fallback = track_io.parse_tz('+08:00')
        self.assertFalse(fallback)
        self.assertEqual(label, 'UTC+08:00')
        self.assertEqual(tz.utcoffset(None).total_seconds(), 28800)
        tz2, label2, fb2 = track_io.parse_tz('Etc/GMT-8')
        self.assertFalse(fb2)
        self.assertEqual(tz2.utcoffset(None).total_seconds(), 28800)
        tz3, label3, fb3 = track_io.parse_tz('Not/AZone')
        self.assertTrue(fb3)
        day = track_io.parse_temporal('2025-04-02', tz)
        self.assertTrue(day['ok'])
        self.assertEqual(day['precision'], 'day')
        self.assertEqual(day['utc'], '2025-04-01T16:00:00Z')
        parts = track_io.parse_temporal({'date-parts': [[2025, 4]]}, track_io.parse_tz('UTC')[0])
        self.assertEqual(parts['precision'], 'month')
        self.assertEqual(parts['day'], '2025-04-01')
        text = track_io.parse_temporal('11 April 2025', track_io.parse_tz('UTC')[0])
        self.assertTrue(text['ok'])
        self.assertEqual(text['day'], '2025-04-11')
        self.assertEqual(track_io.norm_doi('https://doi.org/10.5555/ABC.1'), '10.5555/abc.1')
        self.assertEqual(track_io.split_arxiv('arXiv:2504.00102v3'), ('2504.00102', 3))
        self.assertEqual(track_io.split_arxiv('2504.00102'), ('2504.00102', 0))
        self.assertEqual(track_io.title_key('Interphase Chemistry: of Li-Metal'),
                         'interphase chemistry of li metal')

    def test_demo_pipeline_contract(self):
        case = load('demo_case.json')
        res = track_run.run_case(case)
        self.assertEqual(res['case_id'], 'fictional-demo-001')
        for key in ('case_id', 'skill', 'status', 'has_new', 'status_notes', 'subscription', 'input',
                    'windows', 'digests', 'reminders', 'ledger', 'works', 'state', 'uncertainty', 'counts', 'history'):
            self.assertIn(key, res)
        self.assertEqual(res['status'], 'partial')
        self.assertTrue(res['has_new'])
        counts = res['counts']
        self.assertEqual(counts['raw_records'], 31)
        self.assertEqual(counts['rounds_processed'], 5)
        self.assertEqual(counts['delivered_reminders'], 18)
        self.assertEqual(counts['deferred'], 0)
        self.assertEqual(counts['needs_review'], 1)
        self.assertEqual(counts['works_total'], 16)
        self.assertEqual([w['status'] for w in counts['per_window']],
                         ['complete', 'partial', 'complete', 'complete', 'complete'])
        self.assertEqual(track_run.check_invariants(res), [])
        codes = [n['code'] for n in res['status_notes']]
        for code in ('no_previous_snapshot', 'timezone_applied', 'partial_windows', 'undated_needs_review',
                     'metadata_conflicts', 'empty_windows'):
            self.assertIn(code, codes)
        self.assertEqual(res['windows'][0]['start'], '2025-03-31T16:00:00Z')
        self.assertEqual(res['windows'][0]['end'], '2025-04-07T16:00:00Z')
        self.assertEqual(len(res['reminders']), 18)
        self.assertEqual(res['state']['deferred'], [])
        self.assertEqual(res['input']['mode'], 'rounds')

    def test_demo_ledger_truth_and_invariants(self):
        case = load('demo_case.json')
        truth = load('demo_truth.json')
        res = track_run.run_case(case)
        naive = track_naive.naive_run(case)
        ev = track_naive.evaluate(res, truth, naive)
        ours = ev['methods'][0]
        self.assertEqual(ours['method'], 'search-tracking')
        self.assertEqual(ours['tp'], 18)
        self.assertEqual(ours['precision'], 1.0)
        self.assertEqual(ours['recall'], 1.0)
        self.assertEqual(ours['f1'], 1.0)
        self.assertEqual(ours['kind_accuracy'], 1.0)
        self.assertEqual(ours['duplicate_deliveries'], 0)
        self.assertEqual(ours['wrong_window'], 0)
        self.assertEqual(ours['unexpected'], 0)
        self.assertEqual(ev['record_dispositions']['matched'], 31)
        self.assertEqual(ev['record_dispositions']['total'], 31)
        self.assertEqual(ev['record_dispositions']['mismatches'], [])
        rows = disp(res)
        self.assertEqual(rows['R0012'], 'notified_published_version')
        self.assertEqual(rows['R0022'], 'notified_retraction')
        self.assertEqual(rows['R0023'], 'notified_correction')
        self.assertEqual(rows['R0026'], 'suppressed_notice_target_missing')
        self.assertEqual(rows['R0028'], 'suppressed_preprint_of_known_published')
        self.assertEqual(rows['R0031'], 'notified_revision')
        self.assertEqual(rows['R0005'], 'needs_review')
        self.assertEqual(rows['R0003'], 'out_of_window_future')
        self.assertEqual(rows['R0007'], 'out_of_window_past')

    def test_naive_baseline_contrast(self):
        case = load('demo_case.json')
        truth = load('demo_truth.json')
        res = track_run.run_case(case)
        naive = track_naive.naive_run(case)
        ev = track_naive.evaluate(res, truth, naive)
        ours, base = ev['methods'][0], ev['methods'][1]
        self.assertEqual(base['method'], 'naive')
        self.assertEqual(naive['counts']['deliveries'], 22)
        self.assertEqual(base['deliveries'], 22)
        self.assertLess(base['precision'], ours['precision'])
        self.assertLess(base['recall'], ours['recall'])
        self.assertLess(base['f1'], ours['f1'])
        self.assertEqual(base['precision'], 0.5455)
        self.assertEqual(base['recall'], 0.6667)
        self.assertEqual(base['f1'], 0.6)
        self.assertGreaterEqual(base['duplicate_deliveries'], 3)
        self.assertGreaterEqual(base['wrong_window'], 3)
        self.assertGreaterEqual(base['unexpected'], 4)
        self.assertTrue(naive['limitations'])


class EngineBehaviourTests(unittest.TestCase):
    def test_dedup_variants_single_reminder(self):
        r1 = rec('10.5555/fict.1001', 'Fictional lithium interphase growth study', family='Smith')
        r2 = rec('https://doi.org/10.5555/FICT.1001', 'fictional LITHIUM interphase growth study!',
                 family='Roberts', created='2025-04-04T09:00:00Z')
        r3 = {'id': '99000011', 'title': '<i>Fictional</i> lithium interphase growth study',
              'authorString': 'Smith R, Jones K.', 'journalTitle': 'J Fict Electrochem',
              'firstPublicationDate': '2025-04-03', 'indexed': '2025-04-03T10:00:00Z'}
        r4 = rec('10.5555/fict.1002', 'Fictional lithium interphase growth study', family='Zhao',
                 created='2025-04-05T09:00:00Z')
        case = mini([rnd('R1', 'W1', W1, {'crossref': [r1, r2, r4], 'europepmc': [r3]}, OK)])
        res = track_run.run_case(case)
        rows = disp(res)
        self.assertEqual(rows, {'R0001': 'notified_new_work', 'R0002': 'merged_duplicate',
                                'R0003': 'notified_new_work', 'R0004': 'merged_duplicate'})
        self.assertEqual(len(res['reminders']), 2)
        first = [w for w in res['works'] if w['doi'] == '10.5555/fict.1001'][0]
        self.assertEqual(first['title'], 'Fictional lithium interphase growth study')
        self.assertEqual(first['identity_confidence'], 'high')
        self.assertIn('europepmc', first['sources'])
        self.assertIn('crossref', first['sources'])
        self.assertEqual(first['author_count'], 1)
        self.assertEqual(first['authors'][0]['family'], 'Smith')
        self.assertEqual(len(first['versions']), 3)
        self.assertEqual(track_run.check_invariants(res), [])
    def test_preprint_chain_publish_and_revision(self):
        p1 = {'id': '2504.02001v1', 'title': 'Fictional lithium interphase transport in solid cells',
              'authors': ['Mbeki T'], 'published': '2025-04-02'}
        p2 = {'id': '2504.02002v1', 'title': 'Fictional lithium interphase growth in pouch cells',
              'authors': ['Okafor N'], 'published': '2025-04-02'}
        p2b = {'id': '2504.02002v2', 'title': 'Fictional lithium interphase growth in pouch cells and anodes',
               'authors': ['Okafor N'], 'published': '2025-04-09'}
        j1 = rec('10.5555/fict.2001', 'Fictional lithium interphase transport in solid cells',
                 family='Mbeki', published='2025-04-09', created='2025-04-10T09:00:00Z')
        case = mini([rnd('R1', 'W1', W1, {'arxiv': [p1, p2]}, OK),
                     rnd('R2', 'W2', W2, {'arxiv': [p2b], 'crossref': [j1]}, OK)], notify_preprints=True)
        res = track_run.run_case(case)
        self.assertEqual(disp(res), {'R0001': 'notified_new_work', 'R0002': 'notified_new_work',
                                     'R0003': 'notified_revision', 'R0004': 'notified_published_version'})
        self.assertEqual(len(res['reminders']), 4)
        self.assertEqual(len(res['works']), 2)
        transport = [w for w in res['works']
                     if w['title'] == 'Fictional lithium interphase transport in solid cells'][0]
        growth = [w for w in res['works']
                  if w['title'] == 'Fictional lithium interphase growth in pouch cells and anodes'][0]
        self.assertEqual(transport['doi'], '10.5555/fict.2001')
        self.assertEqual(transport['arxiv'], '2504.02001')
        self.assertEqual(len(transport['versions']), 2)
        self.assertIn('arxiv', transport['sources'])
        self.assertIn('crossref', transport['sources'])
        self.assertEqual(growth['doi'], '')
        self.assertEqual(growth['arxiv'], '2504.02002')
        self.assertEqual(len(growth['versions']), 2)
        kinds = {}
        for m in res['reminders']:
            kinds.setdefault(m['work_id'], []).append((m['window_id'], m['primary_kind'], m['version_label']))
        self.assertEqual(kinds[transport['work_id']],
                         [('W1', 'new_work', 'preprint'), ('W2', 'published_version', 'published')])
        self.assertEqual(kinds[growth['work_id']],
                         [('W1', 'new_work', 'preprint'), ('W2', 'revision', 'published')])
        pub = [m for m in res['reminders'] if m['primary_kind'] == 'published_version'][0]
        self.assertEqual(pub['sources'], ['crossref'])
        self.assertEqual(pub['doi'], '10.5555/fict.2001')
        self.assertEqual(track_run.check_invariants(res), [])

    def test_retraction_lifecycle_and_external_notice(self):
        a = rec('10.5555/fict.3001', 'Fictional lithium interphase stability study', family='Ito')
        retr = rec('10.5555/fict.3001.retract', 'Retraction: Fictional lithium interphase stability study',
                   family='Editorial Board', published='2025-04-17', created='2025-04-17T08:00:00Z',
                   typ='retraction', **{'update-to': [{'DOI': '10.5555/fict.3001', 'type': 'retraction'}]})
        retr2 = rec('10.5555/fict.3001.retract2', 'Retraction notice two: Fictional lithium interphase stability study',
                    family='Editorial Board', published='2025-04-24', created='2025-04-24T08:00:00Z',
                    typ='retraction', **{'update-to': [{'DOI': '10.5555/fict.3001', 'type': 'retraction'}]})
        ext = rec('10.5555/fict.9999.retract', 'Retraction: Fictional unrelated outside study',
                  family='Editorial Board', published='2025-04-24', created='2025-04-24T08:00:00Z',
                  typ='retraction', **{'update-to': [{'DOI': '10.5555/fict.8888', 'type': 'retraction'}]})
        case = mini([rnd('R1', 'W1', W1, {'crossref': [a]}, OK),
                     rnd('R2', 'W3', W3, {'crossref': [retr]}, OK),
                     rnd('R3', 'W4', W4, {'crossref': [retr2, ext]}, OK)])
        res = track_run.run_case(case)
        self.assertEqual(disp(res), {'R0001': 'notified_new_work', 'R0002': 'notified_retraction',
                                     'R0003': 'suppressed_already_retracted',
                                     'R0004': 'suppressed_notice_target_missing'})
        self.assertEqual([m['primary_kind'] for m in res['reminders']], ['new_work', 'retraction'])
        self.assertEqual(res['reminders'][1]['window_id'], 'W3')
        work = [w for w in res['works'] if w['doi'] == '10.5555/fict.3001'][0]
        self.assertEqual(work['work_status'], 'retracted')
        self.assertTrue(work['notice_refs'])
        self.assertEqual(track_run.check_invariants(res), [])

    def test_correction_and_relevance_gates(self):
        a = rec('10.5555/fict.3101', 'Fictional lithium interphase correction study', family='Ito')
        corr = rec('10.5555/fict.3101.corr', 'Corrigendum to Fictional lithium interphase correction study',
                   family='Editorial Board', published='2025-04-10', created='2025-04-10T08:00:00Z',
                   typ='correction', **{'update-to': [{'DOI': '10.5555/fict.3101', 'type': 'correction'}]})
        res = track_run.run_case(mini([rnd('R1', 'W1', W1, {'crossref': [a]}, OK),
                                       rnd('R2', 'W2', W2, {'crossref': [corr]}, OK)]))
        self.assertEqual(disp(res), {'R0001': 'notified_new_work', 'R0002': 'notified_correction'})
        self.assertEqual([m['primary_kind'] for m in res['reminders']], ['new_work', 'correction'])
        self.assertEqual(len(res['works']), 1)
        self.assertEqual(res['reminders'][1]['work_id'], res['works'][0]['work_id'])
        self.assertEqual(track_run.check_invariants(res), [])
        g1 = rec('10.5555/fict.4001', 'Fictional lithium interphase study with potassium additive', family='Park')
        g2 = rec('10.5555/fict.4002', 'Fictional sodium battery polymer electrolyte', family='Park')
        gated = track_run.run_case(mini([rnd('R1', 'W1', W1, {'crossref': [g1, g2]}, OK)],
                                        exclude_terms=['potassium'], require_topic_match=True))
        self.assertEqual(disp(gated), {'R0001': 'suppressed_excluded_term', 'R0002': 'suppressed_low_relevance'})
        self.assertEqual(gated['reminders'], [])
        self.assertFalse(gated['has_new'])
        self.assertEqual(track_run.check_invariants(gated), [])

    def test_notification_switches(self):
        pa = {'id': '2504.03001v1', 'title': 'Fictional lithium interphase preprint flag test',
              'authors': ['Kim S'], 'published': '2025-04-02'}
        res = track_run.run_case(mini([rnd('R1', 'W1', W1, {'arxiv': [pa]}, OK)]))
        self.assertEqual(disp(res), {'R0001': 'suppressed_preprint_notify_disabled'})
        self.assertEqual(res['reminders'], [])
        a = rec('10.5555/fict.9101', 'Fictional lithium interphase retraction flag study', family='Ito')
        rt = rec('10.5555/fict.9101.retract', 'Retraction: Fictional lithium interphase retraction flag study',
                 family='Editorial Board', published='2025-04-10', created='2025-04-10T08:00:00Z',
                 typ='retraction', **{'update-to': [{'DOI': '10.5555/fict.9101', 'type': 'retraction'}]})
        res = track_run.run_case(mini([rnd('R1', 'W1', W1, {'crossref': [a]}, OK),
                                       rnd('R2', 'W2', W2, {'crossref': [rt]}, OK)], notify_retraction=False))
        self.assertEqual(disp(res), {'R0001': 'notified_new_work', 'R0002': 'suppressed_retraction_notify_disabled'})
        self.assertEqual(len(res['reminders']), 1)
        a3 = rec('10.5555/fict.9201', 'Fictional lithium interphase correction flag study', family='Ito')
        cr = rec('10.5555/fict.9201.corr', 'Corrigendum to Fictional lithium interphase correction flag study',
                 family='Editorial Board', published='2025-04-10', created='2025-04-10T08:00:00Z',
                 typ='correction', **{'update-to': [{'DOI': '10.5555/fict.9201', 'type': 'correction'}]})
        res = track_run.run_case(mini([rnd('R1', 'W1', W1, {'crossref': [a3]}, OK),
                                       rnd('R2', 'W2', W2, {'crossref': [cr]}, OK)], notify_corrections=False))
        self.assertEqual(disp(res), {'R0001': 'notified_new_work', 'R0002': 'suppressed_correction_notify_disabled'})
        pv1 = {'id': '2504.04001v1', 'title': 'Fictional lithium interphase version flag study',
               'authors': ['Kim S'], 'published': '2025-04-02'}
        pv2 = {'id': '2504.04001v2', 'title': 'Fictional lithium interphase version flag study revised',
               'authors': ['Kim S'], 'published': '2025-04-09'}
        res = track_run.run_case(mini([rnd('R1', 'W1', W1, {'arxiv': [pv1]}, OK),
                                       rnd('R2', 'W2', W2, {'arxiv': [pv2]}, OK)],
                                      notify_preprints=True, notify_version_updates=False))
        self.assertEqual(disp(res), {'R0001': 'notified_new_work', 'R0002': 'suppressed_version_notify_disabled'})
        self.assertEqual(len(res['reminders']), 1)
        m1 = rec('10.5555/fict.9301', 'Fictional lithium interphase metadata flag study', family='Ito')
        m1b = rec('10.5555/fict.9301', 'Fictional lithium interphase metadata flag study', family='Ito',
                  venue='Fictional Journal Revised', created='2025-04-09T09:00:00Z')
        res = track_run.run_case(mini([rnd('R1', 'W1', W1, {'crossref': [m1]}, OK),
                                       rnd('R2', 'W2', W2, {'crossref': [m1b]}, OK)], notify_metadata=True))
        self.assertEqual(disp(res), {'R0001': 'notified_new_work', 'R0002': 'notified_metadata_update'})
        self.assertEqual([m['primary_kind'] for m in res['reminders']], ['new_work', 'metadata_update'])
        self.assertEqual(track_run.check_invariants(res), [])

    def test_digest_cap_and_carry_over(self):
        d = [rec('10.5555/fict.500%d' % i, 'Fictional lithium interphase digest topic number %s' % c,
                 family='Lee', created='2025-04-0%dT09:00:00Z' % (i + 1)) for i, c in enumerate('abc')]
        dn = rec('10.5555/fict.5009', 'Fictional lithium interphase digest topic newer', family='Lee',
                 created='2025-04-09T09:00:00Z')
        res = track_run.run_case(mini([rnd('R1', 'W1', W1, {'crossref': d}, OK),
                                       rnd('R2', 'W2', W2, {'crossref': [dn]}, OK)], max_items=2))
        self.assertEqual(disp(res), {'R0001': 'notified_new_work', 'R0002': 'notified_new_work',
                                     'R0003': 'deferred_digest_cap', 'R0004': 'notified_new_work'})
        self.assertEqual(len(res['reminders']), 4)
        w1 = [m for m in res['reminders'] if m['window_id'] == 'W1']
        w2 = [m for m in res['reminders'] if m['window_id'] == 'W2']
        self.assertEqual(len(w1), 2)
        self.assertEqual(len(w2), 2)
        self.assertFalse(any(m.get('carried_over') for m in w1))
        dig1, dig2 = res['digests']
        self.assertEqual(dig1['counts']['deferred'], 1)
        self.assertEqual(dig2['counts']['deferred'], 0)
        self.assertEqual(len(dig1['deferred']), 1)
        carried = dig1['deferred'][0]
        self.assertEqual(carried['since_window'], 'W1')
        first_w2 = w2[0]
        self.assertTrue(first_w2.get('carried_over'))
        self.assertEqual(first_w2['delivery_key'], carried['delivery_key'])
        self.assertEqual(first_w2['since_window'], 'W1')
        self.assertEqual(first_w2['work_id'], carried['work_id'])
        self.assertEqual(dig2['deferred'], [])
        self.assertEqual(res['state']['deferred'], [])
        self.assertEqual(track_run.check_invariants(res), [])

    def test_timezone_boundaries(self):
        l1 = {'start': '2025-04-01T00:00:00+08:00', 'end': '2025-04-08T00:00:00+08:00'}
        l2 = {'start': '2025-04-08T00:00:00+08:00', 'end': '2025-04-15T00:00:00+08:00'}
        times = ['2025-04-01T00:00:00+08:00', '2025-04-07T23:59:59+08:00', '2025-04-08T00:00:00+08:00',
                 '2025-03-31T23:59:59+08:00', '2025-04-15T00:00:00+08:00', '2025-04-02T00:00:00',
                 '2025-04-01T00:00:00Z']
        recs = [rec('10.5555/fict.600%d' % i, 'Fictional lithium interphase timezone boundary sample %s' % c,
                    family='Ng', created=t) for i, (c, t) in enumerate(zip('abcdefg', times))]
        for item in recs:
            del item['published']
        case = mini([rnd('R1', 'W1', l1, {'crossref': recs[:2] + recs[3:4] + recs[5:7]}, OK),
                     rnd('R2', 'W2', l2, {'crossref': recs[2:3] + recs[4:5]}, OK)], timezone='+08:00')
        res = track_run.run_case(case)
        self.assertEqual(res['windows'][0]['start'], '2025-03-31T16:00:00Z')
        self.assertEqual(res['windows'][0]['end'], '2025-04-07T16:00:00Z')
        self.assertEqual(res['windows'][0]['local_start'], '2025-04-01 00:00 +0800')
        self.assertEqual(res['windows'][1]['start'], '2025-04-07T16:00:00Z')
        self.assertEqual(disp(res), {'R0001': 'notified_new_work', 'R0002': 'notified_new_work',
                                     'R0003': 'out_of_window_past', 'R0004': 'notified_new_work',
                                     'R0005': 'notified_new_work', 'R0006': 'notified_new_work',
                                     'R0007': 'out_of_window_future'})
        by_ref = {r['ref']: r for r in res['ledger']}
        self.assertEqual(by_ref['R0003']['reason'], 'indexed_before_window_start')
        self.assertEqual(by_ref['R0007']['reason'], 'indexed_at_or_after_window_end')
        placed = {m['title'][-1]: m['window_id'] for m in res['reminders']}
        self.assertEqual(placed, {'a': 'W1', 'b': 'W1', 'f': 'W1', 'g': 'W1', 'c': 'W2'})
        self.assertIn('timezone_applied', [n['code'] for n in res['status_notes']])
        self.assertEqual(track_run.check_invariants(res), [])

    def test_late_indexed_and_unseen_backlog(self):
        n1 = rec('10.5555/fict.7000', 'Fictional lithium interphase normal first round', family='Ono')
        late = rec('10.5555/fict.7001', 'Fictional lithium interphase late indexed report', family='Ono',
                   published='2025-04-02', created='2025-04-09T09:00:00Z')
        old = rec('10.5555/fict.7002', 'Fictional lithium interphase unseen backlog report', family='Ono',
                  published='2025-04-02', created='2025-04-02T09:00:00Z')
        res = track_run.run_case(mini([rnd('R1', 'W1', W1, {'crossref': [n1]}, OK),
                                       rnd('R2', 'W2', W2, {'crossref': [late, old]}, OK)]))
        self.assertEqual(disp(res), {'R0001': 'notified_new_work', 'R0002': 'notified_new_work',
                                     'R0003': 'out_of_window_past'})
        by_ref = {r['ref']: r for r in res['ledger']}
        self.assertTrue(by_ref['R0002']['late_indexed'])
        self.assertEqual(by_ref['R0002']['window_id'], 'W2')
        self.assertTrue(by_ref['R0003']['unseen_backlog'])
        self.assertEqual(by_ref['R0003']['reason'], 'indexed_before_window_start')
        w2 = [m for m in res['reminders'] if m['window_id'] == 'W2'][0]
        self.assertTrue(w2['flags']['late_indexed'])
        self.assertEqual(w2['flags']['late_lag_days'], 6)
        self.assertEqual(res['uncertainty']['late_indexed'], ['R0002'])
        self.assertEqual(res['uncertainty']['out_of_window_past_unseen'], ['R0003'])
        self.assertEqual(track_run.check_invariants(res), [])

    def test_source_failure_pending_and_recovery(self):
        c1 = rec('10.5555/fict.8001', 'Fictional lithium interphase first round record', family='Silva')
        ep = {'id': '99000077', 'source': 'MED', 'pmid': '99000077', 'doi': '10.5555/fict.8002',
              'title': 'Fictional lithium interphase recovered record', 'authorString': 'Silva R.',
              'journalTitle': 'Fictional EPJ', 'firstPublicationDate': '2025-04-03',
              'indexed': '2025-04-03T10:00:00Z'}
        failed = {'crossref': 'ok', 'europepmc': 'rate_limited', 'arxiv': 'ok'}
        res1 = track_run.run_case(mini([rnd('R1', 'W1', W1, {'crossref': [c1]}, failed)]))
        self.assertEqual(res1['status'], 'partial')
        self.assertEqual(res1['windows'][0]['status'], 'partial')
        self.assertEqual(res1['windows'][0]['sources_failed'], {'europepmc': 'rate_limited'})
        self.assertEqual(res1['windows'][0]['pending_sources'], ['europepmc'])
        pend = res1['state']['pending_sources']['europepmc']
        self.assertEqual(pend['since'], '2025-04-01T00:00:00Z')
        self.assertEqual(pend['attempts'], 1)
        self.assertEqual(pend['last_error'], 'rate_limited')
        self.assertEqual(pend['last_window'], 'W1')
        self.assertIn('partial_sources', res1['digests'][0]['notes'])
        r2 = rnd('R2', 'W2', W2, {'europepmc': [ep]}, OK)
        r2['snapshot'] = res1['state']
        res2 = track_run.run_case(mini([r2]))
        self.assertEqual(res2['input']['snapshot_mode'], 'state')
        self.assertEqual(res2['status'], 'complete')
        self.assertEqual(len(res2['windows']), 1)
        self.assertEqual(res2['windows'][0]['window_id'], 'W2')
        self.assertEqual(res2['windows'][0]['status'], 'complete')
        self.assertEqual(res2['windows'][0]['sources_recovered'], ['europepmc'])
        self.assertEqual(res2['windows'][0]['pending_sources'], [])
        self.assertIn('recovered_sources', res2['windows'][0]['notes'])
        self.assertEqual(res2['state']['pending_sources'], {})
        self.assertEqual(disp(res2), {'R0001': 'notified_new_work'})
        flags = res2['reminders'][0]['flags']
        self.assertTrue(flags['recovered'])
        self.assertEqual(flags['recovered_from'], ['2025-04-01T00:00:00Z'])
        self.assertTrue(flags['late_indexed'])
        self.assertEqual(res2['uncertainty']['recovered'], ['R0001'])
        self.assertEqual(res2['counts']['revision_base'], 1)
        self.assertEqual(res2['state']['revision'], 2)
        self.assertEqual(res2['input']['inherited_work_ids'], [w['work_id'] for w in res1['works']])
        self.assertEqual(track_run.check_invariants(res1), [])
        self.assertEqual(track_run.check_invariants(res2), [])

    def test_undated_and_missing_metadata(self):
        u1 = {'DOI': '10.5555/fict.9001', 'title': ['Fictional lithium interphase undated report'],
              'author': [{'family': 'Diaz', 'given': 'A'}], 'type': 'journal-article'}
        u2 = {'DOI': '10.5555/fict.9002', 'title': ['Fictional lithium interphase authorless report'],
              'published': '2025-04-02', 'created': '2025-04-03T09:00:00Z', 'type': 'journal-article'}
        res = track_run.run_case(mini([rnd('R1', 'W1', W1, {'crossref': [u1, u2]}, OK)]))
        self.assertEqual(disp(res), {'R0001': 'needs_review', 'R0002': 'notified_new_work'})
        by_ref = {r['ref']: r for r in res['ledger']}
        self.assertEqual(by_ref['R0001']['reason'], 'undated_record')
        self.assertIn('undated', by_ref['R0001']['issues'])
        self.assertIn('missing_authors', by_ref['R0002']['issues'])
        self.assertEqual(res['uncertainty']['undated_records'], ['R0001'])
        self.assertEqual(res['counts']['needs_review'], 1)
        self.assertEqual(res['status'], 'partial')
        self.assertIn('undated_needs_review', [n['code'] for n in res['status_notes']])
        self.assertEqual(len(res['reminders']), 1)
        work = [w for w in res['works'] if w['doi'] == '10.5555/fict.9002'][0]
        self.assertEqual(res['reminders'][0]['work_id'], work['work_id'])
        self.assertEqual(track_run.check_invariants(res), [])

    def test_snapshot_roundtrip_and_replay(self):
        a = rec('10.5555/fict.3001', 'Fictional lithium interphase stability study', family='Ito')
        base = mini([rnd('R1', 'W1', W1, {'crossref': [a]}, OK)])
        first = track_run.run_case(base)
        self.assertEqual(disp(first), {'R0001': 'notified_new_work'})
        again = rnd('R2', 'W2', W2, {'crossref': [rec('10.5555/fict.3001',
                                                       'Fictional lithium interphase stability study',
                                                       family='Ito', created='2025-04-09T09:00:00Z')]}, OK)
        again['snapshot'] = first['state']
        res = track_run.run_case(mini([again]))
        self.assertEqual(res['input']['snapshot_mode'], 'state')
        self.assertEqual(disp(res), {'R0001': 'suppressed_duplicate'})
        self.assertEqual(res['reminders'], [])
        self.assertFalse(res['has_new'])
        self.assertEqual(res['counts']['delivered_reminders'], 0)
        self.assertEqual(res['counts']['revision_base'], 1)
        self.assertEqual(res['state']['revision'], 2)
        self.assertEqual(res['input']['inherited_work_ids'], [w['work_id'] for w in first['works']])
        self.assertEqual([w['work_id'] for w in res['works']], [w['work_id'] for w in first['works']])
        self.assertEqual(track_run.check_invariants(res), [])
        two = mini([rnd('R1', 'W1', W1, {'crossref': [a]}, OK),
                    rnd('R2', 'W2', W2, {'crossref': [rec('10.5555/fict.3002',
                                                          'Fictional lithium interphase second round work',
                                                          family='Ito', created='2025-04-09T09:00:00Z')]}, OK)])
        rep = track_run.replay_check(two)
        self.assertTrue(rep['replayed'])
        self.assertTrue(rep['ok'])
        self.assertEqual(rep['replay_deliveries'], 0)
        self.assertTrue(rep['works_identical'])
        self.assertTrue(rep['delivered_ledger_identical'])
        demo_rep = track_run.replay_check(load('demo_case.json'))
        self.assertTrue(demo_rep['ok'])
        self.assertEqual(demo_rep['replay_deliveries'], 0)

    def test_extract_records_envelopes(self):
        arx = {'id': '2504.09001v1', 'title': 'Fictional lithium interphase envelope sample',
               'authors': ['Tan H'], 'published': '2025-04-02'}
        ep = {'id': '99000088', 'source': 'MED', 'pmid': '99000088',
              'title': 'Fictional lithium interphase envelope epmc', 'authorString': 'Tan H.',
              'firstPublicationDate': '2025-04-03'}
        env = {'crossref': {'message': {'items': [
                   rec('10.5555/fict.9901', 'Fictional lithium interphase envelope one'),
                   rec('10.5555/fict.9902', 'Fictional lithium interphase envelope two')]}},
               'europepmc': {'resultList': {'result': [ep]}}, 'arxiv': [arx]}
        pairs = track_core.extract_records(env)
        self.assertEqual([h for h, _ in pairs], ['crossref', 'crossref', 'europepmc', 'arxiv'])
        self.assertEqual(len(pairs), 4)
        wrapped = track_core.extract_records(
            {'message': rec('10.5555/fict.9903', 'Fictional lithium interphase envelope three')})
        self.assertEqual([h for h, _ in wrapped], ['crossref'])
        self.assertEqual(track_core.extract_records(None), [])
        self.assertEqual(track_core.extract_records({'esearchresult': {'count': '0'}}), [])

    def test_deterministic_outputs(self):
        case = load('demo_case.json')
        a = track_run.outputs_of(track_run.run_case(case))
        b = track_run.outputs_of(track_run.run_case(json.loads(json.dumps(case))))
        self.assertEqual(sorted(a), ['digests.json', 'files.json', 'ledger.json', 'reminders.json',
                                     'result.json', 'state.json', 'summary.json'])
        for name in a:
            self.assertEqual(a[name], b[name], name)
            self.assertTrue(a[name].endswith(b'\n'), name)
            self.assertFalse(a[name].startswith(b'\xef\xbb\xbf'), name)
            a[name].decode('utf-8')
        manifest = json.loads(a['files.json'].decode('utf-8'))
        self.assertEqual(sorted(manifest), [n for n in sorted(a) if n != 'files.json'])
        for name, digest in manifest.items():
            self.assertEqual(hashlib.sha256(a[name]).hexdigest(), digest)
        d1, d2 = tmpdir(), tmpdir()
        r1 = run_cli('demo', d1)
        r2 = run_cli('demo', d2)
        self.assertEqual(r1.returncode, 0, r1.stderr)
        self.assertEqual(r2.returncode, 0, r2.stderr)
        for name in ('result.json', 'state.json', 'ledger.json', 'reminders.json', 'digests.json',
                     'summary.json', 'files.json'):
            self.assertEqual((Path(d1) / name).read_bytes(), (Path(d2) / name).read_bytes(), name)
        self.assertTrue((Path(d1) / 'evidence' / 'evaluation.json').is_file())
        self.assertTrue((Path(d1) / 'evidence' / 'baseline.json').is_file())

    def test_cli_run_verify_replay_and_strict(self):
        tmp = Path(tmpdir())
        case = mini([rnd('R1', 'W1', W1, {'crossref': [rec('10.5555/fict.7501',
                                                          'Fictional lithium interphase partial sample',
                                                          family='Ono')]},
                           {'crossref': 'ok', 'europepmc': 'rate_limited', 'arxiv': 'ok'})])
        case_path = tmp / 'case.json'
        case_path.write_text(json.dumps(case), encoding='utf-8')
        outdir = tmp / 'out'
        result_path = tmp / 'result.json'
        cp = run_cli('run', case_path, outdir, '--result', result_path)
        self.assertEqual(cp.returncode, 0, cp.stderr)
        written = json.loads(result_path.read_text(encoding='utf-8'))
        self.assertEqual(written['case_id'], 'fictional-test')
        self.assertEqual(written['status'], 'partial')
        self.assertEqual(written['state']['pending_sources']['europepmc']['last_error'], 'rate_limited')
        self.assertIn('subscription', written)
        self.assertEqual(sorted(p.name for p in outdir.iterdir()),
                         ['digests.json', 'files.json', 'ledger.json', 'reminders.json', 'result.json',
                          'state.json', 'summary.json'])
        self.assertEqual(written, json.loads((outdir / 'result.json').read_text(encoding='utf-8')))
        cp = run_cli('verify', case_path, outdir)
        self.assertEqual(cp.returncode, 0, cp.stderr)
        self.assertTrue(json.loads(cp.stdout)['verified'])
        cp = run_cli('verify', case_path, outdir, '--strict')
        self.assertEqual(cp.returncode, 3)
        cp = run_cli('replay', case_path)
        self.assertEqual(cp.returncode, 0, cp.stderr)
        rep = json.loads(cp.stdout)
        self.assertTrue(rep['ok'])
        self.assertEqual(rep['replay_deliveries'], 0)
        cp = run_cli('run', case_path, outdir)
        self.assertEqual(cp.returncode, 2)
        self.assertIn('output directory is not empty', cp.stderr)
        cp = run_cli('run', case_path, outdir, '--force')
        self.assertEqual(cp.returncode, 0, cp.stderr)

    def test_cli_error_handling(self):
        tmp = Path(tmpdir())
        cp = run_cli('inspect', tmp / 'nope.json')
        self.assertEqual(cp.returncode, 2)
        self.assertIn('missing input file: nope.json', cp.stderr)
        bad = tmp / 'bad.json'
        bad.write_text('{bad', encoding='utf-8')
        cp = run_cli('inspect', bad)
        self.assertEqual(cp.returncode, 2)
        self.assertIn('invalid JSON in bad.json at line 1 column 2', cp.stderr)
        arr = tmp / 'arr.json'
        arr.write_text('[1, 2]', encoding='utf-8')
        cp = run_cli('inspect', arr)
        self.assertEqual(cp.returncode, 2)
        self.assertIn('must be a JSON object', cp.stderr)
        overlay = tmp / 'overlay.json'
        overlay.write_text('[1]', encoding='utf-8')
        cp = run_cli('run', ASSETS / 'demo_case.json', tmp / 'o1', '--config', overlay)
        self.assertEqual(cp.returncode, 2)
        self.assertIn('config overlay must be a JSON object', cp.stderr)
        rev = tmp / 'rev.json'
        rev.write_text(json.dumps(mini([rnd('R1', 'W1', {'start': W1['end'], 'end': W1['start']}, {})])),
                       encoding='utf-8')
        cp = run_cli('run', rev, tmp / 'o2')
        self.assertEqual(cp.returncode, 2)
        self.assertIn('window W1 end must be after start', cp.stderr)
        cp = run_cli('demo', tmp / 'o1')
        self.assertEqual(cp.returncode, 0, cp.stderr)
        cp = run_cli('demo', tmp / 'o1')
        self.assertEqual(cp.returncode, 2)
        self.assertIn('choose a new output directory', cp.stderr)
        out = tmp / 'o3'
        cp = run_cli('run', ASSETS / 'demo_case.json', out)
        self.assertEqual(cp.returncode, 0, cp.stderr)
        target = out / 'result.json'
        target.write_text(target.read_text(encoding='utf-8') + ' ', encoding='utf-8')
        cp = run_cli('verify', ASSETS / 'demo_case.json', out)
        self.assertEqual(cp.returncode, 2)
        self.assertIn('outputs differ', cp.stderr)
        self.assertIn('result.json', cp.stderr)
        cp = run_cli('baseline', ASSETS / 'demo_case.json', tmp / 'baseline.json')
        self.assertEqual(cp.returncode, 0, cp.stderr)
        base = json.loads((tmp / 'baseline.json').read_text(encoding='utf-8'))
        self.assertEqual(base['method'], 'naive')
        self.assertEqual(base['counts']['deliveries'], 22)

    def test_overlay_config_changes_behavior(self):
        case = load('demo_case.json')
        base = track_run.run_case(case)
        over = track_run.run_case(case, {'max_items': 2})
        self.assertEqual(base['subscription']['max_items'], 5)
        self.assertEqual(over['subscription']['max_items'], 2)
        self.assertEqual((base['counts']['delivered_reminders'], base['counts']['deferred']), (18, 0))
        self.assertEqual((over['counts']['delivered_reminders'], over['counts']['deferred']), (10, 8))
        self.assertEqual(over['counts']['raw_records'], 31)
        self.assertEqual(over['counts']['works_total'], 16)
        self.assertEqual(over['counts']['needs_review'], 1)
        self.assertEqual(over['status'], 'partial')
        self.assertEqual(over['case_id'], base['case_id'])
        self.assertEqual(track_run.check_invariants(over), [])
        keys = {m['delivery_key'] for m in over['reminders']}
        deferred_keys = {d['delivery_key'] for d in over['state']['deferred']}
        self.assertEqual(len(keys), 10)
        self.assertEqual(len(deferred_keys), 8)
        self.assertFalse(keys & deferred_keys)


class RealWorldAdapterTests(unittest.TestCase):
    def test_europepmc_index_date_and_comment_correction(self):
        ep = {'id': '99000101', 'source': 'MED', 'pmid': '99000101', 'doi': '10.5555/fict.epmc1',
              'title': 'Fictional lithium interphase europepmc index sample', 'authorString': 'Tanaka H.',
              'journalTitle': 'Fictional J Power', 'firstPublicationDate': '2025-04-02',
              'firstIndexDate': '2025-04-10',
              'journalInfo': {'volume': '1', 'dateOfPublication': '2025 Apr',
                              'journal': {'title': 'Fictional J Power'}}}
        res = track_run.run_case(mini([rnd('R1', 'W2', W2, {'europepmc': [ep]}, OK)]))
        self.assertEqual(disp(res), {'R0001': 'notified_new_work'})
        row = res['ledger'][0]
        self.assertEqual(row['indexed_from'], 'firstIndexDate')
        self.assertEqual(row['indexed_utc'], '2025-04-10T00:00:00Z')
        self.assertNotIn('unparsed_date', row['issues'])
        self.assertEqual(res['works'][0]['venue'], 'Fictional J Power')
        notice = {'id': '99000102', 'source': 'MED', 'pmid': '99000102',
                  'doi': '10.5555/fict.epmc1.retract',
                  'title': 'Retraction: Fictional lithium interphase europepmc index sample',
                  'authorString': 'Editorial', 'journalTitle': 'Fictional J Power',
                  'firstPublicationDate': '2025-04-16', 'firstIndexDate': '2025-04-16',
                  'commentCorrectionList': {'commentCorrection': [
                      {'id': '99000101', 'source': 'MED', 'type': 'Retraction of'}]}}
        res2 = track_run.run_case(mini([rnd('R1', 'W2', W2, {'europepmc': [ep]}, OK),
                                        rnd('R2', 'W3', W3, {'europepmc': [notice]}, OK)]))
        self.assertEqual(disp(res2), {'R0001': 'notified_new_work', 'R0002': 'notified_retraction'})
        self.assertEqual(len(res2['works']), 1)
        self.assertEqual(res2['works'][0]['work_status'], 'retracted')
        self.assertEqual(track_run.check_invariants(res2), [])

    def test_round_import_timestamp_anchor(self):
        undated = {'DOI': '10.5555/fict.import1',
                   'title': ['Fictional lithium interphase undated import'],
                   'author': [{'family': 'Diaz'}]}
        old = rec('10.5555/fict.import2', 'Fictional lithium interphase old publication import',
                  family='Diaz', published='2024-01-05')
        del old['created']
        round1 = rnd('R1', 'W1', W1, {'crossref': [undated, old]}, OK)
        round1['imported_at'] = '2025-04-03T10:00:00Z'
        res = track_run.run_case(mini([round1]))
        self.assertEqual(disp(res), {'R0001': 'notified_new_work', 'R0002': 'notified_new_work'})
        rows = {r['ref']: r for r in res['ledger']}
        self.assertEqual(rows['R0001']['indexed_from'], 'round_import')
        self.assertEqual(rows['R0001']['indexed_utc'], '2025-04-03T10:00:00Z')
        self.assertIn('round_import_time', rows['R0001']['issues'])
        self.assertNotIn('undated', rows['R0001']['issues'])
        self.assertEqual(rows['R0002']['indexed_from'], 'round_import')
        self.assertIn('round_import_window', rows['R0002']['issues'])
        self.assertEqual(res['status'], 'complete')
        self.assertIn('round_import_anchor', [n['code'] for n in res['status_notes']])
        self.assertEqual(res['uncertainty']['round_import_anchor'], ['R0001', 'R0002'])
        self.assertEqual(track_run.check_invariants(res), [])

    def test_case_file_references_and_assigned_replay(self):
        tmp = Path(tmpdir())
        response = {'message': {'items': [
            rec('10.5555/fict.ref1', 'Fictional lithium interphase referenced file sample', family='Ono')]}}
        (tmp / 'crossref_r1.json').write_text(json.dumps(response), encoding='utf-8')
        case = {'case_id': 'fictional-ref-001', 'subscription': {'topic': 'lithium interphase'},
                'windows': [{'window_id': 'W1', 'start': W1['start'], 'end': W1['end']}],
                'records': {'crossref': 'crossref_r1.json'}}
        (tmp / 'case.json').write_text(json.dumps(case), encoding='utf-8')
        out = tmp / 'out'
        cp = run_cli('run', tmp / 'case.json', out, '--result', out / 'result.json')
        self.assertEqual(cp.returncode, 0, cp.stderr)
        written = json.loads((out / 'result.json').read_text(encoding='utf-8'))
        self.assertEqual(disp(written), {'R0001': 'notified_new_work'})
        self.assertEqual(written['ledger'][0]['doi'], '10.5555/fict.ref1')
        cp = run_cli('inspect', tmp / 'case.json')
        self.assertEqual(cp.returncode, 0, cp.stderr)
        info = json.loads(cp.stdout)
        self.assertIn('crossref_r1.json', info['available_input_files'])
        self.assertFalse(any(w.startswith('no_records_recognized') for w in info['warnings']))
        self.assertTrue(any(w.startswith('no_previous_snapshot') for w in info['warnings']))
        self.assertIn('contract_fields', info)
        cp = run_cli('replay', tmp / 'case.json')
        self.assertEqual(cp.returncode, 0, cp.stderr)
        rep = json.loads(cp.stdout)
        self.assertTrue(rep['ok'])
        self.assertEqual(rep['replay_deliveries'], 0)

    def test_zero_records_honesty_and_contract(self):
        case = {'case_id': 'fictional-empty-001', 'subscription': {'topic': 'lithium interphase'},
                'records': [],
                'output_contract': {'required_fields': ['candidates', 'evidence', 'omissions',
                                                        'new_items', 'custom_field']}}
        res = track_run.run_case(case)
        self.assertEqual(res['status'], 'partial')
        codes = [n['code'] for n in res['status_notes']]
        self.assertIn('no_records_extracted', codes)
        self.assertEqual(res['ledger'], [])
        self.assertEqual(res['candidates'], [])
        self.assertIn('evidence', res)
        self.assertIn('omissions', res)
        self.assertTrue(res['limitations'])
        self.assertEqual(res['new_items'], res['candidates'])
        self.assertEqual(res['contract']['declared_fields'],
                         ['candidates', 'evidence', 'omissions', 'new_items', 'custom_field'])
        self.assertEqual(res['contract']['unfilled_fields'], ['custom_field'])
        self.assertEqual(res['contract']['auto_filled_aliases'], {'new_items': 'candidates'})
        self.assertEqual(track_run.check_invariants(res), [])

    def test_deliverable_sections_on_demo(self):
        res = track_run.run_case(load('demo_case.json'))
        self.assertEqual(len(res['candidates']), res['counts']['works_total'])
        self.assertEqual([c['rank'] for c in res['candidates']], list(range(1, len(res['candidates']) + 1)))
        self.assertTrue(res['candidates'][0]['decision'].startswith('notified:'))
        self.assertTrue(res['evidence']['records'])
        self.assertEqual(len(res['evidence']['reminders']), len(res['reminders']))
        self.assertEqual(res['omissions']['needs_review'][0]['ref'], 'R0005')
        self.assertIn('R0003', res['omissions']['out_of_window_future'])
        self.assertIn('R0007', res['omissions']['out_of_window_past'])
        self.assertEqual(res['uncertainty']['round_import_anchor'], [])
        self.assertEqual(track_run.check_invariants(res), [])


class V3FixTests(unittest.TestCase):
    def test_assigned_windows_pool_no_duplicate_refs(self):
        a = rec('10.5555/fict.8101', 'Fictional lithium interphase assigned window one', family='Ono',
                published='2025-04-02', created='2025-04-03T09:00:00Z')
        b = rec('10.5555/fict.8102', 'Fictional lithium interphase assigned window two', family='Ono',
                published='2025-04-09', created='2025-04-10T09:00:00Z')
        case = {'case_id': 'fictional-assigned-001', 'subscription': {'topic': 'lithium interphase'},
                'windows': [{'window_id': 'W1', 'start': W1['start'], 'end': W1['end']},
                            {'window_id': 'W2', 'start': W2['start'], 'end': W2['end']}],
                'records': [a, b]}
        res = track_run.run_case(case)
        self.assertEqual(res['counts']['raw_records'], 2)
        self.assertEqual([r['ref'] for r in res['ledger']], ['R0001', 'R0002'])
        self.assertEqual({r['ref']: (r['disposition'], r['window_id']) for r in res['ledger']},
                         {'R0001': ('notified_new_work', 'W1'), 'R0002': ('notified_new_work', 'W2')})
        self.assertEqual([(m['refs'], m['window_id']) for m in res['reminders']],
                         [(['R0001'], 'W1'), (['R0002'], 'W2')])
        self.assertEqual(track_run.check_invariants(res), [])

    def test_assigned_windows_import_anchor_in_later_window(self):
        undated = {'DOI': '10.5555/fict.8201', 'title': ['Fictional lithium interphase assigned undated'],
                   'author': [{'family': 'Diaz'}]}
        case = {'case_id': 'fictional-assigned-002', 'subscription': {'topic': 'lithium interphase'},
                'windows': [{'window_id': 'W1', 'start': W1['start'], 'end': W1['end']},
                            {'window_id': 'W2', 'start': W2['start'], 'end': W2['end']}],
                'imported_at': '2025-04-09T10:00:00Z', 'records': [undated]}
        res = track_run.run_case(case)
        self.assertEqual(disp(res), {'R0001': 'notified_new_work'})
        self.assertEqual(res['ledger'][0]['window_id'], 'W2')
        self.assertEqual(res['ledger'][0]['indexed_from'], 'round_import')
        self.assertEqual(track_run.check_invariants(res), [])

    def test_paused_subscription_blocks_delivery(self):
        case = load('demo_case.json')
        base = track_run.run_case(case)
        paused = track_run.run_case(case, {'paused': True})
        self.assertFalse(base['subscription']['paused'])
        self.assertTrue(paused['subscription']['paused'])
        self.assertEqual(paused['reminders'], [])
        self.assertFalse(paused['has_new'])
        self.assertEqual(paused['counts']['delivered_reminders'], 0)
        self.assertEqual(paused['counts']['raw_records'], base['counts']['raw_records'])
        self.assertIn('subscription_paused', [n['code'] for n in paused['status_notes']])
        self.assertTrue(any(r['disposition'] == 'suppressed_subscription_paused' for r in paused['ledger']))
        self.assertFalse(any(r['disposition'].startswith('notified_') for r in paused['ledger']))
        self.assertEqual(track_run.check_invariants(paused), [])
        resumed = track_run.run_case(case, {'paused': False})
        self.assertEqual(len(resumed['reminders']), len(base['reminders']))
        status_paused = track_run.run_case(
            {'case_id': 'fictional-paused-001', 'subscription': {'topic': 'lithium interphase', 'status': 'paused'},
             'records': [rec('10.5555/fict.8251', 'Fictional lithium interphase paused status sample')]})
        self.assertTrue(status_paused['subscription']['paused'])
        self.assertEqual(status_paused['reminders'], [])

    def test_compact_deliverables_and_contract_aliases(self):
        res = track_run.run_case(load('demo_case.json'))
        for cand in res['candidates']:
            self.assertNotIn('terms', cand['relevance'])
            self.assertLessEqual(len(cand['authors']), 5)
        notified = [c for c in res['candidates'] if c['decision'].startswith('notified:')]
        self.assertTrue(notified)
        self.assertTrue(all(c.get('delivery_key') for c in notified))
        for entry in res['evidence']['records'].values():
            self.assertEqual(sorted(entry), ['disposition', 'indexed_from', 'indexed_utc', 'posted_day',
                                             'published_day', 'reason', 'source', 'window_id', 'work_id'])
        for entry in res['evidence']['reminders'].values():
            self.assertEqual(sorted(entry), ['refs', 'window_id', 'work_id'])
        self.assertIn('record_detail', res['evidence']['rules'])
        self.assertIn('reminder_detail', res['evidence']['rules'])
        contract_case = {'case_id': 'fictional-contract-001',
                         'subscription': {'topic': 'lithium interphase'},
                         'output_contract': {'required': ['new_items', 'changed_items', 'status'],
                                             'optional': ['notes']},
                         'records': [rec('10.5555/fict.8301', 'Fictional lithium interphase contract sample')]}
        cres = track_run.run_case(contract_case)
        self.assertEqual(cres['contract']['declared_fields'], ['new_items', 'changed_items', 'status'])
        self.assertEqual(cres['contract']['auto_filled_aliases'],
                         {'new_items': 'candidates', 'changed_items': 'candidates'})
        self.assertEqual(cres['new_items'], cres['candidates'])
        self.assertEqual(cres['contract']['unfilled_fields'], [])
        self.assertEqual(track_run.check_invariants(cres), [])

    def test_result_file_is_compact_valid_json(self):
        tmp = Path(tmpdir())
        case_path = tmp / 'case.json'
        case_path.write_text(json.dumps(mini([rnd('R1', 'W1', W1, {'crossref': [
            rec('10.5555/fict.8401', 'Fictional lithium interphase compact result sample')]}, OK)])),
            encoding='utf-8')
        outdir = tmp / 'out'
        result_path = tmp / 'result.json'
        cp = run_cli('run', case_path, outdir, '--result', result_path)
        self.assertEqual(cp.returncode, 0, cp.stderr)
        raw = result_path.read_bytes()
        self.assertTrue(raw.endswith(b'\n'))
        self.assertNotIn(b'\n  ', raw)
        self.assertEqual(json.loads(raw.decode('utf-8')),
                         json.loads((outdir / 'result.json').read_text(encoding='utf-8')))


class V4RobustnessTests(unittest.TestCase):
    def test_crossref_datetime_and_epoch_parsing(self):
        tz, _lbl, fb = track_io.parse_tz('UTC')
        self.assertFalse(fb)
        p = track_io.parse_temporal({'date-time': '2025-04-05T10:00:00Z', 'timestamp': 1743847200000}, tz)
        self.assertTrue(p['ok'])
        self.assertEqual(p['day'], '2025-04-05')
        self.assertEqual(p['utc'], '2025-04-05T10:00:00Z')
        for raw in (1743847200000, 1743847200, '1743847200000', 1743847200000000, '1743847200000000'):
            got = track_io.parse_temporal(raw, tz)
            self.assertTrue(got['ok'], raw)
            self.assertEqual(got['day'], '2025-04-05')
        rec_one = rec('10.5555/fict.9101', 'Fictional lithium interphase timestamp anchor sample',
                      published='2025-04-02', created={'date-time': '2025-04-05T10:00:00Z', 'timestamp': 1743847200000})
        case = mini([rnd('R1', 'W1', W1, {'crossref': [rec_one]})])
        res = track_run.run_case(case)
        row = res['ledger'][0]
        self.assertEqual(row['indexed_from'], 'created')
        self.assertEqual(row['indexed_utc'], '2025-04-05T10:00:00Z')
        self.assertNotIn('unparsed_date', row['issues'])
        self.assertNotIn('date_fallback', row['issues'])

    def test_round_source_payloads_and_source_status(self):
        crossref = {'message': {'items': [{
            'DOI': '10.5555/fict.9201', 'title': ['Fictional lithium interphase payload crossref work'],
            'author': [{'family': 'Kim', 'given': 'J'}], 'container-title': ['Fictional Journal'],
            'published': {'date-parts': [[2025, 4, 2]]},
            'indexed': {'date-time': '2025-04-05T10:00:00Z', 'timestamp': 1743847200000},
            'type': 'journal-article',
            'reference': [{'DOI': '10.5555/fict.ref1', 'article-title': 'Fictional reference one', 'year': '2024'}]}]}}
        epmc = {'resultList': {'result': [{
            'id': 'MED:9202', 'pmid': '92020001', 'title': 'Fictional lithium interphase payload epmc work',
            'authorString': 'Lee S.', 'journalTitle': 'Fictional Journal',
            'firstPublicationDate': '2025-04-02', 'indexed': '2025-04-06T00:00:00Z'}]}}
        case = mini([{'round_id': 'R1', 'window_id': 'W1',
                      'window': {'start': W1['start'], 'end': W1['end']},
                      'captured_at': '2025-04-07T10:00:00Z',
                      'sources': {'crossref': crossref, 'europepmc': epmc},
                      'failed_sources': ['arxiv']}])
        res = track_run.run_case(case)
        self.assertEqual(res['counts']['raw_records'], 2)
        self.assertEqual({r['source'] for r in res['ledger']}, {'crossref', 'europepmc'})
        row = next(r for r in res['ledger'] if r['source'] == 'crossref')
        self.assertEqual(row['indexed_from'], 'indexed')
        self.assertEqual(row['indexed_utc'], '2025-04-05T10:00:00Z')
        self.assertEqual(row['disposition'], 'notified_new_work')
        self.assertEqual(res['reference_graph']['edge_count'], 1)
        self.assertEqual(res['reference_graph']['edges'][0]['target']['doi'], '10.5555/fict.ref1')
        self.assertIn('crossref', res['source_coverage'])
        self.assertIn('arxiv', res['source_coverage'])
        self.assertEqual(res['source_coverage']['arxiv']['records'], 0)
        self.assertEqual(res['source_coverage']['arxiv']['windows_failed'], ['W1'])
        self.assertEqual(res['windows'][0]['status'], 'partial')
        self.assertEqual(set(res['state']['pending_sources']), {'arxiv'})
        self.assertEqual(track_run.check_invariants(res), [])
        replay = track_run.replay_check(case)
        self.assertTrue(replay['ok'], replay)

    def test_incremental_import_states_and_contract_aliases(self):
        case = {
            'case_id': 'fictional-incremental-001',
            'subscription': {'queries': ['TiAb:"lithium interphase" AND transport'], 'timezone': '+08:00',
                             'max_items': 10, 'notify_preprints': True},
            'reference_graph': {'edges': [{'from': '10.5555/fict.9301', 'to': '10.5555/fict.9302'}]},
            'output_contract': {
                'required': ['new_publications', 'queries', 'reference_graph', 'source_coverage', 'quality'],
                'optional_fields': ['extra_note'],
                'spec': {'type': 'object',
                         'properties': {'candidates': {'type': 'array', 'description': 'changed works'},
                                        'custom_field': {'type': 'string', 'description': 'caller extension'}}}},
            'incremental_import_states': {
                'S1': {'import_state': {
                    'window_id': 'W1', 'period': {'start': '2025-05-08T00:00:00+08:00', 'end': '2025-05-15T00:00:00+08:00'},
                    'captured_at': '2025-05-14T12:00:00+08:00',
                    'queries': [{'query': 'lithium interphase transport', 'source': 'crossref'}],
                    'records': [rec('10.5555/fict.9301', 'Fictional lithium interphase incremental state one',
                                    family='Kim', published='2025-05-09',
                                    created='2025-05-09T09:00:00+08:00')]}},
                'S2': {'import_state': {
                    'window_id': 'W2', 'period': {'start': '2025-05-15T00:00:00+08:00', 'end': '2025-05-22T00:00:00+08:00'},
                    'captured_at': '2025-05-21T12:00:00+08:00',
                    'workflow': {'iterations': [{'step': 1, 'query': 'lithium interphase undated flow'}]},
                    'records': [{'DOI': '10.5555/fict.9302',
                                 'title': ['Fictional lithium interphase incremental state two'],
                                 'author': [{'family': 'Lee'}]}]}}
            }
        }
        res = track_run.run_case(case)
        self.assertEqual([(r['window_id'], r['indexed_from'], r['disposition']) for r in res['ledger']],
                         [('W1', 'created', 'notified_new_work'), ('W2', 'round_import', 'notified_new_work')])
        self.assertEqual([(w['window_id'], w['start'], w['end']) for w in res['windows']],
                         [('W1', '2025-05-07T16:00:00Z', '2025-05-14T16:00:00Z'),
                          ('W2', '2025-05-14T16:00:00Z', '2025-05-21T16:00:00Z')])
        self.assertIn('lithium', res['subscription']['include_terms'])
        self.assertNotIn('tiab', res['subscription']['include_terms'])
        self.assertNotIn('title', res['subscription']['include_terms'])
        qtexts = [q['text'] for q in res['queries']]
        self.assertTrue(any('lithium interphase undated flow' in t for t in qtexts), qtexts)
        self.assertEqual(res['reference_graph']['input'],
                         {'edges': [{'from': '10.5555/fict.9301', 'to': '10.5555/fict.9302'}]})
        self.assertEqual(res['contract']['declared_fields'],
                         ['new_publications', 'queries', 'reference_graph', 'source_coverage', 'quality',
                          'candidates', 'custom_field'])
        self.assertEqual(res['contract']['auto_filled_aliases'], {'new_publications': 'candidates'})
        self.assertEqual(res['new_publications'], res['candidates'])
        self.assertEqual(res['contract']['unfilled_fields'], ['custom_field'])
        self.assertTrue(res['quality']['invariants_ok'])
        self.assertEqual(res['quality']['invariant_failures'], [])
        self.assertTrue(track_run.replay_check(case)['ok'])


    def test_markup_case_refs_html_and_jats_xml(self):
        tmp = Path(tmpdir())
        (tmp / 'article.html').write_text(
            '<html><head><meta name="citation_title" content="Fictional lithium interphase publisher html work">'
            '<meta name="citation_doi" content="10.5555/fict.9401">'
            '<meta name="citation_author" content="Kim, J">'
            '<meta name="citation_journal_title" content="Fictional Journal">'
            '<meta name="citation_publication_date" content="2025-05-09"></head></html>', encoding='utf-8')
        (tmp / 'epmc.xml').write_text(
            '<article article-type="research-article"><front><journal-meta><journal-title-group>'
            '<journal-title>Fictional Journal</journal-title></journal-title-group></journal-meta>'
            '<article-meta><title-group><article-title>Fictional lithium interphase publisher xml work</article-title>'
            '</title-group><contrib-group><contrib contrib-type="author"><name><surname>Lee</surname>'
            '<given-names>S</given-names></name></contrib></contrib-group>'
            '<pub-date pub-type="epub"><day>10</day><month>5</month><year>2025</year></pub-date>'
            '<article-id pub-id-type="pmid">94020001</article-id></article-meta></front>'
            '<back><ref-list><ref id="r1"><article-title>Fictional cited work</article-title>'
            '<pub-id pub-id-type="doi">10.5555/fict.ref9</pub-id><year>2024</year></ref></ref-list></back></article>',
            encoding='utf-8')
        (tmp / 'broken.xml').write_text('<article><front>', encoding='utf-8')
        case = {'case_id': 'fictional-markup-001', 'subscription': {'topic': 'lithium interphase', 'timezone': 'UTC'},
                'rounds': [{'round_id': 'R1',
                            'window': {'start': '2025-05-01T00:00:00Z', 'end': '2025-05-15T00:00:00Z'},
                            'sources': {'publisher_html': 'article.html', 'publisher_xml': 'epmc.xml'}}]}
        self.assertEqual(track_run.resolve_case_refs({'broken': 'broken.xml'}, tmp), {'broken': 'broken.xml'})
        resolved = track_run.resolve_case_refs(case, tmp)
        res = track_run.run_case(resolved)
        self.assertEqual(res['counts']['raw_records'], 2)
        self.assertEqual({r['source'] for r in res['ledger']}, {'publisher'})
        html_row = next(r for r in res['ledger'] if r['doi'] == '10.5555/fict.9401')
        xml_row = next(r for r in res['ledger'] if r['pmid'] == '94020001')
        self.assertEqual(html_row['published_day'], '2025-05-09')
        self.assertEqual(xml_row['published_day'], '2025-05-10')
        self.assertEqual(res['reference_graph']['edge_count'], 1)
        self.assertEqual(res['reference_graph']['edges'][0]['target']['doi'], '10.5555/fict.ref9')
        self.assertEqual(res['works'][0]['venue'], 'Fictional Journal')
        self.assertTrue(res['quality']['invariants_ok'])

    def test_inspect_warnings_and_workflow_queries(self):
        tmp = Path(tmpdir())
        case = {'case_id': 'fictional-inspect-001',
                'subscription': {'topic': '', 'timezone': 'UTC',
                                 'queries': ['lithium interphase [Title/Abstract]']},
                'workflow': {'iterations': [{'step': 1, 'query': 'lithium interphase [Title/Abstract]'},
                                            {'step': 2, 'query': 'solid electrolyte interphase'}]},
                'records': [{'title': 'Fictional lithium interphase preprint sample', 'arxiv': '2504.01234v1',
                             'author': [{'name': 'Hiro Tanaka'}], 'published': '2025-04-03',
                             'source': 'arxiv'}]}
        p = tmp / 'case.json'
        p.write_text(json.dumps(case), encoding='utf-8')
        cp = run_cli('inspect', p)
        self.assertEqual(cp.returncode, 0, cp.stderr)
        info = json.loads(cp.stdout)
        self.assertGreaterEqual(info['queries_detected'], 2)
        self.assertIn('preprint_records_present_but_notify_preprints_disabled', ' | '.join(info['warnings']))
        res = track_run.run_case(case)
        self.assertEqual(res['subscription']['include_terms'][:2], ['lithium', 'interphase'])
        self.assertNotIn('abstract', res['subscription']['include_terms'])
        self.assertNotIn('title', res['subscription']['include_terms'])
        self.assertTrue(any(q.get('scope') == 'workflow' and 'solid electrolyte' in q['text']
                            for q in res['queries']))
        self.assertEqual(res['ledger'][0]['disposition'], 'suppressed_preprint_notify_disabled')
        self.assertIn('preprint_notify_disabled', [n['code'] for n in res['status_notes']])
        self.assertEqual(track_run.check_invariants(res), [])

    def test_source_status_payload_and_fuzzy_contract(self):
        case = {'case_id': 'fictional-status-001',
                'subscription': {'topic': 'lithium interphase', 'timezone': 'UTC'},
                'output_contract': {'required': ['search_log', 'citation_graph', 'source_summary', 'self_check']},
                'rounds': [{'round_id': 'R1', 'window_id': 'W1',
                            'window': {'start': W1['start'], 'end': W1['end']},
                            'sources': {'crossref': {'message': {'items': [
                                rec('10.5555/fict.9601',
                                    'Fictional lithium interphase fuzzy contract work')]}}},
                            'source_status': {'europepmc': {'status': 'timeout', 'message': 'local timeout'}}}]}
        res = track_run.run_case(case)
        status_map = track_run.parse_source_status(case['rounds'][0])
        self.assertEqual(status_map['crossref']['status'], 'ok')
        self.assertEqual(status_map['europepmc']['status'], 'timeout')
        self.assertEqual(status_map['europepmc']['detail'], 'local timeout')
        self.assertEqual(res['contract']['declared_fields'],
                         ['search_log', 'citation_graph', 'source_summary', 'self_check'])
        self.assertEqual(res['contract']['unfilled_fields'], [])
        self.assertEqual(res['search_log'], res['queries'])
        self.assertEqual(res['citation_graph'], res['reference_graph'])
        self.assertEqual(res['source_summary'], res['source_coverage'])
        self.assertEqual(res['self_check'], res['quality'])
        self.assertTrue(res['quality']['invariants_ok'])

    def test_source_status_string_list_not_failed(self):
        round_one = {'round_id': 'R1', 'window_id': 'W1',
                     'window': {'start': W1['start'], 'end': W1['end']},
                     'sources': ['crossref', 'europepmc'],
                     'records': [rec('10.5555/fict.9701',
                                     'Fictional lithium interphase string source list work')]}
        self.assertEqual(track_run.parse_source_status(round_one), {})
        res = track_run.run_case(mini([round_one], include_terms=['lithium']))
        self.assertEqual(res['windows'][0]['status'], 'complete')
        self.assertFalse(res['windows'][0]['sources_failed'])
        self.assertEqual(res['status'], 'complete')
        self.assertEqual(res['state']['pending_sources'], {})
        mix = {'sources': ['crossref', {'source': 'arxiv', 'status': 'timeout', 'message': 'local timeout'}]}
        self.assertEqual(track_run.parse_source_status(mix),
                         {'arxiv': {'status': 'timeout', 'detail': 'local timeout'}})
        self.assertEqual(track_run.check_invariants(res), [])

    def test_absorbed_snapshot_work_traceability(self):
        r2 = rec('10.5555/fict.9801', 'Fictional lithium anode bridge study', family='Kim',
                 published='2025-04-02', created='2025-04-09T09:00:00Z')
        r2['relation'] = {'arxiv': '2504.09801'}
        case = mini([
            rnd('R1', 'W1', W1, [
                rec('10.5555/fict.9801', 'Fictional lithium anode bridge study', family='Kim',
                    published='2025-04-02', created='2025-04-03T09:00:00Z'),
                {'source': 'arxiv', 'arxiv': '2504.09801', 'title': 'Fictional lithium anode bridge preprint',
                 'author': [{'family': 'Kim'}], 'published': '2025-04-02', 'indexed': '2025-04-04',
                 'reference': [{'DOI': '10.5555/fict.ref9801',
                                'article-title': 'Fictional cited bridge work', 'year': '2024'}]}]),
            rnd('R2', 'W2', W2, [r2])], include_terms=['lithium'], notify_preprints=True)
        res = track_run.run_case(case)
        self.assertEqual(res['status'], 'complete')
        self.assertEqual(len(res['reminders']), 2)
        current_ids = {w['work_id'] for w in res['works']}
        absorbed = sorted({m['work_id'] for m in res['reminders']} - current_ids)
        self.assertEqual(len(absorbed), 1)
        edges = res['reference_graph']['edges']
        self.assertEqual([(e['from_work'], e['target']['doi']) for e in edges],
                         [(absorbed[0], '10.5555/fict.ref9801')])
        self.assertEqual(res['quality']['invariant_failures'], [])
        self.assertTrue(res['quality']['invariants_ok'])
        self.assertTrue(res['quality']['checks']['reference_edges_traceable'])
        self.assertEqual(track_run.check_invariants(res), [])
        replay = track_run.replay_check(case)
        self.assertTrue(replay['ok'], replay)


if __name__ == '__main__':
    unittest.main()
