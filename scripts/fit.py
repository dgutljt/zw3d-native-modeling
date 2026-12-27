"""Flat, geometry-driven assembly drafts. The native receipt proves placement only."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path, PureWindowsPath
import shutil
import time

import assembly
import assemble
from assembly import require, digest
import exchange
from exchange import write
import fit_geometry
import step_extract
import step_frames


def arrays_only(case, result):
    """A conservative output policy. Never borrow poses from other candidates."""
    require(case["mode"]=="partial", "只补阵列适用于局部错位")
    initial = {x["id"]:x["matrix"] for x in case["instances"]}
    rows = [dict(r, matrix=initial[r["id"]], status="unresolved", reason="withheld")
            if r["status"]=="placed" and r["reason"]!="array_gap" else dict(r)
            for r in result["instances"]]
    return dict(result,instances=rows)


REASONS = {"connected":"保留输入位置", "array_gap":"直线或圆周缺位", "datum":"整体参考件",
           "joint_group":"孔组与结合面", "joint_register":"止口与多处定位", "joint_shoulder":"支承台肩",
           "joint_stack":"杆头与孔座","multi_host":"多件共同定位","group_fit":"整组复位","peer_frame":"重复件相对位置",
           "axis_fit":"轴孔", "axis_stop":"轴孔与端面", "hole_group":"孔组",
           "peer_stack":"相同件堆叠", "peer_slot":"相同件孔位", "withheld":"保守模式保留原位",
           "no_supported_mate":"无可用定位"}


def review(job, reopened):
    with (job/"review.csv").open("x",encoding="utf-8-sig",newline="") as f:
        w = csv.writer(f)
        w.writerow(["装配序号","实例","中望ID","原生零件","状态","定位线索"])
        for j,r in enumerate(reopened["instances"],1):
            label = {"kept":"原位","placed":"候选","unresolved":"未决"}[r["status"]]
            if r["reason"]=="datum":
                label = "基准"
            w.writerow([j,r["id"],r["native_id"],r["file"],label,REASONS[r["reason"]]])


def layout(result, lookup, ids, root="Fit.Z3ASM"):
    rows = result["instances"]
    require(len(rows)==len(ids) and {x["id"] for x in rows}==set(ids), "装配建议缺件或重复")
    require(result["anchor"] in ids, "未指定装配基准")
    children = []
    for x in rows:
        link = lookup[ids[x["id"]]]
        require(x["status"] in {"kept","placed","unresolved"}, "未知定位状态")
        matrix = assemble._compose(assemble._placement({"matrix":x["matrix"]}),
                                   assemble._placement({"matrix":link["frame"]}))
        children.append(dict(file=link["file"],matrix=matrix,mode="fixed"))
    spec = dict(parts_dir="pack",root=root,assemblies=[dict(file=root,components=children)])
    return spec, assemble.plan(spec)


def actual(job, root, rows, flat, result, lookup, ids, children):
    """Join SDK instance IDs to insertion sequence. Use reopened world matrices."""
    table,counts,opened = assembly.parse(rows,PureWindowsPath(job/"pack"),
                                        flat_root=root if flat else None)
    require(root in opened and (job/"pack"/root).stat().st_size>0, "装配未重开")
    placed = [r for r in rows if r[0]=="placed" and r[1]==root]
    order = {int(r[2]):r[3] for r in placed}
    worlds = {path.split("/")[-1]:value for (path,),value in table["world"].items()}
    n = len(children)
    require(set(order)==set(range(n)) and
            len(placed)==len(set(order.values()))==counts["world"]==counts["local"]==len(worlds)==n,
            "重开后实例数量或序号变化")
    peak, inst = 0., []
    for i,(r,c) in enumerate(zip(result["instances"],children,strict=True)):
        k = order[i]
        name,state,local = table["local"][root,k]
        ref,_,matrix = worlds[k]
        require(name==ref==c["file"] and state[1]=="4","引用或定位状态变化")
        for actual_pose in (local,matrix):
            peak = max(peak,max(abs(x-y) for x,y in zip(c["matrix"],actual_pose,strict=True)))
        link = lookup[ids[r["id"]]]
        measured = assemble._compose(matrix, step_frames.inverse(link["frame"]))
        inst.append(dict(r,matrix=measured,native_id=k,file=name))
    require(peak<=assemble.TOL,"重开后位姿发生变化")
    return dict(anchor=result["anchor"],instances=inst),peak


def render(job, result, lookup, ids, *, cache=None, hashes=None, items=None, root="Fit.Z3ASM"):
    """Cold translation and placement in one session, or verified part copies only."""
    import native
    t0 = time.perf_counter()
    spec,info = layout(result,lookup,ids,root)
    write(job/"assemble.json",spec)
    pack = job/"pack"
    pack.mkdir()
    originals = {}
    if cache is not None:
        for n in info["parts"]:
            p = cache/n
            require(p.resolve(strict=True)==p and p.is_file() and p.stat().st_size, "非独立原生零件")
            originals[n] = digest(p)
            require(not hashes or hashes[n]==originals[n],"零件缓存发生变化")
            shutil.copyfile(p,pack/n)
            require(digest(pack/n)==originals[n],"零件副本不一致")
        action,header = "blind_fit",assemble.header(info,native.literal)
    else:
        require(items and sorted(r["dest"] for r in items)==info["parts"],"原生翻译清单不符")
        action,header = "exchange",exchange.header(items,info,False)
    t1 = time.perf_counter()
    build = native.build(job,action,header)
    t2 = time.perf_counter()
    rows = native.execute(job,*build)
    t3 = time.perf_counter()
    if cache is None:
        require([r[1] for r in rows if r[0]=="translated"]==[x["dest"] for x in items],"翻译回执不完整")
        exchange.readback(job,info,rows)
    else:
        for n,h in originals.items():
            require(digest(pack/n)==digest(cache/n)==h,"原生零件发生变化")
    reopened,delta = actual(job,root,rows,cache is not None,result,lookup,ids,info["assemblies"][root])
    write(job/"reopened.json",reopened)
    stats = Counter(i["status"] for i in reopened["instances"])
    seconds = dict(stage=round(t1-t0,3),compile=round(t2-t1,3),session=round(t3-t2,3),
                   readback=round(time.perf_counter()-t3,3))
    return dict(root=root,instances=len(ids),parts=len(info["parts"]),counts=dict(stats),
                delta_max=delta,seconds=seconds,cache=cache is not None,native_reopened=True,
                fit_verified=False)


def brief(result, where=None):
    rows = result['instances']
    c = Counter(r['status'] for r in rows)
    datum = sum(r.get('reason')=='datum' for r in rows)
    return (f"装配草案 {len(rows)} 件 | 保留 {c['kept']}，新基准 {datum}，"
            f"候选 {c['placed']-datum}，未决 {c['unresolved']}" +
            (f" | 已重开 {where}" if where else " | 仅预览"))


def main(argv):
    import tempfile
    t0 = time.perf_counter()
    ap = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    ap.add_argument("--fit",required=True,type=Path)
    ap.add_argument("--mode",choices=["partial","named","anonymous"],default="partial")
    ap.add_argument("--reuse",type=Path,help="Same STEP's verified import job")
    ap.add_argument("--reencode",action="append",metavar="LEAF.stp",
                    help="原生转换异常时只重编码指定的独立 STEP，允许重复给出")
    ap.add_argument("--arrays-only",action="store_true",help="只采纳已有直线或圆周阵列的缺位")
    ap.add_argument("--encoding",choices=["utf-8","gbk","gb18030","cp1252"],default="utf-8")
    ap.add_argument("--out",type=Path)
    ap.add_argument("--execute",action="store_true")
    a = ap.parse_args(argv)
    require(not a.arrays_only or a.mode=="partial", "--arrays-only 只适用于 partial")
    require(not a.reencode or (a.execute and not a.reuse),"重编码需新的执行目录，不能复用缓存")
    try:
        import fit_solver
    except ImportError as e:
        raise ValueError("自动装配需 NumPy") from e
    p = a.fit.resolve(strict=True)
    require(p.suffix.lower() in {'.step','.stp'} and exchange.index(p),"需要自包含、含产品树的 STEP")
    if a.execute:
        require(a.out and not a.out.exists() and a.out.absolute()==a.out.resolve(),"请指定全新短目录 --out")
    with tempfile.TemporaryDirectory() as tmp:
        job = a.out.resolve() if a.execute else Path(tmp)
        if a.execute:
            job.mkdir(parents=True)
        source = job/"source"
        data = step_extract.extract(p,source,encoding=a.encoding,
            callback=lambda db,rec:step_frames.tree(db,rec,a.encoding))
        cache = hashes = None
        if a.reuse:
            prior = a.reuse.resolve(strict=True)
            meta = json.loads((prior/"verified.json").read_text("utf-8-sig"))
            require(meta.get("passed") and meta["sha256"]==data["sha256"] and meta["assemblies"]>0,
                    "请提供同一 STEP 验证通过的导入目录")
            cache = prior/"pack"
            check = prior/"checks.json"
            if check.is_file():
                hashes = json.loads(check.read_text("utf-8-sig")).get("filenames_sha256")
        case,links = fit_geometry.scene(source,data,a.mode)
        t1 = time.perf_counter()
        proposal = fit_solver.solve(case)
        result = arrays_only(case,proposal) if a.arrays_only else proposal
        t2 = time.perf_counter()
        if not a.execute:
            print(brief(result))
            return 0
        ids = {r["id"]:r["part"] for r in case["instances"]}
        write(job/"proposal.json",proposal)
        items = [dict(r,dest=Path(r["file"]).stem+".Z3PRT",kind="STEP") for r in data["parts"]]
        if a.reencode:
            from fit_recode import prepare
            write(job/"reencoded.json",prepare(source,items,a.reencode))
        stats = render(job,result,links,ids,cache=cache,hashes=hashes,items=items)
        review(job,json.loads((job/"reopened.json").read_text("utf-8")))
        require(digest(p)==data["sha256"],"源文件已变化")
        stats["seconds"].update(prepare=round(t1-t0,3),solve=round(t2-t1,3))
        write(job/"fit.json",dict(stats,sha256=data["sha256"],mode=a.mode,arrays_only=a.arrays_only,
                                  search=proposal["stats"]))
        print(brief(result,a.out/"pack"/stats["root"]))
        return 0
