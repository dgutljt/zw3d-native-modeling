"""Create a checked native pair from two specifications on a common reference frame."""
from pathlib import Path
import json
import math
import shutil

import assemble
import assembly
import bevel
import drive
import gear
from assembly import require

ROLES = ("driver", "driven")


def _inv(angle):
    return math.tan(angle) - angle


def _working_angle(at, total_shift, zsum):
    target = _inv(at) + 2 * math.tan(math.pi / 9) * total_shift / zsum
    require(target > 0, "No working pressure angle for the specified total shift")
    lo, hi = 0., math.pi / 2
    for _ in range(64):
        mid = (lo + hi) / 2
        if _inv(mid) < target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def cylindrical(a, b, extra, center=None):
    require(a["helix_deg"] == -b["helix_deg"], "Use opposite helix angles or two spur gears")
    mn = a["module_mm"]
    beta = math.radians(a["helix_deg"])
    at = math.radians(a["transverse_pressure_deg"])
    zero = _working_angle(at, a["profile_shift"] + b["profile_shift"], a["teeth"] + b["teeth"])
    bases = [g["base_mm"] / 2 for g in (a,b)]
    a0 = sum(bases) / math.cos(zero)
    if center is not None:
        require(center >= a0 - 1e-9, "Specified center distance implies negative theoretical backlash")
        extra = max(0., center-a0)
    distance = a0 + extra
    aw = math.acos(sum(bases) / distance)
    backlash = max(0., 2 * distance * (_inv(aw) - _inv(zero)))
    # Limits along the line of action. Neither wheel may reach the other's fillet.
    approach = [math.sqrt((g["tip_mm"]/2)**2 - rb**2) for g,rb in zip((a,b),bases)]
    joins = [math.sqrt(max(0., (g["join_mm"]/2)**2 - rb**2)) for g,rb in zip((a,b),bases)]
    usable = distance * math.sin(aw)
    margin = [usable - approach[1-i] - joins[i] for i in range(2)]
    clearances = [distance - (g["tip_mm"] + other["root_mm"]) / 2
                  for g,other in ((a,b),(b,a))]
    require(min(clearances) > 0, "Negative or zero radial tip clearance")
    require(min(margin) >= -1e-8, "Contact may extend into the transition fillet")
    require(all(lo <= base * math.tan(aw) < hi for lo,base,hi in zip(joins,bases,approach)),
            "Working circle outside involute range")
    transverse = (sum(approach) - usable) / (math.pi * mn * math.cos(at) / math.cos(beta))
    overlap = min(a["width_mm"],b["width_mm"]) * abs(math.sin(beta)) / (math.pi * mn)
    require(transverse > 0 and transverse + overlap > 1, "Insufficient geometric contact ratio")
    return dict(zero_backlash_center_mm=a0, center_mm=distance, extra_center_mm=extra,
                working_pressure_deg=math.degrees(aw), theoretical_backlash_transverse_mm=backlash,
                radial_tip_clearances_mm=clearances, line_of_action_margins_mm=margin,
                transverse_contact_ratio=transverse, overlap_ratio=overlap,
                total_contact_ratio=transverse + overlap)


def plan(spec):
    required = {"kind","root","driver","driven"}
    require(isinstance(spec,dict) and required <= set(spec), "Specify kind, root, driver and driven")
    root = assemble._name(spec["root"],{".z3asm"})
    kind = spec["kind"]
    cylindrical_pair = kind == "cylindrical"
    require(cylindrical_pair or kind == "bevel", "Unknown kind")
    allow = {"extra_center_mm", "center_mm", "motion"} if cylindrical_pair else set()
    require(set(spec) <= required | allow, "Unsupported field for this gear pair")
    module = gear if cylindrical_pair else bevel
    a,b = [module.plan(spec[k]) for k in ROLES]
    require(a["module_mm"] == b["module_mm"], "Unequal modules")
    files = [g["name"]+".Z3PRT" for g in (a,b)]
    require(len({x.casefold() for x in files+[Path(root).with_suffix(".Z3PRT").name]}) == 3,
            "Distinct stems required for both gears and assembly")
    mode = "free" if "motion" in spec else "fixed"
    components = [dict(file=f,mode=mode) for f in files]
    motion = None
    if cylindrical_pair:
        extra = assemble._number(spec.get("extra_center_mm",0.))
        require(extra >= 0, "Negative extra center distance creates negative backlash")
        require(not {"center_mm","extra_center_mm"} <= set(spec),
                "Use either center_mm or extra_center_mm")
        center=assemble._number(spec["center_mm"]) if "center_mm" in spec else None
        check = cylindrical(a,b,extra,center)
        # Local +X is the tooth center at half face width; face the opposing gap.
        components[1].update(xyz_mm=[check["center_mm"],0,(a["width_mm"]-b["width_mm"])/2],
                             rpy_deg=[0,0,180-180/b["teeth"]])
        if mode == "free":
            m = spec["motion"]
            require(isinstance(m,dict) and set(m) <= {"rpm","turns","steps","check_interference"},
                    "Only motion options are allowed here")
            motion = dict(m,pack="pack",root=root,center_mm=check["center_mm"])
            for role,g,filename in zip(ROLES,(a,b),files):
                motion[role]=dict(file=filename,teeth=g["teeth"])
            motion["initial_matrices"]={r:assemble._placement(c) for r,c in zip(ROLES,components)}
            drive.plan(motion)
    else:
        require(a["mate_teeth"]==b["teeth"] and b["mate_teeth"]==a["teeth"],
                "Bevel mate tooth counts do not match")
        require(math.isclose(a["pitch_angle_deg"]+b["pitch_angle_deg"],90,abs_tol=1e-9)
                and math.isclose(a["outer_cone_mm"],b["outer_cone_mm"],abs_tol=1e-8),
                "Inconsistent pitch cones")
        check = dict(shaft_angle_deg=90,common_apex_mm=[0,0,0],outer_cone_mm=a["outer_cone_mm"],
                     pitch_angles_deg=[g["pitch_angle_deg"] for g in (a,b)],
                     common_width_mm=min(g["width_mm"] for g in (a,b)))
        components[0]["rpy_deg"]=[0,0,180/a["teeth"]]
        components[1]["matrix"]=[0,0,1,0, 0,-1,0,0, 1,0,0,0]
    assembly_plan=assemble.plan(dict(root=root,assemblies=[dict(file=root,components=components)]))
    return dict(kind=kind,gears=[a,b],geometry=check,ratio_magnitude=b["teeth"]/a["teeth"],
                assembly=assembly_plan,drive=motion)


def write(path,data):
    with path.open("x",encoding="utf-8") as f:
        json.dump(data,f,ensure_ascii=False,indent=2,allow_nan=False)


def prepare(src,run):
    spec=json.loads(src.read_text(encoding="utf-8-sig"))
    p=plan(spec)
    run.mkdir(parents=True,exist_ok=False)
    write(run/"input.json",spec)
    if p["drive"]:
        write(run/"drive.json",p["drive"])
    return p

def _sample(rows):
    checks=[r for r in rows if r[0]=="pair_check"]
    require(len(checks)==1 and checks[0][1]=="0" and 0 <= float(checks[0][2]) <= 1e-6,
            "Reopened pair interference or invalid measurement: "+repr(checks))
    return {"pose":"initial","flag":0,"volume_mm3":float(checks[0][2])}


def pipeline(info,run,sdk,compile_only):
    import native
    is_cyl = info["kind"]=="cylindrical"
    module,cmd=(gear,"gear") if is_cyl else (bevel,"bevel")
    pack=run/"pack"
    pack.mkdir()
    receipts=[]
    for role,g in zip(ROLES,info["gears"]):
        job=run/role
        (job/"pack").mkdir(parents=True)
        (job/"trial").mkdir()
        write(job/"plan.json",g)
        rows=sdk(job,cmd,module.header(g,native.literal),compile_only)
        if compile_only:
            continue
        receipt=module.verify(g,job,rows)
        receipts.append(receipt)
        for ext in (".Z3PRT",".stp"):
            original=job/"pack"/(g["name"]+ext)
            destination=pack/original.name
            shutil.copyfile(original,destination)
            require(assembly.digest(destination)==assembly.digest(original),"Unexpected copy mismatch")
        write(job/"verified.json",receipt)
    asm=dict(info["assembly"])
    rows=sdk(run,"assemble","#define CHECK_PAIR 1\n"+assemble.header(asm,native.literal),compile_only)
    if not compile_only:
        # Verify each component against its independent pre-assembly build.
        originals=run/"reference"
        originals.mkdir()
        for role,g in zip(ROLES,info["gears"]):
            filename=g["name"]+".Z3PRT"
            shutil.copyfile(run/role/"pack"/filename,originals/filename)
        asm.update(source=str(originals),files={k:assembly.digest(originals/k) for k in asm["parts"]})
        result=dict(kind=info["kind"],root=asm["root"],geometry=info["geometry"],
                    ratio_magnitude=info["ratio_magnitude"],parts=receipts,
                    assembly=assemble.verify(asm,run,rows),initial_interference=_sample(rows))
    if info["drive"]:
        job=run/"motion"
        if compile_only:
            job.mkdir()
            data=drive.plan(info["drive"])
        else:
            data=drive.prepare(run/"drive.json",job)
        write(job/"plan.json",data)
        rows=sdk(job,"drive",drive.header(data,native.literal),compile_only)
        if not compile_only:
            test=drive.verify(data,job,rows)
            write(job/"verified.json",test)
            shutil.copyfile(job/"drive.csv",run/"drive.csv")
            result["drive"]=test
    if not compile_only:
        return result
