"""Offline runtime probe shared by Codex, DSH and WorkBuddy. Never starts ZW3D."""
from pathlib import Path
import os
import re
import sys
import shutil
import argparse
import json
# Allow invoking this file with -I, independent of the caller's PYTHONPATH.
_SCRIPTS = Path(__file__).resolve().parent
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0,str(_SCRIPTS))
import runtime_check as runtime
import client_config


def entry_version(folder):
    entry=folder/"SKILL.md"
    try:
        if not entry.is_file():return "not found"
        # Other installations and project entries are data only. Read a bounded header.
        with entry.open("r",encoding="utf-8-sig") as stream:
            heading=re.search(r"^# .+? (V[0-9]+(?:\.[0-9]+)*)\s*$",stream.read(65536),re.MULTILINE)
    except (OSError,UnicodeError):
        return "entry unreadable"
    return heading[1] if heading else "version unknown"


def package_check(folder):
    for path in ("assets/direct_edit.inc","scripts/direct_edit.py","scripts/compact_model.py",
                 "scripts/client.py","scripts/client_config.py","scripts/quick.py","scripts/native.py"):
        if not (folder/path).is_file():
            raise RuntimeError("Missing "+path)
    for cmd in ["turn","inspect","gear","features","assemble","rename","bevel","drive","pair","housing","spline","bearing","explode","movie","edit","webgear","involute","audit","clash","standard","automatch","refit","splitcase","reducer"]:
        runner={"turn":"turned","inspect":"assembly"}.get(cmd,cmd)
        assets=[f"scripts/{runner}.py"]
        if cmd in {"standard","automatch","refit","splitcase","reducer"}:
            assets+=["assets/standard_catalog.json","assets/train.json"]
        elif cmd == "pair":
            assets += ["assets/pair.json","assets/bevel_pair.json"]
        else:
            assets.append(f"assets/{cmd}.inc")
        if cmd in {"explode","movie"}:
            assets += ["assets/mesh.inc","assets/metal.hlsl","scripts/studio.py","scripts/d3d.py"]
        if cmd=="bearing":assets += ["assets/bearing_catalog.json","scripts/seats.py"]
        if not all((folder/path).is_file() for path in assets):
            raise RuntimeError("Missing module: "+cmd)
    for file in ("drawing","dwg_host","review_drawing","scan","views","mechanism","linkage","step_probe","differential","pinion","profile_edges","change_review","change_impact"):
        if not (folder/"scripts"/(file+".py")).is_file():raise RuntimeError("Missing "+file)
    for file in ("step_xcaf","step_study","step_view","step_section","step_compare","runtime_check","mass_input","mass_properties","edit_plan","feature_probe","local_rebuild"):
        if not (folder/"scripts"/(file+".py")).is_file():raise RuntimeError("Missing "+file)


def _ocr_files(win):
    net=win/"Microsoft.NET/Framework64/v4.0.30319"
    meta=win/"System32/WinMetadata"
    files=[net/"csc.exe"]+[net/(s+".dll") for s in ("System.Runtime","System.Runtime.WindowsRuntime","System.Web.Extensions")]
    files.extend(meta/("Windows."+s+".winmd") for s in ("Foundation","Media","Graphics","Globalization","Storage"))
    return all(p.is_file() for p in files)


def _native(overrides):
    # Caller has already selected both tools. Never probe PATH for an unpinned Zig.
    import native
    saved={k:os.environ.get(k) for k in overrides}
    try:
        os.environ.update(overrides)
        return native.resolve_tools()
    finally:
        for key,value in saved.items():
            if value is None:
                os.environ.pop(key,None)
            else:
                os.environ[key]=value


def _selection(folder,args):
    if args.zw3d_home is None and args.zig is None:
        return client_config.select(folder,args.config)
    # Legacy one-shot flags may be paired with an explicit environment override.
    home=args.zw3d_home or os.getenv("ZW3D_HOME")
    zig=args.zig or os.getenv("ZW3D_ZIG")
    if not home or not zig:
        raise ValueError("请同时指定 --zw3d-home 和 --zig，或使用 --config")
    return dict(source="arguments",config=None,**client_config.validated(home,zig))


def inspect(args):
    folder=_SCRIPTS.parent
    focused=args.require in ("step","offline")
    pyok=sys.version_info>=(3,11) and sys.maxsize>2**32
    flags={"offline":pyok}
    result=dict(entry=str(folder),version=entry_version(folder),python=sys.executable,
                python_version=sys.version.split()[0],bits=64 if sys.maxsize>2**32 else 32,
                checks=flags,errors={},configuration={},require=args.require,
                scope="File discovery only. No runtime imports of optional dependencies, CAD or license tests.")
    errors,config=result["errors"],result["configuration"]
    if not pyok:
        errors["python"]="Select a trusted 64-bit Python 3.11+"
    if args.require!="offline":
        try:
            if args.ocp_dir is not None:
                config["ocp_dir"]=str(runtime.ocp_directory(args.ocp_dir))
                found=True
            else:
                found=runtime.located("OCP")
        except (OSError,ValueError) as e:
            errors["step"]=str(e)
            found=False
        flags["step"]=pyok and found
        if not found:
            errors.setdefault("step","Provide a matching OCP package or --ocp-dir")
    if focused:
        if args.require=="step":
            needed=("step_study.py","step_section.py","step_view.py","step_xcaf.py")
            if not all((_SCRIPTS/f).is_file() for f in needed):
                flags["step"]=False
                errors["step"]="Incomplete STEP package"
        return result
    package_check(folder)
    result["hosts"]={name:entry_version(Path.home()/name/"skills"/"zw3d-native-modeling")
                     for name in (".codex",".dsh",".workbuddy")}
    result["candidates_not_executed"]=runtime.candidates()
    result["free_mib"]=shutil.disk_usage(Path.cwd()).free//1048576
    modules=result["modules"]={k:runtime.located(k) for k in ("pymupdf","ezdxf","win32com","numpy","PIL")}
    is_win=sys.platform=="win32"
    video=args.ffmpeg if args.ffmpeg is not None else os.getenv("ZW3D_FFMPEG")
    if video is not None:
        try:
            config["ZW3D_FFMPEG"]=str(runtime.explicit(video))
        except (OSError,ValueError) as exc:
            errors["ZW3D_FFMPEG"]=str(exc)
    cad=None
    if is_win and (args.zwcad_home is not None or "ZWCAD_HOME" in os.environ or args.require=="dwg"):
        try:
            home=client_config.zwcad_install(args.zwcad_home)
            config["ZWCAD_HOME"]=str(home)
            cad=home/"Zwcadm"/"ZwcadmStart.exe"
        except (OSError,ValueError) as exc:
            errors["ZWCAD_HOME"]=str(exc)
    z=None
    flags["native"]=False
    if is_win and pyok:
        try:
            selected=result["tools"]=_selection(folder,args)
            overrides={"ZW3D_HOME":selected["home"],"ZW3D_ZIG":selected["zig"]}
            config.update(overrides)
            with client_config.selected_pair(selected):
                z,zig=_native(overrides)
            result["native_paths"]={"ZW3D_HOME":str(z),"ZW3D_ZIG":str(zig)}
            flags["native"]=True
        except (OSError,RuntimeError,ValueError,TypeError,AttributeError) as err:
            errors["native"]=str(err)+"。请核实工具来源，先预览 scripts/client.py "+client_config.SETUP
    elif not is_win:
        errors["native"]="Windows x64 and ZW3D 2026 required"
    if z is None and "ZW3D_HOME" in config:
        z=Path(config["ZW3D_HOME"])
    appdata=os.getenv("APPDATA")
    result["user_plugin_directory"]=bool(appdata and (Path(appdata)/"ZWSOFT/ZW3D/ZW3D 2026/custom/apilibs").is_dir())
    video=config.get("ZW3D_FFMPEG") or (str(z/"ffmpeg.exe") if z else None)
    result["ffmpeg_path"]=video if "ZW3D_FFMPEG" not in errors else None
    result["zwcad_path"]=str(cad) if cad is not None else None
    flags["pdf"]=pyok and modules["pymupdf"]
    flags["dxf"]=flags["pdf"] and modules["ezdxf"]
    flags["dwg"]=flags["dxf"] and cad is not None and modules["win32com"]
    flags["ocr"]=pyok and is_win and _ocr_files(Path(os.getenv("SystemRoot",r"C:\Windows")))
    flags["views"]=flags["native"] and modules["numpy"] and modules["PIL"]
    flags["video"]=bool(flags["views"] and video and "ZW3D_FFMPEG" not in errors and Path(video).is_file())
    return result


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument("--require",choices=("offline","step","pdf","dxf","dwg","ocr","native","views","video"),
                   default=None,help="Exit 2 only for missing files in this area. offline and step are quick checks.")
    p.add_argument("--json",action="store_true")
    p.add_argument("--config",type=Path,help="Trusted absolute JSON path, as in client.py --setup")
    for arg in ("ocp-dir","zw3d-home","zig","ffmpeg","zwcad-home"):
        p.add_argument("--"+arg,type=Path,help="Explicit absolute trusted location, not saved")
    args=p.parse_args(argv)
    if args.config is not None and (args.zw3d_home is not None or args.zig is not None):
        p.error("--config 与 --zw3d-home / --zig 请分开使用")
    try:
        report=inspect(args)
    except (OSError,RuntimeError,ValueError) as exc:
        print(json.dumps({"error":str(exc)}) if args.json else str(exc))
        return 1
    required=args.require or ("native" if sys.platform=="win32" else "offline")
    report["require"]=required
    report["located"]=report["checks"][required]
    if args.json:
        print(json.dumps(report,ensure_ascii=False))
    else:
        print("Skill:",report["entry"],report["version"])
        print("Python:",report["python"],report["python_version"],report["bits"],"bit")
        print("Files located:",", ".join(k for k,v in report["checks"].items() if v) or "-")
        print("Missing or unavailable:",", ".join(k for k,v in report["checks"].items() if not v) or "-")
        for key in ("hosts","modules","native_paths","tools","configuration","errors","candidates_not_executed",
                    "ffmpeg_path","zwcad_path","user_plugin_directory","free_mib"):
            if key in report and report[key] not in ({},None):
                print(key,report[key])
        print(report["scope"])
    return 0 if report["located"] else 2


if __name__=="__main__":
    raise SystemExit(main())
