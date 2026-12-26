"""Flag uncertain automatic segments without inventing corrections."""
import json
from pathlib import Path
from collections import Counter
def clock(s):
 ms=round(s*1000);h,ms=divmod(ms,3600000);m,ms=divmod(ms,60000);sec,ms=divmod(ms,1000)
 return f'{h:02}:{m:02}:{sec:02},{ms:03}'
from config import P, load_manifest
base=P/'transcripts'/'CR_Connect_Vaccination_Myths_Hindi'
d=json.loads(base.with_suffix('.json').read_text())
flags=[]
for s in d['segments']:
 reasons=[]
 if s.get('raw_model_end',s['end'])>d['excerpt_duration_seconds']+0.1:reasons.append('model timestamp exceeds audio end; possible invented ending')
 if s.get('avg_logprob',0)<-1:reasons.append('low decoder confidence')
 if s.get('no_speech_prob',0)>0.6:reasons.append('possible non-speech')
 if s.get('temperature',0)>0:reasons.append('fallback decoding used')
 words=s['text'].split();ngrams=[tuple(words[i:i+4]) for i in range(max(0,len(words)-3))]
 if ngrams and max(Counter(ngrams).values())>=3:reasons.append('repeated phrase')
 s['review_flags']=reasons
 if reasons:flags.append(s)
d['quality_notes']={'flagged_segments':len(flags),'total_segments':len(d['segments']),'method':'Automatic confidence/repetition heuristics; no reference transcript and no measured word accuracy','flags_do_not_prove_errors':True}
base.with_suffix('.json').write_text(json.dumps(d,ensure_ascii=False,indent=2))
header=f"CR Connect — COVID-19 Vaccination: Myths Around Vaccination\nFull Hindi transcript | Duration: {clock(d['excerpt_duration_seconds'])}\nModel: {d['model']} | Source date: 4 March 2021\nAutomatic draft, not a verified verbatim transcript. [जाँच आवश्यक] marks automatically flagged passages; unmarked text may also contain errors.\nHistorical programme content is transcribed as spoken, without factual rewriting.\n\n"
base.with_suffix('.txt').write_text(header+'\n\n'.join(f"[{clock(s['start'])[:-4]}–{clock(s['end'])[:-4]}] "+('[जाँच आवश्यक] ' if s['review_flags'] else '')+s['text'] for s in d['segments']))
notes=f"# CR Connect transcription review\n\nFull recording processed: {d['excerpt_duration_seconds']/60:.2f} minutes. Model: `{d['model']}`. Hindi was explicitly selected.\n\n{len(flags)} of {len(d['segments'])} segments were automatically flagged for review. Flags are not an accuracy measurement. No reference transcript or full listening review was available. The earlier samples use different recordings, so no like-for-like accuracy improvement has been measured.\n\nThe raw JSON and SRT retain the model's text; no guessed speaker names or factual corrections have been inserted. Read the TXT version to see review markers.\n\n"
for s in flags:notes+=f"- {clock(s['start'])[:-4]}–{clock(s['end'])[:-4]}: {', '.join(s['review_flags'])}\n"
base.with_name(base.name+'_review').with_suffix('.md').write_text(notes)
assert all(0<=s['start']<=s['end']<=d['excerpt_duration_seconds']+0.001 for s in d['segments'])
assert base.with_suffix('.srt').exists()
print(d['quality_notes'])
