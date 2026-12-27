"""Offline tests for row-major hole patterns and per-hole edits."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from xml.etree import ElementTree

from assembly import digest
import compact_model
import design
import model_job
import quick
from zw3d import write_json


BASE = "零件多孔板;材料Q355B;轮廓厚10(0,0)(190,0)(190,150)(0,150)闭合;"
BOARD = BASE+"孔阵列(14,14)8列6行列距20行距20D6"
SMALL = BASE+"孔阵列(14,14)3列3行列距20行距20D6"
EDITS = ["孔25右移3，孔25直径改为8","列距改为21，行距改为22","阵列1基准孔径改为7"]


def bore(spec,index):
    op = spec["operations"][index]
    return (*op["centers"][0],op["d"])


class GridTests(TestCase):
    def setUp(self):
        self.enterContext(patch("native.build",side_effect=AssertionError))

    def preview(self,*args):
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(quick.main(list(map(str,args))),0)
        return output.getvalue()

    def test_row_major_numbering_retains_every_independent_hole(self):
        specs,doc = compact_model._compile(BOARD)
        spec, = specs
        self.assertEqual(len(spec["operations"]),49)
        self.assertEqual(len(model_job.plan(specs)[0]["steps"]),2)
        manual = BASE+";".join(f"通孔({14+c*20},{14+r*20})D6" for r in range(6) for c in range(8))
        self.assertEqual(specs,compact_model.compile_text(manual))
        for i in range(48):
            row,col = divmod(i,8)
            self.assertEqual(bore(spec,i+1),(14+20*col,14+20*row,6))
        self.assertIn("孔25 Ø6(14,74)",design.summarize(doc,spec,0,"孔25"))
        for phrase in EDITS:
            doc,_,spec,changes,_ = design.revise(doc,phrase)
            self.assertLessEqual(len(changes),2)
        self.assertEqual(len(model_job.plan([spec])[0]["steps"]),4)
        for i in range(48):
            row,col = divmod(i,8)
            expected = (17,80,9) if i==24 else (14+21*col,14+22*row,7)
            self.assertEqual(bore(spec,i+1),expected)
        self.assertIn("单改孔25",design.summarize(doc,spec,3))
        self.assertEqual(bore(design.revise(doc,"孔25直径从9改为7，孔25下移2")[2],25),(17,78,7))

    def test_preview_reads_final_values_after_subsequent_grid_edits(self):
        args = ["--do",BOARD]
        for phrase in EDITS:
            args.extend(["--then",phrase])
        for extra in ([],["--final-only"]):
            receipt = self.preview(*args,*extra)
            self.assertIn("通孔25直径9mm",receipt)
            self.assertNotIn("直径8mm",receipt)
            self.assertLess(len(receipt),180)
        svg = Path(self.enterContext(TemporaryDirectory())).resolve()/"末版.svg"
        self.preview(*args,"--sketch",svg)
        self.assertEqual(len(ElementTree.parse(svg).getroot().findall("{*}circle")),48)

    def test_gap_delta_applies_after_individual_moves_including_first_hole(self):
        _,doc = compact_model._compile(SMALL)
        doc = design.revise(doc,"孔1移到(11,12)，孔5移到(32,37)，孔9中心V改为52")[0]
        doc,_,spec,_,_ = design.revise(doc,"阵列列距改为21，孔阵列行距改为18")
        self.assertEqual([bore(spec,k) for k in [1,5,9]],[(11,12,6),(33,35,6),(56,48,6)])
        doc,_,spec,_,_ = design.revise(doc,"列距从21改为20，行距改为20，孔位跟随")
        self.assertEqual([bore(spec,k) for k in [1,5,9]],[(11,12,6),(32,37,6),(54,52,6)])
        spec = design.revise(doc,"孔5中心U从32改为30，阵列1孔径改为8")[2]
        self.assertEqual(bore(spec,5),(30,37,8))

    def test_multiple_local_grids_surrounding_other_features(self):
        words = ("零件双排;平面原点(12,8,-10)法向(0,-3,4)U沿+X;轮廓厚8(-70,-60)(80,-60)(80,60)(-70,60)闭合;"
                 "通孔(-55,40)D4;孔阵列(-50,-35)3列2行列距10行距18D5;"
                 "矩形通孔阵列(16.1,0.12)2列2行列距12.3行距20D6;长圆槽(5,40)长16宽5沿U")
        specs,doc = compact_model._compile(words)
        with self.assertRaises(ValueError):
            design.revise(doc,"列距改为9")
        doc,_,spec,_,_ = design.revise(doc,"阵列1列距改为9，阵列2列距改为14.8，阵列2孔径改为7")
        self.assertEqual(bore(spec,1),(-55,40,4))
        self.assertEqual(bore(spec,7),(-32,-17,5))
        self.assertEqual(bore(spec,11),(30.9,20.12,7))
        self.assertEqual(spec["operations"][11]["normal"],[0,-.6,.8])
        self.assertEqual(spec["operations"][-1],specs[0]["operations"][-1])
        self.assertIn("阵列2 孔8–11",design.summarize(doc,spec,1))
        self.assertEqual(bore(design.revise(doc,"阵列2列距改为12.3")[2],11),(28.4,20.12,7))

    def test_ambiguity_collision_and_hold_checks(self):
        _,doc = compact_model._compile(SMALL)
        doc = design.revise(doc,"孔5孔径改为4")[0]
        for phrase in ("阵列1孔径改为8","阵列孔径改为6"):
            with self.assertRaisesRegex(ValueError,"基准孔径"):
                design.revise(doc,phrase)
        for phrase in ("基准孔径改为2","阵列1基准孔径改为8，孔2直径改为5","列距改为25，孔5左移1",
                       "行距改为25，孔5中心V不动","列距改为21，孔位不变","列距改为6","行距改为90",
                       "阵列1基准孔径改为8，孔5直径不动","阵列1行数改为5","grid1First改为2"):
            with self.subTest(phrase=phrase),self.assertRaises(ValueError):
                design.revise(doc,phrase)
        spec = design.revise(doc,"阵列1基准孔径改为8，孔位不动")[2]
        self.assertEqual(bore(spec,5),(34,34,6))
        self.assertEqual(bore(spec,2),(34,14,8))

    def test_grid_honors_existing_profile_limits(self):
        prefix = BASE.replace("150","190")
        full = prefix+"孔阵列(14,14)8列8行列距20行距20D6"
        self.assertEqual(len(compact_model.compile_text(full)[0]["operations"]),65)
        for words in (full+";通孔(180,180)D6",full.replace("8列","9列"),full.replace("8行","1行"),
                      full.replace("列距20","列距0"),full.replace("行距20","行距5"),
                      full.replace("行距20",""),full.replace("8列8行","8×8"),full+"盲孔深2",
                      full.replace("(14,14)","(3,14)"),full.replace("D6","D0")):
            with self.subTest(words=words),self.assertRaises(ValueError):
                compact_model.compile_text(words)

    def test_grid_corners_can_drive_an_explicit_envelope(self):
        words = "零件方板;轮廓厚9包络孔1R10、孔3R10、孔7R10、孔9R10;孔阵列(0,0)3列3行列距20行距20D6"
        _,doc = compact_model._compile(words)
        new,_,spec,_,changed = design.revise(doc,"列距改为23，轮廓跟随")
        self.assertEqual(bore(spec,9),(46,40,6))
        self.assertIn("轮廓",changed)
        self.assertEqual(design.revise(new,"孔5右移1，轮廓不变")[2]["operations"][0],spec["operations"][0])

    def test_query_and_revise_saved_grid(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        specs,doc = compact_model._compile(BOARD)
        leaf = root/"pack"/"多孔板.Z3PRT"
        leaf.parent.mkdir()
        leaf.write_bytes(b"offline fixture")
        nominal = dict(drivers_mm={},material="Q355B",features=2,bounds_mm=[0,0,0,190,150,10],volume_mm3=1)
        write_json(root/"input.json",specs)
        write_json(root/"design.json",doc)
        write_json(root/"verified.json",dict(parts={"多孔板":dict(nominal=nominal)},files_sha256={leaf.name:digest(leaf)}))
        write_json(root/"design_state.json",dict(format=1,generation=0,changes={},sha256=digest(leaf),
                                               design_sha256=design.fingerprint(doc)))
        self.assertIn("8列6行",self.preview("--index",root))
        self.assertIn("孔25 Ø6(14,74)",self.preview("--next",root,"--do","查孔25"))
        self.assertIn("列距",self.preview("--next",root,"--do","列距改为21"))
        self.assertIn("通孔25直径9mm",self.preview("--next",root,"--do",EDITS[0],
                    "--then",EDITS[1],"--then",EDITS[2],"--final-only"))
