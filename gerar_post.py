"""CLI para gerar Reels 9:16, capa, legenda e atualizar a vitrine Link na Bio."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from src.reel_generator import generate_post_bundle


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Gera Reel 9:16, capa da vitrine, legenda e atualiza o Link na Bio do Promos do Corvo."
    )
    parser.add_argument("--video", required=True, type=Path, help="Caminho do vídeo bruto.")
    parser.add_argument("--ep", required=True, help="Número do episódio (ex.: 5 ou #05).")
    parser.add_argument("--title", required=True, help="Nome curto do produto.")
    parser.add_argument("--hook", required=True, help="Texto de gancho/descrição da legenda.")
    parser.add_argument("--link", required=True, help="Link de afiliado Shopee (ou URL de destino).")
    parser.add_argument(
        "--category",
        default="tech",
        choices=["tech", "hardware", "decor"],
        help="Tema do achado (padrão: tech).",
    )
    parser.add_argument("--price", default="", help="Preço exibido na capa/vitrine (ex.: R$ 89,90).")
    parser.add_argument(
        "--publish-at",
        default="",
        help="Data/hora ISO para liberar na vitrine (ex.: 2026-12-08T13:00:00-03:00).",
    )
    parser.add_argument(
        "--max-duration",
        type=float,
        default=12.0,
        help="Duração máxima em segundos (0 mantém o vídeo inteiro; padrão: 12).",
    )
    parser.add_argument(
        "--keyword",
        default="CORVO",
        help="Palavra-chave do CTA nos comentários (padrão: CORVO).",
    )
    parser.add_argument(
        "--cover",
        type=Path,
        default=None,
        help="Imagem pronta opcional (ex.: gerada no Google Flow) para usar como capa 1:1.",
    )
    parser.add_argument(
        "--no-enhance",
        action="store_true",
        help="Desativa melhoria automática de nitidez, cor e anti-ruído no vídeo.",
    )
    parser.add_argument(
        "--no-vitrine",
        action="store_true",
        help="Gera apenas os arquivos em output/ sem atualizar docs/links.json.",
    )
    args = parser.parse_args()

    if not args.video.exists():
        print(f"Erro: vídeo não encontrado em {args.video}", file=sys.stderr)
        return 1

    bundle = generate_post_bundle(
        input_video=args.video,
        episode=args.ep,
        title=args.title,
        hook=args.hook,
        link=args.link,
        category=args.category,
        price=args.price,
        publish_at=args.publish_at,
        keyword=args.keyword,
        max_duration=args.max_duration,
        enhance_video=not args.no_enhance,
        cover_image=args.cover,
        update_docs=not args.no_vitrine,
    )

    print(f"Episódio {bundle.episode_code} pronto em: {bundle.output_dir}")
    print(f"- Vídeo 9:16: {bundle.video_path}")
    print(f"- Capa 1:1:   {bundle.cover_path}")
    print(f"- Legenda:    {bundle.caption_path}")
    if bundle.docs_cover_path:
        print(f"- Vitrine atualizada (capa: {bundle.docs_cover_path})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
