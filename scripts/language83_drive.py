"""Read drive83 receipts and express edits as explicit millimetre assignments."""
import json
from pathlib import Path
import re

from assembly import digest, require
import design_cn as cn


_LABELS = {
    "中心孔直径": "centerD", "中心孔径": "centerD", "盘厚": "plateT", "圆盘厚度": "plateT",
    "外径": "outerD", "圆盘直径": "outerD", "凸台直径": "hubD", "凸台高度": "hubH",
    "凸台高": "hubH", "孔圈直径": "pcd", "分度圆直径": "pcd", "分度圆": "pcd",
    "通孔直径": "holeD", "分布孔直径": "holeD", "沉孔直径": "cboreD",
    "沉孔深度": "cboreDepth", "沉孔深": "cboreDepth",
    "外缘倒角": "rimC", "凸台倒角": "hubC", "中心孔倒角": "boreC",
}


def _record(root):
    # The downstream command validates manufacturability and the saved native
    # geometry. Bind relative edits to confirmed nominal values, not trials.
    try:
        data = json.loads((root / "verified.json").read_text("utf-8-sig"))
        require(data["drive83"] == 1 and data["passed"] is True and data["reopened"] is True
                and data["profile"] in ("compact", "adapter") and len(data["parts"]) == 1,
                "请使用已重开通过的参数盘作业")
        name, part = next(iter(data["parts"].items()))
        leaf = name + ".Z3PRT"
        path = root / "pack" / leaf
        require(Path(leaf).name == leaf and ":" not in leaf and not path.is_symlink()
                and digest(path) == data["files_sha256"][leaf], "参数盘原件已变化，请核对上轮版本")
        v, nominal = data["values"], part["nominal"]
        drivers = data["requested_mm"]
        measured = nominal["drivers_mm"]
        require(set(drivers) == set(measured) == set(v) - {"holeCount", "angleDeg"}
                and all(type(x) in (float, int) and v[k] == x and abs(x - measured[k]) <= 1e-7
                        for k, x in drivers.items())
                and nominal["hole_count"] == v["holeCount"], "参数盘驱动与上轮回读不一致")
        labels = dict(_LABELS)
        prefix = "hub" if data["profile"] == "compact" else "pilot"
        labels.update(止口直径=prefix+"D", 止口高度=prefix+"H")
        doc = dict(model={"name": name}, parameters=drivers,
                   labels={s: k for s, k in labels.items() if k in drivers})
        return doc, v
    except (OSError, KeyError, AttributeError, TypeError, StopIteration) as exc:
        raise ValueError("请核对参数盘作业的 verified.json 和 pack") from exc


def rewrite(root: Path, text: str) -> list[str]:
    doc, v = _record(root)
    return assignments(root, doc, v, text)


def assignments(root, doc, v, text):
    """Resolve a phrase against explicit nominal values during a batch preview."""
    doc = dict(doc)
    require(not re.search(r"[\d.]\s+[\d.]", text), "尺寸数字中不可夹空格")
    # Preserve both counts: the ordinary ring parser checks the old one.
    n = r"([0-9]{1,3}|[一二三四五六七八九十])"
    text = "，".join(cn.clauses(text))
    text = re.sub(r"(^|，)((?:请)?(?:把|将)?)(?:安装孔|通孔|孔圈)(?:的)?(?:数量|个数|孔数)?从"
                  +n+r"(?:个孔?|孔)?(?:改为|改成|改到|调整为)"+n+r"(?:个孔?|孔)?(?=，|$)",
                  r"\1\2\3孔改为\4孔", text)
    text = re.sub(r"(^|，)(沉孔(?:个数|数量)?)同步(?:调整)?(?=，|$)",r"\1\2跟随",text)
    # Require both counts for an implicit rebuild.
    if re.search(r"(?:[0-9一二三四五六七八九十])个?(?:通孔|孔)改", text):
        doc["rings"]=[dict(name="孔圈",count="holeCount")]
        doc["parameters"]={**doc["parameters"],"holeCount":v["holeCount"]}
    changes, guards = cn.parse(doc, text)
    changed = {k for k,x in changes.items() if x != doc["parameters"][k]}
    topology = "holeCount" in changed
    # A single patterned cut creates both diameters. A whole counterbore
    # guard cannot be reduced to a lock on cboreD by the parameter aliases.
    layout = bool(changed & {"holeCount", "pcd", "angleDeg"})
    sizes = {"沉孔":{"cboreD","cboreDepth"}, "通孔":{"holeD"}, "孔圈":{"pcd"}}
    for name, follow in guards.items():
        guard = name.removesuffix("保持").replace("的","")
        feature = guard.removesuffix("尺寸")
        if feature in sizes:
            whole = feature == guard
            require(follow or not (whole and layout),
                    f"孔数或孔位将联动{feature}。请明确是“{feature}尺寸不动”还是保留原孔位和数量")
            moved = (whole and layout) or bool(changed & sizes[feature])
        elif guard in ("沉孔数","沉孔数量","沉孔个数","沉孔孔数","通孔数","通孔数量","通孔个数"):
            require(follow or not topology, "通孔与沉孔共用阵列，无法单独保留孔数。请确认是否同步改孔数")
            moved = topology
        elif guard in ("沉孔位置","沉孔孔位","通孔位置","通孔孔位","孔位"):
            moved = layout
        else:
            moved = cn._key(doc, name, ()) in changed
        require(moved == follow, "联动或保持要求未满足 " + name)
    fields = ",".join(k + "=" + format(x, ".3f").rstrip("0").rstrip(".")
                      for k, x in changes.items())
    return ["--parametric", "--next", str(root), "--set", fields]+(["--rebuild"] if topology else [])


def describe(root: Path, focus: str = "") -> str:
    doc, v = _record(root)
    name = doc["model"]["name"]
    if focus in ("", "*", "结构", "全部", "孔圈", "孔组", "孔", "阵列", "沉孔"):
        ring = (f"孔圈 PCD{v['pcd']:g}，{v['holeCount']:g}×Ø{v['holeD']:g}，"
                f"沉孔 Ø{v['cboreD']:g} 深 {v['cboreDepth']:g}")
        if focus in ("", "*", "结构", "全部"):
            ring = (f"外径 {v['outerD']:g}，盘厚 {v['plateT']:g}，中心孔 Ø{v['centerD']:g}，"
                    f"凸台 Ø{v['hubD']:g}×{v['hubH']:g}，" + ring)
        return f"{name}（mm）| " + ring
    key = cn._key(doc, focus, ())
    return f"{name} | {cn.label(doc, key)}({key})={v[key]:g} mm"
