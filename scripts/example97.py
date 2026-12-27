"""Built-in gallery recipes. Expand only numeric IDs, without a shell or disk output."""
import json
from pathlib import Path
import re

from assembly import require


_BOOK = Path(__file__).resolve().parent.parent/"assets"/"examples97.json"
_FLAGS = {"--do","--then","--name","--dxf","--thickness","--title","--material",
          "--outline-layer","--holes-layer","--window-layer","--pocket-layer","--pocket-depth"}
_DXF = {"rocker.dxf":":demo-6:", "panel.dxf":":demo-9:"}


def _read():
    try:
        return json.loads(_BOOK.read_text(encoding="utf8"))
    except (ValueError,OSError) as exc:
        raise ValueError("示例清单不可读，请重新解压完整运行包") from exc


def listing():
    return "示例号.版号，默认首版。例 --example 10.2\n"+"  ".join(
        f"{i} {row['name']}×{len(row['states'])}" for i,row in enumerate(_read(),1))


def expand(argv, *, live=False):
    require(len(argv)>1 and argv[0]=="--example","用 --example 10.2 选第二版，--examples 查目录")
    m = re.fullmatch(r"([1-9][0-9]?)(?:\.([1-9][0-9]?))?",argv[1])
    require(m,"示例号格式如 10 或 10.2，--examples 查目录")
    number, edition = int(m[1]), int(m[2] or 1)
    book = _read()
    require(1<=number<=len(book),"没有这个示例，--examples 查目录")
    row = book[number-1]
    require(1<=edition<=len(row["states"]),f"示例 {number} 共 {len(row['states'])} 版")
    recipe = row["states"][edition-1]
    require(isinstance(recipe,list) and recipe and len(recipe)%2==0 and
            all(isinstance(v,str) and v and v.isprintable() for v in recipe) and
            all(v in _FLAGS for v in recipe[::2]) and
            all(not v.startswith("-") for v in recipe[1::2]) and
            recipe[0] in ("--do","--dxf") and
            sum(v in ("--do","--dxf") for v in recipe)==1, "请检查运行包中的示例参数")
    tail = list(argv[2:])
    require(not any(v.partition("=")[0] in {"--example","--do","--dxf","--next","--from-step",
                "--design-file","--turn-step","--turn-file","--on","--plate","--save-design"} for v in tail),
            "示例已有首件，请用 --then 加改动，或单独运行其他建模入口")
    if recipe[0]=="--dxf":
        require(recipe[1] in _DXF,"示例只接受内置的演示图")
        recipe = ["--dxf",_DXF[recipe[1]],*recipe[2:]]
        require(not live or "--then" not in recipe,"逐句模式请从 DXF 示例首版开始，之后逐句改型")
    if live and "--then" in recipe:
        require("--final-only" in tail,"示例已有多轮改动。逐句首轮请加 --final-only 或从首版开始")
    return recipe+tail


def drawing(key):
    """Reserved inputs contain a colon, which cannot be a regular Windows filename."""
    if key==":demo-6:":
        from make_rocker import drawing as generate
    elif key==":demo-9:":
        from make_panel import drawing as generate
    else:
        raise ValueError("无此内置演示图")
    return generate()
