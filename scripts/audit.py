"""Check declared BOM, poses and optional constraint evidence against a native readback."""
import json, math, re
from pathlib import PureWindowsPath
from collections import Counter
import assembly,assemble
from assembly import require

def observed_world(table, root):
    """Keep local evidence for every link. A fixed leaf can have a moving parent."""
    result = {}
    for (path,), (name, _, matrix) in table["world"].items():
        parent, state = root, []
        for uid in path.split("/")[2::2]:
            key = parent, uid
            child, flags, _ = table["local"][key]
            state.append((parent, uid, flags, table["mates"][key]))
            parent = child
        result[path] = dict(file=name, matrix=list(matrix), state=state)
    return result


def _mate_ids(record):
    if not record or len(record)<2 or record[0]!="0" or record[1]!=str(len(record)-2):
        return None
    ids=set(record[2:])
    if len(ids)!=len(record)-2 or not all(re.fullmatch(r"[1-9][0-9]*",i) for i in ids):
        return None
    return ids


def mate_receipts(table, rows):
    """Identify typed operations in assemble.inc and reconcile both ends on reopen.

    cvxCompInqConsState codes 2 and 3 alone mean under/well constrained.
    An independent inspect or clash log usually cannot identify the mate type.
    """
    evidence, anchors, seen = {}, {}, set()
    for index,row in enumerate(rows):
        if row[0]!="placed" or len(row)!=5:
            continue
        _,parent,ordinal,uid,name=row
        key=parent,uid
        label=parent+"/"+uid
        if key in seen:
            evidence.pop(label,None)
            continue
        seen.add(key)
        local=table["local"].get(key)
        if not local or local[0]!=name:
            continue
        if ordinal=="0":
            if local[1][1]=="4":
                anchors[parent]=key
            continue
        anchor=anchors.get(parent)
        ids=_mate_ids(table["mates"].get(key))
        base_ids=_mate_ids(table["mates"].get(anchor))
        if not ids or not base_ids or not ids<=base_ids or index+1>=len(rows):
            continue
        op=rows[index+1]
        if len(op)==2 and op[0]=="lock" and ids=={op[1]}:
            evidence[label]="lock"
        elif len(op)==2 and op[0]=="concentric" and index+2<len(rows):
            plane=rows[index+2]
            if len(plane)==3 and plane[0]=="plane" and len(ids)==2 and ids=={op[1],plane[1]}:
                evidence[label]="journal"
    return evidence


def _mode_check(item,path,state,receipts,issue=None):
    result=dict(file=item["file"],path=path,expected=item["mode"],status="unverified",chain=[])
    if issue or not state or len(state)!=len(path.split("/")[2::2]):
        return dict(result,reason=issue or "missing_constraint_evidence")
    parents=item.get("parent_modes")
    if parents is not None and len(parents)!=len(state)-1:
        return dict(result,status="mismatch",reason="parent_depth_changed")
    requested=(parents if parents is not None else [None]*(len(state)-1))+[item["mode"]]
    uncertain=None
    for expected,(parent,uid,flags,mates) in zip(requested,state,strict=True):
        code=flags[1] if len(flags)>1 and flags[0]=="0" else None
        ids=_mate_ids(mates)
        receipt=receipts.get(parent+"/"+uid)
        result["chain"].append(dict(parent=parent,uid=uid,expected=expected,state_code=code,
                                    mate_count=None if ids is None else len(ids),type_receipt=receipt))
        if code=="5":
            return dict(result,status="mismatch",reason="overconstrained")
        if code not in ("1","2","3","4"):
            uncertain="unknown_constraint_state"
        elif expected is None and code!="4":
            uncertain="declare_parent_modes"
        elif expected is not None and code!=str(assemble.MODES[expected]):
            return dict(result,status="mismatch",reason="different_constraint_state")
        elif ids is None:
            uncertain="missing_or_invalid_mates"
        elif expected=="free" and ids:
            return dict(result,status="mismatch",reason="unexpected_mates")
        elif expected in ("journal","lock"):
            if len(ids)<(2 if expected=="journal" else 1):
                return dict(result,status="mismatch",reason="too_few_mates")
            if not receipt:
                uncertain="missing_mate_type_receipt"
            elif receipt!=expected:
                return dict(result,status="mismatch",reason="different_mate_type")
    return dict(result,reason=uncertain) if uncertain else dict(result,status="matched")


def _poses(expected, actual, receipts, errors):
    checks=[]
    remaining=set(range(len(actual)))
    ambiguous=set()
    # Reserve explicitly identified instances before consuming anonymous rows.
    ordered=sorted(expected,key=lambda a:("path" not in a,"mode" not in a))
    missing=[]
    for item in ordered:
        pose=assemble._placement(item)
        candidates=[i for i,(path,name,matrix,_) in enumerate(actual)
                    if i in remaining and name==item["file"]
                    and ("path" not in item or path==item["path"])
                    and max(abs(t-u) for t,u in zip(pose,matrix,strict=True))<1e-6]
        if not candidates:
            missing.append(item.get("path",item["file"]))
        if "mode" in item:
            if len(candidates)==1 and candidates[0] not in ambiguous:
                path,_,_,state=actual[candidates[0]]
                check=_mode_check(item,path,state,receipts)
            else:
                ambiguous.update(candidates)
                issue="ambiguous_occurrence" if candidates else "no_matching_pose_or_path"
                check=_mode_check(item,item.get("path"),None,receipts,issue)
            checks.append(check)
            if check["status"]!="matched":
                errors.append(f"{item['file']} {check['path'] or ''} {item['mode']}: {check['reason']}")
        if candidates:
            remaining.remove(candidates[0])
    if missing:
        errors.append("Missing poses: "+", ".join(missing))
    return checks


def check(spec,rows=(),*,world=None,receipts=None):
    """Legacy rows can verify quantities and poses, never an explicit constraint."""
    if world is None:
        actual=[(None,f,m,None) for f,m in rows]
    else:
        actual=[(path,r["file"],r["matrix"],r.get("state")) for path,r in world.items()
                if r["file"].lower().endswith(".z3prt")]
    rows=[(f,m) for _,f,m,_ in actual]
    counts=Counter(n for n,m in rows)
    errors=[]
    for n,q in spec["required"].items():
        if counts[n]!=q:errors.append(f"{n} expected {q}, found {counts[n]}")
    if spec.get("strict",False):
        errors+=["Unexpected "+f for f in counts if f not in spec["required"]]
    checks=_poses(spec.get("expected",[]),actual,receipts or {},errors)
    centres=[]
    for f,g,x in spec.get("connections",[]):
        def one(n):return [p for name,p in rows if name==n]
        if len(one(f))!=1 or len(one(g))!=1:
            errors.append("Ambiguous pair "+f+" / "+g);continue
        a,b=one(f)[0],one(g)[0]
        gap=math.hypot(a[3]-b[3],a[7]-b[7])
        centres.append(dict(parts=[f,g],distance_xy_mm=gap,nominal_mm=x))
        if abs(gap-x)>1e-6:errors.append("Wrong XY distance "+f+" / "+g)
    return dict(passed=not errors,errors=errors,centres=centres,counts=dict(counts),
                constraint_checks=checks,dof_verified=False)

def validate(spec):
    """Validate independent criteria without copying a pack or starting CAD."""
    require({"pack","root","required"}<=set(spec)<={"pack","root","required","strict","case","focus","expected","connections","cut_y_mm"},"Invalid audit specification")
    require(type(spec.get("strict",False)) is bool,"Use boolean strict")
    require(isinstance(spec["required"],dict) and spec["required"],"Provide independent part counts")
    for name,q in spec["required"].items():
        assemble._name(name,{".z3prt"})
        require(type(q) is int and q>0,"Use positive integer quantities")
    for k in ["case","focus"]:
        require(isinstance(spec.get(k,[]),list) and all(f in spec["required"] for f in spec.get(k,[])),"Unknown "+k+" member")
    for f,g,x in spec.get("connections",[]):
        require(f!=g and f in spec["required"] and g in spec["required"] and assemble._number(x)>0,"Invalid connection")
    if "cut_y_mm" in spec:assemble._number(spec["cut_y_mm"])
    if "expected" in spec:
        expected=spec["expected"]
        require(isinstance(expected,list) and 0<len(expected)<=1024 and all(type(a) is dict and
                {"file"}<=set(a)<={"file","xyz_mm","rpy_deg","matrix","mode","path","parent_modes"} and
                type(a.get("mode","fixed")) is str and a.get("mode","fixed") in assemble.MODES
                for a in expected),"Invalid expected pose fields")
        paths=set()
        for item in expected:
            assemble._name(item["file"],{".z3prt"})
            if "path" in item:
                path=item["path"]
                require(type(path) is str and re.fullmatch(r"-?\d+(?:/\d+/\d+)+",path)
                        and path not in paths,"Invalid or duplicate occurrence path")
                paths.add(path)
            if "parent_modes" in item:
                modes=item["parent_modes"]
                require("mode" in item and type(modes) is list
                        and all(type(m) is str and m in assemble.MODES for m in modes)
                        and ("path" not in item or len(modes)==item["path"].count("/")//2-1),
                        "Invalid parent_modes chain")
        # An expected list is a design declaration, not a constraint observation.
        pre=check(dict(spec,expected=[]),[(a["file"],assemble._placement(a)) for a in expected])
        require(pre["passed"],"Inconsistent design before assembly: "+str(pre["errors"]))
    assemble._name(spec["root"],{".z3asm"})

def prepare(src,run):
    spec=json.loads(src.read_text("utf-8-sig"))
    validate(spec)
    info=assembly.prepare(src.parent/spec["pack"],spec["root"],run)
    (run/"mesh").mkdir()
    info.update(criteria=spec,missing_inputs=sorted(set(spec["required"])-set(info["files"])))
    return info

def header(info,literal):
    return "#define MESH_OUTPUT 1\n"+assembly.header(info,literal)

def verify(info,run,rows):
    stats=assembly.verify(info,run,rows)
    t=assembly.parse(rows,PureWindowsPath(run/"pack"))[0]
    parts=[(f,m) for f,flags,m in t["world"].values() if f.lower().endswith(".z3prt")]
    criteria=info["criteria"]
    result=check(criteria,world=observed_world(t,info["root"]),receipts=mate_receipts(t,rows))
    result.update(stats=stats,root=info["root"],missing_inputs=info["missing_inputs"])
    if parts:
        import views
        result["views"]=views.render(run,parts,criteria)
    print("Audit:", "PASS" if result["passed"] else "REVIEW",result["errors"])
    return result
