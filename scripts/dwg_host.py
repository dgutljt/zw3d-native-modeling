"""Trusted scratch DWG to DXF with a new ZWCAD Mechanical 2026 process on a private desktop."""
import sys,time,json,traceback,uuid,subprocess,math
from pathlib import Path
root=Path(__file__).resolve().parent
# The private worker uses isolated Python (-I) with no script directory on sys.path.
if sys.path[:1]!=[str(root)]:
    sys.path.insert(0,str(root))
import client_config
install=client_config.zwcad_install()
exe=install/"Zwcadm"/"ZwcadmStart.exe"
import win32api,win32process,win32event,win32gui,win32con,win32com.client,pythoncom
import ctypes as c
from ctypes import wintypes as w
progid='ZWCAD.Application.2026'
u=c.WinDLL("user32",use_last_error=True)
k=c.WinDLL("kernel32",use_last_error=True)
u.CreateDesktopW.restype=w.HANDLE
u.CreateDesktopW.argtypes=[w.LPCWSTR,w.LPCWSTR,c.c_void_p,w.DWORD,w.DWORD,c.c_void_p]
u.GetThreadDesktop.restype=w.HANDLE
u.CloseDesktop.argtypes=[w.HANDLE]
u.GetUserObjectInformationW.argtypes=[w.HANDLE,c.c_int,c.c_void_p,w.DWORD,c.POINTER(w.DWORD)]
CB=c.WINFUNCTYPE(w.BOOL,w.HWND,w.LPARAM)
u.EnumDesktopWindows.argtypes=[w.HANDLE,CB,w.LPARAM]
k.CloseHandle.argtypes=[w.HANDLE]
k.OpenProcess.restype=w.HANDLE
k.QueryFullProcessImageNameW.argtypes=[w.HANDLE,w.DWORD,w.LPWSTR,c.POINTER(w.DWORD)]
def path_of(pid):
    h=k.OpenProcess(0x1000,False,pid)
    if not h:return ''
    buf=c.create_unicode_buffer(2048); n=w.DWORD(len(buf))
    try:return buf.value if k.QueryFullProcessImageNameW(h,0,buf,c.byref(n)) else ''
    finally:k.CloseHandle(h)
def windows(hdesk):
    results=[]
    @CB
    def collect(h,arg):
        try:
            tid,pid=win32process.GetWindowThreadProcessId(h)
            title=win32gui.GetWindowText(h)
            if title or win32gui.IsWindowVisible(h):
                results.append([h,pid,win32gui.GetClassName(h)[:55],title[:110],int(win32gui.IsWindowVisible(h))])
        except Exception:pass
        return True
    u.EnumDesktopWindows(hdesk,collect,0)
    return results
def emit(*x):print(*x,flush=True)
def hosts():
    return [(pid,pa) for pid in win32process.EnumProcesses() if (pa:=path_of(pid)) and Path(pa).name.lower() in ('zwcad.exe','zwcadmstart.exe')]
def hostcheck(app,name):
    hwnd=int(app.HWND)
    _,pid=win32process.GetWindowThreadProcessId(hwnd)
    if not any(h==hwnd and p==pid and '中望机械CAD 2026' in title for h,p,_,title,_ in windows(desk)):raise AssertionError("Desktop mismatch")
    if not (Path(path_of(pid))==install/'ZWCAD.exe' and app.Name=='ZWCADM' and str(app.Version)=='2026'):raise AssertionError("Wrong application")
    return pid
def own_doc(doc,p):
    if Path(doc.FullName).resolve()!=p.resolve(): raise RuntimeError("Wrong drawing")
def perform(app,out,name):
    global target
    pid=hostcheck(app,name)
    docs=app.Documents
    if any(d.FullName for d in docs):raise RuntimeError("Nonempty session")
    target=p=out/'copy.dwg'
    dest=out/'decoded.dxf'
    if not p.is_file() or p.is_symlink() or dest.exists():raise RuntimeError("Wrong scratch copy")
    doc=docs.Open(str(p),True)
    own_doc(doc,p)
    hostcheck(app,name)
    emit("Reading",p,pid,app.Version,doc.ModelSpace.Count)
    doc.SaveAs(str(dest),65) # ZWCAD zc2018_dxf
    target=dest
    own_doc(doc,dest)
    (out/'cad.json').write_text(json.dumps(dict(pid=pid,desktop=name,version=str(app.Version),model_count=int(doc.ModelSpace.Count))),encoding='utf8')

def get_label(h):
    t=c.create_unicode_buffer(340);r=c.c_size_t()
    u.SendMessageTimeoutW(w.HWND(h),13,340,c.byref(t),2,750,c.byref(r))
    return t.value
def keep_defaults():
    for h,p,cl,title,vis in windows(desk):
        if vis and cl=='#32770' and title=='文件关联警告' and Path(path_of(p))==install/'ZWCAD.exe':
            if '是否将.dwg文件重新关联到ZWCADM' in get_label(win32gui.GetDlgItem(h,30055)):
                no=win32gui.GetDlgItem(h,7)
                if get_label(no)=='否(&N)' and win32gui.SendMessage(win32gui.GetDlgItem(h,30056),240,0,0)==0:
                    win32gui.PostMessage(h,win32con.WM_COMMAND,7,no)
                    emit('Kept current file association')
def spawn(args,name,wd):
    info=win32process.STARTUPINFO();info.lpDesktop=name
    info.dwFlags=win32con.STARTF_USESHOWWINDOW;info.wShowWindow=win32con.SW_HIDE
    return win32process.CreateProcess(args[0],subprocess.list2cmdline(args),None,None,False,0x08000000,None,str(wd),info)
def worker(name,out):
    global desk
    u.OpenDesktopW.restype=w.HANDLE
    u.OpenDesktopW.argtypes=[w.LPCWSTR,w.DWORD,w.BOOL,w.DWORD]
    desk=u.OpenDesktopW(name,0,False,0x41)
    if not desk:raise c.WinError(c.get_last_error())
    app=None;pid=None
    try:
        if hosts():raise RuntimeError("A CAD session is already running. Leave it alone.")
        hp,ht,launcher,tid=spawn([str(exe)],name,exe.parent)
        emit('Isolated start',name,launcher)
        start=time.monotonic()
        while time.monotonic()-start<100:
            keep_defaults()
            if any(r[4] and '中望机械CAD 2026' in r[3] for r in windows(desk)):
                try:
                    ob=win32com.client.GetActiveObject(progid)
                    if hostcheck(ob,name) and ob.Documents.Count:
                        pid=hostcheck(ob,name);app=ob;break
                except (pythoncom.com_error,AttributeError,OSError,AssertionError):pass
            time.sleep(.6)
        if app is None:
            emit([(r[1],r[2],r[3][:65]) for r in windows(desk) if r[4]])
            raise RuntimeError("No verified isolated CAD process")
        time.sleep(2.5)
        perform(app,out,name)
    finally:
        try:
            if app is not None and hostcheck(app,name)==pid:
                for doc in list(app.Documents):
                    if doc.FullName and Path(doc.FullName)==globals().get('target'):doc.Close(False)
                if not any(d.FullName for d in app.Documents):app.Quit()
                for _ in range(60):
                    if not path_of(pid):break
                    time.sleep(.4)
                if path_of(pid):raise RuntimeError("CAD exit unconfirmed")
                emit('CAD exited',True)
        finally:
            u.CloseDesktop(desk)
def convert(out):
    if client_config.zwcad_install()!=install:raise RuntimeError("ZWCAD_HOME changed, restart the reader")
    if hosts():raise RuntimeError('CAD already open. Skipped.')
    lock=win32event.CreateMutex(None,False,r'Local\ZW5_ZWCAD_2026')
    if win32event.WaitForSingleObject(lock,0) not in (0,128):raise RuntimeError('Another drawing reader is running')
    try:
        name='ZWDG_'+uuid.uuid4().hex
        h=u.CreateDesktopW(name,None,None,0,0x1ff,None)
        if not h:raise c.WinError(c.get_last_error())
        try:
            hp,ht,proc,tid=spawn([sys.executable,'-I','-B','-X','utf8',str(Path(__file__).resolve()),name,str(out.absolute())],name,root)
            if win32event.WaitForSingleObject(hp,195000)!=0:raise RuntimeError('Timed out. Inspect worker.log before retry.')
            log=(out/'worker.log').read_text(encoding='utf8')
            if win32process.GetExitCodeProcess(hp) or 'CAD exited True' not in log or not (out/'cad.json').is_file():
                raise RuntimeError(log[-1500:])
        finally:u.CloseDesktop(h)
    finally:win32event.ReleaseMutex(lock)

if __name__=='__main__':
    name,out=sys.argv[1],Path(sys.argv[2])
    if not (name.startswith("ZWDG_") and len(name)==37 and all(a in '0123456789abcdef' for a in name[5:])):raise ValueError("Not a private desktop")
    sys.stdout=sys.stderr=open(out/'worker.log','x',encoding='utf8',buffering=1)
    try:worker(name,out)
    except Exception:traceback.print_exc();sys.exit(1)
