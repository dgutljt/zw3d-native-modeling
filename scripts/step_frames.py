"""Read NAUO placements from a single indexed Part 21 stream, in mm."""
import math
import re
from collections import defaultdict
from assembly import require
from step_extract import _ids, _file, _ignore
from assemble import _compose

def dot(a,b):return sum(x*y for x,y in zip(a,b))
def unit(a):
    n=math.sqrt(dot(a,a))
    require(n>1e-12 and math.isfinite(n),"Invalid STEP direction")
    return [x/n for x in a]

def axes(record,number,scale):
    text=record(number)
    require(b'AXIS2_PLACEMENT_3D' in text,"Expected 3D placement")
    refs=iter(_ids(text))
    def vector(k,kind):
        t=_ignore.sub(b'',record(k))
        require(kind in t,"Missing STEP position or axis")
        xyz=[float(u) for u in t.rsplit(b'(',1)[1].split(b')',1)[0].split(b',')]
        require(len(xyz)==3 and all(map(math.isfinite,xyz)),"Invalid STEP vector")
        return xyz
    origin=vector(next(refs),b'CARTESIAN_POINT')
    xyz=_ignore.sub(b'',text).split(b'(',1)[1].split(b')')[0].split(b',')
    require(len(xyz)==4,"Invalid STEP placement")
    z=[0,0,1] if xyz[2].strip()==b'$' else unit(vector(next(refs),b'DIRECTION'))
    x=([0,1,0] if abs(z[0])>.999999999 else [1,0,0]) if xyz[3].strip()==b'$' else unit(vector(next(refs),b'DIRECTION'))
    x=unit([a-dot(x,z)*b for a,b in zip(x,z)])
    y=[z[(i+1)%3]*x[(i+2)%3]-z[(i+2)%3]*x[(i+1)%3] for i in range(3)]
    return [u for i in range(3) for u in (x[i],y[i],z[i],origin[i]*scale)]

def inverse(t):
    # Translation of the inverse is -R^T * t.
    return [u for j in range(3) for u in (*t[j::4],-dot(t[j::4],t[3::4]))]

def length_mm(raw, record):
    """Use the explicit measure, including its SI base, never the display label."""
    table={b'.MILLI.':1., b'$':1000., b'.CENTI.':10., b'.MICRO.':.001}
    def si(unit):
        match=re.search(rb'\bSI_UNIT\s*\(\s*([\w.$]+)\s*,\s*\.METRE\.\s*\)',_ignore.sub(b'',unit))
        require(b'LENGTH_UNIT' in unit and match and match[1] in table,
                'Unsupported assembly length unit')
        return table[match[1]]
    factor=re.search(rb'\bCONVERSION_BASED_UNIT\s*\(\s*,\s*#(\d+)\s*\)',_ignore.sub(b'',raw))
    if not factor:
        return si(raw)
    measure=record(int(factor[1]))
    value=re.search(rb'\bLENGTH_MEASURE_WITH_UNIT\s*\(\s*LENGTH_MEASURE\s*\(\s*'
                    rb'([+0-9.Ee-]+)\s*\)\s*,\s*#(\d+)\s*\)',_ignore.sub(b'',measure))
    require(value,'Invalid STEP conversion factor')
    scale=float(value[1])*si(record(int(value[2])))
    require(math.isfinite(scale) and scale>0,'Invalid STEP length scale')
    return scale


def tree(db,record,encoding='utf-8'):
    formed=db['PRODUCT_DEFINITION_FORMATION']|db['PRODUCT_DEFINITION_FORMATION_WITH_SPECIFIED_SOURCE']
    shape=db['PRODUCT_DEFINITION_SHAPE']
    reps=defaultdict(set)
    for sh,rep in db['SHAPE_DEFINITION_REPRESENTATION'].values():
        if sh in shape:reps[shape[sh][0]].add(rep)
    transform={}
    for rel,sh in db['CONTEXT_DEPENDENT_SHAPE_REPRESENTATION'].values():
        if sh not in shape:continue
        item,=shape[sh]
        row=record(rel)
        require(b'REPRESENTATION_RELATIONSHIP_WITH_TRANSFORMATION' in row and
                item not in transform,'Ambiguous STEP placement')
        transform[item]=_ids(row)
    scales={}
    def scale(rep):
        if rep in scales:return scales[rep]
        context=record(_ids(record(rep))[-1])
        units=[record(n) for n in _ids(context) if b'LENGTH_UNIT' in record(n)]
        require(len(units)==1,'Missing or mixed length units')
        scales[rep]=length_mm(units[0],record)
        return scales[rep]
    links=defaultdict(list)
    children=set()
    for occurrence,(parent,child) in db['NEXT_ASSEMBLY_USAGE_OCCURRENCE'].items():
        require(occurrence in transform,f'No placement for #{occurrence}')
        first,last,move=transform[occurrence]
        a,b=db['ITEM_DEFINED_TRANSFORMATION'][move]
        if first in reps[parent] and last in reps[child]:
            a,b,first,last=b,a,last,first
        require(first in reps[child] and last in reps[parent],f'Unresolved local frame #{occurrence}')
        frame=_compose(axes(record,b,scale(last)),inverse(axes(record,a,scale(first))))
        links[parent].append(dict(ref=str(child),matrix=frame,occurrence=occurrence))
        children.add(child)
    roots=set(links)-children
    require(len(roots)==1,"Expected a single assembly root")
    used=set()
    nodes={}
    for pd,kids in links.items():
        prod=formed[db['PRODUCT_DEFINITION'][pd][0]][0]
        words=re.findall(rb"'((?:[^']|'')*)'",record(prod))
        name=(words[1] or words[0]).decode(encoding).replace("''","'")
        filename=_file(name,pd,used)[:-4]+'.Z3ASM'
        nodes[str(pd)]=dict(file=filename,name=name,children=kids)
    return dict(root=str(roots.pop()),nodes=nodes)
