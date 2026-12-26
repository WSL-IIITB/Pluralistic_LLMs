"""Three original-language 120-second tests; timestamps retain original offsets."""
import json,time,wave,os
from pathlib import Path
import av,numpy as np
from faster_whisper import WhisperModel
from config import P, load_manifest

def excerpt(source,target,start=30,seconds=120):
 chunks=[];end=start+seconds
 with av.open(source) as c:
  res=av.AudioResampler(format='s16',layout='mono',rate=16000)
  elapsed=0
  for frame in c.decode(audio=0):
   for out in res.resample(frame):
    a=out.to_ndarray().reshape(-1);t=elapsed;elapsed+=len(a)/16000
    lo=max(0,round((start-t)*16000));hi=min(len(a),round((end-t)*16000))
    if hi>lo:chunks.append(a[lo:hi])
   if elapsed>=end:break
 if not chunks:raise ValueError('No audio in requested excerpt')
 a=np.concatenate(chunks)
 with wave.open(str(target),'wb') as w:w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes(a.tobytes())
 return len(a)/16000

def main():
 out=P/'transcripts';out.mkdir(parents=True,exist_ok=True)
 model=WhisperModel('small',device='cpu',compute_type='int8',download_root=str(P/'models'),local_files_only=os.environ.get('RADIO_OFFLINE','0')=='1')
 rows=load_manifest()
 choices=[('Kumaon Vani','Agriculture'),('mattoli','Health'),('alagappa','Education')]
 for station,topic in choices:
  r=next((r for r in rows if r['station']==station and r['topic']==topic and r['status']=='downloaded'),None)
  if r is None:continue
  if (out/(r['id']+'.json')).exists():continue
  dest=out/r['id'];wav=dest.with_suffix('.wav');duration=excerpt(r['file'],wav)
  with wave.open(str(wav),'rb') as w: audio=np.frombuffer(w.readframes(w.getnframes()),dtype=np.int16).astype(np.float32)/32768.0
  begin=time.monotonic();segments,info=model.transcribe(audio,beam_size=5,vad_filter=True,task='transcribe',condition_on_previous_text=False)
  segs=[dict(start=round(min(s.start,duration)+30,2),end=round(min(s.end,duration)+30,2),raw_model_end=round(s.end+30,2),text=s.text,avg_logprob=s.avg_logprob,no_speech_prob=s.no_speech_prob) for s in segments]
  data=dict(recording_id=r['id'],station=station,topic=topic,source_file=r['file'],model='faster-whisper small',device='cpu',compute_type='int8',language=info.language,language_probability=info.language_probability,excerpt_start_seconds=30,excerpt_duration_seconds=duration,runtime_seconds=round(time.monotonic()-begin,2),review_status='Automatic draft; not checked by a native speaker',segments=segs)
  dest.with_suffix('.json').write_text(json.dumps(data,ensure_ascii=False,indent=2))
  dest.with_suffix('.txt').write_text(f"{station} | {topic} | detected language: {info.language}\nAutomatic draft — human review required. Times refer to full original.\n\n"+'\n'.join(f"[{s['start']:.2f}–{s['end']:.2f}] {s['text']}" for s in segs))
  print(station,info.language,len(segs),data['runtime_seconds'],flush=True)
if __name__=='__main__':main()
