"""Synthetic process-contract tests. These do not evaluate semantic QC accuracy."""
import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/check_delivery.py'
SPEC = importlib.util.spec_from_file_location('delivery_gate', SCRIPT)
GATE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(GATE)


def fixture(n=1):
    cases = [f'case-{i}' for i in range(n)]
    return {
        'run_id': 'synthetic-run', 'input_sha256': 'a' * 64,
        'rule_version': 'synthetic-v1', 'scope': 'Synthetic one-unit-per-case scope',
        'source_case_ids': cases, 'expected_unit_ids': [f'unit-{i}' for i in range(n)],
        'expected_candidate_ids': ['candidate-0'],
        'expected_check_names': ['context_binding', 'cross_sample'],
        'units': [{'unit_id': f'unit-{i}', 'case_id': c, 'status': 'usable',
                   'source_ref': f'source#{c}', 'context_ref': 'questionnaire#Q1',
                   'review_record_ref': f'review#{c}'} for i, c in enumerate(cases)],
        'candidates': [{'candidate_id': 'candidate-0', 'case_ids': [cases[0]],
                        'status': 'closed', 'evidence_refs': ['evidence#pair'],
                        'decision_record_ref': 'resolution#candidate-0'}],
        'decisions': [{'case_id': c, 'decision': 'retain',
                       'basis_refs': [f'review#{c}'], 'review_record_ref': f'final#{c}'}
                      for c in cases],
        'required_checks': [{'name': name, 'status': 'completed',
                             'evidence_ref': f'coverage#{name}'}
                            for name in ['context_binding', 'cross_sample']],
        'integrity_declarations': {key: False for key in GATE.DECLARATIONS}
    }


def unresolved(record):
    record.update(missing_evidence='Need routing log', next_action='Inspect routing log',
                  closure_condition='Resolve actual displayed question from log')


class DeliveryGateTests(unittest.TestCase):
    def blocked(self, data, code):
        report = GATE.check_delivery(data)
        self.assertEqual(report['status'], 'not_ready')
        self.assertFalse(report['delivery_ready'])
        self.assertIn(code, [e['code'] for e in report['errors']])
        return report

    def test_ready_is_not_semantic_accuracy_and_input_unchanged(self):
        data = fixture()
        before = copy.deepcopy(data)
        report = GATE.check_delivery(data)
        self.assertEqual(report['status'], 'ready')
        self.assertTrue(report['final_decisions_complete'])
        self.assertFalse(report['semantic_accuracy_verified'])
        self.assertFalse(report['implementation_audited'])
        self.assertFalse(report['reference_contents_verified'])
        self.assertEqual(data, before)

    def test_unreviewed_or_missing_status_does_not_become_usable(self):
        data = fixture()
        data['units'][0]['status'] = 'not_assessed'
        self.blocked(data, 'unassessed_unit')
        del data['units'][0]['status']
        self.blocked(data, 'invalid_status')

    def test_missing_duplicate_and_unknown_cases_rejected(self):
        for change, code in [
            (lambda d: d['decisions'].clear(), 'missing_record'),
            (lambda d: d['decisions'].append(copy.deepcopy(d['decisions'][0])), 'duplicate_id'),
            (lambda d: d['decisions'][0].update(case_id='alien'), 'unknown_id'),
            (lambda d: d['units'][0].update(case_id='alien'), 'unknown_case'),
            (lambda d: d['source_case_ids'].append('case-0'), 'duplicate_id'),
        ]:
            with self.subTest(code=code):
                data = fixture(); change(data); self.blocked(data, code)

    def test_expected_units_candidates_checks_cannot_disappear(self):
        for key in ['units', 'candidates', 'required_checks']:
            with self.subTest(key=key):
                data = fixture(); data[key].clear()
                self.blocked(data, 'missing_record')
        data = fixture(); data['expected_check_names'] = []
        self.blocked(data, 'empty_registry')

    def test_pending_without_specific_actions_is_blocked(self):
        for key, status_key, status in [('units', 'status', 'review'),
                                        ('candidates', 'status', 'pending'),
                                        ('decisions', 'decision', 'review')]:
            with self.subTest(key=key):
                data = fixture(); data[key][0][status_key] = status
                self.blocked(data, 'missing_reference_or_explanation')

    def test_pending_units_or_candidates_count_even_when_case_retained(self):
        for key, status_key, status in [('units', 'status', 'review'),
                                        ('units', 'status', 'not_assessable'),
                                        ('candidates', 'status', 'pending'),
                                        ('decisions', 'decision', 'review'),
                                        ('decisions', 'decision', 'not_assessable')]:
            with self.subTest(key=key, status=status):
                data = fixture(); data[key][0][status_key] = status
                unresolved(data[key][0])
                if key == 'units' and status == 'not_assessable':
                    del data[key][0]['context_ref']
                report = GATE.check_delivery(data)
                self.assertEqual(report['status'], 'ready_with_pending', report['errors'])
                self.assertTrue(report['delivery_ready'])
                self.assertFalse(report['final_decisions_complete'])
                self.assertFalse(report['semantic_accuracy_verified'])

    def test_unsafe_or_ambiguous_declarations_rejected(self):
        for key in GATE.DECLARATIONS:
            for value in [True, None, 0, 'false']:
                with self.subTest(key=key, value=value):
                    data = fixture(); data['integrity_declarations'][key] = value
                    self.blocked(data, 'unsafe_or_missing_declaration')

    def test_more_than_twelve_exclusions_are_not_capped(self):
        data = fixture(13)
        for d in data['decisions']: d['decision'] = 'exclude'
        report = GATE.check_delivery(data)
        self.assertEqual(report['status'], 'ready')
        self.assertEqual(report['declared_status_counts']['decisions'], {'exclude': 13})

    def test_local_unusable_does_not_automatically_exclude_respondent(self):
        data = fixture()
        data['units'][0]['status'] = 'unusable'
        report = GATE.check_delivery(data)
        self.assertEqual(report['status'], 'ready')
        self.assertEqual(report['declared_status_counts']['decisions'], {'retain': 1})
        self.assertEqual(data['decisions'][0]['decision'], 'retain')

    def test_closed_group_requires_each_member_resolution(self):
        data = fixture(2)
        candidate = data['candidates'][0]
        candidate['case_ids'] = data['source_case_ids'][:]
        self.blocked(data, 'group_resolution_missing')
        candidate['case_resolution_refs'] = {'case-0': 'case0-resolution'}
        self.blocked(data, 'group_resolution_coverage')
        candidate['case_resolution_refs']['case-1'] = 'case1-resolution'
        data['decisions'][1]['decision'] = 'exclude'
        self.assertEqual(GATE.check_delivery(data)['status'], 'ready')

    def test_incomplete_checks_missing_evidence_and_malformed_input(self):
        data = fixture(); data['required_checks'][0]['status'] = 'not_assessed'
        self.blocked(data, 'required_check_incomplete')
        data = fixture(); data['units'][0]['context_ref'] = ''
        self.blocked(data, 'missing_reference_or_explanation')
        data = fixture(); data['input_sha256'] = 'wrong'
        self.blocked(data, 'invalid_fingerprint')
        self.blocked([], 'invalid_document')
        data = fixture(); data['units'][0]['status'] = ['usable']
        self.blocked(data, 'invalid_status')

    def test_cli_writes_failure_reports_preserves_input_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            inp, out = Path(tmp) / 'input.json', Path(tmp) / 'report.json'
            data = fixture(); data['candidates'][0]['status'] = 'not_assessed'
            inp.write_text(json.dumps(data), encoding='utf-8')
            original = inp.read_bytes()
            result = subprocess.run([sys.executable, str(SCRIPT), str(inp), str(out)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 2, result.stderr)
            report = json.loads(out.read_text())
            self.assertEqual(report['status'], 'not_ready')
            self.assertIn('input_document_sha256', report)
            self.assertEqual(inp.read_bytes(), original)
            old = out.read_bytes()
            result = subprocess.run([sys.executable, str(SCRIPT), str(inp), str(out)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(out.read_bytes(), old)
            self.assertEqual(inp.read_bytes(), original)
            # Successful pending delivery must use exit 0 but never claim full final QC.
            inp.write_text(json.dumps(fixture()), encoding='utf-8')
            data = fixture(); data['units'][0]['status'] = 'review'; unresolved(data['units'][0])
            inp.write_text(json.dumps(data), encoding='utf-8')
            next_out = Path(tmp) / 'pending.json'
            result = subprocess.run([sys.executable, str(SCRIPT), str(inp), str(next_out)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(next_out.read_text())['status'], 'ready_with_pending')
            # Duplicate keys and non-finite JSON must produce explicit failure reports.
            for i, malformed in enumerate(['{"run_id":"a","run_id":"b"}',
                                            '{"scope":NaN}', '{"scope":1e999}', '{']):
                inp.write_text(malformed, encoding='utf-8')
                bad_out = Path(tmp) / f'malformed-{i}.json'
                report = GATE.write_report(inp, bad_out)
                self.assertEqual(report['status'], 'not_ready')
                self.assertEqual(report['errors'][0]['code'], 'invalid_json')


if __name__ == '__main__':
    unittest.main(verbosity=2)
