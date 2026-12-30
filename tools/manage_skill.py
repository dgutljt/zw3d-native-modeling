"""Offline, opt-in per-host upgrades. Use a trusted copy of this tool and its manifest."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys
from contextlib import contextmanager

NAME = "zw3d-native-modeling"
HOSTS = ("codex", "workbuddy", "dsh", "claude", "cursor")
PIN = "local-tools.json"
MANIFEST = Path(__file__).absolute().with_name("runtime-files.txt")
# Update only when reviewing a new release. SHA-256 over sorted "digest  relative/path\n".
CURRENT = "38b65a856fa54fa5b3f8b74720e4ecf47548f4f564b8592275c0d5ae670f1501"
KNOWN = {CURRENT: "V10.1.1",
         "990ddd8b7db96254fe79292cddb22c02b3c66888cbd732a8a1ea01237b5b73d8": "V10.1",
         "016173e89abfa62a8820d0043cc5f27bfb77795d25846cab6b6c7e9a1f7b40fa": "V10.0",
         "84064102dab65ed73b1af530d85ba5ae070b658caacd982ccfbc3c7318703710": "V9.9",
         "847262246e1dc9bad891b0237d03de7fe77aa1a55a2c97784ad0132c72e50c33": "V9.8",
         "faac2a800b6b0b87b9121b7b9130025df487dbab84c3cfe50029b080992dd0c7": "V9.7",
         "02379c2fb6e932c2606e0dc82210fc8b03a4f29c32c63da79c9803afd3e04468": "V9.6",
         "c9f7e46099f13e6a3f78c38d1278357bad3d98da72bcdbfabc59dfc3cee99c98": "V9.5",
         "6a19d7901784e1e82fdb6102230557a0b590bd7bc3998895b518d0e4f7f91045": "V9.4",
         "7ed2cd3dd47772f1b43eb9fc19ce64416ea096019daad3a44bfec6983727cbcb": "V9.3",
         "79577ca43cac519842d18f21264239594ccb9c28af478c3e00566838bc18bb4f": "V9.2",
         "d0e7cb4c4526ef20ba0da5de8b17e09d1a98e4bc067022cbb553d25904c7e117": "V9.1",
         "583e66f00a47dbade35c1c4fefa85d7e623f0bb11b31c03b8d38cd33c88373f3": "V9.0",
         "07a1dc9eca30225b1c9cd595f408db8bba7658bc85ffcdb9cfea670d4dd8ee28": "V8.9",
         "8f24d8852691a283ad26c5b5825714d7a59ef1fa832c93ad7b997260b7b8806d": "V8.8",
         "1b52f5ae10009df515f9c0999a53bfc2cddbdd1478db48d3c7bc7d573f78044c": "V8.7",
         "18ab9f312d6bea6b657ff4d404a648ea60a622dd693ae1f50d44ce6e94cb7f08": "V8.6.1",
         "d9afb2bca986cc5992df11e21b7100dbee7a5a5dd9c7a6442f821e566fe3685a": "V8.6",
         "fad672d88059e7b9db49898ae1d59020aec12e19c1273e2c3cd62399838a47b5": "V5"}
DIRS = {"scripts", "assets", "agents", "references"}
DEV = {".git", ".github", "tools", "tests", "docs", "examples", ".gitignore", ".gitattributes",
       "README.md", "README_EN.md", "UPGRADE.md", "PRIVACY.md", "NOTICE.md", "CHANGELOG.md", "LICENSE.md", "LICENSE.txt"}


def need(ok, message):
    if not ok:
        raise ValueError(message)


def plain(path, folder=True):
    """Check every existing component, including junctions on Python 3.11."""
    need(path.is_absolute() and ".." not in path.parts and not path.drive.startswith("\\\\")
         and not str(path).startswith(("//", "\\\\")), "需要本机绝对路径")
    for p in (*reversed(path.parents), path):
        try:
            info = p.lstat()
        except FileNotFoundError:
            continue
        mode = info.st_mode
        need(not (stat.S_ISLNK(mode) or getattr(info, "st_file_attributes", 0) & 0x400), "目录或文件含链接")
        if p == path and not folder:
            need(stat.S_ISREG(mode) and info.st_nlink == 1, "不是独立普通文件")
        else:
            need(stat.S_ISDIR(mode), "路径中含非目录")
    return path


def available(path):
    """Detect conflicting Windows handles without modifying the file."""
    if os.name == "nt":
        import ctypes as c
        api = c.WinDLL("kernel32", use_last_error=True)
        api.CreateFileW.restype = c.c_void_p
        handle = api.CreateFileW(str(path), 0x80000000, 0, None, 3, 0x80, None)
        if handle == c.c_void_p(-1).value:
            raise OSError("文件被占用或不可读取，请关闭相关操作")
        api.CloseHandle(c.c_void_p(handle))
    else:
        import fcntl
        with path.open("rb") as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)


def read(path, limit=4_000_000, exclusive=False):
    plain(path, False)
    if exclusive:
        available(path)
    with path.open("rb") as f:
        raw = f.read(limit + 1)
    need(len(raw) <= limit, "文件超出发布范围")
    return raw


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def fingerprint(items):
    return digest("".join(f"{items[k]}  {k}\n" for k in sorted(items)).encode())


def pin(path):
    raw = read(path, 16384, True)
    def fields(pairs):
        need(len(dict(pairs)) == len(pairs), "本机配置字段重复")
        return dict(pairs)
    obj = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=fields)
    need(isinstance(obj, dict) and set(obj) == {"home", "zig", "zig_sha256"}
         and all(isinstance(v, str) and v.isprintable() for v in obj.values())
         and re.fullmatch("[0-9a-f]{64}", obj["zig_sha256"])
         and all(Path(obj[k]).is_absolute() and ".." not in Path(obj[k]).parts
                 and not obj[k].startswith(("\\\\", "//")) for k in ("home", "zig"))
         and Path(obj["zig"]).name.lower() == "zig.exe", "本机工具配置格式异常，停止升级")
    return raw


def inventory(root, manifest, source=False):
    plain(root)
    if not root.exists():
        need(not source, "来源不存在")
        return None
    full = source and plain(root/"tools").is_dir()
    if full:
        need(read(root/"tools/runtime-files.txt") == read(MANIFEST), "源码清单与工具不一致")
    items, private = {}, None
    for p in root.iterdir():
        if p.name in DIRS:
            plain(p)
            for f in p.iterdir():
                plain(f, False)
                k = f.relative_to(root).as_posix()
                test = re.fullmatch(r"scripts/(?:test_[a-zA-Z0-9_]+|selftest)\.py", k)
                if full and test:
                    continue
                need(k in manifest or test and not source, "存在额外文件，停止操作")
                items[k] = digest(read(f, exclusive=not source))
        elif p.name in {"SKILL.md", "LICENSE"}:
            items[p.name] = digest(read(p, exclusive=not source))
        elif full and p.name in DEV:
            plain(p, p.name in {".git", ".github", "tools", "tests", "docs", "examples"})
        elif not source and p.name == PIN:
            private = digest(pin(p))
        else:
            raise ValueError("目录含非发行内容，停止操作")
    stamp = fingerprint(items)
    need(stamp in KNOWN, "无法识别发行内容，文件可能已修改，已保留原目录")
    need(not source or stamp == CURRENT and set(items) == manifest, "来源不是受支持的完整当前版本")
    return [stamp, private]


def move(src, dest):
    need(plain(src).is_dir() and not plain(dest).exists(), "目标已存在或来源消失")
    src.rename(dest)


@contextmanager
def locked(archive):
    plain(archive).mkdir(parents=True, exist_ok=True)
    path = plain(archive/".busy", False)
    with path.open("xb"):
        pass
    try:
        yield
    finally:
        plain(path, False).unlink()


def swap(target, incoming, saved, before, after, files):
    """Both moves stay on one volume. Never remove or overwrite existing versions."""
    need(inventory(target, files) == before, "目标已变化")
    if before:
        move(target, saved)
    moved = False
    try:
        if after:
            move(incoming, target)
            moved = True
        need(inventory(target, files) == after, "换版后文件核对失败")
    except BaseException:
        if moved:
            move(target, incoming)
        if before:
            move(saved, target)
        raise


def manage(opts):
    home = plain(Path.home())
    target = plain(home/("."+opts.host)/"skills"/NAME)
    archive = plain(home/("."+NAME)/"backups"/opts.host)
    need(not os.path.lexists(archive/".busy"), "该端有操作锁，请先检查上次操作")
    names = read(MANIFEST).decode("utf-8-sig").splitlines()
    need(names and len(names) == len(set(n.casefold() for n in names)) and
         all(re.fullmatch(r"LICENSE|SKILL\.md|agents/openai\.yaml|(?:scripts|assets|references)/[a-zA-Z0-9_-]+\.[a-z]+", n)
             for n in names), "清单无效")
    files = set(names)
    before = inventory(target, files)
    if opts.rollback is not None:
        need(re.fullmatch("[0-9a-f]{16}", opts.rollback), "回滚编号无效")
        job = plain(archive/opts.rollback)
        incoming, saved = job/"old", job/"retired"
        record = json.loads(read(job/"rollback.json", 4096).decode("utf8"))
        after = inventory(incoming, files)
        # Restoring an uninstalled skill requires a vacant target and the exact backup.
        need((before[0] == CURRENT if before else after is not None) and not plain(saved).exists()
             and record == dict(host=opts.host, code=opts.rollback, old=after, new=before),
             "回滚记录与当前版本、配置或备份不符")
    elif opts.uninstall:
        if not before:
            print("该端未安装，未改动。")
            return
        after = None
    else:
        src = plain(opts.source.absolute())
        need(not (src.is_relative_to(target) or target.is_relative_to(src)
                  or src.is_relative_to(archive) or archive.is_relative_to(src)), "来源与目标重叠")
        inventory(src, files, source=True)
        after = [CURRENT, before[1] if before else None]
        if after == before:
            print("已经是相同版本，未改动。")
            return
    desc = lambda a: KNOWN[a[0]] if a else "未安装"
    print(f"{opts.host}  {target}  {desc(before)} → {desc(after)}")
    if before and before[1]:
        print("保留该端原有的 local-tools.json")
    if not opts.apply:
        print("仅预览。核实来源并停止使用此技能后，原命令追加 --apply", opts.host)
        return
    with locked(archive):
        if opts.rollback is None:
            job = archive/secrets.token_hex(8)
            job.mkdir()
            incoming, saved = job/"new", job/"old"
            if not opts.uninstall:
                incoming.mkdir()
                for name in sorted(files):
                    out = incoming/name
                    out.parent.mkdir(exist_ok=True)
                    with out.open("xb") as f:
                        f.write(read(src/name))
                if before and before[1]:
                    with (incoming/PIN).open("xb") as f:
                        f.write(pin(target/PIN))
            record = dict(host=opts.host, code=job.name, old=before, new=after)
            with (job/"rollback.json").open("x", encoding="utf8") as f:
                json.dump(record, f)
        need(inventory(incoming, files) == after, "准备目录已变化")
        plain(target.parent).mkdir(parents=True, exist_ok=True)
        swap(target, incoming, saved, before, after, files)
    if opts.rollback:
        print("回滚完成。")
    else:
        action = "已移至备份目录" if opts.uninstall else "已换版"
        print(f"{action}。回滚预览参数 --host {opts.host} --rollback {job.name}")
    print("请重新加载该端技能并核对实际版本。")


def main(argv=None):
    cli = argparse.ArgumentParser(allow_abbrev=False, description=__doc__)
    cli.add_argument("--host", choices=HOSTS, required=True)
    op = cli.add_mutually_exclusive_group(required=True)
    op.add_argument("--source", type=Path, help="已解压的技能根目录或完整源码根目录")
    op.add_argument("--rollback", help="该端的备份编号")
    op.add_argument("--uninstall", action="store_true", help="将该端已识别的技能移至备份目录，可回滚")
    cli.add_argument("--apply", choices=HOSTS, help="重复同一宿主名才执行，默认只预览")
    args = cli.parse_args(argv)
    if args.apply and args.apply != args.host:
        cli.error("--apply 必须与 --host 一致")
    try:
        manage(args)
    except (OSError, ValueError, RecursionError) as exc:
        print(f"操作已停止。{exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
