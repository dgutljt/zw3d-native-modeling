"""Keep the final path once per controller, with useful dimension deltas."""
import json
from pathlib import Path
import re

import brief85


def _argument(args, flag):
    if flag in args and args.index(flag) + 1 < len(args):
        return args[args.index(flag) + 1]
    return None


def _changes(out):
    """Only trust the current completed drive83 output for the new values."""
    plan = out / 'plan.json'
    if not plan.is_file() or plan.stat().st_size > 262144:
        return ""
    data = json.loads(plan.read_text('utf-8-sig'))
    if not isinstance(data, dict) or not data.get('previous') or not data.get('changes'):
        return ""
    rec = json.loads((out / "verified.json").read_text('utf-8-sig'))
    if rec.get("plate90") and data.get("profile")=="plate90":
        if not (rec.get("reopened") and rec.get("passed") and data.get("action")=="edit"
                and rec["values"] == data["values"]
                and all(rec["requested_mm"][k]==v for k,v in data["changes"].items())
                and data["changes"] == {k:v for k,v in data["values"].items() if data["previous"][k]!=v}):
            return ""
        import plate90
        return plate90.changed(data)
    if not (rec.get('drive83') and rec.get('reopened') and rec.get('passed')
            and rec['values'] == data['values']):
        return ""
    tags = dict(centerD="中心孔", plateT="盘厚", outerD="外径", hubD="止口径",
                hubH="止口高", holeCount="孔数", holeD="孔径", pcd="PCD", angleDeg="起角°",
                cboreD="沉孔径", cboreDepth="沉孔深")
    return "、".join(f"{tags.get(k,k)}{data['previous'][k]:g}→{rec['values'][k]:g}"
                      for k in data['changes'])


class Replies:
    def __init__(self):
        self.last = None

    def result(self, args, text, index, *, ask=False, error=""):
        full = brief85.receipt(text, index, ask=ask, error=error)
        prefix = f"R{index} OK "
        path = _argument(args, "--out")
        if not path or "--execute" not in args or not full.startswith(prefix):
            return full
        try:
            out = Path(path)
            pack = out / "pack"
            if not (out / "verified.json").is_file() or not pack.is_dir():
                return full
            parts = list(pack.glob("*.Z3PRT"))
            if len(parts) != 1:
                return full
            label = parts[0].stem
            body = full[len(prefix):]
            pos = max(body.rfind(" | "), body.rfind("。"))
            if pos < 0:
                return full
            width = 3 if body.startswith(" | ",pos) else 1
            if Path(body[pos+width:]).absolute() != pack.absolute():
                return full
            body = body[:pos].strip()
            body = re.sub(r"[；。]1 次会话，(?:[0-9.]+ 秒，)?已重开$", "，已重开", body)
            body = body.replace("，原生局改，已重开", "，已重开")
            body = re.sub(r" 第\d+轮关联重建\s+", " 重建 ", body)
            if body.startswith("原生改值参数板 "):
                fields = _changes(out)
                if fields:
                    body = "原生改值 " + fields + "，已重开"
            elif body.startswith(("整件重建 ","原生改值 ")):
                changes = _changes(out)
                if changes:
                    body = body.split(" ",1)[0] + " " + label + " " + changes + "，已重开"
            prev = _argument(args, "--next")
            if (prev and self.last and Path(prev).absolute() == self.last.absolute() and
                    body.startswith(label + " ") and (self.last / "pack" / parts[0].name).is_file()):
                body = body[len(label):].lstrip()
            self.last = out
            return brief85.line(prefix + body)
        except (ValueError, OSError, KeyError, AttributeError, TypeError, OverflowError):
            return full

    def closed(self, reason):
        suffix = "" if self.last is None else " | " + str(self.last / "pack")
        return brief85.line("CLOSED " + reason + suffix)
