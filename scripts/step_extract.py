"""Split self-contained STEP B-rep assemblies by product definition, in part space.

Preserves source entity records, header and footer. Does not reconstruct shapes,
assembly constraints or inverse style/material/PMI assignments. Standard library.
"""
import argparse
from array import array
from collections import Counter, defaultdict
import hashlib
import json
import mmap
from pathlib import Path
import re


_entry = re.compile(rb"#(\d+)\s*=\s*([A-Z_0-9]*)[^;'/]*(?:(?:'[^']*'|/\*.*?\*/)[^;'/]*)*;", re.S)
_ignore = re.compile(rb"'[^']*'|/\*.*?\*/", re.S)
_gap = re.compile(rb"(?:\s|/\*.*?\*/)*", re.S)
_refs = re.compile(rb"#(\d+)")
_important = set(b"""PRODUCT PRODUCT_DEFINITION PRODUCT_DEFINITION_FORMATION
PRODUCT_DEFINITION_FORMATION_WITH_SPECIFIED_SOURCE NEXT_ASSEMBLY_USAGE_OCCURRENCE
PRODUCT_DEFINITION_SHAPE SHAPE_DEFINITION_REPRESENTATION SHAPE_REPRESENTATION_RELATIONSHIP
CONTEXT_DEPENDENT_SHAPE_REPRESENTATION ITEM_DEFINED_TRANSFORMATION
MANIFOLD_SOLID_BREP BREP_WITH_VOIDS FACETED_BREP SHELL_BASED_SURFACE_MODEL""".split())
_forbidden = set(b"EXTERNAL_SOURCE DOCUMENT_FILE".split())


def _require(ok, msg):
    if not ok:
        raise ValueError(msg)


def _ids(record):
    # The first # is the entity number. Strings often contain notes such as #0.
    return list(map(int, _refs.findall(_ignore.sub(b'', record))[1:]))


def _index(data):
    first = re.search(rb'ENDSEC\s*;\s*DATA\s*;', data[:65536])
    tail = re.search(rb'ENDSEC\s*;\s*END-ISO-10303-21\s*;\s*\Z', data[-1024:])
    _require(data[:64].lstrip().startswith(b'ISO-10303-21;') and first and tail, 'Expected one Part 21 DATA section')
    end = len(data)-len(tail[0])
    pos = first.end()
    db = defaultdict(dict)
    # Dense offsets for common STEP numbering, separate map for sparse outliers.
    limit = min(len(data)//10+1, 16_000_000)
    offsets = array('Q',[0])*min(limit,65536)
    sparse = {}
    _require(len(data)<2**32, 'STEP input must be smaller than 4 GiB')
    for m in _entry.finditer(data,pos,end):
        if m.start()!=pos and not _gap.fullmatch(data,pos,m.start()):
            raise ValueError(f'Unsupported STEP syntax at byte {pos}')
        pos = m.end()
        i = int(m[1])
        loc = m.start()<<32 | pos
        if i<limit:
            if i>=len(offsets):
                offsets.extend(array('Q',[0])*(min(limit,max(i+1,2*len(offsets)))-len(offsets)))
            if offsets[i]:
                raise ValueError(f'Duplicate STEP entity #{i}')
            offsets[i] = loc
        else:
            _require(i not in sparse, 'Duplicate STEP entity')
            sparse[i] = loc
        kind=m[2]
        if kind in _forbidden:
            raise ValueError('External STEP references are unsupported')
        if kind in _important:
            db[kind.decode()][i] = _ids(m[0])
    _require(_gap.fullmatch(data,pos,end), 'Incomplete STEP entity or unsupported syntax')

    def record(i):
        loc = offsets[i] if i<len(offsets) else sparse.get(i)
        if not loc:
            raise ValueError(f'Missing STEP entity #{i}')
        return data[loc>>32:loc&0xffffffff]
    return db, record, data[:first.end()]+b'\n', data[end:]


def _leaves(db):
    graph=defaultdict(list)
    children=set()
    for parent,child in db['NEXT_ASSEMBLY_USAGE_OCCURRENCE'].values():
        graph[parent].append(child)
        children.add(child)
    roots=set(graph)-children
    _require(len(roots)==1, 'Expected one connected STEP assembly root')
    # Count a reused subassembly once. Never expand all occurrence paths just
    # to compute a preview or the number of files to translate.
    seen={}
    def count(node,ancestors):
        _require(node not in ancestors,'Cyclic STEP assembly')
        if node in seen:
            return seen[node]
        totals=Counter()
        if node not in graph:
            totals[node]+=1
        else:
            for child in graph[node]:
                totals.update(count(child,ancestors|{node}))
        seen[node]=totals
        return totals
    totals=count(roots.pop(),set())
    _require(set(seen)==set(graph)|children, 'Disconnected assembly')
    return totals


def _file(name,pd,used):
    stem=re.sub(r'[^\w-]+','_',name).strip('_')[:72] or f'part_{pd}'
    stem=stem.encode('utf-8')[:94].decode('utf-8','ignore')
    if re.fullmatch(r'CON|PRN|AUX|NUL|COM\d|LPT\d',stem,re.I):
        stem='part_'+stem
    while stem.casefold() in used:
        stem+='_'+str(pd)
    used.add(stem.casefold())
    return stem+'.stp'


def extract(source,out_dir,*,encoding='utf-8',pds=None,callback=None):
    """Extract once per leaf PRODUCT_DEFINITION. pds restricts output by entity id."""
    src=Path(source).resolve(strict=True)
    out=Path(out_dir).absolute()
    _require(not out.exists() and out==out.resolve(),'Supply a new, unlinked output directory')
    result=dict(source=src.name,parts=[])
    with src.open('rb') as f,mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as data:
        result['sha256']=hashlib.sha256(data).hexdigest()
        db,record,head,tail=_index(data)
        if callback is not None:
            result['tree']=callback(db,record)
        counts=_leaves(db)
        selected=set(counts) if pds is None else set(pds)
        _require(selected and selected<=set(counts),'Expected nonempty leaf product definition IDs')
        formations=db['PRODUCT_DEFINITION_FORMATION']|db['PRODUCT_DEFINITION_FORMATION_WITH_SPECIFIED_SOURCE']
        seeds=defaultdict(list)
        for sid,(shape,rep) in db['SHAPE_DEFINITION_REPRESENTATION'].items():
            if shape in db['PRODUCT_DEFINITION_SHAPE']:
                pd,=db['PRODUCT_DEFINITION_SHAPE'][shape]
                seeds[pd].append(sid)
        links=defaultdict(list)
        for edge,(u,v) in db['SHAPE_REPRESENTATION_RELATIONSHIP'].items():
            links[u].append(edge)
            links[v].append(edge)
        solids=set(db['MANIFOLD_SOLID_BREP'])|set(db['BREP_WITH_VOIDS'])|set(db['FACETED_BREP'])
        used=set()
        covered=set()
        out.mkdir(parents=True,exist_ok=False)
        for pd,count in counts.items():
            if pd not in selected:
                continue
            prod,=formations[db['PRODUCT_DEFINITION'][pd][0]]
            names=re.findall(rb"'((?:[^']|'')*)'",record(prod))
            name=(names[1] or names[0]).replace(b"''",b"'").decode(encoding)
            pending=seeds[pd].copy()
            keep=set()
            while pending:
                i=pending.pop()
                if i not in keep:
                    keep.add(i)
                    pending.extend(_ids(record(i)))
                    pending.extend(links.get(i,()))
            _require(keep.intersection(db['PRODUCT_DEFINITION'])=={pd} and
                     keep.intersection(db['PRODUCT'])=={prod} and
                     keep.isdisjoint(db['NEXT_ASSEMBLY_USAGE_OCCURRENCE']),f'Unisolated product #{pd}')
            found=sorted(keep&solids)
            surfaces=sorted(keep.intersection(db['SHELL_BASED_SURFACE_MODEL']))
            _require(found or surfaces,f'No supported boundary representation for #{pd}')
            covered.update(found)
            filename=_file(name,pd,used)
            with (out/filename).open('xb') as output:
                output.write(head)
                for i in sorted(keep):
                    output.write(record(i)+b'\n')
                output.write(tail)
            result['parts'].append(dict(pd=pd,name=name,file=filename,instances=count,
                nsolid=len(found),solid_ids=found,surface_model_ids=surfaces,entities=len(keep)))
        if selected==set(counts):
            _require(covered==solids,'Unassigned solids in STEP input')
        _require(result['sha256']==hashlib.sha256(data).hexdigest(),'STEP changed during extraction')
    with (out/'manifest.json').open('x',encoding='utf-8') as f:
        json.dump(result,f,ensure_ascii=False,indent=2)
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source')
    parser.add_argument('--out',required=True)
    parser.add_argument('--encoding',default='utf-8',choices=['utf-8','gbk','gb18030','cp1252'])
    parser.add_argument('--pds',nargs='+',type=int)
    args=parser.parse_args()
    parts=extract(args.source,args.out,encoding=args.encoding,pds=args.pds)['parts']
    print('parts',len(parts),'instances',sum(p['instances'] for p in parts),
          'solids',sum(p['nsolid']*p['instances'] for p in parts))
