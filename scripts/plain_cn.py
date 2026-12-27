"""Translate a single explicit Chinese request into quick.py arguments, entirely offline."""
from decimal import Decimal
import re

import turned


_NAME = r"\w[\w-]{0,119}"
_NUM = r"(?:[0-9]{1,10}(?:\.[0-9]{1,10})?|\.[0-9]{1,10})"
_UNITS = {"mm": "1", "毫米": "1", "cm": "10", "厘米": "10", "公分": "10", "m": "1000", "米": "1000",
          "um": ".001", "μm": ".001", "微米": ".001", "in": "25.4", "英寸": "25.4"}
_UNIT = r"(?:" + "|".join(_UNITS) + r")"
_SIZE = rf"{_NUM}\s*{_UNIT}?"
_PHI = r"[ΦφØø⌀]?"
_CN = str.maketrans("，、；：＝．０１２３４５６７８９", ",,,:=.0123456789")
_ACTION = r"(?:修改成|修改为|改成|改为|改到|改至|设为|设成|调整为|调整到|调至|调到|调为|设置为|设置成|=)"
_TURN = r"(?:新建|创建|生成|制作|做|建|画)(?:一个|个|一根|一只)?\s*"
_KIND = r"(?:实心|空心)?(?:阶梯轴套|阶梯轴|阶梯套筒|轴套|套筒|垫环|隔套|轴)"
_LABEL = r"(?:命名为|名称为|名称|名为|取名为|取名|叫做|叫)"


def _mm(raw, default="mm"):
    match = re.fullmatch(rf"({_NUM})\s*({_UNIT})?", raw.strip(), re.I)
    if not match:
        raise ValueError("请给出明确的正尺寸，例如 12.5毫米")
    value = Decimal(match[1]) * Decimal(_UNITS[(match[2] or default).casefold()])
    if not 0 < value <= 100000 or value != round(value, 3):
        raise ValueError("换算后须为正数，不超过 100000 mm，最多三位小数")
    return format(value.normalize(), "f")


def _identifier(name):
    name = name.strip()
    if not re.fullmatch(_NAME, name) or name.endswith("-"):
        raise ValueError("请用零件短名或参数名，路径和选项请另行指定")
    return name


def _show(text):
    verb = re.match(r"(?:查看|查询|查找|查查|查|看看|看|列出|显示|读取)(?:一下|下)?\s*", text)
    if verb:
        text = text[verb.end():]
    question=re.search(r"(?:是|为)?多少(?:毫米)?$",text)
    if question:
        text=text[:question.start()]
    if verb or question:
        field=re.fullmatch(rf"({_NAME})\s*(?:的|\.)\s*({_NAME})",text)
        if field and not re.search(r"尺寸|参数|变量|可改|哪些|能改|修改",field[2]):
            if re.search(r"和|以及|改为|改到|改成|设为|修改|增加|减少",text):
                raise ValueError("单项查询请指明一个零件的一项尺寸")
            return ["--show",_identifier(field[1]),"--param",_identifier(field[2])]
        if question:
            raise ValueError("请写清零件与尺寸，例如“主壳的主腔半径是多少”")
    query = re.search(r"(?:有)?哪些(?:尺寸|参数|变量)(?:能改|可以改|可改|能调整|可以修改)$", text)
    if not query and not verb:
        return None
    if query:
        text = text[:query.start()].removesuffix("的")
    else:
        text = re.sub(r"(?:的)?(?:可以修改|可修改|可以改|可改|可调|能改)?(?:的)?(?:尺寸参数|参数|尺寸|变量|参)$", "", text)
    if re.search(_ACTION, text) or "." in text:
        raise ValueError("查参与改值请分开说明")
    names = re.split(r"\s*(?:,|以及|和|及)\s*|\s+", text.strip()) if text.strip() else []
    return ["--show", *(_identifier(n) for n in names)]


def _target(lhs, aliases):
    lhs = re.sub(r"^(?:再|并)?(?:把|将)?\s*", "", lhs.strip())
    if re.search(r"从|原值|原来|原为|目前|变为|增加|减少|加大|缩小|变大|减小|改为|改成|改到|设为|同时|分别|和|以及", lhs):
        raise ValueError("请按单个参数给出目标值。含原值或增减量时请先核对原值")
    fields = re.split(r"\s*(?:的|\.)\s*|\s+", lhs)
    if len(fields) == 2:
        return tuple(map(_identifier, fields))
    if len(fields) != 1:
        raise ValueError("请写成 零件的参数 或 零件.参数")
    if aliases:
        parts, drivers = aliases
        # Glued names are split only if the project defines the entire pair.
        candidates = [(part, key) for part, stem in parts.items()
                      for key in drivers.get(stem.casefold(), {})
                      if (part+key).casefold() == lhs.casefold()]
        if len(candidates) > 1:
            raise ValueError("项目别名有多种拆法，请用“的”分开零件与参数")
        if candidates:
            return tuple(map(_identifier, candidates[0]))
    return "", _identifier(lhs)


def _hint(text, default):
    """Give an entry point only after the ordinary sentence parser has failed."""
    if re.search(r"[圆方矩]形?转[圆方矩]|过渡接头|(?:入口|进口).*出口|出口.*(?:入口|进口)", text):
        return '接头需入口、出口、长度、壁厚。例：--hybrid --say "入口160×100，出口直径90，长180，壁厚3"'
    if re.search(r"局部[(（]|(?:顶面|底面|端面|斜面|面上).*(?:通孔|盲孔|凸台|槽|倒角|圆角)", text):
        return '追加请用 --on 单件 --do "面、位置及尺寸"。示例见 --append -h'
    return default


def _edit(text, aliases):
    changes, seen, parts = [], set(), set()
    for clause in re.split(r",|(?<=[0-9mM米寸分])\s*(?:然后|并且|并|和)", text):
        change = re.fullmatch(rf"(.+?)\s*{_ACTION}\s*{_PHI}\s*({_SIZE})", clause.strip(), re.I)
        if not change:
            raise ValueError(_hint(text, "请给完整的目标尺寸，例如“侧板的孔径改到42毫米”"))
        part, key = _target(change[1], aliases)
        if part:
            parts.add(part)
        elif len(parts) == 1:
            part = next(iter(parts))
        elif parts:
            raise ValueError("涉及多个零件，请指明每个参数所属的零件")
        target = f"{part}.{key}" if part else key
        if target.casefold() in seen:
            raise ValueError("重复指定 " + target)
        seen.add(target.casefold())
        changes.append(target + "=" + _mm(change[2]))
    if parts and "." not in changes[0].partition("=")[0]:
        raise ValueError("请明确第一项的零件名")
    return changes


def _segment(clause, default):
    od = rf"(?:外径|直径)\s*(?:为|=|:)?\s*{_PHI}\s*({_SIZE})"
    length = rf"(?:长度|段长|长|厚度|厚)\s*(?:为|=|:)?\s*({_SIZE})"
    pair = re.fullmatch(rf"(?:外径|直径)?\s*{_PHI}\s*({_SIZE})\s*[x×]\s*({_SIZE})", clause, re.I)
    if not pair:
        pair = re.fullmatch(od + r"\s*" + length, clause, re.I)
    if pair:
        d, w = pair.groups()
    else:
        pair = re.fullmatch(length + r"\s*" + od, clause, re.I)
        if not pair:
            raise ValueError("每段请给齐外径和长度，例如“外径32长18”或“32×18”")
        w, d = pair.groups()
    if default == "mm" and re.search(r"[x×]", clause, re.I):
        units = [re.search(_UNIT + "$", x.strip(), re.I) for x in (d, w)]
        if any(u and u[0].lower() not in ("毫米", "mm") for u in units) and not all(units):
            raise ValueError("请分别写清外径和段长的单位")
    return _mm(d, default), _mm(w, default)


def _turn(text):
    text = re.sub(_TURN, "", text, count=1)
    prefix = re.match(rf"{_LABEL}\s*({_NAME}?)\s*的(?={_KIND})", text)
    if prefix:
        text = text[prefix.end():]
    kind = re.match(_KIND, text)
    if not kind:
        raise ValueError(_hint(text, "回转件请指明轴、轴套或套筒。其他新建方式见 --index"))
    body = text[kind.end():].strip(" ,:")
    opts = {"name": prefix[1]} if prefix else {}
    sections = []
    # A comma between the two dimensions belongs to the same section.
    body = re.sub(r",\s*(?=长度|段长|长|厚度|厚)", " ", body)
    for clause in map(str.strip, body.split(",")):
        match = re.fullmatch(rf"({_LABEL}|材质|材料|通孔直径|通孔|内径|单位)\s*(?:为|是|:|=)?\s*(.+)", clause)
        if match:
            label, val = match.groups()
            key = ("material" if label in ("材质", "材料") else "unit" if label == "单位"
                   else "bore" if label in ("通孔直径", "通孔", "内径") else "name")
            if key in opts:
                raise ValueError("名称、材料、通孔或单位出现多次")
            opts[key] = val.strip()
        else:
            sections.append(clause)
    name = _identifier(opts.get("name", kind[0]))
    material = opts.get("material", "待定")
    if not re.fullmatch(r"\w[\w #\-]{0,39}", material) or re.search(
            r"外径|通孔|内径|长度|命名|材料|材质|开孔|倒角|圆角|键槽|[0-9]段|执行|导出|生成|半径|直径", material + " " + name):
        raise ValueError("请用逗号将名称、材料和其他工序分开，特殊工序请单独描述")
    unit = opts.get("unit", "mm").casefold()
    if unit not in _UNITS:
        raise ValueError("请使用明确的长度单位")
    if ("套" in kind[0] or "环" in kind[0] or "空心" in kind[0]) and "bore" not in opts:
        raise ValueError("请给出通孔直径")
    if "实心" in kind[0] and "bore" in opts:
        raise ValueError("实心轴与通孔要求矛盾")
    bore = _mm(re.sub(r"^[ΦφØø⌀]\s*", "", opts["bore"]), unit) if "bore" in opts else "0"
    pairs = []
    for n, section in enumerate(sections, 1):
        ordinal = re.match(r"第([一二三四五六七八九十]|\d+)段\s*:?\s*", section)
        if ordinal:
            value = int(ordinal[1]) if ordinal[1].isdigit() else "〇一二三四五六七八九十".index(ordinal[1])
            if value != n:
                raise ValueError("请按建模顺序连续给出每一段")
            section = section[ordinal.end():]
        pairs.append(_segment(section, unit))
    if not pairs or ("阶梯" in kind[0] and len(pairs) < 2):
        raise ValueError("请给齐各段的外径与长度")
    turned.plan(dict(name=name, material=material, bore_mm=float(bore),
                     segments=[dict(od_mm=float(d), length_mm=float(w)) for d, w in pairs]))
    return (["--turn", name, *(d+"x"+w for d, w in pairs)]
            + (["--bore", bore] if "bore" in opts else [])
            + (["--material", material] if "material" in opts else []))


def parse(text, aliases=None):
    """Parse one sentence. Optional aliases is the (parts, drivers) pair from quick._aliases."""
    if not isinstance(text, str) or not text.strip() or len(text) > 2048:
        raise ValueError("请提供一句简短的建模要求")
    text = text.translate(_CN).strip().rstrip("。！!").strip()
    if "--" in text or re.search(r"[/\\$\x60@|&<>;\n\r\x00]", text):
        raise ValueError("请只提供零件名和尺寸，文件路径与运行选项另行指定")
    if re.search(r"不改|别改|不要|禁止|取消|暂不|改不改|能否|能不能|大概|左右|约为|或者|还是|至少|至多|不超过|小于|大于|如果|是否", text):
        raise ValueError("目标或执行意图不明确，请给出唯一目标值")
    text = re.sub(r"^(?:麻烦|请)?(?:帮我|给我|替我)?\s*", "", text)
    if re.match(_TURN, text):
        return {"mode": "turn", "argv": _turn(text)}
    show = _show(text.rstrip("？?"))
    if show is not None:
        return {"mode": "show", "argv": show}
    return {"mode": "edit", "argv": _edit(text, aliases)}
