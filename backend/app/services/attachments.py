"""Secure download and text extraction for private conversation attachments."""

from __future__ import annotations

import csv
import io
import json
import zipfile
from pathlib import PurePosixPath
from urllib.parse import quote
from xml.etree import ElementTree as ET

import httpx
from fastapi import HTTPException

from app.config import get_settings

BUCKET = "harmonia-attachments"
MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_TEXT_CHARS = 20_000
MAX_ARCHIVE_ENTRIES = 2_000
MAX_ARCHIVE_UNCOMPRESSED_BYTES = 60 * 1024 * 1024
ALLOWED_EXTENSIONS = {".pdf", ".docx", ".xlsx", ".pptx", ".csv", ".txt", ".md", ".json", ".jpg", ".jpeg", ".png", ".webp"}
TIMEOUT = httpx.Timeout(35.0, connect=10.0)


def _download(path: str, expected_prefix: str) -> bytes:
    if not path.startswith(expected_prefix) or ".." in PurePosixPath(path).parts:
        raise HTTPException(status_code=400, detail="Chemin de pièce jointe invalide.")
    settings = get_settings()
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Le stockage sécurisé des pièces jointes n'est pas configuré.")
    url = f"{settings.supabase_url.rstrip('/')}/storage/v1/object/{BUCKET}/{quote(path, safe='/')}"
    headers = {
        "apikey": settings.supabase_service_role_key,
        "Authorization": f"Bearer {settings.supabase_service_role_key}",
    }
    try:
        response = httpx.get(url, headers=headers, timeout=TIMEOUT)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Impossible de récupérer une pièce jointe.") from exc
    if response.status_code != 200:
        raise HTTPException(status_code=422, detail="Une pièce jointe est introuvable ou inaccessible.")
    if len(response.content) > MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail="Une pièce jointe dépasse la limite de 20 Mo.")
    return response.content


def _guard_archive(archive: zipfile.ZipFile) -> None:
    entries = archive.infolist()
    if len(entries) > MAX_ARCHIVE_ENTRIES:
        raise ValueError("archive avec trop de fichiers")
    if sum(entry.file_size for entry in entries) > MAX_ARCHIVE_UNCOMPRESSED_BYTES:
        raise ValueError("archive décompressée trop volumineuse")


def _docx_text(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        _guard_archive(archive)
        info = archive.getinfo("word/document.xml")
        if info.file_size > MAX_FILE_BYTES:
            raise ValueError("document décompressé trop volumineux")
        root = ET.fromstring(archive.read("word/document.xml"))
    return "\n".join(
        "".join(node.itertext()).strip()
        for node in root.iter()
        if node.tag.endswith("}p") and "".join(node.itertext()).strip()
    )


def _xlsx_text(data: bytes) -> str:
    ns = {"a": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        _guard_archive(archive)
        names = archive.namelist()
        shared = []
        if "xl/sharedStrings.xml" in names:
            info = archive.getinfo("xl/sharedStrings.xml")
            if info.file_size > MAX_FILE_BYTES:
                raise ValueError("table de chaînes Excel trop volumineuse")
            root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
            shared = ["".join(t.text or "" for t in item.findall(".//a:t", ns)) for item in root.findall("a:si", ns)]
        rows = []
        for name in sorted(n for n in names if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))[:20]:
            info = archive.getinfo(name)
            if info.file_size > MAX_FILE_BYTES:
                continue
            root = ET.fromstring(archive.read(name))
            for row in root.findall(".//a:sheetData/a:row", ns):
                values = []
                for cell in row.findall("a:c", ns):
                    value = cell.find("a:v", ns)
                    inline = cell.find("a:is", ns)
                    raw = value.text if value is not None else ""
                    if cell.attrib.get("t") == "s" and raw.isdigit() and int(raw) < len(shared):
                        raw = shared[int(raw)]
                    elif inline is not None:
                        raw = "".join(t.text or "" for t in inline.findall(".//a:t", ns))
                    if raw:
                        values.append(f"{cell.attrib.get('r', '')}={raw}")
                if values:
                    rows.append(" | ".join(values))
    return "\n".join(rows)


def extract_attachment_text(path: str, file_name: str, mime_type: str, expected_prefix: str) -> str:
    suffix = PurePosixPath(file_name).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=415, detail=f"Format non pris en charge : {suffix or 'inconnu'}.")
    data = _download(path, expected_prefix)
    try:
        if suffix == ".pdf":
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(data), strict=False)
            text = "\n".join((page.extract_text() or "") for page in reader.pages[:50])
        elif suffix == ".docx":
            text = _docx_text(data)
        elif suffix == ".xlsx":
            text = _xlsx_text(data)
        elif suffix == ".pptx":
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                _guard_archive(archive)
                slide_names = sorted(
                    name for name in archive.namelist()
                    if name.startswith("ppt/slides/slide") and name.endswith(".xml")
                )[:100]
                slide_text = []
                for name in slide_names:
                    if archive.getinfo(name).file_size <= MAX_FILE_BYTES:
                        root = ET.fromstring(archive.read(name))
                        words = [node.text or "" for node in root.iter() if node.tag.endswith("}t")]
                        if words:
                            slide_text.append(" ".join(words))
                text = "\n\n".join(slide_text)
        elif suffix == ".csv":
            decoded = data.decode("utf-8-sig")
            rows = csv.reader(io.StringIO(decoded))
            text = "\n".join(" | ".join(row) for row in rows)
        elif suffix == ".json":
            text = json.dumps(json.loads(data.decode("utf-8-sig")), ensure_ascii=False, indent=2)
        elif suffix in {".jpg", ".jpeg", ".png", ".webp"}:
            text = "[Image jointe. L'analyse visuelle n'est pas encore activée pour cette conversation.]"
        else:
            text = data.decode("utf-8-sig")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Impossible de lire le document « {file_name} ».") from exc
    return text[:MAX_TEXT_CHARS].strip()
