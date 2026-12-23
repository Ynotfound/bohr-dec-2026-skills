#!/usr/bin/env python3
"""slides-edit: deterministic offline editing of .pptx decks from a source paper.

Stdlib only. Missing facts are reported as uncertainty instead of fabricated.
Subcommands: inspect, check-plan, run, verify, rollback, build-sample-decks, demo, version.
"""
import argparse
import json
import os
import shutil
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import se_plan as PL
import se_pptx as S
import se_check as C

TOOL_VERSION = '1.0.0'
SCHEMA = 'slides-edit/1'

CONTRACT_ALIASES = {
    'outline': 'slide_outline', 'slides': 'slide_outline', 'slide_outline': 'slide_outline',
    'evidence': 'evidence_map', 'evidence_map': 'evidence_map',
    'plan': 'edit_plan', 'edit_plan': 'edit_plan',
    'versions': 'revision', 'revision': 'revision',
    'diff': 'changes', 'changes': 'changes',
    'render': 'render_record', 'render_record': 'render_record',
    'deliverables': 'deliverables',
    'uncertainty': 'uncertainty', 'uncertainties': 'uncertainty',
    'limitations': 'limitations', 'limits': 'limitations',
    'verification': 'verification',
    'status': 'status', 'case_id': 'case_id',
}


def _ensure_dir(path):
    if path and not os.path.isdir(path):
        os.makedirs(path, exist_ok=True)


def _jwrite(path, obj):
    _ensure_dir(os.path.dirname(path))
    with open(path, 'w', encoding='utf8') as fh:
        fh.write(json.dumps(obj, ensure_ascii=False, indent=2) + '\n')
    return path


def _jread(path):
    with open(path, 'r', encoding='utf8') as fh:
        return json.load(fh)


def _apply_contract(result, contract, uncertainty):
    req = contract.get('required_fields') if isinstance(contract, dict) else None
    mapped = {}
    for f in (req or []):
        if f in result:
            mapped[f] = f
        elif f in CONTRACT_ALIASES and CONTRACT_ALIASES[f] in result:
            result[f] = result[CONTRACT_ALIASES[f]]
            mapped[f] = CONTRACT_ALIASES[f]
        else:
            result[f] = None
            mapped[f] = None
            uncertainty.append({'kind': 'contract_field_unmapped', 'field': f,
                                'message': 'output_contract requires %r but no producer is defined; left null rather than invented.' % f})
    return mapped


def _delete_part(deck, part):
    root = S.ET.fromstring(deck.parts['ppt/presentation.xml'])
    lst = root.find(S.P_('sldIdLst'))
    if lst is None:
        return False
    rels = S.read_rels(deck, 'ppt/presentation.xml')
    removed = False
    for el in list(lst.findall(S.P_('sldId'))):
        rid = el.get(S.R_('id'))
        rel = rels.get(rid)
        tgt = S.resolve_target('ppt/presentation.xml', rel) if rel else None
        if tgt == part:
            rels.pop(rid, None)
            lst.remove(el)
            removed = True
    if not removed:
        return False
    S.write_rels(deck, 'ppt/presentation.xml', rels)
    deck.put('ppt/presentation.xml', S._xml_out(root, orig=deck.parts['ppt/presentation.xml']))
    _nrid, _nrel, ntgt = S.find_rel(deck, part, '/notesSlide')
    if ntgt:
        deck.drop(ntgt)
        deck.drop(S.rels_path(ntgt))
        S.ct_remove_override(deck, ntgt)
    deck.drop(S.rels_path(part))
    deck.drop(part)
    S.ct_remove_override(deck, part)
    return True


def _reorder_slides(deck, desired):
    root = S.ET.fromstring(deck.parts['ppt/presentation.xml'])
    lst = root.find(S.P_('sldIdLst'))
    if lst is None:
        return
    rels = S.read_rels(deck, 'ppt/presentation.xml')
    by_part = {}
    for el in list(lst.findall(S.P_('sldId'))):
        tgt = S.resolve_target('ppt/presentation.xml', rels.get(el.get(S.R_('id'))))
        by_part[tgt] = el
        lst.remove(el)
    used = set()
    for p in desired:
        el = by_part.get(p)
        if el is not None and p not in used:
            lst.append(el)
            used.add(p)
    for p, el in by_part.items():
        if p not in used:
            lst.append(el)
    deck.put('ppt/presentation.xml', S._xml_out(root, orig=deck.parts['ppt/presentation.xml']))


def _all_layouts(deck):
    parts = sorted(p for p in deck.parts if p.startswith('ppt/slideLayouts/') and p.endswith('.xml'))
    return [S.parse_layout(deck, lp) for lp in parts]


def _choose_layout(deck, layout_name=None, fallback_part=None):
    layouts = _all_layouts(deck)
    if layout_name:
        key = PL.norm_ws(layout_name).lower()
        for l in layouts:
            if PL.norm_ws(l['name']).lower() == key:
                return l['part'], True
    if fallback_part and fallback_part in deck.parts:
        return fallback_part, not bool(layout_name)
    pool = [l for l in layouts if any(p.get('ph') in S.BODY_TYPES for p in l['placeholders'])] or layouts
    if not pool:
        return None, False
    pool.sort(key=lambda l: (-(any(p.get('ph') in S.TITLE_TYPES for p in l['placeholders'])),
                             -(l.get('has_sldnum') or False), l['part']))
    return pool[0]['part'], False


def _apply_text(deck, part, title, bullets, notes, force=True):
    meta = {'title': None, 'body': None, 'notes': None, 'changed': False, 'issues': []}
    sl, _rels, _root = S.parse_slide(deck, part)
    cur_title, cur_bullets = S.slide_content(sl)
    cur_notes, _np = S.slide_notes(deck, part)
    want_title = PL.norm_ws(title or '')
    want_bullets = [PL.norm_ws(b) for b in (bullets or [])]
    want_notes = PL.norm_ws(notes or '')
    if force or (want_title and want_title != PL.norm_ws(cur_title)):
        new_bytes, m = S.set_slot_text(deck.parts[part], S.TITLE_TYPES, [want_title])
        meta['title'] = m
        if m.get('slot_found'):
            deck.put(part, new_bytes)
            meta['changed'] = meta['changed'] or bool(m.get('changed'))
        elif want_title:
            meta['issues'].append({'kind': 'title_slot_missing'})
    if force or want_bullets != [PL.norm_ws(x) for x in cur_bullets]:
        new_bytes, m = S.set_slot_text(deck.parts[part], S.BODY_TYPES, want_bullets or [''])
        meta['body'] = m
        if m.get('slot_found'):
            deck.put(part, new_bytes)
            meta['changed'] = meta['changed'] or bool(m.get('changed'))
        elif want_bullets:
            meta['issues'].append({'kind': 'body_slot_missing'})
    if force or want_notes != PL.norm_ws(cur_notes):
        nm = S.set_notes(deck, part, notes or '')
        meta['notes'] = nm
        meta['changed'] = meta['changed'] or bool(nm.get('changed'))
    return meta


def _build_deck(case, plan, out_dir):
    """Apply template adaptation and plan; return intermediate build results."""
    constraints = dict(case['constraints'])
    source = case.get('source_meta') or PL.read_source(case['source'])
    uncertainty = []
    with open(case['starting_deck'], 'rb') as fh:
        start_bytes = fh.read()
    baseline_deck = S.Deck.from_bytes(start_bytes)
    base_slides = S.summary(baseline_deck)['slides']
    template_deck = S.Deck.from_file(case['template_pptx']) if case.get('template_pptx') else None
    versions = []
    v1_rel = 'versions/v001/deck.pptx'
    v1_path = os.path.join(out_dir, v1_rel)
    _ensure_dir(os.path.dirname(v1_path))
    with open(v1_path, 'wb') as fh:
        fh.write(start_bytes)
    versions.append({'id': 'v001', 'kind': 'baseline', 'path': v1_rel, 'sha256': S.sha(start_bytes),
                     'label': 'Starting deck exactly as provided'})
    deck = baseline_deck.copy()
    adapt_report = None
    if template_deck is not None:
        deck, adapt_report = S.adapt_to_template(deck, template_deck)
        v2_rel = 'versions/v002/deck.pptx'
        v2_path = os.path.join(out_dir, v2_rel)
        _ensure_dir(os.path.dirname(v2_path))
        adapted_bytes = deck.to_bytes()
        with open(v2_path, 'wb') as fh:
            fh.write(adapted_bytes)
        versions.append({'id': 'v002', 'kind': 'template_adapted', 'path': v2_rel,
                         'sha256': S.sha(adapted_bytes),
                         'label': 'Template theme/master/layout applied before plan edits'})
    base_parts = [e['part'] for e in S.pres_entries(deck)]
    n_base = len(base_parts)
    slides_in = [it for it in (plan.get('slides') or []) if isinstance(it, dict)]
    final_entries = [it for it in slides_in if it.get('action') != 'delete']
    delete_sources = set()
    for it in slides_in:
        if it.get('action') == 'delete':
            src = PL._ref_slide(it)
            if isinstance(src, int):
                delete_sources.add(src)
    referenced = set()
    out_parts = []
    part_entries = []
    plan_map = []
    evidence_items = []
    entry_by_slide = {}
    for entry in final_entries:
        action = entry.get('action')
        src = PL._ref_slide(entry)
        notes_text = PL.norm_ws(entry.get('notes') or '')
        fo = len(out_parts) + 1
        if action in ('keep', 'edit') and isinstance(src, int) and 1 <= src <= n_base:
            part = base_parts[src - 1]
            referenced.add(src)
            if action == 'edit':
                meta = _apply_text(deck, part, entry.get('title'), entry.get('bullets'), notes_text, force=True)
            else:
                sl, _r, _x = S.parse_slide(deck, part)
                cur_t, cur_b = S.slide_content(sl)
                cur_n, _np = S.slide_notes(deck, part)
                eff_title = entry.get('title')
                if eff_title is None or not PL.norm_ws(eff_title):
                    eff_title = cur_t
                eff_bullets = entry.get('bullets')
                if eff_bullets is None:
                    eff_bullets = cur_b
                eff_notes = entry.get('notes')
                if eff_notes is None:
                    eff_notes = cur_n
                eff_notes = PL.norm_ws(eff_notes)
                same_t = PL.norm_ws(eff_title or '') == PL.norm_ws(cur_t)
                same_b = [PL.norm_ws(b) for b in (eff_bullets or [])] == [PL.norm_ws(b) for b in cur_b]
                same_n = eff_notes == PL.norm_ws(cur_n)
                if same_t and same_b and same_n:
                    meta = {'issues': []}
                else:
                    meta = _apply_text(deck, part, eff_title, eff_bullets, eff_notes, force=True)
            for iss in meta.get('issues', []):
                uncertainty.append({'kind': iss['kind'], 'slide': fo,
                                    'message': 'slide %d: %s; that text was not written' % (fo, iss['kind'])})
            out_parts.append(part)
            part_entries.append(entry)
        elif action == 'insert':
            fb = out_parts[-1] if out_parts else (base_parts[0] if base_parts else None)
            lpart, matched = _choose_layout(deck, entry.get('layout'), fallback_part=fb)
            if not lpart:
                uncertainty.append({'kind': 'no_layout_available', 'slide': fo,
                                    'message': 'insert slide %d skipped: deck has no slide layouts' % fo})
                continue
            if entry.get('layout') and not matched:
                uncertainty.append({'kind': 'template_layout_fallback', 'slide': fo,
                                    'message': 'layout %r not found; slide %d uses %s' % (entry.get('layout'), fo, lpart)})
            foot = (S.parse_layout(deck, lpart).get('static') or {}).get('ftr', '')
            npart = S.add_slide(deck, lpart, PL.norm_ws(entry.get('title') or ''),
                                [PL.norm_ws(b) for b in (entry.get('bullets') or [])], foot_text=foot)
            if notes_text:
                S.set_notes(deck, npart, notes_text)
            out_parts.append(npart)
            part_entries.append(entry)
            part = npart
        else:
            uncertainty.append({'kind': 'plan_entry_skipped', 'slide': fo,
                                'message': 'plan entry with action %r could not be applied and was skipped' % (action,)})
            continue
        plan_map.append({'final_slide': fo, 'action': action,
                         'source_slide': src if action in ('keep', 'edit') else None,
                         'reason': PL.norm_ws(entry.get('reason') or '')})
        entry_by_slide[fo] = entry
        for e in entry.get('evidence') or []:
            if not isinstance(e, dict):
                continue
            item = {'slide': fo, 'quote': PL.norm_quote(e.get('quote') or ''), 'supports': e.get('supports') or ''}
            for k in ('figure', 'table', 'figure_or_table', 'section'):
                if e.get(k):
                    item[k] = e.get(k)
            evidence_items.append(item)
    for src in range(1, n_base + 1):
        if src not in referenced:
            _delete_part(deck, base_parts[src - 1])
            if src in delete_sources:
                ent = next((x for x in slides_in if x.get('action') == 'delete' and PL._ref_slide(x) == src), {})
                reason = PL.norm_ws(ent.get('reason') or '') or 'deleted by plan'
            else:
                reason = 'baseline slide not referenced by the plan; removed to match the plan'
            plan_map.append({'final_slide': None, 'action': 'delete', 'source_slide': src, 'reason': reason})
    _reorder_slides(deck, out_parts)
    foot_report = []
    for idx, part in enumerate(out_parts, 1):
        lp = S.layout_of_slide(deck, part)
        lay = S.parse_layout(deck, lp)
        static_ftr = (lay.get('static') or {}).get('ftr', '')
        sl, _r, _x = S.parse_slide(deck, part)
        cur_footer = ''
        for sh in sl['placeholders']:
            if sh['ph'] == 'ftr':
                txt = ' '.join(p for p in sh['paras'] if p.strip())
                if txt:
                    cur_footer = txt
                    break
        rep = S.sync_footer(deck, part, static_ftr or cur_footer, bool(lay.get('has_sldnum') or sl['has_sldnum']))
        foot_report.append({'slide': idx, 'footer': rep.get('footer'), 'sldnum': rep.get('sldnum'),
                            'changed': bool(rep.get('changed'))})
    density_fixes = []
    if plan.get('mode') == 'auto':
        for _pass in range(8):
            dens = C.slide_density(deck)
            over = [d for d in dens if d['overflow']]
            if not over:
                break
            changed = False
            for d in over:
                idx = d['slide']
                if idx < 1 or idx > len(out_parts):
                    continue
                part = out_parts[idx - 1]
                entry = part_entries[idx - 1]
                sl, _r, _x = S.parse_slide(deck, part)
                cur_t, cur_b = S.slide_content(sl)
                cur_b = [PL.norm_ws(b) for b in cur_b if PL.norm_ws(b)]
                over_slots = [c['slot'] for c in d['checks'] if c['overflow']]
                note_bits = []
                if 'body' in over_slots and cur_b:
                    if len(cur_b) > 1:
                        cur_b = cur_b[:-1]
                        note_bits.append('dropped last bullet -> %d bullets' % len(cur_b))
                    else:
                        lim = max(30, int(len(cur_b[0]) * 0.7))
                        nb = PL.compress_text(cur_b[0], lim)
                        if len(nb) < len(cur_b[0]):
                            cur_b = [nb]
                            note_bits.append('shortened bullet to %d chars' % len(nb))
                    if note_bits:
                        nb_bytes, _nm = S.set_slot_text(deck.parts[part], S.BODY_TYPES, cur_b)
                        deck.put(part, nb_bytes)
                if 'title' in over_slots and cur_t:
                    lim = max(20, int(len(cur_t) * 0.7))
                    nt = PL.compress_text(cur_t, lim)
                    if len(nt) < len(cur_t):
                        nt_bytes, _nm = S.set_slot_text(deck.parts[part], S.TITLE_TYPES, [nt])
                        deck.put(part, nt_bytes)
                        note_bits.append('shortened title to %d chars' % len(nt))
                        cur_t = nt
                if note_bits:
                    changed = True
                    if entry.get('action') == 'keep':
                        entry['action'] = 'edit'
                        for pm in plan_map:
                            if pm.get('final_slide') == idx:
                                pm['action'] = 'edit'
                    entry['title'] = cur_t
                    entry['bullets'] = cur_b
                    if 'Density-trimmed' not in (entry.get('reason') or ''):
                        entry['reason'] = (PL.norm_ws(entry.get('reason') or '') + ' Density-trimmed to fit placeholder geometry.').strip()
                    fx = next((x for x in density_fixes if x['slide'] == idx), None)
                    if fx is None:
                        density_fixes.append({'slide': idx, 'slot': '+'.join(over_slots),
                                              'note': '; '.join(note_bits), 'title': cur_t, 'bullets': cur_b})
                    else:
                        fx['slot'] = '+'.join(sorted(set(fx['slot'].split('+') + over_slots)))
                        fx['note'] = (fx['note'] + '; ' + '; '.join(note_bits))
                        fx['title'] = cur_t
                        fx['bullets'] = cur_b
            if not changed:
                break
    final_bytes = deck.to_bytes()
    final_deck = S.Deck.from_bytes(final_bytes)
    vid = 'v%03d' % (len(versions) + 1)
    vrel = 'versions/%s/deck.pptx' % vid
    vpath = os.path.join(out_dir, vrel)
    _ensure_dir(os.path.dirname(vpath))
    with open(vpath, 'wb') as fh:
        fh.write(final_bytes)
    versions.append({'id': vid, 'kind': 'final', 'path': vrel, 'sha256': S.sha(final_bytes),
                     'label': 'Final deck after template adaptation and plan execution'})
    diff = S.diff_decks(baseline_deck, final_deck, plan_map)
    return {'constraints': constraints, 'source': source, 'baseline_deck': baseline_deck,
            'base_slides': base_slides, 'template_deck': template_deck, 'adapt_report': adapt_report,
            'versions': versions, 'current': vid, 'final_bytes': final_bytes,
            'final_deck': final_deck, 'final_sha': S.sha(final_bytes), 'plan_map': plan_map,
            'entry_by_slide': entry_by_slide, 'evidence_items': evidence_items, 'diff': diff,
            'uncertainty': uncertainty, 'foot_report': foot_report, 'out_parts': out_parts,
            'density_fixes': density_fixes}


def _finalize_outputs(case, plan, built, out_dir, plan_source, plan_validation):
    constraints = built['constraints']
    source = built['source']
    source_flat = source['flat']
    case_id = case.get('case_id') or 'case'
    contract = case.get('output_contract') or {}
    template_deck = built['template_deck']
    final_deck = built['final_deck']
    baseline_deck = built['baseline_deck']
    uncertainty = built['uncertainty']

    with open(os.path.join(out_dir, 'deck.pptx'), 'wb') as fh:
        fh.write(built['final_bytes'])
    if case.get('template_pptx'):
        shutil.copyfile(case['template_pptx'], os.path.join(out_dir, 'template_input.pptx'))
    with open(os.path.join(out_dir, 'source_normalized.txt'), 'w', encoding='utf8') as fh:
        fh.write(source_flat + '\n')
    _jwrite(os.path.join(out_dir, 'edit_plan.json'), plan)
    _jwrite(os.path.join(out_dir, 'diff.json'), built['diff'])

    f_slides = S.summary(final_deck)['slides']
    ev_by_slide = {}
    for it in built['evidence_items']:
        ev_by_slide.setdefault(it['slide'], []).append(it)
    pm_by_final = {p['final_slide']: p for p in built['plan_map'] if p.get('final_slide')}
    outline_slides = []
    for i, rec in enumerate(f_slides, 1):
        pm = pm_by_final.get(i, {})
        ent = built['entry_by_slide'].get(i, {})
        outline_slides.append({'slide': i, 'title': rec['title'], 'bullets': rec['body'],
                               'notes': rec['notes'], 'layout': rec['layout_name'],
                               'action': pm.get('action') or 'keep',
                               'source_slide': pm.get('source_slide'),
                               'claim': PL.norm_ws(ent.get('claim') or ''),
                               'evidence_count': len(ev_by_slide.get(i, [])),
                               'reason': pm.get('reason') or ''})
    outline = {'schema': 'slides-edit.outline/1', 'case_id': case_id,
               'source_sha256': source.get('sha256'), 'constraints': constraints,
               'template_applied': bool(template_deck is not None), 'slides': outline_slides}
    _jwrite(os.path.join(out_dir, 'outline.json'), outline)
    evidence_map = {'schema': 'slides-edit.evidence_map/1', 'case_id': case_id,
                    'source': 'source_normalized.txt', 'source_sha256': source.get('sha256'),
                    'items': built['evidence_items']}
    _jwrite(os.path.join(out_dir, 'evidence_map.json'), evidence_map)
    versions_doc = {'schema': 'slides-edit.versions/1', 'case_id': case_id,
                    'baseline': {'id': 'v001', 'path': built['versions'][0]['path'],
                                 'sha256': built['versions'][0]['sha256']},
                    'current': built['current'], 'versions': built['versions']}
    _jwrite(os.path.join(out_dir, 'versions.json'), versions_doc)

    density = C.slide_density(final_deck)
    render_rec = C.render_deck(final_deck, os.path.join(out_dir, 'deck.pptx'), out_dir, constraints, density)
    _jwrite(os.path.join(out_dir, 'render_record.json'), render_rec)
    naive = C.naive_compare(final_deck, baseline_deck, source_flat, constraints,
                            evidence_count=len(built['evidence_items']),
                            template_applied=bool(template_deck is not None))
    _jwrite(os.path.join(out_dir, 'naive_compare.json'), naive)

    diff = built['diff']
    changes = []
    for p in diff['pages']:
        if p['action'] in ('deleted', 'delete'):
            continue
        interesting = (p['action'] in ('inserted', 'insert', 'edit', 'edited') or p['text_changed']
                       or p['restyled_only'] or p['footer_baseline'] != p['footer_final']
                       or p['layout_changed'])
        if interesting:
            changes.append({'slide': p['slide'], 'action': p['action'],
                            'title': p['final_title'] if p['final_present'] else p['baseline_title'],
                            'text_changed': p['text_changed'], 'restyled_only': p['restyled_only'],
                            'footer_changed': p['footer_baseline'] != p['footer_final'],
                            'layout_changed': p['layout_changed'], 'reason': p['reason']})
    for pm in built['plan_map']:
        if pm['action'] == 'delete':
            changes.append({'slide': None, 'source_slide': pm['source_slide'], 'action': 'delete',
                            'title': None, 'text_changed': False, 'restyled_only': False,
                            'footer_changed': False, 'layout_changed': False, 'reason': pm['reason']})

    if plan_source == 'auto':
        uncertainty.append({'kind': 'heuristic_plan',
                            'message': 'Outline was generated deterministically by token-overlap scoring and clause-boundary compression; evidence quotes were matched back to source sentences heuristically and should be spot-checked.'})
    if plan_validation:
        for w in plan_validation.get('issues') or []:
            if w.get('severity') == 'warn':
                uncertainty.append({'kind': 'plan_warning', 'slide': w.get('slide'),
                                    'message': w.get('detail') or w.get('code') or 'plan warning'})
    for it in case.get('issues') or []:
        uncertainty.append({'kind': 'case_' + str(it.get('code') or 'issue'),
                            'message': it.get('message') or ''})
    for fx in built.get('density_fixes') or []:
        uncertainty.append({'kind': 'auto_density_trim', 'slide': fx['slide'], 'slot': fx['slot'],
                            'message': 'slide %d %s auto-trimmed to fit placeholder geometry (%s)' % (fx['slide'], fx['slot'], fx.get('note') or '')})
    limitations = [
        'Preview is a non-Office HTML fallback when LibreOffice/soffice is unavailable; density and overflow figures are estimated from OOXML placeholder geometry and font sizes, not measured from rendered pixels.',
        'Only title/body placeholders and speaker notes are edited; charts, SmartArt, animations and custom shapes are preserved verbatim and not re-laid out.',
        'Overflow estimation assumes declared theme font metrics and single-column text; unusual glyph widths or substituted fonts can wrap differently in PowerPoint.',
    ]
    if template_deck is not None:
        limitations.append('Template adaptation maps layouts by name first and then by placeholder signature; slides using custom layouts absent from the template may need visual review.')
    if plan_source == 'auto':
        limitations.append('Auto-plan text is extractive (source sentences trimmed at clause boundaries), not a fluent rewrite; a speaker should review wording.')
    if source.get('format') == 'pdf':
        limitations.append('PDF text was extracted with pdftotext -layout; reading order of multi-column pages may be imperfect.')

    render_preview = (render_rec.get('previews') or ['preview.html'])[0]
    deliverables = {'deck': 'deck.pptx', 'plan': 'edit_plan.json', 'outline': 'outline.json',
                    'evidence_map': 'evidence_map.json', 'diff': 'diff.json',
                    'versions': 'versions.json', 'render_record': 'render_record.json',
                    'preview': render_preview, 'naive_compare': 'naive_compare.json',
                    'source_normalized': 'source_normalized.txt', 'result': 'result.json'}
    if case.get('template_pptx'):
        deliverables['template_input'] = 'template_input.pptx'
    revision = {'versions_file': 'versions.json', 'current': built['current'],
                'count': len(built['versions']),
                'entries': [{'id': v['id'], 'kind': v['kind'], 'path': v['path'], 'sha256': v['sha256']}
                            for v in built['versions']]}
    result = {'schema': 'slides-edit.result/1', 'case_id': case_id, 'status': 'ok',
              'constraints': constraints, 'output_contract': contract,
              'slide_outline': outline, 'evidence_map': evidence_map,
              'revision': revision, 'render_record': render_rec, 'deliverables': deliverables,
              'uncertainty': uncertainty, 'limitations': limitations, 'changes': changes,
              'verification': {'schema': 'slides-edit.verification/1', 'pending': True},
              'plan_source': plan_source, 'plan_validation': plan_validation or {},
              'template_applied': bool(template_deck is not None),
              'adapt_report': built['adapt_report'] or {},
              'source': {'format': source.get('format'), 'sha256': source.get('sha256'),
                         'note': source.get('note', '')},
              'footers': built['foot_report']}
    result['contract_field_map'] = _apply_contract(result, contract, uncertainty)
    _jwrite(os.path.join(out_dir, 'result.json'), result)
    ver = C.verify_dir(out_dir, case_dir=case.get('dir'))
    result['verification'] = {'schema': ver['schema'], 'ok': ver['ok'], 'errors': ver['errors'],
                              'warnings': ver['warnings'],
                              'checks': [{'id': c['id'], 'name': c['name'], 'ok': c['ok'],
                                          'errors': c['errors'], 'warnings': c['warnings']} for c in ver['checks']],
                              'issues': ver['issues']}
    if not ver['ok']:
        if result['status'] == 'ok':
            result['status'] = 'partial'
        result['uncertainty'].append({'kind': 'verification_failed',
                                      'message': '%d verification error(s); see verification.issues' % ver['errors']})
    _jwrite(os.path.join(out_dir, 'result.json'), result)
    return result, ver


def cmd_run(args):
    case = PL.load_case(args.case)
    out_dir = os.path.abspath(args.out)
    _ensure_dir(out_dir)
    constraints = case['constraints']
    source = PL.read_source(case['source']) if case.get('source') else None
    starting = case.get('starting_deck')
    base_slides = S.summary(S.Deck.from_file(starting))['slides'] if starting else []
    if not source or not starting:
        res = {'schema': 'slides-edit.result/1', 'case_id': case.get('case_id') or 'case', 'status': 'blocked',
               'constraints': constraints, 'slide_outline': None, 'evidence_map': None, 'revision': None,
               'render_record': None, 'deliverables': {}, 'changes': [], 'verification': None,
               'uncertainty': [{'kind': 'missing_input', 'message': 'source or starting deck is missing; nothing was generated'}],
               'limitations': ['No deck was produced because required inputs are missing.'],
               'case_issues': case.get('issues') or []}
        _apply_contract(res, case.get('output_contract') or {}, res['uncertainty'])
        _jwrite(os.path.join(out_dir, 'result.json'), res)
        print(json.dumps({'status': 'blocked', 'out_dir': out_dir}, ensure_ascii=False))
        return 2
    extra_uncertainty = []
    plan_path = None if args.auto else (args.plan or case.get('plan'))
    plan = None
    plan_source = 'auto'
    plan_validation = None
    if plan_path:
        plan_source = 'manual'
        try:
            plan = _jread(plan_path)
        except Exception as exc:
            plan = None
            extra_uncertainty.append({'kind': 'plan_unreadable',
                                      'message': 'plan file could not be parsed: %s' % exc})
        if plan is not None:
            pv = PL.validate_plan(plan, constraints, len(base_slides), source['flat'], base_slides)
            if pv['ok']:
                plan_validation = pv
            else:
                extra_uncertainty.append({'kind': 'plan_validation_failed',
                                          'message': 'manual plan has %d error(s); fell back to the deterministic auto plan' % pv['error_count'],
                                          'issues': pv['issues'][:20]})
                plan = None
    if plan is None:
        plan_source = 'auto'
        plan = PL.build_auto_plan(source['text'], base_slides, constraints, source_meta=source)
        plan_validation = PL.validate_plan(plan, constraints, len(base_slides), source['flat'], base_slides)
        if not plan_validation['ok']:
            res = {'schema': 'slides-edit.result/1', 'case_id': case.get('case_id') or 'case', 'status': 'blocked',
                   'constraints': constraints, 'plan_validation': plan_validation,
                   'slide_outline': None, 'evidence_map': None, 'revision': None, 'render_record': None,
                   'deliverables': {}, 'changes': [], 'verification': None,
                   'uncertainty': extra_uncertainty + [{'kind': 'auto_plan_invalid',
                                                        'message': 'auto plan failed validation; no deck was written'}],
                   'limitations': ['No deck was produced because the deterministic auto plan did not satisfy the constraints.']}
            _apply_contract(res, case.get('output_contract') or {}, res['uncertainty'])
            _jwrite(os.path.join(out_dir, 'result.json'), res)
            print(json.dumps({'status': 'blocked', 'out_dir': out_dir}, ensure_ascii=False))
            return 2
    case_ctx = dict(case)
    case_ctx['source_meta'] = source
    built = _build_deck(case_ctx, plan, out_dir)
    built['uncertainty'] = extra_uncertainty + built['uncertainty']
    result, ver = _finalize_outputs(case_ctx, plan, built, out_dir, plan_source, plan_validation)
    print(json.dumps({'status': result['status'], 'case_id': result['case_id'],
                      'plan_source': plan_source, 'verification_ok': ver['ok'],
                      'errors': ver['errors'], 'warnings': ver['warnings'],
                      'out_dir': out_dir}, ensure_ascii=False))
    return 0 if result['status'] == 'ok' else 1


def cmd_check_plan(args):
    case = PL.load_case(args.case)
    starting = case.get('starting_deck')
    base_slides = S.summary(S.Deck.from_file(starting))['slides'] if starting else []
    source = PL.read_source(case['source']) if case.get('source') else None
    if not source:
        print(json.dumps({'ok': False, 'error': 'source missing'}, ensure_ascii=False))
        return 2
    if args.plan:
        plan = _jread(args.plan)
        plan_source = 'manual'
    else:
        plan = PL.build_auto_plan(source['text'], base_slides, case['constraints'], source_meta=source)
        plan_source = 'auto'
    res = PL.validate_plan(plan, case['constraints'], len(base_slides), source['flat'], base_slides)
    res['case_id'] = case.get('case_id')
    res['plan_source'] = plan_source
    if args.json:
        _jwrite(args.json, {'validation': res, 'plan': plan})
    print(json.dumps({'ok': res['ok'], 'errors': res['error_count'], 'warnings': res['warning_count'],
                      'final_slide_count': res['final_slide_count'], 'evidence_count': res['evidence_count'],
                      'plan_source': plan_source, 'case_id': res['case_id'],
                      'issues': res['issues'][:20]}, ensure_ascii=False, indent=2))
    return 0 if res['ok'] else 1


def cmd_verify(args):
    ver = C.verify_dir(args.out, case_dir=args.case)
    if args.json:
        _jwrite(args.json, ver)
    slim = {'ok': ver['ok'], 'errors': ver['errors'], 'warnings': ver['warnings'],
            'checks': [{'id': c['id'], 'name': c['name'], 'ok': c['ok'],
                        'errors': c['errors'], 'warnings': c['warnings']} for c in ver['checks']],
            'issues': ver['issues']}
    print(json.dumps(slim, ensure_ascii=False, indent=2))
    return 0 if ver['ok'] else 1


def cmd_inspect(args):
    deck = S.Deck.from_file(args.pptx)
    sm = S.summary(deck)
    info = {'size': sm.get('size'),
            'slides': [{'index': s['index'], 'title': s['title'], 'bullets': s['body'],
                        'notes_chars': len(PL.norm_ws(s['notes'])), 'layout': s['layout_name'],
                        'placeholders': s.get('placeholders'), 'pictures': len(s.get('pictures') or []),
                        'has_sldnum': s['has_sldnum']} for s in sm['slides']],
            'layouts': sm.get('layouts'), 'theme_fonts': sm.get('theme_fonts'),
            'theme_colors': sm.get('theme_colors'), 'layout_fonts': sm.get('layout_fonts'),
            'explicit_fonts': sm.get('explicit_fonts'), 'explicit_sizes': sm.get('explicit_sizes'),
            'explicit_colors': sm.get('explicit_colors')}
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0


def cmd_rollback(args):
    out_dir = os.path.abspath(args.out)
    versions = _jread(os.path.join(out_dir, 'versions.json'))
    vlist = versions.get('versions') or []
    snap = next((v for v in vlist if v.get('id') == args.to), None)
    if snap is None:
        print(json.dumps({'ok': False, 'error': 'version %s not found' % args.to}, ensure_ascii=False))
        return 2
    src_path = os.path.join(out_dir, snap['path'])
    if not os.path.isfile(src_path):
        print(json.dumps({'ok': False, 'error': 'snapshot file missing: %s' % snap['path']}, ensure_ascii=False))
        return 2
    deck_path = os.path.join(out_dir, 'deck.pptx')
    if args.slide:
        cur = S.Deck.from_file(deck_path)
        snap_deck = S.Deck.from_file(src_path)
        cparts = [e['part'] for e in S.pres_entries(cur)]
        sparts = [e['part'] for e in S.pres_entries(snap_deck)]
        idx = int(args.slide)
        if idx < 1 or idx > len(cparts) or idx > len(sparts):
            print(json.dumps({'ok': False, 'error': 'slide %d out of range' % idx}, ensure_ascii=False))
            return 2
        bq = S.quick_slide(snap_deck, sparts[idx - 1])
        _apply_text(cur, cparts[idx - 1], bq['title'], bq['body'], bq['notes'], force=True)
        new_bytes = cur.to_bytes()
        kind = 'rollback_slide'
        label = 'Slide %d text restored from %s' % (idx, args.to)
    else:
        cur = S.Deck.from_file(src_path)
        new_bytes = cur.to_bytes()
        kind = 'rollback'
        label = 'Whole deck restored from %s' % args.to
    with open(deck_path, 'wb') as fh:
        fh.write(new_bytes)
    new_sha = S.sha(new_bytes)
    vid = 'v%03d' % (len(vlist) + 1)
    vrel = 'versions/%s/deck.pptx' % vid
    vpath = os.path.join(out_dir, vrel)
    _ensure_dir(os.path.dirname(vpath))
    with open(vpath, 'wb') as fh:
        fh.write(new_bytes)
    vlist.append({'id': vid, 'kind': kind, 'path': vrel, 'sha256': new_sha, 'label': label})
    versions['current'] = vid
    versions['versions'] = vlist
    _jwrite(os.path.join(out_dir, 'versions.json'), versions)

    res_path = os.path.join(out_dir, 'result.json')
    result = _jread(res_path) if os.path.isfile(res_path) else {'schema': 'slides-edit.result/1'}
    constraints = result.get('constraints') or {}
    density = C.slide_density(cur)
    render_rec = C.render_deck(cur, deck_path, out_dir, constraints, density)
    _jwrite(os.path.join(out_dir, 'render_record.json'), render_rec)
    baseline_deck = S.Deck.from_file(os.path.join(out_dir, versions['baseline']['path']))
    diff = S.diff_decks(baseline_deck, cur, None)
    _jwrite(os.path.join(out_dir, 'diff.json'), diff)
    fsum = S.summary(cur)['slides']
    outline_slides = []
    for i, rec in enumerate(fsum, 1):
        pg = diff['pages'][i - 1] if i - 1 < len(diff['pages']) else {}
        outline_slides.append({'slide': i, 'title': rec['title'], 'bullets': rec['body'],
                               'notes': rec['notes'], 'layout': rec['layout_name'],
                               'action': pg.get('action') or 'keep', 'source_slide': None,
                               'claim': '', 'evidence_count': 0, 'reason': 'state after rollback'})
    outline = {'schema': 'slides-edit.outline/1', 'case_id': result.get('case_id'),
               'source_sha256': (result.get('source') or {}).get('sha256'),
               'constraints': constraints, 'template_applied': bool(result.get('template_applied')),
               'slides': outline_slides}
    _jwrite(os.path.join(out_dir, 'outline.json'), outline)
    result['slide_outline'] = outline
    result['revision'] = {'versions_file': 'versions.json', 'current': vid, 'count': len(vlist),
                          'entries': [{'id': v['id'], 'kind': v['kind'], 'path': v['path'], 'sha256': v['sha256']} for v in vlist]}
    result['render_record'] = render_rec
    result.setdefault('uncertainty', []).append({'kind': 'rollback',
        'message': label + '; diff.json, outline.json and render_record.json were recomputed without the original plan map and evidence/notes stay from the previous state.'})
    result['changes'] = [{'slide': p['slide'], 'action': p['action'],
                          'title': p['final_title'] if p['final_present'] else p['baseline_title'],
                          'text_changed': p['text_changed'], 'restyled_only': p['restyled_only'],
                          'footer_changed': p['footer_baseline'] != p['footer_final'],
                          'layout_changed': p['layout_changed']} for p in diff['pages']
                         if p['action'] != 'unchanged' or p['text_changed']]
    result['verification'] = {'schema': 'slides-edit.verification/1', 'pending': True}
    _jwrite(res_path, result)
    ver = C.verify_dir(out_dir)
    result['verification'] = {'schema': ver['schema'], 'ok': ver['ok'], 'errors': ver['errors'],
                              'warnings': ver['warnings'],
                              'checks': [{'id': c['id'], 'name': c['name'], 'ok': c['ok'],
                                          'errors': c['errors'], 'warnings': c['warnings']} for c in ver['checks']],
                              'issues': ver['issues']}
    if not ver['ok'] and result.get('status') == 'ok':
        result['status'] = 'partial'
    _jwrite(res_path, result)
    print(json.dumps({'ok': True, 'restored': args.to, 'slide': args.slide or None,
                      'new_version': vid, 'verification_ok': ver['ok'], 'errors': ver['errors'],
                      'warnings': ver['warnings']}, ensure_ascii=False))
    return 0


def cmd_build_sample_decks(args):
    out = os.path.abspath(args.out)
    _ensure_dir(out)
    spec = args.spec or os.path.join(os.path.dirname(SCRIPT_DIR), 'assets', 'sample_deck_spec.json')
    res = S.build_sample_decks(out, spec)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_demo(args):
    import tempfile
    asset_dir = os.path.join(os.path.dirname(SCRIPT_DIR), 'assets')
    out_dir = os.path.abspath(args.out) if args.out else os.path.join(tempfile.gettempdir(), 'slides-edit-demo')
    case_dir = os.path.abspath(args.case_dir) if args.case_dir else out_dir + '-case'
    _ensure_dir(out_dir)
    _ensure_dir(case_dir)
    S.build_sample_decks(case_dir, os.path.join(asset_dir, 'sample_deck_spec.json'))
    shutil.copyfile(os.path.join(asset_dir, 'sample_case.json'), os.path.join(case_dir, 'case.json'))
    shutil.copyfile(os.path.join(asset_dir, 'sample_source.md'), os.path.join(case_dir, 'sample_source.md'))
    shutil.copyfile(os.path.join(asset_dir, 'sample_plan.json'), os.path.join(case_dir, 'sample_plan.json'))
    ns = argparse.Namespace(case=case_dir, out=out_dir, plan=None, auto=False)
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()):
        rc = cmd_run(ns)
    res = _jread(os.path.join(out_dir, 'result.json'))
    naive = _jread(os.path.join(out_dir, 'naive_compare.json'))
    ver = res.get('verification') or {}
    summary = {'out_dir': out_dir, 'case_dir': case_dir, 'exit': rc, 'status': res.get('status'),
               'verification': {'ok': ver.get('ok'), 'errors': ver.get('errors'),
                                'warnings': ver.get('warnings'),
                                'failed': [c['id'] for c in ver.get('checks', []) if not c['ok']]},
               'rows': naive.get('rows'), 'naive': naive.get('naive'), 'edited': naive.get('edited')}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return rc


def cmd_version(args):
    print(json.dumps({'tool': 'slides-edit', 'version': TOOL_VERSION, 'schema': SCHEMA,
                      'python': sys.version.split()[0]}, ensure_ascii=False))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog='slides_edit.py',
                                 description='Deterministic offline PPTX editing from a source paper (stdlib only)')
    sub = ap.add_subparsers(dest='cmd')
    p = sub.add_parser('inspect', help='summarize a .pptx'); p.add_argument('pptx'); p.set_defaults(func=cmd_inspect)
    p = sub.add_parser('check-plan', help='validate a plan against constraints and source')
    p.add_argument('--case', required=True); p.add_argument('--plan'); p.add_argument('--json')
    p.set_defaults(func=cmd_check_plan)
    p = sub.add_parser('run', help='adapt template, apply plan, write deliverables, verify')
    p.add_argument('--case', required=True); p.add_argument('--out', required=True)
    p.add_argument('--plan'); p.add_argument('--auto', action='store_true'); p.set_defaults(func=cmd_run)
    p = sub.add_parser('verify', help='run the V01-V15 audit on an output directory')
    p.add_argument('--out', required=True); p.add_argument('--case'); p.add_argument('--json')
    p.set_defaults(func=cmd_verify)
    p = sub.add_parser('rollback', help='restore the whole deck or one slide from a recorded version')
    p.add_argument('--out', required=True); p.add_argument('--to', required=True)
    p.add_argument('--slide', type=int); p.set_defaults(func=cmd_rollback)
    p = sub.add_parser('build-sample-decks', help='rebuild the synthetic sample decks')
    p.add_argument('--out', required=True); p.add_argument('--spec'); p.set_defaults(func=cmd_build_sample_decks)
    p = sub.add_parser('demo', help='run the synthetic sample end-to-end')
    p.add_argument('--out'); p.add_argument('--case-dir'); p.set_defaults(func=cmd_demo)
    p = sub.add_parser('version', help='print tool versions'); p.set_defaults(func=cmd_version)
    args = ap.parse_args(argv)
    if not getattr(args, 'func', None):
        ap.print_help()
        return 2
    return args.func(args)


if __name__ == '__main__':
    sys.exit(main())
