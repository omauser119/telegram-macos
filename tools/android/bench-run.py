#!/usr/bin/env python3
"""Record actual SurfaceFlinger intervals; never substitute startup/pacing test numbers for FPS."""
import importlib.util, json, sys
from pathlib import Path
spec=importlib.util.spec_from_file_location("upstream","packages/Loom/Devkit/android/measure.py")
m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
old=m.fling_rows
samples=[]
def record(scene,result):
    hz,gaps,late,frames,lasted,work,waits,active=result
    if not gaps or sum(gaps)<=0: raise m.Refused("empty present intervals")
    row={"scene":scene,"vsync_hz":hz,"gaps_ms":gaps,"missed_vsyncs":late,"presented_frames":frames,
         "fps":1000*len(gaps)/sum(gaps),"p95_ms":m.percentile(gaps,.95),"p99_ms":m.percentile(gaps,.99),
         "jank_share":sum(g>1.5*1000/hz for g in gaps)/len(gaps)}
    samples.append(row)
    Path("out/presents.json").write_text(json.dumps(samples,indent=2)+"\n")
    return old(scene,result)+[(f"{scene}: presented FPS during scrolling","fps",row["fps"]),(f"{scene}: p99","ms",row["p99_ms"])]
m.fling_rows=record
m.main()
if len(samples)<6: raise SystemExit(f"insufficient validated UI samples: {len(samples)}, need 6")
