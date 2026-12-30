"""Build a self-contained starter ZIP from the reviewed runtime and a pinned local gallery."""
import argparse
import hashlib
import io
from pathlib import Path
import re
import stat
import sys
import zipfile

# Isolated Python (-I) does not put the entry script's directory on sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import package_skill as runtime
finally:
    sys.path.pop(0)


FOLDER = "ZW3D-Starter"
GALLERY = "ZW3D-examples.html"


def _local(path):
    if path.drive.startswith("\\\\") or str(path).startswith(("//", "\\\\")):
        raise ValueError("Use a local file path")
    # Check from the root down before reaching a possible redirected directory.
    for parent in reversed(path.absolute().parents):
        try:
            runtime.checked(parent)
        except FileNotFoundError:
            break


def _read(path):
    info = runtime.checked(path)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError(f"Not a single regular file: {path.name}")
    return path.read_bytes()


def _guide(raw):
    """Adapt the source checkout instructions to the extracted starter layout."""
    text = raw.decode("utf-8-sig")
    text = text.replace("解压运行 ZIP", "解压启动包")
    text = text.replace("`scripts/client.py`", f"`{runtime.NAME}/scripts/client.py`")
    text = text.replace("在可信的完整源码目录中执行。运行 ZIP 不含升级工具。",
                        "在已解压且可信的 `ZW3D-Starter` 目录中执行。")
    text = text.replace("使用同一发布版本的源码和运行包。下面从完整源码本身读取已核对的运行文件，"
                        "`--source` 也接受已解压运行包内含 `SKILL.md` 的目录。",
                        "`--source` 指向本包内含 `SKILL.md` 的运行目录。")
    text = text.replace("Use the complete, trusted source checkout.",
                        "Run from the trusted, extracted `ZW3D-Starter` directory.")
    text = re.sub(r"--source \.(?=[\s`]|$)", lambda _: "--source .\\"+runtime.NAME, text)
    text = text.replace("本仓库公开分发 ZW3D Native Modeling 的源文件、运行包、说明文档与示例。",
                        "本启动包包含 ZW3D Native Modeling 运行文件、升级工具、说明文档与离线示例。")
    text = text.replace("仓库中的 C++ 文件", "包中的 C++ 文件").replace("运行包不含客户文件", "启动包不含客户文件")
    text = text.replace("首页插图和交互演示", "离线交互演示")
    text = text.replace("[文档中的参数]", "[离线示例库中的参数]")
    text = re.sub(r"\((?:\./)?examples/README\.md(?:#[^)]*)?\)", f"({GALLERY})", text)
    text = re.sub(r"\((?:\./)?README\.md(?:#[^)]*)?\)", "(START.html)", text)
    text = re.sub(r"\((?:\./)?references/", f"({runtime.NAME}/references/", text)
    return text.encode("utf-8")


def build(examples, sha256):
    _local(examples)
    if examples.suffix.lower() != ".html" or not re.fullmatch(r"[0-9a-fA-F]{64}", sha256):
        raise ValueError("Provide a local .html gallery and a 64-digit SHA256")
    gallery = _read(examples)
    if not gallery or hashlib.sha256(gallery).hexdigest() != sha256.lower():
        raise ValueError("Gallery missing or SHA256 mismatch")

    repo = runtime.REPO
    for directory in (repo, repo/"tools", repo/"docs"):
        runtime.checked(directory)
    manifest = repo/"tools"/"runtime-files.txt"
    data = runtime.build(runtime.SOURCE, manifest)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        files = {path: archive.read(path) for path in archive.namelist()}

    skill = files[f"{runtime.NAME}/SKILL.md"].decode("utf-8-sig")
    versions = re.findall(r"(?m)^# [^\r\n]*?\b(V[0-9]+(?:\.[0-9]+)*)[ \t]*\r?$", skill)
    page = _read(repo/"docs"/"start.html").decode("utf-8-sig")
    if len(versions) != 1 or "__VERSION__" not in page:
        raise ValueError("Check the SKILL.md version heading and start.html version placeholder")
    files["START.html"] = page.replace("__VERSION__", versions[0]).encode("utf-8")
    files["LICENSE"] = files[f"{runtime.NAME}/LICENSE"]
    files[GALLERY] = gallery
    for name in ("UPGRADE.md", "NOTICE.md"):
        files[name] = _guide(_read(repo/name))
    for name in ("manage_skill.py", "runtime-files.txt", "setup_windows.ps1"):
        files["tools/"+name] = _read(repo/"tools"/name)

    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_STORED) as archive:
        for path in sorted(files):
            entry = zipfile.ZipInfo(f"{FOLDER}/{path}", (1980, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, files[path])
    return output.getvalue()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--examples", type=Path, required=True, help="Local offline gallery (.html)")
    parser.add_argument("--sha256", required=True, help="Expected SHA256 of that exact HTML file")
    parser.add_argument("--output", type=Path, required=True, help="New .zip file. Also writes .zip.sha256")
    args = parser.parse_args(argv)
    try:
        _local(args.output)
        data = build(args.examples, args.sha256)
        print(runtime.write_release(args.output, data), args.output)
    except (OSError, ValueError, SyntaxError) as error:
        parser.exit(1, f"Starter rejected: {error}\n")


if __name__ == "__main__":
    main()
