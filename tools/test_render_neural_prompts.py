import hashlib
import tempfile
import unittest
from pathlib import Path

import render_neural_prompts as r


class TestNeuralPrompts(unittest.TestCase):
    def test_hash_uses_exact_text(self):
        self.assertEqual(r.asset_name("Hello"), hashlib.sha256(b"Hello").hexdigest()+".ogg")
        self.assertNotEqual(r.asset_name("Hello"), r.asset_name("hello"))

    def test_deduplicate_and_validate(self):
        self.assertEqual(r.validate_prompts(["One", "One", "Two"]), ["One", "Two"])
        for value in ([], {}, [" "], [1], ["x"*8001], ["x"]*201):
            with self.assertRaises(ValueError):
                r.validate_prompts(value)

    def test_profile(self):
        r.validate_profile("af_heart", "en-us", 1.0)
        r.validate_profile("bf_emma", "en-gb", 0.9)
        for values in (("af_heart","en-gb",1), ("../../voice","en-us",1), ("af_heart","en-us",float("nan")), ("af_heart","en-us",2)):
            with self.assertRaises(ValueError):
                r.validate_profile(*values)

    def test_integrity(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"model"; p.write_bytes(b"test")
            r.verify_digest(p, hashlib.sha256(b"test").hexdigest())
            with self.assertRaises(ValueError):
                r.verify_digest(p, "0"*64)

    def test_create_only(self):
        with tempfile.TemporaryDirectory() as d:
            directory=Path(d)
            r.write_asset(directory, "One", b"OggS")
            p=directory/r.asset_name("One")
            self.assertEqual(p.read_bytes(), b"OggS")
            self.assertEqual(p.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(ValueError):
                r.write_asset(directory, "One", b"other")
            self.assertEqual(p.read_bytes(), b"OggS")
            self.assertEqual(len(list(directory.iterdir())), 1)

    def test_refuse_symlink(self):
        with tempfile.TemporaryDirectory() as d:
            directory=Path(d)
            (directory/r.asset_name("One")).symlink_to(directory/"missing")
            with self.assertRaises(ValueError):
                r.write_asset(directory, "One", b"other")


if __name__ == "__main__":
    unittest.main()
