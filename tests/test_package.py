"""Synthetic inputs only. Never invoke a host application, SDK or compiler."""
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
try:
    import package_skill as pkg
finally:
    sys.path.pop(0)


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(TemporaryDirectory())).resolve()

    def fixture(self):
        root = self.work / "skill"
        paths = sorted(pkg.REQUIRED | {"assets/example.json", "references/demo.md"})
        for name in paths:
            p = root / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"{}\n")
        manifest = self.work / "files.txt"
        manifest.write_text("\n".join(paths) + "\n", encoding="utf8")
        return root, manifest

    def test_license_required_in_runtime(self):
        root, manifest = self.fixture()
        with zipfile.ZipFile(io.BytesIO(pkg.build(root, manifest))) as archive:
            self.assertEqual(archive.read(f"{pkg.NAME}/LICENSE"), (root / "LICENSE").read_bytes())
        names = manifest.read_text("utf8").splitlines()
        names.remove("LICENSE")
        manifest.write_text("\n".join(names) + "\n", encoding="utf8")
        with self.assertRaisesRegex(ValueError, "LICENSE"):
            pkg.build(root, manifest)

    def test_metadata_and_private_files_do_not_change_package(self):
        root, manifest = self.fixture()
        archive = pkg.build(root, manifest)
        for item in ("local-tools.json", "assets/local-tools.json", "scripts/test_fake.py",
                     "scripts/selftest.py", "scripts/__pycache__/client.pyc", "scripts/fake.dll",
                     "pack/model.Z3PRT", "tools/release.py", ".env", ".git/config", "README.md"):
            p = root / item
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"private")
        os.utime(root / "SKILL.md", (1234567890, 1234567890))
        self.assertEqual(archive, pkg.build(root, manifest))
        self.assertNotIn(b"private", archive)
        output = self.work / "dist" / "runtime.zip"
        pkg.write_release(output, archive)
        self.assertEqual(output.with_suffix(".zip.sha256").read_text("utf8"),
                         f"{hashlib.sha256(output.read_bytes()).hexdigest()}  runtime.zip\n")
        with self.assertRaises(FileExistsError):
            pkg.write_release(output, b"other")
        self.assertEqual(output.read_bytes(), archive)

    def test_unreviewed_missing_or_unsafe_files_fail_closed(self):
        root, manifest = self.fixture()
        (root / "assets/private.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "Review"):
            pkg.build(root, manifest)
        (root / "assets/private.json").unlink()
        for item in ("../private.json", "scripts/../a.py", "scripts/test_bad.py", "assets/local-tools.json",
                     "scripts/fake.exe", "assets/invalid.json:ads", "C:/Users/name/x.py"):
            with self.subTest(item=item):
                self.assertFalse(pkg.eligible(item))
        (root / "SKILL.md").write_bytes(b"C:/Users/example/private")
        with self.assertRaisesRegex(ValueError, "private"):
            pkg.build(root, manifest)
        (root / "SKILL.md").unlink()
        with self.assertRaises(FileNotFoundError):
            pkg.build(root, manifest)

    def test_reproducible_runtime_and_portable_clients(self):
        data = pkg.build(pkg.SOURCE)
        with zipfile.ZipFile(io.BytesIO(data)) as package:
            self.assertIsNone(package.testzip())
            names = package.namelist()
            self.assertEqual(names, [f"{pkg.NAME}/{s}" for s in pkg.inventory(pkg.SOURCE)])
            package.extractall(self.work)
        root = self.work / pkg.NAME
        self.assertEqual(pkg.build(root), data)
        cwd = self.work / "空白 目录"
        cwd.mkdir()
        user = self.work / "测试 用户"
        sdk = self.work / "模拟 中望"
        for name in ("zw3d.exe", "ZW3D.lib", "ZW3D_Remote.dll", "api/inc/VxApi.h"):
            f = sdk / name
            f.parent.mkdir(exist_ok=True, parents=True)
            f.write_bytes(b"fixture only")
        zig = self.work / "tools" / "zig.exe"
        zig.parent.mkdir()
        zig.write_bytes(b"fixture only, not executable")
        cfg = user / ".zw3d-native-modeling/local-tools.json"
        env = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR", "LANG") if k in os.environ}
        env.update(USERPROFILE=str(user), HOME=str(user), PATH=str(cwd),
                   TMP=str(self.work), TEMP=str(self.work), TMPDIR=str(self.work),
                   APPDATA=str(user / "Roaming"), LOCALAPPDATA=str(user / "Local"))
        def run(host, *args, expected=0):
            cmd = [sys.executable, "-I", "-B", "-S", "-X", "utf8",
                   str(root / "scripts/client.py"), "--host", host, *args]
            result = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True,
                                    encoding="utf8", timeout=30, check=False)
            self.assertEqual(result.returncode, expected, result.stderr or result.stdout)
            return result.stdout
        setup = ("workbuddy", "--setup", "--zw3d-home", str(sdk), "--zig", str(zig), "--json")
        preview = json.loads(run(*setup))
        self.assertFalse(preview["applied"])
        self.assertEqual(Path(preview["config"]), cfg)
        self.assertFalse(cfg.exists())
        self.assertTrue(json.loads(run(*setup, "--apply"))["applied"])
        pinned = cfg.read_bytes()
        self.assertEqual(json.loads(pinned)["zig_sha256"], hashlib.sha256(zig.read_bytes()).hexdigest())
        self.assertFalse(json.loads(run(*setup, "--apply", expected=2))["applied"])
        self.assertEqual(cfg.read_bytes(), pinned)
        for host in ("workbuddy", "codex", "dsh"):
            with self.subTest(host=host):
                report = json.loads(run(host, "--check", "--require", "offline", "--json"))
                self.assertTrue(report["located"])
                self.assertEqual(Path(report["root"]), root)
                self.assertEqual(report["host"], host)
                if sys.platform == "win32":
                    shared = json.loads(run(host, "--check", "--json"))
                    self.assertTrue(shared["located"])
                    self.assertEqual(shared["tools"]["source"], "user")
                    self.assertEqual(Path(shared["tools"]["config"]), cfg)
                    self.assertEqual(cfg.read_bytes(), pinned)
                preview = run(host, "--", "--say", "做一个轴套，外径42长30，内径20，材料45钢")
                self.assertIn("轴套", preview)
                self.assertIn("42", preview)
                self.assertEqual(list(cwd.iterdir()), [])
        link = run("codex","--","--brief","--do",
                   "零件吊板;轮廓厚8 (0,0)(60,0)(60,24)弧经(30,54)至(0,24)闭合",
                   "--then","厚度改为12","--final-only")
        self.assertIn("仅建末版",link)
        flange = run("workbuddy","--","--brief","--do","新建原生止口盘",
                     "--then","盘厚加2，六孔改八孔，沉孔跟随",
                     "--then","顶面 以D32孔为中心 环槽外径46内径38深2","--final-only")
        self.assertIn("1 个基版和 1 项追加",flange)
        self.assertIn("--before",run("dsh","--","--view","-h"))
        self.assertTrue((root / "scripts/review87.py").is_file())
        row = "零件孔板;轮廓厚12(0,0)(168,0)(168,128)(0,128)闭合;孔阵列(14,14)8列6行列距20行距20D6"
        reply = run("dsh","--","--brief","--do",row,"--then","孔25直径改为8，孔25右移2",
                    "--then","列距改为19，行距改为19","--then","阵列1基准孔径改为7","--final-only")
        self.assertIn("通孔25直径9mm",reply)
        link = "零件连杆;轮廓厚12包络孔1R16、孔2R16;通孔(0,0)D14;通孔(100,0)D12"
        self.assertIn("外半径22mm",run("workbuddy","--","--brief","--do",link,
                                     "--then","孔2外半径改为22，孔位不变"))
        self.assertTrue((root/"scripts/lean89.py").is_file())
        canvas = (root / "assets/plate.html").read_text("utf-8")
        self.assertIn("三维预览",canvas)
        self.assertIn("connect-src 'none'",canvas)
        self.assertFalse(any(token in canvas for token in ("https:", "fetch(", "XMLHttpRequest", "innerHTML", "<script src")))
        self.assertFalse(pkg.eligible("assets/unreviewed.html"))
        self.assertFalse(list(cwd.iterdir()))
        gen = [sys.executable, "-I", "-B", "-S", "-X", "utf8",
               str(root / "scripts/make_rocker.py"), "rocker.dxf"]
        fixture = subprocess.run(gen,cwd=cwd,env=env,capture_output=True,timeout=15)
        self.assertEqual(fixture.returncode,0,fixture.stderr)
        self.assertIn("OUTLINE",run("codex","--","--dxf","rocker.dxf","--layers"))
        sample = ("--","--dxf","rocker.dxf","--thickness","12","--outline-layer","OUTLINE",
                  "--holes-layer","HOLES","--material","Q355B","--title","三角摇臂")
        run("workbuddy",*sample,"--sketch","base.svg")
        svg = (cwd/"base.svg").read_bytes()
        self.assertEqual(svg.count(b"<circle "),4)
        self.assertNotIn(b"href=",svg)
        edit = run("dsh",*sample,"--then","厚度改为16，通孔1直径改为24",
                   "--then","孔4移到(29,20)，通孔4直径改为32",
                   "--final-only","--sketch","revised.svg")
        self.assertIn("孔4 Ø32(29,20)",edit)
        self.assertNotEqual(svg,(cwd/"revised.svg").read_bytes())
        self.assertEqual({p.name for p in cwd.iterdir()},{"rocker.dxf","base.svg","revised.svg"})
        board = "原生参数板80×60×8，通孔(0,0)D10"
        revised = run("codex","--","--brief","--do",board,
                      "--then","板厚改为12，孔1右移8","--final-only")
        self.assertIn("80×60×12，孔1(8,0)D10",revised)
        run("workbuddy","--","--do",board,"--sketch","board.html")
        diagram = (cwd/"board.html").read_text("utf-8")
        self.assertIn("孔1中心X",diagram)
        self.assertNotIn("<script src",diagram)
        panel = [*gen[:-2],str(root/"scripts/make_panel.py"),"panel.dxf"]
        fixture = subprocess.run(panel,cwd=cwd,env=env,capture_output=True,timeout=15)
        self.assertEqual(fixture.returncode,0,fixture.stderr)
        run("dsh","--","--dxf","panel.dxf","--thickness","14","--outline-layer","OUTLINE",
            "--holes-layer","HOLES","--window-layer","WINDOWS","--pocket-layer","POCKETS",
            "--pocket-depth","4","--then","腔2深度改为7","--sketch","panel.html")
        self.assertIn("腔2深度",(cwd/"panel.html").read_text("utf-8"))
        self.assertIn("中心Ø34",run("codex","--welcome"))
        run("workbuddy","--","--do",'原生参数板168×120×14，四角R12，居中孔阵4列4行，孔距42×28，D10，中心孔D30，定位孔(70,0)D8，材料Q235，命名联动孔板',
            "--then",'中心孔直径改为32，孔2右移3，孔阵孔径加2，孔距不变',"--sketch","mixed.html")
        self.assertIn("孔阵孔径",(cwd/"mixed.html").read_text("utf-8"))
        run("dsh","--","--do","原生参数板140×100×12，长圆通槽(-16,12)总长44宽10沿X",
            "--then","槽移到(15,-13)，槽长改为50，槽宽改为12","--sketch","slot.html")
        self.assertIn("槽中心X",(cwd/"slot.html").read_text("utf-8"))
        run("dsh","--","--do","零件三段轴;材料45钢;回转剖面(0,0)(0,12)(16,12)(16,19)(40,19)(40,10)(68,10)(68,0)闭合",
            "--then","剖面边3Z改为18，剖面边4外径改为42","--sketch","lathe.html")
        self.assertIn("[18.0,21.0]",(cwd/"lathe.html").read_text("utf-8"))
        (cwd/"inclined.txt").write_text("零件偏置轴套;回转剖面原点(20,-30,8)轴向(3,0,4)(-5,4)(-5,9)(15,9)(15,4)闭合",encoding="utf8")
        run("workbuddy","--","--turn-file","inclined.txt","--then","剖面边2外径加4","--sketch","inclined.html")
        self.assertIn('[0.6,0.0,0.8]',(cwd/"inclined.html").read_text("utf-8"))
        (cwd/"part.txt").write_text("零件轮廓板;轮廓厚8(0,0)(60,0)(60,20)(0,20)闭合;通孔(10,10)D6;长圆槽(40,10)长20宽6沿U贯通\n改型 孔1直径改为8",encoding="utf8")
        run("dsh","--","--design-file","part.txt","--then","槽1宽加2","--sketch","part.html")
        self.assertIn('"seed95":',(cwd/"part.html").read_text("utf-8"))
        for module in ("step_profile95","import_profile95","design_text95","profile_seed95","slot95"):
            self.assertTrue((root/"scripts"/(module+".py")).is_file())
        for module in ("import_turn94","step_axis94","turn_cli94"):
            self.assertTrue((root/"scripts"/(module+".py")).is_file())
        run("workbuddy","--","--do","零件法兰;回转剖面(0,5)(0,32)(10,32)(10,5)闭合;端面孔Z0到10(18,0)D4;端面孔Z0到10(0,18)D4;端面孔Z0到10(-18,0)D4;端面孔Z0到10(0,-18)D4","--then","PCD改为40，端面孔直径改为6","--sketch","ring.html")
        self.assertIn('id="holes96">[1,3,',(cwd/"ring.html").read_text("utf-8"))
        self.assertTrue((root/"scripts/step_flange96.py").is_file())
        self.assertIn("沉孔直径14",run("codex","--","--brief","--example","10.2","--then","孔1沉孔直径改为14","--final-only"))
        run("dsh","--","--example","9.3","--sketch","example.html")
        self.assertTrue((cwd/"example.html").is_file())
        self.assertIn("预览 3 件",run("dsh","--","--brief","--batch","--example","10","--also","--example","9","--also","--example","30"))
        family=run("workbuddy","--","--brief","--batch","--example","10.2","--then","孔1沉孔直径改为14","--also","--example","9.3")
        self.assertIn("沉孔直径14",family)
        self.assertIn("腔2深7",family)
        for module in ("step_recess97","import_recess97","pocket_circle97"):
            self.assertTrue((root/"scripts"/(module+".py")).is_file())
        run("dsh","--","--dxf","panel.dxf","--thickness","14","--outline-layer","OUTLINE",
            "--holes-layer","HOLES","--window-layer","WINDOWS","--pocket-layer","POCKETS",
            "--pocket-depth","4","--then","窗1右移2，腔2左移2","--sketch","drag.html")
        self.assertIn("轮廓点",(cwd/"drag.html").read_text("utf-8"))
        self.assertEqual(sorted(f.relative_to(self.work).as_posix() for f in root.rglob("*") if f.is_file()),
                         names)
        self.assertEqual(pkg.build(root), data)


if __name__ == "__main__":
    unittest.main()
