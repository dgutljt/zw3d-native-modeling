"""One SDK session per request. Queries never send an edit reply."""
import json
from pathlib import Path
import shutil
import struct
import threading
import time

from assembly import digest, require
from edit_plan import _read
import locate83
from select84 import resolve, summary, parse, selection_name
import select84_names as labels
from select84_geometry import geometry, verify
from zw3d import write_json


def source(path):
    if path.is_dir() and path.name.lower()=="pack":
        path = path.parent
    if not path.is_dir() or not (path/"select84.json").is_file():
        return (*locate83.source(path),None,None)
    root = path.resolve(strict=True)
    receipt = root/"select84.json"
    require(not receipt.is_symlink() and receipt.stat().st_size<=32_000_000,"选择记录异常")
    state, receipt_hash = _read(receipt)
    slot, leaf = state["slot"], state["file"]
    require(state["schema"]==1 and slot in ("pack","trial") and Path(leaf).name==leaf
            and leaf.isprintable() and ":" not in leaf and Path(leaf).suffix.lower()==".z3prt"
            and type(state["round"])==int and 0<=state["round"]<10**8, "上轮零件记录无效")
    file, cache = root/slot/leaf, root/"geometry84.json"
    require(file.is_file() and file.resolve()==file and not file.is_symlink() and
            cache.is_file() and cache.resolve()==cache and not cache.is_symlink()
            and cache.stat().st_size<=128_000_000, "上轮零件或几何记录缺失")
    stamp = digest(file)
    geo, expected = _read(cache)
    require(stamp==state["sha256"] and expected==state["geometry_sha256"]
            and geo["sha256"]==stamp, "上轮零件或几何记录已改变，请重新定位")
    require(geo["selected"]==state["selected"] and geo["candidates"]==state["candidates"]
            and geo["status"]==state["status"], "选择范围已改变，请重新定位")
    labels.validate(state,geo)
    manifest=root/"handoff.json"
    if manifest.exists():
        require(not manifest.is_symlink() and manifest.stat().st_size<=256_000,"交接记录异常")
        table=_read(manifest)[0]["files_sha256"]
        require(table.get("select84.json")==receipt_hash and table.get("geometry84.json")==expected
                and table.get(slot+"/"+leaf)==stamp, "交接后的选择或零件已变化")
    return file,stamp,state["round"],Path(leaf),state,geo


def header(part,editing,export,converting,literal):
    # locate83.inc is included for its guarded import, not its command loop.
    return "\n".join([
        "static const bool preserveName=true;",
        "static const char* partLeaf="+literal(part.name)+";",
        "static const char* stepLeaf="+(literal(part.with_suffix(".stp").name) if export else "NULL")+";",
        "static const char* stepMaterial="+(literal("待定") if converting else "NULL")+";",
        "static constexpr Request83 requests[]={{}};",
        "static DirectOp directOps[1]={};",
        "static const bool edit84="+("true;" if editing else "false;")])


def reply(token,plan):
    operations = plan["operations"]
    buf = bytearray(token.encode("ascii")+struct.pack("<i",len(operations)))
    for a,o in zip(plan["selected"],operations):
        k = o["axis"]
        span = a.get("native_span",(a["box"][k],a["box"][k+3]))
        buf += struct.pack("<13d",o["kind"],k,o["side"],o["before"],o["to"],*a["p"],
                           *span,len(a["ids"]),a["sign"],o.get("offset",False) if o["kind"]==2 else o["bevel"])
    return buf


def session(native,run,build,requests,state,editing):
    name,token = build[1:3]
    log = run/"read.log"
    finished = threading.Event()
    errors, sent = [], []
    def choose():
        marker = f"ready84\t{name}".encode("ascii")
        while not finished.wait(.06):
            try:
                with log.open("rb") as f:
                    f.seek(max(0,log.stat().st_size-128))
                    if marker not in f.read().splitlines():
                        continue
                    f.seek(0)
                    raw = f.read()
            except (FileNotFoundError,PermissionError):
                continue
            packet = reply(token,dict(operations=[],selected=[]))
            try:
                rows = [s.split("\t") for line in raw.decode("mbcs").split("\n") if (s:=line.rstrip("\r"))]
                require(rows[0][:2]==["session",name] and rows[0][3:]==[token]
                        and rows[1]==["begin",name] and rows[-1]==["ready84",name],"会话标识不符")
                plan = resolve(requests,geometry(rows),state)
                packet = reply(token,plan)
                sent.append(packet)
            except Exception as exc:
                errors.append(exc)
            try:
                temp = run/"targets84.tmp"
                with temp.open("xb") as f:
                    f.write(packet)
                temp.rename(run/"targets84.bin")
            except OSError as exc:
                errors.append(exc)
            return
    if editing:
        thread = threading.Thread(target=choose,name="geometry84",daemon=True)
        thread.start()
    try:
        rows = native.execute(run,*build)
    except RuntimeError as err:
        if errors:
            raise errors[0] from err
        if log.is_file():
            for line in reversed(log.read_text("mbcs",errors="replace").splitlines()):
                if line.startswith("blocked\t"):
                    raise ValueError("几何不适用，未交付。"+line[8:108]) from err
        raise
    finally:
        finished.set()
        if editing:
            thread.join(timeout=2)
    if errors:
        raise errors[0]
    old = geometry(rows)
    plan = resolve(requests,old,state)
    require(not editing or sent==[reply(token,plan)], "会话结束时选择结果不一致")
    return rows,old,plan


def run(args,requests=None):
    start = time.perf_counter()
    file,stamp,generation,part,state,cached = source(args.part)
    if requests is None:
        requests=parse(args.say,(state or {}).get("names",{}))
    name=None
    if getattr(args,"name",None) is not None:
        name=selection_name(args.name)
        labels.check_name(name,requests,state)
    editing = bool(requests and requests[0]["verb"])
    require(editing or not args.step, "仅改型时可加 --step")
    if any({"previous","candidate","prior","named"}.intersection(r["query"]) for r in requests):
        require(state,"请传入含 select84.json 的上轮作业目录")
    fast=bool(name and cached and not editing)
    if not args.execute:
        preview=resolve(requests,cached,state) if cached else None
        msg = (summary(preview,cached) if cached else args.say[:120]+"，执行时从实测几何选取")
        if name and (not preview or preview["selected"]):
            msg+="，拟命名 "+name
        print(f"预览 {file.name} | {msg}。未启动中望。")
        return 0
    import native
    out = args.out or Path(time.strftime("zw_%Y%m%d_%H%M%S"))
    work = out.absolute()
    require(not work.exists() and not work.is_symlink() and work.resolve()==work,"请选择新的普通目录")
    if fast:
        plan=resolve(requests,cached,state)
        require(plan["selected"],summary(plan,cached))
    else:
        native.resolve_tools()
    converting = file.suffix.lower()!=".z3prt"
    require(part.name.isprintable() and ":" not in part.name and len(part.name.encode("mbcs"))<=120
            and len(str(work).encode("mbcs"))<152, "请缩短路径或检查文件名")
    if not fast:
        body = header(part,editing,args.step,converting,native.literal)
    work.mkdir(parents=True,exist_ok=False)
    (work/"trial").mkdir()
    trial = work/"trial"/part.name
    copy = work/"input.stp" if converting else trial
    shutil.copyfile(file,copy)
    require(digest(copy)==stamp, "副本与原件不一致")
    write_json(work/"plan.json",dict(file=file.name,source_sha256=stamp,say=args.say,requests=requests))
    if fast:
        # A label on a fingerprint-bound scan does not modify geometry.
        rows,geo=[],cached
        begin=built=end=0
    else:
        begin = time.perf_counter()
        build = native.build(work,"select84",body)
        built = time.perf_counter()
        rows,geo,plan = session(native,work,build,requests,state,editing)
        end = time.perf_counter()
    require(digest(file)==stamp and (not converting or digest(copy)==stamp),"原文件或 STEP 副本已变化")
    require(trial.is_file() and not trial.is_symlink() and trial.stat().st_size, "未找到完整的原生副本")
    ops, sha = plan["operations"],digest(trial)
    original,targets=geo,plan["selected"]
    slot, status, record = "trial",plan["status"],None
    if ops:
        new = geometry(rows,"after")
        selected,record = verify(rows,plan,geo,new)
        slot,status,geo = "pack","edited",new
        plan["selected"] = selected
        names,note=labels.carry(state,original,geo,targets,selected,name)
        require(sha!=stamp,"改型未保存")
        files = [trial]+([trial.with_suffix(".stp")] if args.step else [])
        require(all(f.is_file() and f.stat().st_size and not f.is_symlink() for f in files), "缺少交付文件")
        hashes = {f.name:digest(f) for f in files}
        record["source_sha256"] = stamp
        write_json(work/"verified.json",dict(mode="select84",passed=True,parts={part.name:record},files_sha256=hashes))
        write_json(work/"direct.json",dict(file=part.name,round=generation+1,operations=ops,
                                           sha256=sha,parent_sha256=stamp))
    else:
        require((converting or stamp==sha) and not any(r[0] in ("picked84","direct_feature") for r in rows),
                "查询副本发生意外改变")
        names,note=labels.carry(state,geo,geo,targets,targets,name)
    msg = summary(plan,geo)+note+("，沿用实测" if fast else "")
    if geo["skipped"]:
        msg += f'，{geo["skipped"]}条边未完整回读'
    data = dict(sha256=sha,status=status,selected=plan["selected"],candidates=plan["candidates"],**names)
    cache = work/"geometry84.json"
    with cache.open("x",encoding="utf-8") as f:
        json.dump({**geo,**data},f,ensure_ascii=False,separators=(",",":"),allow_nan=False)
    receipt = dict(schema=1,file=part.name,slot=slot,parent_sha256=stamp,round=generation+bool(ops),
                   say=args.say,summary=msg+labels.brief(names.get("names",{})),total=plan["total"],geometry_sha256=digest(cache),**data)
    write_json(work/"select84.json",receipt)
    secs = round(time.perf_counter()-start,3)
    write_json(work/"quick.json",dict(sessions=0 if fast else 1,seconds=secs,compile=round(built-begin,3),
                                      session=round(end-built,3),operations=len(ops),status=status))
    if ops:
        pending = work/"pending"
        pending.mkdir()
        for f in files:
            f.rename(pending/f.name)
        pending.rename(work/"pack")
        print(f"{part.stem} {msg}，已重开，{secs:g} 秒 | {out/'pack'}")
    else:
        print(f"{part.stem} {msg} | {out}")
    return 2 if (editing and not ops) or (name and not targets) else 0
