"""Render a drive sequence from direct ZW3D transform readbacks."""
import csv
import json
from pathlib import Path

import drive
import studio
from assembly import require


def plan(data):
    spec=dict(data)
    video=studio.settings(spec.pop("video",{}),True)
    p=drive.plan(spec)
    requested=p["steps"]
    limit=2*p["turns"]*p["driver"]["teeth"]
    if requested<=limit:
        # Keep every specified sample, adding intermediate readbacks to avoid strobing.
        spec["steps"]=requested*(int(limit/requested)+1)
        require(spec["steps"]<=10000, "Too many tooth passages for one clip. Split the motion.")
        p=drive.plan(spec)
    return dict(p,video=video,requested_steps=requested)


def prepare(src,run):
    spec=json.loads(src.read_text("utf-8-sig"))
    p=plan(spec)
    if p["steps"]!=p["requested_steps"]:
        print("Added intermediate samples to resolve tooth motion:",p["requested_steps"],"->",p["steps"])
    p=drive.copy_pair(spec,p,src.parent,run)
    (run/"mesh").mkdir()
    return p


def header(info,literal):
    return "#define MESH_OUTPUT 1\n"+drive.header(info,literal)


def verify(info,run,rows):
    result=drive.verify(info,run,rows)
    frames=[r for r in rows if r[0]=="trace"]
    n=result["frames"]
    require(len(frames)==2*n, "Incomplete frames")
    matrices=[[list(map(float,r[3:])) for r in frames[i*2:i*2+2]] for i in range(n)]
    files=[info[k]["file"] for k in drive.ROLES]
    with (run/"drive.csv").open(encoding="utf-8-sig",newline="") as f:
        trace=list(csv.DictReader(f))
    brief=dict(files=files,poses=matrices,trace=trace,video=info["video"],
               teeth=[info[k]["teeth"] for k in drive.ROLES],rpm=result["measured_rpm"],
               center_mm=result["center_mm"],kind="movie")
    result["requested_steps"]=info["requested_steps"]
    result["video"]=studio.film(run,brief)
    return result
