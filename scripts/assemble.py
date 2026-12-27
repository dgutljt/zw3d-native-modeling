"""Assemble standalone Z3PRT inputs as a bottom-up external-file assembly tree."""
from collections import Counter
import json
import math
from pathlib import Path, PureWindowsPath
import shutil

import assembly
from assembly import digest, require

MODES = {"free": 1, "fixed": 4, "lock": 3, "journal": 2}
TOL = 1e-7


def _name(value, suffixes):
    require(isinstance(value, str) and value and value.isprintable(), "Invalid filename")
    p = PureWindowsPath(value)
    require(p.name == value and not p.is_reserved() and not set('<>:"/\\|?*') & set(value)
            and p.stem.strip(" .") == p.stem and p.suffix.lower() in suffixes,
            "Expected a plain native filename: " + value)
    return value


def _number(x):
    require(type(x) in (int, float) and math.isfinite(x), "Expected a finite numeric value")
    return float(x)


def _vector(x, count):
    require(isinstance(x, list) and len(x) == count, f"Expected {count} coordinates")
    return [_number(v) for v in x]


def _placement(c):
    if "matrix" in c:
        require("xyz_mm" not in c and "rpy_deg" not in c, "Use one placement convention")
        m = _vector(c["matrix"], 12)
        a,b,d = m[:3], m[4:7], m[8:11]
        require(all(abs(sum(t*t for t in v)-1) <= 1e-9 for v in (a,b,d)) and
                all(abs(sum(t*u for t,u in zip(v,w))) <= 1e-9 for v,w in ((a,b),(a,d),(b,d))) and
                all(abs(a[i-2]*b[i-1]-a[i-1]*b[i-2]-d[i]) <= 1e-9 for i in range(3)),
                "Rotation must be right-handed and orthonormal")
        return m
    x,y,z = _vector(c.get("xyz_mm", [0,0,0]), 3)
    u,v,w = map(math.radians, _vector(c.get("rpy_deg", [0,0,0]), 3))
    a,b,d = math.cos(u), math.cos(v), math.cos(w)
    e,f,g = math.sin(u), math.sin(v), math.sin(w)
    return [d*b, d*f*e-g*a, d*f*a+g*e, x,
            g*b, g*f*e+d*a, g*f*a-d*e, y,
            -f, b*e, b*a, z]


def _compose(parent, child):
    return [sum(parent[i+k]*child[k*4+j] for k in range(3)) + (parent[i+3] if j==3 else 0)
            for i in (0,4,8) for j in range(4)]


def _mate(c, children):
    require(set(c) <= {"file","xyz_mm","rpy_deg","matrix","mode","mate"}, "Unknown component field")
    mode = c.get("mode", "fixed")
    require(mode in MODES, "Unknown constraint mode")
    if mode in {"lock", "journal"}:
        require(children and children[0]["mode"] == "fixed", "These mates need a fixed first component")
    row = dict(file=_name(c["file"], assembly.NATIVE), mode=mode, matrix=_placement(c))
    mate = c.get("mate", {})
    if mode != "journal":
        require("mate" not in c, "mate is only used for journal")
        return row
    require(set(mate)=={"moving","base","gap_mm","axis_same","plane_same"},
            "journal needs moving, base, gap_mm, axis_same, plane_same")
    require(all(Path(x).suffix.lower()==".z3prt" for x in (row["file"],children[0]["file"])),
            "journal requires two direct part instances")
    require(type(mate["axis_same"]) is bool and type(mate["plane_same"]) is bool,
            "Orientations must be booleans")
    gap = _number(mate["gap_mm"])
    require(gap >= 0, "Expected a nonnegative plane separation")
    row["mate"] = dict(gap_mm=gap, axis_same=mate["axis_same"], plane_same=mate["plane_same"])
    for k in ("moving","base"):
        s = _vector(mate[k], 4)
        require(s[0] > 0 and s[2] > s[1], "Face selector requires [diameter,zMin,zMax,planeZ]")
        row["mate"][k] = s
    return row


def plan(data):
    require(set(data) <= {"root","parts_dir","assemblies"}, "Unknown assembly plan option")
    root = _name(data["root"], {".z3asm"})
    graph = {}
    for a in data["assemblies"]:
        require(set(a)=={"file","components"} and isinstance(a["components"],list) and a["components"],
                "Each assembly needs file and a nonempty components list")
        name = _name(a["file"], {".z3asm"})
        require(name not in graph, "Repeated assembly "+name)
        children = graph[name] = []
        for c in a["components"]:
            children.append(_mate(c, children))
    visiting, ordered, parts, counts, levels = set(), {}, set(), {}, {}
    def visit(name):
        if name in ordered:
            return
        require(name in graph, "Missing assembly definition "+name)
        require(name not in visiting, "Cyclic assembly "+name)
        visiting.add(name)
        n, depth = 0, 0
        for comp in graph[name]:
            f = comp["file"]
            n += 1
            if f.lower().endswith(".z3asm"):
                visit(f)
                n += counts[f]
                depth = max(depth, levels[f])
            else:
                parts.add(f)
        visiting.remove(name)
        counts[name], levels[name] = n, depth+1
        require(depth+1 <= 199 and n <= 2147483647, "Assembly exceeds SDK path or count capacity")
        ordered[name] = graph[name]
    visit(root)
    require(len(ordered)==len(graph), "Found assembly not reachable from root")
    all_names = list(parts)+list(graph)
    require(len({name.casefold() for name in all_names}) == len(all_names), "Filename collision")
    return dict(root=root, order=list(ordered), assemblies=ordered, parts=sorted(parts),
                expected_nodes=counts[root])


def prepare(src, run):
    spec = json.loads(src.read_text("utf-8-sig"))
    result = plan(spec)
    source = (src.parent/spec.get("parts_dir",".")).resolve(strict=True)
    require(source.is_dir() and run.resolve()!=source and not run.exists(), "Use fresh output")
    hashes = {}
    for name in result["parts"]:
        p = source/name
        require(p.is_file() and not p.is_symlink() and p.resolve()==p and p.stat().st_size>0,
                "Missing, linked or empty part: "+str(p))
        hashes[name] = digest(p)
    run.mkdir(parents=True)
    pack = run/"pack"
    pack.mkdir()
    (run/"trial").mkdir()
    for name,h in hashes.items():
        dest = pack/name
        shutil.copyfile(source/name,dest)
        require(digest(dest)==h, "Copy mismatch: "+name)
    result.update(source=str(source), files=hashes)
    return result


def _array(numbers):
    return "{"+",".join(format(v, ".17g") for v in numbers)+"}"


def header(info, literal):
    lines = ["#pragma once", 'struct Input{const char* name; int type;};',
             "static const Input inputs[]={"]
    for name in info["order"][::-1]+info["parts"]:
        require(len(name.encode("utf8"))<=120, "Shorten component filename: "+name)
        role = 2 if name==info["root"] else int(name in info["assemblies"])
        lines.append("{%s,%d}," % (literal(name),role))
    lines += ["};", 'static const char* unsetMaterial='+literal("待定")+';']
    table = []
    for i, name in enumerate(info["order"]):
        children = info["assemblies"][name]
        lines.append("static Placement items%d[]={" % i)
        for c in children:
            joint = c.get("mate", {})
            lines.append("{%s,%s,%d,%s,%s,%.17g,%d,%d}," %
                (literal(c["file"]),_array(c["matrix"]),MODES[c["mode"]],
                 _array(joint.get("moving",[])),_array(joint.get("base",[])),
                 joint.get("gap_mm",0),joint.get("axis_same",0),joint.get("plane_same",0)))
        lines.append("};")
        table.append("{%s,items%d,%d}," % (literal(name),i,len(children)))
    return "\n".join(lines+["static const SetSpec plans[]={"]+table+["};"])


def verify(info, run, rows, *, require_step=True):
    pack = run/"pack"
    table, stats, opened = assembly.parse(rows, PureWindowsPath(pack))
    require(opened==set(info["order"]+info["parts"]), "Missing or extra reopened files")
    for name,h in info["files"].items():
        require(digest(pack/name)==digest(Path(info["source"])/name)==h, "Changed input part: "+name)
    for name in info["order"]:
        p = pack/name
        for f in ((p,p.with_suffix(".stp")) if require_step else (p,)):
            require(f.is_file() and f.stat().st_size>0,"Missing assembly output: "+str(f))
    ids = {}
    for row in rows:
        if row[0]=="placed":
            key = row[1],int(row[2])
            require(key not in ids,"Duplicate insertion receipt")
            ids[key]=row[3]
    require(len(ids)==len(table["local"])==sum(map(len,info["assemblies"].values())),
            "Component count changed")
    modes, quantities = Counter(), Counter()
    peak_local = peak_world = 0.0
    for name in info["order"]:
        for n,c in enumerate(info["assemblies"][name]):
            key = name,ids[name,n]
            f,status,t = table["local"][key]
            require((f,int(status[1]))==(c["file"],MODES[c["mode"]]), "Constraint or name mismatch "+str(key))
            expected = {"free":0,"fixed":0,"lock":1,"journal":2}[c["mode"]]
            count = int(table["mates"][key][1])
            require(count >= expected and (c["mode"] != "free" or count == 0),
                    "Wrong mates for "+str(key))
            modes[c["mode"]]+=1
            peak_local=max(peak_local,max(abs(x-y) for x,y in zip(c["matrix"],t,strict=True)))
    require(stats["world"]==info["expected_nodes"], "Reopened recursive count mismatch")
    seen = set()
    for (path,), (name,_,t) in table["world"].items():
        chain = tuple(path.split("/")[2::2])
        require(chain and chain not in seen, "Ambiguous hierarchy: "+path)
        seen.add(chain)
        parent, frame = info["root"], _placement({})
        for uid in chain:
            children=info["assemblies"][parent]
            matches=[c for i,c in enumerate(children) if ids[parent,i]==uid]
            require(len(matches)==1, "Unmatched parent and component number: "+path)
            parent=matches[0]["file"]
            frame=_compose(frame,matches[0]["matrix"])
        require(parent==name,"World path points to wrong source: "+path)
        if name in info["files"]:
            quantities[name]+=1
        peak_world=max(peak_world,max(abs(x-y) for x,y in zip(frame,t,strict=True)))
    require(max(peak_local,peak_world)<=TOL, f"Changed placement, local {peak_local}, world {peak_world}")
    return dict(stats,root=info["root"],part_quantities=dict(quantities),constraint_modes=dict(modes),
                max_local_delta=peak_local,max_world_delta=peak_world)
