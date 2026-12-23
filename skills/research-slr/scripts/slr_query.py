'''Boolean query parser and corpus coverage evaluator for SLR search strings.'''
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from slr_util import clean_text


class QueryError(Exception):
    pass


FIELD_MAP = {
    'ti': 'title', 'title': 'title',
    'ab': 'abstract', 'abs': 'abstract', 'abstract': 'abstract',
    'kw': 'keywords', 'keywords': 'keywords', 'keyword': 'keywords',
    'ft': 'fulltext', 'fulltext': 'fulltext',
    'ts': 'all', 'tx': 'all', 'all': 'all',
}


def tokenize(expr):
    expr = clean_text(expr, False)
    tokens = []
    i = 0
    n = len(expr)
    while i < n:
        ch = expr[i]
        if ch.isspace():
            i += 1
            continue
        if ch in '()':
            tokens.append(('PAREN', ch))
            i += 1
            continue
        if ch == '"' or ch == '\u201c':
            close = '"' if ch == '"' else '\u201d'
            j = i + 1
            while j < n and expr[j] != close:
                j += 1
            if j >= n:
                raise QueryError('unterminated quote near position ' + str(i))
            word = expr[i + 1:j].strip()
            if not word:
                raise QueryError('empty quoted phrase')
            tokens.append(('TERM', word))
            i = j + 1
            continue
        j = i
        while j < n and (not expr[j].isspace()) and expr[j] not in '()"':
            j += 1
        word = expr[i:j]
        i = j
        up = word.upper()
        if up in ('AND', 'OR', 'NOT'):
            tokens.append((up, up))
        elif word.endswith('=') or word.endswith(':'):
            m = re.match(r'^([A-Za-z]+)[=:]$', word)
            if m and m.group(1).lower() in FIELD_MAP:
                continue
            tokens.append(('TERM', word))
        else:
            tokens.append(('TERM', word))
    return tokens


class _Parser:
    def __init__(self, tokens):
        self.toks = tokens
        self.i = 0

    def peek(self):
        if self.i < len(self.toks):
            return self.toks[self.i]
        return (None, None)

    def take(self):
        t = self.peek()
        self.i += 1
        return t

    def parse(self):
        if not self.toks:
            raise QueryError('empty query')
        node = self.or_expr()
        if self.i != len(self.toks):
            raise QueryError('unexpected token: ' + str(self.peek()[1]))
        return node

    def or_expr(self):
        nodes = [self.and_expr()]
        while self.peek()[0] == 'OR':
            self.take()
            nodes.append(self.and_expr())
        return nodes[0] if len(nodes) == 1 else ('OR', nodes)

    def and_expr(self):
        nodes = [self.not_expr()]
        while True:
            kind, val = self.peek()
            if kind == 'AND':
                self.take()
                nodes.append(self.not_expr())
            elif kind == 'TERM' or kind == 'NOT' or (kind == 'PAREN' and val == '('):
                nodes.append(self.not_expr())
            else:
                break
        return nodes[0] if len(nodes) == 1 else ('AND', nodes)

    def not_expr(self):
        if self.peek()[0] == 'NOT':
            self.take()
            return ('NOT', self.not_expr())
        return self.primary()

    def primary(self):
        kind, val = self.take()
        if kind == 'PAREN' and val == '(':
            node = self.or_expr()
            k2, v2 = self.take()
            if k2 != 'PAREN' or v2 != ')':
                raise QueryError('missing closing parenthesis')
            return node
        if kind == 'TERM':
            return ('LEAF', val)
        raise QueryError('unexpected token: ' + str(val))


def _norm_ws(s):
    return re.sub(r'\s+', ' ', (s or '').lower())


def parse_leaf(raw):
    field = 'all'
    s = clean_text(raw, False)
    m = re.match(r'^([A-Za-z]+)[=:](.+)$', s)
    if m and m.group(1).lower() in FIELD_MAP:
        field = FIELD_MAP[m.group(1).lower()]
        s = m.group(2).strip()
    wildcard = s.endswith('*')
    if wildcard:
        s = s[:-1].strip()
    s = s.strip('"').strip('\u201c\u201d').strip()
    if not s:
        raise QueryError('empty term')
    return (field, _norm_ws(s), wildcard)


def leaf_matches(leaf, record):
    field, phrase, wildcard = leaf
    texts = record.get('_texts', {})
    if field == 'all':
        text = ' '.join(texts.get(k, '') for k in ('title', 'abstract', 'keywords', 'fulltext'))
    else:
        text = texts.get(field, '')
    text = _norm_ws(text)
    if not text:
        return False
    if wildcard:
        pat = r'(?<![0-9a-z])' + re.escape(phrase) + r'[0-9a-z]*'
        return re.search(pat, text) is not None
    if ' ' in phrase or any(ord(c) > 127 for c in phrase):
        return phrase in text
    return re.search(r'(?<![0-9a-z])' + re.escape(phrase) + r'(?![0-9a-z])', text) is not None


def _eval(node, record, leaf_cache):
    kind = node[0]
    if kind == 'LEAF':
        key = node[1]
        if key not in leaf_cache:
            leaf_cache[key] = parse_leaf(key)
        return leaf_matches(leaf_cache[key], record)
    if kind == 'NOT':
        return not _eval(node[1], record, leaf_cache)
    if kind == 'AND':
        return all(_eval(c, record, leaf_cache) for c in node[1])
    return any(_eval(c, record, leaf_cache) for c in node[1])


def evaluate_query(query, records):
    res = {'query': clean_text(query, False), 'ok': False, 'error': None, 'hits': [], 'misses': [], 'term_stats': []}
    try:
        tree = _Parser(tokenize(query)).parse()
    except QueryError as exc:
        res['error'] = str(exc)
        res['misses'] = [r['id'] for r in records]
        return res
    leaves = []

    def _collect(n):
        if n[0] == 'LEAF':
            if n[1] not in leaves:
                leaves.append(n[1])
        elif n[0] == 'NOT':
            _collect(n[1])
        else:
            for c in n[1]:
                _collect(c)

    _collect(tree)
    leaf_cache = {}
    for raw in leaves:
        try:
            leaf = parse_leaf(raw)
        except QueryError as exc:
            res['error'] = str(exc)
            res['misses'] = [r['id'] for r in records]
            return res
        leaf_cache[raw] = leaf
        hit_ids = [r['id'] for r in records if leaf_matches(leaf, r)]
        res['term_stats'].append({'term': raw, 'field': leaf[0], 'hits': len(hit_ids), 'record_ids': hit_ids[:20]})
    for r in records:
        if _eval(tree, r, leaf_cache):
            res['hits'].append(r['id'])
        else:
            res['misses'].append(r['id'])
    res['ok'] = True
    return res
