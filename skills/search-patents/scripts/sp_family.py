"""Observed-link patent family clustering. Never infers links beyond the records."""
from sp_numbers import normalize_number


class UnionFind:
    def __init__(self):
        self.parent = {}

    def add(self, x):
        self.parent.setdefault(x, x)

    def find(self, x):
        self.add(x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            if ra < rb:
                self.parent[rb] = ra
            else:
                self.parent[ra] = rb


def build_families(patents):
    """Cluster patents using observed links only.

    patents: list of {record_id, numbers: [normalized], family_links, family_id_observed, source_locator}
    """
    uf = UnionFind()
    order = {}
    for i, p in enumerate(patents):
        uf.add(p['record_id'])
        order[p['record_id']] = i
    edges = []
    unresolved = []
    by_base = {}
    by_prio = {}
    for p in patents:
        rid = p['record_id']
        for n in p.get('numbers') or []:
            bk = n.get('base_key')
            if not bk:
                continue
            by_base.setdefault(bk, []).append((rid, n))
            if n.get('number_type') == 'priority':
                by_prio.setdefault(bk, []).append((rid, n))

    def add_edge(a, b, basis, key, locator):
        if a == b:
            return
        uf.union(a, b)
        edges.append({'a': a, 'b': b, 'basis': basis, 'key': key, 'locator': locator or ''})

    for bk in sorted(by_base):
        items = by_base[bk]
        rids = sorted({rid for rid, _ in items})
        if len(rids) < 2:
            continue
        prio_rids = sorted({rid for rid, _ in by_prio.get(bk, [])})
        basis = 'shared_priority' if len(prio_rids) > 1 else 'shared_number'
        for other in rids[1:]:
            loc = next((n.get('locator') for r, n in items if r == other and n.get('locator')), None)
            add_edge(rids[0], other, basis, bk, loc)

    for p in patents:
        rid = p['record_id']
        for link in p.get('family_links') or []:
            if not isinstance(link, dict):
                unresolved.append({'record_id': rid, 'link': link, 'reason': 'invalid_link'})
                continue
            target = ''
            for tk in ('to', 'target', 'target_record_id', 'target_id', 'record_id', 'ref', 'to_record'):
                if link.get(tk) not in (None, ''):
                    target = str(link.get(tk)).strip()
                    break
            ltype = ''
            for tk in ('type', 'basis', 'relation', 'kind'):
                if link.get(tk) not in (None, ''):
                    ltype = str(link.get(tk)).strip()
                    break
            ltype = ltype or 'link'
            loc = ''
            for k in ('locator', 'source_locator', 'location', 'source_ref'):
                if link.get(k) not in (None, ''):
                    loc = str(link.get(k)).strip()
                    break
            loc = loc or p.get('source_locator')
            if not target:
                unresolved.append({'record_id': rid, 'link': link, 'reason': 'missing_target'})
                continue
            targets = []
            if target in order and target != rid:
                targets = [target]
            else:
                bk = normalize_number(target).get('base_key')
                if bk and bk in by_base:
                    targets = sorted({r for r, _ in by_base[bk] if r != rid})
                    if not targets:
                        continue
            if not targets:
                unresolved.append({'record_id': rid, 'link': link, 'reason': 'target_not_in_corpus'})
                continue
            for t in targets:
                add_edge(rid, t, 'explicit_%s' % ltype, target, loc)

    groups = {}
    for p in patents:
        fid = p.get('family_id_observed')
        if fid not in (None, ''):
            groups.setdefault(str(fid), []).append(p['record_id'])
    for fid in sorted(groups):
        rids = sorted(set(groups[fid]))
        for other in rids[1:]:
            add_edge(rids[0], other, 'observed_family_id', fid, None)

    comps = {}
    for p in patents:
        root = uf.find(p['record_id'])
        comps.setdefault(root, []).append(p['record_id'])
    comp_list = sorted(comps.values(), key=lambda m: min(order[x] for x in m))
    by_record = {}
    families = []
    for i, members in enumerate(comp_list, 1):
        members_sorted = sorted(members, key=lambda x: order[x])
        fid = 'FAM-%02d' % i
        mset = set(members_sorted)
        comp_edges = [e for e in edges if e['a'] in mset and e['b'] in mset]
        bases = sorted({e['basis'] for e in comp_edges})
        shared_prio = sorted({e['key'] for e in comp_edges if e['basis'] == 'shared_priority'})
        if len(members_sorted) == 1:
            link_scope = 'no_observed_links'
            note = '语料中未观察到与其他记录的号码、优先权或显式链接；不代表不存在同族成员（非穷尽）。'
        elif shared_prio:
            link_scope = 'shared_priority_observed'
            note = '成员因共享优先权号被观察到；仅代表可观察链接，不代表完整扩展同族，也不假定各成员权利要求范围相同。'
        else:
            link_scope = 'explicit_or_number_link_only'
            note = '成员因号码重合或显式观察链接被归并；未确认简单族/扩展族归属，也不假定权利要求范围相同。'
        fam = {
            'observed_family_id': fid, 'members': members_sorted,
            'link_bases': bases, 'edges': comp_edges,
            'shared_priority_keys': shared_prio,
            'scope': 'observed_links_only', 'exhaustive': False,
            'claim_scope_equal': 'unknown', 'link_scope': link_scope, 'note': note,
        }
        families.append(fam)
        for m in members_sorted:
            entry = dict(fam)
            entry['is_singleton'] = len(members_sorted) == 1
            by_record[m] = entry
    return {'by_record': by_record, 'families': families,
            'unresolved_links': unresolved, 'edges': edges}
