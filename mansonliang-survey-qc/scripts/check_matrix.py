#!/usr/bin/env python3
"""Audit repeated matrix choices for one respondent and one routed object roster at a time."""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from check_cross_questions import check, read_json, text
from survey_qc import digest

PROFILE_KEY = ('market', 'version', 'matrix_id')
CASE_KEY = PROFILE_KEY + ('case_id', 'wave', 'period')


def key(row, fields):
    parts = tuple(row.get(k) for k in fields)
    check(all(text(v) for v in parts), 'Missing identifier in ' + ', '.join(fields))
    return parts


def codes(items, label):
    check(isinstance(items, list) and all(text(x) for x in items), 'Expected a list of exact string codes: '+label)
    check(len(set(items)) == len(items), 'Duplicate code in '+label)
    return items


def ordered(items, mode):
    return tuple(items if mode == 'ranked' else sorted(items))


def validate(spec):
    mode = spec['selection_mode']
    check(mode in ('single', 'multi', 'ranked'), 'Unknown selection_mode')
    minimum, fraction = spec['min_objects'], spec['min_fraction']
    check(type(minimum) is int and minimum >= 2, 'min_objects must be an integer of at least two')
    check(type(fraction) in (int,float) and 0.5 < fraction <= 1, 'min_fraction must be greater than half and at most one')
    allowed = codes(spec['option_codes'], 'option_codes')
    check(bool(allowed), 'At least one option code required')
    vis = spec['display_codes']
    check(isinstance(vis,dict) and vis and all(text(k) and v in ('shown','hidden','unknown') for k,v in vis.items()), 'Invalid display_codes')
    for pattern in spec['allowed_patterns']:
        check(codes(pattern,'allowed_patterns') and set(pattern)<=set(allowed), 'Unknown or empty allowed pattern')
        check(mode != 'single' or len(pattern)==1, 'Expected a single allowed option')


def inspect_case(case, spec):
    roster = codes(case['expected_objects'],'expected_objects')
    check(text(case.get('roster_ref')), 'An independently derived object roster needs its source reference')
    check(isinstance(case['rows'],list), 'rows must be a list')
    result = {k:case[k] for k in CASE_KEY}
    result.update(roster_ref=case['roster_ref'], expected_objects=roster, gaps=[], hidden_objects=[],
                  evidence=[], patterns=[], displayed_answered=0)
    gaps=result['gaps']
    if spec is None:
        result.update(status='not_evaluable');gaps.append('unmapped_profile');return result
    mode=spec['selection_mode']
    groups=defaultdict(list)
    seen_refs=set()
    for row in case['rows']:
        obj=row['object']
        check(text(obj) and text(row.get('source_ref')), 'Object and source cell required')
        check(row['source_ref'] not in seen_refs, 'Duplicate source reference: '+row['source_ref'])
        seen_refs.add(row['source_ref'])
        groups[obj].append(row)
    for obj in sorted(set(groups)-set(roster)):
        gaps.append(obj+': outside object roster')
    seen_choices=defaultdict(list)
    alternatives=set()
    for obj in roster:
        rows=groups.get(obj,[])
        if not rows:
            gaps.append(obj+': missing row');continue
        status_set={spec['display_codes'].get(r['display'],'unknown') for r in rows}
        refs=[r['source_ref'] for r in rows]
        result['evidence'].append(dict(object=obj, rows=rows))
        if status_set=={'hidden'}:
            result['hidden_objects'].append(obj);continue
        if status_set!={'shown'}:
            gaps.append(obj+': unknown or inconsistent display');continue
        observed=[]
        for r in rows:
            opts=r.get('offered')
            choices=r.get('selected')
            if not isinstance(opts,list) or not opts or not isinstance(choices,list) or not choices:
                gaps.append(obj+': displayed but missing options or answer at '+r['source_ref']);continue
            codes(opts,'offered'); codes(choices,'selected')
            if (set(opts)-set(spec['option_codes']) or set(choices)-set(opts) or
                    (mode=='single' and len(choices)!=1)):
                gaps.append(obj+': unknown/unavailable option or invalid single response at '+r['source_ref']);continue
            observed.append((tuple(sorted(opts)),ordered(choices,mode)))
        if len(observed)!=len(rows):
            continue
        if len(set(observed))!=1:
            gaps.append(obj+': duplicate object gives conflicting options or answers');continue
        available,pattern=observed[0];alternatives.add(available)
        seen_choices[pattern].append(dict(object=obj,source_refs=refs))
    n=sum(len(v) for v in seen_choices.values());result['displayed_answered']=n
    if len(alternatives)>1:gaps.append('displayed option sets differ across objects')
    if gaps:result.update(status='not_evaluable');return result
    if n<spec['min_objects']:
        result.update(status='below_minimum');return result
    if len(next(iter(alternatives)))==1:
        result.update(status='forced_choice');return result
    exceptions={ordered(p,mode) for p in spec['allowed_patterns']}
    for pattern,objects in sorted(seen_choices.items()):
        if len(objects)/n >= spec['min_fraction']:
            result['patterns'].append(dict(selection=list(pattern),objects=objects,matched=len(objects),
                        denominator=n,all_displayed_answered_same=len(objects)==n,allowed_by_profile=pattern in exceptions))
    if not result['patterns']:result['status']='no_candidate'
    elif any(not p['allowed_by_profile'] for p in result['patterns']):result['status']='candidate'
    else:result['status']='profile_exception'
    return result


def audit(data):
    profiles={}
    for spec in data['profiles']:
        k=key(spec,PROFILE_KEY);check(k not in profiles,'Duplicate matrix profile');validate(spec);profiles[k]=spec
    check(bool(profiles),'No profiles')
    seen=set();cards=[]
    for case in data['cases']:
        k=key(case,CASE_KEY);check(k not in seen,'Duplicate matrix instance');seen.add(k)
        cards.append(inspect_case(case,profiles.get(key(case,PROFILE_KEY))))
    return dict(cards=cards,status_counts=dict(Counter(c['status'] for c in cards)))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('input',type=Path);p.add_argument('output',type=Path)
    args=p.parse_args()
    try:
        result=audit(read_json(args.input));result['input_sha256']=digest(args.input)
        with args.output.open('x',encoding='utf-8') as f:
            json.dump(result,f,ensure_ascii=False,indent=2,allow_nan=False);f.write('\n')
    except (OSError,KeyError,TypeError,ValueError) as e:p.exit(2,f'{e}\n')


if __name__=='__main__':main()
