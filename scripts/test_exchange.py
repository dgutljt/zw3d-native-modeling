"""Offline Part 21 graph and local-frame checks, no CAD installation required."""
import tempfile
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import unittest
from unittest.mock import patch

import exchange
import import_assembly
import step_extract
import step_frames

# Only the graph is synthetic. These records are never sent to a CAD translator.
DATA=b"""ISO-10303-21;
HEADER;ENDSEC;DATA;
#1=PRODUCT('root','main','',());
#2=PRODUCT_DEFINITION_FORMATION('','',#1);
#3=PRODUCT_DEFINITION('','',#2,#90);
#4=PRODUCT_DEFINITION_SHAPE('','',#3);
#5=SHAPE_DEFINITION_REPRESENTATION(#4,#6);
#6=SHAPE_REPRESENTATION('',(#35),#91);
#11=PRODUCT('pin','pin','',());
#12=PRODUCT_DEFINITION_FORMATION('','',#11);
#13=PRODUCT_DEFINITION('','',#12,#90);
#14=PRODUCT_DEFINITION_SHAPE('','',#13);
#15=SHAPE_DEFINITION_REPRESENTATION(#14,#16);
#16=ADVANCED_BREP_SHAPE_REPRESENTATION('',(#17,#34),#91);
#17=MANIFOLD_SOLID_BREP('A;#500',#18);
#18=CLOSED_SHELL('',());
#20=NEXT_ASSEMBLY_USAGE_OCCURRENCE('','','',#3,#13,$);
#21=PRODUCT_DEFINITION_SHAPE('','',#20);
#22=CONTEXT_DEPENDENT_SHAPE_REPRESENTATION(#23,#21);
#23=(REPRESENTATION_RELATIONSHIP('','',#16,#6)REPRESENTATION_RELATIONSHIP_WITH_TRANSFORMATION(#24)SHAPE_REPRESENTATION_RELATIONSHIP());
#24=ITEM_DEFINED_TRANSFORMATION('','',#34,#35);
#30=CARTESIAN_POINT('',(2.,1.,0.));
#31=CARTESIAN_POINT('',(7.,5.,0.));
#32=DIRECTION('',(0.,0.,1.));
#33=DIRECTION('',(0.,1.,0.));
#34=AXIS2_PLACEMENT_3D('',#30,$,$);
#35=AXIS2_PLACEMENT_3D('',#31,#32,#33);
#90=APPLICATION_CONTEXT('test');
#91=(GEOMETRIC_REPRESENTATION_CONTEXT(3)GLOBAL_UNIT_ASSIGNED_CONTEXT((#92)));
#92=(LENGTH_UNIT()NAMED_UNIT(*)SI_UNIT(.MILLI.,.METRE.));
ENDSEC;
END-ISO-10303-21;"""

class ExchangeTest(unittest.TestCase):
    def test_assembly_routes_explain_fit_without_loading_it(self):
        import client
        with tempfile.TemporaryDirectory() as d, patch("native.build", side_effect=AssertionError), \
                patch.dict("sys.modules", {"fit": None, "OCP": None, "numpy": None}):
            step = Path(d)/"样件.step"
            step.write_bytes(DATA)
            for rc, args in [(0, ["--import", str(step)]),
                             (1, ["--on", str(step), "--do", "帮我装配这份STEP"])]:
                with redirect_stdout(StringIO()) as out:
                    self.assertEqual(client.main(["--", "--brief", *args]), rc)
                self.assertIn("原位" if rc else "原姿态固定", out.getvalue())
                self.assertIn("--check --require fit", out.getvalue())
                self.assertIn("--fit 原文件", out.getvalue())
            self.assertEqual(list(Path(d).iterdir()), [step])
            self.assertEqual(step.read_bytes(), DATA)

    def test_declared_length_factor(self):
        units={17:b"#17=LENGTH_MEASURE_WITH_UNIT ( LENGTH_MEASURE (2.54E-2),#8);",
               8:b"#8=( LENGTH_UNIT ( ) NAMED_UNIT(*) SI_UNIT ( $, .METRE. ) );"}
        typ=b"#3=(CONVERSION_BASED_UNIT('any', #17) LENGTH_UNIT() NAMED_UNIT(#7));"
        self.assertAlmostEqual(step_frames.length_mm(typ,units.__getitem__),25.4)
        for bad in (b"-1", b"0", b"1E555"):
            with self.assertRaises(ValueError):
                step_frames.length_mm(typ,lambda i:units[i].replace(b'2.54E-2',bad))

    def test_relative_and_closed_subset(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d).resolve(strict=True)/'a.step'
            p.write_bytes(DATA)
            self.assertTrue(exchange.index(p))
            out=p.parent/'out'
            got=step_extract.extract(p,out,callback=step_frames.tree)
            spec=exchange.tree_spec(got)
            self.assertEqual(import_assembly.world(spec),[('pin.Z3PRT',[0,-1,0,8,1,0,0,3,0,0,1,0])])
            leaf=(out/'pin.stp').read_bytes()
            self.assertIn(b"A;#500",leaf)
            self.assertNotIn(b'NEXT_ASSEMBLY',leaf)
            self.assertNotIn(b"'root'",leaf)
            self.assertEqual(p.read_bytes(),DATA)
            with self.assertRaises(ValueError):step_extract.extract(p,out)

    def test_unresolved_or_external(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d).resolve(strict=True)/'x.stp'
            for before,after in [(b'#34,#35',b'#34,#999'),(b'APPLICATION_CONTEXT',b'DOCUMENT_FILE'),
                                 (b'.MILLI.',b'.UNKNOWN.'),(b'#3,#13',b'#3,#3')]:
                p.write_bytes(DATA.replace(before,after))
                with self.subTest(before=before),self.assertRaises(ValueError):
                    step_extract.extract(p,p.parent/'out',callback=step_frames.tree)

    def test_reuse_without_expansion(self):
        graph={i*2+j:[i,i+1] for i in range(25) for j in range(2)}
        self.assertEqual(step_extract._leaves({'NEXT_ASSEMBLY_USAGE_OCCURRENCE':graph}),{25:2**25})

    def test_names_and_formats(self):
        used=set()
        for n in ('pin','PIN','NUL','../../','主轴'*100):
            s=step_extract._file(n,3,used)
            self.assertLess(len(s.encode()),120)
            self.assertNotIn('/',s)
        self.assertEqual(len(used),5)
        self.assertEqual(exchange.FORMATS['.step'],exchange.FORMATS['.stp'])

if __name__=='__main__':unittest.main()
