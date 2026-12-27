"""Portable numeric part inputs. A worksheet can include one pending dimension change."""
import re

from assembly import require


_VALUE = r"-?[0-9]{1,5}(?:\.[0-9]{1,6})?"
_POINT = rf"\({_VALUE},{_VALUE}\)"
_SIZE = r"[0-9]{1,5}(?:\.[0-9]{1,3})?"
_SEAT = re.compile(rf"通孔{_POINT}D{_SIZE}沉孔D{_SIZE}深{_SIZE}")
_POCKET = re.compile(rf"凹腔深{_SIZE}{_POINT}(?:(?:弧经{_POINT}至)?{_POINT}){{1,127}}(?:弧经{_POINT})?闭合")


def check(text,*,allow_plate):
    require(isinstance(text,str) and 0<len(text)<=4096 and text.isprintable(),
            "请提供 4096 字以内的一条完整建模句")
    piece=re.fullmatch(r"零件[\w-]{1,40}[;；](?:材料[\w.+-]{1,40}[;；])?(.+)",text)
    require(piece,"请核对设计文件中的零件名和第一条建模句")
    if re.fullmatch(r"回转剖面[^;；。]+闭合(?:[;；]端面孔[Zz][^;；。]+){0,64}",piece[1]):
        return "turn"
    if allow_plate:
        ops=re.split("[;；]",piece[1])
        if ops[0].startswith("平面原点"):
            ops=ops[1:]
        if (ops and ops[0].startswith("轮廓厚") and ops[0].endswith("闭合") and
                all((s.startswith("通孔(") and "沉" not in s) or s.startswith("开窗(") or
                    _SEAT.fullmatch(s) or _POCKET.fullmatch(s) or
                    (s.startswith("长圆槽(") and s.endswith("贯通")) for s in ops[1:])):
            return "plate"
    raise ValueError("只支持完整回转剖面"+("、等截面板或单侧台阶板" if allow_plate else ""))


def saved(text):
    """Resolve only a dimension patch. Files can never supply flags, paths or programs."""
    phrase,sep,patch=text.partition("\n")
    kind=check(phrase,allow_plate=True)
    if not sep:
        if kind=="plate" and ("凹腔深" in phrase or "沉孔" in phrase):
            import compact_model
            compact_model._compile(phrase)
        return phrase
    require(kind=="plate" and patch.startswith("改型 ") and 3<len(patch)<=503 and patch.isprintable(),
            "板件设计只可另附一行“改型 ”和尺寸修改要求")
    import compact_model
    import design
    from profile_seed95 import seed
    _,doc=compact_model._compile(phrase)
    current,_,spec,_,_=design.revise(doc,patch[3:])
    result=seed(spec,current)
    require(result,"此改动不能无损转成独立板件，请在原作业上按修改句续改")
    return result
