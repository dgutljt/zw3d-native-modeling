"""Offline checks for the public DXF positioning plate."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import design
import dxf88
import make_panel
import model_job
from profile87_outline import loop


def _area(op):
    """Green's theorem with a signed circular segment for each arc."""
    if op["kind"] == "plane_holes":
        return math.pi * (op["d"]/2)**2
    twice = 0
    for e in loop(op["points"]):
        twice += (e.a.conjugate()*e.b).imag
        if e.center is not None:
            twice += e.sign * e.r**2 * (e.span-math.sin(e.span))
    return abs(twice)/2


def _volume(spec):
    stock, *cuts = spec["operations"]
    t = stock["length"]
    return _area(stock)*t - sum(_area(op)*(t-max(0, op["origin"][2])) for op in cuts)


class PanelTests(TestCase):
    def test_ascii_exclusive_output(self):
        path = Path(self.enterContext(TemporaryDirectory()))/"定位板.dxf"
        with patch.object(sys, "argv", ["make_panel.py", str(path)]), redirect_stdout(StringIO()):
            make_panel.main()
            self.assertEqual(path.read_bytes(), make_panel.drawing())
            self.assertTrue(path.read_bytes().isascii())
            path.write_bytes(b"keep")
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                make_panel.main()
            self.assertEqual(path.read_bytes(), b"keep")

    def test_layers_and_three_design_states(self):
        raw = make_panel.drawing()
        report = dxf88.layer_summary(raw)
        for text in ("毫米，4层", "「OUTLINE」LWPOLYLINE×1", "「HOLES」CIRCLE×6",
                     "「WINDOWS」LWPOLYLINE×2", "「POCKETS」LWPOLYLINE×2"):
            self.assertIn(text, report)
        doc, initial, skipped = dxf88.compile_profile(
            raw, "定位板", 14, outline_layer="OUTLINE", holes_layer="HOLES",
            window_layer="WINDOWS", pocket_layer="POCKETS", pocket_depth=4)
        self.assertEqual(skipped, 0)
        middle_doc, _, middle, _, _ = design.revise(doc, "厚度改为18，腔2深度改为7")
        final = design.revise(middle_doc, "通孔1直径加2，孔1右移3")[2]
        self.assertEqual(final, design.revise(doc, "厚度改为18，腔2深度改为7，通孔1直径改为16，孔1移到(-81,0)")[2])
        for spec, expected in [(initial, 178960+1934*math.pi), (middle, 228856+2498*math.pi),
                               (final, 228856+2228*math.pi)]:
            self.assertEqual(len(model_job.plan([spec],pack_planes=False)[0]["steps"]), 11)
            steps = model_job.plan([spec])[0]["steps"]
            self.assertEqual([s["source_index"] for s in steps],[0,1,2,3,7,8,9,10])
            self.assertEqual(steps[3]["source_end"],6)
            self.assertEqual(len(steps[3]["points"]),5)
            self.assertAlmostEqual(_volume(spec), expected, places=6)
        ops = final["operations"]
        self.assertEqual((ops[1]["d"], ops[1]["centers"]), (16, [[-81,0]]))
        self.assertEqual([op["origin"][2] for op in ops[-2:]], [14,11])
