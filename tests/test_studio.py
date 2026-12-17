"""Testes unitários do gerador de Reels 9:16, capas, legendas e vitrine Link na Bio."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

import requests

from src.reel_generator import (
    BRAND_DIR,
    build_caption,
    compute_cta_window,
    format_episode_code,
    generate_post_bundle,
    probe_video,
    upsert_vitrine_entry,
)
from src.studio_server import (
    StudioRequestHandler,
    delete_vitrine_entry,
    load_vitrine_state,
    parse_multipart_form,
    update_vitrine_entry,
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
        self.assertIn("#achadinhosbrasil", caption)
        self.assertIn("#shopeebrasil", caption)
        self.assertIn("#decoracaobrasil", caption)

        hw_caption = build_caption(
            episode_code="#12",
            title="SSD NVMe 1TB",
            hook="Upgrade rápido para PC e notebook.",
            category="hardware",
            price="R$ 380 a R$ 420",
        )
        self.assertIn("#pcgamerbrasil", hw_caption)
        self.assertIn("#hardwarebrasil", hw_caption)
        self.assertIn("Faixa de preço: R$ 380 a R$ 420.", hw_caption)

        # Não duplica preço se o hook já trouxer R$
        no_dup_caption = build_caption(
            episode_code="#13",
            title="Mouse Sem Fio",
            hook="Mouse leve na faixa de R$ 170 a R$ 200.",
            category="setup",
            price="R$ 170 a R$ 200",
        )
        self.assertEqual(no_dup_caption.count("R$ 170 a R$ 200"), 1)

    def test_compute_cta_window_matches_proportional_timing(self) -> None:
        self.assertEqual(compute_cta_window(2.5), (0.3, 2.2))
        self.assertEqual(compute_cta_window(4.0), (0.5, 3.5))
        self.assertEqual(compute_cta_window(6.5), (0.5, 6.0))
        self.assertEqual(compute_cta_window(12.0), (0.5, 6.0))
        self.assertEqual(compute_cta_window(20.0), (0.5, 6.0))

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
                category="hardware",
                url="https://shopee.com.br/5",
                cover_rel_path="covers/ep-05.jpg",
                price="R$ 79,90",
            )
            saved = json.loads(links_file.read_text(encoding="utf-8"))
            self.assertEqual([item["ep"] for item in saved["items"]], [5, 2])
            self.assertEqual(saved["items"][0]["category"], "Hardware")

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
            reel_cover = bundle.output_dir / f"{bundle.output_dir.name}_capa_9x16.jpg"
            self.assertTrue(reel_cover.exists())
            from PIL import Image
            with Image.open(reel_cover) as img:
                self.assertEqual(img.size, (1080, 1920))
            self.assertTrue(bundle.caption_path.exists())
            self.assertIsNotNone(bundle.docs_cover_path)
            assert bundle.docs_cover_path is not None
            self.assertTrue(bundle.docs_cover_path.exists())

            rendered_meta = probe_video(bundle.video_path)
            self.assertEqual((rendered_meta.width, rendered_meta.height), (1080, 1920))
            self.assertTrue((docs_dir / "links.json").exists())


class TestStudioServer(unittest.TestCase):
    def test_parse_multipart_form_extracts_fields_and_binary_file(self) -> None:
        boundary = "----CorvoBoundary123"
        body = (
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="title"\r\n\r\n'
            "Luminária LED\r\n"
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="video"; filename="clip.mp4"\r\n'
            "Content-Type: video/mp4\r\n\r\n"
            "FAKEVIDEO\r\n"
            f"--{boundary}--\r\n"
        ).encode("utf-8")
        fields, files = parse_multipart_form(
            f"multipart/form-data; boundary={boundary}",
            body,
        )
        self.assertEqual(fields["title"], "Luminária LED")
        self.assertEqual(files["video"][0], "clip.mp4")
        self.assertEqual(files["video"][1], b"FAKEVIDEO")

    def test_load_and_delete_vitrine_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            docs = Path(tmpdir)
            upsert_vitrine_entry(
                docs / "links.json",
                ep=4,
                episode_code="#04",
                title="Barra LED",
                category="decor",
                url="https://s.shopee.com.br/4",
                cover_rel_path="covers/ep-04.jpg",
            )
            state = load_vitrine_state(docs)
            self.assertEqual(state["next_ep"], 5)
            self.assertEqual(len(state["items"]), 1)

            updated = update_vitrine_entry(
                4,
                title="Barra LED Sensor 🕯️",
                category="Décor & Cozy",
                url="https://s.shopee.com.br/4-novo",
                price="R$ 39,90",
                publish_at="2026-12-09T10:00",
                docs_dir=docs,
            )
            self.assertIsNotNone(updated)
            assert updated is not None
            self.assertEqual(updated["title"], "Barra LED Sensor 🕯️")
            self.assertEqual(updated["publish_at"], "2026-12-09T10:00:00-03:00")
            self.assertEqual(updated["cover"], "covers/ep-04.jpg")

            self.assertTrue(delete_vitrine_entry(4, docs_dir=docs))
            state_after = load_vitrine_state(docs)
            self.assertEqual(state_after["next_ep"], 1)
            self.assertEqual(len(state_after["items"]), 0)

    def test_studio_http_endpoints_respond(self) -> None:
        server = ThreadingHTTPServer(("127.0.0.1", 0), StudioRequestHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            home = requests.get(f"http://127.0.0.1:{port}/", timeout=5)
            self.assertEqual(home.status_code, 200)
            self.assertIn("Estúdio Promos do Corvo", home.text)

            state = requests.get(f"http://127.0.0.1:{port}/api/state", timeout=5)
            self.assertEqual(state.status_code, 200)
            data = state.json()
            self.assertGreaterEqual(data["next_ep"], 5)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
