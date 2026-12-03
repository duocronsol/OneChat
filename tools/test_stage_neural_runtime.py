import hashlib
import tempfile
import unittest
from pathlib import Path
import stage_neural_runtime as s
import check_neural_runtime as c
import json


class TestNeuralStaging(unittest.TestCase):
    def test_lock_matches_manifest(self):
        manifest = json.loads((s.ROOT/"dependencies.json").read_text())
        self.assertEqual(s.lock_pins(s.ROOT/manifest["neural"]["wheel_lock"]),
                         c.requirements(s.ROOT/"neural-requirements.txt"))

    def test_lock_rejects_unpinned_duplicate_or_extra_options(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/"lock"
            good = "package==1 --hash=sha256:"+"0"*64
            for bad in ("package==1", good+" --index-url https://example.org", good+"\n"+good):
                p.write_text(bad)
                with self.assertRaises(ValueError):
                    s.lock_pins(p)

    def test_copy_verified_create_only(self):
        with tempfile.TemporaryDirectory() as d:
            source, dest = Path(d)/"source", Path(d)/"dest"
            source.mkdir();dest.mkdir()
            artifact={"name":"model.bin","sha256":hashlib.sha256(b"model").hexdigest()}
            (source/"model.bin").write_bytes(b"model")
            s.copy_model(source,dest,artifact)
            self.assertEqual((dest/"model.bin").read_bytes(),b"model")
            with self.assertRaises(FileExistsError):
                s.copy_model(source,dest,artifact)
            (source/"model.bin").write_bytes(b"changed")
            with self.assertRaises(ValueError):
                s.copy_model(source,dest,artifact)

    def test_copy_rejects_symlink(self):
        with tempfile.TemporaryDirectory() as d:
            source, dest = Path(d)/"source", Path(d)/"dest"
            source.mkdir();dest.mkdir()
            (source/"model.bin").symlink_to(source/"missing")
            with self.assertRaises(ValueError):
                s.copy_model(source,dest,{"name":"model.bin","sha256":"0"*64})


if __name__=="__main__":
    unittest.main()
