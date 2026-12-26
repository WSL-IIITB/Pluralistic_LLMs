from pathlib import Path
from collections import Counter
from datetime import datetime
from zoneinfo import ZoneInfo
import json,csv,html,re,hashlib,zipfile,os
O=Path(os.environ.get('RADIO_RESULTS_DIR', Path(__file__).resolve().parent/'results')).expanduser().resolve()
J=lambda p:json.loads(p.read_text())
cat=J(O/'catalogue.json');metrics=J(O/'comparison_metrics.json');run=J(O/'run_metadata.json')
ids=['acac948722de','5bbe84c71783','e318a71fe346']
esc=html.escape

def csvout(path,rows):
 with path.open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def clock(s):return f'{int(s)//60:02}:{int(s)%60:02}'
def flags(seg):
 text=seg['text'];tokens=text.split();tri=list(zip(tokens,tokens[1:],tokens[2:]));counts=Counter(tri);f=[]
 if '\ufffd' in text:f.append('Unicode replacement character')
 if counts and max(counts.values())>=4:f.append('Same 3-word sequence repeated at least 4 times')
 if seg.get('avg_logprob') is not None and seg['avg_logprob']<-1:f.append('Average log probability below -1')
 if seg.get('no_speech_prob') is not None and seg['no_speech_prob']>0.6:f.append('No-speech probability above 0.6')
 return f
allflags=[];diagnostics=[]
for p in sorted((O/'comparison').glob('*.json'))+sorted((O/'full_transcripts').glob('*.json')):
 d=J(p);count=0;dur=d.get('audio_seconds',d.get('excerpt_duration_seconds'))
 for i,s in enumerate(d['segments'],1):
  assert 0<=s['start']<=s['end']
  if p.parent.name=='comparison':assert 30<=s['start']<=s['end']<=150
  else:assert s['end']<=dur+0.1
  ff=flags(s)
  if ff:
   count+=1;allflags.append(dict(file=str(p.relative_to(O)),station=d['station'],segment=i,start_seconds=s['start'],end_seconds=s['end'],flags='; '.join(ff),text=s['text'],status='Heuristic only; listen to confirm'))
 diagnostics.append(dict(file=str(p.relative_to(O)),station=d['station'],segments=len(d['segments']),flagged_segments=count,review_status='Not human reviewed'))
csvout(O/'Review_Flags.csv',allflags);(O/'diagnostics.json').write_text(json.dumps(diagnostics,indent=2))
fulls=[J(p) for p in sorted((O/'full_transcripts').glob('*.json'))]
fullMinutes=sum(d.get('audio_seconds',d.get('excerpt_duration_seconds',0)) for d in fulls)/60
# Candidate annotations remain visibly provisional, never promoted to verified evidence.
themes={'acac948722de':'Livestock care and farming livelihoods','5bbe84c71783':'Foundational education, curriculum and teacher training','e318a71fe346':'Questions and hesitancy discussed in a historical vaccination programme'}
evidence=[]
for id in ids:
 d=J(O/'comparison'/f'{id}_turbo.json');s=d['segments'][0]
 evidence.append(dict(topic=d['topic'],station=d['station'],recording_id=id,timestamp=f"{clock(s['start'])}-{clock(s['end'])}",quote=s['text'],theme=themes[id],status='Candidate based on metadata and automatic text. Listening pending.',source_url=d['source_page']))
csvout(O/'Candidate_Themes.csv',evidence)
data=dict(catalogue=cat,metrics=metrics,evidence=evidence,fullMinutes=round(fullMinutes,3),diagnostics=diagnostics)
(O/'presentation_data.json').write_text(json.dumps(data,ensure_ascii=False,indent=2))
# Self-contained plots for slides.
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':12})
small=[next(x['runtime_seconds'] for x in metrics if x['recording_id']==i and x['model']=='small') for i in ids]
turbo=[next(x['runtime_seconds'] for x in metrics if x['recording_id']==i and x['model']=='large-v3-turbo') for i in ids]
fig,ax=plt.subplots(figsize=(11,5.5));x=list(range(3));ax.bar([v-.19 for v in x],small,.38,label='small / faster-whisper / CPU INT8',color='#34556F');ax.bar([v+.19 for v in x],turbo,.38,label='large-v3-turbo / MLX / GPU',color='#B29257')
ax.set_xticks(x,['Kumaon Vani','Gurgaon Ki Awaaz','CR Connect']);ax.set_ylabel('Processing time (seconds)');ax.set_title('Same 120-second clips: measured configuration timings',loc='left',fontweight='bold',pad=20)
for container in ax.containers:ax.bar_label(container,fmt='%.1f',padding=4)
ax.set_ylim(0,max(small)*1.28);ax.legend(frameon=False,loc='upper right',fontsize=10);ax.spines[['top','right']].set_visible(False)
fig.text(.11,.025,'Single timed run per clip. Hardware and engines differ. These results do not measure accuracy.',fontsize=10,color='#555')
fig.tight_layout(rect=[0,.06,1,1]);fig.savefig(O/'PPT_Model_Timing.png',dpi=180);plt.close(fig)
fig,ax=plt.subplots(figsize=(10,5));labels=['Agriculture: Kumaon Vani','Education: Gurgaon Ki Awaaz','Health: CR Connect (existing)'];minutes=[next(d.get('audio_seconds',d.get('excerpt_duration_seconds'))/60 for d in fulls if d['recording_id']==id) for id in ids]
ax.barh(labels,minutes,color=['#34556F','#34556F','#B29257']);ax.invert_yaxis();ax.set_xlabel('Full recording duration (minutes)');ax.set_xlim(0,max(minutes)*1.2);ax.bar_label(ax.containers[0],fmt='%.1f min',padding=5);ax.set_title('Three topics now have full automatic transcript drafts',loc='left',fontweight='bold',pad=18);ax.spines[['top','right']].set_visible(False);fig.text(.12,.02,'Two new full drafts plus one retained health draft. Listening review and accuracy scores remain pending.',fontsize=9);fig.tight_layout(rect=[0,.05,1,1]);fig.savefig(O/'PPT_Transcript_Coverage.png',dpi=180);plt.close(fig)

s=sum(small);t=sum(turbo);ratio=s/t
parts=['''<!doctype html><html lang="en"><meta charset="utf-8"><title>Radio pilot follow-up results</title><style>
body{font:17px/1.6 system-ui,sans-serif;color:#263444;background:#faf9f6;max-width:1180px;margin:40px auto;padding:0 25px}h1,h2{color:#253b50}h1{font-size:38px}h2{margin-top:50px;border-bottom:1px solid #ccd3d8;padding-bottom:10px}p{max-width:1050px}table{border-collapse:collapse;width:100%;background:white;font-size:15px}th,td{padding:12px;border-bottom:1px solid #d9dee3;text-align:left;vertical-align:top}th{background:#34556f;color:white}pre{white-space:pre-wrap;font:16px/1.8 system-ui;background:#fff;padding:18px;max-height:420px;overflow:auto;border:1px solid #ddd}.pair{display:grid;grid-template-columns:1fr 1fr;gap:20px}.note{background:#f0e8d5;padding:16px;border-left:4px solid #9a783b}.metric{font-size:24px;font-weight:650}img{max-width:100%}a{color:#2b6081}audio{width:100%}nav{margin:25px 0}small{color:#5b6570}@media(max-width:800px){.pair{grid-template-columns:1fr}}@media print{pre{max-height:none}audio,nav{display:none}}
</style><h1>Radio pilot: evidence beyond the demo</h1>''']
local=datetime.fromisoformat(run['created_at']).astimezone(ZoneInfo('Asia/Kolkata'))
parts.append(f'<p>Executed {local:%d %B %Y, %H:%M IST}. Uses the existing downloaded archive. No paid APIs or new downloads.</p><p class="note">All transcripts and candidate themes are automatic drafts. No human reference exists, so word error rate and an accuracy winner are unavailable. This work is dated when executed, not retrospectively assigned to October-November.</p><nav><a href="#comparison">Compare and listen</a> | <a href="#full">Full transcripts</a> | <a href="#ppt">What to show in the PPT</a></nav>')
parts.append(f'<p class="metric">15 files verified / 6 stations / 5.93 hours archived</p><p class="metric">6 matched model runs / 2 new full drafts / {fullMinutes:.1f} minutes of full programme drafts</p>')
parts.append('<h2>What is new</h2><ul><li>Revalidated all original files through full decoding and SHA-256 checksums.</li><li>Ran both models on the exact same three 30-150 second excerpts with Hindi specified.</li><li>Added full education and agriculture drafts, retaining the earlier health transcript.</li><li>Prepared candidate themes and a segment-level review queue with timestamps.</li></ul>')
parts.append(f'<h2>Measured comparison</h2><p>The CPU configuration took {s:.1f} seconds in total; the GPU configuration took {t:.1f} seconds for the same six minutes of audio. The measured configuration speed ratio was {ratio:.2f}x. This is a single-run pipeline comparison, not an isolated model benchmark.</p><img src="PPT_Model_Timing.png" alt="Processing time by station and configuration"><p>Model load is excluded. The MLX model received a one-second warm-up. The first CPU inference may include lazy initialization. Engines, precision and hardware differ. Both use Hindi, transcription mode, temperature zero, greedy decoding and no previous-text conditioning.</p>')
parts.append('<table><tr><th>Station</th><th>Configuration</th><th>Seconds</th><th>Real-time factor</th><th>Words</th></tr>')
for r in metrics:parts.append(f"<tr><td>{esc(r['station'])}</td><td>{esc(r['model'])} / {esc(r['device'])}</td><td>{r['runtime_seconds']:.2f}</td><td>{r['realtime_factor']:.3f}</td><td>{r['word_count']}</td></tr>")
parts.append('</table><p>Real-time factor is processing seconds divided by audio seconds. Lower is faster. Word count differences are not evidence of accuracy.</p>')
parts.append('<h2 id="comparison">Listen and compare the exact same clips</h2><p>Playback below starts at 00:30 of each original. Transcript timestamps use the original recording clock. Output text is preserved unchanged.</p>')
for id in ids:
 r=next(x for x in cat if x['recording_id']==id);parts.append(f'<h3>{esc(r["station"])}: {esc(r["topic"])}</h3><audio controls preload="none" src="clips/{id}_30-150s.wav"></audio><div class="pair">')
 for tag,label in [('small','small / CPU INT8'),('turbo','large-v3-turbo / GPU')]:
  d=J(O/'comparison'/f'{id}_{tag}.json');txt='\n'.join(f"[{clock(x['start'])}-{clock(x['end'])}] {x['text']}" for x in d['segments']);parts.append(f'<section><h4>{label}</h4><pre>{esc(txt)}</pre><a href="comparison/{id}_{tag}.txt">Open transcript</a></section>')
 parts.append('</div>')
parts.append('<h2>Review flags and limits</h2><p>Flags identify Unicode replacement characters, the same three-word sequence repeated at least four times, average log probability below -1, or no-speech probability above 0.6. Thresholds are review heuristics, not validated error detectors. Confidence values are not calibrated across models. Unflagged passages may still be wrong.</p><p>The Gurgaon turbo sample visibly repeats phrases and contains truncated text. Faster processing does not establish superior accuracy.</p><table><tr><th>Output</th><th>Segments</th><th>Flagged for review</th></tr>')
for d in diagnostics:parts.append(f'<tr><td>{esc(d["file"])}</td><td>{d["segments"]}</td><td>{d["flagged_segments"]}</td></tr>')
parts.append('</table><p><a href="Review_Flags.csv">Download the complete review queue</a></p>')
parts.append('<h2 id="full">Full programme drafts</h2><img src="PPT_Transcript_Coverage.png" alt="Duration of full transcript programme drafts"><ul>')
for p in sorted((O/'full_transcripts').glob('*.txt')):parts.append(f'<li><a href="full_transcripts/{p.name}">{esc(p.name)}</a> (<a href="full_transcripts/{p.stem}.srt">SRT subtitles</a>)</li>')
parts.append('</ul><p>The education and agriculture drafts use large-v3-turbo provisionally. No accuracy comparison selected a winner. The health transcript is the earlier output, copied unchanged, and its historical COVID context must be retained.</p>')
parts.append('<h2>Candidate themes, not verified findings</h2><table><tr><th>Topic / station</th><th>Time</th><th>Automatic text</th><th>Candidate theme</th></tr>')
for e in evidence:parts.append(f'<tr><td>{esc(e["topic"])} / {esc(e["station"])}</td><td>{e["timestamp"]}</td><td lang="hi">{esc(e["quote"])}</td><td>{esc(e["theme"])}<br><strong>Listening pending</strong></td></tr>')
parts.append('</table><p>These are pointers for review, not evidence of prevalence or verified community opinions. Do not use them as established persona findings until checked against audio and other sources.</p>')
parts.append(f'''<h2 id="ppt">What we can show in the PPT</h2><ol>
<li><strong>Beyond the demo:</strong> 15 existing files revalidated, with a cleaned catalogue and traceable source metadata.</li>
<li><strong>Matched model experiment:</strong> three identical two-minute Hindi clips, six runs, and the timing chart above. Report {s:.1f}s CPU versus {t:.1f}s GPU as configuration timings, not accuracy.</li>
<li><strong>Expanded transcript coverage:</strong> two new full programmes plus the retained health episode, totalling {fullMinutes:.1f} minutes across all three topics.</li>
<li><strong>Quality challenges:</strong> show the Gurgaon repeated-text example and the review queue. Explain why automatic output needs listening review.</li>
<li><strong>Persona preparation:</strong> show the candidate-theme table with source, timestamp and pending-review status. No completed persona claim.</li>
</ol><h2>Files and reproducibility</h2><p><a href="Audio_Catalogue.csv">Full catalogue CSV</a> | <a href="Model_Comparison.csv">Run measurements</a> | <a href="Candidate_Themes.csv">Candidate themes</a></p><p>run_pilot.py performs offline validation, extraction and transcription using cached models. build_report.py derives the review flags, report and plots. run_metadata.json records execution dates and timing limitations. The source recordings and earlier transcripts remain unchanged.</p></html>''')
(O/'Radio_Results.html').write_text('\n'.join(parts))
(O/'PPT_Talking_Points.txt').write_text(f'''RADIO FOLLOW-UP: PPT EVIDENCE\nActual execution: {local:%d %B %Y}\n\n1. Archive validation\n15 existing recordings, 6 stations, 5.93 hours. All full decodes and stored hashes matched. No new recording count claimed.\n\n2. Matched configuration comparison\nThree 120-second Hindi clips, six runs. CPU small: {s:.1f}s total. GPU large-v3-turbo: {t:.1f}s total. Observed configuration ratio: {ratio:.2f}x. Single-run results; hardware and engines differ. Accuracy pending.\n\n3. Full draft coverage\nTwo new full transcripts (education and agriculture), plus the retained health transcript: {fullMinutes:.1f} minutes across three topics. Automatic drafts, not reviewed transcripts.\n\n4. Challenge and response\nObserved repetition and truncated text even in the larger model. Added timestamped review flags and kept raw wording. GPU execution initially failed inside the sandbox; authorised local execution enabled the cached model.\n\n5. Persona preparation\nThree candidate themes linked to programme, source and timestamp. Listening and corroboration required before using them as findings.\n\nLearning\nAudio integrity is different from transcript accuracy. A faster configuration is not necessarily more accurate. Matched excerpts make output comparisons reproducible. Metadata preserves attribution.\n\nDo not claim WER, verified accuracy improvement, completed persona generation, or October-November execution for these new runs.\n''')
print(json.dumps(dict(hours=sum(r['minutes'] for r in cat)/60,small_total=s,turbo_total=t,ratio=ratio,full_minutes=fullMinutes,flagged_segments=len(allflags),outputs=len(diagnostics)),indent=2))
