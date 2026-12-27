"""Numeric supplements for the offline SVG overlays. No browser or CAD required."""
from copy import deepcopy
import json
import unittest

import compact_model
import design
import plate_words90
from sheet90 import describe
from sheet91_ghost import GHOST, ghost_model


def profile(text, edit=""):
    doc = compact_model._compile(text)[1]
    if edit:
        doc = design.revise(doc,edit)[0]
    return design.resolve(doc),doc


def overlay(spec,doc):
    return ghost_model(spec,doc,describe(spec,doc)[1]["cards"])


class Ghost91Tests(unittest.TestCase):
    def test_native_and_regular_cards_supply_their_dimensions(self):
        for fields in ({}, dict(holeX=-28,holeY=0,holeD=12,hole2X=28,hole2Y=14,hole2D=10),
                       dict(gridCols=3,gridRows=4,pitchX=35,pitchY=22,holeD=10)):
            spec,doc = plate_words90.sketch(dict(plateL=120,plateW=80,plateT=12,**fields))
            self.assertEqual(overlay(spec,doc),{})
        spec,doc = profile("零件摇板;轮廓厚12包络孔1R15、孔2R18;通孔(0,0)D10;通孔(90,0)D12")
        self.assertEqual(overlay(spec,doc),{})
        self.assertIn("hullR1",{f["key"] for c in describe(spec,doc)[1]["cards"] for f in c["fields"]})

    def test_row_major_grid_after_offsets_and_other_features(self):
        spec,doc = profile("零件板;轮廓厚10(0,0)(170,0)(170,120)(0,120)闭合;"
             "通孔(12,94)D8;开窗(46,76)(65,76)(65,92)(46,92)闭合;"
             "孔阵列(14,14)3列2行列距20行距25D6;孔5沉孔D12深4;"
             "孔阵列(105,35)2列2行列距24行距28D8","孔3右移2，孔3直径加1")
        self.assertEqual(overlay(spec,doc),{"grids":[[2,3,2],[8,2,2]]})
        self.assertEqual(doc["parameters"]["bore3U"],36)
        self.assertEqual(doc["parameters"]["bore3"],7)
        self.assertEqual(doc["parameters"]["bore5CbD"],12)

    def test_fixed_centres_and_legacy_slot(self):
        spec,doc = profile("零件板;轮廓厚10(0,0)(170,0)(170,120)(0,120)闭合;"
             "通孔(12,94)D8;通孔组(130,15)(154,15)D8沉孔D12深3;"
             "凹腔深3(12,12)(40,12)(40,25)(12,25)闭合;"
             "长圆槽(82,66)长42宽9角度35度")
        expected = {2:[[130,15],[154,15]]}
        self.assertEqual(overlay(spec,doc),{"fixed":expected})
        _,info = describe(spec,doc)
        for c in info["cards"]:
            c["fields"] = [f for f in c["fields"] if f["key"] in ("slot1L","slot1W","bore1","bore2")]
        old = ghost_model(spec,doc,info["cards"])
        self.assertEqual(old["fixed"],{1:[[12,94]],**expected})
        self.assertEqual(list(old["slots"]),[1])
        for actual,target in zip(old["slots"][1],(82,66,35)):
            self.assertAlmostEqual(actual,target)

    def test_no_paths_labels_or_user_strings(self):
        spec,doc = profile("零件板;轮廓厚10(0,0)(80,0)(80,60)(0,60)闭合;通孔组(12,15)(44,15)D8")
        _,info = describe(spec,doc)
        expected = overlay(spec,doc)
        spec["name"] = spec["material"] = doc["parameters"]["other"] = "</script>raw"
        cards = deepcopy(info["cards"])
        for c in cards:
            c["name"] = c["note"] = "</script>raw"
        self.assertEqual(ghost_model(spec,doc,cards),expected)
        self.assertNotIn("raw",json.dumps(expected))
        for token in ("innerHTML","eval(","fetch(","document.","localStorage","</script>"):
            self.assertNotIn(token,GHOST)
        with self.assertRaises(ValueError):
            spec["operations"][1]["centers"][0][0] = float("nan")
            ghost_model(spec,doc,cards)
