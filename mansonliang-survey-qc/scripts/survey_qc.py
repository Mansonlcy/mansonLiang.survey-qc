#!/usr/bin/env python3
"""Offline review preparation, candidate search, prediction snapshot and feedback comparison."""
import argparse
import csv
import hashlib
import json
import re
import unicodedata
from collections import defaultdict
from datetime import datetime, timezone
from difflib import SequenceMatcher
from functools import lru_cache
from itertools import combinations
from pathlib import Path

from compare_reference import compare

REQUIRED = ('response_id', 'respondent_key', 'comparison_group', 'question_id',
            'question_text', 'answer_text', 'language', 'source_ref')
DECISIONS = {'retain', 'exclude', 'review', 'not_assessable'}
SCOPES = {'new', 'changed', 'history'}


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fingerprint(data):
    serialized = json.dumps(data, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(serialized.encode()).hexdigest()


def table(path, key):
    if path.suffix.lower() == '.csv':
        with path.open(encoding='utf-8-sig', newline='') as source:
            reader = csv.DictReader(source)
            fields = reader.fieldnames or []
            if len(fields) != len(set(fields)):
                raise ValueError('Duplicate column names in ' + path.name)
            rows = list(reader)
    else:
        data = read(path)
        rows = data.get(key) if isinstance(data, dict) else data
    if not isinstance(rows, list) or any(not isinstance(r, dict) or None in r for r in rows):
        raise ValueError('Expected rows in ' + path.name)
    return rows


def required(row, fields, allow_empty=()):
    for field in fields:
        value = row.get(field)
        if not isinstance(value, str) or (field not in allow_empty and not value.strip()):
            raise ValueError(f'Missing string field {field!r} near {row.get("source_ref", row.get("case_id", ""))}')
        if field in {'response_id', 'respondent_key', 'case_id', 'question_id', 'scope'} and value != value.strip():
            raise ValueError(f'Leading or trailing whitespace in key {field!r}')


def index(rows, key):
    result = {}
    for row in rows:
        required(row, [key])
        value = row[key]
        if value in result:
            raise ValueError(f'Duplicate {key}: {value}')
        result[value] = row
    return result


def prepare(args):
    records = table(args.input, 'records')
    index(records, 'response_id')
    scopes = {}
    if args.roster:
        for key, r in index(table(args.roster, 'cases'), 'case_id').items():
            scope = r.get('scope', 'new')
            if scope not in SCOPES:
                raise ValueError('Unknown roster scope: ' + str(scope))
            scopes[key] = scope
    for r in records:
        required(r, REQUIRED, allow_empty={'answer_text'})
        key = r['respondent_key']
        if args.roster and key not in scopes:
            raise ValueError('Answer belongs to a case outside roster: ' + key)
        scope = r.get('scope', scopes.get(key, 'new'))
        if scope not in SCOPES or scopes.setdefault(key, scope) != scope:
            raise ValueError('Inconsistent scope for ' + key)
    if not scopes:
        raise ValueError('Empty case universe; provide a roster for cases with zero answer rows')
    return {'format': 1, 'records': records, 'case_scope': scopes,
            'source_sha256': digest(args.input),
            'roster_sha256': digest(args.roster) if args.roster else None}


def normalize(text):
    return ' '.join(unicodedata.normalize('NFKC', text).casefold().split())


def group_candidates(output, groups, rows, kind, same_case):
    for key, response_ids in groups.items():
        members = [rows[rid] for rid in dict.fromkeys(response_ids)]
        persons = {r['respondent_key'] for r in members}
        questions = {r['question_id'] for r in members}
        if (same_case and len(questions) < 2) or (not same_case and len(persons) < 2):
            continue
        if not any(r['respondent_key'] in output['current'] for r in members):
            continue
        output['candidates'].append({'kind': kind, 'match': key[-1],
                                     'members': [r['response_id'] for r in members]})


@lru_cache(maxsize=100000)
def similar_slot(a, b):
    if min(len(a), len(b)) < 4:
        return False
    return a.startswith(b) or b.startswith(a) or SequenceMatcher(None, a, b, autojunk=False).ratio() >= .83


def recall_candidates(rows, slots, current, budget):
    if len(slots) != 5 or len(set(slots)) != 5:
        raise ValueError('--recall-slots needs five distinct ordered question IDs')
    tuples = defaultdict(dict)
    for row in rows.values():
        if row['question_id'] in slots:
            group = tuples[row['respondent_key']]
            q = row['question_id']
            if q in group:
                raise ValueError('Repeated recall slot for ' + row['respondent_key'])
            group[q] = row
    triples = defaultdict(list)
    normalized = {}
    for person, group in tuples.items():
        values = [normalize(group[q]['answer_text']) if q in group else '' for q in slots]
        normalized[person] = values
        for pos in combinations(range(5), 3):
            if all(values[k] for k in pos):
                triples[tuple((k, values[k]) for k in pos)].append(person)
    pairs = set()
    for group in triples.values():
        candidates = [k for k in group if k in current]
        history = [k for k in group if k not in current]
        for n, left in enumerate(candidates):
            for right in (*candidates[n+1:], *history):
                pairs.add(tuple(sorted((left, right))))
                if len(pairs) > budget:
                    raise ValueError('Recall comparison budget exceeded; partition by questionnaire version or raise --max-pairs')
    out = []
    for left, right in sorted(pairs):
        a, b = normalized[left], normalized[right]
        same = [k for k in range(5) if a[k] and a[k] == b[k]]
        near = [k for k in range(5) if k not in same and similar_slot(a[k], b[k])]
        if len(same) < 4 and not near:
            continue
        out.append({'kind': 'ordered_recall', 'cases': [left, right], 'same_slots': [slots[k] for k in same],
                    'similar_slots': [slots[k] for k in near],
                    'members': [tuples[p][q]['response_id'] for p in (left, right) for q in slots if q in tuples[p]]})
    return out, len(pairs)


def screen(args):
    data = read(args.prepared)
    current = sorted(i for i,s in data['case_scope'].items() if s in ('new','changed'))
    rows = index(data['records'], 'response_id')
    result = {'current': set(current), 'candidates': []}
    exact, within, follow, comparable = (defaultdict(list) for _ in range(4))
    total_blank = 0
    for rid, r in rows.items():
        text = normalize(r['answer_text'])
        if not text:
            total_blank += 1
            continue
        group = r['comparison_group']
        exact[group, text].append(rid)
        within[r['respondent_key'], text].append(rid)
        comparable[group].append((rid, text))
        for segment in re.split(r'[\r\n]+|\[追问补充\]', r['answer_text']):
            part = normalize(segment)
            if part:
                follow[group, part].append(rid)
    group_candidates(result, exact, rows, 'same_context_exact', False)
    group_candidates(result, within, rows, 'within_person_cross_question', True)
    group_candidates(result, {k:v for k,v in follow.items() if set(v) != set(exact.get(k, []))},
                     rows, 'shared_interview_fragment', False)
    recall_total = 0
    if args.recall_slots:
        candidates, recall_total = recall_candidates(rows, args.recall_slots, result['current'], args.max_pairs)
        result['candidates'].extend(candidates)
    scored = 0
    if args.near is not None:
        if not 0 < args.near <= 1:
            raise ValueError('--near must be in (0,1]')
        for group in comparable.values():
            for (lid, a), (rid, b) in combinations(group, 2):
                if a == b or not ({rows[lid]['respondent_key'], rows[rid]['respondent_key']} & result['current']):
                    continue
                scored += 1
                if scored > args.max_pairs:
                    raise ValueError('Near-text budget exceeded; partition by comparable question groups or raise --max-pairs')
                matcher = SequenceMatcher(None, a, b, autojunk=False)
                if matcher.quick_ratio() >= args.near and matcher.ratio() >= args.near:
                    result['candidates'].append({'kind': 'similar_wording', 'members': [lid,rid],
                                                 'similarity': round(matcher.ratio(), 4)})
    for c in result['candidates']:
        c['candidate_id'] = fingerprint(c)[:20]
        c['review'] = 'not_assessed'
    result.update(current=current, prepared_sha256=digest(args.prepared), blank_records=total_blank,
                  near_threshold=args.near, near_pairs_examined=scored, ordered_pairs_examined=recall_total)
    return result


def freeze(args):
    data = read(args.prepared)
    target = {i for i,s in data['case_scope'].items() if s in ('new','changed')}
    decisions = index(table(args.decisions, 'decisions'), 'case_id')
    if not target or target != decisions.keys():
        raise ValueError(f'Decisions do not match current cases: missing {sorted(target-decisions.keys())}, extra {sorted(decisions.keys()-target)}')
    for row in decisions.values():
        required(row, ('decision','reason','evidence'))
        if row['decision'] not in DECISIONS:
            raise ValueError('Unknown decision: ' + row['decision'])
    snap = {'format': 1, 'prepared_sha256': digest(args.prepared), 'version': args.version,
            'frozen_at_utc': datetime.now(timezone.utc).isoformat(), 'decisions': list(decisions.values())}
    if bool(args.screen) != bool(args.closures):
        raise ValueError('Provide --screen and --closures together')
    if args.screen:
        screening = read(args.screen)
        if screening['prepared_sha256'] != snap['prepared_sha256']:
            raise ValueError('Candidate file belongs to another prepared input')
        candidates = index(screening['candidates'], 'candidate_id')
        closures = index(table(args.closures, 'closures'), 'candidate_id')
        if closures.keys() != candidates.keys():
            raise ValueError('Review entries must cover the supplied candidate IDs exactly')
        for row in closures.values():
            required(row, ('resolution', 'reason', 'evidence'))
            if row['resolution'] not in {'supports_exclusion', 'local_issue', 'explained', 'needs_evidence'}:
                raise ValueError('Unknown candidate resolution')
            if row['resolution'] == 'needs_evidence':
                required(row, ('next_action',))
        snap['candidate_review'] = {'count': len(candidates), 'screen_sha256': digest(args.screen),
                                    'closures_sha256': digest(args.closures),
                                    'open': [i for i,r in closures.items() if r['resolution'] == 'needs_evidence']}
    snap['snapshot_sha256'] = fingerprint(snap)
    return snap


def compare_snapshot(args):
    snap = read(args.snapshot)
    expected = snap.pop('snapshot_sha256')
    if fingerprint(snap) != expected:
        raise ValueError('Frozen prediction snapshot content changed')
    decisions = index(snap['decisions'], 'case_id')
    references = index(table(args.reference, 'cases'), 'case_id')
    if not references or references.keys() - decisions.keys():
        raise ValueError('Reference empty or contains IDs outside frozen batch')
    pairs = []
    for key, ref in references.items():
        required(ref, ('reference_decision','source'))
        if ref['reference_decision'] not in ('exclude','retain'):
            raise ValueError('Only explicitly finalized reference labels can be scored')
        pairs.append({'case_id': key, 'reference_decision': ref['reference_decision'],
                      'prior_decision': decisions[key]['decision']})
    result = compare({'reference_status': 'researcher_provided', 'reference_source': args.reference.name, 'cases': pairs})
    missing = sorted(decisions.keys() - references.keys())
    result.update(frozen_cases=len(decisions), unlabelled_cases=missing, frozen_sha256=expected,
                  reference_sha256=digest(args.reference))
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest='command', required=True)
    p = sub.add_parser('prepare')
    p.add_argument('input', type=Path); p.add_argument('--roster', type=Path)
    p = sub.add_parser('screen')
    p.add_argument('prepared', type=Path); p.add_argument('--recall-slots', nargs=5)
    p.add_argument('--near', type=float); p.add_argument('--max-pairs', type=int, default=1_000_000)
    p = sub.add_parser('freeze')
    p.add_argument('prepared', type=Path); p.add_argument('decisions', type=Path); p.add_argument('--version', required=True)
    p.add_argument('--screen', type=Path); p.add_argument('--closures', type=Path)
    p = sub.add_parser('compare')
    p.add_argument('snapshot', type=Path); p.add_argument('reference', type=Path)
    for command in sub.choices.values():
        command.add_argument('output', type=Path)
    args = cli.parse_args()
    if getattr(args, 'max_pairs', 1) < 1:
        cli.error('--max-pairs must be positive')
    if args.output.exists():
        cli.error('Output exists: ' + str(args.output))
    actions = {'prepare': prepare, 'screen': screen, 'freeze': freeze, 'compare': compare_snapshot}
    try:
        result = actions[args.command](args)
        encoded = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + '\n'
        with args.output.open('x', encoding='utf-8') as dest:
            dest.write(encoded)
    except (ValueError, KeyError, OSError, csv.Error) as error:
        cli.exit(2, f'{args.command}: {error}\n')


if __name__ == '__main__':
    main()
