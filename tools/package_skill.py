"""Build the reviewed runtime ZIP with the Python standard library only."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import stat
import zipfile


NAME = "zw3d-native-modeling"
TOOLS = Path(__file__).resolve().parent
REPO = TOOLS.parent
SOURCE = (REPO.parent / NAME if REPO.name == "public" and not (REPO / "SKILL.md").is_file()
          else REPO)
MANIFEST = TOOLS / "runtime-files.txt"
REQUIRED = {"LICENSE", "SKILL.md", "agents/openai.yaml", "scripts/client.py", "scripts/quick.py",
            "scripts/doctor.py", "scripts/native.py", "scripts/runtime_check.py",
            "scripts/client_config.py"}
TYPES = {"assets": {".json", ".cpp", ".inc", ".cs", ".hlsl"},
         "references": {".md"}, "scripts": {".py"}}


def eligible(name):
    if name in {"LICENSE", "SKILL.md", "agents/openai.yaml", "assets/plate.html", "assets/lathe.html"}:
        return True
    if not re.fullmatch(r"(assets|references|scripts)/[A-Za-z0-9_][A-Za-z0-9_-]*\.[a-z]+", name):
        return False
    folder, filename = name.split("/")
    if filename.lower().startswith(("test_", "selftest.", "local-tools.", "local_tools.")):
        return False
    return Path(filename).suffix in TYPES[folder]


def checked(path):
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError(f"Link or reparse point in release input: {path.name}")
    return info


def inventory(root, manifest=MANIFEST):
    """Read exact paths only. Never add files based on a directory scan."""
    checked(root)
    checked(manifest)
    names = manifest.read_text(encoding="utf-8-sig").splitlines()
    if len({item.casefold() for item in names}) != len(names):
        raise ValueError("Duplicate or case-colliding paths in runtime-files.txt")
    for item in names:
        if not eligible(item):
            raise ValueError(f"Invalid runtime path: {item!r}")
    missing = REQUIRED - set(names)
    if missing:
        raise ValueError(f"Incomplete manifest: {sorted(missing)}")
    for directory in (*TYPES, "agents"):
        checked(root / directory)
    candidates = {f"{folder}/{p.name}" for folder in TYPES for p in (root / folder).iterdir()
                  if eligible(f"{folder}/{p.name}")}
    unreviewed = candidates - set(names)
    if unreviewed:
        raise ValueError("Review files before adding paths to tools/runtime-files.txt: " +
                         ", ".join(sorted(unreviewed)))
    for item in names:
        info = checked(root / item)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink > 1:
            raise ValueError(f"Not a single regular file: {item}")
    return sorted(names)


def build(root, manifest=MANIFEST):
    data = io.BytesIO()
    # Stored files decouple archive bytes from the build machine's zlib version.
    with zipfile.ZipFile(data, "w", compression=zipfile.ZIP_STORED) as archive:
        for item in inventory(root, manifest):
            raw = (root / item).read_bytes()
            text = raw.decode("utf-8-sig")
            if not text.strip() or "\0" in text or re.search(
                    r"(?i)[a-z]:[\\/]+users[\\/]+|-----BEGIN [A-Z ]*PRIVATE KEY-----", text):
                raise ValueError(f"Check file content for private or invalid data: {item}")
            if item.endswith(".json"):
                json.loads(text)
            elif item.endswith(".py"):
                compile(raw, item, "exec")
            entry = zipfile.ZipInfo(f"{NAME}/{item}", (1980, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, raw)
    return data.getvalue()


def write_release(output, data):
    if output.suffix.lower() != ".zip" or "\n" in output.name or "\r" in output.name:
        raise ValueError("Choose a new .zip file")
    digest = hashlib.sha256(data).hexdigest()
    checksum = output.with_name(output.name + ".sha256")
    output.parent.mkdir(parents=True, exist_ok=True)
    if checksum.exists() or checksum.is_symlink():
        raise FileExistsError(f"Checksum already exists: {checksum}")
    with output.open("xb") as stream:
        stream.write(data)
    with checksum.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(f"{digest}  {output.name}\n")
    return digest


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--source", type=Path, default=SOURCE, help="Skill root containing SKILL.md")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--output", type=Path, help="New ZIP path. Also writes a .zip.sha256 file")
    action.add_argument("--audit", action="store_true", help="Validate the release without writing files")
    args = parser.parse_args()
    try:
        data = build(args.source)
        if args.audit:
            print("Runtime OK. SHA256", hashlib.sha256(data).hexdigest())
        else:
            print(write_release(args.output, data), args.output)
    except (OSError, ValueError, SyntaxError) as error:
        parser.exit(1, f"Release rejected: {error}\n")


if __name__ == "__main__":
    main()
