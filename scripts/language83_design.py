"""Short bracket edits and a read-only index of the verified design record."""
from pathlib import Path
import re

import design
import design_cn as cn
from assembly import require
from plain_cn import _NUM, _UNIT


_MOUNT = r"(?:安装孔|四角孔|地脚孔)"
_KEEP = re.compile(
    rf"(保持|保留|锁定|别动|不改)?({_MOUNT})(?:的)?(位置|孔位|直径|孔径)?"
    r"((?:保持|维持)?(?:不动|不变|原样|原位)|别动|不改动|不改|照旧|不移动)?"
)
_SHORT = re.compile(
    rf"((?:斜耳)?倾角|耳孔(?:的?(?:直径|孔径))?|{_MOUNT}(?:的?(?:直径|孔径))?)"
    rf"(?:调为|调整到|调到|设为|设成|改到|改至|改成|改为|改|=|到|至)?"
    rf"([DdØφΦ⌀]?)({_NUM}(?:{_UNIT}|度|°)?)"
)
_POSITION = "安装孔位置"
_DIAMETER = "安装孔直径"


def _mount_index(doc):
    """Require the position and diameter guards to point at the same hole group."""
    routes = doc.get("features", {}).get(_POSITION, [])
    if len(routes) != 1 or routes[0][1:] != ["centers"]:
        return None
    index = routes[0][0]
    op = doc["model"]["operations"][index]
    key = doc["labels"].get(_DIAMETER)
    if key and op["kind"] == "hole_group" and op["d"] == "=" + key:
        return index
    return None


def _check_alias(doc, name, target):
    """A short form may not shadow an explicitly named, different parameter."""
    labels = doc["labels"]
    base = re.sub(r"的?(?:直径|孔径)$", "", name)
    for key in (name, base, base + "直径", base + "孔径"):
        if key in labels:
            require(labels[key] == labels.get(target), f"{name} 与设计表中的 {target} 有歧义")


def _expand(doc, part):
    line = re.sub(r"^(?:请)?(?:帮我)?(?:继续)?(?:再把|把|将)?", "", part)
    for name in sorted([doc["model"]["name"], *doc.get("aliases", [])], key=len, reverse=True):
        if line.startswith(name):
            line = line[len(name):].removeprefix("的")
            break
    keep = _KEEP.fullmatch(line)
    if keep and (keep[1] or keep[4]):
        _check_alias(doc, keep[2], _DIAMETER)
        if keep[3] in ("直径", "孔径"):
            require(keep[4] not in ("原位", "保持原位", "维持原位", "不移动"), "请明确要保留孔位还是直径")
            require(_DIAMETER in doc["labels"], "未找到安装孔直径")
            return [_DIAMETER + "不变"]
        if keep[3] or (keep[4] or "").endswith(("原位", "不移动")):
            require(_POSITION in doc.get("features", {}), "未找到安装孔位置绑定")
            return [_POSITION + "不动"]
        require(_mount_index(doc) is not None, "请核对安装孔位置和直径在设计表中的绑定")
        return [_POSITION + "不动", _DIAMETER + "不变"]

    edit = _SHORT.fullmatch(line)
    if not edit:
        return [part]  # Retain other clauses for the original parser and its checks.
    name, mark, value = edit.groups()
    if name.endswith("倾角"):
        require(not mark, "倾角不能使用直径符号")
        key = "倾角"
    elif name.startswith("耳孔"):
        key = "耳孔直径"
    else:
        require(_mount_index(doc) is not None, "未找到明确的安装孔直径绑定")
        key = _DIAMETER
    _check_alias(doc, name, key)
    return [key + "改为" + value]


def expand(doc, text: str) -> str:
    """Use the same bracket aliases for a planned design and a verified job."""
    if not ({"倾角", "耳孔直径"} <= doc["labels"].keys()
            and re.search(r"倾角|耳孔|" + _MOUNT, text)):
        return text
    parts = cn.clauses(text)
    result = [clause for part in parts for clause in _expand(doc, part)]
    return text if result == parts else "，".join(result)


def rewrite(root: Path, text: str) -> list[str] | None:
    if not re.search(r"倾角|耳孔|" + _MOUNT, text):
        return None
    doc, _, _, previous = design.load_previous(root)
    words = expand(doc, text)
    if words == text:
        return None
    # Re-evaluate linked formulas, including indirect movement through plate size.
    design.revise(doc, words, previous)
    return ["--next", str(root), "--say", words]


def describe(root: Path, focus: str = "") -> str:
    doc, _, generation, _ = design.load_previous(root)
    spec = design.resolve(doc)
    labels = doc["labels"]
    overview = focus in ("", "结构", "全部", "*")
    additions = []
    if "webCount" in doc["parameters"] or "mountL" in doc["parameters"]:
        from bracket85 import describe as bracket_summary
        additions = bracket_summary(doc, spec, "" if overview else focus)
        if additions and not overview:
            return f"{spec['name']}  " + "，".join(additions) + " mm"
    index = _mount_index(doc)
    mount = ""
    if index is not None:
        op = spec["operations"][index]
        points = op["centers"]
        mount = f"安装孔 {len(points)}×Ø{op['d']:g} mm"
        if re.fullmatch(_MOUNT + r"(?:位置|直径|孔径|孔位)?", focus):
            xy = "、".join(f"({x:g},{y:g})" for x, y in points[:8])
            return f"{spec['name']}  {mount}，设计孔心 XY {xy}" + (" …" if len(points) > 8 else "") + " mm"
    if overview and {"倾角", "耳孔直径"} <= labels.keys():
        params = doc["parameters"]
        notes = [f"倾角 {params[labels['倾角']]:g}°", f"耳孔 Ø{params[labels['耳孔直径']]:g} mm"]
        if mount:
            notes.append(mount)
        if "双筋" in doc.get("features", {}):
            notes.append("双筋")
        notes.extend(additions)
        if "底板厚度" in labels:
            notes.append(f"底板厚度 {params[labels['底板厚度']]:g} mm")
        return f"{spec['name']} 第{generation}轮设计  " + "，".join(notes)
    query = {"双筋": "筋", "斜耳": "耳"}.get(focus, focus)
    return design.summarize(doc, spec, generation, None if overview else query)
