"""Read public catalogue sources; cache pages and metadata, never media."""
from pathlib import Path
import concurrent.futures, json, re, hashlib
from urllib.parse import urljoin
import requests, feedparser
from bs4 import BeautifulSoup

from config import P as ROOT
CACHE=ROOT/'discovery'; CACHE.mkdir(parents=True,exist_ok=True)
SOURCES={
 'mattoli':'https://anchor.fm/s/2b3c7ff0/podcast/rss',
 'alagappa':'https://anchor.fm/s/bc174690/podcast/rss',
 'pasumai':'https://anchor.fm/s/2e400ac8/podcast/rss',
 'radio_local':'https://anchor.fm/s/fcb8b5d0/podcast/rss',
 'kumaon':'https://www.teriin.org/kumaon-vani/',
 'gurgaon':'https://www.gurgaonkiawaaz.in/',
 'gurgaon_career':'https://www.gurgaonkiawaaz.in/programs/career-express/',
 'gurgaon_health':'https://www.gurgaonkiawaaz.in/programs/swasth-gurgaon/',
 'gurgaon_organ':'https://www.gurgaonkiawaaz.in/programs/jeevan-ek-anmol-uphaar/',
 'crconnect':'https://www.mixcloud.com/Alfazemewat/',
 'crconnect_foundation':'https://www.smsfoundation.org/category/outreach-for-development/feed/',
 'tnau':'https://agritech.tnau.ac.in/community_radio/2024/community_radio2024.html',
}
def fetch(pair):
 key,url=pair
 try:
  r=requests.get(url,timeout=(15,45));r.raise_for_status()
  (CACHE/f'{key}.html').write_bytes(r.content)
  d={'source':key,'url':url,'status':r.status_code}
  if '/rss' in url or '/feed/' in url:
   f=feedparser.parse(r.content)
   d['title']=f.feed.get('title');d['entries']=[]
   for e in f.entries:
    d['entries'].append({'title':e.get('title',''),'description':BeautifulSoup(e.get('summary',''),'html.parser').get_text(' ',strip=True),'date':e.get('published',''),'guid':e.get('id',e.get('link','')),'page':e.get('link',url),'duration':e.get('itunes_duration',''),'audio':[x.get('href') for x in e.get('enclosures',[]) if x.get('href')]})
  else:
   s=BeautifulSoup(r.content,'html.parser');d['links']=[]
   for a in s.select('a[href],audio[src],source[src],iframe[src]'):
    v=a.get('href',a.get('src'));d['links'].append({'title':a.get_text(' ',strip=True),'url':urljoin(r.url,v)})
   d['text']=s.get_text(' ',strip=True)
  (CACHE/f'{key}.json').write_text(json.dumps(d,ensure_ascii=False,indent=2))
  return key,'ok',len(d.get('entries',d.get('links',[])))
 except Exception as e:
  d={'source':key,'url':url,'error':str(e)};(CACHE/f'{key}.json').write_text(json.dumps(d));return key,str(e)
if __name__=='__main__':
 for r in concurrent.futures.ThreadPoolExecutor(5).map(fetch,SOURCES.items()):print(r,flush=True)
