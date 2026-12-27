"""Import trusted, self-contained exchange files in a new ZW3D job."""
import argparse
from collections import Counter
import json
import mmap
from pathlib import Path
import re
import shutil
import time

import assemble
import import_assembly as bridge
import step_extract
import step_frames
from assembly import require,digest

FORMATS={'.stp':'STEP','.step':'STEP','.x_t':'PARASOLID','.igs':'IGES','.iges':'IGES',
         '.sat':'SAT','.sab':'SAT','.sldprt':'SOLIDWORKS'}
FIT_HINT = ("有错位可直接试装。先用 client.py --check --require fit，"
            "再用 client.py -- --fit 原文件，无需先执行导入")

def write(path,data):
    with path.open("x",encoding="utf-8",newline="\n")as f:
        json.dump(data,f,ensure_ascii=False,indent=2,allow_nan=False)

def tree_spec(data):
    t=data['tree']
    nodes=dict(t['nodes'])
    for item in data['parts']:
        require(item['nsolid']>0,"Surface-only part requires separate handling: "+item['file'])
        nodes[str(item['pd'])]=dict(file=Path(item['file']).stem+'.Z3PRT')
    return bridge.plan(t['root'],nodes)

def header(items,info,split):
    from native import literal
    src=['#pragma once',
         'static const char *exchangeUnknown='+literal("待定")+';',
         'struct Transfer78 {const char *src,*dest;evxImportType kind;int solids;};',
         'static const Transfer78 transfers[]={']
    for r in items:
        src.append('{%s,%s,VX_IMPORT_TYPE_%s,%d},'%(literal(r['file']),literal(r['dest']),r['kind'],r['nsolid']))
    src+=['};','static constexpr bool splitRequested='+('true;' if split else 'false;')]
    if info:src+=['#define IMPORT_TREE',assemble.header(info,literal)]
    return '\n'.join(src)+'\n'

def index(path):
    with path.open("rb")as f,mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ)as buf:
        require(buf[:96].lstrip().startswith(b'ISO-10303-21;') and
                buf[-1024:].rstrip().endswith(b'END-ISO-10303-21;'),"需要完整的 STEP Part 21 文件")
        if buf.find(b'NEXT_ASSEMBLY_USAGE_OCCURRENCE')>=0:
            # step_extract indexes and rejects external entities before translation.
            return True
        require(not re.search(rb'\b(?:DOCUMENT_FILE|EXTERNAL_SOURCE)\s*\(|\bREFERENCE\s*;',buf,re.I),
                "需要无外部依赖的 STEP")
        return False

def readback(job,info,rows):
    pack=job/'pack'
    parts=info['parts']
    info.update(source=str(pack),files={n:digest(pack/n) for n in parts})
    stats=assemble.verify(info,job,rows,require_step=False)
    counts=Counter(r[1] for r in rows if r[0]=='import_solid')
    opened=Counter(r[1] for r in rows if r[0]=='open_surface')
    for r in rows:
        if r[0]=='translated':
            require((counts[r[1]],opened[r[1]])==(int(r[2]),int(r[3])),"重开后形体数量变化 "+r[1])
    stats['solids']=sum(counts[n]*k for n,k in stats['part_quantities'].items())
    stats['open_shapes']=sum(opened[n]*k for n,k in stats['part_quantities'].items())
    return stats

def main(argv):
    started=time.perf_counter()
    ap=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    ap.add_argument('--import',dest='source',required=True,type=Path)
    ap.add_argument('--encoding',choices=['utf-8','gbk','gb18030','cp1252'],default='utf-8')
    ap.add_argument('--split-bodies',action='store_true')
    ap.add_argument('--out',type=Path)
    ap.add_argument('--execute',action='store_true')
    a=ap.parse_args(argv)
    original=a.source.resolve(strict=True)
    ext=original.suffix.lower()
    require(original.is_file() and original.stat().st_size>0 and ext in FORMATS,
            "需要独立 STEP、X_T、IGES、SAT/SAB 或 SLDPRT 文件")
    fmt=FORMATS[ext]
    tree=fmt=='STEP' and index(original)
    require(not(tree and a.split_bodies),"STEP 装配按零件定义拆分，不能将每个形体视为一个零件")
    def frames(db,record):return step_frames.tree(db,record,a.encoding)
    if not a.execute:
        if tree:
            with original.open('rb')as f,mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ)as data:
                db,record,_,_=step_extract._index(data)
                leaf=step_extract._leaves(db)
                t=frames(db,record)
                print(f"预览 STEP | {len(t['nodes'])} 个装配定义，{len(leaf)} 种零件，{sum(leaf.values())} 个实例，按原姿态固定。"+FIT_HINT)
        else:print("预览 "+fmt+(" | 按闭合实体拆件" if a.split_bodies else " | 单零件原生化"))
        return 0
    require(a.out and not a.out.exists() and a.out.absolute()==a.out.resolve(),"请指定未使用的短目录 --out")
    job=a.out.resolve()
    job.mkdir(parents=True,exist_ok=False)
    source=job/'source'
    pack=job/'pack'
    pack.mkdir()
    spec=info=None
    if tree:
        data=step_extract.extract(original,source,encoding=a.encoding,callback=frames)
        spec=tree_spec(data)
        info=assemble.plan(spec)
        items=[dict(p,kind=fmt,dest=Path(p['file']).stem+'.Z3PRT') for p in data['parts']]
        write(job/'assemble.json',spec)
    else:
        if a.split_bodies:(job/'whole').mkdir()
        source.mkdir()
        staged='input'+ext
        data=dict(source=original.name,sha256=digest(original))
        shutil.copyfile(original,source/staged)
        require(data['sha256']==digest(source/staged),"源文件复制不一致")
        items=[dict(file=staged,dest=step_extract._file(original.stem,1,set())[:-4]+'.Z3PRT',kind=fmt,nsolid=-1)]
    import native
    head=header(items,info,a.split_bodies)
    t1=time.perf_counter()
    build=native.build(job,'exchange',head)
    t2=time.perf_counter()
    rows=native.execute(job,*build)
    t3=time.perf_counter()
    translated=[r for r in rows if r[0]=='translated']
    require([r[1] for r in translated]==[x['dest']for x in items],"导入回执不完整")
    split=[r for r in rows if r[0]=='split78']
    if tree:
        stats=readback(job,info,rows)
        require(stats['solids']==sum(r['nsolid']*r['instances']for r in items),"实体数量与原始定义不符")
    else:
        r=translated[0]
        require([s[1:]for s in rows if s[0]=='reopened_leaf']==[r[1:]],"单件重开不一致")
        stats=dict(root=r[1],solids=int(r[2]),open_shapes=int(r[3]))
        if a.split_bodies:
            require(len(split)==stats['solids']>0,"拆件未完成")
            spec=dict(parts_dir="pack",root="Bodies.Z3ASM",assemblies=[dict(file="Bodies.Z3ASM",
                components=[dict(file=s[1],mode="fixed")for s in split])])
            assemble.plan(spec)
            write(job/'assemble.json',spec)
            stats['root']='whole/'+r[1]
    seconds=dict(prepare=round(t1-started,3),compile=round(t2-t1,3),session=round(t3-t2,3))
    result=dict(passed=True,source=original.name,sha256=data['sha256'],seconds=seconds,format=fmt,
                parts=len(split) if split else len(items),assemblies=len(info['order']) if tree else 0,
                instances=sum(stats['part_quantities'].values()) if tree else len(split) or 1,
                **stats)
    require(digest(original)==data['sha256'],"源文件已变化")
    write(job/'verified.json',result)
    if split:
        print(f"已重开 {len(split)} 个独立零件 | {a.out/'pack'} | 装配清单 {a.out/'assemble.json'} 待执行")
    elif not tree:
        print(f"已重开 {stats['root']} | {stats['solids']} 实体，{stats['open_shapes']} 开放形体 | {a.out/'pack'}")
    else:
        print(f"已重开 {stats['root']} | {result['parts']} 种零件，{result['instances']} 实例，{stats['solids']} 实体，{stats['open_shapes']} 开放形体 | {a.out/'pack'}")
    return 0
