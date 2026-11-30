import json
import sys
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from project_memory import history,remember
from review_cycle import exercise,waves
from survey_qc import fingerprint

class CycleTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)

    def file(self,name,data):
        p=self.root/name
        p.write_text(json.dumps(data))
        return p

    def snap(self,name,choices,source='input'):
        d=dict(version=name,prepared_sha256=source,decisions=[dict(case_id=k,decision=v) for k,v in choices.items()])
        d['snapshot_sha256']=fingerprint(d)
        return self.file(name,d)

    def test_paired_errors_and_unlabelled(self):
        a=self.snap('first',{'a':'retain','b':'retain','c':'review'})
        b=self.snap('second',{'a':'exclude','b':'exclude','c':'review'})
        r=self.file('feedback',[dict(case_id='a',reference_decision='exclude',source='final-a'),
                                dict(case_id='b',reference_decision='retain',source='final-b')])
        g=self.file('strata',[dict(case_id=k,stratum=v) for k,v in [('a','semantic'),('b','semantic'),('c','unseen')]])
        args=Namespace(baseline=a,revised=b,reference=r,strata=g)
        result=waves(args)
        self.assertEqual(result['unlabelled_cases'],['c'])
        self.assertEqual(result['overall']['revised']['direct_exclusion_precision']['value'],.5)
        self.assertEqual(len(result['overall']['transitions']),2)
        self.assertIsNone(result['by_stratum']['unseen']['baseline'])
        args.revised=self.snap('other',{'a':'exclude'},'x')
        with self.assertRaises(ValueError):waves(args)

    def test_only_full_exercise(self):
        args=Namespace(key=self.file('key',[dict(case_id='s',decision='retain')]),
                       predictions=self.file('guess',[dict(case_id='s',decision='exclude',reason='example')]))
        self.assertEqual(exercise(args)['decision_matches'],0)
        args.predictions=self.file('empty',[])
        with self.assertRaises(ValueError):exercise(args)

    def test_memory_revision_and_isolation(self):
        note=json.loads((Path(__file__).resolve().parents[1]/'assets/lesson-example.json').read_text())
        sha=remember(self.root,note)
        self.assertEqual(remember(self.root,note),sha)
        self.assertFalse(history(self.root,'other'))
        stale=dict(note,status='retired')
        with self.assertRaises(ValueError):remember(self.root,stale)
        latest=dict(note,revision=2,previous_sha256=sha,status='retired')
        remember(self.root,latest)
        self.assertEqual(history(self.root,note['project'])[note['lesson_id']],latest)
        with self.assertRaises(ValueError):remember(self.root,dict(note,project='../escape'))

if __name__=='__main__':
    unittest.main()
