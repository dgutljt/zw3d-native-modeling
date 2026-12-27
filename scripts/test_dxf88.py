"""Self-contained DXF fixtures. No DXF library, CAD or network is needed."""
from contextlib import redirect_stdout
from io import StringIO
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from assembly import digest
import design
import dxf88
import flow86
import model_job
import profile87_outline
import quick
from zw3d import write_json


def drawing(*entities,units=4,page=None,version=None,encoding="utf-8"):
    header = [] if units is None else [(9,"$INSUNITS"),(70,units)]
    if page:
        header.extend([(9,"$DWGCODEPAGE"),(3,page)])
    if version:
        header.extend([(9,"$ACADVER"),(1,version)])
    pairs = [(0,"SECTION"),(2,"HEADER"),*header,(0,"ENDSEC"),(0,"SECTION"),(2,"ENTITIES")]
    for entity in entities:
        pairs.extend(entity)
    pairs.extend([(0,"ENDSEC"),(0,"EOF")])
    return "".join(f"{code:3}\r\n{value}\r\n" for code,value in pairs).encode(encoding)


def poly(vertices,flags=1):
    return [(0,"LWPOLYLINE"),(8,"轮廓"),(90,len(vertices)),(70,flags),
            *(pair for x,y,b in vertices for pair in ((10,x),(20,y),(42,b)))]


def line(x,y,u,v):
    return [(0,"LINE"),(8,"轮廓"),(10,x),(20,y),(11,u),(21,v)]


def arc(x,start,end):
    return [(0,"ARC"),(8,"轮廓"),(10,x),(20,0),(40,10),(50,start),(51,end)]


def circle(x=0,y=0,r=3,layer="通孔"):
    return [(0,"CIRCLE"),(8,layer),(10,x),(20,y),(40,r)]


CCW = [(0,-10,0),(60,-10,1),(60,10,0),(0,10,1)]
CW = [(0,-10,-1),(0,10,0),(60,10,-1),(60,-10,0)]
EDGES = [line(60,-10,0,-10),arc(0,90,-90),arc(60,-90,90),line(0,10,60,10)]


def parse(*entities,units=4,**kwargs):
    return dxf88.compile_profile(drawing(*entities,units=units),"弯臂",12,**kwargs)


class InnerLayers(TestCase):
    def setUp(self):
        def on(layer,entity):
            return [(k,layer if k==8 else v) for k,v in entity]
        def arc6(x,start,end):
            return [(0,"ARC"),(8,"窗"),(10,x),(20,22),(40,6),(50,start),(51,end)]
        self.base = poly([(0,0,0),(120,0,0),(120,80,0),(0,80,0)])
        # First window uses reversed arcs, interleaved with a closed polyline
        # and a second unordered LINE loop. Number by first entity in the file.
        self.windows = [on("窗",line(20,28,38,28)),
                        on("窗",poly([(56,16,.25),(70,16,0),(70,29,0),(56,29,0)])),
                        on("窗",line(80,16,94,16)),arc6(20,90,270),arc6(38,-90,90),
                        on("窗",line(80,29,94,29)),on("窗",line(38,16,20,16)),
                        on("窗",line(94,16,94,29)),on("窗",line(80,29,80,16))]
        self.pockets = [on("腔",poly([(x,46,0),(x+26,46,0),(x+13,66,0)])) for x in (16,62)]
        self.opts = dict(outline_layer="轮廓",holes_layer="通孔",window_layer="窗",
                         pocket_layer="腔",pocket_depth=4)
        self.entities = [self.base,circle(10,10),*self.windows,*self.pockets]

    def test_separate_loops_and_revisions(self):
        doc,spec,n = parse(*self.entities,**self.opts)
        self.assertEqual(n,0)
        ops = spec["operations"][2:]
        self.assertEqual([v["profile_cut"] for v in ops],["window"]*3+["pocket"]*2)
        self.assertEqual([v["points"][0][:2] for v in ops],[[20,28],[56,16],[80,16],[16,46],[62,46]])
        self.assertEqual([sum(len(p)==4 for p in v["points"]) for v in ops],[2,1,0,0,0])
        after = design.revise(doc,"厚度改为16，腔2深度改为6")[2]["operations"][2:]
        self.assertEqual([v["origin"][2] for v in after],[-1,-1,-1,12,10])
        self.assertEqual([v["length"] for v in after],[18,18,18,5,7])

    def test_selection_depth_and_limits(self):
        for change in [dict(outline_layer=None),dict(window_layer="缺"),dict(window_layer="通孔"),
                       dict(pocket_layer=None),dict(pocket_depth=None),dict(pocket_depth=-1),
                       dict(pocket_depth=0),dict(pocket_depth=12),dict(pocket_depth=float("nan"))]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                parse(*self.entities,**dict(self.opts,**change))
        for extra in (circle(layer="窗"),[(0,"TEXT"),(8,"腔"),(1,"x")],
                      self.windows[0],self.pockets[0],self.windows[1]+[(38,2)]):
            with self.assertRaises(ValueError):
                parse(*self.entities,extra,**self.opts)
        with self.assertRaises(ValueError):
            parse(*self.entities[:-3],*self.pockets,**self.opts)
        with self.assertRaisesRegex(ValueError,"128"):
            parse(self.base,*[self.windows[1]]*33,outline_layer="轮廓",window_layer="窗")
        _,spec,n = parse(*self.entities,outline_layer="轮廓")
        self.assertEqual((len(spec["operations"]),n),(1,len(self.entities)-1))

    def test_live_and_first_round_preserve_explicit_options(self):
        import live84
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        src = root/"面板.dxf"
        src.write_bytes(drawing(*self.entities))
        cmd = ["--dxf",str(src),"--thickness","12","--outline-layer","轮廓","--holes-layer","通孔",
               "--window-layer","窗","--pocket-layer","腔","--pocket-depth","4"]
        edits = ["--then","厚度改为16，腔2深度改为6"]
        with patch.object(model_job,"build",side_effect=AssertionError), redirect_stdout(StringIO()) as log:
            self.assertEqual(live84.main(["--",*cmd]),0)
            with patch("sketch_cli88.save_view") as view:
                self.assertEqual(quick.main([*cmd,*edits,"--sketch",str(root/"图.svg")]),0)
                cuts = view.call_args.args[0]["operations"][2:]
                self.assertEqual([op["origin"][2] for op in cuts],[-1,-1,-1,12,10])
            with patch.object(flow86,"run_rounds",return_value=0) as rounds:
                quick.main([*cmd,*edits,"--out",str(root/"作业"),"--execute"])
                first = rounds.call_args.args[0]
                self.assertTrue(live84.dxf_options(first,session=True))
                self.assertEqual(quick.main(first),0)
            with self.assertRaises(ValueError):
                quick.main([*cmd,"--pocket-depth=8"])
        self.assertEqual(log.getvalue().count("3个贯通窗，2个凹腔深4"),2)
        self.assertIn("腔2深6",log.getvalue())
        self.assertEqual(list(root.iterdir()),[src])


class DxfTests(TestCase):
    def test_both_bulge_signs_closing_arc_and_unsorted_segments(self):
        for shapes in ([poly(CCW)],[poly(CW)],EDGES):
            doc,spec,skipped = parse(*shapes,circle(),circle(60),holes_layer="通孔")
            self.assertEqual(skipped,0)
            edges = profile87_outline.loop(spec["operations"][0]["points"])
            arc_edges = [e for e in edges if e.center is not None]
            self.assertEqual(len(arc_edges),2)
            self.assertTrue(all(abs(e.span-math.pi)<1e-9 and abs(e.r-10)<1e-9 for e in arc_edges))
            self.assertEqual(sorted(round(e.at(.5).real,6) for e in arc_edges),[-10,70])
            self.assertEqual([s["kind"] for s in model_job.plan([spec])[0]["steps"]],[9,10,10])
            _,_,after,_,_ = design.revise(doc,"厚度改为9，孔2直径改为8")
            base,a,b = after["operations"]
            self.assertEqual([base["length"],a["length"],b["length"],a["d"],b["d"]],[9,11,11,6,8])
            with self.assertRaises(ValueError):
                design.revise(doc,"通孔2直径改为20")

    def test_circular_outer_lens_and_major_arc_keep_curvature(self):
        for shapes in ([circle(r=10,layer="轮廓")],
                       [poly([(0,-10,1),(0,10,1)])],
                       [line(10,0,0,-10),arc(0,0,270)]):
            _,spec,_ = parse(*shapes,circle(),holes_layer="通孔")
            edges = profile87_outline.loop(spec["operations"][0]["points"])
            self.assertTrue(all(abs(e.r-10)<1e-7 for e in edges if e.center is not None))
            self.assertAlmostEqual(sum(e.span for e in edges if e.center is not None),
                                   1.5*math.pi if len(shapes)>1 else math.tau)

    def test_unknown_units_must_be_confirmed_and_inches_never_relabelled(self):
        for units in (0,None):
            with self.assertRaisesRegex(ValueError,"--mm"):
                parse(poly(CCW),units=units)
            parse(poly(CCW),units=units,mm=True)
        with self.assertRaisesRegex(ValueError,"不是毫米"):
            parse(poly(CCW),units=1,mm=True)

    def test_layer_inventory_is_read_only_and_never_guesses_holes(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        src = root/"装置.dxf"
        entities = [*EDGES,circle(layer="圆"),circle(r=-1,layer="圆"),
                    [(0,"TEXT"),(8,"文字"),(1,"不应出现")],
                    [(0,"INSERT"),(8,"引用"),(2,"不应出现")]]
        with patch.object(model_job,"plan",side_effect=AssertionError):
            for unit,expected in ((4,"毫米"),(None,"需确认"),(0,"需确认"),(1,"其他单位")):
                src.write_bytes(drawing(*entities,units=unit))
                text = StringIO()
                with redirect_stdout(text):
                    self.assertEqual(dxf88.main([str(src),"--layers"]),0)
                result = text.getvalue()
                self.assertIn(expected,result)
                self.assertIn("「轮廓」LINE×2 ARC×2",result)
                self.assertIn("「圆」CIRCLE×1 其他×1",result)
                self.assertNotIn("孔",result)
                self.assertNotIn("不应出现",result)
            with self.assertRaisesRegex(ValueError,"只查图层"):
                dxf88.main([str(src),"--layers","--execute","--out",str(root/"job")])
        self.assertFalse((root/"job").exists())
        with self.assertRaisesRegex(ValueError,"含块"):
            parse(*entities,outline_layer="轮廓")
        many = drawing(*(circle(layer="长"*60+str(i)) for i in range(12)))
        self.assertIn("另2层未列",dxf88.layer_summary(many))
        self.assertNotIn("长"*40,dxf88.layer_summary(many))
        with self.assertRaises(ValueError):
            dxf88.layer_summary(many[:-8])

    def test_gbk_requires_declared_codepage_or_explicit_override(self):
        entities = [poly(CCW),circle()]
        declared = drawing(*entities,page="ANSI_936",version="AC1015",encoding="gb2312")
        current = drawing(*entities,page="ANSI_936",version="AC1024")
        manual = drawing(*entities,encoding="gbk")
        for raw,codec in ((declared,None),(current,None),(manual,"gbk")):
            self.assertIn("「轮廓」LWPOLYLINE×1",dxf88.layer_summary(raw,codec))
            doc,_,_ = dxf88.compile_profile(raw,"测试",8,holes_layer="通孔",encoding=codec)
            self.assertEqual(doc["parameters"]["bore1"],6)
        with self.assertRaisesRegex(ValueError,"--encoding gbk"):
            dxf88.layer_summary(manual)
        with self.assertRaisesRegex(ValueError,"--encoding gbk"):
            dxf88.compile_profile(manual,"测试",8,holes_layer="通孔")
        with self.assertRaisesRegex(ValueError,"--material"):
            parse(poly(CCW),material="../材料")

    def test_mixed_layers_need_selection_and_holes_are_never_guessed(self):
        shapes = [poly(CCW),circle(),[(0,"TEXT"),(8,"尺寸"),(1,"Ø6")]]
        with self.assertRaisesRegex(ValueError,"outline-layer"):
            parse(*shapes)
        _,spec,skipped = parse(*shapes,outline_layer="轮廓")
        self.assertEqual((len(spec["operations"]),skipped),(1,2))
        doc,spec,skipped = parse(*shapes,outline_layer="轮廓",holes_layer="通孔")
        self.assertEqual((len(spec["operations"]),skipped),(2,1))
        self.assertEqual(design.revise(doc,"孔径改为5")[2]["operations"][1]["d"],5)
        for kw in (dict(holes_layer="孔",outline_layer="轮廓"),
                   dict(holes_layer="尺寸",outline_layer="轮廓"),
                   dict(holes_layer="轮廓",outline_layer="轮廓")):
            with self.assertRaises(ValueError):
                parse(*shapes,**kw)
        with self.assertRaises(ValueError):
            parse(poly(CCW),circle(layer="轮廓"))

    def test_gaps_branches_crossings_and_non_planar_geometry_are_not_repaired(self):
        for entities in ([*EDGES[:3],line(0,10,60,10.01)], [*EDGES,line(0,10,0,-10)],
                         [poly(CCW,0)], [poly(CCW)+[(210,0),(220,0),(230,-1)]],
                         [poly(CCW)+[(43,1)]], [poly(CCW)+[(38,2)]],
                         [poly(CCW)+[(67,1)]], [poly(CCW)+[(42,-1)]],
                         [poly([(0,0,0),(2,2,0),(2,0,0),(0,3,0)])],
                         [poly(CCW),[(0,"INSERT"),(8,"附件"),(2,"外部文件")]],
                         [[(0,"SPLINE"),(8,"轮廓")]], [poly(CCW),poly(CW)]):
            with self.subTest(entities=entities),self.assertRaises(ValueError):
                parse(*entities,outline_layer="轮廓")
        for circles in ([circle(r=10)], [circle(),circle(4)], [circle(100)], [circle(r=-1)]):
            with self.assertRaises(ValueError):
                parse(poly(CCW),*circles,holes_layer="通孔")

    def test_reject_truncated_binary_oversize_and_non_numeric_input(self):
        raw = drawing(poly(CCW))
        for bad in (raw[:-6],raw+b"  0\nEOF\n",b"\0"+raw,b"x"*(dxf88.LIMIT+1),
                    raw.replace(b"-10",b"NaN"),raw.replace(b"-10",b"1e999")):
            with self.assertRaises(ValueError):
                dxf88.compile_profile(bad,"测试",12)
        for name,t in (("../a",10),("NUL",10),("工件",0),("工件",float("nan"))):
            with self.assertRaises(ValueError):
                dxf88.compile_profile(raw,name,t)

    def disk(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        src = root/"图纸.dxf"
        src.write_bytes(drawing(circle(r=36,layer="外轮廓"),circle(r=11),units=None,encoding="gbk"))
        cmd = ["--dxf",str(src),"--encoding","gbk","--mm","--outline-layer","外轮廓",
               "--holes-layer","通孔","--title","圆板","--thickness","12","--material","Q355B"]
        return root,cmd

    def test_then_sketch_uses_only_resolved_final_geometry(self):
        import sketch88
        root,cmd = self.disk()
        svg = root/"示意图.svg"
        edits = ["--then","厚度改为16，通孔1直径改为24","--then=孔1移到(3,-4)"]
        with patch.object(model_job,"build",side_effect=AssertionError), \
                patch("session.Session",side_effect=AssertionError),redirect_stdout(StringIO()) as log:
            self.assertEqual(quick.main([*cmd,*edits,"--sketch",str(svg)]),0)
            self.assertEqual(quick.main([*cmd,*edits,"--final-only","--brief"]),0)
            with self.assertRaisesRegex(ValueError,"未用过"):
                quick.main([*cmd,"--sketch",str(svg)])
        self.assertIn("分别保存",log.getvalue())
        self.assertIn("仅建末版",log.getvalue())
        self.assertEqual(log.getvalue().count("孔1 Ø24(3,-4)"),2)
        _,expected,_ = parse(circle(r=36,layer="外轮廓"),circle(3,-4,12),holes_layer="通孔",material="Q355B")
        expected["name"] = "圆板"
        expected["operations"][0]["length"] = 16
        expected["operations"][1]["length"] = 18
        self.assertEqual(svg.read_bytes(),sketch88.render(expected))

    def test_then_validation_happens_before_output_or_session(self):
        import session
        root,cmd = self.disk()
        out,svg = root/"job",root/"图.svg"
        execute = ["--out",str(out),"--execute"]
        with patch.object(model_job,"build",side_effect=AssertionError),patch("session.Session",side_effect=AssertionError):
            for phrase in ("厚度改为12","厚度从10改为16","孔1移到(25,0)","顶面 局部(12,0) D4通孔",""):
                with self.subTest(phrase=phrase), self.assertRaises(ValueError):
                    quick.main([*cmd,"--then",phrase,*execute])
            with self.assertRaisesRegex(ValueError,"第 2 步"):
                quick.main([*cmd,"--then","孔1移到(37,0)","--then","孔1移到(1,2)","--final-only","--sketch",str(svg)])
            for extra in (execute,["--out",str(out)],["--step"],["--layers"],["--final-only"],
                          ["--then","厚度加1"]*16):
                with self.assertRaises(ValueError):
                    quick.main([*cmd,"--sketch",str(svg),*extra])
            self.assertRaises(RuntimeError,session.request,{"argv":[*cmd,"--sketch",str(svg)]})
        self.assertFalse(out.exists() or svg.exists())

    def test_saved_rounds_and_one_build_keep_identical_design(self):
        import native
        root,cmd = self.disk()
        batch,final = root/"批次",root/"末版"
        edits = ["--then","厚度改为16，通孔1直径改为24","--then","孔1右移3","--step"]
        calls = []
        def build(specs,path,execute,*,quiet,step="all",**kw):
            self.assertTrue(execute and quiet)
            base,hole = specs[0]["operations"]
            calls.append((path,base["length"],hole["d"],hole["centers"][0],native._session))
            if path.name=="r01":
                # All later rounds must use their predecessor's verified snapshot.
                Path(cmd[1]).unlink()
            part = path/"pack"/"圆板.Z3PRT"
            part.parent.mkdir(parents=True)
            part.write_bytes(path.name.encode())
            nominal = dict(drivers_mm={},material="Q355B",features=2,bounds_mm=[-36,-36,0,36,36,base["length"]],volume_mm3=1)
            write_json(path/"input.json",specs)
            write_json(path/"verified.json",dict(parts={"圆板":dict(nominal=nominal)},files_sha256={part.name:digest(part)}))
        with patch("session_bridge.Host") as host, patch.object(model_job,"build",side_effect=build), \
                patch("session.client.main",side_effect=lambda argv:quick.main(argv[3:])),redirect_stdout(StringIO()) as log:
            host.return_value.pid = None
            self.assertEqual(quick.main([*cmd,*edits,"--final-only","--out",str(final),"--execute"]),0)
            self.assertEqual(len(calls),1)
            self.assertIn(f"，已重开 | {final/'pack'}",log.getvalue())
            self.assertEqual(quick.main([*cmd,*edits,"--out",str(batch),"--execute"]),0)
            self.assertEqual(quick.main(["--next",str(batch),"--do","孔1下移1"]),0)
        self.assertEqual([row[1:4] for row in calls],[(16,24,[3,0]),(12,22,[0,0]),(16,24,[0,0]),(16,24,[3,0])])
        self.assertTrue(calls[1][-1] is not None and all(row[-1] is calls[1][-1] for row in calls[1:]))
        self.assertFalse((final/"r01").exists())
        self.assertEqual(flow86.latest(str(batch)),str(batch/"r03"))
        doc,_,gen,prev = design.load_previous(final)
        other,_,n,last = design.load_previous(batch/"r03")
        self.assertEqual((doc,gen,prev),(other,n,last))
        self.assertEqual(gen,2)

    def test_preview_and_portable_design_after_source_removed(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        src,out = root/"原图.dxf",root/"job"
        raw = drawing(poly(CCW),circle(),circle(60,r=4))
        src.write_bytes(raw)
        args = [str(src),"--thickness","12","--holes-layer","通孔","--title","连杆",
                "--material","Q355B","--out",str(out)]
        text = StringIO()
        with patch.object(model_job,"build",side_effect=AssertionError),redirect_stdout(text):
            self.assertEqual(dxf88.main(args),0)
            self.assertEqual(dxf88.main(["--dxf",*args,"--brief"]),0)
            self.assertEqual(text.getvalue().count("孔1 Ø6(0,0)"),1)
            self.assertIn("材料Q355B",text.getvalue())
            self.assertFalse(out.exists())
            with self.assertRaisesRegex(ValueError,"--out"):
                dxf88.main([*args[:-2],"--execute"])

        def offline(specs,path,execute,*,quiet,step):
            self.assertEqual((execute,quiet,step),(True,True,"all"))
            self.assertEqual(specs[0]["material"],"Q355B")
            part = path/"pack"/"连杆.Z3PRT"
            part.parent.mkdir(parents=True)
            part.write_bytes(b"offline fixture")
            nominal = dict(drivers_mm={},material="Q355B",features=3,bounds_mm=[-10,-10,0,70,10,12],volume_mm3=1)
            write_json(path/"input.json",specs)
            write_json(path/"verified.json",dict(parts={"连杆":dict(nominal=nominal)},files_sha256={part.name:digest(part)}))

        with patch.object(model_job,"build",side_effect=offline),redirect_stdout(text):
            self.assertEqual(dxf88.main([*args,"--execute","--step"]),0)
        self.assertEqual(src.read_bytes(),raw)
        src.unlink()
        self.assertEqual(design.load_previous(out)[0]["model"]["material"],"Q355B")
        with patch.object(model_job,"build",side_effect=AssertionError),redirect_stdout(text):
            cmd = ["--next",str(out),"--do","厚度改为16，孔2直径改为9"]
            self.assertEqual(quick.main(cmd),0)
            self.assertEqual(quick.main([*cmd,"--then","孔1直径改为7","--final-only"]),0)
        self.assertIn("仅建末版",text.getvalue())
