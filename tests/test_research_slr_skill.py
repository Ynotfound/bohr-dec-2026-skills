"""Tests for the research-slr skill (stdlib unittest, offline, deterministic)."""
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / 'skills' / 'research-slr'
SCRIPTS = SKILL / 'scripts'
ASSETS = SKILL / 'assets'
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import slr_appraise  # noqa: E402
import slr_case  # noqa: E402
import slr_core  # noqa: E402
import slr_query  # noqa: E402
import slr_report  # noqa: E402
import slr_util  # noqa: E402


def fulltext(*lines):
    return '\n'.join(lines)


def demo_case():
    return json.loads((ASSETS / 'demo_case.json').read_text('utf8'))


def demo_expected():
    return json.loads((ASSETS / 'demo_expected.json').read_text('utf8'))


def write_json(path, obj):
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding='utf8')
    return path


def cli(*args):
    return subprocess.run([sys.executable, '-B', str(SCRIPTS / 'slr.py')] + [str(a) for a in args],
                          capture_output=True, text=True, encoding='utf8')


def synth_case():
    return {
        'case_id': 'unit-synth-1',
        'title': 'Synthetic unit case (fictional records)',
        'research_question': 'In healthy adults, does intermittent fasting affect working memory?',
        'scope': {
            'year_min': 2015, 'year_max': 2024, 'language': ['en', 'zh'],
            'study_types': ['rct', 'cohort'], 'fulltext_required': True,
            'search_queries': ['TS=("intermittent fasting" OR "time-restricted eating") AND TS=("working memory")'],
            'topic_terms': ['intermittent fasting', 'time-restricted eating', 'working memory', 'alternate-day fasting'],
            'inclusion_criteria': ['healthy adults'], 'exclusion_criteria': ['animal study'],
        },
        'output_contract': {'research_question': 'string', 'prisma': 'object', 'evidence_matrix': 'list',
                            'synthesis': 'object', 'research_gaps': 'list'},
        'records': [
            {'id': 'T1', 'title': 'Intermittent fasting and working memory: randomized trial',
             'abstract': 'We investigated whether intermittent fasting improves working memory in healthy adults. Methods: 64 healthy adults were randomized to 16:8 time-restricted eating or usual eating for 8 weeks. Results: Working memory accuracy improved with intermittent fasting (p = 0.02). Limitations: small sample and short follow-up.',
             'year': 2021, 'study_type': 'rct', 'language': 'en', 'authors': ['Li X'],
             'fulltext': fulltext('Introduction', 'This study examined intermittent fasting and working memory.',
                                  'Methods: Participants were randomized to time-restricted eating or usual eating.',
                                  'Results: Working memory accuracy improved (p = 0.02).',
                                  'Limitations: The small sample limits generalisability.')},
            {'id': 'T2', 'title': 'Time-restricted eating and working memory',
             'abstract': 'Aim: to test time-restricted eating effects. Methods: 80 healthy adults were randomized to time-restricted eating or usual eating for 12 weeks. Results: No significant effect on working memory was found (p = 0.44). Limitations: short follow-up.',
             'year': 2022, 'study_type': 'rct', 'language': 'en', 'authors': ['Chen Z'],
             'fulltext': fulltext('Objective', 'We examined time-restricted eating and working memory.',
                                  'Methods: Eighty adults were randomized.',
                                  'Results: There was no significant difference in working memory (p = 0.44).',
                                  'Limitations: short follow-up and single site.')},
            {'id': 'T3', 'title': 'Alternate-day fasting and working memory in a cohort',
             'abstract': 'Methods: prospective cohort of 1200 healthy adults. Results: Working memory declined with alternate-day fasting (p = 0.03). Limitations: observational design.',
             'year': 2019, 'study_type': 'cohort', 'language': 'en', 'authors': ['Wang W'],
             'fulltext': fulltext('Objective', 'We investigated alternate-day fasting and working memory.',
                                  'Methods: prospective cohort of 1200 adults.',
                                  'Results: Working memory declined with alternate-day fasting (p = 0.03).',
                                  'Limitations: observational design cannot establish causality.')},
            {'id': 'T4', 'title': 'Intermittent fasting and cognition cohort',
             'abstract': 'Methods: cohort of 300 healthy adults. Results: Intermittent fasting showed no association with working memory (p = 0.7). Limitations: no limitations were reported.',
             'year': 2024, 'study_type': 'cohort', 'language': 'en', 'authors': ['Kim S'],
             'fulltext': fulltext('Objective', 'We examined intermittent fasting and working memory.',
                                  'Methods: cohort of 300 adults.',
                                  'Results: intermittent fasting showed no association with working memory (p = 0.7).',
                                  'Limitations: No limitations were reported.')},
            {'id': 'T5', 'title': 'Animal fasting study', 'abstract': 'Mice were fasted. Results: memory improved.',
             'year': 2021, 'study_type': 'experiment', 'language': 'en'},
        ],
    }


class UtilAndQueryTests(unittest.TestCase):
    def test_util_normalisers(self):
        u = slr_util
        self.assertEqual(u.norm_doi('https://doi.org/10.5555/ABC.1.'), '10.5555/abc.1')
        self.assertEqual(u.norm_doi('doi: 10.1000/xyz'), '10.1000/xyz')
        self.assertEqual(u.valid_doi('10.5555/abc.1'), '10.5555/abc.1')
        self.assertEqual(u.valid_doi('not-a-doi'), '')
        self.assertEqual(u.parse_year('Published 2021-05-01'), 2021)
        self.assertIsNone(u.parse_year(1700))
        self.assertIsNone(u.parse_year(True))
        self.assertEqual(u.norm_lang('English'), 'en')
        self.assertEqual(u.norm_lang('中文'), 'zh')
        self.assertEqual(u.norm_type('Randomized Controlled Trial'), 'rct')
        self.assertEqual(u.norm_type('随机对照试验'), 'rct')
        self.assertTrue(u.type_matches('cohort', ['RCT', 'cohort']))
        self.assertFalse(u.type_matches('systematic_review', ['rct', 'cohort']))
        self.assertIsNone(u.type_matches('', ['rct']))
        ft = 'line one\nline two. Second sentence.'
        sents = u.sentences(ft)
        self.assertEqual([s['text'] for s in sents], ['line one\nline two.', 'Second sentence.'])
        self.assertEqual(u.make_locator('abstract', 0, 0, 10), 'abstract#s1[0:10]')
        self.assertEqual(u.make_locator('fulltext', 1, sents[1]['start'], sents[1]['end'], ft), 'fulltext#s2:L2[19:35]')
        self.assertTrue(u.has_cjk('工作记忆'))
        self.assertFalse(u.has_cjk('working memory'))
        self.assertEqual(u.first_author('Li X; Wang Y'), 'Li X')

    def test_query_parser_fields_wildcards_and_errors(self):
        raw = [
            {'id': 'Q1', 'title': 'Intermittent fasting and working memory', 'abstract': 'Randomized trial of time-restricted eating.', 'year': 2021, 'keywords': ['fasting', 'cognition']},
            {'id': 'Q2', 'title': 'Time-restricted eating in older adults', 'abstract': 'A cohort study of memory complaints.', 'year': 2019, 'keywords': ['eating']},
            {'id': 'Q3', 'title': 'Fasting and cognition', 'abstract': 'Animal study in mice.', 'year': 2018},
        ]
        recs, _, _ = slr_core.normalize_records(raw, '.')
        r = slr_query.evaluate_query('TI=("intermittent fasting" OR fasting) AND TS=(memory OR cognition) NOT AB=mice', recs)
        self.assertTrue(r['ok'])
        self.assertIsNone(r['error'])
        self.assertEqual(r['hits'], ['Q1'])
        self.assertEqual(r['misses'], ['Q2', 'Q3'])
        self.assertEqual(len(r['term_stats']), 5)
        r2 = slr_query.evaluate_query('TI=fast*', recs)
        self.assertTrue(r2['ok'])
        self.assertEqual(r2['hits'], ['Q1', 'Q3'])
        r3 = slr_query.evaluate_query('TS=("unterminated', recs)
        self.assertFalse(r3['ok'])
        self.assertIn('unterminated', r3['error'])
        self.assertEqual(r3['hits'], [])
        self.assertEqual(r3['misses'], ['Q1', 'Q2', 'Q3'])


class NormalisationAndDedupeTests(unittest.TestCase):
    def test_normalize_aliases_chinese_keys_and_missing_fulltext_flag(self):
        raw = [
            {'record_id': 'N1', 'title': 'Fasting trial', 'abstract': 'We randomized 60 adults. Results: working memory improved.',
             'publication_year': '2021', 'study_type': 'Randomized Controlled Trial', 'language': 'English',
             'doi': 'https://doi.org/10.5555/x.1', 'authors': ['Li X', 'Wang Y'], 'keywords': 'fasting; memory'},
            {'记录ID': 'N2', '标题': '限时进食与工作记忆', '摘要': '方法：随机分为两组。结果：工作记忆提高。', '年份': 2022,
             '研究类型': '随机对照试验', '语言': '中文', '作者': ['张三'], 'fulltext_path': 'missing_fulltext.txt'},
        ]
        recs, issues, remap = slr_core.normalize_records(raw, '.')
        self.assertEqual([r['id'] for r in recs], ['N1', 'N2'])
        self.assertEqual(issues, [])
        n1, n2 = recs
        self.assertEqual((n1['year'], n1['type_norm'], n1['language'], n1['doi_norm'], n1['has_fulltext']),
                         (2021, 'rct', 'en', '10.5555/x.1', False))
        self.assertEqual((n2['year'], n2['type_norm'], n2['language'], n2['has_fulltext']), (2022, 'rct', 'zh', False))
        self.assertEqual(n1['_flags'], [])
        self.assertTrue(any('fulltext_path_unreadable' in f for f in n2['_flags']))

    def test_dedupe_exact_doi_normalized_title_and_possible_duplicate(self):
        raw = [
            {'id': 'D1', 'title': 'Intermittent fasting and working memory: a randomized trial', 'year': 2021, 'doi': '10.5555/dup.1', 'authors': ['Li X']},
            {'id': 'D2', 'title': 'Different title variant', 'year': 2021, 'doi': 'https://doi.org/10.5555/DUP.1'},
            {'id': 'D3', 'title': 'Intermittent fasting and working memory - a randomized trial!', 'year': 2021, 'authors': ['Li X']},
            {'id': 'D4', 'title': 'Intermittent fasting and working memory: a randomized trial', 'year': 2023, 'authors': ['Chen Z']},
            {'id': 'D5', 'title': 'Unrelated topic', 'year': 2020},
        ]
        recs, _, _ = slr_core.normalize_records(raw, '.')
        kept, dups, poss = slr_core.deduplicate(recs)
        self.assertEqual([r['id'] for r in kept], ['D1', 'D4', 'D5'])
        dup_by = {d['id']: d for d in dups}
        self.assertEqual(dup_by['D2']['merged_into'], 'D1')
        self.assertTrue(dup_by['D2']['reason'].startswith('same_doi'))
        self.assertEqual(dup_by['D3']['merged_into'], 'D1')
        self.assertTrue(dup_by['D3']['reason'].startswith('same_title'))
        self.assertEqual(len(poss), 1)
        self.assertEqual(poss[0]['ids'], ['D1', 'D4'])
        self.assertEqual(poss[0]['reason'], 'same_title_different_year')


class CriteriaAndScreeningTests(unittest.TestCase):
    def _scope(self, **kw):
        s = {'year_min': 2015, 'year_max': 2024, 'language': ['en'], 'study_types': ['rct', 'cohort'],
             'fulltext_required': True, 'inclusion_criteria': ['healthy adults'],
             'exclusion_criteria': ['animal study']}
        s.update(kw)
        return s

    def _records(self):
        raw = [
            {'id': 'S1', 'title': 'Fasting RCT', 'abstract': 'Randomized trial in healthy adults. Results: working memory improved.', 'year': 2021, 'study_type': 'rct', 'language': 'en', 'fulltext': 'Full text. Results: working memory improved (p = 0.02).', 'authors': ['Li X']},
            {'id': 'S2', 'title': 'Fasting cohort', 'abstract': 'Cohort study in healthy adults, memory outcome.', 'year': 2019, 'study_type': 'cohort', 'language': 'en'},
            {'id': 'S3', 'title': 'Old fasting RCT', 'abstract': 'Randomized trial 2010.', 'year': 2010, 'study_type': 'rct', 'language': 'en', 'fulltext': 'Old full text.'},
            {'id': 'S4', 'title': 'French fasting RCT', 'abstract': 'Essai randomise.', 'year': 2021, 'study_type': 'rct', 'language': 'fr', 'fulltext': 'Texte integral.'},
            {'id': 'S5', 'title': 'Fasting systematic review', 'abstract': 'Systematic review of fasting trials.', 'year': 2020, 'study_type': 'systematic_review', 'language': 'en', 'fulltext': 'Review full text.'},
            {'id': 'S6', 'title': 'Fasting RCT no year', 'abstract': 'Randomized trial in healthy adults.', 'study_type': 'rct', 'language': 'en', 'fulltext': 'Full text no year.', 'authors': ['Wu Q']},
            {'id': 'S7', 'title': 'Protocol paper', 'abstract': 'Study protocol for a fasting trial.', 'year': 2022, 'study_type': 'protocol', 'language': 'en', 'fulltext': 'Protocol text.'},
        ]
        return slr_core.normalize_records(raw, '.')

    def test_criteria_derived_rules_and_unchecked_clauses(self):
        ci = slr_core.build_criteria(self._scope(), 'In healthy adults, does intermittent fasting affect working memory?')
        by_id = {c['id']: c for c in ci['criteria']}
        self.assertEqual(set(by_id), {'D-year', 'D-lang', 'D-type', 'D-fulltext', 'D-question-topics'})
        self.assertEqual(by_id['D-year']['rules'][0]['value'], [2015, 2024])
        self.assertEqual(by_id['D-year']['stage'], 'title_abstract')
        self.assertEqual(by_id['D-fulltext']['stage'], 'fulltext')
        self.assertEqual(ci['explicit_count'], 0)
        self.assertEqual(ci['derived_count'], 5)
        self.assertEqual(len(ci['version']), 16)
        clauses = {u['clause'] for u in ci['unchecked_clauses']}
        self.assertEqual(clauses, {'animal study', 'healthy adults'})
        self.assertTrue(all(u['reason'] == 'not_machine_checkable' for u in ci['unchecked_clauses']))

    def test_derived_topic_filter_excludes_only_non_overlapping_records(self):
        scope = self._scope(topic_terms=['intermittent fasting', 'working memory'])
        recs, _, _ = slr_core.normalize_records([
            {'id': 'R1', 'title': 'Intermittent fasting and working memory', 'abstract': 'Trial in adults.', 'year': 2021, 'study_type': 'rct', 'language': 'en', 'fulltext': 'Full text about working memory.'},
            {'id': 'R2', 'title': 'Low-carbohydrate diet and mood', 'abstract': 'Trial in adults.', 'year': 2021, 'study_type': 'rct', 'language': 'en', 'fulltext': 'Full text about mood only.'},
        ], '.')
        ci = slr_core.build_criteria(scope, 'Does intermittent fasting affect working memory?')
        self.assertIn('D-topic', {c['id'] for c in ci['criteria']})
        sc = slr_core.screen_records(recs, ci, None)
        ta = {d['record_id']: d for d in sc['rounds']['title_abstract']}
        self.assertEqual(ta['R1']['decision'], 'include')
        self.assertEqual(ta['R2']['decision'], 'exclude')
        self.assertEqual(ta['R2']['reason_code'], 'E1')
        self.assertEqual(ta['R2']['rule_ids'], ['D-topic'])

    def test_screening_rule_engine_uncertain_and_prisma(self):
        recs, _, _ = self._records()
        ci = slr_core.build_criteria(self._scope(), 'In healthy adults, does intermittent fasting affect working memory?')
        sc = slr_core.screen_records(recs, ci, None)
        ta = {d['record_id']: d for d in sc['rounds']['title_abstract']}
        ft = {d['record_id']: d for d in sc['rounds']['fulltext']}
        self.assertEqual((ta['S1']['decision'], ta['S2']['decision']), ('include', 'include'))
        self.assertEqual((ta['S3']['decision'], ta['S3']['reason_code']), ('exclude', 'E4'))
        self.assertEqual((ta['S4']['decision'], ta['S4']['reason_code']), ('exclude', 'E5'))
        self.assertEqual((ta['S5']['decision'], ta['S5']['reason_code']), ('exclude', 'E3'))
        self.assertEqual((ta['S7']['decision'], ta['S7']['reason_code']), ('exclude', 'E3'))
        self.assertEqual((ta['S6']['decision'], ta['S6']['reason_code']), ('uncertain', 'U-metadata'))
        self.assertEqual((ft['S1']['decision'], ft['S2']['decision'], ft['S2']['reason_code']), ('include', 'exclude', 'E6'))
        self.assertEqual(ta['S3']['reviewer'], 'rule_engine')
        pr = slr_core.compute_prisma(len(recs), [], sc['rounds'])
        self.assertTrue(pr['consistent'])
        self.assertTrue(all(i['ok'] for i in pr['identities']))
        counts = (pr['identified'], pr['screened'], pr['title_abstract_excluded'], pr['title_abstract_uncertain'],
                  pr['fulltext_assessed'], pr['fulltext_excluded'], pr['included'])
        self.assertEqual(counts, (7, 7, 4, 1, 2, 1, 1))
        self.assertEqual(pr['included_ids'], ['S1'])
        self.assertEqual(pr['uncertain_ids'], ['S6'])
        self.assertEqual(pr['excluded_reasons']['title_abstract'], {'E3': 2, 'E4': 1, 'E5': 1})
        self.assertEqual(pr['excluded_reasons']['fulltext'], {'E6': 1})
        self.assertEqual(pr['identified'], pr['duplicates_removed'] + pr['screened'])
        self.assertEqual(pr['screened'], pr['title_abstract_excluded'] + pr['title_abstract_uncertain'] + pr['fulltext_assessed'])
        self.assertEqual(pr['fulltext_assessed'], pr['fulltext_excluded'] + pr['fulltext_uncertain'] + pr['included'])

    def test_overrides_precedence_and_validation(self):
        recs, _, _ = self._records()
        ci = slr_core.build_criteria(self._scope(), 'In healthy adults, does intermittent fasting affect working memory?')
        overrides = {'screening': {
            'S1': {'stage': 'title_abstract', 'decision': 'exclude', 'reason_code': 'E1', 'reason': 'Off-topic population per protocol'},
            'S2': {'stage': 'fulltext', 'decision': 'include', 'reason': 'Manual check: abstract-only report retained',
                   'evidence': [{'field': 'abstract', 'locator': 'abstract#s1[0:48]', 'quote': 'Cohort study in healthy adults, memory outcome.'}]},
            'S3': {'stage': 'title_abstract', 'decision': 'exclude', 'reason': 'missing reason code'},
        }}
        sc = slr_core.screen_records(recs, ci, overrides)
        ta = {d['record_id']: d for d in sc['rounds']['title_abstract']}
        ft = {d['record_id']: d for d in sc['rounds']['fulltext']}
        self.assertEqual((ta['S1']['decision'], ta['S1']['reason_code'], ta['S1']['reviewer']), ('exclude', 'E1', 'agent_override'))
        self.assertEqual((ft['S2']['decision'], ft['S2']['reviewer']), ('include', 'agent_override'))
        self.assertEqual(ft['S2']['evidence'][0]['quote'], 'Cohort study in healthy adults, memory outcome.')
        self.assertEqual((ta['S3']['decision'], ta['S3']['reason_code']), ('exclude', 'E4'))
        self.assertEqual(len(sc['override_issues']), 1)
        self.assertEqual(sc['override_issues'][0]['record_id'], 'S3')
        self.assertEqual(sc['override_issues'][0]['issue'], 'exclude_override_requires_reason_code_and_reason')
        changes = {c['record_id']: c for c in sc['override_changes']}
        self.assertEqual((changes['S1']['from'], changes['S1']['to']), ('include', 'exclude'))
        self.assertEqual((changes['S2']['from'], changes['S2']['to']), ('exclude', 'include'))
        self.assertNotIn('S3', changes)
        pr = slr_core.compute_prisma(len(recs), [], sc['rounds'])
        self.assertEqual(pr['included_ids'], ['S2'])
        self.assertEqual(pr['title_abstract_excluded'], 5)
        self.assertEqual(pr['fulltext_assessed'], 1)

    def test_provided_decisions_disagreement_uses_provided(self):
        raw = [
            {'id': 'P1', 'title': 'Old fasting RCT', 'abstract': 'Randomized trial 2010.', 'year': 2010, 'study_type': 'rct', 'language': 'en', 'fulltext': 'Old full text.', 'screening': {'title_abstract': 'include'}},
            {'id': 'P2', 'title': 'Fasting cohort', 'abstract': 'Cohort study in healthy adults.', 'year': 2019, 'study_type': 'cohort', 'language': 'en', 'screening_decision': 'exclude', 'screening_reason_code': 'E1', 'screening_reason': 'Provided exclude'},
            {'id': 'P3', 'title': 'Fasting RCT', 'abstract': 'Randomized trial in healthy adults.', 'year': 2021, 'study_type': 'rct', 'language': 'en', 'fulltext': 'Full text.', 'screening': {'title_abstract': 'include'}},
        ]
        recs, _, _ = slr_core.normalize_records(raw, '.')
        ci = slr_core.build_criteria(self._scope(), 'In healthy adults, does intermittent fasting affect working memory?')
        sc = slr_core.screen_records(recs, ci, None)
        ta = {d['record_id']: d for d in sc['rounds']['title_abstract']}
        self.assertEqual((ta['P1']['decision'], ta['P1']['reviewer']), ('include', 'case_provided'))
        self.assertEqual((ta['P2']['decision'], ta['P2']['reason_code'], ta['P2']['reviewer']), ('exclude', 'E1', 'case_provided'))
        self.assertEqual((ta['P3']['decision'], ta['P3']['reviewer']), ('include', 'rule_engine'))
        dis = {(d['record_id'], d['stage']): d for d in sc['disagreements']}
        self.assertEqual(dis[('P1', 'title_abstract')]['rule_decision'], 'exclude')
        self.assertEqual(dis[('P1', 'title_abstract')]['provided_decision'], 'include')
        self.assertEqual(dis[('P1', 'title_abstract')]['resolution'], 'provided_decision_applied')
        self.assertEqual(dis[('P2', 'title_abstract')]['rule_decision'], 'include')
        self.assertNotIn(('P3', 'title_abstract'), dis)
import re


class AppraisalAndExtractionTests(unittest.TestCase):
    DIMS = ['question_clarity', 'design_reporting', 'sample_context', 'analysis_reporting', 'limitations_bias']

    def test_quality_override_bands_weights_and_not_assessable(self):
        recs, _, _ = slr_core.normalize_records([
            {'id': 'A1', 'title': 'T', 'abstract': 'Results: improvement.', 'year': 2021, 'study_type': 'rct'},
        ], '.')
        rec = recs[0]
        all2 = {'dimensions': {d: {'score': 2} for d in self.DIMS}}
        r = slr_appraise.appraise_record(rec, None, all2)
        self.assertEqual((r['grade'], r['total'], r['weight'], r['basis'], r['provisional']),
                         ('high', 10, 1.0, 'agent_override', False))
        all1 = {'dimensions': {d: {'score': 1} for d in self.DIMS}}
        r = slr_appraise.appraise_record(rec, None, all1)
        self.assertEqual((r['grade'], r['total'], r['weight']), ('moderate', 5, 0.75))
        all0 = {'dimensions': {d: {'score': 0} for d in self.DIMS}}
        r = slr_appraise.appraise_record(rec, None, all0)
        self.assertEqual((r['grade'], r['total'], r['weight']), ('low', 0, 0.5))
        partial = {'dimensions': {'question_clarity': {'score': 2, 'quote': 'Results', 'locator': 'abstract#s1[0:7]'}}}
        r = slr_appraise.appraise_record(rec, None, partial)
        self.assertEqual((r['grade'], r['total'], r['weight']), ('low', 2, 0.5))
        self.assertEqual(r['dimensions'][0]['evidence'][0]['quote'], 'Results')
        self.assertEqual([d['score'] for d in r['dimensions'][1:]], [None] * 4)
        self.assertEqual(r['dimensions'][1]['judgment'], 'not_assessable')
        auto = slr_appraise.appraise_record(rec)
        self.assertEqual((auto['grade'], auto['weight'], auto['provisional']), ('not_assessable', 0.0, True))
        self.assertEqual(slr_appraise._weight('not_assessable'), 0.0)
        self.assertEqual(slr_appraise._weight('low'), 0.5)
        self.assertEqual(slr_appraise._weight('moderate'), 0.75)
        self.assertEqual(slr_appraise._weight('high'), 1.0)

    def test_abstract_only_cap_and_negation_guard(self):
        recs, _, _ = slr_core.normalize_records([
            {'id': 'P1', 'title': 'Fasting trial',
             'abstract': 'The aim of this randomized trial was to test intermittent fasting. We enrolled 64 healthy adults. Working memory improved (p = 0.02). Limitations: small sample.',
             'year': 2021, 'study_type': 'rct', 'language': 'en'},
            {'id': 'N1', 'title': 'Fasting trial',
             'abstract': 'Methods: We randomized 40 adults to fasting or usual eating for 6 weeks. Results: Working memory improved (p = 0.01). No limitations were reported.',
             'year': 2021, 'study_type': 'rct', 'language': 'en',
             'fulltext': 'Randomized controlled trial. Introduction. Methods. Results: Working memory improved. No limitations were reported.'},
        ], '.')
        p1 = slr_appraise.appraise_record(recs[0])
        self.assertEqual((p1['basis'], p1['total'], p1['grade'], p1['provisional'], p1['weight']),
                         ('abstract', 10, 'moderate', True, 0.75))
        self.assertEqual([d['score'] for d in p1['dimensions']], [2, 2, 2, 2, 2])
        self.assertTrue(any('capped' in n for n in p1['notes']))
        n1 = slr_appraise.appraise_record(recs[1])
        self.assertEqual(n1['basis'], 'fulltext')
        self.assertEqual(n1['grade'], 'low')
        lim_dim = [d for d in n1['dimensions'] if d['id'] == 'limitations_bias'][0]
        self.assertEqual(lim_dim['score'], 0)
        ex = slr_appraise.extract_study(recs[1])
        self.assertIsNone(ex['fields']['limitations'])
        self.assertIn('limitations', ex['missing_fields'])

    def test_direction_classification_and_value_normalisation(self):
        cases = [
            ('Results: Working memory improved (p = 0.02).', 'positive'),
            ('No significant effect on working memory (p = 0.44).', 'null'),
            ('Working memory accuracy was not associated with alternate-day fasting (p = 0.31).', 'null'),
            ('Significantly worse working memory after fasting.', 'negative'),
            ('There was no difference in accuracy.', 'null'),
            ('间歇性禁食组工作记忆准确率提高（p=0.02）。', 'positive'),
            ('间歇性禁食对工作记忆无显著影响（p=0.44）。', 'null'),
        ]
        for text, expected in cases:
            self.assertEqual(slr_appraise.classify_direction(text)[0], expected, text)
        self.assertEqual(slr_appraise.norm_direction_value('no_effect'), 'null')
        self.assertEqual(slr_appraise.norm_direction_value('improved'), 'positive')
        self.assertEqual(slr_appraise.norm_direction_value('mixed'), 'mixed')
        self.assertIsNone(slr_appraise.norm_direction_value('positive_effect'))
        self.assertIsNone(slr_appraise.norm_direction_value(None))

    def test_extraction_locators_slice_exact_source_text(self):
        recs, _, _ = slr_core.normalize_records(synth_case()['records'], '.')
        by_id = {r['id']: r for r in recs}
        ex3 = slr_appraise.extract_study(by_id['T3'])
        f3 = ex3['fields']
        self.assertEqual(f3['direction']['value'], 'negative')
        self.assertEqual(f3['design']['value'], 'cohort')
        self.assertEqual(f3['limitations']['value'], 'Limitations: observational design cannot establish causality.')
        self.assertEqual(f3['limitations']['locator'], 'fulltext#s4:L5[%d:%d]' % (
            by_id['T3']['fulltext'].index('Limitations:'), by_id['T3']['fulltext'].index('Limitations:') + len(f3['limitations']['value'])))
        for key in ('key_finding', 'direction'):
            item = f3[key]
            m = re.match(r'^([a-z]+)#s(\d+)(?::L(\d+))?\[(\d+):(\d+)\]$', item['locator'])
            self.assertIsNotNone(m, item['locator'])
            src = by_id['T3'][m.group(1)]
            self.assertEqual(src[int(m.group(4)):int(m.group(5))], item['quote'])
            self.assertEqual(item['quote'], 'Results: Working memory declined with alternate-day fasting (p = 0.03).')
        self.assertEqual(by_id['T3']['abstract'][int(re.match(r'^abstract#s2\[(\d+):(\d+)\]$', f3['key_finding']['locator']).group(1)):
                                                    int(re.match(r'^abstract#s2\[(\d+):(\d+)\]$', f3['key_finding']['locator']).group(2))],
                         f3['key_finding']['quote'])
        ex4 = slr_appraise.extract_study(by_id['T4'])
        self.assertEqual(ex4['fields']['direction']['value'], 'null')
        self.assertIsNone(ex4['fields']['limitations'])

    def test_conflicts_and_synthesis_claim_types(self):
        recs, _, _ = slr_core.normalize_records(synth_case()['records'], '.')
        included = [r for r in recs if r['id'] in ('T1', 'T2', 'T3', 'T4')]
        ex = [slr_appraise.extract_study(r) for r in included]
        ap = [slr_appraise.appraise_record(r) for r in included]
        conflicts = slr_appraise.detect_conflicts(included, ex)
        self.assertEqual(sorted(c['type'] for c in conflicts), ['directional_conflict', 'mixed_including_null'])
        for c in conflicts:
            self.assertEqual([x['record_id'] for x in c['records']], ['T1', 'T2', 'T3', 'T4'])
            self.assertEqual([x['direction'] for x in c['records']], ['positive', 'null', 'negative', 'null'])
            self.assertEqual(c['outcome_key'], 'overall_finding')
        single = slr_appraise.detect_conflicts([included[0]], [ex[0]])
        self.assertEqual(single, [])
        syn = slr_appraise.build_synthesis(False, included, ap, ex, conflicts)
        claims = syn['claims']
        self.assertEqual([(c['id'], c['type']) for c in claims],
                         [('C1', 'material_fact'), ('C2', 'material_fact'), ('C3', 'material_fact'),
                          ('C4', 'material_fact'), ('C5', 'inference'), ('C6', 'uncertain'), ('C7', 'uncertain')])
        self.assertTrue(all(c['confidence'] == 'high' for c in claims[:4]))
        self.assertEqual(claims[4]['confidence'], 'low')
        self.assertEqual(claims[5]['confidence'], 'uncertain')
        self.assertEqual(claims[4]['supporting_record_ids'], ['T1', 'T2', 'T3', 'T4'])
        self.assertIn('T1 (Li X, 2021) reports:', claims[0]['statement'])
        self.assertIn('scope_note', syn['summary'])


class CaseAssemblyTests(unittest.TestCase):
    def test_synthetic_case_end_to_end(self):
        res = slr_case.build_result(synth_case(), 'case.json')
        self.assertEqual(res['skill'], 'research-slr')
        self.assertEqual(res['case_id'], 'unit-synth-1')
        self.assertEqual(res['status'], 'ok')
        v = res['verification']
        self.assertTrue(v['ok'])
        self.assertEqual((v['checks_passed'], v['checks_total'], v['failed']), (15, 15, []))
        grounding = [c for c in v['checks'] if c['id'] == 'evidence_grounding'][0]
        self.assertEqual(grounding['detail'], 'verified_quotes=30, mismatches=0')
        pr = res['prisma']
        self.assertTrue(pr['consistent'])
        self.assertEqual((pr['identified'], pr['duplicates_removed'], pr['screened'], pr['title_abstract_excluded'],
                          pr['fulltext_assessed'], pr['fulltext_excluded'], pr['included']), (5, 0, 5, 1, 4, 0, 4))
        self.assertEqual(pr['included_ids'], ['T1', 'T2', 'T3', 'T4'])
        self.assertEqual(pr['excluded_reasons'], {'title_abstract': {'E3': 1}, 'fulltext': {}})
        grades = [(a['record_id'], a['grade'], a['total'], a['basis'], a['provisional']) for a in res['quality_appraisal']['assessments']]
        self.assertEqual(grades, [('T1', 'high', 9, 'fulltext', False), ('T2', 'high', 8, 'fulltext', False),
                                  ('T3', 'high', 10, 'fulltext', False), ('T4', 'high', 10, 'fulltext', False)])
        matrix = {m['record_id']: m for m in res['evidence_matrix']}
        dirs = {rid: (m['fields']['direction'] or {}).get('value') for rid, m in matrix.items()}
        self.assertEqual(dirs, {'T1': 'positive', 'T2': 'null', 'T3': 'negative', 'T4': 'null'})
        self.assertIsNone(matrix['T4']['fields']['limitations'])
        self.assertIn('limitations', matrix['T4']['missing_fields'])
        self.assertEqual(sorted(c['type'] for c in res['conflicts']), ['directional_conflict', 'mixed_including_null'])
        self.assertEqual([g['type'] for g in res['research_gaps']],
                         ['temporal_gap', 'language_coverage', 'extraction_gaps', 'conflicting_evidence'])
        q = res['search_strategy']['provided_queries'][0]
        self.assertEqual((q['hits'], q['misses'], q['hits_included'], q['misses_included']),
                         (['T1', 'T2', 'T4'], ['T3', 'T5'], ['T1', 'T2', 'T4'], ['T3']))
        self.assertEqual(res['search_strategy']['execution_status'], 'not_executed_offline')
        utypes = [u['type'] for u in res['uncertainty']]
        self.assertEqual(utypes.count('unchecked_criterion'), 2)
        self.assertEqual(utypes.count('conflicting_evidence'), 2)
        self.assertIn('search_not_executed', utypes)
        self.assertIn('search_misses_included', utypes)
        self.assertEqual(len(res['sources']), 5)
        for key in ('case_id', 'skill', 'status', 'research_question', 'protocol', 'search_strategy',
                    'deduplication', 'screening', 'prisma', 'quality_appraisal', 'evidence_matrix', 'synthesis',
                    'confidence', 'conflicts', 'research_gaps', 'uncertainty', 'sources', 'records', 'report',
                    'verification', 'contract', 'change_log'):
            self.assertIn(key, res)
        self.assertTrue(all(f['present'] for f in res['contract']['fields']))
        self.assertIn('# Systematic Literature Review', res['report'])

    def test_build_result_is_deterministic_and_verifier_detects_tampering(self):
        a = slr_case.build_result(synth_case(), 'case.json')
        b = slr_case.build_result(synth_case(), 'case.json')
        self.assertEqual(json.dumps(a, ensure_ascii=False, sort_keys=True), json.dumps(b, ensure_ascii=False, sort_keys=True))
        items, _ = slr_case.find_record_items(synth_case())
        recs, _, _ = slr_core.normalize_records(items, '.')
        v_no = slr_report.verify_result(a, None)
        self.assertTrue(v_no['ok'])
        self.assertIn('evidence_grounding', v_no['skipped'])
        v_yes = slr_report.verify_result(a, recs)
        self.assertTrue(v_yes['ok'])
        self.assertEqual(v_yes['failed'], [])
        tampered = copy.deepcopy(a)
        tampered['evidence_matrix'][0]['fields']['direction']['quote'] += ' EXTRA'
        v_bad = slr_report.verify_result(tampered, recs)
        self.assertFalse(v_bad['ok'])
        self.assertEqual(v_bad['failed'], ['evidence_grounding'])
        bad_counts = copy.deepcopy(a)
        bad_counts['prisma']['included'] = 3
        for dec in bad_counts['screening']['rounds']['title_abstract']:
            if dec['decision'] == 'exclude':
                dec['reason_code'] = None
                break
        v_counts = slr_report.verify_result(bad_counts, recs)
        self.assertFalse(v_counts['ok'])
        self.assertEqual(sorted(v_counts['failed']), ['decisions_have_reasons', 'prisma_counts_match_rounds', 'prisma_flow_consistent', 'prisma_identities'])

    def test_chinese_case_and_contract_synonyms_are_copied_to_top_level(self):
        raw = {
            'case_id': 'cn-unit-1', 'title': '中文合成测试案例',
            '研究问题': '在健康成人中，间歇性禁食是否影响工作记忆？',
            'scope': {'year_min': 2015, 'year_max': 2024, 'language': ['zh', 'en'], 'study_types': ['rct', 'cohort'],
                      'fulltext_required': False, 'inclusion_criteria': ['健康成人'], 'exclusion_criteria': ['动物实验'],
                      'search_queries': ['TS=("间歇性禁食" OR "intermittent fasting") AND TS=("工作记忆" OR "working memory")']},
            'output_contract': {'研究问题': 'string', '纳入研究': 'list', '质量评价': 'object',
                                '证据矩阵': 'list', '证据综合': 'object', '未解问题': 'list'},
            'records': [
                {'编号': 'Z1', '标题': '间歇性禁食对健康成人工作记忆的影响：随机对照试验',
                 '摘要': '方法：将64名健康成人随机分为16:8限时进食组和常规饮食组，干预8周。结果：间歇性禁食组工作记忆准确率提高（p=0.02）。局限性：样本量小，随访短。',
                 '年份': 2021, '研究类型': '随机对照试验', '语言': '中文', '作者': ['张三', '李四'], '关键词': ['间歇性禁食', '工作记忆']},
                {'记录ID': 'Z2', '标题': '间歇性禁食与工作记忆：队列研究',
                 '摘要': '结果：间歇性禁食与工作记忆下降相关（p=0.03）。局限性：观察性设计。',
                 '年份': 2022, '研究类型': '队列研究', '语言': '英文', '作者': ['Wang W']},
                {'记录ID': 'Z3', '标题': '小鼠间歇性禁食与记忆', '摘要': '动物实验：小鼠工作记忆改善。',
                 '年份': 2020, '研究类型': '动物实验', '语言': '英文'},
            ],
        }
        res = slr_case.build_result(raw, 'case.json')
        self.assertEqual((res['status'], res['verification']['ok'], res['contract']['unresolved_fields']), ('ok', True, []))
        self.assertEqual(res['research_question']['text'], '在健康成人中，间歇性禁食是否影响工作记忆？')
        self.assertEqual(res['research_question']['language'], 'zh')
        for name, target in (('研究问题', 'research_question'), ('纳入研究', 'evidence_matrix'),
                             ('质量评价', 'quality_appraisal'), ('证据矩阵', 'evidence_matrix'),
                             ('证据综合', 'synthesis'), ('未解问题', 'research_gaps')):
            self.assertIn(name, res)
            self.assertEqual(res[name], res[target])
        self.assertEqual(res['prisma']['included_ids'], ['Z1', 'Z2'])
        self.assertEqual(res['prisma']['excluded_reasons']['title_abstract'], {'E3': 1})
        origins = {f['name']: (f['origin'], f['mapped_to']) for f in res['contract']['fields']}
        self.assertEqual(origins['研究问题'], ('synonym', 'research_question'))
        self.assertEqual(origins['未解问题'], ('synonym', 'research_gaps'))
        self.assertEqual(origins['纳入研究'], ('synonym', 'evidence_matrix'))


    def test_unresolved_contract_field_yields_partial_status(self):
        raw = {'case_id': 'contract-1', 'title': 'Contract test', 'research_question': 'Does fasting affect memory?',
               'output_contract': {'research_question': 'string', '自定义汇总字段': 'string', 'bogus_unknown_key': 'object'},
               'records': [{'id': 'C1', 'title': 'Fasting trial', 'abstract': 'Randomized trial. Results: memory improved (p = 0.01).',
                            'year': 2021, 'study_type': 'rct', 'language': 'en'}]}
        res = slr_case.build_result(raw, 'case.json')
        self.assertEqual(res['status'], 'partial')
        self.assertFalse(res['verification']['ok'])
        self.assertEqual(res['verification']['failed'], ['contract_fields_present'])
        self.assertIn('contract_fields_present', res['status_detail'])
        self.assertEqual(sorted(res['contract']['unresolved_fields']), ['bogus_unknown_key', '自定义汇总字段'])
        self.assertIn('自定义汇总字段', res)
        self.assertIsNone(res['自定义汇总字段'])
        self.assertIsNone(res['bogus_unknown_key'])
        origins = {f['name']: f for f in res['contract']['fields']}
        self.assertEqual(origins['自定义汇总字段']['origin'], 'unresolved_null')
        self.assertEqual(origins['research_question']['origin'], 'direct')

    def test_task_text_question_and_protocol_overlay(self):
        raw = {'case_id': 'task-1', 'scope': {'year_min': 2015, 'year_max': 2020, 'language': ['en'],
                                               'study_types': ['rct'], 'fulltext_required': False},
               'records': [
                   {'id': 'X1', 'title': 'Fasting and memory trial', 'abstract': 'Randomized trial. Results: working memory improved (p=0.01).', 'year': 2018, 'study_type': 'rct', 'language': 'en'},
                   {'id': 'X2', 'title': 'Fasting and memory trial two', 'abstract': 'Randomized trial. Results: working memory improved (p=0.02).', 'year': 2022, 'study_type': 'rct', 'language': 'zh'},
               ]}
        task_text = '# 综述任务\n研究问题：在健康成人中，间歇性禁食是否影响工作记忆？\n\n其他说明：仅使用所给记录。\n'
        res = slr_case.build_result(copy.deepcopy(raw), 'x.json', task_text=task_text)
        self.assertEqual(res['research_question']['text'], '在健康成人中，间歇性禁食是否影响工作记忆？')
        self.assertEqual(res['research_question']['source'], 'task_text')
        self.assertEqual(res['prisma']['included_ids'], ['X1'])
        self.assertEqual(res['prisma']['excluded_reasons']['title_abstract'], {'E4': 1})
        self.assertTrue(any(c['type'] == 'question_from_task' for c in res['change_log']))
        overlay = {'year_min': 2021, 'language': ['en', 'zh'], 'search_queries': ['TS=("fasting")'], 'fulltext_required': True}
        res2 = slr_case.build_result(copy.deepcopy(raw), 'x.json', protocol=overlay, task_text=task_text)
        self.assertEqual(res2['protocol']['scope']['year_min'], 2021)
        self.assertEqual(res2['prisma']['included_ids'], [])
        self.assertEqual(res2['prisma']['excluded_reasons']['title_abstract'], {'E4': 2})
        fields = [c.get('field') for c in res2['change_log'] if c['type'] == 'protocol_overlay']
        self.assertEqual(sorted(fields), ['fulltext_required', 'language', 'search_queries', 'year_min'])
        self.assertEqual([q['query'] for q in res2['search_strategy']['provided_queries']], ['TS=("fasting")'])

    def test_empty_case_reports_gaps_and_uncertainty(self):
        res = slr_case.build_result({'case_id': 'empty-1', 'title': 'Empty', 'records': []}, 'x.json')
        self.assertEqual((res['status'], res['verification']['ok']), ('ok', True))
        self.assertEqual((res['prisma']['identified'], res['prisma']['included']), (0, 0))
        self.assertEqual([g['type'] for g in res['research_gaps']], ['no_included_studies'])
        utypes = {u['type'] for u in res['uncertainty']}
        for t in ('question_missing', 'records_not_found', 'criteria_missing', 'search_not_executed'):
            self.assertIn(t, utypes)
        self.assertEqual(res['synthesis']['claims'], [])
        self.assertEqual(res['synthesis']['summary']['included'], 0)


class CliTests(unittest.TestCase):
    def test_demo_passes_is_deterministic_and_beats_naive_baseline(self):
        with tempfile.TemporaryDirectory() as td:
            out1 = Path(td) / 'run1'
            r1 = cli('demo', out1)
            self.assertEqual(r1.returncode, 0, r1.stdout[-2000:] + r1.stderr[-1500:])
            self.assertIn('Result: PASS', r1.stdout)
            comp = json.loads((out1 / 'comparison.json').read_text('utf8'))
            self.assertTrue(comp['passed'])
            self.assertEqual(comp['case_id'], 'demo-synthetic-if-wm-001')
            m, naive = comp['method'], comp['naive_title_keyword']
            inc = m['inclusion']
            self.assertEqual((inc['precision'], inc['recall'], inc['f1']), (1.0, 1.0, 1.0))
            self.assertEqual((inc['tp'], inc['fp'], inc['fn']), (4, 0, 0))
            self.assertEqual((m['duplicates_removed'], m['duplicates_match']), (3, True))
            self.assertEqual((m['reason_correct'], m['reason_total']), (9, 9))
            self.assertEqual((m['grades_correct'], m['grades_total']), (4, 4))
            self.assertEqual((m['directions_correct'], m['directions_total']), (4, 4))
            self.assertEqual((m['conflicts_found'], m['conflicts_match']), (2, True))
            self.assertEqual((m['gaps_found'], m['gaps_match']), (6, True))
            self.assertTrue(m['uncertainty_types_match'])
            self.assertTrue(m['prisma_consistent'])
            self.assertEqual(m['quotes_verified'], 36)
            self.assertEqual(m['self_check'], {'ok': True, 'passed': 15, 'total': 15, 'failed': []})
            ninc = naive['inclusion']
            self.assertEqual((ninc['tp'], ninc['fp'], ninc['fn']), (3, 10, 1))
            self.assertLess(ninc['f1'], inc['f1'])
            self.assertEqual((naive['reason_correct'], naive['grades_correct'], naive['quotes_verified']), (0, 0, 0))
            self.assertFalse(naive['prisma_consistent'])
            result = json.loads((out1 / 'result.json').read_text('utf8'))
            exp = demo_expected()
            self.assertEqual(result['status'], 'ok')
            self.assertTrue(result['verification']['ok'])
            self.assertEqual(result['case_id'], exp['case_id'])
            for key, val in exp['prisma'].items():
                self.assertEqual(result['prisma'][key], val, key)
            self.assertEqual(result['prisma']['included_ids'], exp['included_ids'])
            self.assertEqual([c['type'] for c in result['conflicts']], exp['conflict_types'])
            self.assertEqual([g['type'] for g in result['research_gaps']], exp['gap_types'])
            grades = {a['record_id']: a['grade'] for a in result['quality_appraisal']['assessments']}
            self.assertEqual(grades, exp['grades'])
            work_files = sorted(p.name for p in (out1 / 'work' / 'slr').glob('*.json'))
            self.assertEqual(len(work_files), 10)
            out2 = Path(td) / 'run2'
            r2 = cli('demo', out2)
            self.assertEqual(r2.returncode, 0)
            self.assertEqual((out1 / 'result.json').read_bytes(), (out2 / 'result.json').read_bytes())

    def test_inspect_run_verify_and_tamper_detection(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            case_path = write_json(td / 'case.json', demo_case())
            r = cli('inspect', case_path)
            self.assertEqual(r.returncode, 0, r.stderr)
            info = json.loads(r.stdout)
            self.assertEqual(info['case_id'], 'demo-synthetic-if-wm-001')
            self.assertEqual(info['records_found'], 17)
            self.assertEqual(info['record_list_path'], ['records'])
            self.assertTrue(info['contract_declared'])
            out = td / 'out' / 'result.json'
            r = cli('run', case_path, out)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            result_path = out
            self.assertTrue(result_path.is_file())
            res = json.loads(result_path.read_text('utf8'))
            self.assertEqual(res['status'], 'ok')
            self.assertTrue(res['verification']['ok'])
            r = cli('verify', result_path, case_path)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            v = json.loads(r.stdout)
            self.assertTrue(v['ok'])
            self.assertEqual((v['checks_passed'], v['checks_total'], v['failed']), (15, 15, []))
            tampered = copy.deepcopy(res)
            for field in tampered['evidence_matrix'][0]['fields'].values():
                if isinstance(field, dict) and field.get('quote'):
                    field['quote'] = field['quote'] + ' TAMPERED'
                    break
            tampered_path = write_json(td / 'tampered.json', tampered)
            r = cli('verify', tampered_path, case_path)
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            vt = json.loads(r.stdout)
            self.assertFalse(vt['ok'])
            self.assertIn('evidence_grounding', vt['failed'])

    def test_run_with_overrides_and_work_files(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            case_path = write_json(td / 'case.json', demo_case())
            overrides = {'screening': {
                'R011': {'stage': 'fulltext', 'decision': 'include',
                         'reason': 'Manual override: abstract reports a null result relevant to the review question',
                         'evidence': [{'field': 'abstract', 'locator': 'abstract#s3[142:232]',
                                       'quote': 'Results: Working memory accuracy was not associated with alternate-day fasting (p = 0.31).'}]},
                'R005': {'stage': 'title_abstract', 'decision': 'exclude', 'reason': 'invalid override without reason code'},
            }, 'notes': ['unit-test override']}
            overrides_path = write_json(td / 'overrides.json', overrides)
            out = td / 'out' / 'result.json'
            work = td / 'out' / 'work' / 'slr'
            r = cli('run', case_path, out, '--work', work, '--overrides', overrides_path)
            self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-1500:])
            res = json.loads(out.read_text('utf8'))
            self.assertEqual((res['status'], res['verification']['ok']), ('ok', True))
            self.assertEqual(res['prisma']['included_ids'], ['R001', 'R003', 'R004', 'R011', 'R012'])
            changes = [(c['record_id'], c['from'], c['to']) for c in res['screening']['override_changes']]
            self.assertEqual(changes, [('R011', 'exclude', 'include')])
            issues = [(i['record_id'], i['issue']) for i in res['screening']['override_issues']]
            self.assertEqual(issues, [('R005', 'exclude_override_requires_reason_code_and_reason')])
            grades = {a['record_id']: (a['grade'], a['basis'], a['provisional']) for a in res['quality_appraisal']['assessments']}
            self.assertEqual(grades['R011'], ('moderate', 'abstract', True))
            utypes = [u['type'] for u in res['uncertainty']]
            self.assertIn('override_issue', utypes)
            self.assertIn('appraised_without_fulltext', utypes)
            grounding = [c for c in res['verification']['checks'] if c['id'] == 'evidence_grounding'][0]
            self.assertEqual(grounding['detail'], 'verified_quotes=39, mismatches=0')
            clog = [c['type'] for c in res['change_log']]
            self.assertEqual(clog[:2], ['screening_override', 'override_rejected'])
            self.assertIn('agent_note', clog)
            expected_files = ['deduplication.json', 'evidence_matrix.json', 'gaps_uncertainty.json', 'prisma.json',
                              'protocol.json', 'quality_appraisal.json', 'screening.json', 'search.json',
                              'synthesis.json', 'verification.json']
            self.assertEqual(sorted(p.name for p in work.glob('*.json')), expected_files)
            for name in expected_files:
                self.assertIsInstance(json.loads((work / name).read_text('utf8')), (dict, list))
            r2 = cli('verify', out, case_path)
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)

    def test_malformed_and_missing_case_fail_gracefully(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            bad = td / 'bad.json'
            bad.write_text('{"case_id": "broken", "records": [', encoding='utf8')
            out = td / 'out' / 'result.json'
            r = cli('run', bad, out)
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            res = json.loads(out.read_text('utf8'))
            self.assertEqual(res['status'], 'failed')
            self.assertEqual(res['case_id'], 'bad')
            self.assertFalse(res['verification']['ok'])
            self.assertEqual(res['verification']['failed'], ['case_parsed'])
            self.assertEqual(res['prisma']['identified'], 0)
            self.assertEqual([u['type'] for u in res['uncertainty']], ['pipeline_failed'])
            for key in ('research_question', 'protocol', 'search_strategy', 'deduplication', 'screening', 'prisma',
                        'quality_appraisal', 'evidence_matrix', 'synthesis', 'confidence', 'conflicts', 'research_gaps',
                        'uncertainty', 'sources', 'records', 'report', 'verification', 'contract', 'change_log'):
                self.assertIn(key, res)
            r2 = cli('verify', out, bad)
            self.assertEqual(r2.returncode, 2, r2.stdout + r2.stderr)
            v = json.loads(r2.stdout)
            self.assertFalse(v['ok'])
            self.assertIn('error', v)
            missing_out = td / 'missing_out' / 'result.json'
            r3 = cli('run', td / 'does_not_exist.json', missing_out)
            self.assertEqual(r3.returncode, 2, r3.stdout + r3.stderr)
            res3 = json.loads(missing_out.read_text('utf8'))
            self.assertEqual(res3['status'], 'failed')
            self.assertIn('not found', res3['status_detail'])


class ImprovementFeatureTests(unittest.TestCase):
    def _demo(self):
        return slr_case.build_result(demo_case(), 'case.json')

    def test_prisma_flow_boxes_ids_and_tamper_detection(self):
        res = self._demo()
        pr = res['prisma']
        flow = {b['box']: b for b in pr['flow']}
        self.assertEqual(len(pr['flow']), 10)
        self.assertEqual(flow['identification']['n'], pr['identified'])
        self.assertEqual(flow['screened']['n'], pr['screened'])
        self.assertEqual(flow['title_abstract_excluded']['n'], pr['title_abstract_excluded'])
        self.assertEqual(flow['fulltext_assessed']['n'], pr['fulltext_assessed'])
        self.assertEqual(flow['included']['n'], pr['included'])
        self.assertEqual(flow['duplicates_removed']['ids'], ['R002', 'R013', 'R017'])
        self.assertEqual(pr['duplicate_ids'], ['R002', 'R013', 'R017'])
        self.assertEqual(pr['excluded_ids']['title_abstract'], ['R005', 'R006', 'R007', 'R008', 'R009', 'R010', 'R016'])
        self.assertEqual(pr['excluded_ids']['fulltext'], ['R011', 'R015'])
        self.assertEqual(pr['excluded_reason_ids']['fulltext'], {'E6': ['R011', 'R015']})
        self.assertEqual(pr['excluded_reason_ids']['title_abstract']['E7'], ['R016'])
        self.assertEqual(pr['fulltext_missing'], 2)
        self.assertEqual(pr['fulltext_missing_ids'], ['R011', 'R015'])
        self.assertEqual(flow['title_abstract_excluded']['by_reason'], pr['excluded_reason_ids']['title_abstract'])
        self.assertTrue(pr['consistent'])
        items, _ = slr_case.find_record_items(demo_case())
        recs, _, _ = slr_core.normalize_records(items, '.')
        bad = copy.deepcopy(res)
        bad['prisma']['flow'][2]['n'] = 99
        v = slr_report.verify_result(bad, recs)
        self.assertFalse(v['ok'])
        self.assertIn('prisma_flow_consistent', v['failed'])

    def test_dedup_provenance_and_duplicate_basis(self):
        res = self._demo()
        ded = res['deduplication']
        self.assertEqual(ded['method_counts'], {'doi': 2, 'title': 1})
        by_id = {d['id']: d for d in ded['duplicates']}
        self.assertEqual(by_id['R002']['match_basis'], 'doi')
        self.assertEqual(by_id['R013']['match_basis'], 'title')
        self.assertEqual(by_id['R013']['reason'], 'same_title_compatible')
        self.assertEqual(by_id['R017']['match_basis'], 'doi')
        for d in ded['duplicates']:
            self.assertIn('merged_fields', d)
            self.assertIn('merged_into', d)
        clusters = {c['kept_id']: c for c in ded['clusters']}
        self.assertEqual(sorted(clusters), ['R001', 'R003', 'R004'])
        self.assertEqual(clusters['R003']['merged_ids'], ['R013'])
        self.assertTrue(all('merged_fields' in p for c in ded['clusters'] for p in c['merged_field_provenance']))

    def test_source_error_uncertainty_and_fulltext_missing(self):
        res = self._demo()
        rec = [r for r in res['records'] if r['record_id'] == 'R015'][0]
        self.assertEqual(rec['retrieval_status'], 'error')
        self.assertEqual(rec['retrieval_error'], 'pdf_text_layer_missing')
        self.assertIn('source_error:pdf_text_layer_missing', rec['flags'])
        self.assertIn('fulltext_unavailable_at_source', rec['flags'])
        self.assertEqual((rec['screening_decision'], rec['reason_code']), ('exclude', 'E6'))
        src = [s for s in res['sources'] if s['record_id'] == 'R015'][0]
        self.assertEqual((src['retrieval_status'], src['retrieval_error']), ('error', 'pdf_text_layer_missing'))
        unc = [u for u in res['uncertainty'] if u['type'] == 'source_unavailable']
        self.assertEqual(len(unc), 1)
        self.assertEqual(unc[0]['record_ids'], ['R015'])
        self.assertIn('pdf_text_layer_missing', unc[0]['detail'])

    def test_contract_dict_required_sections_fuzzy_and_input_fallback(self):
        raw = {'case_id': 'contract-dict-1', 'title': 'Contract dict', 'research_question': 'Does fasting affect memory?',
               'output_contract': {'required_sections': ['executive_summary', 'prisma', 'synthesis'],
                                   'properties': {'executive_summary': {'type': 'string', 'description': 'brief'},
                                                  'prisma': {'type': 'object'}},
                                   'custom_score_note': 'string', 'research_proposal_draft': 'object'},
               'custom_score_note': {'a': 1}, 'records': []}
        res = slr_case.build_result(raw, 'case.json')
        self.assertEqual((res['status'], res['verification']['ok']), ('ok', True))
        self.assertEqual(res['contract']['unresolved_fields'], [])
        origins = {f['name']: (f['origin'], f['mapped_to']) for f in res['contract']['fields']}
        self.assertEqual(origins['executive_summary'], ('direct', 'executive_summary'))
        self.assertEqual(origins['prisma'], ('direct', 'prisma'))
        self.assertEqual(origins['synthesis'], ('direct', 'synthesis'))
        self.assertEqual(origins['custom_score_note'], ('input_case_field', 'custom_score_note'))
        self.assertEqual(res['custom_score_note'], {'a': 1})
        self.assertEqual(origins['research_proposal_draft'], ('fuzzy_alias', 'bounded_proposal'))
        self.assertEqual(res['research_proposal_draft'], res['bounded_proposal'])

    def test_prose_protocol_scan_and_search_strategy_string(self):
        raw = {'case_id': 'prose-1', 'title': 'Prose',
               'research_question': 'In healthy adults, does intermittent fasting affect working memory?',
               'protocol_text': 'Eligible studies were randomised controlled trials only published between 2015 and 2024 in English only, and full text must be available for inclusion. We excluded animal studies.',
               'records': [
                   {'id': 'A1', 'title': 'Intermittent fasting working memory trial', 'abstract': 'Randomized trial in healthy adults; working memory improved (p=0.02).', 'year': 2021, 'study_type': 'rct', 'language': 'en', 'fulltext': 'Full text.'},
                   {'id': 'A2', 'title': 'Intermittent fasting working memory old trial', 'abstract': 'Randomized trial in healthy adults; working memory improved (p=0.02).', 'year': 2010, 'study_type': 'rct', 'language': 'en', 'fulltext': 'Full text.'}]}
        res = slr_case.build_result(raw, 'case.json')
        scope = res['protocol']['scope']
        self.assertEqual((scope['year_min'], scope['year_max']), (2015, 2024))
        self.assertEqual(scope['language'], ['en'])
        self.assertEqual(scope['study_types'], ['rct'])
        self.assertTrue(scope['fulltext_required'])
        self.assertEqual(res['prisma']['included_ids'], ['A1'])
        self.assertEqual(res['prisma']['excluded_reasons']['title_abstract'], {'E4': 1})
        raw2 = copy.deepcopy(raw)
        raw2.pop('protocol_text')
        raw2['search_strategy'] = ('We searched PubMed and Embase using a structured Boolean strategy combined with citation chasing and manual screening of reference lists for eligible randomized trials published between 2015 and 2024 in English only across two databases.')
        res2 = slr_case.build_result(raw2, 'case.json')
        scope2 = res2['protocol']['scope']
        self.assertEqual((scope2['year_min'], scope2['year_max']), (2015, 2024))
        self.assertEqual(scope2['language'], ['en'])
        self.assertEqual(len(res2['protocol']['provided_protocol_text']), 1)

    def test_derived_question_topics_criterion(self):
        scope = {'year_min': 2015, 'year_max': 2024, 'language': ['en'], 'study_types': ['rct', 'cohort'],
                 'fulltext_required': True, 'inclusion_criteria': ['healthy adults'], 'exclusion_criteria': ['animal study']}
        q = 'In healthy adults, does intermittent fasting affect working memory?'
        ci = slr_core.build_criteria(scope, q)
        by_id = {c['id']: c for c in ci['criteria']}
        self.assertIn('D-question-topics', by_id)
        self.assertEqual(by_id['D-question-topics']['source'], 'derived_question_terms')
        self.assertEqual(ci['derived_count'], 5)
        recs, _, _ = slr_core.normalize_records([
            {'id': 'U1', 'title': 'Chocolate consumption and sleep quality among nurses', 'abstract': 'Randomized trial of 50 nurses; sleep quality improved (p=0.04).', 'year': 2021, 'study_type': 'rct', 'language': 'en', 'fulltext': 'Full text about chocolate and sleep only.'},
            {'id': 'U2', 'title': 'Intermittent fasting and working memory', 'abstract': 'Randomized trial in healthy adults; working memory improved.', 'year': 2021, 'study_type': 'rct', 'language': 'en', 'fulltext': 'Full text.'}], '.')
        sc = slr_core.screen_records(recs, ci, None)
        ta = {d['record_id']: d for d in sc['rounds']['title_abstract']}
        self.assertEqual((ta['U1']['decision'], ta['U1']['reason_code'], ta['U1']['rule_ids']), ('exclude', 'E1', ['D-question-topics']))
        self.assertTrue(ta['U1']['evidence'][0]['quote'].startswith('Chocolate'))
        self.assertEqual(ta['U2']['decision'], 'include')
        ci2 = slr_core.build_criteria(scope, '')
        self.assertNotIn('D-question-topics', {c['id'] for c in ci2['criteria']})
        ci3 = slr_core.build_criteria(dict(scope, topic_terms=['fasting', 'memory']), q)
        ids3 = {c['id'] for c in ci3['criteria']}
        self.assertIn('D-topic', ids3)
        self.assertNotIn('D-question-topics', ids3)

    def test_demo_comparison_and_inspect_new_metrics(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / 'demo out'
            r = cli('demo', out)
            self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-1000:])
            comp = json.loads((out / 'comparison.json').read_text('utf8'))
            m = comp['method']
            self.assertEqual((m['flow_boxes'], m['proposal_steps'], m['constraints_count']), (10, 9, 12))
            self.assertTrue(m['executive_summary_present'])
            self.assertEqual(m['self_check']['total'], 15)
            res = json.loads((out / 'result.json').read_text('utf8'))
            self.assertIsInstance(res['executive_summary'], str)
            self.assertIn('17 records identified', res['executive_summary'])
            self.assertGreaterEqual(len(res['constraints']), 3)
            for c in res['constraints']:
                self.assertTrue(all(k in c for k in ('id', 'type', 'constraint', 'source', 'effect')))
            bp = res['bounded_proposal']
            self.assertEqual(bp['basis'], 'supplied_corpus_only')
            self.assertEqual(bp['proposal_type'], 'evidence_bounded_next_step_proposal')
            self.assertGreaterEqual(len(bp['proposed_next_steps']), 1)
            self.assertTrue(bp['not_claimed'])
            self.assertTrue(bp['approval_gates'])
            for heading in ('## 0. Executive summary', '## 7. Bounded proposal and constraints', '## 8. Self-verification'):
                self.assertIn(heading, res['report'])
            case_path = write_json(Path(td) / 'case.json', demo_case())
            ri = cli('inspect', case_path)
            self.assertEqual(ri.returncode, 0, ri.stderr)
            info = json.loads(ri.stdout)
            self.assertEqual(info['retrieval_error_records'], 1)
            self.assertEqual(info['records_found'], 17)
            self.assertTrue(info['contract_declared'])

    def test_cli_option_form_task_text_and_spaced_paths(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            d = td / '案例 目录'
            d.mkdir()
            raw = {'case_id': 'cli-opt-1', 'title': 'CLI options',
                   'scope': {'year_min': 2015, 'year_max': 2024, 'language': ['en'], 'study_types': ['rct'], 'fulltext_required': False},
                   'records': [{'id': 'C1', 'title': 'Intermittent fasting working memory trial', 'abstract': 'Randomized trial in healthy adults. Results: working memory improved (p=0.02).', 'year': 2021, 'study_type': 'rct', 'language': 'en'}]}
            cp = write_json(d / 'case file.json', raw)
            out_dir = td / '输出 结果'
            out_dir.mkdir()
            op = out_dir / 'result file.json'
            task = '综述任务' + chr(10) + '研究问题：在健康成人中，间歇性禁食是否影响工作记忆？'
            r = cli('run', '--case', cp, '--output', op, '--task-text', task)
            self.assertEqual(r.returncode, 0, r.stdout[-1000:] + r.stderr[-800:])
            res = json.loads(op.read_text('utf8'))
            self.assertEqual((res['status'], res['verification']['ok']), ('ok', True))
            self.assertEqual(res['research_question']['source'], 'task_text')
            self.assertEqual(res['research_question']['text'], '在健康成人中，间歇性禁食是否影响工作记忆？')
            self.assertEqual(res['prisma']['included_ids'], ['C1'])
            r2 = cli('run', cp, '-o', out_dir / 'result2.json')
            self.assertEqual(r2.returncode, 0, r2.stdout[-800:] + r2.stderr[-800:])
            self.assertTrue((out_dir / 'result2.json').is_file())

    def test_missing_metadata_is_uncertain_not_fabricated(self):
        raw = {'case_id': 'missing-1', 'title': 'Missing metadata',
               'research_question': 'In healthy adults, does intermittent fasting affect working memory?',
               'scope': {'year_min': 2015, 'year_max': 2024, 'language': ['en'], 'study_types': ['rct'], 'fulltext_required': False},
               'records': [{'id': 'M1', 'title': 'Intermittent fasting working memory trial', 'abstract': 'Randomized trial in healthy adults. Results: working memory improved (p=0.02).', 'study_type': 'rct', 'language': 'en'}]}
        res = slr_case.build_result(raw, 'case.json')
        self.assertEqual((res['status'], res['verification']['ok']), ('ok', True))
        dec = res['screening']['rounds']['title_abstract'][0]
        self.assertEqual((dec['decision'], dec['reason_code']), ('uncertain', 'U-metadata'))
        self.assertEqual(res['prisma']['title_abstract_uncertain'], 1)
        self.assertEqual(res['prisma']['included_ids'], [])
        self.assertEqual(res['prisma']['excluded_reasons'], {'title_abstract': {}, 'fulltext': {}})
        self.assertEqual(res['evidence_matrix'], [])
        self.assertEqual(res['synthesis']['claims'], [])
        self.assertTrue(any(u['type'] == 'screening_uncertain' and 'M1' in u['record_ids'] for u in res['uncertainty']))

    def test_error_only_corpus_is_uncertain_not_included(self):
        raw = {'case_id': 'err-1', 'title': 'Err',
               'research_question': 'In healthy adults, does intermittent fasting affect working memory?',
               'scope': {'year_min': 2015, 'year_max': 2024, 'language': ['en'], 'study_types': ['rct'], 'fulltext_required': True},
               'records': [{'id': 'E1', 'title': 'Intermittent fasting and working memory trial', 'abstract': 'Randomized trial in healthy adults. Results: working memory improved (p=0.01).', 'year': 2022, 'study_type': 'rct', 'language': 'en', 'status': 'error', 'error': 'timeout_fetching_fulltext'}]}
        res = slr_case.build_result(raw, 'case.json')
        self.assertEqual((res['status'], res['verification']['ok']), ('ok', True))
        self.assertEqual(res['prisma']['included_ids'], [])
        self.assertEqual(res['prisma']['excluded_reasons']['fulltext'], {'E6': 1})
        self.assertEqual([g['type'] for g in res['research_gaps']], ['no_included_studies'])
        types = [u['type'] for u in res['uncertainty']]
        self.assertIn('source_unavailable', types)
        rec = res['records'][0]
        self.assertIn('source_error:timeout_fetching_fulltext', rec['flags'])
        self.assertEqual((rec['retrieval_status'], rec['retrieval_error']), ('error', 'timeout_fetching_fulltext'))
        self.assertEqual(res['quality_appraisal']['assessments'], [])

    def test_dedup_merge_fills_missing_fields_with_provenance(self):
        raw = {'case_id': 'fill-1', 'title': 'Fill',
               'research_question': 'In healthy adults, does intermittent fasting affect working memory?',
               'scope': {'year_min': 2015, 'year_max': 2024, 'language': ['en'], 'study_types': ['rct'], 'fulltext_required': True},
               'records': [
                   {'id': 'A1', 'title': 'Intermittent fasting and working memory trial', 'abstract': 'Randomized trial in healthy adults. Results: working memory improved (p=0.01). Limitations: small sample.', 'fulltext': 'Full text of the randomized trial in healthy adults with results and limitations.', 'doi': '10.5555/xyz.1'},
                   {'id': 'A2', 'title': 'Intermittent fasting and working memory trial duplicate record', 'abstract': 'Randomized trial in healthy adults; working memory improved.', 'year': 2021, 'study_type': 'rct', 'language': 'en', 'authors': ['Li X'], 'venue': 'Journal of Tests', 'doi': '10.5555/xyz.1'}]}
        res = slr_case.build_result(raw, 'case.json')
        self.assertEqual((res['status'], res['verification']['ok']), ('ok', True))
        ded = res['deduplication']
        self.assertEqual(ded['duplicates_removed'], 1)
        dup = ded['duplicates'][0]
        self.assertEqual((dup['id'], dup['merged_into']), ('A1', 'A2'))
        self.assertEqual(dup['merged_fields'], ['fulltext'])
        cluster = ded['clusters'][0]
        self.assertEqual((cluster['kept_id'], cluster['merged_ids']), ('A2', ['A1']))
        self.assertEqual(cluster['merged_field_provenance'], [{'id': 'A1', 'merged_fields': ['fulltext']}])
        primary = [r for r in res['records'] if r['record_id'] == 'A2'][0]
        self.assertTrue(primary['has_fulltext'])
        self.assertEqual(res['prisma']['included_ids'], ['A2'])

    def test_overrides_keep_prisma_flow_consistent(self):
        overrides = {'screening': {'R011': {'stage': 'fulltext', 'decision': 'include',
                                            'reason': 'Manual override: abstract reports a null result relevant to the review question',
                                            'evidence': [{'field': 'abstract', 'locator': 'abstract#s3[142:232]', 'quote': 'Results: Working memory accuracy was not associated with alternate-day fasting (p = 0.31).'}]}}}
        res = slr_case.build_result(demo_case(), 'case.json', overrides)
        self.assertEqual((res['status'], res['verification']['ok']), ('ok', True))
        self.assertIn('R011', res['prisma']['included_ids'])
        self.assertEqual(len(res['prisma']['included_ids']), 5)
        flow = {b['box']: b for b in res['prisma']['flow']}
        self.assertEqual(flow['included']['n'], 5)
        self.assertIn('R011', flow['included']['ids'])
        self.assertEqual(flow['fulltext_excluded']['ids'], ['R015'])
        self.assertEqual(res['prisma']['excluded_ids']['fulltext'], ['R015'])
        self.assertTrue(res['prisma']['consistent'])
        self.assertTrue(all(i['ok'] for i in res['prisma']['identities']))

    def test_material_pdf_extraction_discovery_and_loading(self):
        import slr_util
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            stream = b'BT /F1 12 Tf 72 720 Td (Results: Working memory improved with intermittent fasting in healthy adults, p = 0.02.) Tj ET'
            pdf = root / 'R1.pdf'
            pdf.write_bytes(b'%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n2 0 obj\n<< /Length ' + str(len(stream)).encode() + b' >>\nstream\n' + stream + b'\nendstream\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF\n')
            text, method = slr_util.read_document(pdf)
            self.assertIn('Working memory improved', text)
            self.assertNotEqual(method, 'unavailable')
            missing_text, missing_method = slr_util.read_document(root / 'missing.pdf')
            self.assertEqual(missing_text, '')
            self.assertTrue(missing_method.startswith('error:'))
            src = root / 'sources'
            src.mkdir()
            (src / 'D2.txt').write_text('Results: Physical activity improved working memory in healthy adults (p = 0.03). Limitations: observational design.', encoding='utf8')
            files = slr_util.discover_material_files(root)
            self.assertEqual(sorted(p.name for p in files), ['D2.txt', 'R1.pdf'])
            self.assertEqual(slr_util.match_material_file({'id': 'D2'}, files).name, 'D2.txt')
            case = {'case_id': 'mat-case', 'research_question': 'Does intermittent fasting affect working memory?',
                    'scope': {'inclusion_criteria': ['adults'], 'fulltext_required': False},
                    'records': [
                        {'id': 'R1', 'title': 'Intermittent fasting and working memory trial', 'year': 2021, 'type': 'rct',
                         'language': 'en', 'abstract': 'We tested intermittent fasting on working memory.'},
                        {'id': 'D2', 'title': 'Physical activity and working memory cohort', 'year': 2020, 'type': 'cohort',
                         'language': 'en', 'abstract': 'We examined physical activity and working memory in adults.'},
                        {'id': 'D3', 'title': 'No material record', 'year': 2020, 'type': 'cohort', 'language': 'en',
                         'abstract': 'Results: Working memory was unchanged without an attached material.'}]}
            case_path = write_json(root / 'case.json', case)
            res = slr_case.build_result(case, str(case_path))
            self.assertEqual((res['status'], res['verification']['ok']), ('ok', True))
            mat = res['materials']
            self.assertEqual(sorted(mat['files_discovered']), ['D2.txt', 'R1.pdf'])
            self.assertEqual(sorted(mat['fulltext_loaded_ids']), ['D2', 'R1'])
            self.assertEqual(mat['unreadable_fulltext_ids'], [])
            self.assertTrue(mat['extraction_methods'])
            self.assertIn('source_material_loaded', [c['type'] for c in res['change_log']])
            self.assertIn('material_files_discovered', [c['type'] for c in res['change_log']])
            self.assertEqual(sorted(res['prisma']['included_ids']), ['D2', 'D3', 'R1'])
            ev = {m['record_id']: m for m in res['evidence_matrix']}
            self.assertEqual(ev['R1']['fields']['key_finding']['field'], 'fulltext')
            self.assertIn('fulltext#', ev['R1']['fields']['key_finding']['locator'])
            self.assertTrue(any(r['record_id'] == 'R1' and r['has_fulltext'] for r in res['records']))

    def test_material_match_by_doi_and_title_words(self):
        import slr_util
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            a = root / '10.1234_abc.567.pdf'
            b = root / 'physical-activity-cardiovascular-events-cohort.txt'
            a.write_bytes(b'x')
            b.write_text('text', encoding='utf8')
            files = [a, b]
            self.assertEqual(slr_util.match_material_file({'id': 'X1', 'doi': '10.1234/abc.567'}, files).name, '10.1234_abc.567.pdf')
            hit = slr_util.match_material_file({'id': 'X2', 'title': 'Physical activity and cardiovascular events in a cohort'}, files)
            self.assertEqual(hit.name, 'physical-activity-cardiovascular-events-cohort.txt')
            self.assertIsNone(slr_util.match_material_file({'id': 'X3', 'title': 'Unrelated fasting trial'}, files))

    def test_aux_sources_merge_no_double_count_and_doc_only_skipped(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / 'SRC-1.txt').write_text('Results: Time-restricted eating improved working memory in healthy adults (p = 0.03). Limitations: small sample.', encoding='utf8')
            raw = {'case_id': 'aux-case', 'research_question': 'Does intermittent fasting affect working memory?',
                   'records': [
                       {'id': 'A1', 'source_id': 'SRC-1', 'title': 'Intermittent fasting and working memory trial', 'year': 2021, 'type': 'rct', 'language': 'en', 'abstract': 'We tested intermittent fasting.'},
                       {'id': 'A2', 'title': 'Intermittent fasting and memory cohort', 'year': 2020, 'type': 'cohort', 'language': 'en', 'abstract': 'Results: Working memory showed no association with intermittent fasting (p = 0.4).'}],
                   'sources': [
                       {'id': 'SRC-1', 'file': 'SRC-1.txt'},
                       {'file': 'orphan-notes.pdf', 'note': 'Document-level note with no linked record'}],
                   'documents': [{'file': 'extra.pdf', 'title': 'Unlinked document-only entry'}]}
            case_path = write_json(root / 'case.json', raw)
            res = slr_case.build_result(raw, str(case_path))
            self.assertEqual((res['status'], res['verification']['ok']), ('ok', True))
            self.assertEqual([r['record_id'] for r in res['records']], ['A1', 'A2'])
            self.assertEqual((res['prisma']['identified'], res['prisma']['included']), (2, 2))
            self.assertEqual(res['materials']['fulltext_loaded_ids'], ['A1'])
            self.assertEqual(res['materials']['files_discovered'], ['SRC-1.txt'])
            self.assertTrue(any(r['record_id'] == 'A1' and r['has_fulltext'] for r in res['records']))

    def test_task_text_contract_and_question_fallback(self):
        base = {'scope': {'inclusion_criteria': ['healthy adults'], 'exclusion_criteria': ['animal']},
                'records': [
                    {'id': 'C1', 'title': 'Intermittent fasting and working memory trial', 'abstract': 'Methods: randomized 60 healthy adults. Results: Working memory improved with intermittent fasting (p = 0.03). Limitations: small sample.', 'year': 2021, 'type': 'rct', 'language': 'en'},
                    {'id': 'C2', 'title': 'Intermittent fasting and cognition cohort', 'abstract': 'Methods: cohort of 200 healthy adults. Results: No significant association between intermittent fasting and working memory (p = 0.5). Limitations: observational.', 'year': 2022, 'type': 'cohort', 'language': 'en'}]}
        task = '## Research question\nIn healthy adults, does intermittent fasting affect working memory?\n\n## Output contract\n- case_id: string identifier\n- verification: object with self-checks\n- research_gaps: list of gaps\n'
        raw = dict(base)
        raw['case_id'] = 'task-contract-case'
        res = slr_case.build_result(raw, 'case.json', task_text=task)
        self.assertEqual((res['status'], res['verification']['ok']), ('ok', True))
        self.assertEqual(res['research_question']['text'], 'In healthy adults, does intermittent fasting affect working memory?')
        self.assertEqual(res['research_question']['source'], 'task_text')
        self.assertEqual(res['contract']['source'], 'task')
        self.assertEqual([f['name'] for f in res['contract']['fields']], ['case_id', 'verification', 'research_gaps'])
        self.assertEqual(res['contract']['unresolved_fields'], [])
        self.assertIn('question_from_task', [c['type'] for c in res['change_log']])
        self.assertIn('contract_from_task_text', [c['type'] for c in res['change_log']])
        parsed = slr_case.parse_contract({'case_id': 'x'}, 'output_contract: {"case_id": "string", "prisma": "object"}')
        self.assertEqual(parsed['source'], 'task')
        self.assertEqual([f['name'] for f in parsed['fields']], ['case_id', 'prisma'])
        merged = slr_case.parse_contract({'case_id': 'x', 'output_contract': {'prisma': 'object'}}, '## Output contract\n- research_gaps: list')
        self.assertEqual(merged['source'], 'case+task')
        self.assertEqual(sorted(f['name'] for f in merged['fields']), ['prisma', 'research_gaps'])
        raw2 = dict(base)
        raw2['case_id'] = 'task-contract-bogus'
        res2 = slr_case.build_result(raw2, 'case.json', task_text='output_contract: {"case_id": "string", "prisma": "object", "bogus_field": "number"}')
        self.assertEqual((res2['status'], res2['verification']['ok']), ('partial', False))
        self.assertIn('bogus_field', [f['name'] for f in res2['contract']['fields'] if not f['present']])

    def test_rule_synonyms_criteria_inventory_and_include_binding(self):
        raw = {'case_id': 'rule-syn-case',
               'research_question': 'In healthy adults, does intermittent fasting affect working memory?',
               'scope': {
                   'inclusion_criteria': [
                       {'id': 'I1', 'text': 'Published from 2018 onward', 'rule': {'field': 'publication_year', 'operator': '>=', 'value': '2018'}},
                       {'id': 'I2', 'text': 'Peer-reviewed journal publication'}],
                   'exclusion_criteria': [
                       {'code': 'E1', 'statement': 'Animal studies', 'rule': {'field': 'study_design', 'operator': '==', 'value': 'animal'}}]},
               'records': [
                   {'id': 'S1', 'title': 'Intermittent fasting and working memory trial', 'abstract': 'Methods: randomized 60 healthy adults. Results: Working memory improved with intermittent fasting (p = 0.02). Limitations: small sample.', 'year': 2021, 'type': 'rct', 'language': 'en'},
                   {'id': 'S2', 'title': 'Intermittent fasting animal memory study', 'abstract': 'Methods: mice were fasted. Results: Working memory improved in mice.', 'year': 2020, 'type': 'animal', 'language': 'en'},
                   {'id': 'S3', 'title': 'Intermittent fasting and working memory trial 2015', 'abstract': 'Methods: randomized 40 healthy adults. Results: Working memory improved with intermittent fasting (p = 0.04). Limitations: small sample.', 'year': 2015, 'type': 'rct', 'language': 'en'}]}
        res = slr_case.build_result(raw, 'case.json')
        self.assertEqual((res['status'], res['verification']['ok']), ('ok', True))
        self.assertEqual(res['prisma']['included_ids'], ['S1'])
        self.assertEqual(res['prisma']['excluded_ids']['title_abstract'], ['S2', 'S3'])
        ta = {d['record_id']: d for d in res['screening']['rounds']['title_abstract']}
        self.assertEqual(ta['S2']['reason_code'], 'E1')
        self.assertEqual(ta['S3']['reason_code'], 'I1')
        inc = ta['S1']
        self.assertEqual((inc['decision'], inc['reviewer']), ('include', 'rule_engine'))
        self.assertIn('I1', inc['matched_criteria'])
        self.assertTrue({'I1', 'E1'}.issubset(set(inc['criteria_checked'])))
        self.assertTrue(inc['evidence'])
        self.assertTrue(all(e.get('locator') for e in inc['evidence']))
        ft_inc = [d for d in res['screening']['rounds']['fulltext'] if d['record_id'] == 'S1'][0]
        self.assertIn('I1', ft_inc['matched_criteria'])
        self.assertTrue(ft_inc['evidence'])
        inv = {i['id']: i for i in res['protocol']['criteria_inventory']}
        self.assertTrue(inv['I1']['machine_checkable'])
        self.assertEqual(inv['I1']['rules'][0], {'field': 'year', 'op': 'gte', 'value': 2018})
        self.assertEqual(inv['E1']['rules'][0]['field'], 'type')
        self.assertEqual(inv['I1']['stage'], 'title_abstract')
        self.assertFalse(inv['I2']['machine_checkable'])
        self.assertIsNone(inv['I2']['stage'])
        self.assertTrue(inv['I2']['handling'])
        tampered = copy.deepcopy(res)
        for d in tampered['screening']['rounds']['title_abstract']:
            if d['record_id'] == 'S1':
                d['evidence'] = []
        v = slr_report.verify_result(tampered)
        self.assertIn('include_decisions_bound', v['failed'])

    def test_question_breakdown_case_constraints_and_bounded_proposal(self):
        raw = {'case_id': 'pico-constraints-case', 'title': 'Fictional PICO constraints case',
               'research_question': 'In older adults with hypertension, does home blood pressure telemonitoring reduce stroke risk compared with usual care?',
               'protocol': {'population': 'older adults with hypertension', 'intervention': 'home blood pressure telemonitoring',
                            'comparison': 'usual care', 'outcome': 'stroke risk', 'context': 'primary care'},
               'constraints': ['Use only supplied records', {'id': 'K-2', 'text': 'Do not infer individual treatment recommendations'}],
               'scenario': {'horizon': '6 months', 'budget': '20 person-hours'},
               'scope': {'year_min': 2015, 'year_max': 2024, 'language': ['en'], 'study_types': ['rct'], 'fulltext_required': False},
               'records': [
                   {'id': 'P1', 'title': 'Telemonitoring and stroke risk in older adults randomized trial', 'abstract': 'Methods: randomized 400 older adults with hypertension to home blood pressure telemonitoring or usual care. Results: Telemonitoring reduced stroke risk compared with usual care (RR=0.78). Limitations: single health system.', 'year': 2021, 'type': 'rct', 'language': 'en'},
                   {'id': 'P2', 'title': 'Home telemonitoring blood pressure hypertension cohort', 'abstract': 'Methods: cohort of 900 older adults with hypertension using home telemonitoring. Results: No significant difference in stroke risk compared with usual care (p = 0.42). Limitations: observational.', 'year': 2022, 'type': 'cohort', 'language': 'en'}]}
        res = slr_case.build_result(raw, 'case.json')
        self.assertEqual((res['status'], res['verification']['ok']), ('ok', True))
        bd = res['question_breakdown']
        self.assertEqual((bd['decomposition_status'], bd['framework']), ('structured', 'provided'))
        self.assertEqual(bd['population'], 'older adults with hypertension')
        self.assertEqual(bd['intervention'], 'home blood pressure telemonitoring')
        self.assertEqual(bd['comparison'], 'usual care')
        self.assertEqual(bd['outcome'], 'stroke risk')
        self.assertEqual(bd['context'], 'primary care')
        self.assertEqual(bd['timeframe'], {'from': 2015, 'to': 2024})
        self.assertEqual(bd['languages'], ['en'])
        self.assertEqual(bd['study_designs'], ['rct'])
        self.assertTrue(bd['concepts'])
        ks = [c for c in res['constraints'] if c['type'] == 'case_supplied']
        self.assertEqual(len(ks), 2)
        self.assertTrue(all(c['source'] == 'case_input' for c in ks))
        bp = res['bounded_proposal']
        self.assertEqual(bp['supplied_constraints'], ['Use only supplied records', 'K-2: Do not infer individual treatment recommendations'])
        self.assertEqual(bp['supplied_scenario'], {'horizon': '6 months', 'budget': '20 person-hours'})
        self.assertEqual(bp['proposed_next_steps'][0]['kind'], 'constraint_respect')
        self.assertIn('case_constraints_registered', [c['type'] for c in res['change_log']])
        hb = slr_case.question_breakdown({}, 'In healthy adults, does intermittent fasting affect working memory?')
        self.assertEqual((hb['framework'], hb['decomposition_status']), ('heuristic', 'structured'))
        self.assertEqual((hb['population'], hb['intervention'], hb['outcome']), ('healthy adults', 'intermittent fasting', 'working memory'))
        self.assertEqual(slr_case.question_breakdown({}, '')['decomposition_status'], 'missing_question')

    def test_cli_minimal_args_fulltext_dir_and_graceful_errors(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            case = {'case_id': 'cli-min-case', 'research_question': 'Does intermittent fasting affect working memory?',
                    'scope': {'inclusion_criteria': ['adults']},
                    'records': [
                        {'id': 'M1', 'title': 'Intermittent fasting working memory trial', 'year': 2021, 'type': 'rct', 'language': 'en',
                         'abstract': 'We tested intermittent fasting on working memory.', 'fulltext_path': 'ext-M1.txt'}]}
            write_json(root / 'case.json', case)
            ext = root / 'extra'
            ext.mkdir()
            (ext / 'ext-M1.txt').write_text('Results: Intermittent fasting improved working memory in healthy adults (p = 0.02). Limitations: small sample.', encoding='utf8')
            r = subprocess.run([sys.executable, '-B', str(SCRIPTS / 'slr.py'), 'run', 'case.json', 'result.json', '--fulltext-dir', str(ext)],
                               cwd=str(root), capture_output=True, text=True, encoding='utf8')
            self.assertEqual(r.returncode, 0, r.stderr)
            out_path = root / 'result.json'
            self.assertTrue(out_path.is_file())
            res = json.loads(out_path.read_text('utf8'))
            self.assertEqual((res['status'], res['verification']['ok']), ('ok', True))
            self.assertEqual(res['materials']['fulltext_loaded_ids'], ['M1'])
            self.assertIn('ext-M1.txt', res['materials']['files_discovered'])
            self.assertIn('fulltext#', res['evidence_matrix'][0]['fields']['key_finding']['locator'])
            v = subprocess.run([sys.executable, '-B', str(SCRIPTS / 'slr.py'), 'verify', 'result.json', 'case.json', '--fulltext-dir', str(ext)],
                               cwd=str(root), capture_output=True, text=True, encoding='utf8')
            self.assertEqual(v.returncode, 0, v.stderr)
            self.assertTrue(json.loads(v.stdout)['ok'])
            insp = subprocess.run([sys.executable, '-B', str(SCRIPTS / 'slr.py'), 'inspect', 'case.json', '--fulltext-dir', str(ext)],
                                  cwd=str(root), capture_output=True, text=True, encoding='utf8')
            self.assertEqual(insp.returncode, 0)
            summary = json.loads(insp.stdout)
            self.assertEqual(summary['material_files'], ['ext-M1.txt'])
            self.assertIn('question_breakdown', summary)
            self.assertFalse(summary['contract_declared'])
            rb = subprocess.run([sys.executable, '-B', str(SCRIPTS / 'slr.py'), 'run', str(root / 'missing.json'), 'bad-result.json'],
                                cwd=str(root), capture_output=True, text=True, encoding='utf8')
            self.assertEqual(rb.returncode, 2)
            failed_res = json.loads((root / 'bad-result.json').read_text('utf8'))
            self.assertEqual(failed_res['status'], 'failed')
            self.assertEqual(failed_res['verification']['failed'], ['case_parsed'])
            self.assertIn('question_breakdown', failed_res)
            self.assertIn('materials', failed_res)
            vb = subprocess.run([sys.executable, '-B', str(SCRIPTS / 'slr.py'), 'verify', 'bad-result.json', 'missing.json'],
                                cwd=str(root), capture_output=True, text=True, encoding='utf8')
            self.assertEqual(vb.returncode, 2)
            self.assertFalse(json.loads(vb.stdout)['ok'])
            import argparse
            import slr
            from unittest import mock
            ns = argparse.Namespace(case=None, output=None, case_opt=None, output_opt=None)
            with mock.patch.object(slr.os.path, 'isdir', side_effect=lambda p: p == '/app/output'), mock.patch.object(slr.os.path, 'isfile', side_effect=lambda p: p == '/input/case.json'):
                self.assertEqual(slr._run_paths(ns), ('/input/case.json', '/app/output/result.json'))
            ns2 = argparse.Namespace(case='case.json', output=None, case_opt=None, output_opt=None)
            with mock.patch.object(slr.os.path, 'isdir', return_value=False), mock.patch.object(slr.os.path, 'isfile', return_value=False):
                self.assertEqual(slr._run_paths(ns2), ('case.json', 'result.json'))
            ns3 = argparse.Namespace(case=None, output=None, case_opt=None, output_opt=None)
            with mock.patch.object(slr.os.path, 'isdir', return_value=False), mock.patch.object(slr.os.path, 'isfile', return_value=False):
                with self.assertRaises(slr.SlrError):
                    slr._run_paths(ns3)

    def test_two_distinct_fictional_cases_produce_divergent_outputs(self):
        raw_a = synth_case()
        raw_a['case_id'] = 'fict-a-fasting'
        raw_b = {
            'case_id': 'fict-b-air-cvd',
            'research_question': '在中国老年人群中，长期PM2.5暴露是否影响心血管事件发生率？',
            'protocol': {'population': '中国65岁以上老年人', 'intervention': '长期PM2.5暴露', 'comparison': '低暴露地区居民',
                         'outcome': '心血管事件发生率', 'context': '社区队列'},
            'scope': {'year_min': 2018, 'year_max': 2023, 'language': ['zh'], 'study_types': ['cohort'], 'fulltext_required': False,
                      'inclusion_criteria': [{'id': 'I1', 'clause': '队列研究，报告心血管事件结局'}],
                      'exclusion_criteria': [{'id': 'E1', 'clause': '非人群研究', 'rule': {'field': 'study_type', 'op': 'in', 'value': ['animal', 'cell']}}]},
            'constraints': ['仅使用已提供的中文队列记录', '不得外推到其他年龄组'],
            'records': [
                {'id': 'B1', 'title': 'PM2.5长期暴露与老年人高血压发病队列研究', 'abstract': '方法：社区队列纳入1200名老年人。结果：PM2.5暴露组心血管事件风险升高（RR=1.24）。局限：单中心。', 'year': 2020, 'study_type': 'cohort', 'language': 'zh', 'authors': ['张伟'], 'fulltext': '方法：社区队列。\n结果：长期PM2.5暴露与心血管事件风险升高相关（RR=1.24）。\n局限：单中心，随访较短。'},
                {'id': 'B2', 'title': '空气污染与心血管事件队列', 'abstract': '方法：多中心队列。结果：未发现PM2.5与心血管事件显著关联（RR=1.02）。局限：暴露测量误差。', 'year': 2022, 'study_type': 'cohort', 'language': 'zh', 'authors': ['李娜'], 'fulltext': '结果：未观察到PM2.5与心血管事件的显著关联（RR=1.02）。\n局限：暴露测量误差。'},
                {'id': 'B3', 'title': 'PM2.5小鼠心血管机制研究', 'abstract': '小鼠实验。结果：心血管损伤增加。', 'year': 2019, 'study_type': 'animal', 'language': 'zh'}]}
        res_a = slr_case.build_result(raw_a, 'case.json')
        res_b = slr_case.build_result(raw_b, 'case.json')
        for res in (res_a, res_b):
            self.assertEqual((res['status'], res['verification']['ok']), ('ok', True))
            self.assertEqual((res['verification']['checks_passed'], res['verification']['checks_total']), (15, 15))
        self.assertEqual((res_a['case_id'], res_b['case_id']), ('fict-a-fasting', 'fict-b-air-cvd'))
        self.assertEqual((res_a['language'], res_b['language']), ('en', 'zh'))
        self.assertNotEqual(res_a['research_question']['text'], res_b['research_question']['text'])
        self.assertTrue(set(res_a['prisma']['included_ids']).isdisjoint(set(res_b['prisma']['included_ids'])))
        self.assertEqual((res_b['prisma']['identified'], res_b['prisma']['included'], res_b['prisma']['included_ids']), (3, 2, ['B1', 'B2']))
        self.assertEqual(res_b['prisma']['excluded_reasons'], {'title_abstract': {'E1': 1}, 'fulltext': {}})
        self.assertEqual(res_a['question_breakdown']['framework'], 'heuristic')
        self.assertEqual(res_b['question_breakdown']['framework'], 'provided')
        self.assertEqual(res_b['question_breakdown']['population'], '中国65岁以上老年人')
        self.assertEqual(res_b['question_breakdown']['intervention'], '长期PM2.5暴露')
        self.assertEqual(res_b['question_breakdown']['outcome'], '心血管事件发生率')
        self.assertNotEqual(res_a['question_breakdown']['intervention'], res_b['question_breakdown']['intervention'])
        ga = {a['record_id']: a['grade'] for a in res_a['quality_appraisal']['assessments']}
        gb = {a['record_id']: a['grade'] for a in res_b['quality_appraisal']['assessments']}
        self.assertEqual(gb, {'B1': 'moderate', 'B2': 'moderate'})
        self.assertNotEqual(sorted(ga.values()), sorted(gb.values()))
        dir_a = {row['record_id']: (row['fields'].get('direction') or {}).get('value') for row in res_a['evidence_matrix'] if row['record_id'] in set(res_a['prisma']['included_ids'])}
        dir_b = {row['record_id']: (row['fields'].get('direction') or {}).get('value') for row in res_b['evidence_matrix'] if row['record_id'] in set(res_b['prisma']['included_ids'])}
        self.assertEqual(dir_b, {'B1': 'positive', 'B2': 'null'})
        self.assertNotEqual(dir_a, dir_b)
        self.assertEqual(sorted(c['type'] for c in res_b['conflicts']), ['mixed_including_null'])
        self.assertNotEqual(sorted(c['type'] for c in res_a['conflicts']), sorted(c['type'] for c in res_b['conflicts']))
        self.assertIn('conflicting_evidence', [g['type'] for g in res_b['research_gaps']])
        self.assertNotEqual([g['type'] for g in res_a['research_gaps']], [g['type'] for g in res_b['research_gaps']])
        self.assertNotEqual([c['statement'] for c in res_a['synthesis']['claims']], [c['statement'] for c in res_b['synthesis']['claims']])
        self.assertTrue(any('B1' in c['statement'] or 'B2' in c['statement'] for c in res_b['synthesis']['claims']))
        self.assertNotEqual([c['constraint'] for c in res_a['constraints']], [c['constraint'] for c in res_b['constraints']])
        self.assertEqual(len([c for c in res_a['constraints'] if c['type'] == 'case_supplied']), 0)
        sb = res_b['bounded_proposal']
        self.assertEqual(len(sb['supplied_constraints']), 2)
        self.assertEqual(sb['proposed_next_steps'][0]['kind'], 'constraint_respect')
        self.assertNotEqual(res_a['report'], res_b['report'])


class CompactBudgetTests(unittest.TestCase):
    def _big_case(self, n=32):
        recs = []
        para = ('Background: intermittent fasting may affect cognition. Methods: randomized trial in healthy adults. '
                'Results: working memory accuracy improved after time-restricted eating (p = 0.03). Limitations: small sample. ')
        for i in range(n):
            rid = 'B%02d' % (i + 1)
            abstract = ' '.join([para + 'Cohort %d.' % i] * 8) + (' Background filler sentence about diet and sleep quality.' * 60)
            ft = '\n'.join(para + 'Section %d of study %s.' % (j, rid) for j in range(1, 9))
            recs.append({'id': rid, 'title': 'Intermittent fasting and working memory study %d' % (i + 1),
                         'abstract': abstract, 'fulltext': ft, 'year': 2019 + i % 5, 'study_type': 'rct',
                         'language': 'en', 'authors': ['Author %d' % i]})
        return {'case_id': 'budget-stress-001', 'title': 'Budget stress case',
                'research_question': 'In healthy adults, does intermittent fasting affect working memory?',
                'scope': {'year_min': 2015, 'year_max': 2025, 'language': ['en'], 'study_types': ['rct'],
                          'inclusion_criteria': ['healthy adults'], 'exclusion_criteria': ['animal study'],
                          'topic_terms': ['intermittent fasting', 'working memory']},
                'records': recs}

    def test_demo_result_is_compact_and_sources_are_slimmed(self):
        res = slr_case.build_result(demo_case(), 'case.json')
        ob = res['output_budget']
        self.assertEqual(ob['budget_bytes'], slr_util.RESULT_BUDGET_BYTES)
        self.assertEqual(ob['budget_bytes'], 200 * 1024)
        self.assertFalse(ob['trimmed'])
        self.assertEqual(ob['stages_applied'], [])
        self.assertEqual(ob['compact_bytes'], slr_util.json_size(res))
        self.assertLessEqual(ob['compact_bytes'], ob['budget_bytes'])
        locs = [(s['record_id'], loc) for s in res['sources'] for loc in s['locators']]
        keys = [(rid, str(loc.get('locator')), loc.get('quote'), loc.get('field'), loc.get('stage'), loc.get('purpose'))
                for rid, loc in locs]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(len(keys), 81)
        self.assertGreaterEqual(sum(1 for _, loc in locs if loc.get('quote')), 59)
        self.assertEqual(sum(1 for _, loc in locs if str(loc.get('locator', '')).endswith(':provided')), 20)
        items, _ = slr_case.find_record_items(demo_case())
        recs, _, _ = slr_core.normalize_records(items, '.')
        v = slr_report.verify_result(res, recs)
        self.assertTrue(v['ok'], v['failed'])
        self.assertEqual(v['checks_passed'], 15)
        g = [c for c in v['checks'] if c['id'] == 'evidence_grounding'][0]
        self.assertEqual(g['detail'], 'verified_quotes=36, mismatches=0')

    def test_quote_cap_keeps_locator_grounded(self):
        text = 'The quick brown fox jumps over the lazy dog near the river bank.'
        d = {'locator': 'abstract[10:45]', 'quote': text[10:45]}
        self.assertEqual(slr_util._shrink_quote(d, 6), 1)
        self.assertEqual(d['quote'], text[10:16])
        self.assertEqual(d['locator'], 'abstract[10:16]')
        self.assertEqual(text[10:16], d['quote'])
        d2 = {'locator': 'override:agent', 'quote': 'a long override quote'}
        self.assertEqual(slr_util._shrink_quote(d2, 4), 1)
        self.assertEqual(d2['quote'], 'a lo')
        d3 = {'locator': 'abstract[5:9]', 'quote': 'tiny'}
        self.assertEqual(slr_util._shrink_quote(d3, 4), 0)

    def test_forced_budget_trim_keeps_verification_and_logs_change(self):
        res = slr_case.build_result(demo_case(), 'case.json')
        trimmed = copy.deepcopy(res)
        slr_util.enforce_result_budget(trimmed, max_bytes=1)
        ob = trimmed['output_budget']
        self.assertTrue(ob['trimmed'])
        self.assertEqual(ob['budget_bytes'], 1)
        for stage in ('report_capped_2500', 'appraisal_labels_dropped', 'screening_aux_dropped',
                      'matrix_quality_slimmed', 'empty_meta_fields_dropped'):
            self.assertIn(stage, ob['stages_applied'])
        self.assertIn('output_budget_trimmed', [c['type'] for c in trimmed['change_log']])
        self.assertTrue(trimmed['report'].endswith('structured sections remain complete]\n'))
        self.assertLess(ob['compact_bytes'], ob['initial_bytes'])
        items, _ = slr_case.find_record_items(demo_case())
        recs, _, _ = slr_core.normalize_records(items, '.')
        v = slr_report.verify_result(trimmed, recs)
        self.assertTrue(v['ok'], v['failed'])
        for d in trimmed['screening']['rounds']['title_abstract'] + trimmed['screening']['rounds']['fulltext']:
            if d['decision'] == 'include':
                self.assertTrue(d['evidence'] and d['matched_criteria'])

    def test_budget_trims_secondary_text_before_evidence(self):
        res = slr_case.build_result(demo_case(), 'case.json')
        initial = slr_util.json_size(res)
        trimmed = copy.deepcopy(res)
        slr_util.enforce_result_budget(trimmed, max_bytes=initial - 8000)
        ob = trimmed['output_budget']
        self.assertTrue(ob['trimmed'])
        self.assertLessEqual(ob['compact_bytes'], initial - 8000)
        evidence_stages = ('quotes_capped', 'sources_locators_capped', 'evidence_matrix_quotes_dropped')
        for st in ob['stages_applied']:
            self.assertFalse(st.startswith(evidence_stages), st)
        locs = [loc for s in trimmed['sources'] if isinstance(s, dict) for loc in (s.get('locators') or [])]
        self.assertEqual(len(locs), 81)
        self.assertEqual(sum(1 for loc in locs if loc.get('quote')), 59)
        self.assertEqual(sum(1 for loc in locs if str(loc.get('locator', '')).endswith(':provided')), 20)
        items, _ = slr_case.find_record_items(demo_case())
        recs, _, _ = slr_core.normalize_records(items, '.')
        v = slr_report.verify_result(trimmed, recs)
        self.assertTrue(v['ok'], v['failed'])
        self.assertEqual(v['checks_passed'], 15)

    def test_cli_big_case_stays_within_budget_and_stdout_stays_small(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            case_path = write_json(td / 'big.json', self._big_case(n=40))
            out1 = td / 'out1' / 'result.json'
            out2 = td / 'out2' / 'result.json'
            r1 = cli('run', case_path, out1)
            self.assertEqual(r1.returncode, 0, r1.stdout[-600:] + r1.stderr[-600:])
            self.assertLessEqual(len(r1.stdout.encode('utf8')), 2048)
            summary = json.loads(r1.stdout)
            self.assertEqual(summary['status'], 'ok')
            self.assertTrue(summary['output_budget']['trimmed'])
            raw = out1.read_bytes()
            self.assertLessEqual(len(raw), slr_util.RESULT_BUDGET_BYTES + 1)
            self.assertEqual(raw.count(b'\n'), 1)
            self.assertTrue(raw.startswith(b'{"case_id":"budget-stress-001"'))
            res = json.loads(raw.decode('utf8'))
            self.assertTrue(res['verification']['ok'])
            self.assertTrue(res['output_budget']['trimmed'])
            self.assertLessEqual(res['output_budget']['compact_bytes'], res['output_budget']['budget_bytes'])
            self.assertEqual(res['output_budget']['compact_bytes'], len(raw) - 1)
            r2 = cli('run', case_path, out2)
            self.assertEqual(r2.returncode, 0)
            self.assertEqual(out1.read_bytes(), out2.read_bytes())
            v = cli('verify', out1, case_path)
            self.assertEqual(v.returncode, 0, v.stdout[-600:] + v.stderr[-300:])
            self.assertLessEqual(len(v.stdout.encode('utf8')), 2048)
            self.assertTrue(json.loads(v.stdout)['ok'])
            insp = cli('inspect', case_path)
            self.assertEqual(insp.returncode, 0)
            self.assertLessEqual(len(insp.stdout.encode('utf8')), 2048)
            info = json.loads(insp.stdout)
            self.assertEqual((info['case_id'], info['records_found']), ('budget-stress-001', 40))


class FinalImprovementTests(unittest.TestCase):
    """Search strategy blocks, PICO/effect text extraction, bottom-line answer, protocol procedures and artifacts."""

    @classmethod
    def setUpClass(cls):
        cls.res = slr_case.build_result(demo_case(), 'case.json')

    def test_search_concepts_database_queries_and_validation(self):
        r = self.res
        qb = r['question_breakdown']
        self.assertEqual(qb['population'], 'healthy adults')
        self.assertEqual(qb['intervention'], 'intermittent fasting or time-restricted eating')
        self.assertEqual(qb['comparison'], 'usual eating patterns')
        self.assertEqual(qb['outcome'], 'working memory')
        s = r['search_strategy']
        self.assertEqual([c['element'] for c in s['concepts']], ['population', 'intervention', 'comparison', 'outcome'])
        for c in s['concepts']:
            self.assertTrue(c['boolean'])
            self.assertTrue(c['terms'])
            self.assertIn('synonyms', c)
            self.assertIn(c['controlled_terms']['status'], ('case_provided', 'not_provided'))
            self.assertTrue(c['intent'])
        dbs = {d['database']: d for d in s['database_queries']}
        for name in ('PubMed', 'Web of Science', 'Scopus', 'Embase'):
            self.assertIn(name, dbs)
            self.assertFalse(dbs[name]['executed'])
        self.assertIn('[Title/Abstract]', dbs['PubMed']['query'])
        self.assertIn('TS=(', dbs['Web of Science']['query'])
        self.assertIn('TITLE-ABS-KEY', dbs['Scopus']['query'])
        self.assertIn(':ti,ab,kw', dbs['Embase']['query'])
        self.assertIn('2024', dbs['PubMed']['query'])
        v = s['validation']
        self.assertEqual(v['included_recall'], 1.0)
        self.assertEqual(v['misses_included'], [])
        self.assertEqual(v['relaxed']['included_recall'], 1.0)
        self.assertEqual(s['search_date']['status'], 'not_executed_offline')
        self.assertIsNone(s['search_date']['value'])

    def test_pico_effect_and_setting_text_extraction(self):
        # demo case: provided PICO fields plus effect/setting/key_finding extracted with verbatim quotes
        rows = {m['record_id']: m for m in self.res['evidence_matrix']}
        r1 = rows['R001']['fields']
        for k in ('population', 'intervention', 'comparison', 'outcome', 'effect', 'setting'):
            self.assertIsInstance(r1.get(k), dict, k)
            self.assertTrue(r1[k].get('value'), k)
            self.assertTrue(r1[k].get('locator'), k)
        self.assertTrue(r1['population']['source'].startswith('provided:'))
        self.assertEqual(r1['population']['locator'], 'population:provided')
        self.assertTrue(r1['effect']['source'].startswith('text_extraction:'))
        self.assertIn('8%', r1['effect']['value'])
        self.assertIn('p = 0.02', r1['effect']['quote'])
        self.assertTrue(r1['effect']['locator'].startswith('abstract#'))
        self.assertTrue(r1['setting']['value'])
        # synth case: no provided PICO fields, so population/intervention/outcome come from text with quotes+locators
        sres = slr_case.build_result(synth_case(), 'case.json')
        srows = {m['record_id']: m for m in sres['evidence_matrix']}
        t1 = srows['T1']['fields']
        for k in ('population', 'intervention', 'outcome', 'effect'):
            self.assertIsInstance(t1.get(k), dict, k)
            self.assertTrue(t1[k]['source'].startswith('text_extraction:'), k)
            self.assertTrue(t1[k].get('value'), k)
            self.assertTrue(t1[k].get('quote'), k)
            self.assertTrue(t1[k].get('locator'), k)
        self.assertIn('healthy adults', t1['population']['value'])
        self.assertIn('intermittent fasting', t1['intervention']['value'])
        self.assertIn('p = 0.02', t1['effect']['quote'])
        self.assertTrue(sres['verification']['ok'], sres['verification']['failed'])
        g = [c for c in self.res['verification']['checks'] if c['id'] == 'evidence_grounding'][0]
        self.assertTrue(g['ok'])
        self.assertIn('mismatches=0', g['detail'])
        self.assertEqual(self.res['verification']['checks_passed'], 15)

    def test_synthesis_answer_and_summary(self):
        syn = self.res['synthesis']
        ans = syn['answer']
        self.assertEqual(ans['status'], 'conflicting_evidence')
        self.assertEqual(ans['certainty'], 'low')
        self.assertIsNone(ans['dominant_direction'])
        for rid in ('R001', 'R003', 'R004', 'R012'):
            self.assertIn(rid, ans['statement'])
        self.assertTrue(ans['caveats'])
        self.assertTrue(ans['what_cannot_be_concluded'])
        self.assertEqual(syn['summary']['answer_status'], 'conflicting_evidence')
        self.assertEqual(syn['summary']['certainty'], 'low')
        es = self.res['executive_summary']
        self.assertIn('17 records identified', es)
        self.assertIn('Bottom line:', es)
        self.assertIn('no pooled effect is claimed', es)

    def test_protocol_procedures_and_grade_rationale(self):
        pr = self.res['protocol']
        self.assertEqual(pr['version'], '1.0')
        self.assertGreaterEqual(len(pr['screening_procedure']), 3)
        ef = {f['field'] for f in pr['extraction_form']}
        for k in ('population', 'intervention', 'comparison', 'outcome', 'effect', 'setting', 'key_finding', 'limitations', 'direction', 'missing_fields'):
            self.assertIn(k, ef)
        self.assertEqual(len(pr['appraisal_plan']['dimensions']), 5)
        self.assertIn('weight', pr['appraisal_plan']['how_grade_affects_conclusions'])
        self.assertIn('answer_rule', pr['synthesis_plan'])
        self.assertGreaterEqual(len(pr['human_review_checkpoints']), 3)
        self.assertIn('database_queries_ref', pr['search_plan'])
        self.assertNotIn('database_queries', pr['search_plan'])
        for a in self.res['quality_appraisal']['assessments']:
            self.assertIn(a['grade'], a['grade_rationale'])
            self.assertIn('weight ' + str(a['weight']), a['grade_rationale'])
        self.assertIn('high=1.0', self.res['quality_appraisal']['summary']['how_grades_affect_conclusions'])

    def test_chinese_and_english_heuristic_breakdown(self):
        b = slr_case.question_breakdown({}, '在老年人中，间歇性禁食与常规饮食相比是否影响记忆力？')
        self.assertEqual((b['population'], b['intervention'], b['comparison'], b['outcome']), ('老年人', '间歇性禁食', '常规饮食', '记忆力'))
        b2 = slr_case.question_breakdown({}, '在2型糖尿病患者中，二甲双胍对血糖控制有何影响？')
        self.assertEqual((b2['population'], b2['intervention'], b2['outcome']), ('2型糖尿病患者', '二甲双胍', '血糖控制'))

    def test_cli_artifacts_written_and_not_discovered_as_material(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            case_path = write_json(td / 'case.json', demo_case())
            out = td / 'result.json'
            r1 = cli('run', case_path, out)
            self.assertEqual(r1.returncode, 0, r1.stdout[-500:] + r1.stderr[-500:])
            s1 = json.loads(r1.stdout)
            expected = ['report.md', 'protocol.md', 'search_strategy.md', 'screening_log.csv', 'evidence_matrix.csv', 'quality_appraisal.csv']
            self.assertEqual(s1['artifacts'], expected)
            for name in expected:
                p = td / name
                self.assertTrue(p.is_file(), name)
                self.assertGreater(p.stat().st_size, 100, name)
            self.assertTrue((td / 'report.md').read_text('utf8').startswith('# Systematic Literature Review Report'))
            proto_md = (td / 'protocol.md').read_text('utf8')
            self.assertIn('## 3.', proto_md)
            self.assertIn('PubMed', proto_md)
            self.assertIn('TITLE-ABS-KEY', (td / 'search_strategy.md').read_text('utf8'))
            self.assertTrue((td / 'screening_log.csv').read_text('utf8').startswith('stage,record_id,decision,reason_code,reason,matched_criteria,evidence_locators,reviewer'))
            self.assertIn('record_id,authors,year,title,publication_type,population', (td / 'evidence_matrix.csv').read_text('utf8'))
            self.assertIn('record_id,basis,provisional,question_clarity', (td / 'quality_appraisal.csv').read_text('utf8'))
            r2 = cli('run', case_path, out)
            self.assertEqual(r2.returncode, 0)
            insp = cli('inspect', case_path)
            self.assertEqual(insp.returncode, 0)
            info = json.loads(insp.stdout)
            for name in expected + ['result.json']:
                self.assertNotIn(name, info.get('material_files') or [])
