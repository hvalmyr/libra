import sys
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'app'))
import server

class CatalogIdentityTests(unittest.TestCase):
    def test_move_identity_and_duplicate_fail_closed(self):
        prior=[{'id':'one','path':'old1','legacy':'a','hash':'h1'},{'id':'two','path':'old2','legacy':'b','hash':'h2'},{'id':'three','path':'old3','legacy':'c','hash':'h2'},{'id':'course','path':'oldcourse','legacy':'d','hash':None},{'id':'used','path':'current','legacy':'e','hash':'h5'}]
        prepared=[({'id':'new1'},None,'h1',None),({'id':'new2'},None,'h2',None),({'id':'d'},None,None,None),({'id':'new5'},None,'h5',None),({'id':'current'},None,'h5','used')]
        with patch.object(server.uuid,'uuid4',side_effect=['new-duplicate','new-copy']):
            result=server.assign_unmatched(prior,prepared,{'current'},{'used'})
        self.assertEqual([x[3] for x in result],['one','new-duplicate','course','new-copy','used'])
    def test_two_new_candidates_do_not_reuse_one_old_id(self):
        prior=[{'id':'old','path':'old','legacy':'a','hash':'shared'}]
        prepared=[({'id':'a'},None,'shared',None),({'id':'b'},None,'shared',None)]
        with patch.object(server.uuid,'uuid4',side_effect=['new-a','new-b']):
            self.assertEqual([x[3] for x in server.assign_unmatched(prior,prepared,set(),set())],['new-a','new-b'])
    def test_fifty_thousand_distinct_moves(self):
        n=50000
        prior=[{'id':str(i),'path':'old/'+str(i),'legacy':'legacy','hash':str(i)} for i in range(n)]
        prepared=[({'id':'new'},None,str(i),None) for i in range(n)]
        self.assertEqual([x[3] for x in server.assign_unmatched(prior,prepared,set(),set())],[str(i) for i in range(n)])
