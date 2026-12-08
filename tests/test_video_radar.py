"""Testes unitários do Radar de Vídeos e da integração com o Estúdio Corvo."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from src.video_radar import (
    AliExpressRadarClient,
    VideoRadarError,
    get_radar_sources_status,
    load_affiliate_credentials,
    normalize_aliexpress_product,
    search_video_radar,
)


class FakeAliClient:
    def __init__(self, payload_by_kw: dict[str, list[dict]]) -> None:
        self.payload_by_kw = payload_by_kw

    def query_products(self, keyword: str, *, page: int = 1, page_size: int = 50, sort: str = "LAST_VOLUME_DESC"):
        return self.payload_by_kw.get(keyword, [])


class VideoRadarTests(unittest.TestCase):
    def test_signature_is_uppercase_hmac_sha256(self) -> None:
        client = AliExpressRadarClient("563600", "secret123", "CORVO_P")
        sig = client.build_signature({"b": "2", "a": "1", "sign": "ignored"})
        self.assertEqual(len(sig), 64)
        self.assertEqual(sig, sig.upper())

    def test_normalize_picks_max_commission_and_keeps_video(self) -> None:
        raw = {
            "product_id": "100500999",
            "product_title": "Luminária Magnética LED com Sensor de Movimento USB",
            "target_sale_price": "49.90",
            "target_original_price": "89.90",
            "discount": "44%",
            "commission_rate": "7.0%",
            "hot_product_commission_rate": "0.0%",
            "evaluate_rate": "96.0%",
            "lastest_volume": 3500,
            "product_video_url": "https://video.aliexpress-media.com/play/u/demo.mp4",
            "product_main_image_url": "https://ae01.alicdn.com/kf/demo.jpg",
            "promotion_link": "https://s.click.aliexpress.com/e/_demo",
            "product_detail_url": "https://www.aliexpress.com/item/100500999.html",
        }
        item = normalize_aliexpress_product(raw, niche_hint="decor", keyword_matched="luminaria sensor")
        self.assertIsNotNone(item)
        assert item is not None
        self.assertEqual(item["commission_pct"], 7.0)
        self.assertAlmostEqual(item["estimated_commission_brl"], 3.49, places=2)
        self.assertEqual(item["rating"], 4.8)
        self.assertTrue(item["has_video"])
        self.assertEqual(item["category"], "decor")
        self.assertEqual(item["price_formatted"], "R$ 49,90")

    def test_normalize_rejects_negative_keyword(self) -> None:
        raw = {
            "product_id": "100500111",
            "product_title": "Capinha protetora transparente de silicone",
            "target_sale_price": "19.90",
            "commission_rate": "9.0%",
            "lastest_volume": 500,
            "promotion_link": "https://s.click.aliexpress.com/e/_bad",
        }
        self.assertIsNone(normalize_aliexpress_product(raw))

    def test_search_filters_by_video_commission_and_marks_duplicates(self) -> None:
        fake = FakeAliClient(
            {
                "luminaria sensor": [
                    {
                        "product_id": "1",
                        "product_title": "Luminária Sensor Sem Fio Recarregável",
                        "target_sale_price": "59.90",
                        "target_original_price": "99.90",
                        "commission_rate": "8.0%",
                        "hot_product_commission_rate": "0.0%",
                        "evaluate_rate": "95.0%",
                        "lastest_volume": 800,
                        "product_video_url": "https://video.aliexpress-media.com/1.mp4",
                        "promotion_link": "https://s.click.aliexpress.com/e/_1",
                    },
                    {
                        "product_id": "2",
                        "product_title": "Luminária Sem Vídeo na API",
                        "target_sale_price": "39.90",
                        "commission_rate": "9.0%",
                        "evaluate_rate": "95.0%",
                        "lastest_volume": 900,
                        "product_video_url": "",
                        "promotion_link": "https://s.click.aliexpress.com/e/_2",
                    },
                    {
                        "product_id": "3",
                        "product_title": "Luminária Comissão Baixa",
                        "target_sale_price": "49.90",
                        "commission_rate": "2.0%",
                        "evaluate_rate": "95.0%",
                        "lastest_volume": 900,
                        "product_video_url": "https://video.aliexpress-media.com/3.mp4",
                        "promotion_link": "https://s.click.aliexpress.com/e/_3",
                    },
                ]
            }
        )
        res = search_video_radar(
            source="aliexpress",
            niche="decor",
            keyword="luminaria sensor",
            only_with_video=True,
            min_commission=5.0,
            min_sales=20,
            existing_urls={"https://s.click.aliexpress.com/e/_1"},
            ali_client=fake,  # type: ignore[arg-type]
        )
        self.assertTrue(res["ok"])
        self.assertEqual(len(res["items"]), 1)
        self.assertEqual(res["items"][0]["product_id"], "1")
        self.assertTrue(res["items"][0]["already_in_vitrine"])

    def test_shopee_without_keys_raises_clear_error(self) -> None:
        with self.assertRaises(VideoRadarError) as ctx:
            search_video_radar(
                source="shopee",
                credentials={"SHOPEE_APP_ID": "", "SHOPEE_SECRET": ""},
            )
        self.assertIn("SHOPEE_APP_ID", str(ctx.exception))

    def test_load_credentials_and_status_from_env_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / ".env"
            env_file.write_text(
                "ALIEXPRESS_APP_KEY=123\nALIEXPRESS_APP_SECRET=abc\nALIEXPRESS_TRACKING_ID=CORVO\n",
                encoding="utf-8",
            )
            creds = load_affiliate_credentials(extra_env_paths=[env_file])
            status = get_radar_sources_status(creds)
            self.assertTrue(status["sources"]["aliexpress"]["ready"])


if __name__ == "__main__":
    unittest.main()
