"""Small, synthetic fixtures for the resume protocol. No CAD, no sample data."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import compare_resume84
import model_job
import resume84
import resume_state84
from zw3d import write_json


class Resume84Tests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.spec=[dict(name="B",material="M",operations=[
            dict(kind="box",min=[0,0,0],size=[10,10,1]),
            *[dict(kind="box",min=[0,0,z],size=[10,10,1]) for z in range(1,5)]])]
        self.job=model_job.plan(self.spec)[0]
        self.source=self.root/"points"
        self.record(self.source,every=2)

    def record(self,root,source=None,every=0):
        """Exercise the native log reader using only temporary protocol fixtures."""
        root.mkdir()
        (root/"pack").mkdir()
        write_json(root/"input.json",self.spec)
        write_json(root/"plan.json",[self.job])
        (root/"guard.log").write_text("test started 7 local fixture\ntest exit confirmed 7\n")
        flow=resume84.Recovery(self.job,every,source)
        flow.prepare(root)
        flow.check_input(root,before_open=True)
        rows=[["session","local","7","fixture"],["begin","local"],["make_start","0"]]
        if flow.done:
            rows.append(["resumed",str(flow.done),*flow.prior["snapshot"]])
        for i in range(flow.done,flow.total):
            n=str(i+1)
            rows.extend([["building",str(i),"1"],["step",str(i),n+"00"]])
            if i+1 in flow.points:
                rows.append(["checkpoint",n,n,n+"00","0","0","0","10","10",n])
                (root/f"checkpoint{n}.Z3PRT").write_bytes(b"fixture"+n.encode())
        for ext in (".Z3PRT",".stp"):
            (root/"pack"/("B"+ext)).write_bytes(b"fixture")
        rows.extend([["feature","nominal",str(i),"Box","0"] for i in range(5)])
        rows.extend([["solid","nominal","5","M","500","0","0","0","10","10","5"],
                     ["make_done","0"],["end","0"]])
        (root/"read.log").write_text("".join("\t".join(r)+"\n" for r in rows))
        merged=flow.completed(root,rows)
        data=model_job.verify([self.job],root,merged)
        data.update(flow.receipt())
        write_json(root/"verified.json",data)
        return flow,rows

    def test_end_to_end_protocol(self):
        resumed=self.root/"tail"
        full=self.root/"all"
        flow,rows=self.record(resumed,self.source)
        self.assertEqual([r[1] for r in rows if r[0]=="building"],["4"])
        self.assertEqual((resumed/"continued4.Z3PRT").read_bytes(),b"fixture4")
        self.record(full)
        info,shape=compare_resume84.compare(resumed,full)
        self.assertEqual((info["reused_steps"],info["executed_steps"],shape["features"]),(4,1,5))
        (resumed/"continued4.Z3PRT").write_bytes(b"changed")
        with self.assertRaises(ValueError):flow.check_input(resumed,before_open=True)
        hdr=model_job.header([self.job],json.dumps,flow)
        self.assertIn("#define ZW_RESUME_AT 4",hdr)
        self.assertIn("#define ZW_RESUME_SHAPE {4,400,0,0,0,10,10,4}",hdr)
        self.assertNotIn("#define ZW_SAVE_EVERY",hdr)
        (full/"pack/B.stp").write_bytes(b"changed")
        with self.assertRaises(ValueError):compare_resume84.compare(resumed,full)

    def test_prefix_and_parameters(self):
        changed=deepcopy(self.job)
        changed["steps"][3]["args"][5]=2
        flow=resume84.Recovery(changed,3,self.source)
        self.assertEqual((flow.done,flow.points),(2,[3]))
        self.assertIn("#define ZW_SAVE_EVERY 3",list(flow.macros()))
        changed["steps"][0]["args"][5]=2
        for alt in (changed,dict(self.job,name="C"),dict(self.job,material="N")):
            with self.assertRaises(ValueError):resume84.Recovery(alt,3,self.source)

    def test_source_binding(self):
        for leaf in ("input.json","plan.json","read.log","guard.log","checkpoint4.Z3PRT"):
            path=self.source/leaf
            old=path.read_bytes()
            path.write_bytes(old+b" ")
            with self.subTest(leaf=leaf),self.assertRaises(ValueError):
                resume84.Recovery(self.job,2,self.source)
            path.write_bytes(old)
        flow=resume84.Recovery(self.job,2,self.source)
        (self.source/"checkpoint4.Z3PRT").write_bytes(b"swapped")
        with self.assertRaises(ValueError):flow.prepare(self.source)

    def test_strict_suffix(self):
        out=self.root/"suffix"
        flow,rows=self.record(out,self.source)
        prefix=rows[:3]
        for invalid in (prefix+rows[4:],prefix+[["building","0","1"]]+rows[3:],
                        prefix+[rows[3][:3]+["401"]+rows[3][4:]]+rows[4:]):
            with self.assertRaises(ValueError):flow.completed(out,invalid)

    def test_dry_run_and_validation(self):
        target=self.root/"preview"
        argv=[str(self.source/"input.json"),"--from",str(self.source),"--out",str(target)]
        with redirect_stdout(StringIO()) as printed:
            self.assertEqual(resume84.main(argv),0)
        self.assertIn("待建 1 步",printed.getvalue())
        self.assertFalse(target.exists())
        with self.assertRaises(ValueError):resume84.main(argv+["--every","-1"])
        with self.assertRaises(ValueError):
            model_job.build(self.spec+[dict(self.spec[0],name="C")],checkpoint_every=1)
        self.assertNotIn("ZW_SAVE_EVERY",model_job.header([self.job],json.dumps))

    def session_files(self,folder,*,failed=False):
        """Only the per-task directory is available to a resume reader."""
        root=self.root/folder
        root.mkdir()
        for leaf in ("input.json","plan.json","checkpoint2.Z3PRT","checkpoint4.Z3PRT"):
            (root/leaf).write_bytes((self.source/leaf).read_bytes())
        lines=(self.source/"read.log").read_text().splitlines()
        if failed:
            lines=lines[:lines.index("building\t4\t1")+1]+["end\t1"]
        (root/"read.log").write_text("\n".join(lines)+"\n")
        status="failed task host exit confirmed" if failed else "callback completed and task unloaded"
        (root/"guard.log").write_text(
            "2026-01-01 00:00:01 session 7 host round 12 task local feature_batch\n"
            "2026-01-01 00:00:02 temporary task returned True\n"
            f"2026-01-01 00:00:03 {status} 7 local\n")
        return root

    def test_session_seal_and_reuse(self):
        for folder in ("success","failure","interrupted"):
            root=self.session_files(folder,failed=folder!="success")
            if folder=="interrupted":
                log=root/"read.log"
                log.write_text(log.read_text().removesuffix("end\t1\n"))
            self.assertEqual(resume_state84.seal(root,self.job),[2,4])
            self.assertEqual(resume84.Recovery(self.job,0,root).done,4)

    def test_session_reject_wrong_identity_or_status(self):
        for failed in (False,True):
            root=self.session_files("bad"+str(failed),failed=failed)
            guard=root/"guard.log"
            head,middle,tail=guard.read_text().splitlines()
            wrong="callback completed and task unloaded" if failed else "failed task host exit confirmed"
            for lines in (
                [head.replace("session 7","session 8"),tail],
                [head.replace("task local","task other"),tail],
                [head.replace("feature_batch","seat83"),tail],
                [head,tail.replace("7 local","8 local")],
                [head,tail.replace("7 local","7 other")],
                [head,f"2026-01-01 00:00:03 {wrong} 7 local"],
                [head,"2026-01-01 00:00:03 exit confirmed 7"],
                [head,middle], [head,tail,middle], [head,head,tail], [head,tail,tail]):
                guard.write_text("\n".join(lines)+"\n")
                with self.subTest(lines=lines),self.assertRaises(ValueError):
                    resume_state84.seal(root,self.job)
                self.assertFalse((root/"checkpoints.json").exists())

    def test_standalone_still_requires_exit(self):
        root=self.session_files("standalone")
        for record in ("callback completed and task unloaded 7 local",
                       "failed task host exit confirmed 7 local","exit confirmed 8"):
            (root/"guard.log").write_text(f"test started 7 local fixture\ntest {record}\n")
            with self.assertRaises(ValueError):resume_state84.seal(root,self.job)


if __name__=="__main__":
    unittest.main()
