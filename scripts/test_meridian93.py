"""Edge aliases move complete cylindrical spans or flat shoulders."""
from unittest import TestCase

import compact_model
import design
import meridian93
import lathe_drawing93
from test_lathe93 import ARC, CONE

SHAFT="零件三段轴;材料45钢;回转剖面(0,0)(0,12)(16,12)(16,19)(40,19)(40,10)(68,10)(68,0)闭合"


class MeridianTests(TestCase):
    def edit(self,phrase,change):
        doc=compact_model._compile(phrase)[1]
        new,_,spec,edits,_=design.revise(doc,change,history=True)
        return spec["operations"][0]["points"],edits

    def test_both_ends(self):
        rows,edits=self.edit(SHAFT,"剖面边3Z改为18，剖面边4外径从38改为Ø42")
        self.assertEqual(rows[2:5],[[18,12],[18,21],[40,21]])
        self.assertEqual(len(edits),4)
        self.assertIn("共 8 条",meridian93.describe(rows,"剖面边"))
        self.assertIn("外径Ø42",meridian93.describe(rows,"剖面边4"))
        self.assertEqual(meridian93.short_changes(edits),"顶点3/4 Z16→18、顶点4/5 R19→21 mm")

    def test_bore_wraps_to_first_vertex(self):
        for template in (ARC,CONE):
            rows,_=self.edit(template,"剖面边6内径加4")
            self.assertEqual([rows[i][1] for i in (0,-1)],[14,14])
            self.assertIn("内径Ø28",meridian93.describe(rows,"剖面边6"))
        self.assertIn("圆弧经",meridian93.describe(self.edit(ARC,"剖面边6半径减2")[0],"剖面边4"))

    def test_reverse_loop(self):
        rows,_=self.edit("零件反向套;回转剖面(0,2)(24,2)(24,8)(0,8)闭合","剖面边1内径加1，剖面边3外径减2，剖面第4条边Z改为-1")
        self.assertEqual(rows,[[-1,2.5],[24,2.5],[24,7],[-1,7]])

    def test_no_partial_edit(self):
        for phrase,text in [(CONE,"剖面边6外径加4"),(CONE,"剖面边4直径改为20"),(ARC,"剖面边4半径加1"),
                (SHAFT,"剖面边3半径加1"),(SHAFT,"剖面边4Z加1"),(SHAFT,"剖面边8内径加1"),
                (SHAFT,"剖面边4外径从19改为20"),(SHAFT,"剖面边9半径加1"),(SHAFT,"剖面边4外径改为0"),
                (SHAFT,"剖面边4外径加4，剖面顶点4半径改为20"),(SHAFT,"剖面边4外径加4，剖面顶点4Z改为42")]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.edit(phrase,text)

    def test_cannot_reverse_by_exchanging_faces(self):
        rows=[[0,0],[0,6],[7,6],[7,0]]
        spec=lambda x:{"operations":[{"points":x}]}
        with self.assertRaisesRegex(ValueError,"类型或方向"):
            meridian93.confirm(spec(rows),spec([[7-z,r]for z,r in rows]),{2:"外径"})

    def test_no_silent_precision_loss(self):
        doc=compact_model._compile(SHAFT)[1]
        spec=design.resolve(doc)
        spec["operations"][0]["points"][2][0]=16.1234567
        with self.assertRaisesRegex(ValueError,"6 位"):
            lathe_drawing93.render(spec,html=True)
