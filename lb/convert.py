"""S7: DOCX · PPTX (and HWP · HWPX when LibreOffice can read them) to PDF at upload.

From there a document takes the PDF path like any other: the PDF is what the screens show,
cite and annotate. The uploaded original is not kept. LibreOffice runs headless with its own
profile (LB_SOFFICE_PROFILE), one conversion at a time (two instances cannot share a profile).
On macOS it is handed fonts.conf so it sees the Mac's own fonts: headless it sees only the fonts
it ships with, and Korean text came out blank.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from . import config

OFFICE = (".docx", ".pptx")
# HWP · HWPX need the H2Orestart extension (and a Java runtime) in that profile; off unless LB_HWP=1
HANGUL = (".hwp", ".hwpx")
FONTS_CONF = Path(__file__).with_name("fonts.conf")   # macOS font folders, Apple SD Gothic Neo for Hangul
_lock = threading.Lock()


def soffice():
    for p in (config.SOFFICE, shutil.which("soffice"), "/Applications/LibreOffice.app/Contents/MacOS/soffice"):
        if p and os.access(p, os.X_OK):
            return p
    return None


def formats():
    """The extensions converted here, besides .pdf: none without LibreOffice."""
    if not soffice():
        return ()
    return OFFICE + (HANGUL if config.HWP else ())


def _env():
    """The environment LibreOffice runs in: on macOS, fonts.conf unless FONTCONFIG_FILE is already set."""
    env = dict(os.environ)
    if sys.platform == "darwin":
        env.setdefault("FONTCONFIG_FILE", str(FONTS_CONF))
    return env


def to_pdf(data: bytes, suffix: str, timeout: int = 180) -> bytes:
    exe = soffice()
    if not exe or suffix not in formats():
        raise ValueError(f"{suffix} 파일은 바꿀 수 없어요")
    profile = config.SOFFICE_PROFILE
    with _lock, tempfile.TemporaryDirectory(prefix="lb-convert-") as tmp:
        src = Path(tmp) / f"source{suffix}"
        src.write_bytes(data)
        try:
            subprocess.run([exe, f"-env:UserInstallation={profile.resolve().as_uri()}", "--headless", "--norestore",
                            "--convert-to", "pdf", "--outdir", tmp, str(src)],
                           capture_output=True, timeout=timeout, check=False, env=_env())
        except subprocess.TimeoutExpired:
            raise ValueError(f"{timeout}초 안에 끝나지 않았어요")
        out = Path(tmp) / "source.pdf"
        if not out.exists() or out.stat().st_size == 0:
            raise ValueError("변환 결과가 비어 있어요")
        return out.read_bytes()
