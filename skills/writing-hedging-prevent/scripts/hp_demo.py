'''Demo runner for writing-hedging-prevent using the bundled fictional assets.'''
from pathlib import Path
import hp_io as IO
import hp_analyze as A
import hp_plan as P
import hp_build as B

ASSETS = Path(__file__).resolve().parents[1] / 'assets'


def run_demo(out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    case_path = ASSETS / 'synthetic_case.json'
    naive_path = ASSETS / 'naive_draft.md'
    curated_path = ASSETS / 'curated_draft.md'
    for p in (case_path, naive_path, curated_path):
        if not p.is_file():
            raise ValueError('missing demo asset: %s' % p.name)
    loaded = IO.load_case(case_path)
    ledger = A.build_ledger(loaded)
    plan = P.default_plan(ledger, loaded)
    naive_text = IO.read_text(naive_path)
    curated_text = IO.read_text(curated_path)
    output_dir = out / 'output'
    work_dir = out / 'work'
    work_dir.mkdir(parents=True, exist_ok=True)
    IO.dump_json(work_dir / 'ledger.json', ledger)
    IO.dump_json(work_dir / 'plan.json', plan)
    res = B.build_all(case_path, ledger, plan, curated_text, output_dir, report_dir=work_dir)
    ver = B.verify_build(case_path, ledger, plan, curated_text, output_dir)
    ev = B.evaluate_texts(case_path, naive_text, curated_text)
    naive_rep = A.lint_draft(naive_text, ledger, plan, loaded)
    naive_rep['findings'] = list(naive_rep['findings']) + B._plan_extra_issues(plan, ledger)
    A.finalize_report(naive_rep)
    IO.dump_json(work_dir / 'naive_lint_report.json', naive_rep)
    m = res['report']['metrics']
    summary = {
        'note': 'fictional synthetic sample for self-test only; not an official case and not an official score',
        'case_id': loaded['case_id'],
        'ledger_counts': ledger['counts'],
        'record_limits': [it['id'] for it in ledger['record_limits']],
        'design': {'causal_allowed': ledger['design']['causal_allowed'],
                   'observational': ledger['design']['observational'],
                   'experimental': ledger['design']['experimental']},
        'licensed_topics': ledger['licensed_topics'],
        'required': ev['required'],
        'word_range': plan['word_range'],
        'pipeline': {
            'status': res['report']['status'],
            'counts': res['report']['counts'],
            'word_count': res['report']['word_count'],
            'words_ok': res['report']['words_ok'],
            'coverage': res['report']['coverage'],
            'metrics': {k: m[k] for k in ('hedge_occurrences', 'licensed_hedges', 'unlicensed_hedges',
                                          'boilerplate_hedges', 'epistemic_hedges', 'unverified_defect_promotions',
                                          'unlicensed_defects', 'causal_overclaims', 'fabricated_numbers',
                                          'redundant_sentences', 'sentences', 'tagged_sentences', 'untagged_sentences')},
            'findings_by_code': B.count_codes(res['report']['findings']),
        },
        'comparison': ev['rows'],
        'verify': ver,
        'outputs': ['output/result.json', 'output/discussion.md', 'work/lint_report.json',
                    'work/ledger.json', 'work/plan.json', 'work/naive_lint_report.json', 'work/demo_summary.json'],
    }
    IO.dump_json(work_dir / 'demo_summary.json', summary)
    return summary
