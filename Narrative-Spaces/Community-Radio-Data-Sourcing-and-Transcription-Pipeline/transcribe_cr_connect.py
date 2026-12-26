"""Full Hindi transcription of the user-selected CR Connect episode using MLX."""
import json,time,os
from datetime import datetime,timezone
from pathlib import Path
from config import P, load_manifest
os.environ.setdefault('HF_HOME',str(P/'models'/'hf'))
os.environ.setdefault('HF_HUB_DISABLE_XET','1')
import av,numpy as np
import mlx_whisper

def audio_array(path):
 chunks=[]
 with av.open(str(path)) as c:
  res=av.AudioResampler(format='fltp',layout='mono',rate=16000)
  for frame in c.decode(audio=0):
   for out in res.resample(frame):chunks.append(out.to_ndarray().reshape(-1))
  for out in res.resample(None):chunks.append(out.to_ndarray().reshape(-1))
 return np.concatenate(chunks).astype(np.float32)
def clock(s):
 ms=round(s*1000);h,ms=divmod(ms,3600000);m,ms=divmod(ms,60000);sec,ms=divmod(ms,1000)
 return f'{h:02}:{m:02}:{sec:02},{ms:03}'
def main():
 (P/"transcripts").mkdir(parents=True,exist_ok=True)
 r=next(r for r in load_manifest() if r['id']=='e318a71fe346')
 model='mlx-community/whisper-large-v3-turbo'
 audio=audio_array(r.get('playback_file',r['file']));duration=len(audio)/16000
 print(f'Decoded complete recording: {duration:.3f} seconds',flush=True)
 start=time.monotonic()
 result=mlx_whisper.transcribe(audio,path_or_hf_repo=model,language='hi',task='transcribe',verbose=True,condition_on_previous_text=False,temperature=(0.0,0.2,0.4),word_timestamps=False)
 runtime=round(time.monotonic()-start,2)
 dest=P/'transcripts'/'CR_Connect_Vaccination_Myths_Hindi'
 dest.with_name(dest.name+'_raw').with_suffix('.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
 segments=[]
 for s in result['segments']:
  segments.append(dict(start=round(min(max(0,s['start']),duration),3),end=round(min(max(s['start'],s['end']),duration),3),raw_model_start=s['start'],raw_model_end=s['end'],text=s['text'].strip(),avg_logprob=s.get('avg_logprob'),no_speech_prob=s.get('no_speech_prob'),temperature=s.get('temperature')))
 data=dict(recording_id=r['id'],station=r['station'],title=r['title'],topic=r['topic'],source_file=r['file'],source_page=r['page'],publication_date=r['date'],model=model,engine='mlx-whisper',language='hi',language_mode='Hindi explicitly selected, not automatically detected',scope='full recording',excerpt_start_seconds=0,excerpt_duration_seconds=duration,runtime_seconds=runtime,created_at=datetime.now(timezone.utc).isoformat(),review_status='Automatic draft; no reference transcript or full listening review',segments=segments)
 dest.with_suffix('.json').write_text(json.dumps(data,ensure_ascii=False,indent=2))
 header=f"CR Connect — COVID-19 Vaccination: Myths Around Vaccination\nHindi transcript | Full recording: {clock(duration)}\nModel: {model} (local, free)\nSource publication date: 4 March 2021\nAutomatic draft; speaker identities and exact wording have not been verified.\nTimestamps refer to the full audio. Historical programme content is transcribed as spoken.\n\n"
 dest.with_suffix('.txt').write_text(header+'\n\n'.join(f"[{clock(s['start'])[:-4]}–{clock(s['end'])[:-4]}] {s['text']}" for s in segments))
 dest.with_suffix('.srt').write_text('\n\n'.join(f"{i}\n{clock(s['start'])} --> {clock(s['end'])}\n{s['text']}" for i,s in enumerate(segments,1))+'\n')
 print(f'COMPLETE: {len(segments)} segments; {runtime}s processing; {dest}',flush=True)
if __name__=='__main__':main()
