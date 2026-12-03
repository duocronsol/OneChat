import hashlib
import json
import pathlib
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.whatsapp import inbound_media as m


def response(data, status=200, headers=None):
    r = MagicMock()
    r.status_code = status
    r.headers = headers or {}
    r.iter_content.return_value = iter(data if isinstance(data, list) else [data])
    r.__enter__.return_value = r
    return r


class TestInboundMedia(unittest.TestCase):
    def setUp(self):
        self.account = SimpleNamespace(url="https://graph.facebook.com", version="v23.0",
            phone_id="12345", get_password=lambda field: "synthetic")
        self.data = b"OggS synthetic"
        self.metadata = {"id":"456","url":"https://lookaside.fbsbx.com/whatsapp_business/attachments/?mid=456",
            "mime_type":"audio/ogg","file_size":len(self.data),"sha256":hashlib.sha256(self.data).hexdigest()}

    def info(self, **overrides):
        return response(json.dumps({**self.metadata,**overrides}).encode())

    def test_scoped_download_and_no_redirect(self):
        with patch.object(m.requests,"get",side_effect=[self.info(),response(self.data)]) as get:
            self.assertEqual(m.fetch(self.account,"456",1024),(self.data,"audio/ogg"))
            self.assertEqual(get.call_args_list[0].kwargs["params"],{"phone_number_id":"12345"})
            self.assertTrue(all(not c.kwargs["allow_redirects"] and c.kwargs["stream"] for c in get.call_args_list))

    def test_refresh_once_after_404(self):
        with patch.object(m.requests,"get",side_effect=[self.info(),response(b"",404),self.info(),response(self.data)]) as get:
            self.assertEqual(m.fetch(self.account,"456",1024)[0],self.data)
            self.assertEqual(get.call_count,4)

    def test_no_unbounded_retries(self):
        with patch.object(m.requests,"get",side_effect=[self.info(),response(b"",404),self.info(),response(b"",404)]) as get:
            with self.assertRaises(ValueError):m.fetch(self.account,"456",1024)
            self.assertEqual(get.call_count,4)

    def test_untrusted_url_never_requested(self):
        for url in ("http://lookaside.fbsbx.com/x","https://lookaside.fbsbx.com.evil.invalid/x","https://user@lookaside.fbsbx.com/x","https://lookaside.fbsbx.com:8443/x","https://127.0.0.1/x"):
            with patch.object(m.requests,"get",return_value=self.info(url=url)) as get:
                with self.assertRaises(ValueError):m.fetch(self.account,"456",1024)
                get.assert_called_once()

    def test_metadata_size_and_identity(self):
        for overrides in ({"file_size":2048},{"id":"789"}):
            with patch.object(m.requests,"get",return_value=self.info(**overrides)) as get:
                with self.assertRaises(ValueError):m.fetch(self.account,"456",1024)
                get.assert_called_once()

    def test_stream_limit_without_content_length(self):
        with patch.object(m.requests,"get",side_effect=[self.info(file_size=None,sha256=None),response([b"x"*700,b"y"*700])]):
            with self.assertRaises(ValueError):m.fetch(self.account,"456",1024)

    def test_integrity_and_truncation(self):
        for content in (b"x"*len(self.data),self.data[:-1]):
            with patch.object(m.requests,"get",side_effect=[self.info(),response(content)]):
                with self.assertRaises(ValueError):m.fetch(self.account,"456",1024)

    def test_reject_invalid_id_before_network(self):
        with patch.object(m.requests,"get") as get:
            with self.assertRaises(ValueError):m.fetch(self.account,"../456",1024)
            get.assert_not_called()

if __name__ == "__main__":
    unittest.main()
