"""Use only packaged fictional examples to test scope, binding, and semantic evidence."""
import copy
import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from check_cross_questions import build, read_json

A = ROOT / 'assets'


class CrossQuestions(unittest.TestCase):
    def setUp(self):
        with (A/'cross-answers.csv').open(encoding='utf-8', newline='') as src:
            self.rows = list(csv.DictReader(src))
        self.data = {'records': self.rows, 'case_scope': {'PINE-A':'new', 'PINE-B':'new'}}
        self.profile = read_json(A/'cross-mapping.json')
        self.notes = read_json(A/'cross-annotations.json')

    def report(self, annotations=None):
        return build(self.data, copy.deepcopy(self.profile), self.notes if annotations is None else annotations)

    def card(self, kind, case='PINE-A', annotations=None):
        return next(c for c in self.report(annotations)['cards'] if c['kind'] == kind and c['case_id'] == case)

    def one(self, q, case='PINE-A'):
        return next(r for r in self.rows if r['respondent_key']==case and r['question_id']==q)

    def test_four_candidates_and_valid_counterexamples(self):
        a = self.report()['cards']
        self.assertEqual(4,len([c for c in a if c['case_id']=='PINE-A' and c['status']=='candidate']))
        self.assertEqual(4,len([c for c in a if c['case_id']=='PINE-B' and c['status'] in {'no_candidate','not_applicable'}]))
        self.assertTrue(all(v['source_ref'] and v['response_id'] for c in a for vv in c['evidence'].values() for v in vv))

    def test_text_does_not_produce_semantic_label(self):
        self.assertEqual('needs_review',self.card('subscription',annotations=[])['status'])
        self.assertEqual('needs_review',self.card('traditional_ai',annotations=[])['status'])
        self.assertEqual('candidate',self.card('completion',annotations=[])['status'])

    def test_no_context_leak(self):
        for key in ('object','media','wave','window','market','form'):
            with self.subTest(key=key):
                row=self.one('plan');old=row[key];row[key]='another'
                self.assertEqual(['membership missing'],self.card('subscription')['gaps'])
                row[key]=old

    def test_no_case_leak(self):
        self.rows.remove(self.one('plan'));self.assertEqual('not_evaluable',self.card('subscription')['status'])

    def test_duplicate_matching_evidence(self):
        item=self.one('plan').copy();item['response_id']+='-another';self.rows.append(item)
        self.assertEqual(['membership ambiguous'],self.card('subscription')['gaps'])

    def test_empty_or_unknown_code(self):
        self.one('plan')['answer_text']='unmapped';self.assertEqual(['membership unknown_code'],self.card('subscription')['gaps'])
        self.one('plan')['answer_text']='';self.assertEqual('not_evaluable',self.card('subscription')['status'])

    def test_explicit_action_remains_visible_without_attribution(self):
        self.rows.remove(self.one('ai_note'));self.notes=[n for n in self.notes if n['response_id']!='PINE-A-ai_note']
        card=self.card('traditional_ai')
        self.assertEqual('candidate',card['status'])
        self.assertIn('attribution missing',card['gaps'])

    def test_named_tool_and_brand_attribution(self):
        tool=next(n for n in self.notes if n['response_id']=='PINE-A-action')
        tool['tag']='used_tool_here'
        self.assertEqual('candidate',self.card('traditional_ai')['status'])
        self.one('ai_scale')['answer_text']='neutral'
        self.assertEqual('needs_review',self.card('traditional_ai')['status'])
        tool['tag']='name_only'
        self.assertEqual('no_candidate',self.card('traditional_ai')['status'])

    def test_dictionary_error(self):
        spec=self.profile['profiles'][0]['checks'][0]['roles']['membership']['codes']
        spec['never'].append('P')
        with self.assertRaisesRegex(ValueError,'assigned twice'):self.report()

    def test_notes_have_exact_quotes_valid_roles(self):
        bad=copy.deepcopy(self.notes);bad[0]['quote']='not the source'
        with self.assertRaisesRegex(ValueError,'differs'):self.report(bad)
        bad=copy.deepcopy(self.notes);bad[0]['tag']='used_ai_here'
        with self.assertRaisesRegex(ValueError,'does not apply'):self.report(bad)

    def test_routing_distinction(self):
        self.one('impression_route')['answer_text']='shown';self.assertEqual('needs_review',self.card('awareness_route')['status'])
        self.one('session_status')['answer_text']='exit-rule';self.assertEqual('needs_review',self.card('completion')['status'])

    def test_ids_are_not_guessed(self):
        self.one('delta_note')['window']=''
        result=self.report()
        self.assertTrue(any(c['status']=='missing_context' and c['role']=='reason' for c in result['coverage']))
        self.assertFalse(any(c['case_id']=='PINE-A' and c['kind']=='subscription' for c in result['cards']))

    def test_person_without_text_is_accounted_for(self):
        self.data['case_scope']['PINE-C']='changed';self.assertIn({'case_id':'PINE-C','status':'no_records'},self.report()['coverage'])

    def test_prepare_cross_freeze_formats(self):
        with tempfile.TemporaryDirectory() as directory:
            d=Path(directory);prepared=d/'p.json';report=d/'sc.json'
            survey=str(ROOT/'scripts/survey_qc.py');cross=str(ROOT/'scripts/check_cross_questions.py')
            def cli(*args):return subprocess.run([sys.executable,'-B',*map(str,args)],check=True,capture_output=True)
            cli(survey,'prepare',A/'cross-answers.csv',prepared)
            cli(cross,prepared,A/'cross-mapping.json',report,'--annotations',A/'cross-annotations.json')
            sc=read_json(report);self.assertEqual(len(sc['candidates']),4)
            cli(survey,'screen',prepared,d/'other.json')
            cli(cross,prepared,A/'cross-mapping.json',d/'merged.json','--annotations',A/'cross-annotations.json','--screen',d/'other.json')
            self.assertEqual(len(read_json(d/'merged.json')['candidates']),4+len(read_json(d/'other.json')['candidates']))
            decisions=[dict(case_id=k,decision='review',reason='Pending review',evidence='synthetic exercise') for k in self.data['case_scope']]
            closures=[dict(candidate_id=v['candidate_id'],resolution='needs_evidence',reason='review open',evidence='training',next_action='reread') for v in sc['candidates']]
            for name,obj in [('d',decisions),('c',closures)]:(d/(name+'.json')).write_text(json.dumps(obj))
            cli(survey,'freeze',prepared,d/'d.json',d/'f.json','--version','test','--screen',report,'--closures',d/'c.json')
            self.assertEqual(len(read_json(d/'f.json')['candidate_review']['open']),4)


if __name__ == '__main__':
    unittest.main()
