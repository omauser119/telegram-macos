#!/usr/bin/env python3
"""Record actual SurfaceFlinger intervals; never substitute startup/pacing test numbers for FPS."""
import importlib.util, json, sys, os, time, gzip
from pathlib import Path
spec=importlib.util.spec_from_file_location("upstream","packages/Loom/Devkit/android/measure.py")
m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
# Preserve real atrace evidence separately from accepted-present summary.
original_adb=m.Phone.adb
trace_index=0
def trace_adb(self,*args,**kwargs):
    global trace_index
    value=original_adb(self,*args,**kwargs)
    if args==("shell","atrace --async_stop"):
        trace_index+=1
        with gzip.open(Path(os.environ["BENCH_RUNNER_SAMPLE"])/f"atrace-{trace_index:02d}.gz","wb") as out:
            out.write(value.encode() if isinstance(value,str) else value)
    return value
m.Phone.adb=trace_adb
# Keep the entire 1.5s observation window as well as upstream's moving-only result:
# the latter deliberately ends at a stationary gap, which can hide a real stall.
original_glide=m.glide_of
def full_glide(shown,pieces,start):
    window=m.GLIDE*1000
    events=[t-start for t in shown if start <= t < start+window]
    row={"scene":scene_name,"observation_ms":window,"present_ms_after_lift":events,"fixed_window_fps":len(events)*1000/window}
    with (Path(os.environ["BENCH_RUNNER_SAMPLE"])/"gesture-windows.jsonl").open("a") as out:
        print(json.dumps(row),file=out)
    return original_glide(shown,pieces,start)
m.glide_of=full_glide
# Save evidence of each distinct scene before its first instrumented swipe.
original_flings=m.flings
def scenes(phone,pid,layer,down,feel):
    global scene_name
    scene_name="chats" if down else "history"
    (Path(os.environ["BENCH_RUNNER_SAMPLE"])/(scene_name+".png")).write_bytes(phone.adb("exec-out","screencap","-p",text=False))
    return original_flings(phone,pid,layer,down,feel)
m.flings=scenes
old=m.fling_rows
samples=[]
def record(scene,result):
    hz,gaps,late,frames,lasted,work,waits,active=result
    if not gaps or sum(gaps)<=0: raise m.Refused("empty present intervals")
    row={"scene":scene,"vsync_hz":hz,"gaps_ms":gaps,"missed_vsyncs":late,"presented_frames":frames,
         "fps":1000*len(gaps)/sum(gaps),"p95_ms":m.percentile(gaps,.95),"p99_ms":m.percentile(gaps,.99),
         "jank_share":sum(g>1.5*1000/hz for g in gaps)/len(gaps)}
    samples.append(row)
    (Path(os.environ["BENCH_RUNNER_SAMPLE"])/"presents.json").write_text(json.dumps(samples,indent=2)+"\n")
    return old(scene,result)+[(f"{scene}: presented FPS during scrolling","fps",row["fps"]),(f"{scene}: p99","ms",row["p99_ms"])]
m.fling_rows=record
# A counted() round can fail after fling_rows already ran (thermal/rest checks).
# Do not keep samples from discarded attempts in the accepted presents.json.
counted=m.counted
def accept_only(phone, number, name, part):
    offset=len(samples)
    def tracked(p, feel):
        del samples[offset:]
        return part(p,feel)
    result=counted(phone,number,name,tracked)
    if result[1] is None:
        del samples[offset:]
    (Path(os.environ["BENCH_RUNNER_SAMPLE"])/"presents.json").write_text(json.dumps(samples,indent=2)+"\n")
    return result
m.counted=accept_only
m.main()
if sorted(s["scene"] for s in samples)!=["Chat list","Long chat"]: raise SystemExit(f"insufficient validated UI samples: {len(samples)}, need both text scenes")
# Same production chat UI, but media-specific stress fixtures intentionally isolated from the text benchmark.
out=Path(os.environ["BENCH_RUNNER_SAMPLE"]); phone=m.Phone(); old_awake=phone.setting("global",m.AWAKE); prior=phone.shell("getprop "+m.ARGUMENTS)
try:
    phone.put_setting("global",m.AWAKE,7); phone.shell("am force-stop "+m.PACKAGE)
    phone.shell("run-as "+m.PACKAGE+" rm -rf files/sample")
    phone.hand_over(m.SAMPLE,"--stress-media")
    since,pid=m.begin(phone); until=time.monotonic()+90
    while time.monotonic()<until:
        logs=phone.logs(since,"--pid="+str(pid))
        mark=phone.shell("run-as "+m.PACKAGE+" cat files/sample/stress-peer 2>/dev/null || true")
        if "StressChat: seeded 300 messages per history, rate 0" in logs and mark=="8597704992": break
        if not phone.pid(): raise m.Refused("client exited before real media scene appeared")
        time.sleep(1)
    else: raise m.Refused("history seeding and opening a specific real media chat were not both confirmed")
    time.sleep(3); layer=phone.layer()
    if not layer: raise m.Refused("media chat surface not found")
    scene_name="photos-and-animated-stickers"
    (out/"media-before.png").write_bytes(phone.adb("exec-out","screencap","-p",text=False))
    time.sleep(.3); (out/"media-next.png").write_bytes(phone.adb("exec-out","screencap","-p",text=False))
    services=phone.shell("dumpsys activity services "+m.PACKAGE)
    (out/"media-services.txt").write_text(services)
    if not all(n in services for n in ["ImageDecodeService","LottieRenderService"]):
        raise m.Refused("media benchmark did not observe both real isolated helpers; do not attribute FPS to TGS or pictures")
    def feel():
        reason=m.slowness(phone.heat(),m.HOT)
        if reason: raise m.Spoiled(reason)
    data=original_flings(phone,pid,layer,False,feel); record("Photos and animated stickers",data)
    print("Photos and animated stickers:",json.dumps({k:v for k,v in samples[-1].items() if k!="gaps_ms"}))
finally:
    phone.shell("am force-stop "+m.PACKAGE); phone.put_setting("global",m.AWAKE,old_awake); phone.hand_over(prior)

