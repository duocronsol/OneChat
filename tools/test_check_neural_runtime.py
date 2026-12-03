import hashlib
import tempfile
import unittest
from importlib import metadata
from pathlib import Path
from unittest.mock import patch
import check_neural_runtime as c


class TestNeuralRuntime(unittest.TestCase):
    def test_strict_requirements(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/"pins"
            p.write_text("# pinned\nFoo_Bar==1.2.3\n")
            self.assertEqual(c.requirements(p), {"foo-bar":"1.2.3"})
            for text in ("foo>=1", "foo==1\nFoo==2", "--index-url https://example.org", ""):
                p.write_text(text)
                with self.assertRaises(ValueError):
                    c.requirements(p)

    def test_model_integrity_and_missing(self):
        with tempfile.TemporaryDirectory() as d:
            directory = Path(d)
            a = {"name":"model.bin", "sha256":hashlib.sha256(b"model").hexdigest()}
            self.assertEqual(c.artifact_status(directory,a),"missing")
            (directory/"model.bin").write_bytes(b"model")
            self.assertEqual(c.artifact_status(directory,a),"ok")
            (directory/"model.bin").write_bytes(b"changed")
            self.assertEqual(c.artifact_status(directory,a),"invalid")

    def test_symlink_and_traversal_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            directory = Path(d)
            (directory/"link").symlink_to(directory/"absent")
            self.assertEqual(c.artifact_status(directory,{"name":"link","sha256":"0"*64}),"invalid")
            with self.assertRaises(ValueError):
                c.artifact_status(directory,{"name":"../secret","sha256":"0"*64})

    def test_version_mismatch_and_missing(self):
        manifest = {"profile":"test","platform":{"system":"Linux","machine":"x86_64","python":"3.12"},
                    "neural":{"artifacts":[{"name":"model","sha256":"0"*64}]}}
        def version(name):
            if name=="missing":
                raise metadata.PackageNotFoundError(name)
            return "2"
        with tempfile.TemporaryDirectory() as d:
            r = c.check(manifest,{"mismatch":"1","missing":"1","present":"2"},Path(d),version)
            self.assertEqual(r["packages"],{"mismatch":"mismatch","missing":"missing","present":"ok"})
            self.assertFalse(r["ready"])

    def test_manifest_uses_renderer_digests(self):
        import json
        import render_neural_prompts as r
        manifest = json.loads((c.ROOT/"dependencies.json").read_text())
        self.assertEqual([a["sha256"] for a in manifest["neural"]["artifacts"]],[r.MODEL_SHA256,r.VOICES_SHA256])
        self.assertEqual(c.requirements(c.ROOT/"neural-requirements.txt")["kokoro-onnx"],manifest["neural"]["version"])


if __name__=="__main__":
    unittest.main()
