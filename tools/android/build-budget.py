#!/usr/bin/env python3
"""Limit compiler workers by CPU *and* available memory. No cloud-size assumptions."""
import argparse, math, os, pathlib, shutil, subprocess

GIB = 1024**3
def read(path):
    try: return pathlib.Path(path).read_text().strip()
    except OSError: return ''
def limits():
    host = read('/proc/meminfo')
    avail = next((int(v.split()[1])*1024 for v in host.splitlines() if v.startswith('MemAvailable:')), 0)
    try: cpus = len(os.sched_getaffinity(0))
    except AttributeError: cpus = os.cpu_count() or 1
    for limit, used in [('/sys/fs/cgroup/memory.max','/sys/fs/cgroup/memory.current'),('/sys/fs/cgroup/memory/memory.limit_in_bytes','/sys/fs/cgroup/memory/memory.usage_in_bytes')]:
        cap, used = read(limit),read(used)
        if cap.isdigit() and used.isdigit():
            left = max(0,int(cap)-int(used))
            avail = min(avail,left) if avail else left
    quota = read('/sys/fs/cgroup/cpu.max').split()
    if len(quota)==2 and all(v.isdigit() for v in quota):
        cpus = min(cpus,max(1,math.ceil(int(quota[0])/int(quota[1]))))
    if not avail and os.uname().sysname == 'Darwin':
        avail = int(subprocess.check_output(['sysctl','-n','hw.memsize']))
    return cpus,avail
def jobs(cpus,available,kind):
    # Linkers, build tools and the kernel also need space. Swift has several
    # exceptionally large generated modules; one worker must always fit alone.
    gb = {'swift': 2.5, 'rust': 1.75}[kind]
    return max(1,min(cpus,int(max(0,available-GIB*2)/(gb*GIB))))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('phase',choices=['swift','rust','report']);args=p.parse_args()
    cpu,mem=limits()
    if args.phase == 'report':
        print(f'CPU available: {cpu}; RAM available: {mem/GIB:.2f} GiB; free disk: {shutil.disk_usage(".").free/GIB:.2f} GiB')
        print(f'workers: Swift {jobs(cpu,mem,"swift")}; Rust {jobs(cpu,mem,"rust")}')
    else: print(jobs(cpu,mem,args.phase))
