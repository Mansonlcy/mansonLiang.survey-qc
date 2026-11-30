"""Grade a synthetic exercise or compare two frozen versions on the same real cases."""
import argparse
import json
from collections import Counter
from pathlib import Path

from compare_reference import compare
from survey_qc import DECISIONS, digest, fingerprint, index, read, required, table


def exercise(args):
    key = index(table(args.key, 'answers'), 'case_id')
    submitted = index(table(args.predictions, 'decisions'), 'case_id')
    if not key or key.keys() != submitted.keys():
        raise ValueError('Submit exactly one decision for every exercise case.')
    mismatches = []
    for case, answer in key.items():
        actual = submitted[case]
        required(actual, ('decision', 'reason'))
        if answer['decision'] not in DECISIONS or actual['decision'] not in DECISIONS:
            raise ValueError('Invalid decision in exercise: ' + case)
        if actual['decision'] != answer['decision']:
            mismatches.append({'case_id': case, 'submitted': actual['decision'],
                               'reference': answer['decision']})
    return {'kind': 'synthetic_exercise', 'cases': len(key),
            'decision_matches': len(key) - len(mismatches), 'mismatches': mismatches,
            'semantic_reasons_graded': False, 'predictions_sha256': digest(args.predictions),
            'key_sha256': digest(args.key)}


def snapshot(path):
    data = read(path)
    if data.pop('snapshot_sha256', None) != fingerprint(data):
        raise ValueError('Snapshot checksum mismatch: ' + path.name)
    decisions = index(data['decisions'], 'case_id')
    if not decisions or any(z.get('decision') not in DECISIONS for z in decisions.values()):
        raise ValueError('Missing or invalid frozen decisions.')
    return data, decisions


def metrics(cases, source, field):
    if not cases:
        return None
    pairs = [dict(case_id=r['case_id'], reference_decision=r['reference'],
                  prior_decision=r[field]) for r in cases]
    report = compare(dict(cases=pairs, reference_status='researcher_provided', reference_source=source))
    fields = ('matrix', 'direct_exclusion_recall', 'direct_exclusion_precision',
              'conditional_reference_agreement','relative_false_retention','relative_false_exclusion',
              'reference_exclusions_pending','binary_decision_coverage')
    return {k: report[k] for k in fields}


def waves(args):
    before, first = snapshot(args.baseline)
    after, second = snapshot(args.revised)
    if before['prepared_sha256'] != after['prepared_sha256'] or first.keys() != second.keys():
        raise ValueError('Versions must cover exactly the same prepared input and cases.')
    refs = index(table(args.reference, 'cases'), 'case_id')
    if not refs or refs.keys() - first.keys():
        raise ValueError('Reference must contain finalized cases in this wave.')
    groups = index(table(args.strata, 'cases'), 'case_id') if args.strata else {}
    if args.strata and groups.keys() != first.keys():
        raise ValueError('Provide one stratum for every frozen case, including unlabelled cases.')
    for row in groups.values():
        required(row, ('stratum',))
    rows = []
    for case, r in refs.items():
        required(r, ('reference_decision', 'source'))
        if r['reference_decision'] not in ('retain', 'exclude'):
            raise ValueError('Reference must explicitly say retain or exclude: ' + case)
        rows.append(dict(case_id=case, reference=r['reference_decision'], baseline=first[case]['decision'],
                         revised=second[case]['decision'], source=r['source'],
                         stratum=groups[case]['stratum'] if groups else 'all'))
    def section(items, total):
        changed = [r for r in items if r['baseline'] != r['revised']]
        transitions = Counter((r['reference'],r['baseline'],r['revised']) for r in changed)
        return dict(frozen_cases=total, labelled_cases=len(items),
                    baseline=metrics(items,args.reference.name,'baseline'),
                    revised=metrics(items,args.reference.name,'revised'),
                    transitions=[dict(reference=a,before=b,after=c,n=n)
                                 for (a,b,c),n in sorted(transitions.items())])
    counts = Counter(r['stratum'] for r in groups.values())
    return dict(kind='paired_wave_review', baseline_version=before['version'], revised_version=after['version'],
                baseline_sha256=digest(args.baseline),revised_sha256=digest(args.revised),
                reference_sha256=digest(args.reference), strata_sha256=digest(args.strata) if args.strata else None,
                overall=section(rows,len(first)),
                by_stratum={s:section([r for r in rows if r['stratum']==s],counts[s]) for s in sorted(counts)},
                unlabelled_cases=sorted(first.keys()-refs.keys()),
                cases=[r for r in rows if r['baseline']!=r['reference'] or r['revised']!=r['reference']],
                independent_performance_verified=False)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest='command',required=True)
    a = sub.add_parser('exercise')
    a.add_argument('predictions',type=Path)
    a.add_argument('key',type=Path)
    b = sub.add_parser('compare-waves')
    for field in ('baseline','revised','reference'):
        b.add_argument(field,type=Path)
    b.add_argument('--strata',type=Path)
    for parser in (a,b):
        parser.add_argument('output',type=Path)
    args=cli.parse_args()
    try:
        report=exercise(args) if args.command=='exercise' else waves(args)
        with args.output.open('x',encoding='utf-8') as stream:
            json.dump(report,stream,ensure_ascii=False,indent=2,allow_nan=False)
    except (ValueError, OSError, KeyError, TypeError) as err:
        cli.exit(2, str(err)+'\n')


if __name__=='__main__':
    main()
