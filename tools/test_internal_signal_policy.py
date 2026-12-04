import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from onechat.calling import internal_signal_policy as p

AUDIO="v=0\r\nm=audio 9 UDP/TLS/RTP/SAVPF 111\r\na=fingerprint:sha-256 AB:CD\r\na=candidate:1 1 UDP 1 192.0.2.1 5000 typ relay\r\n"
class TestSignalPolicy(unittest.TestCase):
    def test_claim_is_hashed_and_exclusive(self):
        token="a"*64
        digest=p.claim_digest(token)
        self.assertNotEqual(digest,token)
        self.assertTrue(p.matches(digest,token))
        self.assertFalse(p.matches(digest,"b"*64))
        self.assertFalse(p.matches(digest,"bad"))
        self.assertFalse(p.matches(None,token))
    def test_invalid_claims(self):
        for t in ("A"*64,"a"*63,"a"*65,None,123):
            with self.assertRaises(ValueError):p.claim_digest(t)
    def test_audio_only(self):
        self.assertEqual(p.validate_sdp(AUDIO),AUDIO)
        for data in (AUDIO+"m=video 9 UDP/TLS/RTP/SAVPF 98\r\n",AUDIO.replace("m=audio","m=application"),AUDIO.replace("UDP/TLS/RTP/SAVPF","RTP/AVP"),AUDIO.replace("a=fingerprint","a=other"),AUDIO.replace("a=candidate:","a=other:"),AUDIO+"x"*32768,AUDIO+"\x00",""):
            with self.assertRaises(ValueError):p.validate_sdp(data)
if __name__=="__main__":unittest.main()
