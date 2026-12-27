"""Offline checks for transactional publication, using synthetic SDK rows."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from assembly import digest
import quick_batch as batch


class QuickBatchTests(unittest.TestCase):
    def setUp(self):
        folder=TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.run=Path(folder.name).resolve()/"new"
        self.items=[]
        for name in ("A.Z3PRT","B.Z3PRT"):
            src=self.run.parent/name
            src.write_bytes(name.encode())
            self.items.append(dict(source=str(src),source_sha256=digest(src),set_mm={"D":12}))
        self.items[0]["before_mm"]={"D":10}

    def stage(self,step=False):
        self.plan=batch.prepare(self.items,self.run,step)
        rows=[]
        for p in self.items:
            name=Path(p["source"]).name
            rows.append(["batch_part",name])
            for phase,x in (("before","10"),("after","12")):
                if phase=="after":
                    if not p["set_mm"]:break
                    out=self.run/"trial"/name
                    out.write_bytes(b"saved")
                    if step:out.with_suffix(".stp").write_bytes(b"STEP")
                rows.extend([["edit_root",phase,name[:-6]],["material",phase,"Steel"],
                             ["feature",phase,"0","FtAllRev","0"],
                             ["var",phase,"D",x,"0","1","1","1",x+".mm"],
                             ["shape",phase,"0",x,"0","0","0","1","1",x]])
            rows.append(["batch_done",name])
        return rows+[["end","0"]]

    def test_edit_two_publish_only_requested_files(self):
        rows=self.stage()
        header=batch.header(self.plan,repr)
        self.assertNotIn(".stp",header)
        result=batch.verify(self.plan,self.run,rows)
        self.assertEqual(set(result["files_sha256"]),{"A.Z3PRT","B.Z3PRT"})
        for name,part in result["parts"].items():
            self.assertEqual(part["delta_volume_mm3"],2)
            self.assertEqual(digest(Path(part["source"])),part["source_sha256"])
            self.assertEqual(digest(self.run/"pack"/name),result["files_sha256"][name])

    def test_discovery_does_not_publish(self):
        self.items=[dict(p,set_mm={},before_mm={}) for p in self.items]
        rows=self.stage()
        result=batch.verify(self.plan,self.run,rows)
        self.assertFalse((self.run/"pack").exists())
        self.assertTrue(all("after" not in v for v in result["parts"].values()))

    def test_second_part_failure_blocks_whole_batch_then_step_opt_in(self):
        rows=self.stage(step=True)
        for marker,index,bad in [(("edit_root","after"),2,"Other"),(("var","before"),8,"Dia/2"),
                                 (("var","before"),6,"2"),(("var","after"),3,"11")]:
            row=next(r for r in reversed(rows) if tuple(r[:2])==marker)
            old=row[index]
            row[index]=bad
            with self.assertRaises(ValueError):batch.verify(self.plan,self.run,rows)
            self.assertFalse((self.run/"pack").exists())
            row[index]=old
        result=batch.verify(self.plan,self.run,rows)
        self.assertEqual(set(result["files_sha256"]),{"A.Z3PRT","B.Z3PRT","A.stp","B.stp"})

    def test_invalid_requests_fail_before_staging(self):
        a,b=self.items
        for parts in ([a,a],[a,dict(b,set_mm={})],[dict(a,source_sha256="stale")],
                      [dict(a,set_mm={"D":10})],[dict(a,set_mm={"D":True})]):
            with self.assertRaises(ValueError):batch.prepare(parts,self.run)
            self.assertFalse(self.run.exists())


if __name__=="__main__":unittest.main()
