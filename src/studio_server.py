"""Servidor web local (127.0.0.1) para operar o Estúdio Promos do Corvo visualmente."""

from __future__ import annotations

import json
import mimetypes
import os
import re
import subprocess
import tempfile
import threading
import traceback
import webbrowser
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from src.reel_generator import (
    BASE_DIR,
    CATEGORY_LABELS,
    DOCS_DIR,
    OUTPUT_DIR,
    generate_post_bundle,
)
from src.video_radar import (
    RADAR_CACHE_DIR,
    VideoRadarError,
    download_radar_video,
    get_radar_sources_status,
    search_video_radar,
)

STUDIO_DIR = BASE_DIR / "studio"

GOLDEN_HOUR_PROMPT = (
    "Studio product photography of the exact product from the reference image placed on a "
    "dark walnut wooden desk, warm golden hour sunlight coming from the side casting soft "
    "natural shadows against a dark textured moody background, sharp focus, realistic lighting, "
    "no text, no watermark, 1:1 square composition."
)


_BOUNDARY_RE = re.compile(r'boundary=(?:"([^"]+)"|([^;\s]+))', re.IGNORECASE)
_NAME_RE = re.compile(r'name="([^"]+)"')
_FILENAME_RE = re.compile(r'filename="([^"]*)"')


def parse_multipart_form(
    content_type: str,
    body: bytes,
) -> tuple[dict[str, str], dict[str, tuple[str, bytes]]]:
    """Faz parse binário direto de multipart/form-data por boundary (rápido para vídeos grandes)."""
    match = _BOUNDARY_RE.search(content_type or "")
    if not match:
        raise ValueError("Cabeçalho Content-Type sem boundary multipart válido.")

    boundary = (match.group(1) or match.group(2)).encode("utf-8")
    delimiter = b"--" + boundary

    fields: dict[str, str] = {}
    files: dict[str, tuple[str, bytes]] = {}

    for part in body.split(delimiter)[1:]:
        if part.startswith(b"--"):
            break
        if part.startswith(b"\r\n"):
            part = part[2:]
        if part.endswith(b"\r\n"):
            part = part[:-2]

        header_sep = part.find(b"\r\n\r\n")
        if header_sep == -1:
            continue
        raw_headers = part[:header_sep].decode("utf-8", errors="replace")
        payload = part[header_sep + 4:]

        name_match = _NAME_RE.search(raw_headers)
        if not name_match:
            continue
        name = name_match.group(1)

        filename_match = _FILENAME_RE.search(raw_headers)
        if filename_match and filename_match.group(1):
            files[name] = (filename_match.group(1), payload)
        else:
            fields[name] = payload.decode("utf-8", errors="replace")

    return fields, files


def load_vitrine_state(docs_dir: Path = DOCS_DIR) -> dict[str, Any]:
    """Lê os episódios atuais da vitrine e sugere o próximo número de episódio."""
    links_path = docs_dir / "links.json"
    items: list[dict[str, Any]] = []
    if links_path.exists():
        try:
            data = json.loads(links_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("items"), list):
                items = data["items"]
        except (OSError, ValueError):
            items = []

    max_ep = max((int(item.get("ep", 0)) for item in items), default=0)
    return {
        "next_ep": max_ep + 1,
        "items": items,
        "golden_hour_prompt": GOLDEN_HOUR_PROMPT,
    }


def update_vitrine_entry(
    ep: int,
    *,
    title: str,
    category: str,
    url: str,
    price: str = "",
    publish_at: str = "",
    docs_dir: Path = DOCS_DIR,
) -> dict[str, Any] | None:
    """Atualiza metadados (título, categoria, link, preço, horário) de um episódio existente."""
    links_path = docs_dir / "links.json"
    if not links_path.exists():
        return None
    data = json.loads(links_path.read_text(encoding="utf-8"))
    items = data.get("items", []) if isinstance(data, dict) else []

    raw_cat = category.strip()
    if raw_cat.lower() in CATEGORY_LABELS:
        cat_label = CATEGORY_LABELS[raw_cat.lower()][0]
    elif raw_cat in {"Tech", "Leitura", "Décor & Cozy"}:
        cat_label = raw_cat
    else:
        cat_label = "Tech"

    clean_publish = publish_at.strip()
    if len(clean_publish) == 16 and "T" in clean_publish:
        clean_publish = f"{clean_publish}:00-03:00"

    updated_item: dict[str, Any] | None = None
    now_iso = datetime.now().astimezone().isoformat(timespec="seconds")
    for item in items:
        if int(item.get("ep", -1)) == ep:
            item["title"] = title.strip()
            item["category"] = cat_label
            item["url"] = url.strip()
            item["price"] = price.strip()
            item["publish_at"] = clean_publish
            item["updated_at"] = now_iso
            updated_item = item
            break

    if updated_item is None:
        return None

    data["updated_at"] = now_iso
    tmp_path = links_path.with_suffix(".tmp")
    tmp_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp_path.replace(links_path)
    return updated_item


def delete_vitrine_entry(ep: int, docs_dir: Path = DOCS_DIR) -> bool:
    """Remove um episódio de docs/links.json e apaga sua capa local se existir."""
    links_path = docs_dir / "links.json"
    if not links_path.exists():
        return False
    data = json.loads(links_path.read_text(encoding="utf-8"))
    items = data.get("items", []) if isinstance(data, dict) else []
    remaining = [item for item in items if int(item.get("ep", -1)) != ep]
    if len(remaining) == len(items):
        return False

    data["items"] = remaining
    tmp_path = links_path.with_suffix(".tmp")
    tmp_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp_path.replace(links_path)

    cover_path = docs_dir / "covers" / f"ep-{ep:02d}.jpg"
    if cover_path.exists():
        cover_path.unlink(missing_ok=True)
    return True


def publish_docs_to_github(repo_dir: Path = BASE_DIR, message: str = "") -> dict[str, Any]:
    """Executa git add docs/, commit (se houver mudanças) e git push."""
    def _run_git(args: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", *args],
            cwd=str(repo_dir),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )

    logs: list[str] = []
    add_res = _run_git(["add", "docs"])
    if add_res.returncode != 0:
        return {"ok": False, "log": (add_res.stderr or add_res.stdout).strip()}

    diff_res = _run_git(["diff", "--cached", "--quiet"])
    if diff_res.returncode != 0:
        commit_msg = message.strip() or "chore: atualiza vitrine Promos do Corvo"
        commit_res = _run_git(["commit", "-m", commit_msg])
        logs.append((commit_res.stdout or commit_res.stderr).strip())
        if commit_res.returncode != 0:
            return {"ok": False, "log": "\n".join(logs)}
    else:
        logs.append("Nenhuma alteração pendente em docs/ para commitar.")

    push_res = _run_git(["push"])
    if push_res.stdout.strip():
        logs.append(push_res.stdout.strip())
    if push_res.stderr.strip():
        logs.append(push_res.stderr.strip())

    return {
        "ok": push_res.returncode == 0,
        "log": "\n".join(line for line in logs if line),
    }


def _safe_resolve(base: Path, relative: str) -> Path | None:
    """Resolve caminho garantindo que permaneça dentro da pasta permitida."""
    candidate = (base / relative.lstrip("/")).resolve()
    try:
        candidate.relative_to(base.resolve())
        return candidate
    except ValueError:
        return None


class StudioRequestHandler(BaseHTTPRequestHandler):
    """Handler HTTP local para o painel visual do Estúdio Promos do Corvo."""

    server_version = "CorvoStudio/1.0"

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_json(self, payload: dict[str, Any], status: int = HTTPStatus.OK) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _send_file(self, file_path: Path) -> None:
        if not file_path.exists() or not file_path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "Arquivo não encontrado")
            return
        mime, _ = mimetypes.guess_type(str(file_path))
        content_type = mime or "application/octet-stream"
        if content_type.startswith("text/") or content_type in {
            "application/javascript",
            "application/json",
        }:
            content_type = f"{content_type}; charset=utf-8"
        content = file_path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def _read_body(self) -> bytes:
        length = int(self.headers.get("Content-Length", "0") or "0")
        return self.rfile.read(length) if length > 0 else b""

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        req_path = unquote(parsed.path)

        if req_path == "/api/state":
            self._send_json(load_vitrine_state(DOCS_DIR))
            return

        if req_path == "/api/radar/status":
            self._send_json(get_radar_sources_status())
            return

        if req_path in {"/", "/index.html"}:
            self._send_file(STUDIO_DIR / "index.html")
            return

        if req_path.startswith("/studio/"):
            target = _safe_resolve(STUDIO_DIR, req_path[len("/studio/"):])
            if target:
                self._send_file(target)
                return

        if req_path.startswith("/vitrine"):
            rel = req_path[len("/vitrine"):].lstrip("/") or "index.html"
            target = _safe_resolve(DOCS_DIR, rel)
            if target:
                self._send_file(target)
                return

        if req_path.startswith("/media/output/"):
            rel = req_path[len("/media/output/"):]
            target = _safe_resolve(OUTPUT_DIR, rel)
            if target:
                self._send_file(target)
                return

        self.send_error(HTTPStatus.NOT_FOUND, "Rota não encontrada")

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        req_path = unquote(parsed.path)

        try:
            if req_path == "/api/generate":
                self._handle_generate()
                return
            if req_path == "/api/publish":
                self._handle_publish()
                return
            if req_path == "/api/update-item":
                self._handle_update_item()
                return
            if req_path == "/api/delete-item":
                self._handle_delete_item()
                return
            if req_path == "/api/open-folder":
                self._handle_open_folder()
                return
            if req_path == "/api/radar/search":
                self._handle_radar_search()
                return
            if req_path == "/api/radar/download-video":
                self._handle_radar_download()
                return
            self._send_json({"ok": False, "error": "Rota desconhecida."}, HTTPStatus.NOT_FOUND)
        except Exception as exc:
            traceback.print_exc()
            self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)

    def _handle_generate(self) -> None:
        content_type = self.headers.get("Content-Type", "")
        fields, files = parse_multipart_form(content_type, self._read_body())

        video_entry = files.get("video")
        radar_video_rel = fields.get("radar_video_path", "").strip()
        cached_video_path: Path | None = None
        if not (video_entry and video_entry[1]) and radar_video_rel:
            resolved_cached = _safe_resolve(OUTPUT_DIR, radar_video_rel)
            if resolved_cached and resolved_cached.exists() and resolved_cached.is_file():
                cached_video_path = resolved_cached

        if not (video_entry and video_entry[1]) and cached_video_path is None:
            self._send_json(
                {"ok": False, "error": "Selecione um arquivo de vídeo (.mp4/.mov) ou importe um vídeo pelo Radar."},
                HTTPStatus.BAD_REQUEST,
            )
            return

        ep = fields.get("ep", "").strip()
        title = fields.get("title", "").strip()
        hook = fields.get("hook", "").strip()
        link = fields.get("link", "").strip()
        category = fields.get("category", "tech").strip() or "tech"
        price = fields.get("price", "").strip()
        keyword = fields.get("keyword", "CORVO").strip() or "CORVO"
        publish_at_raw = fields.get("publish_at", "").strip()
        publish_at = f"{publish_at_raw}:00-03:00" if len(publish_at_raw) == 16 else publish_at_raw
        max_duration = float(fields.get("max_duration", "12") or "12")
        enhance_video = fields.get("enhance_video", "true").lower() == "true"
        update_docs = fields.get("update_docs", "true").lower() == "true"
        auto_push = fields.get("auto_push", "false").lower() == "true"

        if not ep or not title or not hook or not link:
            self._send_json(
                {"ok": False, "error": "Preencha Episódio, Título, Gancho e Link de afiliado."},
                HTTPStatus.BAD_REQUEST,
            )
            return

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            if video_entry and video_entry[1]:
                vid_ext = Path(video_entry[0]).suffix or ".mp4"
                input_video_path = tmp / f"input{vid_ext}"
                input_video_path.write_bytes(video_entry[1])
            else:
                assert cached_video_path is not None
                input_video_path = cached_video_path

            temp_cover: Path | None = None
            cover_entry = files.get("cover")
            if cover_entry and cover_entry[1]:
                cov_ext = Path(cover_entry[0]).suffix or ".jpg"
                temp_cover = tmp / f"cover{cov_ext}"
                temp_cover.write_bytes(cover_entry[1])

            bundle = generate_post_bundle(
                input_video=input_video_path,
                episode=ep,
                title=title,
                hook=hook,
                link=link,
                category=category,
                price=price,
                publish_at=publish_at,
                keyword=keyword,
                max_duration=max_duration,
                enhance_video=enhance_video,
                cover_image=temp_cover,
                update_docs=update_docs,
            )

        git_result = None
        if update_docs and auto_push:
            git_result = publish_docs_to_github(
                BASE_DIR,
                message=f"feat: adiciona {bundle.episode_code} - {title}",
            )

        rel_video = bundle.video_path.relative_to(OUTPUT_DIR).as_posix()
        rel_cover = bundle.cover_path.relative_to(OUTPUT_DIR).as_posix()
        self._send_json(
            {
                "ok": True,
                "episode_code": bundle.episode_code,
                "output_dir": str(bundle.output_dir),
                "video_url": f"/media/output/{rel_video}",
                "cover_url": f"/media/output/{rel_cover}",
                "caption": bundle.caption_path.read_text(encoding="utf-8"),
                "git": git_result,
                "state": load_vitrine_state(DOCS_DIR),
            }
        )

    def _handle_publish(self) -> None:
        payload = json.loads(self._read_body().decode("utf-8") or "{}")
        msg = str(payload.get("message") or "").strip()
        result = publish_docs_to_github(BASE_DIR, message=msg)
        self._send_json(result, HTTPStatus.OK if result["ok"] else HTTPStatus.BAD_REQUEST)

    def _handle_update_item(self) -> None:
        payload = json.loads(self._read_body().decode("utf-8") or "{}")
        ep = int(payload.get("ep") or 0)
        title = str(payload.get("title") or "").strip()
        url = str(payload.get("url") or "").strip()
        category = str(payload.get("category") or "Tech").strip()
        price = str(payload.get("price") or "").strip()
        publish_at = str(payload.get("publish_at") or "").strip()
        auto_push = bool(payload.get("auto_push", False))

        if ep <= 0 or not title or not url:
            self._send_json(
                {"ok": False, "error": "Preencha Título e Link para salvar."},
                HTTPStatus.BAD_REQUEST,
            )
            return

        updated = update_vitrine_entry(
            ep,
            title=title,
            category=category,
            url=url,
            price=price,
            publish_at=publish_at,
            docs_dir=DOCS_DIR,
        )
        if updated is None:
            self._send_json(
                {"ok": False, "error": f"Episódio #{ep:02d} não encontrado na vitrine."},
                HTTPStatus.NOT_FOUND,
            )
            return

        git_result = None
        if auto_push:
            git_result = publish_docs_to_github(
                BASE_DIR,
                message=f"chore: edita {updated.get('code', f'#{ep:02d}')} na vitrine",
            )

        self._send_json(
            {
                "ok": True,
                "item": updated,
                "git": git_result,
                "state": load_vitrine_state(DOCS_DIR),
            }
        )

    def _handle_delete_item(self) -> None:
        payload = json.loads(self._read_body().decode("utf-8") or "{}")
        ep = int(payload.get("ep") or 0)
        removed = delete_vitrine_entry(ep, docs_dir=DOCS_DIR)
        self._send_json({"ok": removed, "state": load_vitrine_state(DOCS_DIR)})

    def _handle_open_folder(self) -> None:
        payload = json.loads(self._read_body().decode("utf-8") or "{}")
        raw_dir = str(payload.get("path") or "").strip()
        target = Path(raw_dir).resolve() if raw_dir else OUTPUT_DIR.resolve()
        try:
            target.relative_to(BASE_DIR.resolve())
        except ValueError:
            self._send_json({"ok": False, "error": "Pasta fora do projeto."}, HTTPStatus.FORBIDDEN)
            return
        target.mkdir(parents=True, exist_ok=True)
        if hasattr(os, "startfile"):
            os.startfile(str(target))
        self._send_json({"ok": True})

    def _handle_radar_search(self) -> None:
        payload = json.loads(self._read_body().decode("utf-8") or "{}")
        source = str(payload.get("source") or "aliexpress").strip()
        niche = str(payload.get("niche") or "all").strip()
        keyword = str(payload.get("keyword") or "").strip()
        only_with_video = bool(payload.get("only_with_video", True))
        min_commission = float(payload.get("min_commission", 5.0) or 0.0)
        min_sales = int(payload.get("min_sales", 20) or 0)
        min_rating = float(payload.get("min_rating", 4.3) or 0.0)
        sort_by = str(payload.get("sort_by") or "score").strip()
        limit = int(payload.get("limit", 24) or 24)

        vitrine_items = load_vitrine_state(DOCS_DIR).get("items", [])
        existing_urls = {str(item.get("url") or "").strip() for item in vitrine_items if item.get("url")}

        try:
            data = search_video_radar(
                source=source,
                niche=niche,
                keyword=keyword,
                only_with_video=only_with_video,
                min_commission=min_commission,
                min_sales=min_sales,
                min_rating=min_rating,
                sort_by=sort_by,
                limit=limit,
                existing_urls=existing_urls,
            )
            self._send_json(data)
        except VideoRadarError as exc:
            self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)

    def _handle_radar_download(self) -> None:
        payload = json.loads(self._read_body().decode("utf-8") or "{}")
        video_url = str(payload.get("video_url") or "").strip()
        product_id = str(payload.get("product_id") or "video").strip()
        detail_url = str(payload.get("detail_url") or "").strip()
        source = str(payload.get("source") or "aliexpress").strip().lower()
        if not video_url:
            self._send_json({"ok": False, "error": "URL do vídeo ausente."}, HTTPStatus.BAD_REQUEST)
            return

        short_url = ""
        if source == "aliexpress" and detail_url:
            try:
                from src.video_radar import AliExpressRadarClient, load_affiliate_credentials

                creds = load_affiliate_credentials()
                if creds.get("ALIEXPRESS_APP_KEY") and creds.get("ALIEXPRESS_APP_SECRET") and creds.get("ALIEXPRESS_TRACKING_ID"):
                    cli = AliExpressRadarClient(
                        creds["ALIEXPRESS_APP_KEY"],
                        creds["ALIEXPRESS_APP_SECRET"],
                        creds["ALIEXPRESS_TRACKING_ID"],
                    )
                    short_url = cli.generate_short_link(detail_url)
            except Exception:
                short_url = ""

        try:
            dest = download_radar_video(video_url, product_id, cache_dir=RADAR_CACHE_DIR)
            rel_path = dest.relative_to(OUTPUT_DIR).as_posix()
            self._send_json(
                {
                    "ok": True,
                    "radar_video_path": rel_path,
                    "video_url": f"/media/output/{rel_path}",
                    "size_bytes": dest.stat().st_size,
                    "filename": dest.name,
                    "short_url": short_url,
                }
            )
        except VideoRadarError as exc:
            self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)


def start_studio_server(host: str = "127.0.0.1", port: int = 8765, open_browser: bool = True) -> None:
    """Inicia o servidor local do Estúdio Visual e abre no navegador padrão."""
    server = ThreadingHTTPServer((host, port), StudioRequestHandler)
    url = f"http://{host}:{port}"
    print(f"Estúdio Promos do Corvo rodando em: {url}")
    print("Feche esta janela ou aperte Ctrl+C para encerrar.")
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nEstúdio encerrado.")
    finally:
        server.server_close()
