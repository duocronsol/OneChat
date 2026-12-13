import base64
import unittest

from onechat.inbox import native_external_media_policy as p


class TestNativeExternalMediaPolicy(unittest.TestCase):
    def test_local_file_path_never_accepts_external_or_traversal(self):
        for path in ("/files/report.pdf", "/private/files/report%20one.pdf"):
            self.assertTrue(p.local_attachment_path(path))
        for path in ("https://evil.example/a.pdf", "/private/files/../secret", "/files/%2e%2e",
                     "/files/%2fetc%2fpasswd", "/files/%252e%252e", "/files/a?key=x",
                     "/files/a%00.pdf", "/files/", "/files/a\\b"):
            self.assertFalse(p.local_attachment_path(path), path)

    def test_limits_and_nonce(self):
        for x in (262144, "4194304"):
            self.assertEqual(p.mobile_limit(x), int(x))
        for x in (True, 1, 4194305, None, " 262144", 262144.0):
            with self.assertRaises(ValueError):
                p.mobile_limit(x)
        self.assertEqual(p.request_nonce("12345678-1234-1234-1234-123456789abc"), "12345678-1234-1234-1234-123456789abc")
        with self.assertRaises(ValueError):
            p.request_nonce("not-a-request")

    def test_send_type_and_caption(self):
        pdf = base64.b64encode(b"%PDF-1.4\n%%EOF").decode()
        item, kind = p.prepare("test.pdf", pdf, "quote")
        self.assertEqual(kind, "document")
        self.assertEqual(item["mime"], "application/pdf")
        with self.assertRaises(ValueError):
            p.prepare("test.pdf", pdf, "x" * 1025)
        with self.assertRaises(ValueError):
            p.prepare("test.txt", base64.b64encode(b"test").decode(), "")
        with self.assertRaises(ValueError):
            p.prepare("test.mp3", base64.b64encode(b"ID3sample").decode(), "caption")
        self.assertEqual(p.prepare("test.mp3", base64.b64encode(b"ID3sample").decode(), "", True)[1], "audio")


if __name__ == "__main__":
    unittest.main()
