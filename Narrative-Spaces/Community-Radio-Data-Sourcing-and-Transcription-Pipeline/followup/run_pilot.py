"""Offline follow-up: immutable source archive, measured automatic ASR comparisons."""
from pathlib import Path
import os,json,time,hashlib,csv,wave,platform,unicodedata,re
from datetime import datetime,timezone
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config import P, load_manifest
O=Path(os.environ.get('RADIO_RESULTS_DIR', Path(__file__).resolve().parent/'results')).expanduser().resolve()
os.environ['HF_HUB_OFFLINE']='1';os.environ['HF_HUB_DISABLE_TELEMETRY']='1'
os.environ['HF_HOME']=str(P/'models/hf')
import av,numpy as np
for d in ['clips','comparison','full_transcripts','review']: (O/d).mkdir(parents=True,exist_ok=True)
rows=[r for r in load_manifest() if r.get('status')=='downloaded']
required={'acac948722de','5bbe84c71783','e318a71fe346'}
missing=required-{r['id'] for r in rows}
if missing: raise SystemExit(f'Missing required pilot recordings: {sorted(missing)}')
for ext in ('json','txt','srt'):
 if not (P/'transcripts'/f'CR_Connect_Vaccination_Myths_Hindi.{ext}').is_file():
  raise SystemExit('Run transcribe_cr_connect.py before the matched follow-up')
created=datetime.now(timezone.utc).isoformat()
def dump(path,data):path.write_text(json.dumps(data,ensure_ascii=False,indent=2))
def csvout(path,rows):
 with path.open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def audio(path):
 chunks=[]
 with av.open(str(path)) as c:
  res=av.AudioResampler(format='fltp',layout='mono',rate=16000)
  for frame in c.decode(audio=0):
   for out in res.resample(frame):chunks.append(out.to_ndarray().reshape(-1))
  for out in res.resample(None):chunks.append(out.to_ndarray().reshape(-1))
 return np.concatenate(chunks).astype(np.float32)
def clock(sec):
 ms=round(sec*1000);h,ms=divmod(ms,3600000);m,ms=divmod(ms,60000);s,ms=divmod(ms,1000)
 return f'{h:02}:{m:02}:{s:02},{ms:03}'
def save_transcript(stem,r,segs,meta):
 data=dict(recording_id=r['id'],station=r['station'],topic=r['topic'],title=r['title'],source_page=r['page'],created_at=created,review_status='Automatic draft; accuracy pending human reference',**meta,segments=segs)
 dump(stem.with_suffix('.json'),data)
 stem.with_suffix('.txt').write_text(f"{r['station']} | {r['topic']} | {r['title']}\nAUTOMATIC DRAFT - NOT HUMAN VERIFIED\nModel: {meta['model']}\nScope: {meta['scope']}\nGenerated: {created}\n\n"+'\n'.join(f"[{clock(x['start'])} - {clock(x['end'])}] {x['text']}" for x in segs))
 stem.with_suffix('.srt').write_text('\n\n'.join(f"{i}\n{clock(x['start'])} --> {clock(x['end'])}\n{x['text']}" for i,x in enumerate(segs,1)))
 return data
# Recheck all originals, including full decode and stored hashes.
cat=[]
for r in rows:
 path=Path(r['file']);sha=hashlib.sha256(path.read_bytes()).hexdigest();a=audio(path);duration=len(a)/16000
 cat.append(dict(recording_id=r['id'],station=r['station'],topic=r['topic'],region=r.get('locality',''),language_hint=r.get('language_hint','Unknown'),title=r['title'],publication_date=r.get('date','') or 'Unknown',minutes=round(duration/60,3),size_mb=round(path.stat().st_size/1e6,3),source_url=r['page'],local_file=str(path),decode_status='Full decode passed',checksum_status='Match' if sha==r['sha256'] else 'MISMATCH',sha256=sha,checked_at=created))
 print('CHECKED',r['id'],round(duration,1),sha==r['sha256'],flush=True)
csvout(O/'Audio_Catalogue.csv',cat);dump(O/'catalogue.json',cat)
choices=['acac948722de','5bbe84c71783','e318a71fe346']
clips={}
for id in choices:
 r=next(x for x in rows if x['id']==id);a=audio(r.get('playback_file',r['file']))[30*16000:150*16000];clips[id]=a
 with wave.open(str(O/'clips'/f'{id}_30-150s.wav'),'wb') as w:w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes((np.clip(a,-1,1)*32767).astype(np.int16).tobytes())
from faster_whisper import WhisperModel
sm=os.environ.get('RADIO_SMALL_MODEL') or str(next((P/'models/models--Systran--faster-whisper-small/snapshots').iterdir()))
t=time.perf_counter();model=WhisperModel(str(sm),device='cpu',compute_type='int8',cpu_threads=4,local_files_only=True);small_load=time.perf_counter()-t
metrics=[]
for id in choices:
 r=next(x for x in rows if x['id']==id);a=clips[id];t=time.perf_counter()
 segments,info=model.transcribe(a,language='hi',task='transcribe',beam_size=1,best_of=1,temperature=0,condition_on_previous_text=False,vad_filter=False)
 segs=[dict(start=round(min(120,max(0,s.start))+30,3),end=round(min(120,max(s.start,s.end))+30,3),text=s.text.strip(),avg_logprob=s.avg_logprob,no_speech_prob=s.no_speech_prob) for s in segments]
 runtime=time.perf_counter()-t
 meta=dict(model='Whisper small',engine='faster-whisper',device='CPU INT8, 4 threads',scope='30-150 seconds; timestamps refer to original',runtime_seconds=round(runtime,3),audio_seconds=120,language='hi',decoding='greedy, temperature 0, previous-text conditioning off, VAD off')
 save_transcript(O/'comparison'/f'{id}_small',r,segs,meta)
 metrics.append(dict(recording_id=id,station=r['station'],topic=r['topic'],model='small',engine='faster-whisper',device='CPU INT8',audio_seconds=120,runtime_seconds=round(runtime,3),realtime_factor=round(runtime/120,4),segments=len(segs),word_count=len(' '.join(s['text'] for s in segs).split()),accuracy='Pending human reference'))
 print('SMALL',id,runtime,flush=True)
del model
import mlx_whisper,mlx.core as mx
large=os.environ.get('RADIO_MLX_MODEL') or str(next((P/'models/hf/hub/models--mlx-community--whisper-large-v3-turbo/snapshots').iterdir()))
# Explicit warm-up separates model initialization from timed sample runs.
t=time.perf_counter();mlx_whisper.transcribe(clips[choices[0]][:16000],path_or_hf_repo=str(large),language='hi',verbose=False,temperature=0,condition_on_previous_text=False);warmup=time.perf_counter()-t
for id in choices:
 r=next(x for x in rows if x['id']==id);a=clips[id];t=time.perf_counter()
 result=mlx_whisper.transcribe(a,path_or_hf_repo=str(large),language='hi',task='transcribe',verbose=False,temperature=0,condition_on_previous_text=False)
 runtime=time.perf_counter()-t
 segs=[dict(start=round(min(120,max(0,s['start']))+30,3),end=round(min(120,max(s['start'],s['end']))+30,3),text=s['text'].strip(),avg_logprob=s.get('avg_logprob'),no_speech_prob=s.get('no_speech_prob')) for s in result['segments']]
 meta=dict(model='Whisper large-v3-turbo',engine='mlx-whisper',device='Apple Silicon GPU',scope='30-150 seconds; timestamps refer to original',runtime_seconds=round(runtime,3),audio_seconds=120,language='hi',decoding='greedy, temperature 0, previous-text conditioning off, no external VAD')
 save_transcript(O/'comparison'/f'{id}_turbo',r,segs,meta)
 metrics.append(dict(recording_id=id,station=r['station'],topic=r['topic'],model='large-v3-turbo',engine='mlx-whisper',device='Apple Silicon GPU',audio_seconds=120,runtime_seconds=round(runtime,3),realtime_factor=round(runtime/120,4),segments=len(segs),word_count=len(' '.join(s['text'] for s in segs).split()),accuracy='Pending human reference'))
 print('TURBO',id,runtime,flush=True)
csvout(O/'Model_Comparison.csv',metrics);dump(O/'comparison_metrics.json',metrics)
# Full programmes: large model is provisional, not an accuracy-selected winner.
for id in choices[:2]:
 r=next(x for x in rows if x['id']==id);a=audio(r.get('playback_file',r['file']));duration=len(a)/16000;t=time.perf_counter()
 result=mlx_whisper.transcribe(a,path_or_hf_repo=str(large),language='hi',task='transcribe',verbose=False,temperature=0,condition_on_previous_text=False)
 runtime=time.perf_counter()-t
 segs=[dict(start=round(min(duration,max(0,s['start'])),3),end=round(min(duration,max(s['start'],s['end'])),3),text=s['text'].strip(),avg_logprob=s.get('avg_logprob'),no_speech_prob=s.get('no_speech_prob')) for s in result['segments']]
 save_transcript(O/'full_transcripts'/f'{id}_full',r,segs,dict(model='Whisper large-v3-turbo',engine='mlx-whisper',device='Apple Silicon GPU',scope='Full recording',runtime_seconds=round(runtime,3),audio_seconds=duration,language='hi',selection_note='Provisional model; no verified accuracy winner'))
 print('FULL',id,duration,runtime,len(segs),flush=True)
# Preserve the earlier health output; do not claim it was newly processed.
import shutil
for ext in ['json','txt','srt']:
 shutil.copy2(P/'transcripts'/f'CR_Connect_Vaccination_Myths_Hindi.{ext}',O/'full_transcripts'/f'CR_Connect_Vaccination_Myths_Hindi.{ext}')
dump(O/'run_metadata.json',dict(created_at=created,completed_at=datetime.now(timezone.utc).isoformat(),machine=platform.machine(),python=platform.python_version(),small_load_seconds=small_load,turbo_warmup_seconds=warmup,scope='New work executed on actual timestamps, not backdated to Oct-Nov',comparison_limit='Engines, precision and hardware differ; timings compare whole configurations, not model architecture alone',accuracy_status='Pending human reference',existing_health_transcript='Copied from prior pilot, not regenerated',review_decision='User requested automatic comparisons only'))
print('COMPLETE',flush=True)
