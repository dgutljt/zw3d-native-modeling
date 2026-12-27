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
    # Require both counts for an implicit rebuild.
    if re.search(r"(?:[0-9一二三四五六七八九十])个?(?:通孔|孔)改", text):
        doc["rings"]=[dict(name="孔圈",count="holeCount")]
        doc["parameters"]={**doc["parameters"],"holeCount":v["holeCount"]}
    require(not re.search(r"[\d.]\s+[\d.]", text), "尺寸数字中不可夹空格")
    changes, guards = cn.parse(doc, text)
    for name, follow in guards.items():
        if name=="沉孔" and follow and "holeCount" in changes and changes["holeCount"]!=v["holeCount"]:
            continue
        key = cn._key(doc, name, ())
        changed = key in changes and changes[key] != doc["parameters"][key]
        require(changed == follow, "联动或保持要求未满足 " + name)
    fields = ",".join(k + "=" + format(x, ".3f").rstrip("0").rstrip(".")
                      for k, x in changes.items())
    topology="holeCount" in changes and changes["holeCount"]!=v["holeCount"]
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
