"""Plan a hash-bound edit of a standalone native part. Never launches the SDK."""
import argparse
import ast
from collections import defaultdict, deque
import hashlib
import json
import math
from pathlib import Path
import re
import sys

from assembly import require, digest
from turned import dimension
import linkage


LITERAL = re.compile(r"([+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)(?: *mm|(?<!\.)\.mm)?",re.I)
TOKEN = re.compile(r"[^\W\d]\w*")
ENCODING = "mbcs" if sys.platform=="win32" else "utf-8"


def _variables(evidence, source):
    """Independent CSV/JSON inventories are useful for tracing, never proof of writability."""
    receipt = "before" in evidence
    require(receipt != ("rows" in evidence), "Supply one edit readback or a rows inventory")
    if receipt:
        before = evidence["before"]
        require(before.get("features") and before.get("bodies") and before["volume_mm3"]>0
                and evidence.get("passed",True) is True, "Incomplete or failed edit readback")
        raw = before["variables"]
        require(isinstance(raw,dict), "Missing variable readback")
        items = list(raw.items())
    else:
        require(isinstance(evidence["rows"],list),"Expected variable rows")
        items = [(row["name"],row) for row in evidence["rows"]]
    variables = {}
    for name,row in items:
        require(isinstance(name,str) and name and name.isprintable() and name not in variables,
                "Invalid or duplicate variable name")
        require(row.get("part",source.name)==source.name,"Inventory names a different part")
        value = row["value"]
        expr = row.get("expression")
        require(type(value) in (float,int) and math.isfinite(value) and
                (expr is None or isinstance(expr,str)), "Invalid variable data: "+name)
        literal = LITERAL.fullmatch(expr.strip()) if expr else None
        if not expr:
            direct = expr == ""
        else:
            direct = bool(literal and abs(float(literal[1])-value)<=1e-7)
        sdk = row.get("sdk_type")
        known_type = (sdk==[0,1,1] and all(type(i) is int for i in sdk))
        if expr is None:
            kind="needs_discovery"
        elif literal and not direct:
            kind="inconsistent_literal"
        elif not direct:
            kind="expression"
        elif not receipt:
            kind="needs_discovery"
        elif row.get("editable_mm") is False or (sdk is not None and not known_type):
            kind="not_writable_mm"
        elif row.get("editable_mm") is True and known_type:
            kind="verified_driver"
        else:
            kind="needs_discovery"
        variables[name]=dict(value=value,expression=expr,kind=kind,
                             sdk_type=sdk if receipt else None,dependencies=[])
    return receipt,variables


def _dependencies(variables):
    """Use exact identifier tokens, never substring searches or script evaluation."""
    followers, parsed = defaultdict(set), {}
    for key,var in variables.items():
        if var["kind"]!="expression":
            continue
        expr=var["expression"]
        try:
            node,refs=linkage._parse(expr)
            # Avoid assuming that ZW3D uses the same functions and operator semantics.
            if all(isinstance(t,(ast.Name,ast.Constant,ast.Load,ast.BinOp,ast.UnaryOp,ast.UAdd,
                                 ast.USub,ast.Add,ast.Sub,ast.Mult,ast.Div)) for t in ast.walk(node)):
                parsed[key]=node
        except ValueError:
            refs=set(TOKEN.findall(expr))
        # Even an unsupported formula may mention another known driver.
        refs |= set(TOKEN.findall(expr)) & variables.keys()
        var["dependencies"]=sorted(refs & variables.keys())
        if key not in parsed or refs-variables.keys():
            var["partial_trace"]=True
            parsed.pop(key,None)
        for name in var["dependencies"]:
            followers[name].add(key)
    return followers,parsed


def _trace(variables, changes):
    followers,parsed=_dependencies(variables)
    queue=deque(changes)
    seen=set(changes)
    order=[]
    while queue:
        for child in sorted(followers[queue.popleft()]):
            if child not in seen:
                seen.add(child)
                order.append(child)
                queue.append(child)
    old={k:r["value"] for k,r in variables.items()}
    values=dict(old,**changes)
    pending=set(order)
    estimates={}
    # Do not project through a cycle, an unsupported expression or a failed back-check.
    counts={k:len(set(variables[k]["dependencies"]) & pending) for k in order}
    queue=deque(k for k in order if not counts[k])
    while queue:
        key=queue.popleft()
        if key not in parsed:
            continue
        node=parsed[key]
        try:
            original=linkage._calc(node,old)
            if not math.isclose(original,old[key],abs_tol=1e-7,rel_tol=1e-9):
                continue
            value=linkage._calc(node,values)
        except (ArithmeticError,KeyError,ValueError,TypeError):
            continue
        estimates[key]=dict(before=old[key],predicted=value)
        values[key]=value
        pending.remove(key)
        for child in followers[key] & pending:
            counts[child]-=1
            if not counts[child]:
                queue.append(child)
    return order,estimates,sorted(pending)


def _instances(items,source):
    require(isinstance(items,list),"Instances must be a list")
    result=[]
    seen=set()
    for item in items:
        if isinstance(item,dict):
            ident=item["id"]
            match=item["part"]==source.name
        else:
            ident=item
            match=True
        require((type(ident) is int or (isinstance(ident,str) and ident.strip())) and
                str(ident) not in seen,"Invalid or repeated instance path")
        seen.add(str(ident))
        if match:
            result.append(ident)
    return result


def plan(evidence,request,base=Path(".")):
    """Return a report and optional recipe. The source is relative to the request JSON."""
    require({"source","name","set_mm"} <= request.keys() <=
            {"source","name","set_mm","instances","expect_span_mm","expect_volume_mm3","preserve_name"},
            "Use source, name, set_mm and optional instances or independent expectations")
    source=Path(base)/request["source"]
    require(not source.is_symlink() and source.is_file() and source.stat().st_size
            and source.suffix.casefold()==".z3prt","Expected an existing standalone .Z3PRT")
    source=source.resolve(strict=True)
    require(source.name.isprintable() and len(source.name.encode(ENCODING))<=120,"Unsupported source name")
    fingerprint=digest(source)
    require(fingerprint==evidence["source_sha256"],"Readback belongs to a different part revision")
    receipt,variables=_variables(evidence,source)
    name=request["name"]
    keep=request.get("preserve_name",False)
    require(type(keep) is bool and isinstance(name,str) and re.fullmatch(r"[\w-]{1,40}",name)
            and not re.fullmatch(r"(?i)CON|PRN|AUX|NUL|(?:COM|LPT)[1-9]",name)
            and (name==source.stem if keep else name.casefold()!=source.stem.casefold())
            and len(name.encode(ENCODING))<=100,"Use a new name or explicitly preserve the original name")
    targets=request["set_mm"]
    require(isinstance(targets,dict) and 0<len(targets)<=64,"Specify 1 to 64 length targets")
    requested,changes={},{}
    for key,x in targets.items():
        require(TOKEN.fullmatch(key) and len(key)<=31 and len(key.encode(ENCODING))<=31,
                "Invalid variable name: "+key)
        value=dimension(x)
        var=variables.get(key,{})
        kind=var.get("kind","unknown_variable")
        requested[key]=dict(before=var.get("value"),target_mm=value,kind=kind)
        if kind in ("verified_driver","needs_discovery") and abs(var["value"]-value)>1e-7:
            changes[key]=value
    kinds={r["kind"] for r in requested.values()}
    if kinds-{"verified_driver","needs_discovery"}:
        status="blocked"
    elif "needs_discovery" in kinds:
        status="needs_discovery"
    elif not changes:
        status="unchanged"
    else:
        status="ready"
    order,estimates,pending=_trace(variables,changes if status!="blocked" else {})
    instances=_instances(request.get("instances",[]),source)
    report=dict(status=status,source_file=source.name,source_sha256=fingerprint,
                evidence_kind="edit_readback" if receipt else "inventory",requested=requested,
                affected_variables=order,predictions=estimates,unprojected_variables=pending,
                variables=variables,affected_instances=instances if changes and status!="blocked" else [],
                instance_scope="provided_only" if instances else "unknown",
                geometry_verified=False,assembly_verified=False,new_cad_sessions=0)
    recipe=dict(source=str(source),source_sha256=fingerprint)
    if status=="ready":
        recipe.update(name=name,set_mm=changes)
        if keep:recipe["preserve_name"]=True
        if "expect_span_mm" in request:
            span=request["expect_span_mm"]
            require(isinstance(span,list) and len(span)==3,"Expected X/Y/Z spans")
            recipe["expect_span_mm"]=[dimension(x) for x in span]
        if "expect_volume_mm3" in request:
            value=request["expect_volume_mm3"]
            require(type(value) in (int,float) and math.isfinite(value) and value>0,"Invalid volume")
            recipe["expect_volume_mm3"]=value
    return report,recipe if status in ("ready","needs_discovery") else None


def _read(path):
    def unique(pairs):
        result=dict(pairs)
        require(len(result)==len(pairs),"Duplicate key: "+path.name)
        return result
    raw=path.read_bytes()
    return json.loads(raw.decode("utf-8-sig"),object_pairs_hook=unique),hashlib.sha256(raw).hexdigest()


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("evidence",type=Path)
    p.add_argument("request",type=Path)
    p.add_argument("--out",type=Path,required=True)
    args=p.parse_args(argv)
    try:
        out=args.out.absolute()
        require(not out.exists() and out.resolve()==out,"Use a new output directory")
        evidence,eh=_read(args.evidence)
        request,rh=_read(args.request)
        report,recipe=plan(evidence,request,args.request.resolve(strict=True).parent)
        report.update(evidence_sha256=eh,request_sha256=rh)
        results={"plan.json":report}
        if recipe:
            results["edit.json" if report["status"]=="ready" else "discovery.json"]=recipe
        text={k:json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False) for k,v in results.items()}
        out.mkdir(parents=True,exist_ok=False)
        for key,value in text.items():
            with (out/key).open("x",encoding="utf-8") as f:
                f.write(value+"\n")
    except (TypeError,LookupError,ValueError,ArithmeticError,AttributeError,OSError) as e:
        print("Invalid edit plan:",e,file=sys.stderr)
        return 1
    print(report["status"],len(report["affected_variables"]),"dependent variables,",
          len(report["affected_instances"]),"known instances.",out/"plan.json")
    return 0 if report["status"]=="ready" else 2


if __name__=="__main__":
    raise SystemExit(main())
