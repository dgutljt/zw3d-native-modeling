"""Offline, single-job continuation. Never execute code or resolve source paths from a job."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile

from assembly import digest, require
from doctor import entry_version
from edit_plan import _read


def _short(s, n=80):
    return s if len(s) <= n else s[:n - 1] + "…"


def _cells(row):
    return "、".join(f"{k}={v:.12g}" for k, v in list(row.items())[:4]) + ("…" if len(row) > 4 else "")


def _portable(obj):
    if isinstance(obj, dict):
        return all(_portable(k) and _portable(v) for k, v in obj.items())
    if isinstance(obj, list):
        return all(map(_portable, obj))
    if isinstance(obj, str):
        return obj.isprintable() and not re.search(r"\\|[a-zA-Z]:/|^/|(?:^|\s)\.\.?/", obj)
    return not isinstance(obj, float) or math.isfinite(obj)


def _regular(f):
    require(f.is_file() and not f.is_symlink() and f.resolve() == f and f.stat().st_size,
            "缺少交接所需的普通文件或路径有链接 " + f.name)


def _leaf(name):
    require(isinstance(name, str) and name.isprintable() and not re.search(r'[:/\\]', name)
            and Path(name).suffix.lower() == ".z3prt", "原生件名必须为独立 Z3PRT 文件名")
    return name


def compatible(source, current, kind, tracked=False):
    """Explicit compatibility for known, validated v1 handoff kinds."""
    versions = ("V8.6", "V8.6.1", "V8.7", "V8.8", "V8.9", "V9.0", "V9.1", "V9.2", "V9.3", "V9.4", "V9.5", "V9.6", "V9.7", "V9.8", "V9.9", "V10.0", "V10.1", "V10.1.1")
    if source not in versions and source not in ("V8.4","V8.5"):
        return False
    if current in versions:
        if kind == "plate90":
            return source in versions[5:versions.index(current)+1]
        if source in versions:
            return versions.index(source) <= versions.index(current)
        current = "V8.6"
    elif current not in ("V8.4","V8.5") or kind == "plate90":
        return False
    if source == current:
        return True
    if tracked:
        return False
    if source == "V8.4" and current in ("V8.5", "V8.6"):
        return kind not in ("named", "append")
    return source == "V8.5" and current == "V8.6"


class Bundle:
    """Only fixed metadata names and checked part leaves may enter the copy list."""
    def __init__(self, root):
        self.root = Path(os.path.abspath(root))
        if self.root.name.lower() == "pack" and (self.root.parent / "verified.json").is_file():
            self.root = self.root.parent
        require(self.root.is_dir() and self.root.resolve() == self.root, "请指定成功作业目录")
        self.version = entry_version(Path(__file__).resolve().parents[1])
        require(re.fullmatch(r"V\d+(?:\.\d+)+", self.version), "无法确认当前 SKILL.md 版本")
        self.files = {}
        self.rewritten = {}
        self.append_chain = None
        self.query_only=(self.has("select84.json") and not self.has("verified.json")
                         and not self.has("pack") and not self.has("direct.json"))
        self.rec = {} if self.query_only else self.read("verified.json")
        require(self.rec.get("passed", True) is True, "该作业没有通过验证")

    def has(self, name):
        return (self.root / name).exists()

    def read(self, name, include=True):
        path = self.root / name
        _regular(path)
        data, sha = _read(path)
        if name == "verified.json" and not self.has("handoff.json"):
            # Quick edits may record an absolute path. Keep the source hash and all measurements.
            for part in data.get("parts", {}).values():
                if "source" in part and "source_sha256" in part:
                    del part["source"]
                    self.rewritten[name] = json.dumps(data, ensure_ascii=False, allow_nan=False).encode()
                    sha = hashlib.sha256(self.rewritten[name]).hexdigest()
        require(_portable(data), "记录含本机路径或无效值，未交接 " + name)
        if include:
            self.files[name] = sha
        return data

    def model(self, name, sha=None, folder="pack"):
        rel = folder + "/" + _leaf(name)
        path = self.root / rel
        _regular(path)
        key = digest(path)
        if sha is None:
            sha = self.rec["files_sha256"][name]
        require(key == sha, folder + " 原生件与上轮版本不符")
        self.files[rel] = key
        if folder == "pack":
            self.name, self.key = path.stem, key
        return key

    def family(self):
        import config82
        f, r = self.read("family.json"), self.rec
        require(f["format"] == 1 and r["reopened"] is True, "配置版本或重开记录无效")
        self.model(f["part"], f["part_sha256"])
        self.model(f["part"], f["seed_sha256"], "source")
        cols, rows = config82.parse_rows(None, f["columns"], f["rows"])
        active, cells = f["active"], r["dimensions_mm"]
        require(active == r["active"] and set(rows) == set(cells) == set(r["shapes"]) and
                all(abs(cells[k][c] - row[c]) < 1e-7 for k, row in rows.items() for c in cols),
                "配置与尺寸回读不符")
        places = config82.placements(f.get("place"), rows)
        require(len(places) == len(r["instances"]) and all(
            a[0] == b[0] and len(b) == 4 and all(abs(x-y) < 1e-7 for x,y in zip(a[1:],b[1:]))
            for a,b in zip(places, r["instances"])), "配置实例与回读不符")
        return f"{len(rows)} 配置，当前 {active} {_cells(cells[active])} mm", "--next 目录 --rows"

    def parametric(self):
        import drive83
        _, v, path, key = drive83.previous(self.root)
        require(key == self.rec["files_sha256"][path.name] and v == self.rec["values"], "止口盘版本不符")
        self.name, self.key = path.stem, key
        self.files["pack/" + _leaf(path.name)] = key
        return (f"中心孔{v['centerD']:g} 外径{v['outerD']:g} 厚{v['plateT']:g}，"
                f"{v['holeCount']}孔 PCD{v['pcd']:g} mm", "--parametric --next 目录 --set")

    def plate(self):
        import plate90
        _, v, path, key = plate90.previous(self.root)
        require(v == self.rec["values"] and key == self.rec["files_sha256"][path.name], "参数板版本不符")
        self.model(path.name, key)
        return "参数板 " + plate90.describe(v), "--plate --next 目录 --set"

    def hybrid(self):
        plan = self.read("plan.json")
        require(self.files["plan.json"] == self.rec["plan_sha256"], "上轮方案已改变")
        job = plan["jobs"][-1]
        name, rev, d = job["name"], job["revision"], job["design"]
        if self.kind == "path":
            require(self.rec["passed"] is True and plan["mode"] == "path83"
                    and type(rev) is int and 0 < rev < 1000000 and name == f"弯管壳体_R{rev:02d}"
                    and self.rec["results"][name]["measure"]["reopened"]["volume"] > 0,
                    "路径版号或回读不符")
            self.model(name + ".Z3PRT")
            rows = job["profiles"]
            return (f"路径 {len(rows)} 站，长{rows[-1]['s']:.3f} 壁厚{d['wall']:g} mm",
                    "--path --next 目录 --say")
        require(type(rev) is int and rev > 0 and name == f"过渡接头_R{rev:02d}"
                and self.rec["variants"][name]["reopened"]["volume"] > 0, "混合版号或回读不符")
        self.model(name + ".Z3PRT")
        def port(v):
            return ("Ø" if len(v) == 1 else "") + "×".join(f"{x:g}" for x in v)
        method = {0:"修剪", 1:"缝合", 2:"加厚"}[job["method"]]
        return (f"{method} {port(d['inlet'])}→{port(d['outlet'])}，长{d['length']:g} "
                f"壁厚{d['wall']:g} mm，{len(job['profiles'])}截面", "--next 目录 --say")

    def named_query(self):
        # Do not create or imply verified.json for a query. Never promote trial to pack.
        import select84_names
        sel,geo=self.read("select84.json"),self.read("geometry84.json")
        require(sel.get("schema")==1 and sel.get("slot")=="trial" and sel.get("status")=="selected"
                and bool(sel.get("named")) and not sel["candidates"] and len(sel["selected"])==sel["total"]
                and all(sel[k]==geo[k] for k in ("sha256","status","selected","candidates"))
                and self.files["geometry84.json"]==sel["geometry_sha256"],"仅可交接成功命名的查询")
        select84_names.validate(sel,geo)
        key=sel["named"]
        from select84 import resolve,parse
        plan=resolve(parse(key,sel["names"]),geo,sel)
        require(plan["selected"]==sel["selected"],"命名查询与测量不符")
        self.key=self.model(sel["file"],sel["sha256"],"trial")
        self.name=Path(sel["file"]).stem
        return f"命名查询 {key}×{sel['total']}，未改动", "--next 目录 --say"

    def direct(self):
        import direct_edit
        state = self.read("direct.json")
        leaf, ops = state["file"], state["operations"]
        key = self.model(leaf)
        rec = self.rec["parts"][leaf]
        require(self.rec["passed"] and rec.get("passed", True) is True and state["sha256"] == key
                and type(state["round"]) is int and state["round"] > 0
                and rec["source_sha256"] == state["parent_sha256"],
                "直接编辑版本关系不符")
        checks = rec["measurements"]
        if self.kind == "select":
            import select84
            selected, geo = self.read("select84.json"), self.read("geometry84.json")
            require(self.rec["mode"] == "select84" and selected["schema"] == 1 and selected["slot"] == "pack"
                    and selected["status"] == "edited" and state["parent_sha256"] != key
                    and all(selected[k] == state[k] for k in ("file", "sha256", "parent_sha256", "round"))
                    and all(selected[k] == geo[k] for k in ("sha256", "status", "selected", "candidates"))
                    and self.files["geometry84.json"] == selected["geometry_sha256"],
                    "几何选择、原生件或测量记录不符")
            require(ops and ops == rec["operations"] and selected["selected"] == rec["geometry_references"]
                    and len(checks) == len(ops) == len(selected["selected"]) == selected["total"] and all(
                        m["faces"] > 0 and abs(m["before_mm"] - op["before"]) <= 1e-4
                        and abs(m["after_mm"] - op["to"]) <= 1e-4 for m,op in zip(checks, ops)),
                    "选改目标与重开回读不符")
            import select84_names
            select84_names.validate(selected,geo)
            summary = select84.summary(dict(selected, operations=ops), geo)+select84_names.brief(selected.get("names",{}))
            return (f"选改 R{state['round']} {summary}",
                    "--select 目录 --say 或 --next 目录 --say")
        require(ops and len(checks) == 2 * len(ops) and all(
            m["phase"] == phase and m["index"] == i and abs(m["mm"] - op[target]) <= 1e-4
            for phase, target, rows in (("before", "before", checks[:len(ops)]), ("after", "to", checks[len(ops):]))
            for i, (m, op) in enumerate(zip(rows, ops))), "直接编辑目标与回读不符")
        return f"直接编辑 R{state['round']} {direct_edit.describe(ops)} mm", "--next 目录 --say"

    def continuation(self):
        """A successful --next driver edit no longer carries its original build plan."""
        import continuity
        state = self.read("continuity.json")
        leaf = _leaf(state["file"])
        _regular(self.root / "pack" / leaf)
        current = continuity.load(self.root)
        gen = current["generation"]
        require(type(gen) is int and gen > 0 and current["previous"] and current["path"].name == leaf
                and len(self.rec["parts"]) == 1 and self.rec["files_sha256"][leaf] == current["sha256"],
                "续改版本与原生回读不符")
        self.name, self.key = current["path"].stem, current["sha256"]
        self.files["pack/" + leaf] = self.key
        changed = {k:current["values"][k] for k in current["previous"]}
        return f"驱动 R{gen} {_cells(changed)} mm", "--next 目录 --say"

    def resumed(self, plan, shot):
        r = self.rec
        saved = self.read("plan.json")
        require(type(r["resume84"]) is int and r["resume84"] == 1 and r["passed"] is True and len(r["parts"]) == 1
                and self.files["input.json"] == r["input_sha256"] and self.files["plan.json"] == r["plan_sha256"]
                and saved == [plan],
                "续建输入或工序计划已改变")
        reused, done, total = (r["recovery"][k] for k in ("reused_steps", "executed_steps", "total_steps"))
        require(all(type(v) is int for v in (reused, done, total, shot["features"]))
                and 0 <= reused < total and reused + done == total == len(plan["steps"]) <= shot["features"]
                and (not reused or re.fullmatch("[0-9a-f]{64}", r["recovery"]["checkpoint_sha256"]))
                and shot["material"] == plan["material"] and len(shot["bounds_mm"]) == 6
                and shot["drivers_mm"].keys() == plan["drivers_mm"].keys(), "续建步数或重开回读不符")
        hint = f"建成 {total} 步，复用 {reused} 步"
        if shot["drivers_mm"]:
            return hint + "，" + _cells(shot["drivers_mm"]) + " mm", "--next 目录 --say"
        return hint + "，无驱动", f'--select "目录/pack/{self.name}.Z3PRT" --say'

    def recipe(self, kind):
        import model_job
        specs = self.read("input.json")
        require(isinstance(specs, list) and len(specs) == 1, "交接只支持单件作业")
        src = specs[0]
        leaf = src["name"] + ".Z3PRT"
        key = self.model(leaf)
        record = self.rec["parts"].get(src["name"]) or self.rec["parts"][leaf]
        require(record.get("passed", True) is True, "零件未通过回读")
        if "nominal" in record:
            shot = record["nominal"]
            drivers = shot["drivers_mm"]
        else:
            from continuity import _values
            shot = record["after"]
            drivers = _values(shot)
            require(shot["bodies"], "缺少改型实体回读")
        plan = model_job.plan(specs)[0]
        require(shot["features"] and shot["volume_mm3"] > 0 and all(
            abs(drivers[k] - v) < 1e-7 for k, v in plan["drivers_mm"].items()), "当前工序与原生回读不符")
        if kind == "resume":
            require("nominal" in record, "缺少续建原生回读")
            return self.resumed(plan, shot)
        if kind == "module":
            return self.module(src, plan, drivers)
        import design
        doc, state = self.read("design.json"), self.read("design_state.json")
        gen = state["generation"]
        require(state["format"] == 1 and type(gen) is int and gen >= 0 and
                state["sha256"] == key and state["design_sha256"] == design.fingerprint(doc)
                and design.resolve(doc) == src, "关联设计版本、工序或原生件已变化")
        values, changes = doc["parameters"], state["changes"]
        require(all(values[k] == pair[1] for k,pair in changes.items()), "设计变更与现值不符")
        added = [k for k in values if k.startswith("addD")][-1:]
        names = list(dict.fromkeys([*changes, *added, *doc.get("direct", {}), *values]))[:4]
        dims = "、".join(f"{design.cn.label(doc,k)}{values[k]:.12g}{design.cn.unit(doc,k)}" for k in names)
        return f"设计 R{gen} {dims}", "--next 目录 --say"

    def module(self, src, plan, drivers):
        import modules82 as mod
        g, loc = self.read("module.json"), self.read("placement.json")
        require(g["format"] == 1 and g["origin"] == loc["at"] and len(g["ids"]) == len(g["ops"]),
                "模块版号或落点不符")
        require(self.read("plan.json")[0]["steps"] == plan["steps"], "模块工序已改变")
        polar, n = loc["polar"], len(src["operations"])
        shrink = max(0, polar - 2)
        size = len(g["ops"]) - shrink
        ids = (mod.indices(loc["replace"], n + shrink)[:size] if loc["replace"]
               else range(n - size + 1, n + 1))
        slots = ",".join(map(str, ids))
        require(mod.apply(src, g, g["origin"], slots, polar) == src, "放置的模块与当前工序不符")
        suffix = f" --polar {polar}" if polar else ""
        hint = f"模块 {size} 道" + (f"，{polar}向阵列" if polar else "")
        if self.has("seat83.json"):
            seat = self.read("seat83.json")
            require(seat["number"] >= 1 and seat["base_d"] > 0 and
                    seat["new"] == drivers[seat["key"]] == g["ops"][0]["d"], "联改座孔与回读不符")
            hint = f"座孔 R{seat['number']} {seat['key']}={seat['new']:g}，槽深{seat['depth']:g} mm"
            return hint, "--next 目录 --say"
        if drivers:
            hint += " " + _cells(drivers) + " mm"
        if polar and len(g["ops"]) == polar + 1:
            return hint, "--next 目录 --say"
        return hint, f"--module --use 目录/module.json --on 目录 --replace {slots}{suffix}"

    def append85_job(self):
        import append85
        require(not self.has("direct.json") and not self.query_only,
                "追加模型记录不完整或类型冲突")
        data=self.read("append85.json")
        sel=self.read("select84.json")
        self.read("geometry84.json")
        _,stamp,count,leaf,state,_=append85.source(self.root)
        require(sel==state and data.get("operations") and data["total"]==len(sel["selected"])
                and self.rec["mode"]=="append85","追加记录已变化")
        self.model(leaf.name,stamp)
        if self.has("chain86.json") or "chain86_sha256" in self.rec or "chain86_sha256" in data:
            import chain86
            self.append_chain = chain86.read(self.root, self)
            return chain86.brief(self.append_chain[1]), '--next 目录 --do'
        return f'追加 R{count} {sel["summary"]}', '--next 目录 --do'

    def inspect(self):
        types = [kind for kind, name in (("family","family.json"), ("continuity","continuity.json"),
                 ("module","module.json"), ("design","design_state.json")) if self.has(name)]
        if self.has("append85.json") or self.rec.get("mode") == "append85":
            types.append("append")
        elif self.has("select84.json") or self.rec.get("mode") == "select84":
            types.append("named" if self.query_only else "select")
        elif self.has("direct.json"):
            types.append("direct")
        if "resume84" in self.rec:
            types.append("resume")
        if "variants" in self.rec and "plan_sha256" in self.rec:
            types.append("hybrid")
        if self.rec.get("mode") == "path83":
            types.append("path")
        if "drive83" in self.rec:
            types.append("parametric")
        if "plate90" in self.rec:
            types.append("plate90")
        require(len(types) == 1, "未识别唯一作业类型，仅支持已验证的单件续改作业")
        self.kind = types[0]
        require(self.kind == "append" or not self.has("chain86.json"), "追加关系与交接类别冲突")
        if self.kind in ("module","design","resume"):
            details, route = self.recipe(self.kind)
        elif self.kind in ("hybrid","path"):
            details, route = self.hybrid()
        elif self.kind == "family":
            details, route = self.family()
        elif self.kind == "append":
            details, route = self.append85_job()
        elif self.kind == "named":
            details, route = self.named_query()
        elif self.kind in ("direct","select"):
            details, route = self.direct()
        elif self.kind == "continuity":
            details, route = self.continuation()
        elif self.kind == "plate90":
            details, route = self.plate()
        else:
            details, route = self.parametric()
        if self.has("handoff.json"):
            m = self.read("handoff.json", False)
            require(m["format"] == 1 and m["kind"] == self.kind and
                    compatible(m["skill_version"], self.version, self.kind, self.has("chain86.json"))
                    and m["files_sha256"] == self.files, "交接包版本或文件校验不符，请使用相同版本及完整副本")
        return f"{self.version}｜{_short(self.name,32)} #{self.key[:10]}｜{_short(details)}｜续改 {_short(route,90)}"

    def export(self, to):
        to = Path(os.path.abspath(to))
        require(not to.exists() and not to.is_symlink() and to.resolve() == to and
                not to.is_relative_to(self.root) and to.name.casefold() != "pack",
                "请另选作业外的新目录，不能命名为 pack")
        to.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=to.parent) as temp:
            dest = Path(temp) / "job"
            for name, key in self.files.items():
                target = dest / name
                target.parent.mkdir(exist_ok=True, parents=True)
                if name in self.rewritten:
                    target.write_bytes(self.rewritten[name])
                else:
                    src = self.root / name
                    _regular(src)
                    shutil.copyfile(src, target)
                require(digest(target) == key, "复制时文件已变化，请重新核对")
            meta = dict(format=1, skill_version=self.version, kind=self.kind, files_sha256=self.files)
            (dest / "handoff.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), "utf8")
            dest.rename(to)


def main(argv=None):
    p = argparse.ArgumentParser(prog="quick.py --handoff", description="离线交接末版作业", allow_abbrev=False)
    p.add_argument("job", type=Path, help="已成功的作业目录")
    p.add_argument("--out", type=Path, help="可选，另存最小续改副本到全新目录")
    args = p.parse_args(argv)
    try:
        bundle = Bundle(args.job)
        line = bundle.inspect()
        if args.out:
            bundle.export(args.out)
            line += "｜已另存续改副本"
    except (OSError, KeyError, IndexError, TypeError, UnicodeError, AttributeError, OverflowError,
            json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("交接未完成，请核对目录、版本、文件权限及回读记录") from exc
    print(line)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ValueError as exc:
        sys.exit(str(exc)[:200])
