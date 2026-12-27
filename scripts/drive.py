"""Prescribed angular motion of a free external spur or helical pair, not a dynamics solver."""
import csv
import json
import math
from pathlib import Path, PureWindowsPath

import assembly
from assembly import require
from assemble import _name, _number, _placement

ROLES = ("driver", "driven")
TOL = 1e-7


def plan(spec):
    keys = {"pack", "root", "driver", "driven", "rpm", "turns", "steps"}
    require(isinstance(spec, dict) and keys <= set(spec) <= keys | {"center_mm","check_interference","initial_matrices"},
            "Expected pack, root, driver, driven, rpm, turns, steps; optional center_mm, check_interference, initial_matrices")
    require(isinstance(spec["pack"], str) and spec["pack"].strip(), "Specify a native pack directory")
    p = {"root": _name(spec["root"], {".z3asm"})}
    for role in ROLES:
        g = spec[role]
        require(isinstance(g, dict) and set(g) == {"file", "teeth"}, f"Specify file and teeth for {role}")
        require(type(g["teeth"]) is int and 2 <= g["teeth"] <= 100000, "Expected an integer tooth count")
        p[role] = dict(file=_name(g["file"], {".z3prt"}), teeth=g["teeth"])
    require(p["driver"]["file"].casefold() != p["driven"]["file"].casefold(), "Use distinct part files")
    if "initial_matrices" in spec:
        targets=spec["initial_matrices"]
        require(type(targets) is dict and set(targets)==set(ROLES), "Need driver and driven matrices")
        p["initial_matrices"]={k:_placement({"matrix":targets[k]}) for k in ROLES}
    if "center_mm" in spec:
        p["center_mm"] = _number(spec["center_mm"])
        require(p["center_mm"] > 0, "Specify a positive center distance")
    check = spec.get("check_interference", False)
    require(type(check) is bool, "check_interference must be boolean")
    rpm, turns = map(_number, (spec["rpm"], spec["turns"]))
    steps = spec["steps"]
    require(type(steps) is int and 1 <= steps <= 10000, "Use 1..10000 intervals")
    require(0 < abs(rpm) and 0 < turns, "rpm is signed and nonzero; turns is positive")
    factor = -p["driver"]["teeth"] / p["driven"]["teeth"]
    degrees = math.copysign(turns * 360, rpm)
    increments = [abs(degrees/steps), abs(factor*degrees/steps)]
    require(min(increments) >= 1e-5 and max(increments) < 180-1e-6,
            "Change steps to keep both angle increments measurable and strictly below 180 degrees")
    duration = 60 * turns / abs(rpm)
    require(math.isfinite(duration) and math.isfinite(rpm*factor) and duration/steps > 0,
            "Invalid motion time or speed")
    probe_step = math.copysign(90/p["driver"]["teeth"], rpm)
    return dict(p, rpm=rpm, turns=turns, steps=steps, check_interference=check, duration_s=duration,
                driver_deg=degrees, driven_deg=degrees*factor, driven_per_driver=factor,
                driven_rpm=rpm*factor, probe_driver_deg=[i*probe_step for i in range(5)] if check else [])


def prepare(src, run):
    spec = json.loads(src.read_text("utf-8-sig"))
    p = plan(spec)
    return copy_pair(spec,p,src.parent,run)


def copy_pair(spec,p,parent,run):
    folder = (parent/spec["pack"]).resolve(strict=True)
    expected = {p["root"], *(p[k]["file"] for k in ROLES)}
    require(folder.is_dir() and {f.name for f in folder.iterdir() if f.suffix.lower() in assembly.NATIVE}
            == expected, "Use one assembly and its two direct part files in an isolated pack")
    require(all((folder/f).stat().st_size > 0 for f in expected), "Empty native file")
    p.update(assembly.prepare(folder, p["root"], run))
    return p


def header(info, literal):
    probe = info["probe_driver_deg"]
    files = [info["root"], *(info[k]["file"] for k in ROLES)]
    return assembly.header(dict(root=info["root"], files=files), literal) + f"""
static const char *driveRoot={literal(info["root"])};
static const char *gears[]={{{literal(info["driver"]["file"])},{literal(info["driven"]["file"])}}};
static constexpr int driveSteps={info["steps"]},probeCount={len(probe)};
static constexpr double turnAngle={math.radians(info["driver_deg"]):.17g},
    drivenFactor={info["driven_per_driver"]:.17g},probeStep={math.radians(probe[1] if probe else 0):.17g};
"""


def _matrix(values):
    m = tuple(map(float, values))
    require(len(m)==12 and all(map(math.isfinite,m)), "Invalid 3x4 readback")
    return m


def _delta(a, b):
    return max(abs(x-y) for x,y in zip(a,b,strict=True))


def _yaw(m):
    return math.degrees(math.atan2(m[4], m[0]))


def _rz(m, delta):
    a = math.radians(_yaw(m)+delta)
    c, s = math.cos(a), math.sin(a)
    return (c,-s,0,m[3], s,c,0,m[7], 0,0,1,m[11])


def _trace(p, initial, rows):
    """Check all readbacks and unwrap observed yaw increments, including across +/-180 degrees."""
    n = p["steps"]
    dt = p["duration_s"]/n
    ctr = math.hypot(initial[0][3]-initial[1][3], initial[0][7]-initial[1][7])
    require(ctr > 1e-6 and abs(ctr-p.get("center_mm",ctr)) <= TOL, "Unexpected center distance")
    require(all(_delta(m,_rz(m,0)) <= TOL for m in initial), "Expected parallel +Z gears")
    measured = [0.,0.]
    prev = initial
    records = []
    peak = shift = speed_error = phase_error = 0.
    schedule = [("trace",i,p["driver_deg"]*i/n) for i in range(n+1)]
    schedule += [("sample",i,d) for i,d in enumerate(p["probe_driver_deg"])]
    schedule.append(("reset",0,0.))
    it = iter(row for row in rows if row[0] in {"trace","sample","reset"})
    factor = p["driven_per_driver"]
    for tag,i,a in schedule:
        current = []
        for j,d in enumerate((a,a*factor)):
            row = next(it, None)
            require(row and row[:3] == [tag,str(i),str(j)], f"Missing or unordered pose {tag} {i} {j}")
            m = _matrix(row[3:])
            delta = _delta(m,_rz(initial[j],d))
            require(delta <= TOL, f"Wrong readback in {tag} {i}, {ROLES[j]}: {delta}")
            peak = max(peak,delta)
            shift = max(shift,math.dist(initial[j][3::4],m[3::4]))
            current.append(m)
        if tag != "trace":
            continue
        speeds = ["",""]
        if i:
            for j,target in enumerate((p["rpm"],p["driven_rpm"])):
                step = math.remainder(_yaw(current[j])-_yaw(prev[j]),360)
                measured[j] += step
                speeds[j] = step/(dt*6)
                require(math.isclose(speeds[j],target,rel_tol=1e-6) and speeds[j]*target>0,
                        "Unexpected direction or step speed")
                speed_error = max(speed_error, abs(speeds[j]-target))
        prev = current
        residual = measured[1]-factor*measured[0]
        phase_error = max(phase_error,abs(residual))
        records.append([i,i*dt,a,a*factor,*measured,*speeds,residual])
    require(next(it,None) is None, "Extra pose readback")
    restore = max(_delta(x,y) for x,y in zip(current,initial))
    require(restore <= TOL and shift <= TOL and phase_error <= 1e-5, "Axis, phase or reset drift")
    ratio = measured[1]/measured[0]
    require(math.isclose(ratio,factor,rel_tol=1e-6), "Unexpected unwrapped ratio")
    return dict(frames=n+1, center_mm=ctr, measured_deg=dict(zip(ROLES,measured)),
                measured_rpm={k:d/(6*p["duration_s"]) for k,d in zip(ROLES,measured)},
                measured_driven_per_driver=ratio, max_step_error_rpm=speed_error,
                max_phase_error_deg=phase_error, max_matrix_delta=peak, max_translation_mm=shift,
                restore_max_delta=restore), records


def _interference(p,rows):
    checks = [row for row in rows if row[0]=="interference"]
    require(len(checks)==len(p["probe_driver_deg"]), "Wrong collision sample count")
    samples = []
    for i,(_,idx,flag,volume) in enumerate(checks):
        mm3 = float(volume)
        require(idx==str(i) and flag in {"0","1"} and math.isfinite(mm3) and mm3>=0, "Invalid collision receipt")
        samples.append(dict(driver_deg=p["probe_driver_deg"][i],flag=int(flag),volume_mm3=mm3))
    require(all(not item["flag"] and item["volume_mm3"] <= 1e-6 for item in samples),
            f"Interference indicated in sampled poses: {samples}")
    return samples


def verify(info,run,rows):
    pack = run/"pack"
    table,stats,opened = assembly.parse(rows,PureWindowsPath(pack))
    require(opened==set(info["files"]) and stats["local"]==stats["world"]==2 and
            stats["part_types_in_root"]==2 and stats["body"]==2, "Invalid two-part assembly after reset")
    for name,h in info["files"].items():
        require(assembly.digest(pack/name)==h==assembly.digest(Path(info["source"])/name),
                "Modified source or copy: "+name)
    initial = [None,None]
    reopen = design_delta = 0.
    for row in rows:
        if row[0]!="initial":
            continue
        _,role,file,uid,state = row[:5]
        require(role in {"0","1"} and state=="1", "Requires two unconstrained parts")
        j = int(role)
        k = info["root"],uid
        require(initial[j] is None and file==info[ROLES[j]]["file"] and k in table["local"],
                "Ambiguous initial component")
        name,flags,m = table["local"][k]
        actual = [v[2] for v in table["world"].values() if v[0]==name]
        require(name==file and flags[1]==state and int(table["mates"][k][1])==0 and len(actual)==1,
                "Component or constraint changed")
        initial[j] = _matrix(row[5:])
        if "initial_matrices" in info:
            design_delta=max(design_delta,*(_delta(info["initial_matrices"][ROLES[j]],v)
                                            for v in (initial[j],m,actual[0])))
            require(design_delta <= TOL, "Design pose changed: "+ROLES[j])
        reopen = max(reopen,_delta(m,initial[j]),_delta(actual[0],initial[j]))
    require(all(initial) and reopen<=TOL, "Initial or reopened pose mismatch")
    stats,records = _trace(info,initial,rows)
    if "initial_matrices" in info:stats["max_design_delta"]=design_delta
    stats.update(root=info["root"], reopen_max_delta=reopen, interference=_interference(info,rows),
                 check_interference=info["check_interference"], source_and_copy_unchanged=True,
                 method="ZW3D prescribed angular poses and SDK readback", csv="drive.csv")
    with (run/"drive.csv").open("x",encoding="utf-8-sig",newline="") as f:
        w = csv.writer(f)
        w.writerow(["frame","time_s","driver_set_deg","driven_set_deg","driver_read_deg",
                    "driven_read_deg","driver_interval_rpm","driven_interval_rpm","phase_error_deg"])
        w.writerows(records)
    return stats
