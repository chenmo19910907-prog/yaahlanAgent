"""Web Agent 静态资源：gzip 与按 ?v= 长缓存。"""

from __future__ import annotations

import gzip
import mimetypes
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler
from pathlib import Path
from typing import Callable
from urllib.parse import parse_qs, urlparse

GZIP_MIN_BYTES = 512
VERSIONED_MAX_AGE = 31536000
COMPRESSIBLE_SUFFIXES = {".js", ".css", ".html", ".htm", ".json", ".svg", ".txt", ".md", ".xml"}
HTML_SUFFIXES = {".html", ".htm"}
VERSIONED_SUFFIXES = {".js", ".css"}


def content_type_with_charset(content_type: str) -> str:
    ct = (content_type or "application/octet-stream").strip()
    if ct.lower().startswith("text/") and "charset=" not in ct.lower():
        return f"{ct}; charset=utf-8"
    if ct.lower() in {"application/javascript", "application/x-javascript"} and "charset=" not in ct.lower():
        return f"{ct}; charset=utf-8"
    return ct


def cache_control_for(path: str, query: str = "") -> str:
    suffix = Path(urlparse(path).path).suffix.lower()
    if suffix in HTML_SUFFIXES:
        return "no-store, no-cache, must-revalidate, max-age=0"
    version = (parse_qs(query).get("v") or [""])[0].strip()
    if version and suffix in VERSIONED_SUFFIXES:
        return f"public, max-age={VERSIONED_MAX_AGE}, immutable"
    if suffix in VERSIONED_SUFFIXES:
        return "no-cache"
    return ""


def maybe_gzip(data: bytes, accept_encoding: str, suffix: str) -> tuple[bytes, str | None]:
    if len(data) < GZIP_MIN_BYTES:
        return data, None
    if suffix.lower() not in COMPRESSIBLE_SUFFIXES:
        return data, None
    if "gzip" not in (accept_encoding or "").lower():
        return data, None
    compressed = gzip.compress(data, compresslevel=6)
    if len(compressed) >= len(data):
        return data, None
    return compressed, "gzip"


def serve_payload(
    handler: SimpleHTTPRequestHandler,
    data: bytes,
    *,
    content_type: str,
    path: str,
    query: str = "",
    cache_control: str | None = None,
) -> None:
    suffix = Path(urlparse(path).path).suffix.lower()
    payload, encoding = maybe_gzip(
        data,
        handler.headers.get("Accept-Encoding") or "",
        suffix,
    )
    handler.send_response(HTTPStatus.OK)
    handler.send_header("Content-Type", content_type_with_charset(content_type))
    handler.send_header("Content-Length", str(len(payload)))
    cc = cache_control if cache_control is not None else cache_control_for(path, query)
    if cc:
        handler.send_header("Cache-Control", cc)
        if cc.startswith("no-store"):
            handler.send_header("Pragma", "no-cache")
    if encoding:
        handler.send_header("Content-Encoding", encoding)
        handler.send_header("Vary", "Accept-Encoding")
    handler.end_headers()
    if handler.command != "HEAD":
        handler.wfile.write(payload)


def serve_file(
    handler: SimpleHTTPRequestHandler,
    target: Path,
    *,
    not_found_msg: str = "Not Found",
    inject_html: Callable[[bytes], bytes] | None = None,
    query: str = "",
    cache_control: str | None = None,
) -> None:
    if not target.is_file():
        handler.send_error(HTTPStatus.NOT_FOUND, not_found_msg)
        return
    content_type, _ = mimetypes.guess_type(str(target))
    if not content_type:
        content_type = "application/octet-stream"
    data = target.read_bytes()
    if inject_html is not None and target.suffix.lower() in HTML_SUFFIXES:
        try:
            data = inject_html(data)
        except UnicodeDecodeError:
            pass
    serve_payload(
        handler,
        data,
        content_type=content_type,
        path=str(target),
        query=query,
        cache_control=cache_control,
    )


def resolve_under(root: Path, rel_path: str) -> Path | None:
    rel = (rel_path or "").lstrip("/")
    if not rel or ".." in Path(rel).parts:
        return None
    target = (root / rel).resolve()
    try:
        target.relative_to(root.resolve())
    except ValueError:
        return None
    return target
