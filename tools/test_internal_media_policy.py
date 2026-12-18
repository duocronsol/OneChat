import base64,io,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from onechat.collaboration import media_policy as p

def encode(data):return base64.b64encode(data).decode()

class Policy(unittest.TestCase):
    def test_text_and_digest(self):
        data=p.validate("notes.txt",encode(b"Hello, team"))
        self.assertEqual(data["size_bytes"],11)
        self.assertEqual(data["mime"],"text/plain")
        self.assertEqual(base64.b64decode(data["payload"]),b"Hello, team")
        self.assertEqual(len(data["sha256"]),64)
    def test_reject_paths_markup_and_executable_types(self):
        for name in ("../file.txt","a\\b.txt","<b>.txt","a.svg","a.html","a.exe","a\n.txt"):
            with self.assertRaises(ValueError):p.validate(name,encode(b"abc"))
    def test_generic_internal_files_are_download_only(self):
        for name,blob in (("ASM Plan of action.xlsx",b"PK"+b"spreadsheet"),("budget.xls",b"excel"),
                          ("report.docx",b"PKdoc"),("archive.zip",b"PKarchive"),("model.dwg",b"cad"),
                          ("image.svg",b"<svg onload='alert(1)'/>"),("page.html",b"<script></script>"),
                          ("extensionless",b"\x00\x01"),("any.unknown",b"binary")):
            item=p.validate_internal(name,encode(blob))
            self.assertEqual(item["filename"],name)
            self.assertEqual(item["mime"],"application/octet-stream")
            self.assertEqual(base64.b64decode(item["payload"]),blob)
            self.assertFalse(item["voice_note"])
            with self.assertRaises(ValueError):
                p.validate(name,encode(blob))
        for name in ("../bad.xlsx","a\\b.zip",".","..","<b>.docx","bad\n.xlsx"):
            with self.assertRaises(ValueError):
                p.validate_internal(name,encode(b"abc"))
        with self.assertRaises(ValueError):
            p.validate_internal("bad.xlsx",encode(b"abc"),True)
        with self.assertRaises(ValueError):
            p.validate_internal("fake.png",encode(b"not an image"))
        self.assertEqual(p.validate_internal("legacy.csv",encode(b"\xff"))["mime"],"application/octet-stream")
        with self.assertRaises(ValueError):
            p.validate_internal("file.xlsx","*")
        with self.assertRaises(ValueError):
            p.validate_internal("file.xlsx",encode(b""))
    def test_size_and_encoding(self):
        for value in ("","*","A"*(p.MAX_ENCODED+4),encode(b"")):
            with self.assertRaises(ValueError):p.validate("a.txt",value)
    def test_audio_note_policy(self):
        self.assertEqual(p.validate("voice.ogg",encode(b"OggS"+"x".encode()*50),True)["voice_note"],1)
        for name,data in [("a.txt",b"hello"),("a.webm",b"not webm"),("a.wav",b"RIFFxxxxFAIL")]:
            with self.assertRaises(ValueError):p.validate(name,encode(data),True)
    def test_pdf_and_text_signatures(self):
        self.assertEqual(p.validate("a.pdf",encode(b"%PDF-1.4\n%%EOF"))["mime"],"application/pdf")
        for name,data in [("a.pdf",b"<html>"),("a.txt",b"abc\x00"),("a.csv",b"\xff")]:
            with self.assertRaises(ValueError):p.validate(name,encode(data))
    def test_real_image_verification(self):
        from PIL import Image
        buf=io.BytesIO();Image.new("RGB",(2,2)).save(buf,format="PNG")
        self.assertEqual(p.validate("photo.png",encode(buf.getvalue()))["mime"],"image/png")
        with self.assertRaises(ValueError):p.validate("photo.jpg",encode(buf.getvalue()))
        with self.assertRaises(ValueError):p.validate("photo.png",encode(b"not a png"))

if __name__=="__main__":unittest.main()
