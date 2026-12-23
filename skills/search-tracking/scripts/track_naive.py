'''Naive contrast baseline and synthetic-truth evaluation for search-tracking.

The baseline is intentionally simple and wrong in realistic ways:
- matches records by exact raw DOI text (case, resolver prefix and punctuation
  variants count as different works);
- assigns records to windows by comparing the raw date string prefix;
- uses published/posted dates instead of the first-seen index date;
- never merges preprint/published pairs, never suppresses metadata-only changes
  or notices, never caps a digest and never retries a failed source.
It exists only to measure what the structured engine improves on.
'''

import hashlib
import json

from track_io import fold_text, norm_doi, split_arxiv, title_key

RAW_DATE_KEYS = ('published', 'published_date', 'publishedDate', 'publication_date',
                 'publicationDate', 'issued', 'date', 'posted', 'created', 'indexed',
                 'firstPublicationDate', 'first_indexed', 'updated')


def _raw_doi(raw):
    if not isinstance(raw, dict):
        return ''
    for k in ('DOI', 'doi'):
        v = raw.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return ''


def _raw_title(raw):
    if not isinstance(raw, dict):
        return ''
    v = raw.get('title')
    if isinstance(v, list) and v:
        v = v[0]
    if isinstance(v, str):
        return v.strip()
    for k in ('titleText', 'paperTitle'):
        if isinstance(raw.get(k), str):
            return raw[k].strip()
    return ''


def _raw_date(raw):
    if not isinstance(raw, dict):
        return ''
    for k in RAW_DATE_KEYS:
        v = raw.get(k)
        if isinstance(v, str) and len(v.strip()) >= 4:
            return v.strip()
    return ''


def _flatten(val, hint, out):
    if isinstance(val, list):
        for item in val:
            _flatten(item, hint, out)
    elif isinstance(val, dict):
        if isinstance(val.get('message'), dict) and not _raw_doi(val):
            _flatten(val['message'], hint, out)
        elif isinstance(val.get('resultList'), dict):
            _flatten(val['resultList'].get('result') or [], hint, out)
        else:
            out.append((hint, val))


def _window_of(raw, windows):
    day = _raw_date(raw)[:10]
    if len(day) != 10:
        return None
    for w in windows:
        start = (w.get('start') or '')[:10]
        end = (w.get('end') or '')[:10]
        if len(start) == 10 and len(end) == 10 and start <= day < end:
            return w
    return None


def naive_run(case, cfg_windows=None):
    windows = []
    for w in (cfg_windows or []):
        if isinstance(w, dict):
            windows.append({'window_id': str(w.get('window_id') or w.get('id') or ''),
                            'start': str(w.get('start') or ''), 'end': str(w.get('end') or '')})
    rounds = [r for r in (case.get('rounds') or []) if isinstance(r, dict)]
    if not rounds:
        rounds = [{'round_id': 'R0', 'window': {'window_id': 'W0'},
                   'records': case.get('records') or {}}]
    if not windows:
        for idx, r in enumerate(rounds):
            w = r.get('window') if isinstance(r.get('window'), dict) else {}
            windows.append({
                'window_id': str(w.get('window_id') or r.get('window_id') or r.get('round_id') or 'W%d' % (idx + 1)),
                'start': str(w.get('start') or r.get('start') or r.get('window_start') or ''),
                'end': str(w.get('end') or r.get('end') or r.get('window_end') or ''),
            })
    deliveries = []
    seen = set()
    dup_skipped = 0
    no_doi = 0
    no_date = 0
    for r in rounds:
        flat = []
        recs = r.get('records')
        if isinstance(recs, list):
            _flatten(recs, '', flat)
        elif isinstance(recs, dict):
            for key, val in recs.items():
                _flatten(val, str(key), flat)
        for hint, raw in flat:
            win = _window_of(raw, windows)
            if win is None:
                no_date += 1
                continue
            doi = _raw_doi(raw)
            if doi and doi in seen:
                dup_skipped += 1
                continue
            title = _raw_title(raw)
            if doi:
                seen.add(doi)
            else:
                no_doi += 1
            deliveries.append({
                'window_id': win.get('window_id') or '',
                'window_start': (win.get('start') or '')[:10],
                'doi': doi,
                'doi_raw': doi,
                'arxiv': '',
                'ref': '',
                'title': title,
                'change_kinds': ['new_work'],
                'source': hint,
            })
    counts = {'deliveries': len(deliveries), 'duplicate_doi_skipped': dup_skipped,
              'no_doi_records': no_doi, 'no_usable_raw_date': no_date}
    limitations = [
        'exact raw DOI only: case, resolver prefix and punctuation variants count as new works',
        'raw date prefix only: date-parts objects, text dates and timezone offsets are ignored',
        'uses published/posted date instead of first-seen index date, so late-indexed and recovered records move or vanish',
        'no merge of arXiv/publisher/preprint-published records and no notice handling',
        'no suppression policy except exact raw DOI duplicates, no digest cap and no retry of failed sources',
    ]
    return {'method': 'naive', 'deliveries': deliveries, 'counts': counts, 'limitations': limitations}


def truth_lookup(truth):
    idx = {}
    works = (truth or {}).get('works') or {}
    for key, entry in works.items():
        entry = entry or {}
        aliases = list(entry.get('match') or [])
        if entry.get('doi'):
            aliases.append('doi:' + norm_doi(entry['doi']))
        for match in aliases or [key]:
            text = str(match)
            for alias in (fold_text(text), text.strip().lower()):
                if not alias:
                    continue
                bucket = idx.setdefault(alias, [])
                if key not in bucket:
                    bucket.append(key)
    return idx


def _add(out, bucket):
    for k in bucket or []:
        if k not in out:
            out.append(k)


def resolve_candidates(item, idx):
    out = []
    doi = norm_doi(item.get('doi') or item.get('doi_raw') or '')
    if doi:
        for alias in (doi, 'doi:' + doi):
            _add(out, idx.get(alias))
    arx = split_arxiv(item.get('arxiv') or item.get('arxiv_raw') or '')[0]
    if arx:
        for alias in (fold_text(arx), fold_text('arxiv:' + arx)):
            _add(out, idx.get(alias))
    title = item.get('title') or ''
    if title:
        _add(out, idx.get(title_key(title)))
    return out


def score_deliveries(deliveries, truth, method_name):
    idx = truth_lookup(truth)
    works = (truth or {}).get('works') or {}
    positives = sorted([k for k, v in works.items() if (v or {}).get('notify', True)])
    start_to_id = {}
    for wid, span in ((truth or {}).get('windows') or {}).items():
        if isinstance(span, list) and span:
            start_to_id[str(span[0])[:10]] = wid
    tp = []
    dup = []
    wrong_window = []
    unexpected = []
    kind_ok = 0
    seen_keys = set()
    for item in deliveries or []:
        if not isinstance(item, dict):
            continue
        window = str(item.get('window_id') or '')
        if not window:
            window = start_to_id.get(str(item.get('window_start') or '')[:10], str(item.get('window_start') or ''))
        cands = resolve_candidates(item, idx)
        if not cands:
            unexpected.append({'ref': item.get('ref') or '', 'title': (item.get('title') or '')[:80], 'why': 'unmapped_or_not_an_expected_work'})
            continue
        unseen = [k for k in cands if k not in seen_keys]
        if not unseen:
            dup.append({'ref': item.get('ref') or '', 'work': cands[0]})
            continue
        in_window = [k for k in unseen if not works[k].get('expected_window') or not window or works[k].get('expected_window') == window]
        if not in_window:
            seen_keys.add(unseen[0])
            wrong_window.append({'ref': item.get('ref') or '', 'work': unseen[0], 'expected_window': works[unseen[0]].get('expected_window'), 'got_window': window})
            continue
        got_kinds = set(item.get('change_kinds') or [])
        chosen = in_window[0]
        for k in in_window:
            exp = set(works[k].get('expected_kinds') or [])
            if not exp or exp <= got_kinds:
                chosen = k
                break
        seen_keys.add(chosen)
        entry = works[chosen]
        if not entry.get('notify', True):
            unexpected.append({'ref': item.get('ref') or '', 'work': chosen, 'why': 'should_have_been_suppressed'})
            continue
        tp.append(chosen)
        exp_kinds = set(entry.get('expected_kinds') or [])
        if not exp_kinds or exp_kinds <= got_kinds:
            kind_ok += 1
    missed = sorted(set(positives) - set(tp))
    n_del = len(deliveries or [])
    n_exp = len(positives)
    precision = (len(tp) / n_del) if n_del else 0.0
    recall = (len(tp) / n_exp) if n_exp else 1.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    kind_accuracy = (kind_ok / len(tp)) if tp else 0.0
    return {
        'method': method_name,
        'deliveries': n_del,
        'expected': n_exp,
        'tp': len(tp),
        'precision': round(precision, 4),
        'recall': round(recall, 4),
        'f1': round(f1, 4),
        'kind_accuracy': round(kind_accuracy, 4),
        'duplicate_deliveries': len(dup),
        'wrong_window': len(wrong_window),
        'unexpected': len(unexpected),
        'missed_expected': missed,
        'tp_keys': tp,
        'details': {'duplicates': dup[:20], 'wrong_window': wrong_window[:20], 'unexpected': unexpected[:20]},
    }


def evaluate(result, truth, naive=None):
    truth = truth or {}
    methods = [score_deliveries(result.get('reminders') or [], truth, 'search-tracking')]
    if naive is not None:
        deliveries = naive.get('deliveries') if isinstance(naive, dict) else naive
        methods.append(score_deliveries(deliveries or [], truth, 'naive'))
    expected = truth.get('records') or {}
    actual = {}
    for row in result.get('ledger') or []:
        actual[str(row.get('ref'))] = row.get('disposition')
    matched = 0
    mismatches = []
    for ref in sorted(expected):
        got = actual.get(ref)
        if got == expected[ref]:
            matched += 1
        else:
            mismatches.append({'ref': ref, 'expected': expected[ref], 'got': got})
    total = len(expected)
    return {
        'note': truth.get('note', ''),
        'methods': methods,
        'record_dispositions': {
            'matched': matched,
            'total': total,
            'accuracy': round(matched / total, 4) if total else 0.0,
            'mismatches': mismatches[:20],
        },
    }
