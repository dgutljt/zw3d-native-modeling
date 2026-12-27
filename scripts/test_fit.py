"""Round trips for fitting without access to a project, a reference assembly or CAD."""
from importlib.util import find_spec
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest

import assemble
import fit
import fit_geometry as geo
import step_frames


def sample():
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakeBox
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPCAFControl import STEPCAFControl_Writer
    from OCP.STEPControl import STEPControl_AsIs
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.TDocStd import TDocStd_Document
    from OCP.TopLoc import TopLoc_Location
    from OCP.XCAFDoc import XCAFDoc_DocumentTool
    from OCP.gp import gp_Ax2,gp_Dir,gp_Pnt,gp_Trsf,gp_Vec
    def cylinder(x,z,r,h):
        return BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(x,0,z),gp_Dir(0,0,1)),r,h).Shape()
    def place(x,y,z):
        g=gp_Trsf()
        g.SetTranslation(gp_Vec(x,y,z))
        return TopLoc_Location(g)
    doc=TDocStd_Document(TCollection_ExtendedString("MDTV-XCAF"))
    tree=XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    main=tree.NewShape()
    block=BRepPrimAPI_MakeBox(gp_Pnt(-30,-12,0),60.,24.,8.).Shape()
    for x in (-15,15):
        block=BRepAlgoAPI_Cut(block,cylinder(x,-1,3.2,10)).Shape()
    plate=tree.AddShape(block,False)
    bolt=tree.AddShape(BRepAlgoAPI_Fuse(cylinder(0,0,3,8),cylinder(0,8,5,4)).Shape(),False)
    tree.AddComponent(main,plate,place(0,0,0))
    tree.AddComponent(main,bolt,place(80,20,8))
    tree.AddComponent(main,bolt,place(30,50,-7))
    tree.UpdateAssemblies()
    writer=STEPCAFControl_Writer()
    buf=BytesIO()
    if not writer.Transfer(doc,STEPControl_AsIs) or writer.WriteStream(buf)!=IFSelect_RetDone:
        raise ValueError("STEP fixture failed")
    return buf.getvalue()


class TestFit(unittest.TestCase):
    @unittest.skipUnless(find_spec('OCP'), "OCP required")
    def test_reencode_one_leaf_only(self):
        import fit_recode
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)/'fixture.stp'
            path.write_bytes(sample())
            source=Path(t)/'source'
            data=fit.step_extract.extract(path,source,callback=lambda db,rec:step_frames.tree(db,rec))
            items=data['parts']
            name=items[0]['file']
            original=(source/name).read_bytes()
            with self.assertRaises(ValueError):
                fit_recode.prepare(source,items,['../fixture.stp'])
            receipt=fit_recode.prepare(source,items,[name])
            self.assertEqual(len(receipt),1)
            self.assertEqual((source/name).read_bytes(),original)
            self.assertEqual(receipt[0]['encoded'],items[0]['file'])
            self.assertTrue((source/items[0]['file']).is_file())

    def test_arrays_only(self):
        initial=assemble._placement({})
        pose=assemble._placement(dict(xyz_mm=[22,0,0]))
        reasons=["axis_stop","array_gap","peer_slot","datum"]
        rows=[dict(id=str(i),matrix=pose,status='placed',reason=r) for i,r in enumerate(reasons)]
        case=dict(mode='partial',instances=[dict(id=r['id'],matrix=initial) for r in rows])
        result=dict(instances=rows)
        new=fit.arrays_only(case,result)['instances']
        self.assertEqual([a['matrix'] for a in new],[initial,pose,initial,initial])
        self.assertEqual([a['status'] for a in new],['unresolved','placed','unresolved','unresolved'])
        self.assertTrue(all(a['matrix']==pose for a in rows))
        with self.assertRaises(ValueError):
            fit.arrays_only(dict(case,mode='named'),result)

    def test_inverse_link_and_validation(self):
        m=assemble._placement(dict(xyz_mm=[2,3,4],rpy_deg=[0,20,-33]))
        n=step_frames.inverse(m)
        link={'x':dict(frame=m,file='base.Z3PRT')}
        row=dict(id='u',status='placed',reason='datum',matrix=n)
        spec,plan=fit.layout(dict(anchor='u',instances=[row]),link,{'u':'x'})
        for x,y in zip(plan['assemblies'][spec['root']][0]['matrix'],assemble._placement({})):
            self.assertAlmostEqual(x,y)
        with self.assertRaises(ValueError):
            fit.layout(dict(anchor='u',instances=[row,row]),link,{'u':'x'})

    @unittest.skipUnless(find_spec('OCP') and find_spec('numpy'), "OCP and NumPy required")
    def test_scene(self):
        import fit_solver
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)/'test.stp'
            path.write_bytes(sample())
            source=Path(t)/'source'
            data=fit.step_extract.extract(path,source,callback=lambda db,rec:step_frames.tree(db,rec))
            for mode in ('partial','named','anonymous'):
                case,links=geo.scene(source,data,mode)
                self.assertEqual([len(case['parts']),len(case['instances'])],[2,3])
                self.assertNotIn('tree',json.dumps(case))
                if mode=='anonymous':
                    self.assertTrue(all(not p['name'] for p in case['parts'].values()))
                result=fit_solver.solve(case)
                ids={r['id']:r['part'] for r in case['instances']}
                spec,plan=fit.layout(result,links,ids)
                self.assertEqual(plan['expected_nodes'],3)
                if mode=='named':
                    self.assertEqual(sum(r['status']=='placed' for r in result['instances']),3)
            self.assertEqual(fit.main(['--fit',str(path),'--mode','named']),0)


if __name__=='__main__':
    unittest.main()
