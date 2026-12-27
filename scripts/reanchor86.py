"""Carry an unambiguous reference across a change to the owning design.

Use the verified origin AND the axis, never a diameter match on its own.
The new geometry is independently resolved by the regular append planner.
"""
from copy import deepcopy
import math
import re

from assembly import require


def _collinear(frame, origin, axis, length=None):
    # A rim on either cap can be used. Compare axes without imposing a side.
    scale = math.hypot(*axis)
    if scale < 1.e-10:
        return False
    direction = [x/scale for x in axis]
    parallel = abs(sum(x*y for x,y in zip(direction, frame["normal"])))
    delta = [x-y for x,y in zip(frame["origin"], origin)]
    axial = sum(x*y for x,y in zip(direction, delta))
    lateral = math.hypot(*(x-axial*y for x,y in zip(delta,direction)))
    return (abs(1-parallel) < 1.e-8 and lateral < .0001 and
            (length is None or min(0.,length)-.0001 <= axial <= max(0.,length)+.0001))


def _hole(op):
    if (op.get("kind") == "plane_holes" and op.get("centers") == [[0,0]]
            and all(key in op for key in ("origin","normal","length","d"))):
        return op["d"], (op["origin"],op["normal"],op["length"])
    return None


def _replace(item, diameter, key, field, request_for):
    """Keep a portable, re-parseable command. Only the reference may differ."""
    original = item["say"]
    target = deepcopy(item["request"])
    old = target[key][field]
    if abs(old-diameter) < 1.e-7:
        return
    target[key][field] = diameter
    found = []
    for token in re.finditer(r"\d+(?:\.\d*)?|\.\d+", original):
        if abs(float(token[0])-old) >= 1.e-7:
            continue
        text = original[:token.start()] + str(float(diameter)) + original[token.end():]
        try:
            candidate = request_for(dict(item, say=text))
        except ValueError:
            continue
        if candidate == target:
            found.append(text)
    require(len(found)==1, "参考圆变更无法唯一确认，请重新指定位置")
    item["say"], item["request"] = found[0], target


def _side(frame, location):
    origin, normal, length = location
    direction = [k/math.hypot(*normal) for k in normal]
    t = sum((x-o)*n for x,o,n in zip(frame["origin"],origin,direction))
    positive = sum(x*y for x,y in zip(frame["normal"],direction)) > 0.
    # Keep the same end of the drilling, including its allowance.
    return positive, length-t if positive else t


def design(items, before, after, request_for, document):
    """Identify a single explicitly modelled hole along the measured axis."""
    old_ops, new_ops = before["operations"], after["operations"]
    if len(old_ops) != len(new_ops):
        return 0
    changed = 0
    for item in items:
        rim = (item["request"].get("inclined") or {}).get("rim")
        if rim is None:
            continue
        hits = [(i, info) for i,op in enumerate(old_ops)
                if (info := _hole(op)) and abs(info[0]-rim)<.0001
                and _collinear(item["frame"], *info[1])]
        if not hits:
            continue
        matches = [_hole(new_ops[i]) for i,_ in hits]
        if not any(p and abs(p[0]-rim)>.0001 for p in matches):
            continue
        require(len(hits)==1 and matches[0], "存在多个同轴基准，请重新确认圆边")
        index, (_,old_location) = hits[0]
        ops = document.get("model",{}).get("operations",[])
        diameter, location = matches[0]
        formula = ops[index].get("d") if len(ops)==len(old_ops) else None
        require(isinstance(formula,str) and formula.startswith("=")
                and formula[1:] in document.get("parameters",{}),
                "参考圆未直接绑定单一尺寸，需确认变更后的基准")
        item["_target_side"] = _side(item["frame"],old_location)
        _replace(item,diameter,"inclined","rim",request_for)
        item["_target_axis"] = location
        changed += 1
    return changed


def disk(items, before, after, request_for):
    """The measured center bore belongs to the Z-axis of a drive83 disk."""
    axis = ([0.,0.,0.],[0.,0.,1.])
    changed = 0
    for item in items:
        ref = item["request"].get("datum")
        if (not ref or ref["kind"]!="hole" or abs(ref["d"]-before["centerD"])>.0001
                or abs(before["centerD"]-after["centerD"])<.0001
                or not _collinear(item["frame"],*axis)):
            continue
        _replace(item,after["centerD"],"datum","d",request_for)
        item["_target_axis"] = axis
        changed += 1
    return changed


def confirm(item, measured):
    if "_target_axis" in item:
        require(_collinear(measured, *item["_target_axis"]),
                "新测得的定位轴与设计基准不一致，未在其他圆边上重放")
        if "_target_side" in item:
            actual, offset = _side(measured,item["_target_axis"])
            wanted, allowance = item["_target_side"]
            require(actual == wanted and abs(offset-allowance) <= .0002,
                    "参考圆的端向或轴向位置发生变化，请重新定位")
