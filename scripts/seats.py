"""Match completed housing and bearing runs by their measured interfaces."""
import argparse
from pathlib import Path
import json
import math
import shutil
import assemble
import assembly
import bearing
from assembly import require


def load(folder):
    data=json.loads((folder/"verified.json").read_text("utf-8-sig"))
    files=[n for n in data["files_sha256"] if n.lower().endswith(".z3prt")]
    require(len(files)==1,"Expected one checked native part")
    name=assemble._name(files[0],{".z3prt"})
    file=folder/"pack"/name
    require(file.resolve()==file and file.is_file() and assembly.digest(file)==data["files_sha256"][name],
            "Changed, linked or missing native file")
    return name,data


def layout(root,house,selected):
    name,h=house
    require(h["shaft_count"]==len(selected),"Pass one bearing per shaft in housing order")
    components=[dict(file=name)]
    for side in ("front","rear"):
        for i,(file,b) in enumerate(selected,1):
            d,D,B=b["envelope_mm"]
            require([d,D,B]==bearing.catalogue()[b["model"]],"Envelope differs from catalogue")
            values=b["nominal"]["variables_mm"]
            require(all(math.isclose(values[k],v,abs_tol=1e-6) for k,v in zip(("sBore","sOD","sWidth"),(d,D,B))),
                    "Bearing dimensions differ from readback")
            seat=h["nominal"]["openings"][f"Seat{i}_{side}"]
            x,y,z,u,v,w=map(float,seat["bounds_mm"])
            require(all(map(math.isfinite,(x,y,z,u,v,w))) and
                    max(abs(q-D) for q in (u-x,v-y,seat["diameter_mm"]))<=1e-5 and w-z>=B-1e-6,
                    f"Seat {i} {side} needs a matching OD and sufficient axial length")
            components.append(dict(file=file,xyz_mm=[(x+u)/2,(y+v)/2,z if side=="front" else w-B]))
    plan=dict(parts_dir="parts",root=root,assemblies=[dict(file=root,components=components)])
    assemble.plan(plan)
    return plan


def prepare(housing,dirs,out,root):
    sources=[Path(x).resolve(strict=True) for x in [housing,*dirs]]
    out=out.absolute()
    require(out.resolve()==out and not out.exists() and all(not out.is_relative_to(x) for x in sources),
            "Select a fresh output outside completed runs")
    parts=[load(x) for x in sources]
    plan=layout(root,parts[0],parts[1:])
    unique={}
    for (n,receipt),folder in zip(parts,sources):
        file=folder/"pack"/n
        require(n not in unique or unique[n][0]==file,"Duplicate file stems from separate folders")
        unique[n]=(file,receipt["files_sha256"][n])
    (out/"parts").mkdir(parents=True)
    for n,(file,expected) in unique.items():
        dest=out/"parts"/n
        shutil.copyfile(file,dest)
        require(assembly.digest(file)==assembly.digest(dest)==expected,"Copy mismatch")
    (out/"fit.json").write_text(json.dumps(plan,indent=2,ensure_ascii=False),encoding="utf-8")
    return plan


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("housing",type=Path)
    parser.add_argument("bearings",type=Path,nargs="+")
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--root",default="BX3_轴承座试装.Z3ASM")
    a=parser.parse_args()
    prepare(a.housing,a.bearings,a.out,a.root)
    print(a.out/"fit.json")
