"""Offline failure checkpoint checks. Real staging and mmap, no CAD, DLL load or GUI."""
from pathlib import Path
import mmap
import os
import struct
import sys
import tempfile
from unittest.mock import Mock,patch
import unittest
import native
import session_bridge as bridge

class Session84Tests(unittest.TestCase):
    def test_startup_wait_requires_notice(self):
        host=bridge.Host()
        host.pi.hp=123
        wait=host.k=Mock()
        host.record=Mock()
        wait.WaitForSingleObject.return_value=258
        self.assertFalse(host._wait_startup(None))
        self.assertEqual(wait.WaitForSingleObject.call_args.args[-1],6000)
        for marker in (0,1,3):
            wait.reset_mock()
            with patch("session_host.time.monotonic_ns",
                       side_effect=[0,*range(0,6_000_000_001,50_000_000)]):
                self.assertFalse(host._wait_startup(lambda:marker))
            self.assertEqual(sum(c.args[-1] for c in wait.WaitForSingleObject.call_args_list),6000)
        wait.reset_mock()
        with patch("session_host.time.monotonic_ns",side_effect=[0,0,5_980_000_000,6_001_000_000]):
            self.assertFalse(host._wait_startup(lambda:1))
        self.assertEqual([c.args[-1] for c in wait.WaitForSingleObject.call_args_list],[50,20])
        wait.reset_mock()
        self.assertTrue(host._wait_startup(Mock(side_effect=[1,1,2])))
        self.assertEqual(wait.WaitForSingleObject.call_count,2)
        wait.WaitForSingleObject.return_value=0
        with self.assertRaises(RuntimeError):host._wait_startup(lambda:1)
        with self.assertRaises(RuntimeError):host._wait_startup(lambda:9)

    def test_ready_probe_is_separate_from_task(self):
        for invalid in ("", "pid", "code", "state"):
            with self.subTest(invalid=invalid),mmap.mmap(-1,304) as mem:
                s=bridge.Session()
                s.host=Mock(pid=42)
                s.slot=mem
                mem[301]=2
                def dispatch(ack):
                    self.assertFalse(ack())
                    self.assertEqual(struct.unpack("<III",mem[8:20]),(1,42,3))
                    self.assertFalse(any(mem[20:269]))
                    self.assertTrue(any(mem[269:301]))
                    self.assertEqual(mem[301],2)
                    if invalid=="pid":mem[12]=41
                    mem[:8]=struct.pack("<II",5 if invalid=="state" else 3,
                                        19 if invalid=="code" else 0)
                s.host.dispatch=dispatch
                if invalid:
                    with self.assertRaises(RuntimeError):s._send(3)
                else:s._send(3)
                s.host.verify.assert_called_once()
                self.assertEqual(s.jobs,0)
                self.assertEqual(s.seq,1)

    def run_case(self, fault="", mode="feature_batch"):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ,{"APPDATA":root}):
            root=Path(root).resolve()
            host=Mock(pid=42,ready=True,z=root,run=root/"_host")
            host.run.mkdir()
            run=root/"batch"
            run.mkdir()
            name="ZT0123456789ab"
            token="1"*40
            dll=run/(name+".dll")
            dll.write_bytes(b"synthetic inert job")
            log,guard=run/'read.log',run/'guard.log'
            marker=f"failed task host exit confirmed {host.pid} {name}"
            events=[]
            s=bridge.Session()
            s.slot=mmap.mmap(-1,304)
            s.host=host
            s.begin(run)
            job=(root,name,token,dll,native.digest(dll))
            s.register(run,mode,job)
            success=fault=="success"

            def dispatch(ack):
                seq,pid,action=struct.unpack("<III",s.slot[8:20])
                self.assertEqual(pid,42)
                self.assertFalse(ack())
                if action==2:
                    self.assertFalse((host.run/dll.name).exists())
                    self.assertTrue(dll.is_file())
                    self.assertNotIn(marker,guard.read_text('utf8'))
                    events.append("close")
                    s.slot[0]=5 if fault!="close ack" else 4
                    return
                self.assertEqual(seq,1)
                self.assertEqual(action,1)
                self.assertTrue((host.run/dll.name).is_file())
                lines=[f"session\t{name}\t{pid}\t{token}",f"begin\t{name}",
                       "make_start\t0","end\t"+str(int(not success))]
                if fault=="pid":lines[0]=lines[0].replace("42","43")
                if fault=="token":lines[0]+="a"
                if fault=="name":lines[1]+="b"
                if fault=="duplicate":lines.insert(2,lines[1])
                if fault=="trailing":lines.append("more")
                if fault=="end0":lines[-1]="end\t0"
                if fault=="end2":lines[-1]="end\t2"
                if fault!="missing":
                    log.write_bytes(("\r\n".join(lines)+("" if fault=="cut" else "\r\n")).encode("ascii"))
                if fault=="task changed":(host.run/dll.name).write_bytes(b"different")
                if fault=="request changed":s.slot[77]=7
                code=0 if success else (18 if fault=="unload" else 17)
                s.slot[:8]=struct.pack("<II",3 if success else 4,code)
                self.assertTrue(ack())
                events.append("callback")

            def release():
                events.append("release")
                self.assertNotIn(marker,guard.read_text('utf8'))
                if fault=="release":raise RuntimeError("ReleaseMutex failed")
            def wait():
                events.append("wait")
                if fault=="exit":raise RuntimeError("Exit not confirmed")
            host.dispatch.side_effect=dispatch
            host.wait_exit.side_effect=wait
            host.release.side_effect=release
            host.live.return_value=True
            try:
                if success:
                    rows=s.execute(run,*job)
                    self.assertEqual(rows[-1],["end","0"])
                    self.assertFalse(s.closed)
                    self.assertIn("callback completed and task unloaded",guard.read_text('utf8').splitlines()[-1])
                else:
                    with self.assertRaises(RuntimeError) as exc:
                        s.execute(run,*job)
                    if fault not in {"task changed","request changed","unload"}:
                        self.assertIn("code=17",str(exc.exception))
                text=guard.read_text('utf8')
                if not fault and mode=="feature_batch":
                    self.assertTrue(s.closed)
                    self.assertEqual(events,["callback","close","wait","release"])
                    self.assertEqual(text.splitlines()[-1][20:],marker)
                    self.assertEqual(text.count(marker),1)
                    s.close()
                    self.assertEqual(text,guard.read_text('utf8'))
                    host.release.assert_called_once()
                else:
                    self.assertNotIn(marker,text)
                    if fault in {"exit","release","close ack"}:
                        self.assertTrue(s.closed)
                        with self.assertRaises(RuntimeError):s.close()
                        host.release.assert_called_once()
                    else:
                        self.assertFalse(s.closed)
                        host.release.assert_not_called()
            finally:
                if not s.slot.closed:s.slot.close()

    def test_failure_sealed_after_exit(self):self.run_case()
    def test_success_not_closed(self):self.run_case("success")
    def test_other_modes_never_sealed(self):
        for m in bridge.MODES-{"feature_batch"}:
            with self.subTest(mode=m):self.run_case(mode=m)
    def test_fails_closed(self):
        for fault in ("pid","name","token","duplicate","trailing","end0","end2","missing",
                      "cut","task changed","request changed","unload","close ack","exit","release"):
            with self.subTest(fault=fault):self.run_case(fault)
if __name__=="__main__":unittest.main()
