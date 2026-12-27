"""Export a current, reproducible profile only when its geometry and bindings agree."""
import math
import re


NOTE = "仅重建当前几何，名称为轮廓板，材料待定，不恢复设计历史。"


def _matches(source, rebuilt, params):
    """Only workplane re-normalization permits round-off. Local dimensions are exact."""
    if source.keys()!=rebuilt.keys() or any(source[k]!=rebuilt[k] for k in ("name","material")):
        return False
    ops = source["operations"]
    if len(ops)!=len(rebuilt["operations"]):
        return False
    pockets = 0
    for old,new in zip(ops,rebuilt["operations"]):
        check = dict(new)
        for key in ("origin","normal","x_axis"):
            a,b = old[key],new[key]
            if key=="origin" and new.get("profile_cut")=="pocket":
                # Check the floor against the original, already checked frame.
                # Its unit normal may round differently on export. Never accept a
                # literal floor or another expression in place of its live binding.
                pockets += 1
                depth = f"pocket{pockets}D"
                frame = zip(ops[0]["origin"],ops[0]["normal"])
                if isinstance(b[0],str):
                    if a!=[f"={p!r}+({d!r})*(profileT-{depth})" for p,d in frame]:
                        return False
                    check[key] = a
                    continue
                b = [p+d*(ops[0]["length"]-params[depth]) for p,d in frame]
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
    if len(params)>1024 or any(type(p) not in (int,float) or not math.isfinite(p) for p in params.values()):
        return None
    import compact_model
    from import_profile95 import _phrase, _loop, _slot
    from import_recess97 import _hole, _pocket
    import point90

    n,u = base["normal"],base["x_axis"]
    v = [n[1]*u[2]-n[2]*u[1],n[2]*u[0]-n[0]*u[2],n[0]*u[1]-n[1]*u[0]]
    clauses = [_phrase(dict(origin=base["origin"],normal=n,u=u,v=v,outer=base["points"],
                            thickness=base["length"],holes=[],windows=[]))]
    # Preserve the original operation order, including interleaved holes and loops.
    # Never reclassify a drawn window or use a cutter's overtravel as the depth.
    slots = pockets = windows = 0
    for op in cuts:
        if op["kind"]=="plane_holes" and len(op["centers"])==1:
            hole = dict(center=op["centers"][0],d=op["d"])
            if "counterbore" in op:
                hole["counterbore"] = op["counterbore"]
            clauses.append(_hole(hole))
        elif op["kind"]!="plane_extrude" or op.get("cut") is not True:
            return None
        elif op.get("profile_cut")=="window":
            windows += 1
            clauses.append("开窗"+_loop(op["points"],f"窗{windows}"))
        elif op.get("profile_cut")=="pocket":
            pockets += 1
            clauses.append(_pocket(op["points"],params[f"pocket{pockets}D"]))
        elif "profile_cut" not in op:
            slots += 1
            key = f"slot{slots}"
            if key+"D" in params:
                return None
            clauses.append(_slot([params[key+"U"],params[key+"V"]],
                                 params[key+"L"],params[key+"W"],params[key+"_deg"]))
        else:
            return None
    text = ";".join(clauses)
    if len(text)>4096:
        return None
    specs,fresh = compact_model._compile(text)
    # The seed uses fixed metadata. Never interpolate an original name or material.
    props = dict(name=spec["name"],material=spec["material"])
    if not _matches(spec,dict(specs[0],**props),params):
        return None
    # Replay only the standard per-point bindings at their current positions.
    # A different formula, shared driver, grid or additional feature fails comparison.
    targets = [s[:-1] for s in doc["labels"] if re.fullmatch(point90.TARGET+"U",s)]
    for start in range(0,len(targets),24):
        fresh = point90.bind(fresh,"，".join(targets[start:start+24]))
    for role,label,count in (("W","窗",windows),("P","腔",pockets)):
        for i in range(1,count+1):
            for axis in "UV":
                key = f"loopShift{role}{i}{axis}"
                if key in params:
                    fresh["parameters"][key] = params[key]
                    fresh["labels"][f"{label}{i}累计位移{axis}"] = key
    model = fresh.pop("model")
    if fresh!={k:v for k,v in doc.items() if k!="model"}:
        return None
    return text if _matches(doc["model"],dict(model,**props),params) else None


def seed(spec, doc):
    """Optional sheet action. Unsupported input must not disrupt the normal drawing."""
    try:
        return _current(spec,doc)
    except (ValueError,TypeError,AttributeError,LookupError,ArithmeticError,RuntimeError):
        return None
