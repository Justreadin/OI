"""Content validation and optional mandatory ClamAV scanning for evidence uploads."""
from __future__ import annotations
import io, os, socket, zipfile

MAX_UNCOMPRESSED=100*1024*1024

def validate_upload(data:bytes, filename:str, declared_mime:str):
    name=(filename or "").lower(); mime=(declared_mime or "").lower()
    if not data: raise ValueError("Empty uploads are not accepted")
    if data.startswith(b"%PDF-"):
        if not name.endswith(".pdf") or mime!="application/pdf": raise ValueError("PDF content, extension and MIME type must agree")
        if b"%%EOF" not in data[-2048:]: raise ValueError("PDF file is incomplete or malformed")
        return "application/pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        if not name.endswith(".png") or mime!="image/png": raise ValueError("PNG content, extension and MIME type must agree")
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        if not name.endswith((".jpg",".jpeg")) or mime!="image/jpeg": raise ValueError("JPEG content, extension and MIME type must agree")
        return "image/jpeg"
    if data.startswith(b"PK\x03\x04"):
        if not name.endswith(".docx") or mime!="application/vnd.openxmlformats-officedocument.wordprocessingml.document": raise ValueError("Only standard DOCX archives are accepted")
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                infos=z.infolist(); total=sum(i.file_size for i in infos)
                if total>MAX_UNCOMPRESSED or len(infos)>5000: raise ValueError("Office document exceeds safe archive limits")
                names=set(z.namelist())
                if "[Content_Types].xml" not in names or "word/document.xml" not in names: raise ValueError("Invalid DOCX package")
                if any("vbaProject" in n for n in names): raise ValueError("Macro-enabled documents are not accepted")
        except zipfile.BadZipFile as exc: raise ValueError("Invalid DOCX archive") from exc
        return mime
    if data.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        raise ValueError("Legacy binary Word documents are not accepted; convert to a standard DOCX or PDF")
    if name.endswith(".txt") and mime=="text/plain":
        try: data.decode("utf-8")
        except UnicodeDecodeError as exc: raise ValueError("Text evidence must be valid UTF-8") from exc
        if b"\x00" in data: raise ValueError("Binary content is not accepted as text")
        return mime
    raise ValueError("File signature does not match an accepted evidence format")

def clamav_scan(data:bytes, host:str, port:int=3310, timeout:int=20):
    """ClamAV INSTREAM protocol. Raises on scanner errors; never silently passes."""
    if not host: raise RuntimeError("ClamAV scanner is not configured")
    with socket.create_connection((host,port),timeout=timeout) as sock:
        sock.settimeout(timeout); sock.sendall(b"zINSTREAM\0")
        view=memoryview(data)
        for offset in range(0,len(data),64*1024):
            chunk=view[offset:offset+64*1024]
            sock.sendall(len(chunk).to_bytes(4,"big")+chunk)
        sock.sendall((0).to_bytes(4,"big"))
        response=sock.recv(4096).decode("utf-8","replace").strip()
    if response.endswith("OK"): return {"status":"clean","engine":"clamav"}
    if "FOUND" in response: raise ValueError("Malware detected; upload rejected")
    raise RuntimeError("Malware scanner returned an indeterminate result")
