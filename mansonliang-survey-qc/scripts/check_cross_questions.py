#!/usr/bin/env python3
"""Build auditable, context-bound review cards from survey_qc.py prepare output."""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from survey_qc import REQUIRED, digest, fingerprint, index, required

BASE = ('market', 'version', 'wave', 'period')
EXTRA = ('brand', 'medium')
# First role is the anchor. Empty code domains represent verbatim answers.
ROLES = {
    'subscription': {'reason': (), 'direction': ('more', 'less', 'same'),
                     'membership': ('current', 'former', 'never')},
    'traditional_ai': {'tool': (), 'branch': ('traditional', 'other'),
                       'recognition': ('agree', 'other'), 'attribution': ()},
    'awareness_route': {'prior': ('recognized', 'unrecognized'), 'later': ('selected', 'omitted'),
                        'route': ('shown', 'skipped_by_choice', 'exempt'), 'followup': ()},
    'completion': {'status': ('complete', 'incomplete', 'conditional_end'), 'route': ('required', 'exempt')},
}
TAGS = {
    'reason': {'current_paid', 'current_unpaid', 'product_or_trial', 'no_payment_claim', 'unclear'},
    'tool': {'used_ai_here', 'used_tool_here', 'ordinary_manual_action', 'name_only', 'unclear'},
    'attribution': {'recognizes_ai', 'unclear', 'denies_ai'},
}


def unique_keys(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError('Duplicate JSON key: ' + key)
        obj[key] = value
    return obj


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'), object_pairs_hook=unique_keys)


def check(ok, message):
    if not ok:
        raise ValueError(message)


def text(v):
    return isinstance(v, str) and bool(v.strip()) and v == v.strip()


def parse_config(config):
    dimensions = config['dimensions']
    check(set(dimensions) == set(BASE + EXTRA), 'Configure all six dimension column names')
    check(all(text(v) for v in dimensions.values()) and len(set(dimensions.values())) == len(dimensions),
          'Dimension column names must be distinct nonempty strings')
    profiles = {}
    for profile in config['profiles']:
        key = (profile['market'], profile['version'])
        check(all(text(v) for v in key) and key not in profiles, 'Missing or duplicate market/version profile')
        checks = index(profile['checks'], 'id')
        check(bool(checks), 'Empty checks in profile')
        for spec in checks.values():
            kind = spec['kind']
            check(kind in ROLES and set(spec['roles']) == set(ROLES[kind]), 'Incorrect roles: ' + spec['id'])
            seen_questions = set()
            for role, domain in ROLES[kind].items():
                binding = spec['roles'][role]
                qs = binding['questions']
                check(isinstance(qs, list) and qs and all(text(q) for q in qs)
                      and len(set(qs)) == len(qs) and not seen_questions.intersection(qs),
                      'Ambiguous question binding: ' + spec['id'])
                seen_questions.update(qs)
                shared = binding.get('shared', [])
                check(isinstance(shared, list) and len(set(shared)) == len(shared)
                      and set(shared) <= set(EXTRA) and (not shared or (kind, role) == ('traditional_ai', 'branch')),
                      'Only an explicitly broad traditional branch can share brand/medium')
                codes = binding.get('codes', {})
                check(isinstance(codes, dict) and (set(codes) == set(domain)), 'Incomplete code domain: ' + role)
                decoded = {}
                for label, values in codes.items():
                    check(isinstance(values, list) and all(text(v) for v in values), 'Invalid codes: ' + role)
                    for v in values:
                        check(v not in decoded, 'Code assigned twice: ' + role + '/' + v)
                        decoded[v] = label
                binding['_decode'] = decoded
        profiles[key] = checks
    check(bool(profiles), 'At least one profile is required')
    return dimensions, profiles


def parse_annotations(notes, rows):
    result = {}
    for a in notes:
        required(a, ('response_id', 'tag', 'quote'))
        rid = a['response_id']
        check(rid in rows and rid not in result, 'Unknown or duplicate annotation target: ' + rid)
        check(a['quote'] in rows[rid]['answer_text'], 'Annotation quote differs from source at ' + rid)
        check(a['tag'] in set.union(*TAGS.values()), 'Unknown annotation tag: ' + a['tag'])
        result[rid] = {'tag': a['tag'], 'quote': a['quote']}
    return result


def subscription(values, tags):
    if not values['reason'].strip():
        return 'not_applicable', '没有增减理由原文；另核实际是否抽中该方向。'
    if values['direction'] == 'same':
        return 'needs_review', '已填增减理由、变化选择却为持平，核对程序抽题与实际方向。'
    claim = tags.get('reason')
    if not claim or claim == 'unclear':
        return 'needs_review', '阅读同品牌增减原文，区分本人当期付费、产品价格及以前试用。'
    if (claim == 'current_paid' and values['membership'] != 'current') or (
            claim == 'current_unpaid' and values['membership'] == 'current'):
        return 'candidate', '本人当期付费陈述与同品牌当期会员选项相反，核实是否个人、代付或组织席位。'
    return 'no_candidate', '本条原文注记与会员选择可相容。'


def traditional_ai(values, tags):
    if values['branch'] != 'traditional':
        return 'not_applicable', '此人未进入纯传统分支。'
    tool = tags.get('tool')
    if tool == 'used_ai_here':
        return 'candidate', '纯传统分支与本人明确描述的本次AI操作相冲突。'
    if tool in {'ordinary_manual_action', 'name_only'}:
        return 'no_candidate', '现有实操证据仅支持普通手工功能或提及名称。'
    if tool != 'used_tool_here':
        return 'needs_review', '核实受访者本人是否用该工具做过所述作品及具体步骤。'
    if values['recognition'] != 'agree':
        return 'needs_review', '已说明实际使用；还需区分工具自带手动功能与本人AI认知。'
    if tags.get('attribution') == 'recognizes_ai':
        return 'candidate', '纯传统、本人实际用该品牌、同品牌AI认同与解释同时出现；核本次操作和手工反例。'
    return 'needs_review', '本人使用且认同该品牌属AI，开放解释缺失、未读或含混。'


def awareness_route(values, tags):
    if values['prior'] != 'recognized' or values['later'] != 'omitted':
        return 'no_candidate', '两项选择没有形成前认知、后漏选组合。'
    if values['route'] == 'exempt':
        return 'not_applicable', '该对象在本次另有合法豁免。'
    if values['followup'].strip():
        return 'needs_review', '前后认知不同，已有后续原答；核实展示归属与指标可用性。'
    if values['route'] == 'skipped_by_choice':
        return 'candidate', '同口径前已认知、后漏选，路由证据表明该选择导致品牌追问未采。'
    return 'needs_review', '前后选择不同且追问为空，实际显示记录无法证明是漏选造成。'


def completion(values, tags):
    if values['route'] == 'exempt':
        if values['status'] == 'incomplete':
            return 'needs_review', '记录同时写未完成和合法跳过，核程序及备注。'
        return 'not_applicable', '有已核实的合法跳过记录。'
    if values['status'] == 'incomplete':
        return 'candidate', '本次应完成的环节有明确未完成状态，按本项目硬规则及后续补完记录判断。'
    if values['status'] == 'conditional_end':
        return 'needs_review', '必答环节条件结束，核筛选资格与实际停止原因。'
    return 'no_candidate', '已完成状态只支持本项完成性。'


JUDGES = {'subscription': subscription, 'traditional_ai': traditional_ai,
          'awareness_route': awareness_route, 'completion': completion}


def make_card(spec, case_id, context, role_rows, annotations):
    evidence = {}
    gaps = []
    values = {}
    tags = {}
    for role, binding in spec['roles'].items():
        selected = role_rows[role]
        evidence[role] = [{k: r[k] for k in ('response_id', 'source_ref', 'question_id', 'answer_text')}
                          for r in selected]
        if len(selected) != 1:
            gaps.append(role + (' missing' if not selected else ' ambiguous'))
            continue
        row = selected[0]
        value = row['answer_text']
        note = annotations.get(row['response_id'])
        if note:
            check(note['tag'] in TAGS.get(role, ()), 'Annotation tag does not apply to role: ' + role)
            evidence[role][0]['annotation'] = note
            tags[role] = note['tag']
        if ROLES[spec['kind']][role]:
            value = binding['_decode'].get(value)
            if value is None:
                gaps.append(role + ' unknown_code')
        values[role] = value
    kind = spec['kind']
    # An explicitly documented AI action and the respondent's branch already establish
    # this narrower signal even when their separate attribution was never sampled.
    specific_ai_action = (kind == 'traditional_ai' and values.get('branch') == 'traditional'
                          and tags.get('tool') == 'used_ai_here')
    if gaps and not specific_ai_action:
        status, why = 'not_evaluable', '需补映射、核实原格或消除多义绑定。'
    else:
        status, why = JUDGES[kind](values, tags)
    return dict(case_id=case_id, check_id=spec['id'], kind=spec['kind'], context=context,
                status=status, explanation=why, gaps=gaps, evidence=evidence)


def build(data, config, annotations):
    dimensions, profiles = parse_config(config)
    rows = index(data['records'], 'response_id')
    notes = parse_annotations(annotations, rows)
    by_case = defaultdict(list)
    scopes = data['case_scope']
    check(all(s in ('history', 'new', 'changed') for s in scopes.values()), 'Invalid case scope')
    for row in rows.values():
        required(row, REQUIRED, allow_empty={'answer_text'})
        check(row['respondent_key'] in scopes, 'Row outside case scope')
        by_case[row['respondent_key']].append(row)
    cards, coverage = [], []
    used_notes = set()
    for case_id, scope in sorted(scopes.items()):
        if scope == 'history':
            continue
        groups = defaultdict(list)
        for row in by_case.get(case_id, ()):
            key = tuple(row.get(dimensions[k]) for k in BASE[:2])
            if key not in profiles:
                coverage.append(dict(case_id=case_id, source_ref=row['source_ref'], status='unmapped_profile'))
            else:
                groups[key].append(row)
        if not by_case.get(case_id):
            coverage.append(dict(case_id=case_id, status='no_records'))
        for profile, members in groups.items():
            for spec in profiles[profile].values():
                roles = ROLES[spec['kind']]
                anchor = next(iter(roles))
                axes = BASE if spec['kind'] == 'completion' else BASE + EXTRA
                indices = {}
                for role in roles:
                    binding = spec['roles'][role]
                    keys = [k for k in axes if k not in binding.get('shared', [])]
                    idx = defaultdict(list)
                    for r in members:
                        if r['question_id'] not in binding['questions']:
                            continue
                        values = tuple(r.get(dimensions[k]) for k in keys)
                        if all(text(value) for value in values):
                            idx[values].append(r)
                        else:
                            coverage.append(dict(case_id=case_id, check_id=spec['id'], role=role,
                                                 source_ref=r['source_ref'], status='missing_context'))
                    indices[role] = (keys, idx)
                if not indices[anchor][1]:
                    coverage.append(dict(case_id=case_id, profile=list(profile), check_id=spec['id'],
                                         status='no_mapped_anchor'))
                for values in sorted(indices[anchor][1]):
                    context = dict(zip(axes, values))
                    matches = {role: idx.get(tuple(context[k] for k in keys), [])
                               for role, (keys, idx) in indices.items()}
                    card = make_card(spec, case_id, context, matches, notes)
                    cards.append(card)
                    used_notes.update(v['response_id'] for ev in card['evidence'].values() for v in ev if 'annotation' in v)
    return dict(cards=cards, status_counts=dict(Counter(c['status'] for c in cards)),
                coverage=coverage, unused_annotation_ids=sorted(notes.keys()-used_notes))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for arg in ('prepared', 'mapping', 'output'):
        cli.add_argument(arg, type=Path)
    cli.add_argument('--annotations', type=Path)
    cli.add_argument('--screen', type=Path, help='Include candidates from survey_qc.py screen for this exact input')
    args = cli.parse_args()
    try:
        report = build(read_json(args.prepared), read_json(args.mapping),
                       read_json(args.annotations) if args.annotations else [])
        report['prepared_sha256'] = digest(args.prepared)
        report['mapping_sha256'] = digest(args.mapping)
        report['annotations_sha256'] = digest(args.annotations) if args.annotations else None
        report['candidates'] = []
        for c in report['cards']:
            if c['status'] in ('candidate', 'needs_review', 'not_evaluable'):
                key = {k:c[k] for k in ('case_id', 'check_id', 'context')}
                report['candidates'].append(dict(candidate_id='cross-'+fingerprint(key)[:24], kind=c['kind'],
                    review='not_assessed', members=[v['response_id'] for ev in c['evidence'].values() for v in ev]))
        if args.screen:
            previous = read_json(args.screen)
            check(previous['prepared_sha256'] == report['prepared_sha256'], 'Screen belongs to another prepared file')
            report['candidates'] = previous['candidates'] + report['candidates']
            index(report['candidates'], 'candidate_id')
            report['included_screen_sha256'] = digest(args.screen)
        encoded = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)+'\n'
        with args.output.open('x', encoding='utf-8') as target:
            target.write(encoded)
    except (OSError, ValueError, KeyError, TypeError) as e:
        cli.exit(2, f'{e}\n')


if __name__ == '__main__':
    main()
