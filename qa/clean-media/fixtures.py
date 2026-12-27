from pathlib import Path
from xml.etree import ElementTree as ET
import sys
src,feature,assets,manifest=Path(sys.argv[1]),sys.argv[2],Path(sys.argv[3]),Path(sys.argv[4])
if feature=='image':
    from PIL import Image
    image=Image.new("RGB",(64,32))
    for bounds,rgb in [((0,0,32,16),"red"),((32,0,64,16),(0,255,0)),((0,16,32,32),"blue"),((32,16,64,32),"white")]:
        image.paste(rgb,bounds)
    image.save(assets/"avatar.jpg",quality=98,subsampling=0)
    image.save(assets/"avatar.webp",lossless=True)
else:
    p=src/"Resources/tgs/menu_apps.tgs"
    if p.is_file():
        data=p.read_bytes()
    else:
        import subprocess
        data=subprocess.check_output(["git", "-C", str(src), "show", "HEAD:Resources/tgs/menu_apps.tgs"])
    (assets/"builtin.tgs").write_bytes(data)
ns="http://schemas.android.com/apk/res/android"; ET.register_namespace("android",ns)
def attr(**kw):return {"{"+ns+"}"+k:v for k,v in kw.items()}
candidate=ET.parse(src/"packages/TelegramHost/Android/AndroidManifest.xml").getroot()
name="org.telegram.loom.mediasmoke"; tree=ET.Element("manifest",{"package":name})
tree.append(candidate.find("uses-sdk"))
for permission in candidate.findall("uses-permission"):tree.append(permission)
app=ET.SubElement(tree,"application",attr(name=candidate.find("application").get("{"+ns+"}name"),allowBackup="false",extractNativeLibs="true",debuggable="true"))
services=candidate.findall("application/service")
assert len(services)==1 and services[0].get("{"+ns+"}exported")=="false" and services[0].get("{"+ns+"}isolatedProcess")=="true"
app.append(services[0])
ET.SubElement(tree,"instrumentation",attr(name=name+".Checks",targetPackage=name))
ET.ElementTree(tree).write(manifest,encoding="utf-8",xml_declaration=True)
