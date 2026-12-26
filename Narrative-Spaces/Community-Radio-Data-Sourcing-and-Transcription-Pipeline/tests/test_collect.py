import unittest,tempfile,wave,hashlib,json
import collect
from pathlib import Path
from unittest.mock import patch
import requests
from collect import direct,validate,digest
class Response:
 def __init__(self,kind):self.kind=kind;self.headers={'Content-Type':'text/html' if kind=='html' else 'audio/wav'}
 def __enter__(self):return self
 def __exit__(self,*a):pass
 def raise_for_status(self):
  if self.kind=='404':raise requests.HTTPError('404')
 def iter_content(self,n):yield b'partial';raise requests.ConnectionError('Interrupted')
class Tests(unittest.TestCase):
 def test_errors_remove_partial(self):
  for kind in ['404','html','interrupted']:
   with tempfile.TemporaryDirectory() as d,patch('collect.requests.get',return_value=Response(kind)),patch('collect.time.sleep'):
    p=Path(d)/'x.wav'
    with self.assertRaises(Exception):direct('https://example.test/audio',p)
    self.assertFalse(p.exists());self.assertFalse(p.with_suffix('.wav.part').exists())
 def test_decode_and_checksum(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'x.wav'
   with wave.open(str(p),'wb') as w:w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes(b'\0\0'*16000)
   self.assertAlmostEqual(validate(p),1);self.assertEqual(digest(p),hashlib.sha256(p.read_bytes()).hexdigest())
 def test_html_rejected_by_decoder(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'x.mp3';p.write_text('<html>not audio</html>')
   with self.assertRaises(Exception):validate(p)
class RerunTests(unittest.TestCase):
 def test_missing_date_duplicate_and_offline_rerun(self):
  with tempfile.TemporaryDirectory() as d,patch('collect.P',Path(d)),patch('collect.time.sleep'):
   p=Path(d)
   items=[dict(station='test',url='https://example.test/'+str(i),method='RSS enclosure',date=None,title='Test') for i in [1,2]]
   (p/'selected.json').write_text(json.dumps(items))
   def fake(url,path,auth=None):
    with wave.open(str(path),'wb') as w:w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes(b'\0\0'*16000)
   with patch('collect.direct',side_effect=fake):collect.main()
   rows=json.loads((p/'manifest.json').read_text())
   self.assertEqual([r['status'] for r in rows],['downloaded','duplicate'])
   self.assertIsNone(rows[0]['date'])
   (p/'selected.json').write_text(json.dumps(items[:1]))
   with patch('collect.direct',side_effect=AssertionError('Unexpected network request')):collect.main()
   self.assertEqual(json.loads((p/'manifest.json').read_text())[0]['sha256'],rows[0]['sha256'])
if __name__=='__main__':unittest.main()
