#!/usr/bin/env python3
"""QA-only FPS capture for the pinned 0.3 Telegram Android debug client.

Measure SurfaceFlinger *actual present* times on the app's own SurfaceView.
Record fixed-duration on-device input windows and raw timestamps. No display-Hz
or CPU microbench substitution. No account credentials/network access.
"""
import argparse, csv, gzip, hashlib, io, json, math, re, shlex, statistics
import subprocess, threading, time, zipfile, tarfile
from pathlib import Path
from PIL import Image, ImageChops, ImageDraw, ImageStat

PKG="org.telegram.loom.preview"
ACT=PKG+"/org.telegram.loom.android.LoomHostActivity"
ENV={"TG_OFFLINE_SEED_CHATS":"200","TG_OFFLINE_SEED_ONLINE":"1","TG_OFFLINE_SEED_MESSAGES":"1"}
WRAP="wrap."+PKG
SWIPE_MS=1800
NEVER=2**63-1
OUT=Path("out/bench")
def run(*cmd, data=None, text=True, timeout=120, check=True):
    p=subprocess.run(cmd,input=data,capture_output=True,timeout=timeout)
    if p.returncode and check: raise RuntimeError(f"{cmd[:3]} failed: {p.stderr.decode(errors='replace')[-600:]}")
    return p.stdout.decode(errors="replace").replace("\r\n","\n") if text else p.stdout
def adb(*args,**kw): return run("adb",*args,**kw)
def shell(s,**kw): return adb("shell",s,**kw)
def screenshot(path):
    path.write_bytes(adb("exec-out","screencap","-p",text=False))
    with Image.open(path) as im: return im.convert("RGB")
def words(path):
    t=run("tesseract",str(path),"stdout","--psm","11","tsv",timeout=30)
    rows=[]
    for r in csv.DictReader(t.splitlines(),delimiter="\t"):
        if r.get("text","").strip():
            rows.append((r["text"],tuple(int(r[k]) for k in ("left","top","width","height"))))
    return rows
def ocr_lines(path):
    rows=words(path); lines=[]
    for text,(x,y,w,h) in sorted(rows,key=lambda r:(r[1][1],r[1][0])):
        groups=[g for g in lines if abs(g[0]-y)<max(9,h//2)]
        if groups: groups[0][1].append((x,y,w,h,text))
        else: lines.append((y,[(x,y,w,h,text)]))
    out=[]
    for _,line in lines:
        line.sort()
        s=" ".join(a[4] for a in line)
        x0,y0,x1,y1=min(a[0] for a in line),min(a[1] for a in line),max(a[0]+a[2] for a in line),max(a[1]+a[3] for a in line)
        out.append((s,(x0,y0,x1,y1)))
    return out
def focused():
    report=shell("dumpsys window")
    return any(PKG in line for line in report.splitlines() if "mCurrentFocus=" in line)
def pid():
    p=shell("pidof "+PKG+" || true").split()
    return int(p[0]) if p else None
def close_sample():
    shell("am force-stop "+PKG)
    shell("run-as "+PKG+" rm -rf files/sample")
def install(apk):
    shell("am force-stop "+PKG)
    adb("uninstall",PKG,check=False)
    result=adb("install","-t",str(apk),timeout=300)
    if "Success" not in result: raise RuntimeError(result)
    shell("setprop debug.telegram.arguments --sample")
    # The identical QA DEX has an opt-in Application.onCreate environment hook.
    # No zygote wrapping: it breaks ARM64 native translation.
    shell(f"setprop {WRAP} ''")
    assert not shell(f"getprop {WRAP}").strip()
    shell(f"run-as {PKG} mkdir -p files")
    shell(f"run-as {PKG} touch files/.loom-perf-qa")
def fixtures(apk,folder):
    folder.mkdir(parents=True,exist_ok=True)
    im=Image.new("RGB",(640,360)); d=ImageDraw.Draw(im)
    for y in range(0,360,40):
        for x in range(0,640,40):
            d.rectangle((x,y,x+39,y+39),fill=((x*3+y)%256,(x+y*5)%256,(y*7+x)%256))
    im.save(folder/"photo.jpg",quality=92)
    im.transpose(Image.Transpose.FLIP_LEFT_RIGHT).save(folder/"photo.png")
    with zipfile.ZipFile(apk) as z,z.open("assets/app.tar") as stream,tarfile.open(fileobj=stream,mode="r|") as t:
        for e in t:
            if e.isfile() and Path(e.name).name=="menu_apps.tgs":
                data=t.extractfile(e).read()
                assert data[:2]==b"\x1f\x8b"
                animation=json.loads(gzip.decompress(data))
                assert animation["op"]>animation["ip"]
                (folder/"sticker.tgs").write_bytes(data)
                break
        else: raise RuntimeError("Original bundled TGS missing")
    shell("run-as "+PKG+" mkdir -p files/sample-media")
    for f in sorted(folder.iterdir()):
        if not f.is_file(): continue
        adb("shell","-T",f"run-as {PKG} sh -c {shlex.quote('cat > files/sample-media/'+f.name)}",data=f.read_bytes(),text=False)
        actual=shell(f"run-as {PKG} sha256sum files/sample-media/{f.name}").split()[0]
        assert actual==hashlib.sha256(f.read_bytes()).hexdigest(), f.name
def diagnostic(out,label):
    report=shell("logcat -d -v threadtime -s AndroidRuntime:E ActivityTaskManager:I ActivityManager:I Zygote:I libc:F DEBUG:F",timeout=30,check=False)
    (out/(label+"-system-log.txt")).write_text(report)
    p=pid()
    if p:
        log=shell(f"logcat -d --pid={p}",timeout=30,check=False)
        selected=[l for l in log.splitlines() if re.search(r'loom|swift|error|fatal|OfflineAccountSeed|crash|ANR|not found|exception|vulkan',l,re.I)]
        (out/(label+"-app-log.txt")).write_text("\n".join(selected))
    (out/(label+"-state.txt")).write_text(shell("pidof "+PKG+" || true; dumpsys activity activities | grep -E 'mResumedActivity|topResumedActivity|mLastPausedActivity' || true"))
    try:screenshot(out/(label+".png"))
    except Exception as exc:print("Screenshot unavailable:",str(exc),flush=True)
def launch_now():
    try:
        answer=shell("am start -n "+ACT,timeout=20,check=False)
        print("am start (no wait):",answer.strip(),flush=True)
    except subprocess.TimeoutExpired:
        print("Nonblocking am start timed out; collecting process diagnostics instead",flush=True)
class FreshLaunchError(RuntimeError):
    pass
def fresh(out):
    close_sample()
    shell("logcat -c")
    launch_now()
    until=time.monotonic()+120
    started=None
    while time.monotonic()<until:
        p=pid()
        if p and p!=started:
            print("QA sample process",p,flush=True)
            if started is not None:
                diagnostic(out,"sample-process-restarted")
                raise FreshLaunchError("The real client process restarted; no FPS")
            started=p
        if started is not None and p is None:
            diagnostic(out,"sample-process-died")
            raise FreshLaunchError("The real client process died; no FPS")
        if p:
            log=shell(f"logcat -d --pid={p}",timeout=30,check=False)
            if ("verified 200 chats / 1000 history / message lab sample environment" in log and
                "switched to the offline account" in log):
                (out/"verified-environment.json").write_text(json.dumps(ENV))
                break
        time.sleep(.5)
    else:
        diagnostic(out,"sample-launch-timeout")
        raise FreshLaunchError("The identical QA environment / offline account did not become ready; no FPS")
    time.sleep(8)
    if pid()!=p or not focused():
        diagnostic(out,"sample-unfocused")
        raise FreshLaunchError("Telegram process did not remain visible")
    screenshot(out/"account.png")
    print("Offline Telegram sample ready; actual screenshot captured",flush=True)
    return p
def tap_chat(name,out):
    path=out/"account.png"
    rows=ocr_lines(path)
    print("sample chat rows",[(s,box) for s,box in rows],flush=True)
    hits=[box for s,box in rows if re.search(name,s,re.I)]
    if not hits: raise RuntimeError(f"Could not identify {name} in visible list")
    x0,y0,x1,y1=hits[0]
    shell(f"input tap {(x0+x1)//2} {(y0+y1)//2}")
    time.sleep(5)
    if "mInputShown=true" in shell("dumpsys input_method"):
        shell("input keyevent BACK"); time.sleep(2)
    assert focused()
    screenshot(out/"opened.png")
    opened=ocr_lines(out/"opened.png")
    if not any(re.search(name,s,re.I) for s,box in opened if box[1]<220):
        raise RuntimeError(f"Selected row did not visibly open {name}: {opened}")
def parse_latency(raw):
    lines=raw.splitlines()
    if not lines or not lines[0].strip().isdigit(): return 0,[]
    period=int(lines[0])
    rows=[]
    for l in lines[1:]:
        if re.fullmatch(r"\s*\d+\s+\d+\s+\d+\s*",l):
            row=tuple(map(int,l.split()))
            if all(0<n<NEVER for n in row): rows.append(row)
    return period,rows
def layers():
    raw=shell("dumpsys SurfaceFlinger --list")
    out=[]
    for line in raw.splitlines():
        if PKG not in line or "SurfaceView" not in line: continue
        l=re.sub(r"^RequestedLayerState\{(.*?) parentId.*$",r"\1",line.strip())
        out.append(l)
    return out
def latency(layer):
    return parse_latency(shell("dumpsys SurfaceFlinger --latency "+shlex.quote(layer)))
def pick_layer():
    found=layers()
    candidates=[]
    for l in found:
        period,rows=latency(l)
        if period and rows: candidates.append((len(rows),l,period))
    if not candidates: raise RuntimeError("No actual present timestamps for app SurfaceView; refusing to substitute display Hz: "+repr(found))
    _,layer,period=max(candidates)
    if not 15_900_000<=period<=17_500_000: raise RuntimeError(f"Display not ~60 Hz: {period}")
    return layer,period
def pct(xs,p): return sorted(xs)[max(0,math.ceil(len(xs)*p)-1)]
def result(rows,begin,end,period):
    timestamps=sorted(v for v in rows if begin<=v<=end)
    gaps=[(b-a)/1e6 for a,b in zip(timestamps,timestamps[1:])]
    if len(gaps)<10: raise RuntimeError(f"Too few real presents in motion window ({len(timestamps)})")
    duration=(end-begin)/1e9
    return dict(frame_count=len(timestamps),duration_s=duration,
        fps=len(timestamps)/duration, cadence_fps=1000/statistics.mean(gaps),
        frame_ms_p50=statistics.median(gaps),frame_ms_p95=pct(gaps,.95),frame_ms_p99=pct(gaps,.99),
        missed_refreshes=sum(max(0,round(g/(period/1e6))-1) for g in gaps),
        jank_intervals=sum(g>1.5*period/1e6 for g in gaps),total_intervals=len(gaps),
        begin_ns=begin,end_ns=end,period_ns=period,present_ns=timestamps)
def swipe(layer,period,p,up,folder,index):
    assert focused() and pid()==p
    before=screenshot(folder/f"swipe-{index}-before.png")
    w,h=before.size
    start,end=(.75,.29) if up else (.29,.75)
    old={r[1] for r in latency(layer)[1]}; rows=set(old); errors=[]
    halt=threading.Event()
    def collect():
        try:
            while not halt.is_set():
                new_period,new=latency(layer)
                if new_period and abs(new_period-period)>100_000: raise RuntimeError("refresh mode changed")
                ns={r[1] for r in new}
                if len(ns)>=128 and rows and not(rows&ns):
                    raise RuntimeError("SurfaceFlinger ring overrun")
                rows.update(ns); halt.wait(.10)
        except Exception as e: errors.append(str(e));halt.set()
    thread=threading.Thread(target=collect,daemon=True);thread.start()
    try:
        raw=shell(f"cat /proc/uptime; input swipe {w//2} {int(h*start)} {w//2} {int(h*end)} {SWIPE_MS}; cat /proc/uptime",timeout=15)
        vals=[float(l.split()[0]) for l in raw.splitlines() if re.match(r"^\d+\.\d+\s",l)]
        if len(vals)!=2: raise RuntimeError(f"Could not determine Android uptime: {raw}")
        b,e=map(lambda n:int(n*1e9),vals)
        time.sleep(.25)
    finally:
        halt.set();thread.join(timeout=15)
    if errors: raise RuntimeError("; ".join(errors))
    after=screenshot(folder/f"swipe-{index}-after.png")
    rms=statistics.mean(ImageStat.Stat(ImageChops.difference(before,after)).rms)
    if rms<3.0: raise RuntimeError(f"Gesture did not visibly scroll UI, image RMS={rms:.2f}")
    if not 1.65<((e-b)/1e9)<3.5: raise RuntimeError("Unexpected gesture duration")
    r=result(rows-old,b,e,period)
    r["screen_change_rms"]=rms
    print(json.dumps({k:v for k,v in r.items() if k!="present_ns"}),flush=True)
    assert focused() and pid()==p
    time.sleep(2.0)
    return r
SCENES=[("chat-list-200",None,True),("history-1000",r"\b(?:The\s+)?Number\s+[O0]\b",False),("rich-message-lab",r"\bMessage\s+Lab\b",False),("media-photo-tgs",r"\bAlice\s+Cooper\b",False)]
def thermals(folder,when):
    report=shell("dumpsys thermalservice; dumpsys battery",check=False)
    (folder/f"thermal-{when}.txt").write_text(report)
    match=re.search(r"Thermal Status:\s*(\d+)",report)
    if match and int(match[1])!=0:
        raise RuntimeError(f"Thermal status {match[1]} invalidates timing")
def trial(apk,variant,number,fixture_dir):
    out=OUT/variant/f"repeat-{number}";out.mkdir(parents=True,exist_ok=True)
    install(apk);fixtures(apk,fixture_dir)
    report=[]
    for name,chat,up in SCENES:
        folder=out/name;folder.mkdir()
        p=fresh(folder)
        print("SCENARIO",variant,number,name,flush=True)
        trace_started=False
        try:
            thermals(folder,"before")
            if chat:tap_chat(chat,folder)
            layer,period=pick_layer()
            (folder/"surface.txt").write_text(layer+"\n")
            # Each repeat includes two opposite-direction finger drags, measured within
            # the same on-device gesture interval. Raw presents and screenshots attached.
            result_trace=shell(f"atrace --async_start -b 32768 -a {PKG} gfx sched",check=False)
            trace_started="error" not in result_trace.lower()
            data=[swipe(layer,period,p,direction,folder,i+1) for i,direction in enumerate([up,not up])]
            thermals(folder,"after")
            report.append(dict(scenario=name,swipes=data))
        except Exception as exc:
            diagnostic(folder,"measurement-failed")
            report.append(dict(scenario=name,error=str(exc),swipes=[]))
            print("SCENARIO INVALID",name,str(exc),flush=True)
            if pid()!=p: raise FreshLaunchError("The real client died during measurement")
        finally:
            if trace_started:
                trace=adb("shell","atrace --async_stop",check=False)
                with gzip.open(folder/"atrace.txt.gz","wt") as f:f.write(trace)
            (out/"metrics.json").write_text(json.dumps(report,indent=2))
    return report
def summarize(all_results):
    rows=[]
    for variant,rs in all_results.items():
        for scenario,_,_ in SCENES:
            samples=[s for r in rs for v in r if v["scenario"]==scenario for s in v["swipes"]]
            if samples: rows.append(dict(variant=variant,scenario=scenario,swipes=len(samples),
                measured_fps=statistics.median(s["fps"] for s in samples),
                cadence_fps=statistics.median(s["cadence_fps"] for s in samples),
                p95_ms=statistics.median(s["frame_ms_p95"] for s in samples),
                missed_refreshes=sum(s["missed_refreshes"] for s in samples),
                jank_intervals=sum(s["jank_intervals"] for s in samples),total_intervals=sum(s["total_intervals"] for s in samples)))
    (OUT/"summary.json").write_text(json.dumps(rows,indent=2));print(json.dumps(rows,indent=2),flush=True)
    failures=[dict(variant=k,repeat=i+1,scenario=x['scenario'],error=x['error']) for k,rs in all_results.items() for i,r in enumerate(rs) for x in r if 'error' in x]
    (OUT/"invalid.json").write_text(json.dumps(failures,indent=2))
def main():
    global OUT
    p=argparse.ArgumentParser();p.add_argument("--baseline",required=True,type=Path);p.add_argument("--candidate",type=Path)
    p.add_argument("--repeats",type=int,default=3);p.add_argument("--out",type=Path,default=OUT);a=p.parse_args()
    OUT=a.out;OUT.mkdir(parents=True,exist_ok=True)
    (OUT/"device.txt").write_text(shell("getprop ro.build.fingerprint; getprop ro.product.cpu.abilist; getprop ro.dalvik.vm.native.bridge; wm size; wm density; dumpsys display | head -100"))
    apks={"baseline":a.baseline}
    if a.candidate:apks["candidate"]=a.candidate
    (OUT/"apks.json").write_text(json.dumps({k:{"sha256":hashlib.sha256(v.read_bytes()).hexdigest()} for k,v in apks.items()},indent=2))
    reports={k:[] for k in apks}
    try:
        for i in range(a.repeats):
            order=list(apks) if i%2==0 else list(reversed(apks))
            for v in order:
                reports[v].append(trial(apks[v],v,i+1,OUT/"fixtures"))
                summarize(reports)
        if any('error' in x for rs in reports.values() for r in rs for x in r):
            raise RuntimeError('Some scenarios invalid; report contains only measured scenes')
    finally:
        shell("am force-stop "+PKG,check=False);shell(f"setprop {WRAP} ''",check=False)
        summarize(reports)
if __name__=="__main__":main()
