"""Offline Windows.Media.Ocr reader for local PNGs. No browser or cloud OCR."""
import argparse
import json
import math
from pathlib import Path
import os
import re
import struct
import subprocess
import tempfile


def _invoke(args,scratch,input_bytes=None):
    env=dict(os.environ,TMP=str(scratch),TEMP=str(scratch))
    try:
        return subprocess.run([str(a) for a in args],input=input_bytes,
                              stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                              cwd=scratch,env=env,creationflags=subprocess.CREATE_NO_WINDOW,
                              timeout=90,check=False)
    except (OSError,subprocess.TimeoutExpired) as e:
        raise RuntimeError("Cannot run the local Windows OCR helper") from e


def _build(scratch):
    if os.name!="nt":
        raise RuntimeError("Local OCR requires Windows with an installed OCR language")
    import ctypes
    path=ctypes.create_unicode_buffer(32768)
    count=ctypes.windll.kernel32.GetWindowsDirectoryW(path,len(path))
    if not 0<count<len(path):
        raise RuntimeError("Windows directory unavailable")
    win=Path(path.value)
    fx=win/"Microsoft.NET/Framework64/v4.0.30319"
    csc=fx/"csc.exe"
    meta=win/"System32/WinMetadata"
    refs=[fx/(k+".dll") for k in ("System.Runtime","System.Runtime.WindowsRuntime","System.Web.Extensions")]
    refs.extend(meta/("Windows."+k+".winmd") for k in ("Foundation","Media","Graphics","Globalization","Storage"))
    src=Path(__file__).resolve().parents[1]/"assets"/"scan.cs"
    if not all(p.is_file() for p in [src,csc,*refs]):
        raise RuntimeError("Local OCR requires .NET Framework x64 and system WinMetadata")
    out=scratch/"ZwReadPng.exe"
    args=[csc,"/nologo","/target:exe","/optimize+","/platform:x64","/out:"+str(out),
          *["/reference:"+str(p) for p in refs],src]
    p=_invoke(args,scratch)
    if p.returncode or not out.is_file():
        details=(p.stdout+p.stderr).decode("mbcs","replace")
        raise RuntimeError("Windows OCR bridge did not compile. "+details[:1000])
    return out


def _png(path):
    source=Path(os.path.abspath(path))
    if str(source).startswith("\\\\") or source.suffix.lower()!=".png" or source.is_symlink():
        raise RuntimeError("Use a local PNG file")
    if not source.is_file() or source.resolve()!=source:
        raise RuntimeError("Missing, linked or nonlocal OCR input")
    with source.open("rb") as stream:
        if os.fstat(stream.fileno()).st_size>96*1024**2:
            raise RuntimeError("PNG file too large for this reader")
        header=stream.read(24)
        if len(header)!=24 or header[:16]!=b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR":
            raise RuntimeError("Invalid PNG header")
        width,height=struct.unpack(">II",header[16:])
        if not (0<width<=65535 and 0<height<=65535 and width*height<=100000000):
            raise RuntimeError("Use a smaller rendering of the page")
        return header+stream.read(),width,height


def _readable(text):
    # Keep superscripts, diameter marks, decimal commas and all OCR alternatives intact.
    text=text.translate(str.maketrans("．：＋－％／（）",".:+-%/()"))
    text=re.sub(r"(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])","",text)
    text=re.sub(r"(?<=\d)\s*\.\s*(?=\d)",".",text)
    return re.sub(r"\s*([±:])\s*",r"\1",text).strip()


def _parse(doc,w,h):
    if (doc["width"],doc["height"])!=(w,h):
        raise RuntimeError("Decoded page dimensions differ from PNG header")
    items=[]
    for line in doc["lines"]:
        words=line["words"]
        if not words:
            continue
        boxes=[word["bbox_px"] for word in words]
        for box in boxes:
            if (len(box)!=4 or not all(math.isfinite(x) for x in box)
                    or box[0]>box[2] or box[1]>box[3]):
                raise RuntimeError("Invalid OCR word coordinates")
        frame=[f(b[i] for b in boxes) for i,f in enumerate((min,min,max,max))]
        items.append(dict(text=_readable(line["text"]),raw_text=line["text"],bbox_px=frame,
                          words=words,language=doc["language"],text_angle_deg=doc["angle"],
                          recognized_px=[doc["recognized_width"],doc["recognized_height"]],
                          engine="Windows.Media.Ocr"))
    return items


def lines(path_to_png,language=None):
    """Return candidate text lines with pixel [left,top,right,bottom] and raw word boxes.

    Windows supplies no confidence scores. Keep the source image for manual checks.
    """
    if language is not None and (not isinstance(language,str) or not re.fullmatch(r"[A-Za-z0-9-]{2,35}",language)):
        raise ValueError("Use an installed Windows language tag such as zh-Hans-CN")
    image,width,height=_png(path_to_png)
    with tempfile.TemporaryDirectory(prefix="ZwReadPng-") as folder:
        scratch=Path(folder).resolve()
        exe=_build(scratch)
        result=_invoke([exe]+([language] if language else []),scratch,image)
        if result.returncode:
            raise RuntimeError("Windows.Media.Ocr failed. "+result.stderr.decode("utf-8","replace")[:1000])
        try:
            return _parse(json.loads(result.stdout.decode("utf-8")),width,height)
        except (ValueError,TypeError,KeyError) as e:
            raise RuntimeError("Invalid response from Windows.Media.Ocr") from e


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("png",type=Path)
    ap.add_argument("--language",help="Optional language tag, defaults to an installed Chinese language first")
    a=ap.parse_args()
    print(json.dumps(lines(a.png,a.language),ensure_ascii=True,indent=2))
