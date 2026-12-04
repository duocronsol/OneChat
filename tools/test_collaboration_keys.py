import pathlib
import sys
import unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.collaboration import keys

A,B,C = ('a'*64,'b'*64,'c'*64)

class Keys(unittest.TestCase):
    def test_pair_is_direction_independent(self):
        self.assertEqual(keys.dm_key(A,B),keys.dm_key(B,A))
        self.assertNotEqual(keys.dm_key(A,B),keys.dm_key(A,C))
    def test_roster_is_order_independent(self):
        self.assertEqual(keys.roster([A,B,C]),keys.roster([C,A,B]))
        self.assertNotEqual(keys.roster([A,B]),keys.roster([A,B,C]))
    def test_roster_rejects_invalid_members(self):
        for roster in ([A,A],[A],[A,3],[A,None],[A,'xyz'],[A]*33):
            with self.assertRaises(ValueError): keys.roster(roster)
    def test_nonce_is_scoped(self):
        nonce='1'*32
        self.assertNotEqual(keys.message_key(A,B,nonce),keys.message_key(C,B,nonce))
        self.assertNotEqual(keys.message_key(A,B,nonce),keys.message_key(A,C,nonce))
        with self.assertRaises(ValueError): keys.message_key(A,B,'bad')
    def test_plain_text_bounds(self):
        self.assertEqual(keys.normalize_body(' <b>hello</b> '),'<b>hello</b>')
        for bad in ('','  ','x'*4001,'a\x00b',None):
            with self.assertRaises(ValueError): keys.normalize_body(bad)
    def test_body_storage_preserves_literal_markup_without_xss_filter_bypass(self):
        value="<literal> hello 🌐"
        encoded=keys.encode_body(value)
        self.assertNotIn("<",encoded)
        self.assertNotIn(">",encoded)
        self.assertEqual(keys.decode_body(encoded),value)
    def test_namespace_separation(self):
        self.assertNotEqual(keys.member_key(A,B),keys.dm_key(A,B))

if __name__=='__main__':unittest.main()
