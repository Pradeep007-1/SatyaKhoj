from server import app,extract,suggest
import unittest,io
from PIL import Image
class Test(unittest.TestCase):
    def test_time(self):
        f=extract("a.json",b'[{"timestamp":"2026-03-15T15:00:00Z","location":"Home","type":"GPS"}]',330)
        self.assertEqual(f["events"][0]["time"],"2026-03-15T20:30:00")
    def test_csv(self):
        f=extract("a.csv",b'timestamp,type,direction,detail\n2026-03-15 20:01,Call,outgoing,"hello\nworld"\nbad,Call,,\n2026-03-15 20:02,Call,incoming,ok',0)
        self.assertEqual(f["events"][0]["type"],"Outgoing call")
        self.assertEqual(f["events"][1]["ref"],"Line 5")
        self.assertEqual(f["skip"],1)
    def test_chat(self):
        f=extract("a.txt",b'03/04/26, 9:00 PM - Person: hi',330)
        self.assertEqual(f["events"][0]["time"],"2026-04-03T21:00:00")
    def test_email(self):
        f=extract("a.eml",b"Date: Sun, 15 Mar 2026 15:00:00 +0000\nSubject: Check\n\n",330)
        self.assertEqual(f["events"][0]["time"],"2026-03-15T20:30:00")
    def test_jpeg(self):
        photo=Image.new("RGB",(5,5))
        exif=Image.Exif()
        exif[34665]={36867:"2026:03:15 20:02:00"}
        buf=io.BytesIO()
        photo.save(buf,"JPEG",exif=exif)
        self.assertEqual(extract("test.jpg",buf.getvalue(),330)["events"][0]["time"],"2026-03-15T20:02:00")
    def test_statement(self):
        with app.test_request_context("/suggest",method="POST",data={"text":"I did not make any calls from 8 PM to 10 PM on 15 March 2026."}):
            r=app.json.response(suggest())
        self.assertEqual(r.json["kind"],"No outgoing calls")
        self.assertEqual(r.json["date"],"2026-03-15")
        self.assertEqual(r.json["start"],"20:00")
if __name__=="__main__": unittest.main()
