"""Offline tests. Synthetic archives deliberately remain in TemporaryDirectory."""
import importlib.util, io, json, os, pathlib, plistlib, re, shutil, struct, subprocess, tarfile, tempfile, unittest, zipfile
from pathlib import Path
import verify_apk as v

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
def module(path):
    s=importlib.util.spec_from_file_location(path.stem,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
budget=module(ROOT/'tools/android/build-budget.py')
def tarpayload(screens=v.SCREENS, unsafe=False, header=b'LOOM\n\0TEST ONLY', manifests=None):
    b=io.BytesIO()
    with tarfile.open(fileobj=b,mode='w') as tar:
        data={"Info.plist":plistlib.dumps({'CFBundleIdentifier':'org.telegram.loom.preview'})}
        data.update({f'fixture.resources/Loom/{name}.loomb':header for name in screens})
        data['fixture.resources/Loom/screens.json']=json.dumps([{'id':n} for n in (screens if manifests is None else manifests)]).encode()
        if unsafe: data['../../escape']=b'bad'
        for name,body in data.items():
            item=tarfile.TarInfo(name);item.size=len(body);tar.addfile(item,io.BytesIO(body))
    b.seek(0);return b
class HostUnitTests(unittest.TestCase):
    def test_compiler_parallelism(self):
        for n,ram,kind,expected in [(4,16,'swift',4),(16,16,'swift',5),(1,16,'rust',1),(32,4,'swift',1),(8,5.8,'rust',2),(64,0,'swift',1)]:
            with self.subTest(n=n, ram=ram,kind=kind):self.assertEqual(budget.jobs(n,int(ram*budget.GIB),kind),expected)
    def test_resources(self):
        self.assertEqual(v.read_resources(tarpayload())['screen_resources'],sorted(v.SCREENS))
    def test_demo_rejected(self):
        with self.assertRaisesRegex(v.Invalid,'missing real Telegram screens'):v.read_resources(tarpayload({'android-ime'}))
    def test_renamed_text_cannot_pass_for_compiled_screens(self):
        with self.assertRaisesRegex(v.Invalid,'invalid compiled Loom header'):v.read_resources(tarpayload(header=b'not bytecode'))
    def test_compiled_screens_must_be_registered(self):
        with self.assertRaisesRegex(v.Invalid,'own package manifest'):v.read_resources(tarpayload(manifests={'auth.root'}))
    def test_no_traversal(self):
        with self.assertRaisesRegex(v.Invalid,'invalid asset path'):v.read_resources(tarpayload(unsafe=True))
    def test_manifest_scope(self):
        from xml.etree import ElementTree as ET
        a='{http://schemas.android.com/apk/res/android}'; root=ET.parse(HERE/'AndroidManifest.xml').getroot()
        self.assertEqual(root.find('uses-sdk').get(a+'minSdkVersion'),'28')
        self.assertEqual(root.find('application/activity').get(a+'name'),'org.telegram.loom.android.LoomHostActivity')
        self.assertEqual(root.find('application/activity/meta-data').get(a+'value'),'loomhost')
        self.assertEqual(root.find('application').get(a+'allowBackup'),'false')
class RealToolsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        home=Path(os.getenv('ANDROID_HOME','/nonexistent'))
        cls.jar=home/'platforms/android-36/android.jar'; cls.tools=home/'build-tools/36.0.0'
        ndk=Path(os.getenv('ANDROID_NDK_HOME','/nonexistent'))
        llvm=next((ndk/'toolchains/llvm/prebuilt').glob('*'),None)
        if not llvm or not cls.jar.is_file():raise unittest.SkipTest('needs the pinned NDK and Android SDK')
        cls.llvm=llvm/'bin';cls.system=llvm/'sysroot/usr/lib/aarch64-linux-android/28'
    def call(self,*args):
        return subprocess.run(list(map(str,args)),check=True,capture_output=True,text=True).stdout
    def test_fresh_swift_sdk_sysroot(self):
        sdks=os.getenv('LOCAL_SWIFT_SDKS')
        if not sdks: self.skipTest('no Swift Android SDK')
        src=Path(sdks)/'swift-6.4.4-RELEASE_android.artifactbundle/swift-android'
        setup=ROOT/'tools/android/prepare-swift-sysroot.sh'
        with tempfile.TemporaryDirectory() as td:
            dest=Path(td)/'swift-android';(dest/'scripts').mkdir(parents=True)
            shutil.copy2(src/'scripts/setup-android-sdk.sh',dest/'scripts');shutil.copy2(src/'swift-sdk.json',dest)
            (dest/'swift-resources/usr/lib/swift').mkdir(parents=True)
            for kind in ('swift','swift_static'):
                rel=Path('swift-resources/usr/lib')/(kind+'-aarch64')/'android/aarch64/swiftrt.o'
                (dest/rel).parent.mkdir(parents=True);shutil.copy2(src/rel,dest/rel)
            root=dest/'ndk-sysroot'
            def compile_header():
                return subprocess.run([self.llvm/'clang','--target=aarch64-linux-android28','--sysroot='+str(root),'-x','c','-fsyntax-only','-'],
                                      input='#include <android/api-level.h>\n', text=True,capture_output=True)
            self.assertNotEqual(compile_header().returncode,0)
            self.call('bash',setup,dest)
            self.assertEqual(compile_header().returncode,0)
            marker=root/'keep';marker.write_text('intact');self.call('bash',setup,dest)
            (root/'usr/include').unlink()
            bad=subprocess.run(['bash',setup,dest],capture_output=True,text=True)
            self.assertNotEqual(bad.returncode,0);self.assertIn('not overwriting',bad.stderr)
            self.assertEqual(marker.read_text(),'intact')
    def test_appearance_at_launch(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td);res=d/'stubs/mipmap';res.mkdir(parents=True)
            shutil.copy(ROOT/'Telegram-Mac/Assets.xcassets/AppIcon.appiconset/Logo_64.png',res/'icon.png')
            a=self.tools/'aapt2'
            for src,out in [(HERE/'res','styles.zip'),(d/'stubs','icon.zip')]:
                self.call(a,'compile','--dir',src,'-o',d/out)
            self.call(a,'link',d/'styles.zip',d/'icon.zip','-I',self.jar,'--manifest',HERE/'AndroidManifest.xml','-o',d/'table.apk')
            table=self.call(a,'dump','resources',d/'table.apk')
            self.assertRegex(table,r'color/telegram_host_background\s+\(\) #ffffffff\s+\(night\) #ff1c1c1e')
            self.assertRegex(table,r'bool/telegram_light_system_bars\s+\(\) true\s+\(night\) false')
            self.assertRegex(table,r'\(v31\) \(style\).*\n\s+0x0101062c=@color/telegram_host_background')
    def test_official_activity_dex(self):
        if not shutil.which('javac'): self.skipTest('no javac')
        with tempfile.TemporaryDirectory() as td:
            d=Path(td);src=ROOT/'packages/Loom/Devkit/android/java'; files=sorted(src.rglob('*.java'))
            self.assertTrue(any(p.name=='LoomHostActivity.java' for p in files))
            self.call('javac','--release','11','-classpath',self.jar,'-d',d,*files)
            self.call(self.tools/'d8','--min-api','28','--lib',self.jar,'--output',d,*sorted(d.rglob('*.class')))
            dex=(d/'classes.dex').read_bytes();self.assertEqual(dex[:4],b'dex\n')
            self.assertIn(b'Lorg/telegram/loom/android/LoomHostActivity;',dex)
    def _elf_fixture(self,d):
        cc=self.llvm/'aarch64-linux-android28-clang'; src=d/'fixture.c'
        h=d/'libloomhost.so';t=d/'libTelegram.so'
        src.write_text('void ANativeActivity_onCreate(void){}')
        self.call(cc,'-shared','-fPIC','-nostdlib','-Wl,-soname,libloomhost.so',src,'-o',h)
        src.write_text('void ANativeActivity_onCreate(void);void telegram_android_main(void){ ANativeActivity_onCreate(); }')
        self.call(cc,'-shared','-fPIC','-nostdlib',src,'-L'+str(d),'-lloomhost','-o',t)
        return h,t
    def test_elf_gate_and_wrong_arch(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td);h,t=self._elf_fixture(d)
            def run(wrong):
                with zipfile.ZipFile(d/'fixture.apk','w') as z:
                    z.writestr('classes.dex',b'dex\nFAKE-FOR-TEST');z.writestr('AndroidManifest.xml',b'fixture-only')
                    z.writestr('assets/app.tar',tarpayload().getvalue());z.write(h,v.ABI+h.name)
                    data=bytearray(t.read_bytes())
                    if wrong:data[18:20]=(62).to_bytes(2,'little')
                    z.writestr(v.ABI+t.name,bytes(data))
                import contextlib
                with contextlib.redirect_stdout(io.StringIO()): v.check(d/'fixture.apk',self.llvm,self.system,d/'report.json')
            run(False)
            self.assertEqual(json.loads((d/'report.json').read_text())['native_count'],2)
            with self.assertRaisesRegex(v.Invalid,'not little-endian ARM64'):run(True)
if __name__=='__main__':unittest.main()
