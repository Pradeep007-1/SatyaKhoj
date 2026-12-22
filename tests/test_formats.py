"""Real parser, codec, OCR and database checks. No network or user files."""

import hashlib
import io
import tempfile
import unittest
from email.message import EmailMessage
from pathlib import Path

from PIL import Image

from ingest import extract
from records import SCHEMA, db
from server import app
from tests.media_inputs import clip, image, outlook_mail


def picture(fmt="PNG", exif=False):
    out = io.BytesIO()
    tags = Image.Exif()
    if exif:
        tags[34665] = {36867: "2026:12:18 14:30:00", 36881: "+00:00"}
        tags[34853] = {1: "N", 2: (28, 36, 0), 3: "E", 4: (77, 12, 0)}
        tags[272] = "Camera A"
    image().save(out, fmt, exif=tags)
    return out.getvalue()


def email():
    m = EmailMessage()
    m["Date"] = "Fri, 18 Dec 2026 14:30:00 +0000"
    m["From"] = "Mira <mira@example.invalid>"
    m["To"] = "Team <team@example.invalid>"
    m["Subject"] = "Café"
    m["Message-ID"] = "<test@example.invalid>"
    m.set_content("At the café in Delhi.", charset="iso-8859-1")
    m.add_attachment(
        b"private content", maintype="application", subtype="octet-stream", filename="../note.txt"
    )
    return m.as_bytes()


SMS = b"""<?xml version="1.0" encoding="UTF-8"?>
<smses count="2">
<sms address="+910001" date="1797604200000" type="1" body="Check &amp; call" contact_name="Mira"/>
<sms address="+910002" date="1797604201" type="2" body="I am at home" contact_name="Joe"/>
</smses>"""


def read(name, data, **kw):
    return extract(name, data, 330, **kw)["events"]


class Incoming(unittest.TestCase):
    def test_mime(self):
        e = read("item.eml", email())[0]
        self.assertEqual(e["time"], "2026-12-18T20:00:00")
        self.assertIn("café", e["content"])
        self.assertNotIn("private content", str(e))
        self.assertIn("team@", e["metadata"]["Headers"]["to"])
        self.assertEqual(e["metadata"]["Attachments (metadata only)"][0]["bytes"], 15)
        self.assertEqual(e["detail"], "Café")
        html = b"From: a@example.invalid\nContent-Type: text/html\n\n<script>bad()</script><p>Hello</p>"
        row = read("a.eml", html)[0]
        self.assertIsNone(row["time"])
        self.assertEqual(row["content"], "Hello")

    def test_mailbox(self):
        envelope = b"From a@example.invalid Fri Dec 18 14:30:00 2026\n"
        box = (
            envelope
            + email()
            + b"\n"
            + envelope
            + b"bad record\n\n"
            + envelope
            + b"Subject: Hello\n\nOther"
        )
        result = extract("mail.mbox", box, 330)
        self.assertEqual(result["skip"], 1)
        self.assertEqual(len(result["events"]), 2)
        self.assertIn("message 3", result["events"][1]["ref"])
        self.assertIsNone(result["events"][1]["time"])

    def test_msg(self):
        e = read("mail.msg", outlook_mail())[0]
        self.assertEqual(e["source"], "test@example.invalid")
        self.assertEqual(e["time"], "2025-12-18T20:00:00")
        self.assertEqual(e["metadata"]["Headers"]["to"], "Investigator")
        self.assertIn("Delhi", e["content"])
        self.assertIn("note.txt", str(e["metadata"]))

    def test_sms(self):
        first, last = read("sms.xml", SMS)
        self.assertEqual(first["metadata"]["Contact"], "Mira")
        self.assertEqual(first["source"], "+910001")
        self.assertEqual(first["detail"], "Check & call")
        self.assertEqual(last["metadata"]["Receiver"], "+910002")
        self.assertEqual(last["source"], "")
        self.assertEqual(last["time"][:-1], first["time"][:-1])
        self.assertNotIn("+91", first["location"])
        self.assertIn("[2]", last["ref"])
        for name, raw in [
            ("c.csv", b"date,address,type,body\n1797604200000,+910001,1,Arriving soon"),
            (
                "c.json",
                b'{"messages":[{"timestamp":1797604200,"sender":"+910001","text":"Arriving soon"}]}',
            ),
        ]:
            e = read(name, raw)[0]
            self.assertEqual(e["type"], "Message")
            self.assertEqual(e["source"], first["source"])
            self.assertEqual(e["time"], first["time"])
        self.assertEqual(
            read("a.txt", "18/12/26, 8:00 PM - Mira: Hi".encode("utf16"))[0]["source"], "Mira"
        )
        self.assertEqual(
            read("a.csv", b"timestamp,type,detail\n2026-12-18 20:00,Record,Hi")[0]["type"], "Record"
        )

    def test_images(self):
        for suffix, fmt in [
            ("jpg", "JPEG"),
            ("jpeg", "JPEG"),
            ("webp", "WEBP"),
            ("bmp", "BMP"),
            ("tiff", "TIFF"),
            ("png", "PNG"),
        ]:
            with self.subTest(suffix=suffix):
                e = read("snap." + suffix, picture(fmt))[0]
                self.assertIn("DELHI", e["content"])
                self.assertIsNone(e["time"])
                self.assertEqual(e["metadata"]["Format"], fmt)
        e = read("gps.jpg", picture("JPEG", True))[0]
        self.assertAlmostEqual(e["lat"], 28.6)
        self.assertAlmostEqual(e["lon"], 77.2)
        self.assertEqual(e["time"], "2026-12-18T20:00:00")

    def test_invalid_exif_and_no_text(self):
        im = Image.new("RGB", (320, 180), "white")
        tags = Image.Exif()
        tags[34665] = {36867: "unknown date"}
        buf = io.BytesIO()
        im.save(buf, "JPEG", exif=tags)
        row = read("blank.jpg", buf.getvalue())[0]
        self.assertIsNone(row["time"])
        self.assertIn("Capture time warning", row["metadata"])
        self.assertEqual(row["raw"], "")

    def test_sms_validation_and_timezone(self):
        rows = read(
            "text.json",
            b'[{"timestamp":"2026-12-18T16:17:00+02:00","sender":"A","receiver":"B","body":"Hi"},{"timestamp":"14:22:15","from":"Mira","text":"No date"}]',
        )
        self.assertEqual(rows[0]["time"], "2026-12-18T19:47:00")
        self.assertEqual(rows[0]["metadata"]["Receiver"], "B")
        self.assertIsNone(rows[1]["time"])
        for data in [
            b"date,sender,message,message\n1797604200,A,one,two",
            b"timestamp,temperature\n1797604200,18",
        ]:
            with self.assertRaises(ValueError):
                read("ambiguous.csv", data)

    def test_video(self):
        for ext in ["mp4", "mov", "avi", "mkv", "webm"]:
            with self.subTest(ext=ext):
                data = clip(ext)
                frames = read("clip." + ext, data, interval=1)
                self.assertEqual([e["metadata"]["Offset (s)"] for e in frames], [0, 1, 2])
                meta = frames[0]["metadata"]
                self.assertEqual(meta["Dimensions"], "640 × 160")
                self.assertAlmostEqual(meta["Duration (s)"], 2.5)
                self.assertEqual(meta["Frame rate (fps)"], 2)
                self.assertTrue(all("DELHI" in e["content"] for e in frames))
                if ext == "avi":
                    self.assertIsNone(frames[0]["time"])
                else:
                    self.assertTrue(frames[1]["time"].startswith("2026-12-18T20:00:01"))
        data = clip("avi")
        self.assertEqual(len(read("clip.avi", data, interval=2)), 2)
        with self.assertRaisesRegex(ValueError, "Unsupported video codec"):
            read("other.mkv", clip("mkv", "ffv1"))
        with self.assertRaises(ValueError):
            read("broken.avi", data[:256])
        with self.assertRaises(ValueError):
            read("renamed.mov", data)
        with self.assertRaises(ValueError):
            read("sample.avi", data, interval=0)

    def test_rejections(self):
        for ext in [
            "msg",
            "mbox",
            "eml",
            "xml",
            "csv",
            "txt",
            "json",
            "jpg",
            "png",
            "webp",
            "bmp",
            "tiff",
            "mp4",
            "mov",
            "avi",
            "mkv",
            "webm",
        ]:
            for raw in (b"", b"not valid"):
                with self.subTest(ext=ext, raw=raw), self.assertRaises(ValueError):
                    read("test." + ext, raw)
        for name, raw in [
            ("bad.xml", b"<contacts><contact/></contacts>"),
            ("bad.xml", b'<!DOCTYPE smses [<!ENTITY a "xx">]><smses/>'),
            ("bad.xml", SMS[:-9]),
            ("bad.csv", b"timestamp,name\nno,Who"),
            ("bad.json", b'{"messages":[{"timestamp":1797604200,"name":"Mira"}]}'),
            ("x.jpg", picture()),
            ("x.exe", email()),
            ("../x.eml", email()),
            ("x.txt", b"a" * (12 * 1024 * 1024 + 1)),
        ]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                read(name, raw)


class Integration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(app.config.update, DATABASE=app.config["DATABASE"])
        app.config["DATABASE"] = str(Path(tmp.name) / "case.db")
        with app.app_context(), db():
            db().executescript(SCHEMA)
        self.client = app.test_client()
        self.url = "http://127.0.0.1:8792/api/cases"
        self.rev = 0
        self.post("", title="Test", subject="Mira", officer="Test", incident="2026-12-18", zone="330")
        self.url += "/1"

    def post(self, path, expected=200, **fields):
        response = self.client.post(
            self.url + path, headers={"X-SatyaKhoj": "1"}, data=dict(revision=str(self.rev), **fields)
        )
        self.assertEqual(response.status_code, 201 if not path else expected, str(response.json)[:200])
        if response.is_json and "revision" in response.json:
            self.rev = response.json["revision"]
        return response.json

    def test_undated_ocr_and_integrity(self):
        data = picture("TIFF")
        scan = self.post("/scan", image=(io.BytesIO(data), "undated.tiff"))
        self.assertIn("DELHI", scan["text"])
        case = self.post(
            "/transcribe",
            image=(io.BytesIO(data), "undated.tiff"),
            digest=scan["sha"],
            category="Record",
            linked="0",
            stamp="",
            transcript="Reviewed copy",
        )
        self.assertEqual(case["events"], [])
        self.assertEqual(case["undated"][0]["raw"], scan["text"])
        with app.app_context(), db():
            db().execute("UPDATE files SET content=?", (b"changed",))
        checked = self.post("/verifyAll")
        self.assertFalse(checked["files"][0]["verified"])
        self.assertTrue(checked["undated"][0]["failed"])

    def test_batch(self):
        self.post(
            "/claim",
            body="I stayed home",
            kind="At location",
            place="Home",
            start="2026-12-18T19:00",
            end="2026-12-18T22:00",
        )
        raw = {
            "video.avi": clip("avi"),
            "mail.msg": outlook_mail(),
            "mail.eml": email(),
            "sms.xml": SMS,
            "snap.bmp": picture("BMP"),
        }
        case = self.post(
            "/import",
            linked="1",
            videoStart="2026-12-18T20:20:00",
            frameInterval="2",
            files=[(io.BytesIO(data), name) for name, data in raw.items()],
        )
        self.assertEqual(len(case["files"]), 5)
        self.assertEqual(len(case["undated"]), 1)
        self.assertEqual(case["claims"][0]["status"], "unknown")
        frames = [e for e in case["events"] if e["type"] == "Video frame"]
        self.assertEqual(len(frames), 2)
        self.assertTrue(frames[1]["stamp"].startswith("2026-12-18T20:20:02"))
        self.assertIn(frames[0]["id"], self.post("/search", query="DELHI 1234")["ids"])
        case = self.post("/verifyAll")
        for f in case["files"]:
            self.assertTrue(f["verified"])
            data = self.client.get(self.url + "/original/" + str(f["id"])).data
            self.assertEqual(data, raw[f["name"]])
            self.assertEqual(hashlib.sha256(data).hexdigest(), f["sha"])
        self.post("/import", 409, linked="0", files=(io.BytesIO(SMS), "renamed.xml"))
        self.post(
            "/import",
            400,
            linked="0",
            files=[(io.BytesIO(picture()), "real.png"), (io.BytesIO(b"bad"), "bad.msg")],
        )
        self.assertEqual(len(self.client.get(self.url).json["files"]), 5)
        # Send a raw over-limit multipart request without allocating a test-client spool.
        res = self.client.post(
            self.url + "/import",
            headers={"X-SatyaKhoj": "1"},
            content_type="multipart/form-data; boundary=large",
            data=b"--large\r\n" + b"z" * (12 * 1024**2),
        )
        self.assertEqual(res.status_code, 413)
