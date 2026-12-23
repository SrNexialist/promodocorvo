"""Gerador de Reels 9:16, capas de vitrine, legendas e atualização do Link na Bio."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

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
    "hardware": ("Hardware", "#pcgamerbrasil #hardwarebrasil #upgradepc"),
    "hardware_upgrade": ("Hardware & Upgrade", "#pcgamerbrasil #hardwarebrasil #upgradepc"),
    "tech": ("Tech", "#setupbrasil #setupgamerbr #perifericos"),
    "setup": ("Tech", "#setupbrasil #setupgamerbr #perifericos"),
    "setup_perifericos": ("Setup & Periféricos", "#setupbrasil #setupgamerbr #perifericos"),
    "gadgets": ("Tech", "#gadgetsbrasil #tecnologiabrasil #achadinhostech"),
    "gadgets_energia": ("Gadgets & Energia", "#gadgetsbrasil #tecnologiabrasil #achadinhostech"),
    "decor": ("Décor & Cozy", "#decoracaobrasil #quartocozy #homeofficebrasil"),
    "decor_workspace": ("Décor & Workspace", "#decoracaobrasil #workspacebrasil #homeofficebrasil"),
    "conforto_casa": ("Conforto & Casa", "#casabrasil #homeofficebrasil #conforto"),
    "cuidado_pessoal": ("Cuidado Pessoal", "#cuidadopessoal #rotinamasculina #achadinhostech"),
    "casa_inteligente": ("Casa Inteligente", "#casainteligente #smarthomebrasil #segurancaresidencial"),
}


def resolve_category(category: str) -> tuple[str, str]:
    """Resolve chave interna ou rótulo personalizado para (label_exibicao, hashtags)."""
    raw = (category or "").strip()
    if not raw:
        return "Tech", "#setupbrasil #perifericos"
    low = raw.lower()
    if low in CATEGORY_LABELS:
        return CATEGORY_LABELS[low]
    for label, tags in CATEGORY_LABELS.values():
        if label.lower() == low:
            return label, tags
    return raw, "#achadinhosbrasil #shopeebrasil"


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
    price: str = "",
) -> str:
    """Gera legenda pronta no padrão de conversão e ancoragem Brasil do @promo.corvo."""
    _, extra_tags = resolve_category(category)
    clean_title = title.strip()
    clean_hook = hook.strip()
    clean_price = price.strip()
    if clean_price and "r$" not in clean_hook.lower():
        body_block = f"{clean_hook}\nFaixa de preço: {clean_price}."
    else:
        body_block = clean_hook
    ep_digits = episode_code.lstrip("#")
    return (
        f"{clean_title} - EP. {ep_digits} 🐦\n\n"
        f"{body_block}\n\n"
        f"Quer que eu pouse o link direto na sua DM? "
        f"Comenta {keyword.upper()} aqui embaixo (ou encontra pelo {episode_code} no link da bio). 🖤\n\n"
        f"#promosdocorvo #achadinhosbrasil #shopeebrasil {extra_tags}\n"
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


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, value))


def _ease_out_quart(t: float) -> float:
    x = _clamp01(t)
    return 1.0 - ((1.0 - x) ** 4)


def _ease_in_cubic(t: float) -> float:
    x = _clamp01(t)
    return x ** 3


def _scale_alpha(image: Image.Image, factor: float) -> Image.Image:
    """Multiplica o canal alpha de uma imagem RGBA por factor (0.0 a 1.0)."""
    f = _clamp01(factor)
    if f >= 0.999:
        return image
    if f <= 0.001:
        return Image.new("RGBA", image.size, (0, 0, 0, 0))
    out = image.copy()
    alpha = out.getchannel("A").point(lambda a: int(a * f))
    out.putalpha(alpha)
    return out


def _build_cta_content_layer(
    canvas_w: int,
    canvas_h: int,
    pad_x: int,
    pad_y: int,
    pill_w: int,
    pill_h: int,
    episode_code: str,
    keyword: str,
    price: str = "",
) -> Image.Image:
    """Pré-renderiza os elementos internos do card (logo, CTA, preço BR opcional e selo #EP)."""
    layer = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    badge_font = _load_font(33, bold=True)
    measure = ImageDraw.Draw(layer)
    tb = measure.textbbox((0, 0), episode_code, font=badge_font)
    bw = (tb[2] - tb[0]) + 42
    bh = 62
    bx = pad_x + pill_w - bw - 24
    by = pad_y + (pill_h - bh) // 2

    # Brilho âmbar sutil atrás do selo #EP
    glow = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow)
    glow_draw.rounded_rectangle(
        (bx - 10, by - 10, bx + bw + 10, by + bh + 10),
        radius=24,
        fill=(*THEME["ember"], 115),
    )
    layer = Image.alpha_composite(layer, glow.filter(ImageFilter.GaussianBlur(14)))
    draw = ImageDraw.Draw(layer)

    # Faixa de acento lateral em brasa
    draw.rounded_rectangle(
        (pad_x + 14, pad_y + 30, pad_x + 20, pad_y + pill_h - 30),
        radius=4,
        fill=(*THEME["ember"], 245),
    )

    logo = _make_circular_logo(86)
    text_left = pad_x + 38
    if logo is not None:
        layer.alpha_composite(logo, (pad_x + 28, pad_y + (pill_h - 86) // 2))
        text_left = pad_x + 132

    font_main = _load_font(33, bold=True)
    font_sub = _load_font(22, bold=False)
    cta_line = f'Comente "{keyword.upper()}" para o link'
    draw.text((text_left, pad_y + 24), cta_line, font=font_main, fill=(*THEME["parchment"], 255))

    clean_price = price.strip()
    max_right = bx - 18
    if clean_price:
        font_price_pill = _load_font(25, bold=True)
        pb = draw.textbbox((0, 0), clean_price, font=font_price_pill)
        pw = (pb[2] - pb[0]) + 26
        max_pill_w = max(140, max_right - text_left)
        if pw > max_pill_w:
            font_price_pill = _load_font(21, bold=True)
            pb = draw.textbbox((0, 0), clean_price, font=font_price_pill)
            pw = min(max_pill_w, (pb[2] - pb[0]) + 22)

        py = pad_y + 74
        draw.rounded_rectangle(
            (text_left, py, text_left + pw, py + 42),
            radius=11,
            fill=(*THEME["parchment"], 240),
        )
        draw.text((text_left + 13, py + 6), clean_price, font=font_price_pill, fill=(*THEME["bg_dark"], 255))

        rem_x = text_left + pw + 14
        rem_w = max_right - rem_x
        for suffix in ("•  Brasil  •  @promo.corvo", "•  @promo.corvo", "•  Brasil"):
            sb = draw.textbbox((0, 0), suffix, font=font_sub)
            if (sb[2] - sb[0]) <= rem_w:
                draw.text((rem_x, py + 9), suffix, font=font_sub, fill=(*THEME["muted"], 255))
                break
    else:
        sub_line = f"Ou busque {episode_code} no link da bio  •  Brasil"
        draw.text((text_left, pad_y + 78), sub_line, font=font_sub, fill=(*THEME["muted"], 255))

    draw.rounded_rectangle(
        (bx, by, bx + bw, by + bh),
        radius=18,
        fill=(*THEME["ember"], 255),
        outline=(255, 196, 156, 175),
        width=2,
    )
    draw.text((bx + 21, by + 11), episode_code, font=badge_font, fill=(255, 250, 245, 255))
    return layer


def render_cta_animation_frames(
    frames_dir: Path,
    episode_code: str,
    keyword: str = "CORVO",
    duration: float = 3.5,
    fps: int = 30,
    price: str = "",
) -> int:
    """Gera sequência PNG RGBA suave: expande do centro -> estabiliza com sheen -> recolhe."""
    frames_dir.mkdir(parents=True, exist_ok=True)
    canvas_w, canvas_h = 920, 216
    pad_x, pad_y = 40, 36
    full_w, pill_h = 840, 142
    min_w = 150
    center_x = canvas_w // 2

    total_frames = max(18, int(round(duration * fps)))
    open_dur = min(0.58, duration * 0.25)
    close_dur = min(0.48, duration * 0.22) if duration >= 1.4 else 0.0
    close_start = max(open_dur + 0.2, duration - close_dur)
    sheen_start = open_dur + 0.45
    sheen_dur = 0.72

    content_full = _build_cta_content_layer(
        canvas_w, canvas_h, pad_x, pad_y, full_w, pill_h, episode_code, keyword, price=price
    )

    # Pré-renderiza o estado estável completo (usado em todo o meio sem recalcular)
    def _compose_pill(cur_w: int, shell_alpha: float, content_alpha: float, sheen_pos: float | None) -> Image.Image:
        half_w = max(min_w // 2, cur_w // 2)
        x0 = center_x - half_w
        x1 = center_x + half_w
        y0 = pad_y
        y1 = pad_y + pill_h
        radius = min(36, (x1 - x0) // 2)

        frame = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))

        # Sombra suave
        shadow = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
        sdraw = ImageDraw.Draw(shadow)
        sdraw.rounded_rectangle(
            (x0, y0 + 10, x1, y1 + 10),
            radius=radius,
            fill=(0, 0, 0, int(175 * shell_alpha)),
        )
        frame = Image.alpha_composite(frame, shadow.filter(ImageFilter.GaussianBlur(14)))

        # Corpo da pílula + borda dupla bronze
        pill = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
        pdraw = ImageDraw.Draw(pill)
        pdraw.rounded_rectangle(
            (x0, y0, x1, y1),
            radius=radius,
            fill=(*THEME["bg_dark"], int(236 * shell_alpha)),
            outline=(*THEME["bronze"], int(230 * shell_alpha)),
            width=3,
        )
        if (x1 - x0) > 24:
            pdraw.rounded_rectangle(
                (x0 + 6, y0 + 6, x1 - 6, y1 - 6),
                radius=max(8, radius - 5),
                outline=(*THEME["bronze"], int(85 * shell_alpha)),
                width=1,
            )
        frame = Image.alpha_composite(frame, pill)

        # Conteúdo interno recortado dentro da largura atual da pílula
        if content_alpha > 0.01:
            clip_mask = Image.new("L", (canvas_w, canvas_h), 0)
            cm_draw = ImageDraw.Draw(clip_mask)
            cm_draw.rounded_rectangle((x0 + 4, y0 + 4, x1 - 4, y1 - 4), radius=max(8, radius - 3), fill=255)
            faded_content = _scale_alpha(content_full, content_alpha)
            clipped = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
            clipped.paste(faded_content, (0, 0), clip_mask)
            frame = Image.alpha_composite(frame, clipped)

        # Reflexo diagonal suave passando uma vez (sem mexer a posição do card)
        if sheen_pos is not None:
            sheen = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
            sh_draw = ImageDraw.Draw(sheen)
            sx = int(x0 - 160 + (cur_w + 320) * sheen_pos)
            sh_draw.polygon(
                [(sx, y0), (sx + 90, y0), (sx + 30, y1), (sx - 60, y1)],
                fill=(255, 240, 224, 34),
            )
            sheen = sheen.filter(ImageFilter.GaussianBlur(10))
            clip_mask = Image.new("L", (canvas_w, canvas_h), 0)
            ImageDraw.Draw(clip_mask).rounded_rectangle(
                (x0 + 2, y0 + 2, x1 - 2, y1 - 2), radius=max(8, radius - 2), fill=255
            )
            clipped_sheen = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
            clipped_sheen.paste(sheen, (0, 0), clip_mask)
            frame = Image.alpha_composite(frame, clipped_sheen)

        return frame

    steady_path: Path | None = None

    for idx in range(total_frames):
        t = idx / fps
        out_file = frames_dir / f"cta_{idx + 1:04d}.png"

        if t < open_dur:
            p = _ease_out_quart(t / open_dur)
            cur_w = int(min_w + (full_w - min_w) * p)
            shell_alpha = _clamp01(t / min(0.22, open_dur))
            content_alpha = _ease_out_quart((t - open_dur * 0.35) / (open_dur * 0.65))
            _compose_pill(cur_w, shell_alpha, content_alpha, None).save(out_file, "PNG")
        elif close_dur > 0 and t >= close_start:
            q = _clamp01((t - close_start) / close_dur)
            eased = _ease_in_cubic(q)
            cur_w = int(full_w - (full_w - min_w) * eased)
            content_alpha = _clamp01(1.0 - (q / 0.45))
            shell_alpha = _clamp01(1.0 - max(0.0, (q - 0.35) / 0.65))
            _compose_pill(cur_w, shell_alpha, content_alpha, None).save(out_file, "PNG")
        elif sheen_start <= t <= (sheen_start + sheen_dur) and (close_dur == 0 or t < close_start):
            sheen_pos = _clamp01((t - sheen_start) / sheen_dur)
            _compose_pill(full_w, 1.0, 1.0, sheen_pos).save(out_file, "PNG")
        else:
            if steady_path is None:
                _compose_pill(full_w, 1.0, 1.0, None).save(out_file, "PNG")
                steady_path = out_file
            else:
                shutil.copy2(steady_path, out_file)

    return total_frames


def render_top_scrim_png(output_path: Path, width: int = 1080, height: int = 560) -> Path:
    """Cria gradiente escuro suave no topo para contraste do card na área segura superior."""
    scrim = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(scrim)
    for y in range(height):
        ratio = 1.0 - (y / max(1, height - 1))
        alpha = int(140 * (ratio ** 1.6))
        draw.line([(0, y), (width, y)], fill=(*THEME["bg_dark"], alpha))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    scrim.save(output_path, "PNG")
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

    # Selo #EP no canto superior esquerdo + categoria (com ajuste automático de fonte para não tocar a logo)
    cat_label, _ = resolve_category(category)
    ep_font = _load_font(44, bold=True)

    ep_box = draw.textbbox((0, 0), episode_code, font=ep_font)
    ep_w = (ep_box[2] - ep_box[0]) + 48
    draw.rounded_rectangle((54, 54, 54 + ep_w, 132), radius=20, fill=(*THEME["ember"], 245))
    draw.text((78, 68), episode_code, font=ep_font, fill=(255, 250, 245, 255))

    cat_text = f"•  {cat_label.upper()}  •"
    cat_left = 54 + ep_w + 18
    max_cat_w = (size - 186 - 18) - cat_left
    cat_font = _load_font(30, bold=True)
    cat_pad = 42
    for fsize, pad in ((30, 42), (26, 36), (23, 30), (20, 26)):
        cand_font = _load_font(fsize, bold=True)
        cand_box = draw.textbbox((0, 0), cat_text, font=cand_font)
        if (cand_box[2] - cand_box[0]) + pad <= max_cat_w or fsize == 20:
            cat_font = cand_font
            cat_pad = pad
            cat_box = cand_box
            break
    cat_w = min(max_cat_w, (cat_box[2] - cat_box[0]) + cat_pad)
    cat_h = cat_box[3] - cat_box[1]
    cat_text_y = 62 + ((62 - cat_h) // 2) - cat_box[1]
    draw.rounded_rectangle(
        (cat_left, 62, cat_left + cat_w, 124),
        radius=18,
        fill=(*THEME["bg_dark"], 220),
        outline=(*THEME["bronze"], 200),
        width=2,
    )
    draw.text((cat_left + cat_pad // 2, cat_text_y), cat_text, font=cat_font, fill=(*THEME["parchment"], 255))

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


def render_reel_cover_image(
    frame_path: Path,
    output_path: Path,
    episode_code: str,
    title: str,
    category: str = "tech",
    price: str = "",
) -> Path:
    """Monta capa 9:16 (1080x1920) com todos os elementos na zona segura central 3:4 (y=240..1680).

    - Se a imagem já vier expandida em 9:16 (aspect <= 0.72), preenche 1080x1920 diretamente.
    - Se a imagem for 1:1 ou horizontal, cria extensão desfocada/escura da própria foto e funde
      suavemente o produto no centro sem bordas duras.
    """
    width, height = 1080, 1920
    frame = Image.open(frame_path).convert("RGB")
    aspect = frame.width / max(1, frame.height)

    if aspect <= 0.72:
        # Imagem já vertical/expandida -> preenche 1080x1920 sem distorção
        scale = max(width / frame.width, height / frame.height)
        rw = int(round(frame.width * scale))
        rh = int(round(frame.height * scale))
        resized = frame.resize((rw, rh), Image.Resampling.LANCZOS)
        left = (rw - width) // 2
        top = (rh - height) // 2
        canvas = resized.crop((left, top, left + width, top + height)).convert("RGBA")
    else:
        # Fundo contínuo a partir da própria imagem (blur + escurecimento na paleta da marca)
        bg_scale = max(width / frame.width, height / frame.height)
        bw = int(round(frame.width * bg_scale))
        bh = int(round(frame.height * bg_scale))
        bg = frame.resize((bw, bh), Image.Resampling.LANCZOS)
        bg = bg.crop(((bw - width) // 2, (bh - height) // 2, (bw + width) // 2, (bh + height) // 2))
        bg = bg.filter(ImageFilter.GaussianBlur(radius=38))
        bg = ImageEnhance.Brightness(bg).enhance(0.42)
        dark_tint = Image.new("RGB", (width, height), THEME["bg_dark"])
        bg = Image.blend(bg, dark_tint, 0.35).convert("RGBA")

        # Crop central 1:1 do produto, fundido suavemente com máscara alfa vertical no centro
        min_side = min(frame.width, frame.height)
        cl = (frame.width - min_side) // 2
        ct = (frame.height - min_side) // 2
        prod = frame.crop((cl, ct, cl + min_side, ct + min_side)).resize(
            (width, width), Image.Resampling.LANCZOS
        ).convert("RGBA")

        mask = Image.new("L", (width, width), 255)
        mask_draw = ImageDraw.Draw(mask)
        fade_top = 150
        fade_bottom = 170
        for y in range(fade_top):
            alpha = int(255 * ((y / fade_top) ** 1.4))
            mask_draw.line([(0, y), (width, y)], fill=alpha)
        for y in range(width - fade_bottom, width):
            ratio = (width - 1 - y) / fade_bottom
            alpha = int(255 * (max(0.0, ratio) ** 1.4))
            mask_draw.line([(0, y), (width, y)], fill=alpha)
        prod.putalpha(mask)

        canvas = bg
        canvas.alpha_composite(prod, (0, (height - width) // 2))

    # Vinhetas superior e inferior para leitura perfeita na zona segura 3:4 (y=240..1680)
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    ov_draw = ImageDraw.Draw(overlay)
    for y in range(0, 480):
        ratio = 1.0 - (y / 480)
        alpha = int(190 * (ratio ** 1.35))
        ov_draw.line([(0, y), (width, y)], fill=(*THEME["bg_dark"], alpha))
    for y in range(1180, height):
        ratio = (y - 1180) / (height - 1180)
        alpha = int(242 * (ratio ** 1.25))
        ov_draw.line([(0, y), (width, y)], fill=(*THEME["bg_dark"], alpha))

    canvas = Image.alpha_composite(canvas, overlay)
    draw = ImageDraw.Draw(canvas)

    # Moldura dupla vitoriana alinhada à zona segura 3:4 (aparece inteira no grid do perfil e centralizada no 9:16)
    safe_top, safe_bottom = 248, 1672
    draw.rectangle((22, safe_top, width - 22, safe_bottom), outline=(*THEME["bronze"], 190), width=4)
    draw.rectangle((34, safe_top + 12, width - 34, safe_bottom - 12), outline=(*THEME["bronze"], 95), width=2)

    # Selo #EP + categoria + logo circular no topo da zona segura 3:4
    cat_label, _ = resolve_category(category)
    ep_font = _load_font(44, bold=True)

    header_y = safe_top + 42
    ep_box = draw.textbbox((0, 0), episode_code, font=ep_font)
    ep_w = (ep_box[2] - ep_box[0]) + 48
    draw.rounded_rectangle((58, header_y, 58 + ep_w, header_y + 78), radius=20, fill=(*THEME["ember"], 245))
    draw.text((82, header_y + 14), episode_code, font=ep_font, fill=(255, 250, 245, 255))

    cat_text = f"•  {cat_label.upper()}  •"
    cat_left = 58 + ep_w + 18
    max_cat_w = (width - 190 - 18) - cat_left
    cat_font = _load_font(30, bold=True)
    cat_pad = 42
    for fsize, pad in ((30, 42), (26, 36), (23, 30), (20, 26)):
        cand_font = _load_font(fsize, bold=True)
        cand_box = draw.textbbox((0, 0), cat_text, font=cand_font)
        if (cand_box[2] - cand_box[0]) + pad <= max_cat_w or fsize == 20:
            cat_font = cand_font
            cat_pad = pad
            cat_box = cand_box
            break
    cat_w = min(max_cat_w, (cat_box[2] - cat_box[0]) + cat_pad)
    cat_h = cat_box[3] - cat_box[1]
    cat_text_y = header_y + 8 + ((62 - cat_h) // 2) - cat_box[1]
    draw.rounded_rectangle(
        (cat_left, header_y + 8, cat_left + cat_w, header_y + 70),
        radius=18,
        fill=(*THEME["bg_dark"], 220),
        outline=(*THEME["bronze"], 200),
        width=2,
    )
    draw.text((cat_left + cat_pad // 2, cat_text_y), cat_text, font=cat_font, fill=(*THEME["parchment"], 255))

    logo = _make_circular_logo(132)
    if logo is not None:
        canvas.alpha_composite(logo, (width - 190, header_y - 6))

    # Título e preço opcional ancorados na base da zona segura 3:4
    title_font = _load_font(54, bold=True)
    lines = _wrap_text(draw, title.strip(), title_font, max_width=width - 128, max_lines=2)
    bottom_y = safe_bottom - 58
    if price.strip():
        price_font = _load_font(42, bold=True)
        p_text = price.strip()
        pb = draw.textbbox((0, 0), p_text, font=price_font)
        pw = (pb[2] - pb[0]) + 44
        py = bottom_y - 68
        draw.rounded_rectangle((62, py, 62 + pw, py + 64), radius=16, fill=(*THEME["parchment"], 245))
        draw.text((84, py + 10), p_text, font=price_font, fill=(*THEME["bg_dark"], 255))
        bottom_y = py - 26

    line_height = 66
    start_y = bottom_y - (len(lines) * line_height)
    for idx, line in enumerate(lines):
        draw.text((64, start_y + idx * line_height), line, font=title_font, fill=(*THEME["parchment"], 255))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(output_path, "JPEG", quality=92)
    return output_path


def compute_cta_window(target_duration: float, max_visible: float = 6.0) -> tuple[float, float]:
    """Calcula (inicio, duracao) do card unificado (ancora Brasil nos 3s iniciais sem poluir o vídeo).

    - Vídeos >= 3s: entra aos 0.5s e permanece visível por no máximo 6.0s (desaparece aos 6.5s).
    - Vídeos < 3s: entra aos 0.3s e fica até o fim (limitado a max_visible).
    """
    dur = max(1.5, float(target_duration))
    cta_start = 0.5 if dur >= 3.0 else 0.3
    cta_duration = min(float(max_visible), max(1.0, dur - cta_start))
    return round(cta_start, 2), round(cta_duration, 2)


def render_reel_video(
    input_video: Path,
    output_video: Path,
    episode_code: str,
    keyword: str = "CORVO",
    max_duration: float = 12.0,
    cta_seconds: float | None = None,
    enhance_video: bool = True,
    price: str = "",
    trim_start: float = 0.0,
) -> VideoMetadata:
    """Renderiza Reel 9:16 (1080x1920) com corte inicial opcional (originalidade do frame 1) e card CTA."""
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    meta = probe_video(input_video, ffmpeg_exe=ffmpeg_exe)

    safe_trim = max(0.0, float(trim_start))
    if meta.duration > 0 and safe_trim >= meta.duration - 1.0:
        safe_trim = max(0.0, meta.duration - 1.5)
    available_duration = max(0.0, meta.duration - safe_trim) if meta.duration > 0 else 0.0

    target_duration = available_duration
    if max_duration > 0 and available_duration > 0:
        target_duration = min(available_duration, max_duration)
    elif target_duration <= 0:
        target_duration = max_duration if max_duration > 0 else 10.0

    if cta_seconds is not None and cta_seconds > 0:
        cta_duration = min(target_duration, max(1.6, cta_seconds))
        cta_start = max(0.0, target_duration - cta_duration)
    else:
        cta_start, cta_duration = compute_cta_window(target_duration)
    cta_end = min(target_duration, cta_start + cta_duration)
    scrim_fade_in = min(0.45, cta_duration * 0.22)
    scrim_fade_out = 0.35 if cta_duration >= 1.4 else 0.0
    scrim_fade_out_start = max(cta_start + scrim_fade_in, cta_end - scrim_fade_out)

    aspect_ratio = meta.width / max(1, meta.height)
    enhance_chain = (
        ",hqdn3d=1.5:1.5:3:3,"
        "unsharp=5:5:0.75:3:3:0.35,"
        "eq=contrast=1.06:saturation=1.10:brightness=0.01"
        if enhance_video
        else ""
    )

    scrim_fade_out_filter = (
        f",fade=t=out:st={scrim_fade_out_start:.2f}:d={scrim_fade_out:.2f}:alpha=1"
        if scrim_fade_out > 0
        else ""
    )

    output_video.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        frames_dir = tmp / "cta_frames"
        render_cta_animation_frames(
            frames_dir=frames_dir,
            episode_code=episode_code,
            keyword=keyword,
            duration=cta_duration,
            fps=30,
            price=price,
        )
        scrim_png = render_top_scrim_png(tmp / "scrim.png")
        card_pattern = str(frames_dir / "cta_%04d.png")
        # Topo seguro dos Reels (abaixo do header 211px e acima do produto e ícones laterais)
        card_y = 225

        cmd: list[str] = [ffmpeg_exe, "-y"]
        if safe_trim > 0:
            cmd.extend(["-ss", f"{safe_trim:.2f}"])
        cmd.extend(["-i", str(input_video)])
        if max_duration > 0 and available_duration > max_duration:
            cmd.extend(["-t", f"{target_duration:.2f}"])

        if aspect_ratio <= 0.85:
            # Vídeo já vertical ou quase 4:5 -> tela cheia 9:16 com upscale Lanczos
            cmd.extend(["-loop", "1", "-framerate", "30", "-i", str(scrim_png)])
            cmd.extend(["-itsoffset", f"{cta_start:.2f}", "-framerate", "30", "-i", card_pattern])
            filter_complex = (
                f"[0:v]scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,"
                f"crop=1080:1920,setsar=1,fps=30{enhance_chain}[base];"
                f"[1:v]format=rgba,fade=t=in:st={cta_start:.2f}:d={scrim_fade_in:.2f}:alpha=1{scrim_fade_out_filter}[scrim];"
                f"[2:v]format=rgba[card];"
                f"[base][scrim]overlay=0:0:enable='between(t,{cta_start:.2f},{cta_end:.2f})':shortest=1[with_scrim];"
                f"[with_scrim][card]overlay=x=(W-w)/2:y={card_y}:enable='between(t,{cta_start:.2f},{cta_end:.2f})':eof_action=pass[v]"
            )
        else:
            # Vídeo quadrado/horizontal -> fundo vitoriano da marca + produto nítido
            backdrop_png = render_victorian_backdrop_png(tmp / "backdrop.png")
            cmd.extend(["-loop", "1", "-framerate", "30", "-i", str(backdrop_png)])
            cmd.extend(["-loop", "1", "-framerate", "30", "-i", str(scrim_png)])
            cmd.extend(["-itsoffset", f"{cta_start:.2f}", "-framerate", "30", "-i", card_pattern])
            filter_complex = (
                f"[0:v]scale=1020:1360:force_original_aspect_ratio=decrease:flags=lanczos,"
                f"setsar=1,fps=30{enhance_chain}[fg];"
                "[1:v]scale=1080:1920:flags=lanczos,setsar=1[bg];"
                "[bg][fg]overlay=(W-w)/2:(H-h)/2+40:shortest=1[comp];"
                f"[2:v]format=rgba,fade=t=in:st={cta_start:.2f}:d={scrim_fade_in:.2f}:alpha=1{scrim_fade_out_filter}[scrim];"
                f"[3:v]format=rgba[card];"
                f"[comp][scrim]overlay=0:0:enable='between(t,{cta_start:.2f},{cta_end:.2f})':shortest=1[with_scrim];"
                f"[with_scrim][card]overlay=x=(W-w)/2:y={card_y}:enable='between(t,{cta_start:.2f},{cta_end:.2f})':eof_action=pass[v]"
            )

        cmd.extend(["-filter_complex", filter_complex, "-map", "[v]"])
        if meta.has_audio:
            cmd.extend(["-map", "0:a?", "-c:a", "aac", "-b:a", "160k"])
        else:
            cmd.append("-an")

        crf = "17" if enhance_video else "20"
        cmd.extend(
            [
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-profile:v",
                "high",
                "-level",
                "4.2",
                "-crf",
                crf,
                "-pix_fmt",
                "yuv420p",
                "-color_primaries",
                "bt709",
                "-color_trc",
                "bt709",
                "-colorspace",
                "bt709",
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

    cat_label, _ = resolve_category(category)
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


def _sanitize_file_label(title: str, max_len: int = 48) -> str:
    """Limpa título para uso seguro em nomes de pasta/arquivo no Windows."""
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", title.strip())
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip(" .")
    return cleaned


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
    trim_start: float = 0.0,
    enhance_video: bool = True,
    cover_image: Path | None = None,
    update_docs: bool = True,
    output_base: Path = OUTPUT_DIR,
    docs_dir: Path = DOCS_DIR,
) -> GeneratedPostBundle:
    """Executa o pipeline completo: Reel 9:16 + capa + legenda + vitrine."""
    ep_num, ep_code = format_episode_code(episode)
    label = _sanitize_file_label(title)
    folder_name = f"EP_{ep_num:02d} - {label}" if label else f"EP_{ep_num:02d}"
    ep_dir = output_base / folder_name
    ep_dir.mkdir(parents=True, exist_ok=True)

    video_out = ep_dir / f"{folder_name}.mp4"
    cover_out = ep_dir / f"{folder_name}_capa.jpg"
    cover_reel_out = ep_dir / f"{folder_name}_capa_9x16.jpg"
    caption_out = ep_dir / "legenda.txt"
    meta_out = ep_dir / "meta.json"

    render_reel_video(
        input_video=input_video,
        output_video=video_out,
        episode_code=ep_code,
        keyword=keyword,
        max_duration=max_duration,
        enhance_video=enhance_video,
        price=price,
        trim_start=trim_start,
    )

    if cover_image is not None and cover_image.exists():
        render_cover_image(
            frame_path=cover_image,
            output_path=cover_out,
            episode_code=ep_code,
            title=title,
            category=category,
            price=price,
        )
        render_reel_cover_image(
            frame_path=cover_image,
            output_path=cover_reel_out,
            episode_code=ep_code,
            title=title,
            category=category,
            price=price,
        )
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
            render_reel_cover_image(
                frame_path=raw_frame,
                output_path=cover_reel_out,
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
        price=price,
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
        "cover_reel": cover_reel_out.name,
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
