"""Create standard M4A playback copies of segmented Mixcloud originals."""
import json
from pathlib import Path
import av
from collect import P,validate,digest,save
from config import load_manifest
rows=load_manifest();(P/'playback').mkdir(exist_ok=True)
for r in rows:
 if r['station']!='CR Connect' or r['status']!='downloaded':continue
 target=P/'playback'/(r['id']+'.m4a')
 with av.open(r['file']) as src,av.open(str(target),'w') as out:
  stream=src.streams.audio[0];dst=out.add_stream_from_template(stream)
  for packet in src.demux(stream):
   if packet.dts is None:continue
   packet.stream=dst;out.mux(packet)
 if abs(validate(target)-r['duration_seconds'])>1:raise ValueError('Playback duration differs from original')
 r.update(playback_file=str(target),playback_sha256=digest(target))
save(rows)
