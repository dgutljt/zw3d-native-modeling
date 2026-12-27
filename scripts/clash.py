"""Static clash and optional measured clearance on a verified native assembly copy."""
import csv
import itertools
import json
import math
from pathlib import Path, PureWindowsPath
import re

import assembly
from assembly import require
from assemble import _name,_number

METHOD_FILES = ("clash.inc", "inspect.inc", "plugin.cpp")


def _two(p):
    require(isinstance(p,list) and len(p)==2,"Specify exactly two selectors")
    for s in p:
        if not isinstance(s,str) or not re.fullmatch(r"-?\d+(?:/\d+)+",s):
            _name(s,{".z3prt"})
    return p


def plan(spec):
    req={"pack","root"}
    require(type(spec) is dict and req<=set(spec)<=req|{"pairs","allow","clearance_mm","measure_gap"},
            "Use pack, root and optional pairs, allow, clearance_mm and measure_gap")
    require(type(spec["pack"]) is str and spec["pack"].strip(),"Invalid pack")
    _name(spec["root"],{".z3asm"})
    p=dict(spec,clearance_mm=_number(spec.get("clearance_mm",0)),pairs=spec.get("pairs",[]),
           allow=spec.get("allow",[]),measure_gap=spec.get("measure_gap",False))
    require(p["clearance_mm"]>=0 and type(p["measure_gap"]) is bool,"Invalid clearance request")
    p["measure_gap"]=p["measure_gap"] or p["clearance_mm"]>0
    require(type(p["pairs"]) is list and ("pairs" not in spec or p["pairs"]),"Use nonempty pairs")
    for pair in p["pairs"]:_two(pair)
    require(type(p["allow"]) is list,"Use a list of allowances")
    for rule in p["allow"]:
        require(type(rule) is dict and set(rule)=={"pair","max_mm3","reason"},"Invalid rule keys")
        _two(rule["pair"])
        require(_number(rule["max_mm3"])>0 and type(rule["reason"]) is str and rule["reason"].strip()
                and rule["reason"].isprintable(),"Specify a documented positive interference allowance")
    return p


def prepare(src,run):
    p=plan(json.loads(src.read_text("utf-8-sig")))
    p.update(assembly.prepare((src.parent/p["pack"]).resolve(strict=True),p["root"],run))
    return p


def header(p,literal):
    selectors="".join("{"+literal(a)+","+literal(b)+"}," for a,b in p["pairs"])
    return assembly.header(p,literal)+f"""
static const char *clashRoot={literal(p["root"])};
static const bool measureGap={int(p["measure_gap"])};
static const char *chosen[][2]={{{selectors}{{NULL,NULL}}}};
"""


def _targets(p,by_id):
    def pair_ids(pair):
        aa,bb=[[q for q,name in by_id.items() if s in (q,name)] for s in pair]
        keys={tuple(sorted((a,b))) for a in aa for b in bb if a!=b}
        require(keys,"Unresolved selector pair "+repr(pair))
        return keys
    targets=set()
    if p["pairs"]:
        for pair in p["pairs"]:targets.update(pair_ids(pair))
    else:
        targets.update(itertools.combinations(sorted(by_id),2))
    require(targets,"No selected instance pair")
    allowed={}
    for rule in p["allow"]:
        keys=pair_ids(rule["pair"])
        require(len(keys)==1,"Allowances must select one exact occurrence pair")
        key=next(iter(keys))
        require(key in targets and key not in allowed,"Unchecked or repeated allowance")
        allowed[key]=rule
    return targets,allowed


def evaluate(p,by_id,rows):
    expected,allowed=_targets(p,by_id)
    checks=[]
    for r in rows:
        if r[0]!="pairStatus":continue
        _,a,b,error,flag,volume,dr,d=r
        key=tuple(sorted((a,b)))
        require(key in expected,"Duplicate or unexpected pair")
        expected.remove(key)
        volume=float(volume);d=float(d)
        require(math.isfinite(volume) and math.isfinite(d),"Invalid SDK readback")
        gap=None
        state="clear";note=""
        if error!="0" or flag not in ("0","1") or volume<0:
            state,note="unknown","中望未给出可信交叠量。分开核查受检组件，勿按无干涉处理。"
        elif flag=="1" or volume>1e-6:
            if key in allowed and 0<volume<=allowed[key]["max_mm3"]:
                state,note="allowed",allowed[key]["reason"]
            else:
                state,note="interference","对照接触区域检查孔轴、轴肩、齿相和装配偏移。仅按已知配合给出允许量。"
        elif p["measure_gap"]:
            if dr!="0" or d<0:
                state,note="unknown","最小距离读取失败，须单独复测。"
            else:
                gap=d
                if gap+1e-7<p["clearance_mm"]:
                    state,note="too_close",f"距离不足 {p['clearance_mm']-gap:.6f} mm，按可调轴线另作试装再测。"
        checks.append(dict(a=a,b=b,file_a=by_id[a],file_b=by_id[b],volume_mm3=volume,clearance_mm=gap,
                           status=state,suggestion=note,interference_rc=int(error),distance_rc=int(dr)))
    require(not expected,"Incomplete clash scan")
    issues=[x for x in checks if x["status"] not in ("clear","allowed")]
    return dict(checked_pairs=len(checks),checks=checks,issues=issues,passed=not issues,
                accepted_pairs=sum(x["status"]=="allowed" for x in checks),all_pairs=not p["pairs"])


def check_readback(info,t,rows):
    """Recompute the pair decision from an already validated assembly tree."""
    world={k[0]:v for k,v in t["world"].items() if v[0].lower().endswith(".z3prt")}
    by_id={}
    for r in rows:
        if r[0]!="position":continue
        _,key,name,*m=r
        require(key in world and key not in by_id and name==world[key][0],"Changed occurrence")
        require(len(m)==12 and all(abs(float(a)-b)<=1e-7 for a,b in zip(m,world[key][2])),"Changed pose")
        by_id[key]=name
    require(set(world)==set(by_id),"Missing part")
    result=evaluate(info,by_id,rows)
    result.update(root=info["root"],parts=len(world),requested_clearance_mm=info["clearance_mm"])
    return result


def verify(info,run,rows):
    assembly.verify(info,run,rows)
    t=assembly.parse(rows,PureWindowsPath(run/"pack"))[0]
    result=check_readback(info,t,rows)
    with (run/"clash.csv").open("x",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,list(result["checks"][0]));w.writeheader()
        for record in result["checks"]:
            w.writerow({k:("'"+v if type(v) is str and v.startswith(("=","+","-","@")) else v)
                        for k,v in record.items()})
    print("Clash decision:", "PASS" if result["passed"] else "REVIEW",len(result["issues"]),"issues",flush=True)
    return result
