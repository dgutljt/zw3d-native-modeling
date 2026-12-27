"""Read a self-contained STEP once; return a bounded design phrase, never CAD commands."""
import json
import math
from pathlib import Path
import re
import subprocess
import sys


def _number(v,digits=6):
    if not math.isfinite(v):
        raise ValueError("回转坐标必须有限")
    raw=f"{v:.{digits}f}".rstrip("0").rstrip(".")
    return "0" if raw=="-0" else raw


def _pair(p):
    return "("+",".join(_number(v) for v in p)+")"


def _triple(p):
    return "("+",".join(_number(v,12) for v in p)+")"


def design(record):
    """Only numeric geometry crosses the STEP/command boundary."""
    rows=record["rows"]
    if not 3<=len(rows)<=128 or any(len(row) not in (2,4) for row in rows):
        raise ValueError("仅支持由 3 至 128 条直线或三点弧构成的单圈剖面")
    if any(not math.isfinite(v) or abs(v)>=100000 or v!=round(v,6) for row in rows for v in row):
        raise ValueError("回转剖面坐标须在 ±100000 mm 内，最多 6 位小数")
    o,d=record["origin"],record["axis"]
    if len(o)!=3 or len(d)!=3 or not abs(math.hypot(*d)-1)<1.e-8 or not max(map(abs,o))<=100000:
        raise ValueError("原回转轴超出支持范围")
    frame=""
    if _triple(o)!="(0,0,0)" or _triple(d)!="(0,0,1)":
        frame="原点"+_triple(o)+"轴向"+_triple(d)
    text=[]
    for i,p in enumerate(rows):
        text.append(_pair(p[:2]))
        if len(p)==4:
            text.append("弧经"+_pair(p[2:])+("至" if i+1<len(rows) else ""))
    result="零件回转件;回转剖面"+frame+"".join(text)+"闭合"
    if record.get("holes"):
        from flange_math96 import basis, stations
        holes=record["holes"]
        u,v=basis([round(c,12) for c in d])
        if any(math.dist(src,dst)>1.e-8 for src,dst in [(record["u"],u),(record["v"],v)]):
            raise ValueError("重建可能改变孔位角度，请保留原件")
        start,end,i,j=stations(rows,holes)
        if (start,end,i,j)!=(record["start"],record["end"],record["start_index"],record["end_index"]):
            raise ValueError("端面与孔口不一致，无法自动恢复孔位")
        for hole in holes:
            if any(c!=round(c,6) or abs(c)>=100000 for c in [*hole["center"],hole["d"]]):
                raise ValueError("孔心或直径超出六位坐标范围")
            result+=";端面孔Z"+_number(start)+"到"+_number(end)+_pair(hole["center"])+"D"+_number(hole["d"])
    if len(result)>4096:
        raise ValueError("单件回转指令超过 4096 字，请保留原件并选择较少的边")
    return result


def _extract(data,folder,entry="turn"):
    # Worker only. No label, colour, filename or material is used as a dimension.
    if folder:
        from runtime_check import ocp_directory
        sys.path.insert(1,str(ocp_directory(folder)))
    import step_xcaf
    from OCP.BRep import BRep_Builder
    from OCP.TopoDS import TopoDS_Compound
    import step_axis94
    # Keep all roots, including free construction wires in a separate STEP root.
    # Names are deliberately not decoded or used here. The reader uses mm.
    parts=step_xcaf._read_bytes(data)
    whole=TopoDS_Compound()
    builder=BRep_Builder()
    builder.MakeCompound(whole)
    for _,shape in parts:
        builder.Add(whole,shape)
    try:
        return step_axis94.extract(whole)
    except ValueError as problem:
        if "个实体" in str(problem) or "128 面" in str(problem):
            raise
        import step_flange96
        try:
            return step_flange96.extract(whole)
        except ValueError as err:
            if entry!="auto":
                raise ValueError(f"回转件未匹配（{str(problem)[:60]}），端面孔未匹配（{str(err)[:60]}）") from err
            hole_issue=str(err)
        import step_profile95
        try:
            return step_profile95.extract(whole)
        except ValueError as plate:
            import step_recess97
            try:
                return step_recess97.extract(whole)
            except ValueError as recess:
                raise ValueError(f"无法确认回转件（{str(problem)[:30]}）、端面孔（{hole_issue[:30]}）、"
                                 f"等截面板（{str(plate)[:36]}）或平底孔腔（{str(recess)[:50]}）。"
                                 "请保留原件，或用普通导入") from recess


def _worker():
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    try:
        record=_extract(sys.stdin.buffer.read(),sys.argv[2] if len(sys.argv)>2 else None,sys.argv[1])
        value={"part":record}
    except ImportError:
        value={"problem":"需与所选解释器匹配的 OCP，可指定 --ocp-python 和 --ocp-dir。原件未动"}
    except ValueError as exc:
        msg=str(exc)
        if "OCP" in msg:
            msg="请核对 --ocp-dir 和解释器版本。可用 --ocp-python 指向匹配的本机 Python"
        elif "external" in msg.lower():
            msg="请先导出不含外部引用的单件 STEP"
        elif not re.search("[一-鿿]",msg):
            msg="请检查 STEP 完整性、长度单位及实体数量"
        value={"problem":msg[:220]}
    except Exception:
        value={"problem":"无法读取独立 STEP，请确认几何完整、单位明确且本机 OCP 可用"}
    print("\nTURN94="+json.dumps(value,allow_nan=False,ensure_ascii=True,separators=(",",":")),flush=True)


def convert(path,ocp_dir=None,python=None,*,entry="turn"):
    """Isolate native loader output and allow all three clients to share one OCP."""
    path=Path(path)
    cmd=[str(python or sys.executable),"-I","-B","-X","utf8",str(Path(__file__).resolve()),entry]
    if ocp_dir:
        cmd.append(str(ocp_dir))
    data=path.read_bytes()
    if not data.lstrip().upper().startswith(b"ISO-10303-21;") or not data.rstrip().upper().endswith(b"END-ISO-10303-21;"):
        raise ValueError("请提供完整的 STEP Part 21 文件")
    try:
        run=subprocess.run(cmd,input=data,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                           check=True,timeout=90,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        payload=[s[7:] for s in run.stdout.splitlines() if s.startswith(b"TURN94=")]
        if len(payload)!=1:
            raise ValueError("未得到唯一结果")
        reply=json.loads(payload[0])
    except (OSError,subprocess.SubprocessError,ValueError) as exc:
        raise ValueError("本机 STEP 读取未完成，请检查 Python 与 OCP 版本，保留原件") from exc
    if "problem" in reply:
        raise ValueError(reply["problem"])
    if data!=path.read_bytes():
        raise ValueError("读取时 STEP 已变化，请重新预览")
    part=reply["part"]
    if entry=="auto" and "outer" in part:
        if "pockets" in part or "blind_holes" in part:
            from import_recess97 import design as stepped
            phrase=stepped(part,"台阶板")
            notice="单侧平底孔腔，法向"+_triple(part["normal"])
        else:
            from import_profile95 import design as plate
            phrase=plate(part)
            notice="等截面板，法向"+_triple(part["normal"])
        if part.get("candidates",1)>1:
            notice+=f"，{part['candidates']} 个可行方向，取最薄"
    else:
        phrase=design(part)
        notice="沿原轴"+_triple(part["axis"])+"，Z0 在"+_triple(part["origin"])
    if part["loose_edges"] or part["loose_vertices"]:
        notice+=f"，另有散边{part['loose_edges']}、散点{part['loose_vertices']}未建"
    return phrase,notice


if __name__=="__main__":
    _worker()
