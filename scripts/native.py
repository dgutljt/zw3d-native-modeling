"""Windows SDK actions. Fresh process by default, explicit local session when scoped."""
from contextlib import contextmanager
from contextvars import ContextVar
import ctypes as c
from ctypes import wintypes as w
import hashlib
import client_config
import os
from pathlib import Path
import secrets
import shutil
import subprocess as sp
import sys
import time
from runtime83 import Phases, child_environment, process_ids, session_status

_session = None
_lean = ContextVar("lean_pch", default=None)


@contextmanager
def foreground(controller):
    """Only an in-process controller can opt in. No environment or path lookup."""
    global _session
    check(_session is None, "Nested native controller")
    _session = controller
    try:
        yield
    finally:
        _session = None


@contextmanager
def single_host(run, *, eligible=True):
    """Use one authenticated host for a new job or its own batched history.

    Existing controllers own their shutdown. Never use a second path on
    failure, and finish shutdown before publishing a standalone receipt.
    """
    opt = _lean.get()
    if (not eligible or _session is not None or opt is None or not opt.fast
            or run not in (opt.root, opt.root/"history")
            or len(local_bytes(str(run/"_host"))) >= 152):
        yield
        return
    from session_bridge import Session
    local = Session()
    try:
        local.begin(run)
        with foreground(local):
            yield
        local.finish()
    finally:
        local.close()


def host_environment(run, token, channel):
    # Pass the private MAC key only to the host, never via arguments or files.
    block = child_environment(run, token)[:]
    fields = [f for f in block.split("\0") if f and not f.upper().startswith("ZW_NATIVE_CHANNEL=")]
    fields.append("ZW_NATIVE_CHANNEL=" + channel)
    return c.create_unicode_buffer("\0".join(sorted(fields, key=str.upper)) + "\0")

def check(value, msg):
    if not value:
        raise RuntimeError(msg)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


_LOCAL_CODEC = "mbcs"


def local_bytes(s):
    """The Windows SDK consumes narrow strings. Reject lossy conversions before use."""
    message = ("中望本机编码不能保留该文本，请使用可表示的路径、零件名和材料名"
               " (try an ASCII path, part name and material)")
    try:
        raw = s.encode(_LOCAL_CODEC, errors="strict")
        check(raw.decode(_LOCAL_CODEC, errors="strict") == s and b"\0" not in raw, message)
    except UnicodeError as exc:
        raise RuntimeError(message) from exc
    return raw


def literal(s):
    raw = local_bytes(s)
    return '"' + ''.join(f'\\x{v:02x}' for v in raw) + '"'


def resolve_tools():
    check(sys.platform=="win32" and c.sizeof(c.c_void_p)==8, "Native actions require 64-bit Windows Python")
    # Direct quick.py / zw3d.py calls must obey the same selection policy as client.py.
    selected = client_config.select(Path(__file__).resolve().parents[1])
    return Path(selected["home"]), Path(selected["zig"])


def build(run, mode, header):
    phases=Phases()
    check(mode in {"append85","select84","locate83","drive83","path83","seat83","hybrid","config82","turn","inspect","gear","features","feature_fields","feature_batch","assemble","rename","bevel","drive","bearing","housing","spline","movie","explode","edit","quick_batch","direct_edit","webgear","involute","clash","audit","drawing_wheel","exchange","blind_fit"},"Unsupported native action")
    if _session is not None:
        _session.check_build(run, mode)
    z,zig=resolve_tools()
    source=Path(__file__).resolve().parent.parent/"assets"
    name="ZT"+secrets.token_hex(6)
    token=secrets.token_hex(20)
    check(len(local_bytes(str(run)))<152, "Use a shorter work path")
    (run/'config.h').write_text(
        f'#define SESSION "{name}"\n#define BEGIN_JOB {name}Init\n#define END_JOB {name}Exit\n'
        f'#define TOKEN "{token}"\n#define JOB_INCLUDE "{mode}.inc"\n'
        f'static const char* work={literal(str(run))};\n',encoding='ascii')
    (run/'part.h').write_text(header,encoding="ascii")
    assets=[mode+".inc"]
    if mode in ("select84","append85"):assets.extend(["select84_scan.inc","locate83.inc","direct_edit.inc","edit.inc"])
    if mode=="seat83":assets.extend(["direct_edit.inc","edit.inc"])
    if mode=="drive83":
        assets.extend(["section_drive.inc","drive83_check.inc"])
        if header.startswith("#define PLATE90\n"):
            assets.extend(["plate90.inc","feature_fields.inc"])
        else:
            assets.extend(["drive83_section.inc","drive83_ring.inc"])
    if mode=="path83":assets.extend(["path83_body.inc","path83_ends.inc"])
    if mode=="locate83":assets.extend(["direct_edit.inc","edit.inc"])
    if mode=="blind_fit":assets.extend(["assemble.inc","inspect.inc"])
    if mode=="exchange":
        assets.extend(["assemble.inc","inspect.inc"] if "#define IMPORT_TREE" in header else ["split_shapes.inc"])
    if mode=="drawing_wheel" and "#define THREAD_SURFACES" in header:assets.append("tap_surfaces.inc")
    if mode in ("quick_batch","direct_edit"):assets.append("edit.inc")
    if mode=="feature_batch" and header.startswith("#define ZW_QUERY_FIELDS\n"):
        assets.append("feature_fields.inc")
    if mode in ("assemble","rename","drive","movie","explode","clash","audit"):assets.append("inspect.inc")
    if mode in ("housing","feature_batch"):assets.append("features.inc")
    if mode in ("features","housing","feature_batch"):assets.extend(["feature_base.inc","section_drive.inc","spatial.inc"])
    if mode in ("spline","involute"):assets.append("turn.inc")
    if mode=="webgear":assets.append("gear.inc")
    if mode=="movie":assets.append("drive.inc")
    if mode=="explode":assets.append("assemble.inc")
    if "#define MESH_OUTPUT" in header:assets.append("mesh.inc")
    for s in assets:
        shutil.copyfile(source/s,run/s)
    shutil.copyfile(source/("plugin.cpp" if _session is None else "session_task.cpp"),run/"plugin.cpp")
    job = _compile(run,z,zig,name,token,phases)
    if _session is not None:
        _session.register(run,mode,job)
    return job


def build_host(run):
    phases=Phases()
    z,zig=resolve_tools()
    name="ZT"+secrets.token_hex(6)
    token=secrets.token_hex(20)
    check(len(local_bytes(str(run)))<152, "Use a shorter host path")
    (run/"config.h").write_text(
        f'#define SESSION "{name}"\n#define BEGIN_JOB {name}Init\n#define END_JOB {name}Exit\n'
        f'#define TOKEN "{token}"\nstatic const char* work={literal(str(run))};\n',encoding="ascii")
    shutil.copyfile(Path(__file__).resolve().parents[1]/"assets/session_host.cpp",run/"plugin.cpp")
    return _compile(run,z,zig,name,token,phases,host=True)


def _session_pch(run, flags, invoke, log):
    """Share only SDK declarations between this controller's host and fresh tasks."""
    if _session is None:
        return []
    cache = getattr(_session, "_sdk_pch", None)
    try:
        if cache is None:
            _session._sdk_pch = False  # one attempt per controller
            # A new task directory, no config.h, part.h, identifiers or job code.
            header = run / "temp" / "sdk.h"
            pch = header.with_suffix(".pch")
            with header.open("x", encoding="ascii") as stream:
                stream.write('#define WIN32_LEAN_AND_MEAN\n#include <windows.h>\n'
                             '#include <stdio.h>\n#include <string.h>\n#include <math.h>\n'
                             '#include <VxApi.h>\n#include <zwapi_entity.h>\n')
            trial = _lean.get()
            private = trial.allocate(run) if trial else None
            command = flags + ["-x", "c++-header", "-c", str(header), "-o", str(pch)]
            rc = invoke(command, private) if private else invoke(command)
            if rc:
                log.write(b"sdk_pch=unavailable\n")
                return []
            cache = _session._sdk_pch = (flags, pch, digest(pch))
            if private:
                trial.record(_session, private, cache[2])
            log.write(b"sdk_pch=created\n")
        elif cache:
            previous, pch, expected = cache
            if (flags != previous or pch.resolve() != pch or pch.stat().st_nlink != 1
                    or digest(pch) != expected):
                _session._sdk_pch = False
                log.write(b"sdk_pch=invalidated\n")
                return []
            log.write(b"sdk_pch=reused\n")
        return ["-include-pch", str(pch)] if cache else []
    except OSError:
        _session._sdk_pch = False
        log.write(b"sdk_pch=unavailable\n")
        return []


def _compile(run,z,zig,name,token,phases,*,host=False):
    temp=run/"temp"
    temp.mkdir()
    env=dict(os.environ,TEMP=str(temp),TMP=str(temp),ZIG_LOCAL_CACHE_DIR=str(run/"zig-local"))
    selected = client_config.compiler_cache(run)
    if selected is not None:
        env["ZIG_GLOBAL_CACHE_DIR"] = selected
    elif not env.get("ZIG_GLOBAL_CACHE_DIR"):
        cache_root=run.parent.parent if host else run.parent
        env["ZIG_GLOBAL_CACHE_DIR"]=str(cache_root/".zw-zig-cache")
    dll=run/(name+".dll")
    flags=[str(zig),"c++","-std=c++17","-O1","-fno-exceptions","-fno-rtti",
         "-nostdlib++","-Wno-deprecated-declarations","-Wno-writable-strings",
         "-I",str(z/"api/inc")]
    cmd=["-shared","plugin.cpp",str(z/"ZW3D.lib"),"-luser32","-o",dll.name]
    if host:cmd.append("-lbcrypt")
    # Bound the compiler's initial runtime build; do not restrict the later CAD process.
    mask,system=c.c_size_t(),c.c_size_t()
    k=c.windll.kernel32
    current=w.HANDLE(-1)
    if k.GetProcessAffinityMask(current,c.byref(mask),c.byref(system)):
        bits=mask.value
        first=bits&-bits
        bits-=first
        k.SetProcessAffinityMask(current,c.c_size_t(first|(bits&-bits)))
    try:
        with (run/"compile.log").open('wb') as f:
            def invoke(args, private=None):
                f.flush()
                child = dict(env, ZIG_LOCAL_CACHE_DIR=str(private)) if private else env
                return sp.run(args,cwd=run,env=child,stdout=f,stderr=sp.STDOUT,
                              creationflags=sp.CREATE_NO_WINDOW,timeout=480).returncode
            phases.mark("prepare")
            pch = _session_pch(run, flags, invoke, f)
            if _session is not None:
                phases.mark("sdk_headers")
            rc=invoke(flags + pch + cmd)
            if pch and rc:
                # Compiler/SDK changed or an optional header needs the full SDK.
                _session._sdk_pch = False
                f.write(b"sdk_pch=retry_without_pch\n")
                rc=invoke(flags + cmd)
            phases.mark("zig")
            f.write((phases.summary()+"\n").encode("ascii"))
    finally:
        if mask.value:k.SetProcessAffinityMask(current,mask)
    check(rc==0 and dll.is_file(),f"Build failed, inspect {run/'compile.log'}")
    return z,name,token,dll,digest(dll)


class Startup(c.Structure):
    _fields_=[('cb',w.DWORD),('reserved',w.LPWSTR),('desktop',w.LPWSTR),('title',w.LPWSTR),
             ('coords',w.DWORD*7),('flags',w.DWORD),('show',w.WORD),('reserved2',w.WORD),
             ('p',c.c_void_p),('std',w.HANDLE*3)]

class Process(c.Structure):
    _fields_=[('hp',w.HANDLE),('ht',w.HANDLE),('pid',w.DWORD),('tid',w.DWORD)]


def listeners():
    result=set()
    # TCP_TABLE_OWNER_PID_LISTENER; compare both address families.
    for fam,stride,offset in [(2,24,8),(23,56,20)]:
        size=w.DWORD()
        for _ in range(6):
            buf=c.create_string_buffer(max(size.value,4))
            rc=c.windll.iphlpapi.GetExtendedTcpTable(buf,c.byref(size),False,fam,3,0)
            if not rc:break
            check(rc==122,f"TCP ownership query failed ({rc})")
        check(rc==0,"Cannot confirm port ownership")
        for i in range(int.from_bytes(buf[:4],"little")):
            row=buf[4+i*stride:4+(i+1)*stride]
            if int.from_bytes(row[offset:offset+2],"big")==8000:
                result.add(int.from_bytes(row[-4:],"little"))
    return result


def queue_ms():
    """Explicit, process-local wait for another SDK job using our mutex."""
    seconds=os.environ.get("ZW3D_QUEUE_SECONDS","0")
    check(seconds.isascii() and seconds.isdecimal() and len(seconds)<=3 and int(seconds)<=600,
          "ZW3D_QUEUE_SECONDS must be 0..600")
    return 1000*int(seconds)


def execute(run,z,name,token,dll,expected):
    """Temporarily register only this build. Never attach to a running user's session."""
    if _session is not None:
        return _session.execute(run,z,name,token,dll,expected)
    phases=Phases()
    k=c.WinDLL("kernel32",use_last_error=True)
    u=c.WinDLL("user32",use_last_error=True)
    u.CreateDesktopW.restype=k.CreateMutexW.restype=w.HANDLE
    H=w.HANDLE
    target=Path(os.environ["APPDATA"])/"ZWSOFT/ZW3D/ZW3D 2026/custom/apilibs"/dll.name
    check(target.parent.is_dir() and not target.exists(),"No free ZW3D 2026 user plugin slot")
    check(target.parent.resolve()==target.parent and run.drive==target.drive,
          "Use a non-redirected work directory on the same drive as APPDATA")
    check(digest(dll)==expected and not (run/'read.log').exists(),"Unexpected run files")
    log=run/"read.log"
    pi=Process()
    def record(*args):
        with (run/"guard.log").open("a",encoding="utf-8") as f:
            print(time.strftime("%Y-%m-%d %H:%M:%S"),*args,file=f)
    def live():
        return pi.hp and k.WaitForSingleObject(H(pi.hp),0)==258
    def identity():
        if not live() or not log.exists():return False
        exe=c.create_unicode_buffer(2048)
        n=w.DWORD(len(exe))
        if not k.QueryFullProcessImageNameW(H(pi.hp),0,exe,c.byref(n)):return False
        return Path(exe.value)==z/"zw3d.exe" and session_status(log,name,pi.pid,token)[0]
    timeout=queue_ms()
    lock=k.CreateMutexW(None,False,r"Local\ZW3D_2026_NativeModeling")
    check(lock, "Cannot create session lock")
    phases.mark("setup")
    if k.WaitForSingleObject(H(lock),timeout) not in (0,128):
        k.CloseHandle(H(lock))
        raise RuntimeError("Another SDK job owns the lock")
    desk=None
    try:
        phases.mark("queue")
        check(not process_ids() and not listeners(),"ZW3D or port 8000 is already in use; left untouched")
        desk=u.CreateDesktopW(name,None,None,0,0x1ff,None)
        if not desk:raise c.WinError(c.get_last_error())
        si=Startup()
        si.cb=c.sizeof(si);si.desktop=name;si.flags=1;si.show=0
        env=child_environment(run,token)
        phases.mark("preflight")
        dll.rename(target)  # no overwrite on Windows; unique session name
        try:
            if not k.CreateProcessW(str(z/"zw3d.exe"),None,None,None,False,0x400,env,
                                    str(run),c.byref(si),c.byref(pi)):
                raise c.WinError(c.get_last_error())
            record("started",pi.pid,name,run,z)
            for _ in range(600):
                if not live() or identity():break
                time.sleep(.4)
        finally:
            check(target.is_file() and digest(target)==expected,"Plugin changed; cannot restore automatically")
            target.rename(dll)
            restored=not target.exists() and digest(dll)==expected
            record("temporary plugin returned",restored)
            check(restored,"Could not confirm plugin return; no command sent")
            if timeout:record("queue_seconds",phases.values["queue"]/1000)
        check(identity(),"No matching SDK session record at startup. Check guard.log and system load.")
        phases.mark("startup")
        for _ in range(90):
            check(identity(),"SDK session lost before port confirmation")
            owners=listeners()
            if owners=={pi.pid}:break
            check(not owners,"Another process owns port 8000; no command sent")
            time.sleep(.5)
        else:
            raise RuntimeError("No exclusive listener on port 8000; no command sent")
        phases.mark("listener")
        # A listening port and an idle window can both precede SDK readiness.
        check(k.WaitForSingleObject(H(pi.hp),6000)==258,"SDK session ended before dispatch")
        phases.mark("settle")
        # SDK transport success alone does not imply callback execution. The plugin
        # also guards against duplicate delivery. Never retry once it started.
        def acknowledged():
            return session_status(log,name,pi.pid,token)[1]
        with os.add_dll_directory(str(z)):
            n=c.c_int()
            msg=c.c_char_p()
            lib=c.CDLL(str(z/"ZW3D_Remote.dll"))
            for attempt in range(2):
                if acknowledged() or not live():break
                check(identity() and process_ids()=={pi.pid} and listeners()=={pi.pid},
                      "Cannot confirm exclusive session/port; no command sent")
                record("verified pid, exe, private desktop, token, work directory and TCP owner",pi.pid)
                if acknowledged() or not live():break
                # The SDK transport may change the caller's working directory.
                previous_dir=os.getcwd()
                try:
                    rc=lib.ZW3dMacro(b"local",f'[vxSend,"~{name}"]'.encode("ascii"),c.byref(n),c.byref(msg))
                finally:
                    os.chdir(previous_dir)
                record("dispatch",attempt+1,rc)
                for _ in range(30):
                    if not live() or acknowledged():break
                    time.sleep(.4)
        check(acknowledged(),"No SDK callback after two attempts; see guard.log")
        phases.mark("dispatch_ack")
        check(k.WaitForSingleObject(H(pi.hp),300000)==0,"Exit not confirmed; see guard.log")
        check(pi.pid not in listeners() and not target.exists(),"Session cleanup incomplete")
        phases.mark("until_exit")
        record(phases.summary())
        record("exit confirmed",pi.pid)
        with log.open(encoding="mbcs") as f:
            rows=[line.rstrip("\n").split("\t") for line in f]
        check(rows[:2]==[["session",name,str(pi.pid),token],["begin",name]]
              and rows[-1]==["end","0"], f"SDK action incomplete; inspect {log}")
    finally:
        if live():record("warning: session still running; not forcing termination",pi.pid)
        for handle in (pi.ht,pi.hp):
            if handle:k.CloseHandle(H(handle))
        if desk:u.CloseDesktop(H(desk))
        k.ReleaseMutex(H(lock));k.CloseHandle(H(lock))
    return rows
