"""Offline OCR result parsing. No Windows tools or drawing files required."""
import unittest

import scan


class ScanTests(unittest.TestCase):
    def test_box_coordinates_and_raw_evidence(self):
        words=[dict(text="0",bbox_px=[10,5,15,11]),dict(text="．",bbox_px=[16,9,18,11]),
               dict(text="2",bbox_px=[19,4,24,10])]
        page=dict(width=100,height=80,recognized_width=50,recognized_height=40,
                  angle=0,language="zh-Hans-CN",lines=[dict(text="0 ． 2",words=words)])
        first=scan._parse(page,100,80)[0]
        self.assertEqual(first["raw_text"],"0 ． 2")
        self.assertEqual(first["text"],"0.2")
        self.assertEqual(first["bbox_px"],[10,4,24,11])
        self.assertEqual(first["words"],words)
        self.assertEqual(first["recognized_px"],[50,40])
        with self.assertRaises(RuntimeError):
            scan._parse(page,99,80)
        words[1]["bbox_px"][0]=float("nan")
        with self.assertRaises(RuntimeError):
            scan._parse(page,100,80)

    def test_spacing(self):
        self.assertEqual(scan._readable("126 ± 0 ． 10"),"126±0.10")
        self.assertEqual(scan._readable("中 间 轴"),"中间轴")
        self.assertEqual(scan._readable("φ8 H7 12 16"),"φ8 H7 12 16")
        self.assertEqual(scan._readable("m² 10,2"),"m² 10,2")

    def test_invalid_input(self):
        with self.assertRaises(ValueError):
            scan.lines("unused.png","not a tag")
        with self.assertRaises(RuntimeError):
            scan.lines("unused.txt")


if __name__=="__main__":
    unittest.main()
