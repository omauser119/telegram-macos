"""The TGS is copied byte-for-byte from this APK's shipped app.tar, not converted to JSON."""
from pathlib import Path
import sys
import tarfile
import zipfile
from PIL import Image

apk, folder = Path(sys.argv[1]), Path(sys.argv[2])
folder.mkdir(parents=True,exist_ok=True)
image=Image.new("RGB",(64,32))
for bounds, rgb in [((0,0,32,16),"red"),((32,0,64,16),(0,255,0)),((0,16,32,32),"blue"),((32,16,64,32),"white")]:
    image.paste(rgb, bounds)
image.save(folder/"avatar.jpg",quality=98,subsampling=0)
image.save(folder/"avatar.webp",lossless=True)
with zipfile.ZipFile(apk) as z, z.open("assets/app.tar") as stream, tarfile.open(fileobj=stream,mode="r|") as t:
    for e in t:
        if e.isfile() and Path(e.name).name == "menu_apps.tgs":
            assert 2 < e.size <= 65536, e.name
            raw = t.extractfile(e).read()
            assert raw.startswith(bytes([31,139])), e.name
            (folder/"builtin.tgs").write_bytes(raw)
            print("Bundled sample:",e.name)
            break
    else: raise ValueError("missing actual menu_apps.tgs")
