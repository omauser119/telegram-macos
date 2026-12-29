#!/usr/bin/env python3
"""Repack the exact built Swift candidate with a separately rebuilt ABI-identical
Android WGPU renderer. Only native renderer + typed two-field manifest version."""
from pathlib import Path
from collections import Counter
import argparse,hashlib,json,struct,zipfile

APP="org.telegram.loom.preview"
RENDERER="lib/arm64-v8a/libloomhost.so"
EXPECTED_APK="0c71edee0bec910cc54f0c2359c37e7b321d1fb7316ce40d72a6e5868dc27ef8"
NO=0xffffffff
ANDROID="http://schemas.android.com/apk/res/android"
def u16(b,o):return struct.unpack_from("<H",b,o)[0]
def u32(b,o):return struct.unpack_from("<I",b,o)[0]
def digest(b):return hashlib.sha256(b).hexdigest()
def chunks(b):
    assert u16(b,0)==3 and u32(b,4)==len(b)
    p=u16(b,2)
    while p<len(b):
        typ,h,n=struct.unpack_from("<HHI",b,p)
        assert n>=h>=8 and p+n<=len(b)
        yield typ,p,h,n
        p+=n
    assert p==len(b)
def cp8(b,p):
    n=b[p];return (((n&127)<<8)|b[p+1],p+2) if n&128 else (n,p+1)
def strings(b):
    x=[v for v in chunks(b) if v[0]==1];assert len(x)==1
    _,p,h,n=x[0]
    count,styles,flags,begin,end=struct.unpack_from("<IIIII",b,p+8)
    out=[]
    for i in range(count):
        o=p+begin+u32(b,p+h+i*4)
        if flags&0x100:
            _,o=cp8(b,o);length,o=cp8(b,o);encoding="utf8"
        else:
            length=u16(b,o);o+=2
            if length&0x8000:
                length=((length&0x7fff)<<16)|u16(b,o);o+=2
            length*=2;encoding="utf-16le"
        assert o+length<=p+n
        out.append((b[o:o+length].decode(encoding),o,length,encoding))
    return out
def attributes(b,ss):
    out=[]
    def st(i):return None if i==NO else ss[i][0]
    for typ,p,h,n in chunks(b):
        if typ!=0x102:continue
        ext=p+h
        tag=st(u32(b,ext+4))
        start,size,count=struct.unpack_from("<HHH",b,ext+8)
        assert size>=20
        for i in range(count):
            o=ext+start+i*size
            assert o+20<=p+n
            ns,name,raw=struct.unpack_from("<III",b,o)
            value_size,res0,kind,data=struct.unpack_from("<HBBI",b,o+12)
            assert value_size==8 and res0==0
            out.append(dict(tag=tag,namespace=st(ns),name=st(name),offset=o,raw=raw,kind=kind,data=data,
                            value=st(data) if kind==3 else data))
    return out
def patch_manifest(b):
    ss=strings(b);attrs=attributes(b,ss)
    def one(name,namespace):
        found=[a for a in attrs if a["tag"]=="manifest" and a["name"]==name and a["namespace"]==namespace]
        assert len(found)==1,(name,found)
        return found[0]
    code,name,package=one("versionCode",ANDROID),one("versionName",ANDROID),one("package",None)
    assert package["kind"]==3 and package["value"]==APP
    assert code["kind"] in (0x10,0x11) and code["value"]==3
    assert name["kind"]==3 and name["value"]=="0.3"
    # The string entry must not be referenced by any unrelated attribute.
    mutable=bytearray(b)
    def replace_entry(index,before,after,owner):
        if index==NO:return
        value,offset,n,enc=ss[index]
        assert value==before
        for a in attrs:
            if a is owner:continue
            assert a["raw"]!=index and not(a["kind"]==3 and a["data"]==index),("Shared version string",a)
        raw=after.encode(enc);assert len(raw)==n
        mutable[offset:offset+n]=raw
    struct.pack_into("<I",mutable,code["offset"]+16,4)
    if code["raw"]!=NO:replace_entry(code["raw"],"3","4",code)
    replace_entry(name["data"],"0.3","0.4",name)
    if name["raw"] not in (NO,name["data"]):replace_entry(name["raw"],"0.3","0.4",name)
    result=bytes(mutable);ss2=strings(result);attrs2=attributes(result,ss2)
    assert len(attrs)==len(attrs2)
    for old,new in zip(attrs,attrs2):
        if old==code:assert new==dict(old,data=4,value=4)
        elif old==name:assert new==dict(old,value="0.4")
        else:assert new==old,(old,new)
    changed=[i for i,(a,c) in enumerate(zip(b,result)) if a!=c]
    assert len(changed)==2,(len(changed),changed)
    print("Manifest package/namespace/attributes verified; only versionCode 3→4 and versionName 0.3→0.4; changed byte positions:",changed)
    return result
def payload(path):
    with zipfile.ZipFile(path) as z:
        assert len(z.namelist())==len(set(z.namelist()))
        return {n:digest(z.read(n)) for n in z.namelist() if not n.startswith("META-INF/")}
def main():
    a=argparse.ArgumentParser()
    a.add_argument("original",type=Path);a.add_argument("renderer",type=Path);a.add_argument("unsigned",type=Path)
    a.add_argument("--report",type=Path,required=True);args=a.parse_args()
    original=args.original.read_bytes();assert digest(original)==EXPECTED_APK
    new=args.renderer.read_bytes();assert new[:7]==b"\x7fELF\x02\x01\x01" and new[16:20]==b"\x03\x00\xb7\x00"
    with zipfile.ZipFile(args.original) as z,zipfile.ZipFile(args.unsigned,"w") as output:
        assert RENDERER in z.namelist()
        for info in z.infolist():
            n=info.filename
            if n.startswith("META-INF/"):
                # Remove only existing JAR signing files; no non-signature entries may be lost.
                assert n in {"META-INF/ANDROIDD.SF","META-INF/ANDROIDD.RSA","META-INF/MANIFEST.MF"},n
                continue
            data=new if n==RENDERER else patch_manifest(z.read(n)) if n=="AndroidManifest.xml" else z.read(n)
            output.writestr(info,data)
    old,fresh=payload(args.original),payload(args.unsigned)
    assert old.keys()==fresh.keys()
    changed=sorted(n for n in old if old[n]!=fresh[n])
    assert changed==["AndroidManifest.xml",RENDERER],changed
    assert fresh[RENDERER]==digest(new)
    report=dict(original_apk_sha256=EXPECTED_APK,old_renderer_sha256=old[RENDERER],new_renderer_sha256=fresh[RENDERER],
                package=APP,version_code=4,version_name="0.4",changed_payloads=changed,
                preserved_payload_count=len(old)-len(changed),
                payload_sha256=fresh)
    args.report.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    print("Only AndroidManifest.xml and libloomhost.so changed; all",report["preserved_payload_count"],"other payloads byte-identical")
if __name__=="__main__":main()
