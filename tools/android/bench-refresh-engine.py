#!/usr/bin/env python3
"""Upgrade only the exact direct-child public engine Swift/FBS delta.
Retain all prior staged compatibility patches, native MTProto, Lean, and API outputs.
"""
from pathlib import Path
import hashlib,json,re,subprocess,sys,tempfile,tarfile,io
ROOT=Path.cwd()
IOS=ROOT/"submodules/telegram-ios"
ENGINE=Path(sys.argv[1]).resolve()
OLD="21b24371dfa974b65acda91691c2acdcbd637d48"
NEW="2efda7549bf859b3dbb66d81012616d4b70ec80d"
MODELS="submodules/TelegramCore/FlatSerialization/Models"
ALLOWED=["submodules/BrowserUI/Sources/BrowserMarkdown.swift","submodules/BrowserUI/Sources/BrowserReadability.swift","submodules/InstantPageUI/Sources/InstantPageAnchorPath.swift","submodules/InstantPageUI/Sources/InstantPageStructureFingerprint.swift","submodules/InstantPageUI/Sources/InstantPageSuspiciousSender.swift","submodules/InstantPageUI/Sources/InstantPageTextItem.swift","submodules/InstantPageUI/Sources/InstantPageV2Layout.swift","submodules/TelegramCore/FlatSerialization/Models/RichText.fbs","submodules/TelegramCore/Sources/ApiUtils/RichText.swift","submodules/TelegramCore/Sources/SyncCore/SyncCore_RichText.swift","submodules/TelegramCore/Sources/Utils/InstantPageCustomEmoji.swift","submodules/TelegramCore/Sources/Utils/InstantPageReferencedUsers.swift","submodules/TelegramCore/Sources/Utils/MessageUtils.swift","submodules/TelegramCore/Sources/Utils/RichReplyQuote.swift","submodules/TelegramCoreRust/SwiftTests/TelegramCoreRustTests/LinkedInputRichQuote.swift","submodules/TelegramStringFormatting/Sources/InstantPagePreviewBuilder.swift"]
SOURCE_FILES=["Sources/TelegramCore/ApiUtils/RichText.swift","Sources/TelegramCore/SyncCore/SyncCore_RichText.swift","Sources/TelegramCore/Utils/InstantPageCustomEmoji.swift","Sources/TelegramCore/Utils/InstantPageReferencedUsers.swift","Sources/TelegramCore/Utils/MessageUtils.swift","Sources/TelegramCore/Utils/RichReplyQuote.swift"]
def git(*args,check=True):
    return subprocess.run(["git","-C",str(IOS),*args],check=check,capture_output=True).stdout
def snapshot(folder):
    h=hashlib.sha256()
    for p in sorted(folder.rglob("*")):
        if p.is_file():
            h.update(str(p.relative_to(folder)).encode()+b"\0")
            h.update(hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()
assert git("rev-parse","HEAD").decode().strip()==NEW
git("fetch","--filter=blob:none","--depth=2","origin",NEW)
assert git("rev-parse",NEW+"^").decode().strip()==OLD
actual=git("diff","--name-only",OLD,NEW).decode().splitlines()
assert sorted(actual)==ALLOWED,(actual,ALLOWED)
preserved=["native","Sources/LeanSyncCoreC","Sources/LeanRuntime","Sources/LeanMimalloc","Sources/TelegramCore/State/Core/SwiftPMGenerated","Sources/Postbox/SwiftPMGenerated","Sources/TelegramApi"]
before={p:snapshot(ENGINE/p) for p in preserved}
# Apply the unmodified upstream source hunks to the already ported/staged files,
# rather than replacing them and losing the original portability patches.
diff=git("diff","--no-ext-diff","--no-renames",OLD,NEW,"--","submodules/TelegramCore/Sources/")
diff=diff.replace(b"a/submodules/TelegramCore/Sources/",b"a/Sources/TelegramCore/").replace(b"b/submodules/TelegramCore/Sources/",b"b/Sources/TelegramCore/")
swift_before={p:hashlib.sha256((ENGINE/p).read_bytes()).hexdigest() for p in SOURCE_FILES}
subprocess.run(["patch","--batch","--forward","--fuzz=0","--dry-run","-p1"],cwd=ENGINE,input=diff,check=True)
subprocess.run(["patch","--batch","--forward","--fuzz=0","-p1"],cwd=ENGINE,input=diff,check=True)
assert all(hashlib.sha256((ENGINE/p).read_bytes()).hexdigest()!=sha for p,sha in swift_before.items())
sys.path.insert(0,str(ROOT/"tools/engine"))
from generated import flat_serialization
from stage import renamed,COMMON_RENAMES
with tempfile.TemporaryDirectory() as scratch:
    d=Path(scratch)
    results=[]
    cache=d/"cache"
    cache.mkdir()
    for revision in [OLD,NEW]:
        x=d/revision; x.mkdir()
        with tarfile.open(fileobj=io.BytesIO(git("archive","--format=tar",revision,MODELS))) as archive:
            archive.extractall(x,filter="data")
        out=x/"generated";out.mkdir()
        flat_serialization(x/MODELS,cache,out)
        results.append({p.name:renamed(p.read_text(),COMMON_RENAMES) for p in out.glob("*.swift")})
    old,new=results
    assert old.keys()==new.keys()
    changed=[]
    for name in sorted(old):
        if old[name]==new[name]: continue
        path=ENGINE/"Sources/FlatSerialization"/name
        # No silent loss of existing platform patch or serializer changes.
        assert path.read_bytes()==old[name].encode(),f"staged {name} differs from the exact old generated output"
        path.write_bytes(new[name].encode())
        changed.append(name)
    assert "RichText_generated.swift" in changed
assert before=={p:snapshot(ENGINE/p) for p in preserved}
rich=(ENGINE/"Sources/TelegramCore/SyncCore/SyncCore_RichText.swift").read_text()
assert "case textCustom(text: RichText, type: MessageTextEntityType.CustomEntityType)" in rich
assert "case .richtextCustom:" in rich and "case let .textCustom(lhsText, lhsType):" in rich
mtproto=git("rev-parse",NEW+":third-party/mtproto-engine").decode().strip()
assert mtproto=="21baadcd1cf22e088d8310c0d86767efb5abff77"
report=json.dumps({"old_public_engine":OLD,"new_public_engine":NEW,"swift_files":SOURCE_FILES,"flat_generated_changed":changed,"preserved_native_lean_api_tree_sha256":before,"mtproto_gitlink":mtproto},indent=2)
Path("out/engine-refresh.json").write_text(report+"\n")
print(report)
