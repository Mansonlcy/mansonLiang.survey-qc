"""Synthetic per-person matrix evidence and routing tests."""
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from check_matrix import audit


class MatrixTests(unittest.TestCase):
    def setUp(self):
        self.data=json.loads((ROOT/'assets/matrix-example.json').read_text())
        self.profile=self.data['profiles'][0];self.first=self.data['cases'][0]
    def card(self):
        return audit(self.data)['cards'][0]
    def test_complete_repeated_multi(self):
        card=self.card();p=card['patterns'][0]
        self.assertEqual(card['status'],'candidate')
        self.assertEqual((p['matched'],p['denominator']),(3,3))
        self.assertTrue(p['all_displayed_answered_same'])
        self.assertEqual(card['hidden_objects'],['Dune'])
        self.assertEqual(len(p['objects'][0]['source_refs']),2)
    def test_permitted_straightline(self):
        self.assertEqual(audit(self.data)['cards'][1]['status'],'profile_exception')
    def test_excluded_structural_zero_and_true_explicit_zero(self):
        self.assertEqual(self.card()['status'],'candidate')
        self.profile['option_codes'].append('0')
        for r in self.first['rows']:
            if r['display']=='Y':r['offered'].append('0');r['selected']=['0']
        self.assertEqual(self.card()['patterns'][0]['selection'],['0'])
    def test_unanswered_visible_is_gap(self):
        self.assertEqual(audit(self.data)['cards'][3]['status'],'not_evaluable')
    def test_conflicting_duplicate(self):
        self.first['rows'][-1]['selected']=['bright']
        self.assertEqual(self.card()['status'],'not_evaluable')
    def test_mandatory_roster_and_unknown_display(self):
        self.first['expected_objects'].append('another')
        self.first['rows'][0]['display']='unknown-original'
        self.assertEqual(len(self.card()['gaps']),2)
    def test_denominator_only_distinct_objects(self):
        self.profile['min_objects']=4
        self.assertEqual(self.card()['status'],'below_minimum')
    def test_rank_order_matters(self):
        self.profile['selection_mode']='ranked'
        self.assertEqual(self.card()['status'],'no_candidate')
    def test_fraction_is_not_full_match(self):
        self.profile['min_fraction']=.65
        c=audit(self.data)['cards'][2]
        self.assertEqual(c['status'],'candidate');self.assertFalse(c['patterns'][0]['all_displayed_answered_same'])
    def test_noncomparable_options(self):
        self.first['rows'][1]['offered'].remove('bright')
        self.assertEqual(self.card()['status'],'not_evaluable')
    def test_single_forced_response(self):
        self.profile['selection_mode']='single'
        for r in self.first['rows']:
            if r['display']=='Y':r.update(offered=['bright'],selected=['bright'])
        self.assertEqual(self.card()['status'],'forced_choice')
    def test_unknown_profile(self):
        self.first['version']='another';self.assertEqual(self.card()['status'],'not_evaluable')
    def test_repeated_instance_rejected(self):
        self.data['cases'].append(copy.deepcopy(self.first))
        with self.assertRaisesRegex(ValueError,'Duplicate matrix instance'):self.card()
    def test_impossible_cutoff_rejected(self):
        self.profile['min_fraction']=1.01
        with self.assertRaisesRegex(ValueError,'min_fraction'):self.card()


if __name__=='__main__':unittest.main()
