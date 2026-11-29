#!/usr/bin/env python3
"""Check a declared QC delivery ledger, not the correctness of QC decisions.

Usage: python check_delivery.py INPUT.json REPORT.json
No network, input mutation, implicit passing decisions, or output overwriting.
Exit 0: ready / ready_with_pending; exit 2: not_ready or an IO/JSON error.

Required top-level fields:
  run_id, input_sha256 (source fingerprint, 64 hex), rule_version, scope;
  source_case_ids, expected_unit_ids, expected_candidate_ids,
  expected_check_names; units, candidates, decisions, required_checks;
  integrity_declarations with the three explicitly false flags below.
Expected registries must come from the frozen upstream manifest, not the filtered
output. References are nonempty opaque strings; their existence/content and the
honesty/completeness of declarations are NOT verified by this program.
"""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
import sys

UNIT_STATUSES = {'usable', 'unusable', 'review', 'not_assessable',
                 'not_applicable', 'not_assessed'}
DECISIONS = {'retain', 'exclude', 'review', 'not_assessable'}
DECLARATIONS = ('fixed_exclusion_count', 'default_unreviewed_as_usable',
                'group_source_only_decision')


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'Duplicate JSON object key: {key}')
        result[key] = value
    return result


def reject_constant(value):
    raise ValueError(f'Non-finite JSON number: {value}')


def finite_float(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f'Non-finite JSON number: {value}')
    return number


def check_delivery(data):
    """Return a JSON-serializable process report; never change input data."""
    errors = []
    pending = Counter({'units': 0, 'candidates': 0, 'cases': 0})
    counts = {'units': Counter(), 'candidates': Counter(), 'decisions': Counter()}

    def fail(code, path, message):
        errors.append({'code': code, 'path': path, 'message': message})

    def text_field(obj, key, path):
        if not nonempty(obj.get(key)):
            fail('missing_reference_or_explanation', f'{path}.{key}',
                 'A nonempty string is required; no default is inferred.')

    def id_list(value, path, allow_empty=False):
        if not isinstance(value, list):
            fail('invalid_registry', path, 'Expected a list of unique string IDs.')
            return set()
        if not value and not allow_empty:
            fail('empty_registry', path, 'Registry must not be empty.')
        ids = set()
        for i, key in enumerate(value):
            if not nonempty(key) or key.strip() != key:
                fail('invalid_id', f'{path}[{i}]', 'ID must be a nonempty trimmed string.')
            elif key in ids:
                fail('duplicate_id', f'{path}[{i}]', f'Duplicate ID: {key}')
            else:
                ids.add(key)
        return ids

    def refs(obj, key, path, required=True):
        val = obj.get(key)
        if not isinstance(val, list) or any(not nonempty(x) for x in val):
            fail('invalid_references', f'{path}.{key}', 'Expected a list of reference strings.')
        elif required and not val:
            fail('missing_reference_or_explanation', f'{path}.{key}', 'Evidence references are required.')

    def records(name, id_key, expected):
        val = data.get(name)
        if not isinstance(val, list):
            fail('invalid_records', name, 'Expected an explicit list.')
            val = []
        seen = set()
        valid = []
        for i, record in enumerate(val):
            path = f'{name}[{i}]'
            if not isinstance(record, dict):
                fail('invalid_record', path, 'Expected an object.')
                continue
            key = record.get(id_key)
            if not nonempty(key) or key.strip() != key:
                fail('invalid_id', f'{path}.{id_key}', 'Expected a nonempty trimmed string ID.')
                continue
            if key in seen:
                fail('duplicate_id', f'{path}.{id_key}', f'Duplicate ID: {key}')
            seen.add(key)
            if key not in expected:
                fail('unknown_id', f'{path}.{id_key}', f'ID absent from source registry: {key}')
            valid.append((path, record))
        for missing in sorted(expected - seen):
            fail('missing_record', name, f'Expected record is missing: {missing}')
        return valid

    if not isinstance(data, dict):
        fail('invalid_document', '$', 'Input must be a JSON object.')
        data = {}
    for key in ('run_id', 'rule_version', 'scope'):
        text_field(data, key, '$')
    fingerprint = data.get('input_sha256')
    if not isinstance(fingerprint, str) or not re.fullmatch(r'[0-9a-fA-F]{64}', fingerprint):
        fail('invalid_fingerprint', 'input_sha256', 'Expected a 64-hex source fingerprint.')

    case_ids = id_list(data.get('source_case_ids'), 'source_case_ids')
    unit_ids = id_list(data.get('expected_unit_ids'), 'expected_unit_ids')
    candidate_ids = id_list(data.get('expected_candidate_ids'), 'expected_candidate_ids', True)
    check_names = id_list(data.get('expected_check_names'), 'expected_check_names')
    represented_cases = set()
    for path, unit in records('units', 'unit_id', unit_ids):
        cid = unit.get('case_id')
        if not isinstance(cid, str) or cid not in case_ids:
            fail('unknown_case', f'{path}.case_id', 'Unit must belong to a source case.')
        else:
            represented_cases.add(cid)
        status = unit.get('status')
        if not isinstance(status, str) or status not in UNIT_STATUSES:
            fail('invalid_status', f'{path}.status', 'Explicit unit status is required.')
            continue
        counts['units'][status] += 1
        text_field(unit, 'source_ref', path)
        if status == 'not_assessed':
            fail('unassessed_unit', path, 'An unreviewed unit cannot pass delivery checks.')
            continue
        text_field(unit, 'review_record_ref', path)
        if status != 'not_assessable':
            text_field(unit, 'context_ref', path)
        if status in {'review', 'not_assessable'}:
            pending['units'] += 1
            for key in ('missing_evidence', 'next_action'):
                text_field(unit, key, path)
        if status == 'not_applicable':
            text_field(unit, 'reason', path)
    for cid in sorted(case_ids - represented_cases):
        fail('unrepresented_case', 'units', f'No scoped unit represents case: {cid}')

    for path, candidate in records('candidates', 'candidate_id', candidate_ids):
        members = id_list(candidate.get('case_ids'), f'{path}.case_ids')
        for cid in sorted(members - case_ids):
            fail('unknown_case', f'{path}.case_ids', f'Unknown candidate member: {cid}')
        status = candidate.get('status')
        if status not in ('closed', 'pending', 'not_assessed'):
            fail('invalid_status', f'{path}.status', 'Explicit candidate status is required.')
            continue
        counts['candidates'][status] += 1
        refs(candidate, 'evidence_refs', path, required=status == 'closed')
        if status == 'not_assessed':
            fail('unassessed_candidate', path, 'A generated candidate has not been reviewed.')
        elif status == 'pending':
            pending['candidates'] += 1
            for key in ('missing_evidence', 'next_action', 'closure_condition'):
                text_field(candidate, key, path)
        else:
            text_field(candidate, 'decision_record_ref', path)
            # A shared group label is not evidence of per-member resolution.
            if len(members) > 1:
                member_refs = candidate.get('case_resolution_refs')
                if not isinstance(member_refs, dict):
                    fail('group_resolution_missing', path, 'Closed groups require case_resolution_refs for every member.')
                else:
                    if set(member_refs) != members:
                        fail('group_resolution_coverage', f'{path}.case_resolution_refs', 'Resolution keys must exactly equal group membership.')
                    for cid, value in member_refs.items():
                        if not nonempty(value):
                            fail('group_resolution_missing', f'{path}.case_resolution_refs.{cid}', 'A nonempty per-member resolution reference is required.')

    for path, decision in records('decisions', 'case_id', case_ids):
        status = decision.get('decision')
        if not isinstance(status, str) or status not in DECISIONS:
            fail('invalid_status', f'{path}.decision', 'Explicit case disposition is required.')
            continue
        counts['decisions'][status] += 1
        refs(decision, 'basis_refs', path)
        text_field(decision, 'review_record_ref', path)
        if status in {'review', 'not_assessable'}:
            pending['cases'] += 1
            for key in ('missing_evidence', 'next_action', 'closure_condition'):
                text_field(decision, key, path)

    for path, check in records('required_checks', 'name', check_names):
        status = check.get('status')
        if status == 'completed':
            text_field(check, 'evidence_ref', path)
        elif status == 'not_applicable':
            text_field(check, 'reason', path)
            text_field(check, 'evidence_ref', path)
        else:
            fail('required_check_incomplete', path, 'A required check is missing or not completed.')

    declarations = data.get('integrity_declarations')
    if not isinstance(declarations, dict):
        fail('missing_declarations', 'integrity_declarations', 'Explicit integrity declarations are required.')
        declarations = {}
    for key in DECLARATIONS:
        if declarations.get(key) is not False:
            fail('unsafe_or_missing_declaration', f'integrity_declarations.{key}',
                 'Must explicitly be JSON false; the program does not audit implementation honesty.')
    ready = not errors
    status = 'not_ready' if errors else 'ready_with_pending' if sum(pending.values()) else 'ready'
    return {
        'kind': 'qc_delivery_process_check',
        'checker_version': '1.0.0',
        'run_id': data.get('run_id') if isinstance(data.get('run_id'), str) else None,
        'rule_version': data.get('rule_version') if isinstance(data.get('rule_version'), str) else None,
        'scope': data.get('scope') if isinstance(data.get('scope'), str) else None,
        'declared_input_sha256': fingerprint if isinstance(fingerprint, str) else None,
        'status': status,
        'delivery_ready': ready,
        'final_decisions_complete': ready and not sum(pending.values()),
        'process_integrity_only': True,
        'semantic_accuracy_verified': False,
        'reference_contents_verified': False,
        'implementation_audited': False,
        'pending_counts': dict(pending),
        'registered_counts': {'cases': len(case_ids), 'units': len(unit_ids),
                              'candidates': len(candidate_ids), 'required_checks': len(check_names)},
        'declared_status_counts': {k: dict(v) for k, v in counts.items()},
        'errors': errors,
        'limitations': [
            'Checks only declared registry coverage, explicit states, required references and pending-action fields.',
            'Cannot detect omitted semantic anomalies, an incomplete upstream manifest, fabricated reading or incorrect judgments.',
            'References and source fingerprint are recorded, not resolved against source files.',
            'Integrity declarations are self-reports; fixed quotas or unsafe implementation can be hidden by false declarations.',
            'ready means ledger checks passed; ready_with_pending must retain all unresolved items and is not complete final QC.',
            'Neither status verifies semantic accuracy, AI origin, independent human adjudication or that retained cases are error-free.'
        ]
    }


def write_report(input_path, output_path):
    """Write once, with exact input-file hash. Return report even when not ready."""
    raw = Path(input_path).read_bytes()
    try:
        data = json.loads(raw, object_pairs_hook=strict_object,
                          parse_constant=reject_constant, parse_float=finite_float)
    except (ValueError, UnicodeDecodeError) as exc:
        report = check_delivery(None)
        report['errors'].insert(0, {'code': 'invalid_json', 'path': '$', 'message': str(exc)})
    else:
        report = check_delivery(data)
    report['input_document_sha256'] = hashlib.sha256(raw).hexdigest()
    # No overwriting even if the output is the same path as the source.
    with Path(output_path).open('x', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write('\n')
    return report


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('input', type=Path)
    ap.add_argument('report', type=Path)
    args = ap.parse_args()
    try:
        result = write_report(args.input, args.report)
    except (OSError, ValueError, TypeError) as exc:
        print(f'Cannot write QC delivery report: {exc}', file=sys.stderr)
        return 2
    print(json.dumps({'status': result['status'], 'error_count': len(result['errors']),
                      'pending_counts': result['pending_counts'],
                      'semantic_accuracy_verified': False}, ensure_ascii=False))
    return 0 if result['delivery_ready'] else 2


if __name__ == '__main__':
    sys.exit(main())
