"""Analytic references survive a specific, verified change to their owner."""
from copy import deepcopy
from unittest import TestCase

from chain86 import request_for
from handoff83 import compatible
from reanchor86 import confirm, design, disk


def item(text):
    result = dict(say=text,overrides={})
    result["request"] = request_for(result)
    return result


def spec(d):
    return dict(operations=[dict(kind="plane_holes", d=d, centers=[[0.,0.]],
                          length=15, origin=[2,4,6], normal=[1,0,0])])


class ReanchorTests(TestCase):
    def setUp(self):
        self.doc = dict(parameters={"bore":32},model=dict(operations=[dict(d="=bore")]))
        self.item = item("斜面朝-X 以D32圆边为中心 U沿+Y 局部(32,0) D6盲孔深5")
        self.item["frame"] = dict(origin=[3,4,6],normal=[-1,0,0])

    def test_unique_reference_only(self):
        old = deepcopy(self.item["request"])
        self.assertEqual(design([self.item],spec(32),spec(33),request_for,self.doc),1)
        old["inclined"]["rim"] = 33
        self.assertEqual(old, request_for(self.item))
        confirm(self.item, self.item["frame"])
        for point in ([3,5,6],[8,4,6],[2,4,6]):
            with self.assertRaises(ValueError):
                confirm(self.item, dict(origin=point,normal=[-1,0,0]))
        with self.assertRaises(ValueError):
            confirm(self.item, dict(origin=[3,4,6], normal=[1,0,0]))
        self.assertEqual(design([self.item],spec(33),spec(31.5),request_for,
                                dict(self.doc,parameters={"bore":33})),1)
        self.assertEqual(request_for(self.item)["inclined"]["rim"],31.5)

    def test_never_bind_by_diameter_alone(self):
        old = deepcopy(self.item)
        self.assertEqual(design([old],spec(22),spec(33),request_for,self.doc),0)
        old["frame"]["origin"][2] += 3.
        self.assertEqual(design([old],spec(32),spec(33),request_for,self.doc),0)
        bad = dict(operations=spec(32)["operations"]*2)
        with self.assertRaises(ValueError):
            design([self.item],bad,dict(operations=spec(33)["operations"]*2),request_for,self.doc)
        with self.assertRaises(ValueError):
            design([self.item],spec(32),spec(33),request_for,{})

    def test_disk_datum_only_updates_while_centered(self):
        r = item("顶面 以D32孔为中心 环槽外径46内径38深2")
        r["frame"] = dict(origin=[1,0,26],normal=[0,0,1])
        def update():
            return disk([r],dict(centerD=32),dict(centerD=34),request_for)
        self.assertEqual(update(),0)
        r["frame"]["origin"][0] = 0.
        self.assertEqual(update(),1)
        req = request_for(r)
        self.assertEqual(req["datum"],dict(kind="hole",d=34))
        self.assertEqual((req["width"],req["length"],req["depth"]),(46,38,2))
        confirm(r,r["frame"])

    def test_new_jobs_and_known_86_handoffs(self):
        for source in ("V8.6", "V8.6.1", "V8.7"):
            self.assertTrue(compatible(source, "V8.7", "append", True))
        self.assertFalse(compatible("V8.7", "V8.6.1", "design"))
        self.assertFalse(compatible("V8.6.2", "V8.7", "design"))
        self.assertFalse(compatible("V8.5", "V8.7", "append", True))

    def test_88_reads_verified_legacy_jobs(self):
        for source in ("V8.6", "V8.6.1", "V8.7", "V8.8"):
            self.assertTrue(compatible(source,"V8.8","append",True))
        self.assertFalse(compatible("V8.8","V8.7","design"))
        self.assertFalse(compatible("V8.7.3","V8.8","design"))

    def test_89_handoff_predecessors(self):
        for source in ("V8.6","V8.6.1","V8.7","V8.8","V8.9"):
            self.assertTrue(compatible(source,"V8.9","design"))
        self.assertFalse(compatible("V8.9","V8.8","design"))
        self.assertFalse(compatible("V8.8.1","V8.9","design"))

    def test_90_handoff_predecessors(self):
        for source in ("V8.6","V8.6.1","V8.7","V8.8","V8.9","V9.0"):
            self.assertTrue(compatible(source,"V9.0","design"))
        self.assertFalse(compatible("V9.0","V8.9","design"))
        self.assertFalse(compatible("V8.9.1","V9.0","design"))

    def test_91_handoff_predecessors(self):
        for source in ("V8.6","V8.6.1","V8.7","V8.8","V8.9","V9.0","V9.1"):
            self.assertTrue(compatible(source,"V9.1","design"))
            self.assertEqual(compatible(source,"V9.1","plate90"),source in ("V9.0","V9.1"))
            self.assertTrue(compatible(source,"V9.2","design"))
            self.assertEqual(compatible(source,"V9.2","plate90"),source in ("V9.0","V9.1"))
        self.assertTrue(compatible("V9.2","V9.2","plate90"))
        self.assertFalse(compatible("V9.2","V9.1","plate90"))
        self.assertFalse(compatible("V9.1","V9.0","plate90"))
        self.assertFalse(compatible("V9.1","V9.0","design"))
        self.assertFalse(compatible("V9.0.1","V9.1","design"))

    def test_known_handoffs_only(self):
        self.assertTrue(compatible("V8.6","V8.6.1","append",True))
        self.assertTrue(compatible("V8.5","V8.6.1","design"))
        self.assertFalse(compatible("V8.5","V8.6.1","append",True))
        self.assertFalse(compatible("V8.6.2","V8.6.1","append",True))
