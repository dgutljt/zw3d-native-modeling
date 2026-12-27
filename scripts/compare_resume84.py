"""离线比较同一份输入的续建与完整重建。只读已确认安全结束的两次作业。"""
import argparse
import math
from pathlib import Path
import sys

from assembly import digest, require
from edit_plan import _read
from resume_state84 import _file, _source


def _checked(root,resumed):
    root=Path(root).absolute()
    result=_read(_file(root/"verified.json"))[0]
    require(result.get("passed") is True and result.get("resume84")==1,
            "需提供 --resume 成功作业及完整原生记录")
    job,rows,hashes=_source(root,_file(root/"read.log").read_bytes())
    require(hashes["input.json"]==result["input_sha256"] and hashes["plan.json"]==result["plan_sha256"],
            "输入或计划与成功记录不符")
    name=job["name"]
    for ext in (".Z3PRT",".stp"):
        leaf=name+ext
        require(digest(_file(root/"pack"/leaf))==result["files_sha256"][leaf],leaf+" 文件摘要不符")
    info=result["recovery"]
    start=info["reused_steps"]
    length=len(job["steps"])
    require(type(start) is int and 0<=start<length and (start>0)==resumed
            and info["total_steps"]==length and info["executed_steps"]==length-start,
            "依次指定续建与完整重建目录")
    opened=[r for r in rows if r[0]=="resumed"]
    require((opened==[rows[0]] and rows[0][1:2]==[str(start)] if resumed else not opened)
            and rows[-2:]==[["make_done","0"],["end","0"]],"缺少续建重开或原生退出记录")
    starts=[r for r in rows if r[0]=="building"]
    finished=[r[1] for r in rows if r[0]==("built" if job.get("measure_at_end") else "step")]
    require(starts==[["building",str(i),str(job["steps"][i]["kind"])] for i in range(start,length)]
            and finished==[str(i) for i in range(start,length)],"日志实建工序与计划不符")
    part=result["parts"][name]
    stages=["nominal","edited","restored"] if job["trial_mm"] else ["nominal"]
    for stage in stages:
        shape=part[stage]
        history=[r for r in rows if r[:2]==["feature",stage]]
        measures=[r for r in rows if r[:2]==["solid",stage]]
        drivers={r[2]:float(r[3]) for r in rows if r[:2]==["parameter",stage]}
        require(len(measures)==1 and len(history)==shape["features"]==int(measures[0][2])>=length
                and all(r[4]=="0" for r in history) and [r[3] for r in history]==shape["templates"]
                and drivers==shape["drivers_mm"] and job["material"]==shape["material"]
                and list(map(float,measures[0][4:]))==[shape["volume_mm3"],*shape["bounds_mm"]],
                "原生回读与成功记录不符")
    return result,{key:part[key] for key in stages}


def compare(resumed,full):
    left,a=_checked(resumed,True)
    right,b=_checked(full,False)
    require(all(left[k]==right[k] for k in ("input_sha256","plan_sha256")) and a.keys()==b.keys(),
            "两次作业须使用同一输入及完整计划")
    for phase,shape in a.items():
        ref=b[phase]
        require(all(shape[k]==ref[k] for k in ("templates","features","material","drivers_mm"))
                and math.isclose(shape["volume_mm3"],ref["volume_mm3"],rel_tol=1.e-7,abs_tol=1.e-5)
                and len(shape["bounds_mm"])==len(ref["bounds_mm"])==6
                and all(abs(x-y)<1.e-4 for x,y in zip(shape["bounds_mm"],ref["bounds_mm"])),
                phase+" 的特征、材料、驱动或几何读数不一致")
    return left["recovery"],a["nominal"]


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument("resumed",type=Path,help="续建作业目录")
    p.add_argument("full",type=Path,help="同输入从头重建的作业目录")
    args=p.parse_args(argv)
    info,shape=compare(args.resumed,args.full)
    print(f"回读一致，续建 {info['executed_steps']} 步，全量 {info['total_steps']} 步。"
          f"共 {shape['features']} 个特征，体积 {shape['volume_mm3']:.15g} mm³。")


if __name__=="__main__":
    try:
        main()
    except (OSError,ValueError,TypeError,AttributeError,KeyError,IndexError) as exc:
        sys.exit("对照未通过。"+str(exc)[:300])
