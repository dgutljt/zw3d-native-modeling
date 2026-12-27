"""Rename flat ZW3D native model packs using the SDK, never rename raw CAD files."""
from pathlib import Path, PureWindowsPath
import csv
import json
import re
import shutil
import assembly
from assembly import require, digest


def prepare(src,run):
    def unique(pairs):
        require(len(dict(pairs))==len(pairs),"Duplicate JSON key")
        return dict(pairs)
    spec=json.loads(src.read_text("utf-8-sig"),object_pairs_hook=unique)
    require(set(spec)<={"source","root","mapping","require_chinese"} and "source" in spec,
            "Use source, root (assemblies), mapping, require_chinese")
    source=(src.parent/spec["source"]).resolve(strict=True)
    require(not run.resolve().is_relative_to(source),"Output must be outside the input folder")
    ren=spec.get("mapping")
    if isinstance(ren,str):
        ren={v:k for k,v in assembly.load_map(src.parent/ren).items()}
    require(isinstance(ren,dict) and ren,"Specify a JSON old-to-new map or a CSV path")
    strict=spec.get("require_chinese",True)
    require(isinstance(strict,bool),"require_chinese must be true or false")
    all_files={p.name for p in source.iterdir() if p.suffix.lower() in assembly.NATIVE}
    require(set(ren)<=all_files,"Unknown input(s): "+str(set(ren)-all_files))
    ren={old:ren.get(old,old) for old in sorted(all_files)}
    targets=set()
    for old,new in ren.items():
        require(isinstance(new,str) and len(new)<120 and new.isprintable() and
                re.fullmatch(r"[\w.-][\w .()（）×+-]*\.[Zz]3(?:PRT|ASM|prt|asm)",new)
                and not new.startswith((".","-")) and not PureWindowsPath(new).is_reserved()
                and PureWindowsPath(new).stem.strip(" .")==PureWindowsPath(new).stem,
                f"Invalid target: {new!r}")
        require(Path(old).suffix.lower()==Path(new).suffix.lower(),"Do not change native extension")
        # File stem is also the new ZW3D root. Keep it compact in the Windows code page.
        if old!=new:
            require(new.casefold() not in {s.casefold() for s in all_files},"Target exists or cycle: "+new)
            raw=Path(new).stem.encode("mbcs" if __import__("sys").platform=="win32" else "gbk")
            require(len(raw)<=63,"Shorten the new root name: "+new)
        if strict:require(re.search("[一-鿿]",new),"Missing Chinese name: "+new)
        require(new.casefold() not in targets,"Duplicate target name: "+new)
        targets.add(new.casefold())
    require(any(k!=v for k,v in ren.items()),"Nothing to rename")
    data=assembly.prepare(source,spec.get("root"),run/"before")
    (run/"stage"/"pack").mkdir(parents=True)
    with (run/"mapping.csv").open("x",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f);w.writerow(["old","new"]);w.writerows(ren.items())
    return dict(before=data,mapping=ren,require_chinese=strict)


def operations(info,rows,run):
    """One isolated workset per direct parent. Never rename a shared member twice in the same folder."""
    m=info["mapping"]
    children={name:set() for name in m}
    for row in rows:
        if row[0]=="local":children[row[1]].add(row[3])
    referenced=set().union(*children.values())
    commands=[]
    node={}
    generated=set()
    visiting=set()
    reachable={}
    def visit(key):
        if key in node:return
        require(key not in visiting,"Cycle in assembly graph: "+key)
        visiting.add(key)
        direct=children[key]
        require(direct or key not in referenced or key.lower().endswith(".z3prt"),
                "Empty external subassembly unsupported")
        indirect=set()
        for child in sorted(direct):
            if children[child]:
                visit(child)
                indirect.update(reachable[child])
        require(not any(m[n]!=n for n in direct & indirect),
                "A renamed file occurs at both direct and indirect depth. Split this operation into stages.")
        reachable[key]=direct|indirect
        visiting.remove(key)
        idx=len(node)
        folder=f"g{idx:04d}"
        node[key]=folder
        (run/"stage"/folder).mkdir()
        inputs=[key]+sorted(direct)
        for f in inputs:
            src=Path("..")/"before"/"pack"/f if f==key or not children[f] else Path(node[f])/f
            commands.append(("copy",str(src),str(Path(folder)/f)))
        for f in sorted(indirect-direct):
            commands.append(("copy",str(Path("pack")/m[f]),str(Path(folder)/m[f])))
        commands.append(("edit",folder,key))
        outputs=sorted(direct)+([key] if key not in referenced else [])
        for f in outputs:
            if f not in generated:
                commands.append(("copy",str(Path(folder)/m[f]),str(Path("pack")/m[f])))
                generated.add(f)
    for name in sorted(set(m)-referenced):visit(name)
    require(generated==set(m),"Cycle or unreachable nodes")
    return commands,referenced


def header(info,cmds,refs):
    import native
    lit=native.literal
    lines=['struct Dummy {const char* name; int type;};static const Dummy inputs[]={{"",0}};',
           'struct Translation {const char* oldName;const char* newName;int top;};',
           'static const Translation mapping[]={']
    for old,new in info['mapping'].items():
        lines.append('{%s,%s,%d},'%(lit(old),lit(new),int(old not in refs)))
    lines+=['};','struct Action {int edit; const char* a; const char* b;};','static const Action ops[]={']
    for op,a,b in cmds:lines.append('{%d,%s,%s},'%(int(op=="edit"),lit(a),lit(b)))
    lines+=['};']
    return '\n'.join(lines)


def pipeline(info,run,sdk,compile_only):
    import native
    b=info["before"]
    if compile_only:
        sdk(run/"stage","rename",header(info,[("edit","dummy","dummy")],set()),True)
        return
    before=sdk(run/"before","inspect",assembly.header(b,native.literal))
    assembly.verify(b,run/"before",before)
    commands,refs=operations(info,before,run)
    steps=sdk(run/"stage","rename",header(info,commands,refs))
    m=info["mapping"]
    root=m.get(b["root"])
    after_info=assembly.prepare(run/"stage"/"pack",root,run/"after")
    require(set(after_info['files'])==set(m.values()),"Output set differs from mapping")
    after=sdk(run/"after","inspect",assembly.header(after_info,native.literal))
    assembly.verify(after_info,run/"after",after)
    rev={v:k for k,v in m.items()}
    old,_,_=assembly.parse(before,PureWindowsPath(run/"before"/"pack"))
    new,stats,opened=assembly.parse(after,PureWindowsPath(run/"after"/"pack"),rev,info["require_chinese"])
    stats["max_matrix_delta"]=assembly.compare(old,new,1e-8)
    roots={row[1]:row[2] for row in after if row[0]=="root_name"}
    require(set(roots)==set(m.values()),"Missing native root readback")
    for name,root_name in roots.items():
        if name!=rev[name] or info["require_chinese"]:
            require(root_name==Path(name).stem,"Active root did not update: "+name)
    stats["root_names"]=roots
    for row in after:
        if row[0]=="display" and m[rev[row[3]]]!=rev[row[3]]:
            require(row[4]==row[6]==Path(row[3]).stem,"Display/root did not update: "+row[3])
    for f,h in b['files'].items():
        require(digest(Path(b['source'])/f)==h==digest(run/'before'/'pack'/f),"Input changed: "+f)
    require(set(opened)==set(m.values()),"Not all output files could be opened")
    stats.update(root=root,renamed=sum(a!=b for a,b in m.items()),
                 native_passes=sum(1 for r in steps if r[0]=="rename_batch"),
                 original_hashes_unchanged=True)
    # Only publish after the relocation and semantic checks.
    shutil.copytree(run/"after"/"pack",run/"pack")
    for name,h in after_info["files"].items():
        require(digest(run/"pack"/name)==h,"Published copy changed: "+name)
    return stats
