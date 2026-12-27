"""Offline tests. Synthetic archives deliberately remain in TemporaryDirectory."""
import importlib.util, io, json, os, pathlib, plistlib, re, shutil, struct, subprocess, tarfile, tempfile, unittest, zipfile
from pathlib import Path
import verify_apk as v

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
def module(path):
    s=importlib.util.spec_from_file_location(path.stem,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
budget=module(ROOT/'tools/android/build-budget.py')
def tarpayload(screens=v.SCREENS, unsafe=False):
    b=io.BytesIO()
    with tarfile.open(fileobj=b,mode='w') as tar:
        data={"Info.plist":plistlib.dumps({'CFBundleIdentifier':'org.telegram.loom.preview'})}
        data.update({f'fixture.resources/Loom/{name}.loomb':b'TEST RESOURCE ONLY' for name in screens})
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
    def test_packaged_swift_ast(self):
        from pack import elf_layout, trim_swift_ast
        with tempfile.TemporaryDirectory() as td:
            d=Path(td); src=d/'fixture.S'; lib=d/'fixture.so'; tool=self.llvm/'llvm-readelf'
            for flags,should_remove in [('',True),('a',False)]:
                with self.subTest(flags=flags):
                    src.write_text(f'.text\n.global probe\nprobe:\n ret\n'
                                   f'.section .swift_ast,"{flags}",%progbits\n.ascii "debug module"\n')
                    self.call(self.llvm/'aarch64-linux-android28-clang','-shared','-nostdlib',src,'-o',lib)
                    before=lib.read_bytes()
                    self.assertTrue(elf_layout(tool,lib)[1]); trim_swift_ast(tool,lib)
                    self.assertEqual(not elf_layout(tool,lib)[1],should_remove)
                    after=lib.read_bytes()
                    self.assertEqual(before==after,not should_remove)
                    trim_swift_ast(tool,lib)
                    self.assertEqual(lib.read_bytes(),after)
    def test_appearance_at_launch(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td);res=d/'stubs/mipmap';res.mkdir(parents=True)
            shutil.copy(ROOT/'Telegram-Mac/Assets.xcassets/AppIcon.appiconset/Logo_64.png',res/'icon.png')
            a=self.tools/'aapt2'
            for src,out in [(HERE/'res','styles.zip'),(d/'stubs','icon.zip')]:
                self.call(a,'compile','--dir',src,'-o',d/out)
            self.call(a,'link',d/'styles.zip',d/'icon.zip','-I',self.jar,'--manifest',HERE/'AndroidManifest.xml','-o',d/'table.apk')
            manifest=self.call(a,'dump','xmltree','--file','AndroidManifest.xml',d/'table.apk')
            v.verify_manifest(manifest)
            self.assertIn('isolatedProcess',manifest)
            with self.assertRaisesRegex(v.Invalid,'unsafe or disabled'):
                v.verify_manifest(manifest.replace('isolatedProcess(0x010103a9)=true','isolatedProcess(0x010103a9)=false',1))
            table=self.call(a,'dump','resources',d/'table.apk')
            self.assertRegex(table,r'color/telegram_host_background\s+\(\) #ffffffff\s+\(night\) #ff1c1c1e')
            self.assertRegex(table,r'bool/telegram_light_system_bars\s+\(\) true\s+\(night\) false')
            self.assertRegex(table,r'\(v31\) \(style\).*\n\s+0x0101062c=@color/telegram_host_background')
    def test_official_activity_dex(self):
        if not shutil.which('javac'): self.skipTest('no javac')
        with tempfile.TemporaryDirectory() as td:
            d=Path(td);src=ROOT/'packages/Loom/Devkit/android/java'; files=[p for folder in (src,HERE/'java',ROOT/'packages/PlatformIsolation/Android/java') for p in sorted(folder.rglob('*.java'))]
            self.assertTrue(any(p.name=='LoomHostActivity.java' for p in files))
            self.call('javac','--release','11','-classpath',self.jar,'-d',d,*files)
            self.call(self.tools/'d8','--min-api','28','--lib',self.jar,'--output',d,*sorted(d.rglob('*.class')))
            dex=(d/'classes.dex').read_bytes();self.assertEqual(dex[:4],b'dex\n')
            self.assertIn(b'Lorg/telegram/loom/android/LoomHostActivity;',dex)
            dump=self.call(self.tools/'dexdump',d/'classes.dex')
            v.verify_dex(dump)
            with self.assertRaisesRegex(v.Invalid,'missing DEX method'):
                v.verify_dex(dump.replace("name          : 'attach'","name          : 'unbound'"))
    def _elf_fixture(self,d):
        cc=self.llvm/'aarch64-linux-android28-clang'; src=d/'fixture.c'
        h=d/'libloomhost.so';t=d/'libTelegram.so'
        src.write_text('void ANativeActivity_onCreate(void){}')
        self.call(cc,'-shared','-fPIC','-nostdlib','-Wl,-soname,libloomhost.so',src,'-o',h)
        attach="Java_org_telegram_platform_isolated_IsolatedServiceConnection_attach"
        src.write_text(f'void {attach}(void){{}} void ANativeActivity_onCreate(void);void telegram_android_main(void){{ ANativeActivity_onCreate(); }}')
        self.call(cc,'-shared','-fPIC','-nostdlib',src,'-L'+str(d),'-lloomhost','-o',t)
        src.write_text('void isolated_helper_main(void){} void Java_org_telegram_platform_isolated_IsolatedHelperService_run(void){}')
        for service in v.SERVICES:
            self.call(cc,'-shared','-fPIC','-nostdlib',src,'-o',d/f'lib{service}.so')
        return h,t
    def test_elf_gate_and_wrong_arch(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as td:
            d=Path(td);h,t=self._elf_fixture(d)
            def run(wrong):
                with zipfile.ZipFile(d/'fixture.apk','w') as z:
                    z.writestr('classes.dex',b'fixture');z.writestr('AndroidManifest.xml',b'fixture')
                    z.writestr('assets/app.tar',tarpayload().getvalue(),compress_type=zipfile.ZIP_DEFLATED)
                    for lib in d.glob('*.so'):
                        data=bytearray(lib.read_bytes())
                        if wrong and lib==t:data[18:20]=(62).to_bytes(2,'little')
                        z.writestr(v.ABI+lib.name,bytes(data))
                # The compiled manifest and real DEX are exercised by the preceding tests.
                import contextlib
                original = subprocess.check_output
                def tools(argv, **kwargs):
                    return "" if Path(argv[0]).name in ("aapt2","dexdump") else original(argv, **kwargs)
                with contextlib.redirect_stdout(io.StringIO()), patch.object(v,'verify_manifest'), patch.object(v,'verify_dex'), patch.object(subprocess,'check_output',side_effect=tools):
                    v.check(d/'fixture.apk',self.llvm,self.system,d/'report.json',self.tools)
            run(False)
            self.assertEqual(json.loads((d/'report.json').read_text())['native_count'],4)
            with self.assertRaisesRegex(v.Invalid,'not little-endian ARM64'):run(True)
if __name__=='__main__':unittest.main()
