"""Export a current, reproducible profile only when its geometry and bindings agree."""
import math
import re


NOTE = "仅重建当前几何，名称为轮廓板，材料待定，不恢复设计历史。"


def _matches(source, rebuilt):
    """Only workplane re-normalization permits round-off. Local dimensions are exact."""
    if source.keys()!=rebuilt.keys() or any(source[k]!=rebuilt[k] for k in ("name","material")):
        return False
    ops = source["operations"]
    if len(ops)!=len(rebuilt["operations"]):
        return False
    for old,new in zip(ops,rebuilt["operations"]):
        check = dict(new)
        for key in ("origin","normal","x_axis"):
            a,b = old[key],new[key]
            if not isinstance(a,list) or len(a)!=3 or any(type(x) not in (int,float) for x in a):
                return False
            if not math.dist(a,b)<=2e-12+max(math.ulp(x) for x in b):
                return False
            check[key] = a
        if check!=old:
            return False
    return True


def _current(spec, doc):
    if doc.get("direct") or doc.get("rings"):
        return None
    if doc["labels"].get("轮廓厚度")!="profileT" or not 1<=len(spec["operations"])<=65:
        return None
    base,*cuts = spec["operations"]
    if base["kind"]!="plane_extrude" or base.get("cut"):
        return None
    params = doc["parameters"]
    holes,windows,slots = [],[],{}
    for op in cuts:
        if op["kind"]=="plane_holes" and len(op["centers"])==1 and not windows and "counterbore" not in op:
            holes.append(dict(center=op["centers"][0],d=op["d"]))
        elif op["kind"]=="plane_extrude" and op.get("cut") is True and op.get("profile_cut")=="window":
            windows.append(op["points"])
        elif op["kind"]=="plane_extrude" and op.get("cut") is True and "profile_cut" not in op:
            # Preserve operation order. Only the exact built-in slot expressions
            # and length check can survive the full document comparison below.
            key = "slot"+str(len(slots)+1)
            if key+"D" in params:
                return None
            windows.append(None)
            slots[len(windows)] = ([params[key+"U"],params[key+"V"]],
                                   params[key+"L"],params[key+"W"],params[key+"_deg"])
        else:
            return None
    if not slots and (doc.get("formulas") or doc.get("checks")):
        return None
    if len(params)>1024 or any(type(p) not in (int,float) or not math.isfinite(p) for p in params.values()):
        return None
    n,u = base["normal"],base["x_axis"]
    v = [n[1]*u[2]-n[2]*u[1],n[2]*u[0]-n[0]*u[2],n[0]*u[1]-n[1]*u[0]]
    import compact_model
    import import_profile95
    import point90
    text = import_profile95._phrase(dict(origin=base["origin"],normal=n,u=u,v=v,outer=base["points"],
                                        thickness=base["length"],holes=holes,windows=windows),
                                   bound_slots=slots)
    specs,fresh = compact_model._compile(text)
    # The seed uses fixed metadata. Never interpolate an original name or material.
    props = dict(name=spec["name"],material=spec["material"])
    if not _matches(spec,dict(specs[0],**props)):
        return None
    # Replay only the standard per-point bindings at their current positions.
    # A different formula, shared driver, grid or additional feature fails comparison.
    targets = [s[:-1] for s in doc["labels"] if re.fullmatch(point90.TARGET+"U",s)]
    for start in range(0,len(targets),24):
        fresh = point90.bind(fresh,"，".join(targets[start:start+24]))
    for i in range(1,len(windows)-len(slots)+1):
        for axis in "UV":
            key = f"loopShiftW{i}{axis}"
            if key in params:
                fresh["parameters"][key] = params[key]
                fresh["labels"][f"窗{i}累计位移{axis}"] = key
    model = fresh.pop("model")
    if fresh!={k:v for k,v in doc.items() if k!="model"}:
        return None
    return text if _matches(doc["model"],dict(model,**props)) else None


def seed(spec, doc):
    """Optional sheet action. Unsupported input must not disrupt the normal drawing."""
    try:
        return _current(spec,doc)
    except (ValueError,TypeError,AttributeError,LookupError,ArithmeticError,RuntimeError):
        return None
