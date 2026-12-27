"""Expand linked dimensions into per-job JSON inputs. This module never starts CAD."""
import argparse
import ast
import json
import keyword
import math
import operator
from pathlib import Path
import re


def _need(ok, why):
    if not ok:
        raise ValueError(why)


def _num(x):
    _need(type(x) in (int,float) and abs(x)<=1e15, "Expected a finite number within ±1e15")
    return x


def _power(x,n):
    _need(abs(n)<=16,"Exponent exceeds ±16")
    return x**n


def _round(x,digits=None):
    if digits is None:return round(x)
    _need(type(digits) is int and -12<=digits<=12,"Expected integer precision within ±12")
    return round(x,digits)


_OP={ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,
     ast.Div:operator.truediv,ast.Pow:_power,ast.Mod:operator.mod}
_FN={"min":min,"max":max,"abs":abs,"sqrt":math.sqrt,"round":_round,
     "cosd":lambda x:math.cos(math.radians(x)),
     "sind":lambda x:math.sin(math.radians(x)),
     "tand":lambda x:math.tan(math.radians(x)),
     "floor":math.floor,"ceil":math.ceil,"hypot":math.hypot}
_CMP={ast.Lt:operator.lt,ast.LtE:operator.le,ast.Gt:operator.gt,ast.GtE:operator.ge,
      ast.Eq:operator.eq,ast.NotEq:operator.ne}


def _parse(expr, *, check=False):
    _need(isinstance(expr,str) and 0<len(expr)<=512 and expr.isascii(),
          "Use an ASCII formula of up to 512 characters")
    try:
        root=ast.parse(expr.strip(),mode="eval").body
    except (SyntaxError,RecursionError,ValueError) as err:
        raise ValueError("Invalid formula: "+expr) from err
    _need(sum(1 for _ in ast.walk(root))<=128,"Formula too complex")
    refs=set()

    def inspect(t):
        if isinstance(t,ast.Constant):
            _num(t.value)
        elif isinstance(t,ast.Name):
            if t.id!="pi": refs.add(t.id)
        elif isinstance(t,ast.UnaryOp) and isinstance(t.op,(ast.UAdd,ast.USub)):
            inspect(t.operand)
        elif isinstance(t,ast.BinOp) and type(t.op) in _OP:
            inspect(t.left)
            inspect(t.right)
        elif (isinstance(t,ast.Call) and isinstance(t.func,ast.Name) and
              t.func.id in _FN and not t.keywords and 1<=len(t.args)<=16):
            for arg in t.args:inspect(arg)
        else:
            raise ValueError("Unsupported operation: "+expr)
    if check:
        _need(isinstance(root,ast.Compare) and all(type(op) in _CMP for op in root.ops),
              "Use numerical comparisons in checks")
        for t in [root.left]+root.comparators:inspect(t)
    else:inspect(root)
    return root,refs


def _calc(root,values):
    def visit(t):
        if isinstance(t,ast.Constant):return t.value
        if isinstance(t,ast.Name):return math.pi if t.id=="pi" else values[t.id]
        if isinstance(t,ast.UnaryOp):
            value=visit(t.operand)
            return value if isinstance(t.op,ast.UAdd) else -value
        if isinstance(t,ast.BinOp):
            return _num(_OP[type(t.op)](visit(t.left),visit(t.right)))
        if isinstance(t,ast.Call):
            return _num(_FN[t.func.id](*(visit(arg) for arg in t.args)))
        if isinstance(t,ast.Compare):
            nums=[visit(t.left)]+[visit(t) for t in t.comparators]
            return all(_CMP[type(op)](a,b) for a,op,b in zip(nums,t.ops,nums[1:]))
        raise ValueError("Unsupported operation")
    try:
        return visit(root)
    except (ArithmeticError,TypeError,KeyError,ValueError) as err:
        raise ValueError(f"Invalid {ast.unparse(root)}: {err}") from err


def _diff(a,b):
    return {k:{"before":a[k],"after":b[k]} for k in a if a[k]!=b[k] or type(a[k])!=type(b[k])}


def plan(spec):
    """Resolve an acyclic parameter table twice and diff all bound JSON fields."""
    _need(isinstance(spec,dict) and {"parameters"}<=spec.keys()<=
          {"parameters","formulas","changes","models","checks"},"Unexpected linkage fields")
    params=spec["parameters"]
    formulas,changes,models,checks=(spec.get(k,{}) for k in ("formulas","changes","models","checks"))
    _need(all(isinstance(x,dict) for x in (params,formulas,changes,models,checks)),
          "Use objects for parameter, formula, change, model and check tables")
    _need(params and len(params)+len(formulas)<=1024 and len(models)<=512,"Invalid table size")
    _need(params.keys().isdisjoint(formulas) and changes.keys()<=params.keys(),
          "Assign each name once and edit independent parameters only")
    names=params.keys()|formulas.keys()
    for k in names:
        _need(isinstance(k,str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,62}",k)
              and not keyword.iskeyword(k) and k not in _FN and k!="pi","Invalid parameter "+str(k))
    for x in [*params.values(),*changes.values()]:_num(x)
    parsed={k:_parse(v) for k,v in formulas.items()}
    tests={k:_parse(v,check=True) for k,v in checks.items()}
    for k,(tree,refs) in {**parsed,**tests}.items():
        _need(refs<=names,f"{k} unknown inputs: {sorted(refs-names)}")
    # Topological evaluation keeps long dependency chains independent of Python's call depth.
    order=[]
    left=dict(parsed)
    known=set(params)
    while left:
        ready=[k for k,(_,refs) in left.items() if refs<=known]
        _need(ready,"Unresolved or cyclic dependencies: "+", ".join(left))
        order.extend(ready)
        known.update(ready)
        for k in ready:del left[k]

    modes={}
    for name,job in models.items():
        _need(isinstance(name,str) and re.fullmatch(r"[\w-]{1,60}",name) and
              not re.fullmatch(r"(?i)CON|PRN|AUX|NUL|(?:COM|LPT)[1-9]",name),
              "Invalid job stem: "+str(name))
        _need(isinstance(job,dict) and set(job)=={"mode","input"} and isinstance(job["input"],dict)
              and isinstance(job["mode"],str) and re.fullmatch(r"[a-z][a-z0-9_]{0,31}",job["mode"]),
              "Specify mode and input for "+name)
        modes[name]=job["mode"]
    _need(len({k.casefold() for k in modes})==len(modes),"Duplicate job stem")

    bindings={}
    def resolve(data,path,values,leaf,depth=0):
        _need(depth<48,"Nested input too deep")
        if isinstance(data,dict):
            return {k:resolve(v,path+"/"+k.replace("~","~0").replace("/","~1"),values,leaf,depth+1)
                    for k,v in data.items()}
        if isinstance(data,list):
            return [resolve(v,path+"/"+str(i),values,leaf,depth+1) for i,v in enumerate(data)]
        if isinstance(data,str) and data.startswith("="):
            tree,refs=_parse(data[1:])
            _need(refs<=names,f"{path} unknown inputs: {sorted(refs-names)}")
            bindings[path]=dict(expression=data[1:],depends_on=sorted(refs))
            leaf[path]=_calc(tree,values)
            return leaf[path]
        if type(data) in (float,int):_num(data)
        return data

    def expand(stage,initial):
        vals=initial.copy()
        for k in order:vals[k]=_calc(parsed[k][0],vals)
        for label,(tree,_) in tests.items():
            _need(_calc(tree,vals),f"{stage} failed {label}: {checks[label]}")
        fields={}
        inputs={k:resolve(job["input"],"/"+k,vals,fields) for k,job in models.items()}
        return dict(values=vals,inputs=inputs),fields
    base,f0=expand("base",params)
    updated,f1=expand("updated",{**params,**changes})
    diff=_diff(f0,f1)
    return dict(base=base,updated=updated,modes=modes,checks=checks,order=order,
                dependencies={k:sorted(refs) for k,(_,refs) in parsed.items()},
                bindings=bindings,changed_values=_diff(base["values"],updated["values"]),
                affected=[k for k in models if any(p.startswith("/"+k+"/") for p in diff)],
                diff=diff)


def write(spec,out):
    result=plan(spec)
    out=Path(out).absolute()
    _need(out.resolve()==out and not out.exists(),"Use a fresh output directory")
    out.mkdir(parents=True,exist_ok=False)
    def save(file,data):
        with file.open("x",encoding="utf-8") as f:
            json.dump(data,f,indent=2,ensure_ascii=False,allow_nan=False)
    for stage in ("base","updated"):
        (out/stage).mkdir()
        for k,v in result[stage]["inputs"].items():save(out/stage/(k+".json"),v)
    save(out/"source.json",spec)
    save(out/"report.json",result)
    return result


if __name__=="__main__":
    cmd=argparse.ArgumentParser(description=__doc__)
    cmd.add_argument("input",type=Path)
    cmd.add_argument("--out",type=Path,required=True)
    args=cmd.parse_args()
    table=json.loads(args.input.read_text("utf-8-sig"))
    print("Affected jobs:",", ".join(write(table,args.out)["affected"]) or "none")
