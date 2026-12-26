"""Collect public recordings without byte or duration caps; persist provenance."""
import csv,hashlib,json,time,re,os,shutil
from pathlib import Path
from datetime import datetime,timezone
import requests,av,yt_dlp
from config import P, load_manifest

def digest(path):
 h=hashlib.sha256()
 with open(path,'rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def validate(path):
 samples=0; duration=0
 with av.open(str(path)) as c:
  if not c.streams.audio:raise ValueError('No audio stream')
  for frame in c.decode(audio=0):
   samples+=frame.samples;duration+=frame.samples/frame.sample_rate
 if not samples:raise ValueError('Empty audio')
 return round(duration,3)
def direct(url,path,auth=None):
 part=path.with_suffix(path.suffix+'.part')
 for attempt in range(3):
  try:
   with requests.get(url,stream=True,timeout=(20,90),auth=auth) as r:
    r.raise_for_status()
    if 'text/html' in r.headers.get('Content-Type',''):raise ValueError('HTML instead of audio')
    with part.open('wb') as f:
     for b in r.iter_content(1024*1024):f.write(b)
   validate(part);part.replace(path);return
  except Exception:
   part.unlink(missing_ok=True)
   if attempt==2:raise
   time.sleep(2*(attempt+1))
def save(rows):
 (P/'manifest.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2))
 cols=['id','station','topic','title','locality','language_hint','date','duration_seconds','method','page','file','status','error']
 with (P/'collection_log.csv').open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=cols,extrasaction='ignore');w.writeheader();w.writerows(rows)
def main():
 (P/'originals').mkdir(parents=True,exist_ok=True)
 previous={r['id']:r for r in json.loads((P/'manifest.json').read_text())} if (P/'manifest.json').exists() else {}
 rows=[];seen={}
 for item in json.loads((P/'selected.json').read_text()):
  uid=hashlib.sha256(item['url'].encode()).hexdigest()[:12];r=dict(item,id=uid,retrieved_at=datetime.now(timezone.utc).isoformat())
  old=previous.get(uid)
  if old and old.get('status')=='downloaded' and Path(old['file']).exists() and digest(old['file'])==old['sha256']:
   rows.append(old);seen[old['sha256']]=uid;print('REUSED',uid,flush=True);continue
  folder=P/'originals'/re.sub(r'[^a-z0-9]+','-',item['station'].lower()).strip('-');folder.mkdir(parents=True,exist_ok=True)
  try:
   if item['method']=='Public media via yt-dlp':
    opts={'format':'bestaudio','outtmpl':str(folder/f'{uid}.%(ext)s'),'noplaylist':True,'quiet':True,'noprogress':True,'skip_unavailable_fragments':False,'retries':3,'socket_timeout':60}
    if shutil.which('node'): opts['js_runtimes'] = {'node': {'path': shutil.which('node')}}
    with yt_dlp.YoutubeDL(opts) as y:
     info=y.extract_info(item['url'],download=True);path=Path(y.prepare_filename(info))
    r.update(title=info.get('title'),date=info.get('upload_date'),description=info.get('description'),audio_url=info.get('url'),publisher=info.get('uploader'))
   else:
    ext='.ogg' if item['url'].endswith('.ogg') else '.mp3'
    path=folder/f'{uid}{ext}'
    auth=None
    if item['method']=='Public share WebDAV':
     username=os.environ.get('RADIO_WEBDAV_USERNAME')
     if not username: raise ValueError('Set RADIO_WEBDAV_USERNAME for the authorised public archive')
     auth=(username,os.environ.get('RADIO_WEBDAV_PASSWORD',''))
    direct(item['url'],path,auth=auth)
    r['audio_url']=item['url']
   duration=validate(path)
   expected=info.get('duration') if item['method']=='Public media via yt-dlp' else None
   if expected and abs(duration-expected)>max(10,expected*0.02):raise ValueError(f'Duration mismatch: decoded {duration}s, expected {expected}s')
   r.update(duration_seconds=duration,sha256=digest(path),file=str(path),bytes=path.stat().st_size,status='downloaded')
   if r['sha256'] in seen:
    r.update(status='duplicate',duplicate_of=seen[r['sha256']]);path.unlink();r['file']=''
   else:seen[r['sha256']]=uid
  except Exception as e:r.update(status='failed',error=str(e))
  rows.append(r);save(rows);print(r['status'],r['station'],r.get('title',''),r.get('error',''),flush=True);time.sleep(1)
 save(rows)
if __name__=='__main__':main()
