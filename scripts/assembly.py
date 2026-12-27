"""Offline comparison of two ZW3D SDK readbacks; the current root is supplied independently."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path, PureWindowsPath
import shutil
import sys

NATIVE={".z3prt",".z3asm"}


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def digest(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def prepare(src, root, run):
    src=src.resolve(strict=True)
    require(src.is_dir() and not run.is_relative_to(src), "Use a separate scratch folder")
    native=[]
    for p in src.iterdir():
        if p.suffix.lower() not in NATIVE:continue
        require(p.is_file() and p.resolve()==p and not p.is_symlink(), "Linked input: "+str(p))
        require(p.name.isprintable(), "Control characters in filename")
        native.append(p)
    require(native,"No native files")
    if root or any(p.suffix.lower()==".z3asm" for p in native):
        require(any(p.name==root and p.suffix.lower()==".z3asm" for p in native),
                "Specify the exact filename of the top-level assembly with --root")
    require(len({p.name.lower() for p in native})==len(native),"Case-insensitive filename collision")
    pack=run/"pack"
    pack.mkdir(parents=True)
    hashes={}
    for p in sorted(native,key=lambda p:(p.name!=root,p.name.lower())):
        dest=pack/p.name
        hashes[p.name]=digest(p)
        shutil.copyfile(p,dest)
        require(digest(dest)==hashes[p.name],"Copy mismatch: "+p.name)
    return dict(source=str(src),root=root,files=hashes)


def header(info,literal):
    lines=['struct Input{const char* name; int type;};','static const Input inputs[]={']
    for filename in info["files"]:
        require(len(filename.encode('mbcs'))<=120,"Use shorter model names")
        typ=2 if filename==info["root"] else int(filename.lower().endswith(".z3asm"))
        lines.append("{%s,%d}," % (literal(filename),typ))
    return "\n".join(lines+["};"])


def load_map(path):
    if not path:return {}
    with path.open(encoding="utf-8-sig",newline="") as f:
        df=list(csv.DictReader(f))
    reverse={}
    for row in df:
        old=row.get("old") or row.get("原文件名")
        new=row.get("new") or row.get("提交相对路径")
        require(old and new,"Mapping needs old,new or 原文件名,提交相对路径")
        old,new=PureWindowsPath(old).name,PureWindowsPath(new).name
        require(new not in reverse and old not in reverse.values(),"Mapping must be one-to-one")
        reverse[new]=old
    require(reverse,"Empty mapping")
    return reverse


def parse(rows, root=None, rename=None, chinese=False, *, flat_root=None):
    """Validate the records emitted by inspect.inc; identities are instance paths, not part counts."""
    rename=rename or {}
    norm=lambda s:rename.get(s,s)
    table={k:{} for k in ("local","world","mates","attr","var","history","vars","feature","body")}
    shown={}
    part_names=set()
    opens=set()
    expected={}
    require(rows and rows[-1]==["end","0"],"Missing successful end record")
    for row in rows:
        tag=row[0]
        require(tag not in {"error","FAIL","wrong location"},"SDK failure: "+str(row))
        if tag=="active":
            if root:require(PureWindowsPath(row[2])==root,"Unexpected open folder: "+row[2])
            opens.add(row[1]);continue
        if tag=="actual" and root:
            p=PureWindowsPath(row[2])
            require((not p.drive and not p.root and len(p.parts)==1) or p.parent==root,
                    "Stored reference outside copy: "+str(p))
        if tag=="assembly":
            expected[norm(row[1])]=int(row[2])
        if tag=="display":
            key=norm(row[1]),row[2]
            require(key not in shown and row[5]=="0","Bad display record: "+str(key))
            if chinese:
                require(row[4]==row[6]==PureWindowsPath(row[3]).stem and
                        any('\u4e00'<=c<='\u9fff' for c in row[6]),"Root or display mismatch: "+str(key))
            shown[key]=norm(row[3])
        if tag not in table:continue
        if tag=="local" or tag=="world":
            idx,loc=(3,11) if tag=="local" else (2,6)
            require(len(row)==loc+13,"Bad matrix length")
            key=(norm(row[1]),row[2]) if tag=="local" else (row[1],)
            p=PureWindowsPath(row[loc])
            require(p.is_absolute() and p.name==row[idx] and '..' not in p.parts
                    and (not root or p.parent==root),"Reference outside copy: "+str(p))
            flags=row[idx+1:loc]
            if tag=="local":
                require(flags[0]=="0" and flags[2:]==["0","0","0","0","2"],
                        "Lost/suppressed/failed reference: "+str(key))
            else:
                require(flags==["0","0","2"],"Lost nested reference: "+str(key))
                if p.suffix.lower()==".z3prt":part_names.add(p.name)
            matrix=tuple(map(float,row[loc+1:]))
            require(all(map(math.isfinite,matrix)),"Non-finite matrix")
            value=(norm(row[idx]),tuple(flags),matrix)
        else:
            width=2 if tag in {"attr","history","vars"} else 3
            key=(norm(row[1]),*row[2:width])
            value=tuple(row[width:])
            if tag=="feature":require(row[3]=="0" and row[5:]==["0","0"],"Invalid feature: "+str(key))
            if tag in {"body","mates"}:require(row[3]=="0","Body or mate read failed")
            if tag in {"history","vars","attr"}:require(row[2]=="0","Attribute or history read failed")
            if tag=="body":require(math.isfinite(float(row[4])) and float(row[4])>0,"Expected solid")
        require(key not in table[tag],"Ambiguous record: "+str((tag,key)))
        table[tag][key]=value
    require(table["body"] or table["world"],"No objects measured")
    if table["local"]:
        require(table["world"], "Missing top-level recursive snapshot")
        require(shown=={k:v[0] for k,v in table["local"].items()},"Missing or inconsistent display records")
        require(shown.keys()==table["mates"].keys(),"Missing mate records")
        for name,n in expected.items():
            require(sum(k[0]==name for k in shown)==n,"Assembly row count mismatch: "+name)
    for key,value in table["history"].items():
        require(sum(k[0]==key[0] for k in table["feature"])==int(value[1]),"Incomplete feature list")
    for key,value in table["vars"].items():
        require(sum(k[0]==key[0] for k in table["var"])==int(value[1]),"Incomplete variable list")
    if flat_root is not None:
        require(root and opens=={flat_root} and set(expected)==opens and
                len(table["local"])==len(table["world"])==len([1 for v in table["world"].values()
                    if v[0].lower().endswith(".z3prt")])>0 and
                all((Path(root)/n).is_file() for n in part_names),
                "Expected a reopened flat root with local part references")
    elif opens:
        require({norm(p) for p in opens} >= {v[0] for t in ("local","world") for v in table[t].values()},
                "Referenced component missing from opened files")
    stats={k:len(v) for k,v in table.items()}
    stats.update(opened=len(opens), displayed=len(shown),part_types_in_root=len(part_names),
                 part_instances=sum(v[0].lower().endswith(".z3prt") for v in table["world"].values()))
    return table,stats,opens


def verify_tree(table,root,rows):
    """Resolve every expected occurrence from the local tree, including reused subassemblies."""
    from assemble import _placement, _compose
    world=table["world"]
    counts=[int(r[1]) for r in rows if r[0]=="recursive"]
    require(counts==[len(world)],"Missing or inconsistent recursive count")
    local={}
    for (parent,identity),record in table["local"].items():
        local.setdefault(parent,{})[identity]=record
    actual={}
    for (path,),value in world.items():
        tokens=path.split("/")
        chain=tuple(tokens[2::2])
        require(len(tokens)%2==1 and chain and chain not in actual, "Malformed or repeated component path")
        actual[chain]=value
    def visit(parent,chain,frame,seen):
        require(parent in local and parent not in seen,"Empty or cyclic assembly: "+parent)
        for key,(child,_,pose) in local[parent].items():
            current=chain+(key,)
            require(current in actual,"Missing occurrence: "+str(current))
            name,_,matrix=actual.pop(current)
            expected=_compose(frame,pose)
            require(name==child and max(abs(x-y) for x,y in zip(matrix,expected,strict=True))<=1e-7,
                    "Changed world pose or filename: "+str(current))
            if child.lower().endswith(".z3asm"):
                visit(child,current,expected,seen|{parent})
    visit(root,(),_placement({}),set())
    require(not actual,"Unexpected occurrence")


def verify(info,run,rows):
    root=run/'pack'
    table,stats,opened=parse(rows,PureWindowsPath(root))
    require(opened==set(info["files"]),"Not all files reopened")
    if info.get("root"):verify_tree(table,info["root"],rows)
    for filename,h in info["files"].items():
        require(digest(root/filename)==h==digest(Path(info["source"])/filename),"Changed source or copy: "+filename)
    return stats


def compare(before,after,tol):
    require(math.isfinite(tol) and tol>=0,"Invalid tolerance")
    peak=0.0
    for tag,ref in before.items():
        dest=after[tag]
        require(ref.keys()==dest.keys(),f"Changed {tag} keys: {list(ref.keys() ^ dest.keys())[:4]}")
        for k,v in ref.items():
            if tag not in ("local","world"):
                require(v==dest[k],f"Changed {tag} {k}")
                continue
            require(v[:2]==dest[k][:2],f"Changed {tag} reference or state {k}")
            delta=max(abs(x-y) for x,y in zip(v[2],dest[k][2],strict=True))
            require(delta<=tol,f"Changed {tag} pose {k}: {delta:.8g}")
            peak=max(peak,delta)
    return peak


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("before",type=Path)
    cli.add_argument("after",type=Path)
    cli.add_argument("--root",required=True,help="Absolute Windows path of the expected relocated pack")
    cli.add_argument("--map",type=Path,help="UTF-8 CSV old,new")
    cli.add_argument("--chinese",action="store_true",help="Check Chinese filenames, root and display labels")
    cli.add_argument("--encoding",default="mbcs" if sys.platform=="win32" else "gbk")
    cli.add_argument("--tol",type=float,default=1e-8,help="Max allowed absolute change per 3x4 element")
    a=cli.parse_args()
    root=PureWindowsPath(a.root)
    require(root.is_absolute() and ".." not in root.parts,"Expected absolute root")
    def lines(p):
        return [l.split("\t") for l in p.read_text(a.encoding).splitlines() if l]
    original=lines(a.before)
    require(any(r[0]=="active" and PureWindowsPath(r[2])!=root for r in original),
            "No independent pre-move source directory")
    before,_,_=parse(original)
    after,stats,opens=parse(lines(a.after),root,load_map(a.map),a.chinese)
    if a.chinese:require(all(any('\u4e00'<=c<='\u9fff' for c in n) for n in opens),"Non-Chinese filename")
    stats["max_matrix_delta"]=compare(before,after,a.tol)
    print(json.dumps(stats,ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
