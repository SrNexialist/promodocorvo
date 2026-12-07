"""Gerador de Reels 9:16, capas de vitrine, legendas e atualização do Link na Bio."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import imageio_ffmpeg
import requests
from PIL import Image, ImageDraw, ImageEnhance, ImageFont

BASE_DIR = Path(__file__).resolve().parent.parent

BRAND_DIR = BASE_DIR / "assets" / "brand"
DOCS_DIR = BASE_DIR / "docs"
DOCS_LINKS_PATH = DOCS_DIR / "links.json"
DOCS_COVERS_DIR = DOCS_DIR / "covers"
OUTPUT_DIR = BASE_DIR / "output"

THEME = {
    "bg_dark": (18, 14, 12),
    "surface": (29, 21, 18),
    "parchment": (234, 228, 220),
    "bronze": (142, 117, 99),
    "ember": (232, 93, 26),
    "muted": (186, 171, 158),
}

_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_RESOLUTION_RE = re.compile(r"Video:.*?,\s*(\d{2,5})x(\d{2,5})(?:[\s,]|$)")
_AUDIO_RE = re.compile(r"Stream\s+#\d+:\d+.*?: Audio:")

CATEGORY_LABELS: dict[str, tuple[str, str]] = {
    "tech": ("Tech", "#setup #tech #perifericos"),
    "setup": ("Tech", "#setup #tech #perifericos"),
    "leitura": ("Leitura", "#leitura #livros #kindle"),
    "decor": ("Décor & Cozy", "#decor #cozy #homeoffice"),
}


@dataclass(frozen=True)
class VideoMetadata:
    """Metadados técnicos extraídos do vídeo de entrada via FFmpeg."""

    width: int
    height: int
    duration: float
    has_audio: bool


@dataclass(frozen=True)
class GeneratedPostBundle:
    """Caminhos de saída e dados salvos após gerar um episódio."""

    episode_code: str
    output_dir: Path
    video_path: Path
    cover_path: Path
    caption_path: Path
    meta_path: Path
    docs_cover_path: Path | None


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Carrega fonte serifada/limpa do sistema com fallback seguro."""
    candidates = (
        ("georgiab.ttf", "timesbd.ttf", "segoeuib.ttf", "arialbd.ttf", "DejaVuSerif-Bold.ttf")
        if bold
        else ("georgia.ttf", "times.ttf", "segoeui.ttf", "arial.ttf", "DejaVuSerif.ttf")
    )
    for name in candidates:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def probe_video(video_path: Path, ffmpeg_exe: str | None = None) -> VideoMetadata:
    """Lê dimensões, duração e presença de áudio usando o FFmpeg embutido."""
    exe = ffmpeg_exe or imageio_ffmpeg.get_ffmpeg_exe()
    result = subprocess.run(
        [exe, "-i", str(video_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    stderr = result.stderr

    dur_match = _DURATION_RE.search(stderr)
    if dur_match:
        h, m, s = dur_match.groups()
        duration = int(h) * 3600 + int(m) * 60 + float(s)
    else:
        duration = 0.0

    res_match = _RESOLUTION_RE.search(stderr)
    if res_match:
        width, height = int(res_match.group(1)), int(res_match.group(2))
    else:
        width, height = 1080, 1920

    has_audio = _AUDIO_RE.search(stderr) is not None
    return VideoMetadata(
        width=width,
        height=height,
        duration=duration,
        has_audio=has_audio,
    )


def format_episode_code(episode: int | str) -> tuple[int, str]:
    """Normaliza número do episódio para inteiro e código #XX."""
    digits = re.sub(r"\D", "", str(episode))
    if not digits:
        raise ValueError("Número do episódio inválido.")
    number = int(digits)
    return number, f"#{number:02d}"


def build_caption(
    episode_code: str,
    title: str,
    hook: str,
    category: str = "tech",
    keyword: str = "CORVO",
) -> str:
    """Gera legenda pronta no padrão de conversão do @promo.corvo."""
    _, extra_tags = CATEGORY_LABELS.get(category.strip().lower(), ("Tech", "#setup #decor"))
    clean_title = title.strip()
    clean_hook = hook.strip()
    ep_digits = episode_code.lstrip("#")
    return (
        f"{clean_title} - EP. {ep_digits} 🐦\n\n"
        f"{clean_hook}\n\n"
        f"Quer que eu pouse o link direto na sua DM? "
        f"Comenta {keyword.upper()} aqui embaixo (ou encontra pelo {episode_code} no link da bio). 🖤\n\n"
        f"#promosdocorvo #achadinhos #shopee {extra_tags}\n"
    )


def _wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
    max_lines: int = 2,
) -> list[str]:
    """Quebra título em linhas curtas sem cortar palavras no meio."""
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        bbox = draw.textbbox((0, 0), candidate, font=font)
        if bbox[2] - bbox[0] <= max_width or not current:
            current = candidate
        else:
            lines.append(current)
            current = word
            if len(lines) >= max_lines - 1:
                break
    if current:
        remaining = words[sum(len(l.split()) for l in lines):]
        tail = " ".join(remaining) if len(lines) == max_lines - 1 else current
        while True:
            bbox = draw.textbbox((0, 0), tail, font=font)
            if bbox[2] - bbox[0] <= max_width or len(tail) <= 4:
                break
            tail = tail[:-4].rstrip() + "..."
        lines.append(tail)
    return lines[:max_lines]


def _make_circular_logo(size: int) -> Image.Image | None:
    """Recorta a logo do corvo em círculo com borda bronze."""
    logo_path = BRAND_DIR / "logo.png"
    if not logo_path.exists():
        return None
    logo = Image.open(logo_path).convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)
    mask = Image.new("L", (size, size), 0)
    mask_draw = ImageDraw.Draw(mask)
    mask_draw.ellipse((2, 2, size - 2, size - 2), fill=255)
    result = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    result.paste(logo, (0, 0), mask)
    border_draw = ImageDraw.Draw(result)
    border_draw.ellipse((1, 1, size - 2, size - 2), outline=(*THEME["bronze"], 255), width=3)
    return result


def render_cta_overlay_png(
    output_path: Path,
    episode_code: str,
    keyword: str = "CORVO",
    width: int = 1080,
    height: int = 1920,
) -> Path:
    """Cria overlay RGBA transparente 1080x1920 com CTA discreto no rodapé."""
    canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)

    pill_w = 880
    pill_h = 136
    pill_x = (width - pill_w) // 2
    pill_y = height - 340

    draw.rounded_rectangle(
        (pill_x, pill_y, pill_x + pill_w, pill_y + pill_h),
        radius=34,
        fill=(*THEME["bg_dark"], 224),
        outline=(*THEME["bronze"], 220),
        width=3,
    )

    logo = _make_circular_logo(88)
    text_left = pill_x + 36
    if logo is not None:
        canvas.alpha_composite(logo, (pill_x + 24, pill_y + (pill_h - 88) // 2))
        text_left = pill_x + 132

    font_main = _load_font(38, bold=True)
    font_sub = _load_font(27, bold=False)
    cta_line = f'Comente "{keyword.upper()}" para o link'
    sub_line = f"Ou busque {episode_code} no link da bio  •  @promo.corvo"

    draw.text((text_left, pill_y + 24), cta_line, font=font_main, fill=(*THEME["parchment"], 255))
    draw.text((text_left, pill_y + 76), sub_line, font=font_sub, fill=(*THEME["muted"], 255))

    badge_font = _load_font(34, bold=True)
    badge_text = episode_code
    tb = draw.textbbox((0, 0), badge_text, font=badge_font)
    bw = (tb[2] - tb[0]) + 40
    bh = 62
    bx = pill_x + pill_w - bw - 24
    by = pill_y + (pill_h - bh) // 2
    draw.rounded_rectangle(
        (bx, by, bx + bw, by + bh),
        radius=18,
        fill=(*THEME["ember"], 245),
    )
    draw.text((bx + 20, by + 11), badge_text, font=badge_font, fill=(255, 250, 245, 255))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output_path, "PNG")
    return output_path


def render_victorian_backdrop_png(output_path: Path, width: int = 1080, height: int = 1920) -> Path:
    """Prepara fundo 1080x1920 baseado no padrão vitoriano do Corvo para vídeos largos."""
    bg_file = BRAND_DIR / "background.png"
    if bg_file.exists():
        tile = Image.open(bg_file).convert("RGB")
        canvas = Image.new("RGB", (width, height), THEME["bg_dark"])
        scale = max(width / tile.width, height / tile.height)
        resized = tile.resize(
            (max(width, int(tile.width * scale)), max(height, int(tile.height * scale))),
            Image.Resampling.LANCZOS,
        )
        left = (resized.width - width) // 2
        top = (resized.height - height) // 2
        canvas.paste(resized.crop((left, top, left + width, top + height)), (0, 0))
        canvas = ImageEnhance.Brightness(canvas).enhance(0.55)
    else:
        canvas = Image.new("RGB", (width, height), THEME["bg_dark"])

    output_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output_path, "PNG")
    return output_path


def render_cover_image(
    frame_path: Path,
    output_path: Path,
    episode_code: str,
    title: str,
    category: str = "tech",
    price: str = "",
) -> Path:
    """Monta capa 1080x1080 com a estética gótica/pergaminho do Promos do Corvo."""
    size = 1080
    frame = Image.open(frame_path).convert("RGB")

    # Crop central 1:1 preservando máximo do produto
    min_side = min(frame.width, frame.height)
    left = (frame.width - min_side) // 2
    top = (frame.height - min_side) // 2
    square = frame.crop((left, top, left + min_side, top + min_side)).resize(
        (size, size), Image.Resampling.LANCZOS
    ).convert("RGBA")

    # Vinheta gradiente inferior para leitura do título
    overlay = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ov_draw = ImageDraw.Draw(overlay)
    for y in range(size // 2, size):
        ratio = (y - size // 2) / (size // 2)
        alpha = int(235 * (ratio ** 1.35))
        ov_draw.line([(0, y), (size, y)], fill=(*THEME["bg_dark"], alpha))
    for y in range(0, 220):
        ratio = 1.0 - (y / 220)
        alpha = int(165 * (ratio ** 1.3))
        ov_draw.line([(0, y), (size, y)], fill=(*THEME["bg_dark"], alpha))

    square = Image.alpha_composite(square, overlay)
    draw = ImageDraw.Draw(square)

    # Moldura dupla sutil estilo vitoriano
    draw.rectangle((18, 18, size - 18, size - 18), outline=(*THEME["bronze"], 190), width=4)
    draw.rectangle((30, 30, size - 30, size - 30), outline=(*THEME["bronze"], 95), width=2)

    # Selo #EP no canto superior esquerdo + categoria
    cat_label, _ = CATEGORY_LABELS.get(category.strip().lower(), ("Tech", ""))
    ep_font = _load_font(44, bold=True)
    cat_font = _load_font(30, bold=True)

    ep_box = draw.textbbox((0, 0), episode_code, font=ep_font)
    ep_w = (ep_box[2] - ep_box[0]) + 48
    draw.rounded_rectangle((54, 54, 54 + ep_w, 132), radius=20, fill=(*THEME["ember"], 245))
    draw.text((78, 68), episode_code, font=ep_font, fill=(255, 250, 245, 255))

    cat_text = f"✦ {cat_label.upper()} ✦"
    cat_box = draw.textbbox((0, 0), cat_text, font=cat_font)
    cat_w = (cat_box[2] - cat_box[0]) + 42
    draw.rounded_rectangle(
        (54 + ep_w + 18, 62, 54 + ep_w + 18 + cat_w, 124),
        radius=18,
        fill=(*THEME["bg_dark"], 220),
        outline=(*THEME["bronze"], 200),
        width=2,
    )
    draw.text((54 + ep_w + 39, 75), cat_text, font=cat_font, fill=(*THEME["parchment"], 255))

    logo = _make_circular_logo(132)
    if logo is not None:
        square.alpha_composite(logo, (size - 186, 48))

    # Título e preço opcional na base
    title_font = _load_font(52, bold=True)
    lines = _wrap_text(draw, title.strip(), title_font, max_width=size - 120, max_lines=2)
    bottom_y = size - 78
    if price.strip():
        price_font = _load_font(42, bold=True)
        p_text = price.strip()
        pb = draw.textbbox((0, 0), p_text, font=price_font)
        pw = (pb[2] - pb[0]) + 44
        py = bottom_y - 68
        draw.rounded_rectangle((58, py, 58 + pw, py + 64), radius=16, fill=(*THEME["parchment"], 245))
        draw.text((80, py + 10), p_text, font=price_font, fill=(*THEME["bg_dark"], 255))
        bottom_y = py - 26

    line_height = 64
    start_y = bottom_y - (len(lines) * line_height)
    for idx, line in enumerate(lines):
        draw.text((60, start_y + idx * line_height), line, font=title_font, fill=(*THEME["parchment"], 255))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    square.convert("RGB").save(output_path, "JPEG", quality=92)
    return output_path


def render_reel_video(
    input_video: Path,
    output_video: Path,
    episode_code: str,
    keyword: str = "CORVO",
    max_duration: float = 12.0,
    cta_seconds: float = 2.8,
) -> VideoMetadata:
    """Renderiza Reel 9:16 (1080x1920) em tela cheia com CTA apenas nos segundos finais."""
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    meta = probe_video(input_video, ffmpeg_exe=ffmpeg_exe)

    target_duration = meta.duration
    if max_duration > 0 and meta.duration > 0:
        target_duration = min(meta.duration, max_duration)
    elif target_duration <= 0:
        target_duration = max_duration if max_duration > 0 else 10.0

    cta_start = max(0.0, target_duration - cta_seconds)
    aspect_ratio = meta.width / max(1, meta.height)

    output_video.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        overlay_png = render_cta_overlay_png(tmp / "cta.png", episode_code, keyword=keyword)

        cmd: list[str] = [ffmpeg_exe, "-y", "-i", str(input_video)]
        if max_duration > 0 and meta.duration > max_duration:
            cmd.extend(["-t", f"{target_duration:.2f}"])

        if aspect_ratio <= 0.85:
            # Vídeo já vertical ou quase 4:5 -> preenche tela cheia 9:16 para retenção máxima
            cmd.extend(["-loop", "1", "-i", str(overlay_png)])
            filter_complex = (
                "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,"
                "crop=1080:1920,setsar=1,fps=30[base];"
                f"[base][1:v]overlay=0:0:enable='gte(t,{cta_start:.2f})':shortest=1[v]"
            )
        else:
            # Vídeo quadrado/horizontal -> usa fundo vitoriano da marca sem cortar o produto
            backdrop_png = render_victorian_backdrop_png(tmp / "backdrop.png")
            cmd.extend(["-loop", "1", "-i", str(backdrop_png)])
            cmd.extend(["-loop", "1", "-i", str(overlay_png)])
            filter_complex = (
                "[0:v]scale=1020:1360:force_original_aspect_ratio=decrease,setsar=1,fps=30[fg];"
                "[1:v]scale=1080:1920,setsar=1[bg];"
                "[bg][fg]overlay=(W-w)/2:(H-h)/2-70:shortest=1[comp];"
                f"[comp][2:v]overlay=0:0:enable='gte(t,{cta_start:.2f})':shortest=1[v]"
            )

        cmd.extend(["-filter_complex", filter_complex, "-map", "[v]"])
        if meta.has_audio:
            cmd.extend(["-map", "0:a?", "-c:a", "aac", "-b:a", "128k"])
        else:
            cmd.append("-an")

        cmd.extend(
            [
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-crf",
                "20",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                "-t",
                f"{target_duration:.2f}",
                str(output_video),
            ]
        )

        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"FFmpeg falhou ao renderizar vídeo: {proc.stderr[-600:]}")

    return meta


def extract_preview_frame(
    video_path: Path,
    frame_path: Path,
    at_seconds: float = 1.5,
) -> Path:
    """Extrai um frame nítido do vídeo para gerar a capa da vitrine."""
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    meta = probe_video(video_path, ffmpeg_exe=ffmpeg_exe)
    seek = min(at_seconds, max(0.0, meta.duration * 0.25)) if meta.duration > 0 else 0.0
    frame_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg_exe,
        "-y",
        "-ss",
        f"{seek:.2f}",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        "-q:v",
        "2",
        str(frame_path),
    ]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode != 0 or not frame_path.exists():
        raise RuntimeError(f"Não foi possível extrair frame da capa: {proc.stderr[-400:]}")
    return frame_path


def upsert_vitrine_entry(
    links_path: Path,
    *,
    ep: int,
    episode_code: str,
    title: str,
    category: str,
    url: str,
    cover_rel_path: str,
    price: str = "",
    publish_at: str = "",
) -> None:
    """Insere ou atualiza um episódio no JSON da vitrine mantendo ordem mais recente primeiro."""
    if links_path.exists():
        with links_path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        items = data.get("items", []) if isinstance(data, dict) else []
    else:
        items = []

    cat_label, _ = CATEGORY_LABELS.get(category.strip().lower(), ("Tech", ""))
    new_entry: dict[str, Any] = {
        "ep": ep,
        "code": episode_code,
        "title": title.strip(),
        "category": cat_label,
        "price": price.strip(),
        "url": url.strip(),
        "cover": cover_rel_path,
        "publish_at": publish_at.strip(),
        "updated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }

    filtered = [item for item in items if int(item.get("ep", -1)) != ep]
    filtered.append(new_entry)
    filtered.sort(key=lambda item: int(item.get("ep", 0)), reverse=True)

    links_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "brand": "Promos do Corvo",
        "handle": "@promo.corvo",
        "updated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "items": filtered,
    }
    tmp_path = links_path.with_suffix(".tmp")
    with tmp_path.open("w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    tmp_path.replace(links_path)


def generate_post_bundle(
    *,
    input_video: Path,
    episode: int | str,
    title: str,
    hook: str,
    link: str,
    category: str = "tech",
    price: str = "",
    publish_at: str = "",
    keyword: str = "CORVO",
    max_duration: float = 12.0,
    cover_image: Path | None = None,
    update_docs: bool = True,
    output_base: Path = OUTPUT_DIR,
    docs_dir: Path = DOCS_DIR,
) -> GeneratedPostBundle:
    """Executa o pipeline completo: Reel 9:16 + capa + legenda + vitrine."""
    ep_num, ep_code = format_episode_code(episode)
    ep_dir = output_base / f"EP_{ep_num:02d}"
    ep_dir.mkdir(parents=True, exist_ok=True)

    video_out = ep_dir / f"reel_ep_{ep_num:02d}.mp4"
    cover_out = ep_dir / f"capa_ep_{ep_num:02d}.jpg"
    caption_out = ep_dir / "legenda.txt"
    meta_out = ep_dir / "meta.json"

    render_reel_video(
        input_video=input_video,
        output_video=video_out,
        episode_code=ep_code,
        keyword=keyword,
        max_duration=max_duration,
    )

    if cover_image is not None and cover_image.exists():
        img = Image.open(cover_image).convert("RGB")
        min_side = min(img.width, img.height)
        left = (img.width - min_side) // 2
        top = (img.height - min_side) // 2
        img.crop((left, top, left + min_side, top + min_side)).resize(
            (1080, 1080), Image.Resampling.LANCZOS
        ).save(cover_out, "JPEG", quality=92)
    else:
        with tempfile.TemporaryDirectory() as tmpdir:
            raw_frame = extract_preview_frame(video_out, Path(tmpdir) / "frame.jpg")
            render_cover_image(
                frame_path=raw_frame,
                output_path=cover_out,
                episode_code=ep_code,
                title=title,
                category=category,
                price=price,
            )

    caption_text = build_caption(
        episode_code=ep_code,
        title=title,
        hook=hook,
        category=category,
        keyword=keyword,
    )
    caption_out.write_text(caption_text, encoding="utf-8")

    meta_payload = {
        "ep": ep_num,
        "code": ep_code,
        "title": title.strip(),
        "hook": hook.strip(),
        "category": category.strip().lower(),
        "price": price.strip(),
        "link": link.strip(),
        "publish_at": publish_at.strip(),
        "video": video_out.name,
        "cover": cover_out.name,
    }
    meta_out.write_text(
        json.dumps(meta_payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    docs_cover_path: Path | None = None
    if update_docs:
        covers_dir = docs_dir / "covers"
        covers_dir.mkdir(parents=True, exist_ok=True)
        docs_cover_path = covers_dir / f"ep-{ep_num:02d}.jpg"
        shutil.copy2(cover_out, docs_cover_path)
        upsert_vitrine_entry(
            docs_dir / "links.json",
            ep=ep_num,
            episode_code=ep_code,
            title=title,
            category=category,
            url=link,
            cover_rel_path=f"covers/ep-{ep_num:02d}.jpg",
            price=price,
            publish_at=publish_at,
        )

    return GeneratedPostBundle(
        episode_code=ep_code,
        output_dir=ep_dir,
        video_path=video_out,
        cover_path=cover_out,
        caption_path=caption_out,
        meta_path=meta_out,
        docs_cover_path=docs_cover_path,
    )


_NEXT_DATA_RE = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)
_EP_PREFIX_RE = re.compile(r"^\s*EP\.?\s*(\d+)\s*[-–:|]\s*(.+)$", re.IGNORECASE)


def _normalize_text(text: str) -> str:
    """Remove acentos e converte para minúsculas para classificação simples."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", stripped.lower())).strip()


def _infer_category_from_title(title: str) -> str:
    """Classifica um título em tech, leitura ou decor."""
    norm = _normalize_text(title)
    if any(term in norm for term in ("luminaria leitura", "livro", "leitura", "kindle", "marca pagina", "estante")):
        return "leitura"
    if any(term in norm for term in ("teclado", "mouse", "headset", "suporte", "monitor", "estabilizador", "hub usb", "ssd", "mousepad")):
        return "tech"
    if any(term in norm for term in ("luminaria", "led", "luz", "abajur", "decor", "quadro", "umidificador", "organizador mesa")):
        return "decor"
    return "tech"


def parse_linktree_html(html_text: str) -> list[dict[str, str]]:
    """Extrai links públicos e miniaturas embutidos em uma página do Linktree."""
    match = _NEXT_DATA_RE.search(html_text)
    if not match:
        raise RuntimeError("Não foi possível localizar dados públicos na página do Linktree.")

    payload = json.loads(match.group(1))
    raw_links = payload.get("props", {}).get("pageProps", {}).get("links", [])
    results: list[dict[str, str]] = []
    for item in raw_links:
        url = str(item.get("url") or "").strip()
        title = str(item.get("title") or "").strip()
        if not url or not title:
            continue
        results.append(
            {
                "title": title,
                "url": url,
                "thumbnail": str(item.get("thumbnail") or "").strip(),
            }
        )
    return results


def import_from_linktree(
    linktree_url: str,
    docs_dir: Path = DOCS_DIR,
    timeout: int = 20,
) -> list[dict[str, Any]]:
    """Importa links e capas públicas do Linktree direto para a vitrine em docs/."""
    session = requests.Session()
    session.headers.update({"User-Agent": "Mozilla/5.0"})
    response = session.get(linktree_url, timeout=timeout)
    response.raise_for_status()

    items = parse_linktree_html(response.text)
    covers_dir = docs_dir / "covers"
    covers_dir.mkdir(parents=True, exist_ok=True)
    links_path = docs_dir / "links.json"

    imported: list[dict[str, Any]] = []
    total = len(items)
    for idx, item in enumerate(items):
        raw_title = item["title"]
        ep_match = _EP_PREFIX_RE.match(raw_title)
        if ep_match:
            ep_num = int(ep_match.group(1))
            clean_title = ep_match.group(2).strip()
        else:
            ep_num = total - idx
            clean_title = raw_title

        ep_code = f"#{ep_num:02d}"
        category = _infer_category_from_title(clean_title)
        cover_rel = ""
        thumb_url = item["thumbnail"]
        if thumb_url:
            cover_dest = covers_dir / f"ep-{ep_num:02d}.jpg"
            img_resp = session.get(thumb_url, timeout=timeout)
            img_resp.raise_for_status()
            cover_dest.write_bytes(img_resp.content)
            cover_rel = f"covers/ep-{ep_num:02d}.jpg"

        upsert_vitrine_entry(
            links_path,
            ep=ep_num,
            episode_code=ep_code,
            title=clean_title,
            category=category,
            url=item["url"],
            cover_rel_path=cover_rel,
        )
        imported.append(
            {
                "ep": ep_num,
                "code": ep_code,
                "title": clean_title,
                "category": category,
                "url": item["url"],
                "cover": cover_rel,
            }
        )
    return imported
