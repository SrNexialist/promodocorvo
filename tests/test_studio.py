"""Testes unitários do gerador de Reels 9:16, capas, legendas e vitrine Link na Bio."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from src.reel_generator import (
    BRAND_DIR,
    build_caption,
    format_episode_code,
    generate_post_bundle,
    parse_linktree_html,
    probe_video,
    upsert_vitrine_entry,
)


class TestReelGeneratorAndVitrine(unittest.TestCase):
    def test_episode_formatting_and_caption(self) -> None:
        self.assertEqual(format_episode_code("#5"), (5, "#05"))
        caption = build_caption(
            episode_code="#05",
            title="Luminária Magnética USB",
            hook="Iluminação limpa sem fios para o seu setup.",
            category="decor",
        )
        self.assertIn("Luminária Magnética USB - EP. 05 🐦", caption)
        self.assertIn("Comenta CORVO aqui embaixo", caption)
        self.assertIn("#05 no link da bio", caption)

    def test_vitrine_upsert_keeps_newest_first(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            links_file = Path(tmpdir) / "links.json"
            upsert_vitrine_entry(
                links_file,
                ep=2,
                episode_code="#02",
                title="Item Dois",
                category="tech",
                url="https://shopee.com.br/2",
                cover_rel_path="covers/ep-02.jpg",
            )
            upsert_vitrine_entry(
                links_file,
                ep=5,
                episode_code="#05",
                title="Item Cinco",
                category="leitura",
                url="https://shopee.com.br/5",
                cover_rel_path="covers/ep-05.jpg",
                price="R$ 79,90",
            )
            saved = json.loads(links_file.read_text(encoding="utf-8"))
            self.assertEqual([item["ep"] for item in saved["items"]], [5, 2])
            self.assertEqual(saved["items"][0]["category"], "Leitura")

    def test_generate_post_bundle_renders_vertical_video_and_cover(self) -> None:
        sample_video = BRAND_DIR / "logo_animada.mp4"
        self.assertTrue(sample_video.exists())
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_root = Path(tmpdir)
            out_base = tmp_root / "output"
            docs_dir = tmp_root / "docs"
            bundle = generate_post_bundle(
                input_video=sample_video,
                episode=5,
                title="Luminária de Mesa Gótica",
                hook="Destaque rápido sem fios para o seu setup.",
                link="https://shopee.com.br/exemplo",
                category="decor",
                price="R$ 89,90",
                max_duration=2.5,
                update_docs=True,
                output_base=out_base,
                docs_dir=docs_dir,
            )
            self.assertTrue(bundle.video_path.exists())
            self.assertTrue(bundle.cover_path.exists())
            self.assertTrue(bundle.caption_path.exists())
            self.assertIsNotNone(bundle.docs_cover_path)
            assert bundle.docs_cover_path is not None
            self.assertTrue(bundle.docs_cover_path.exists())

            rendered_meta = probe_video(bundle.video_path)
            self.assertEqual((rendered_meta.width, rendered_meta.height), (1080, 1920))
            self.assertTrue((docs_dir / "links.json").exists())

    def test_parse_linktree_html_extracts_public_links(self) -> None:
        html_doc = (
            '<html><script id="__NEXT_DATA__" type="application/json">'
            '{"props":{"pageProps":{"links":[{"title":"EP. 1 - Suporte","url":"https://s.shopee.com.br/abc","thumbnail":"https://img.test/1.jpg"}]}}}'
            "</script></html>"
        )
        items = parse_linktree_html(html_doc)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "EP. 1 - Suporte")
        self.assertEqual(items[0]["url"], "https://s.shopee.com.br/abc")


if __name__ == "__main__":
    unittest.main()
