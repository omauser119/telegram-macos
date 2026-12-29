#!/usr/bin/env python3
from pathlib import Path
import collections, gzip, hashlib, json, sys
root=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(root/"tools/stress-chat"))
import fixtures
output=Path(sys.argv[1]); rows=fixtures.history(300,only=("photos","stickers"))
picked=[r for r in rows if (r["kind"]=="photos" and r.get("style")!="live") or (r["kind"]=="stickers" and r.get("style") in ("animated","premium"))]
fixtures.prepare(output,(picked*300)[:300])
j=json.loads((output/"stress.json").read_bytes()); assert len(j["rows"])==300
counts=collections.Counter(x["kind"] for x in j["rows"]); assert counts.keys()=={"photos","stickers"}
assert len([n for n in j["sizes"] if n.startswith("face") and n.endswith(".jpg")])==12
tgs=json.loads(gzip.decompress((output/"sticker.tgs").read_bytes())); assert tgs["op"]>tgs["ip"] and len(tgs["layers"])>0
manifest={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(output.glob("*")) if p.name.endswith((".tgs",".jpg",".png",".json"))}
print(json.dumps({"items":dict(counts),"avatars":12,"tgs_frames":tgs["op"]-tgs["ip"],"sha256":manifest},indent=2))
