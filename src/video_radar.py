"""Radar de Vídeos para o Estúdio Promos do Corvo (AliExpress hoje + Shopee pronto)."""

from __future__ import annotations

import concurrent.futures
import hashlib
import hmac
import json
import math
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from src.reel_generator import BASE_DIR, OUTPUT_DIR

ALIEXPRESS_SYNC_URL = "https://api-sg.aliexpress.com/sync"
SHOPEE_GRAPHQL_URL = "https://open-api.affiliate.shopee.com.br/graphql"
RADAR_CACHE_DIR = OUTPUT_DIR / "_radar_cache"

NICHE_KEYWORDS: dict[str, list[str]] = {
    "tech": [
        "teclado mecanico",
        "mouse gamer sem fio",
        "fone bluetooth",
        "mini projetor portatil",
        "barra led monitor",
        "carregador inducao",
        "hub usb c",
        "smartwatch",
        "microfone usb",
        "caixa de som bluetooth",
    ],
    "casa": [
        "luminaria sensor",
        "luminaria mesa led",
        "umidificador chama",
        "mini processador usb",
        "organizador mesa escritorio",
        "relogio digital mesa",
        "projetor galaxia",
        "dispensador sabonete automatico",
        "vela led",
    ],
    "natal": [
        "cortina led natal",
        "projetor natal led",
        "luminaria decorativa led",
        "caixa de som portatil",
        "fone tws bluetooth",
    ],
}

NICHE_LABELS: dict[str, str] = {
    "all": "Mix Estratégico (Tech > Casa)",
    "tech": "Tech & Gadgets",
    "casa": "Casa & Décor",
    "natal": "Presentes & Fim de Ano",
}

NEGATIVE_KEYWORDS = (
    "capa ",
    "capinha",
    "pelicula",
    "película",
    "adesivo",
    "cabo avulso",
    "substituição",
    "peça de reposição",
    "refil",
)


class VideoRadarError(RuntimeError):
    """Erro ao consultar APIs de afiliados para o Radar de Vídeos."""


def _parse_env_file(path: Path) -> dict[str, str]:
    """Lê pares KEY=VALUE simples de um arquivo .env local."""
    values: dict[str, str] = {}
    if not path.exists() or not path.is_file():
        return values
    try:
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key:
                values[key] = val
    except OSError:
        return values
    return values


def load_affiliate_credentials(
    extra_env_paths: list[Path] | None = None,
) -> dict[str, str]:
    """Carrega credenciais de afiliados do ambiente e de arquivos .env locais autorizados."""
    keys = (
        "ALIEXPRESS_APP_KEY",
        "ALIEXPRESS_APP_SECRET",
        "ALIEXPRESS_TRACKING_ID",
        "SHOPEE_APP_ID",
        "SHOPEE_SECRET",
    )
    resolved: dict[str, str] = {k: os.environ.get(k, "").strip() for k in keys}

    candidate_files: list[Path] = [BASE_DIR / ".env"]
    sibling_bot_env = BASE_DIR.parent / "SHOPEE CANAL" / ".env"
    candidate_files.append(sibling_bot_env)
    if extra_env_paths:
        candidate_files = [*extra_env_paths, *candidate_files]

    for env_path in candidate_files:
        parsed = _parse_env_file(env_path)
        for key in keys:
            if not resolved[key] and parsed.get(key):
                resolved[key] = parsed[key]

    return resolved


def get_radar_sources_status(
    credentials: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Retorna status das integrações disponíveis no Radar de Vídeos."""
    creds = credentials if credentials is not None else load_affiliate_credentials()
    ali_ready = bool(
        creds.get("ALIEXPRESS_APP_KEY")
        and creds.get("ALIEXPRESS_APP_SECRET")
        and creds.get("ALIEXPRESS_TRACKING_ID")
    )
    shopee_ready = bool(creds.get("SHOPEE_APP_ID") and creds.get("SHOPEE_SECRET"))
    return {
        "sources": {
            "aliexpress": {
                "ready": ali_ready,
                "label": "AliExpress",
                "note": "API ativa com vídeos .mp4 oficiais" if ali_ready else "Configure ALIEXPRESS_* no .env",
            },
            "shopee": {
                "ready": shopee_ready,
                "label": "Shopee",
                "note": "API ativa (ofertas de alta comissão)" if shopee_ready else "Aguardando SHOPEE_APP_ID e SHOPEE_SECRET",
            },
        },
        "niches": [{"id": k, "label": v} for k, v in NICHE_LABELS.items()],
    }


def _parse_float(raw: Any, default: float = 0.0) -> float:
    if raw is None:
        return default
    text = str(raw).strip().replace("%", "").replace(",", ".")
    match = re.search(r"-?\d+(?:\.\d+)?", text)
    if not match:
        return default
    try:
        return float(match.group(0))
    except ValueError:
        return default


def _parse_int(raw: Any, default: int = 0) -> int:
    return int(round(_parse_float(raw, float(default))))


def _format_brl(value: float) -> str:
    if value <= 0:
        return ""
    formatted = f"{value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {formatted}"


def _clean_display_title(raw_title: str) -> str:
    """Limpa títulos excessivamente longos de marketplace para exibição e importação."""
    text = re.sub(r"\s+", " ", str(raw_title or "")).strip()
    if len(text) <= 68:
        return text
    cut = text[:68].rsplit(" ", 1)[0].strip(" ,;-|/")
    return cut or text[:68]


def _infer_studio_category(title: str, niche_hint: str = "") -> str:
    if niche_hint == "casa":
        return "decor"
    if niche_hint in {"tech", "decor", "leitura"}:
        return niche_hint
    low = title.lower()
    if any(w in low for w in ("livro", "leitura", "marca pagina", "marca-página", "kindle")):
        return "leitura"
    if any(
        w in low
        for w in (
            "luminaria",
            "luminária",
            "abajur",
            "umidificador",
            "decor",
            "projetor",
            "relogio",
            "relógio",
            "cozinha",
            "processador",
            "sabonete",
            "vela",
            "natal",
        )
    ):
        return "decor"
    return "tech"


def _compute_radar_score(
    *,
    commission_pct: float,
    estimated_commission_brl: float,
    sales: int,
    rating: float,
    discount_pct: int,
    has_video: bool,
) -> float:
    """Pontua ofertas priorizando comissão real (%, R$), prova social e presença de vídeo."""
    score = commission_pct * 8.0
    score += min(max(estimated_commission_brl, 0.0), 30.0) * 2.5
    score += math.log10(max(sales, 1) + 1) * 12.0
    if rating >= 4.5:
        score += (rating - 4.0) * 10.0
    score += min(max(discount_pct, 0), 70) * 0.25
    if has_video:
        score += 25.0
    return round(score, 2)


class AliExpressRadarClient:
    """Cliente leve via stdlib para consultar ofertas com vídeo no AliExpress."""

    def __init__(
        self,
        app_key: str,
        app_secret: str,
        tracking_id: str,
        endpoint: str = ALIEXPRESS_SYNC_URL,
        timeout: int = 20,
    ) -> None:
        self.app_key = app_key
        self.app_secret = app_secret
        self.tracking_id = tracking_id
        self.endpoint = endpoint
        self.timeout = timeout

    def build_signature(self, params: dict[str, str]) -> str:
        sorted_items = sorted((k, v) for k, v in params.items() if k != "sign")
        base_string = "".join(f"{k}{v}" for k, v in sorted_items)
        digest = hmac.new(
            self.app_secret.encode("utf-8"),
            base_string.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        return digest.upper()

    def _execute(self, method: str, extra_params: dict[str, str]) -> dict[str, Any]:
        params: dict[str, str] = {
            "app_key": self.app_key,
            "method": method,
            "sign_method": "sha256",
            "timestamp": str(int(time.time() * 1000)),
            **extra_params,
        }
        params["sign"] = self.build_signature(params)
        encoded = urllib.parse.urlencode(params).encode("utf-8")
        req = urllib.request.Request(
            self.endpoint,
            data=encoded,
            headers={"Content-Type": "application/x-www-form-urlencoded; charset=utf-8"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            raise VideoRadarError(f"Falha de rede no AliExpress: {exc}") from exc

        if "error_response" in body:
            err = body["error_response"]
            raise VideoRadarError(f"Erro AliExpress ({err.get('code')}): {err.get('msg')}")

        response_key = f"{method.replace('.', '_')}_response"
        inner = body.get(response_key)
        if not isinstance(inner, dict):
            return body
        resp_result = inner.get("resp_result") or {}
        resp_code = resp_result.get("resp_code")
        if resp_code is not None and int(resp_code) != 200:
            raise VideoRadarError(
                f"Erro AliExpress {method} ({resp_code}): {resp_result.get('resp_msg', 'Desconhecido')}"
            )
        return resp_result

    def query_products(
        self,
        keyword: str,
        *,
        page: int = 1,
        page_size: int = 50,
        sort: str = "LAST_VOLUME_DESC",
    ) -> list[dict[str, Any]]:
        resp_result = self._execute(
            "aliexpress.affiliate.product.query",
            {
                "keywords": keyword,
                "tracking_id": self.tracking_id,
                "page_no": str(max(1, page)),
                "page_size": str(max(1, min(50, page_size))),
                "target_currency": "BRL",
                "target_language": "PT",
                "ship_to_country": "BR",
                "sort": sort,
            },
        )
        products = ((resp_result.get("result") or {}).get("products") or {}).get("product") or []
        return products if isinstance(products, list) else []

    def generate_short_link(self, origin_url: str) -> str:
        clean_url = origin_url.split("?", maxsplit=1)[0].strip() or origin_url.strip()
        resp_result = self._execute(
            "aliexpress.affiliate.link.generate",
            {
                "promotion_link_type": "0",
                "source_values": clean_url,
                "tracking_id": self.tracking_id,
            },
        )
        promo_list = ((resp_result.get("result") or {}).get("promotion_links") or {}).get("promotion_link") or []
        if isinstance(promo_list, list) and promo_list:
            link = str(promo_list[0].get("promotion_link") or "").strip()
            if link:
                return link
        return origin_url


def normalize_aliexpress_product(
    raw: dict[str, Any],
    *,
    niche_hint: str = "",
    keyword_matched: str = "",
) -> dict[str, Any] | None:
    """Normaliza um produto retornado pelo AliExpress para o formato do Radar de Vídeos."""
    product_id = str(raw.get("product_id") or "").strip()
    full_title = str(raw.get("product_title") or "").strip()
    if not product_id or not full_title:
        return None

    low_title = full_title.lower()
    if any(bad in low_title for bad in NEGATIVE_KEYWORDS):
        return None

    price_val = _parse_float(raw.get("target_sale_price") or raw.get("sale_price"))
    original_val = _parse_float(raw.get("target_original_price") or raw.get("original_price"))
    if original_val <= 0 or original_val < price_val:
        original_val = price_val

    discount_pct = _parse_int(raw.get("discount"))
    if discount_pct <= 0 and original_val > price_val > 0:
        discount_pct = int(round((1.0 - (price_val / original_val)) * 100))

    # Bug evitado: hot_product_commission_rate pode vir "0.0%" enquanto commission_rate é "7.0%"
    base_comm = _parse_float(raw.get("commission_rate"))
    hot_comm = _parse_float(raw.get("hot_product_commission_rate"))
    commission_pct = max(base_comm, hot_comm)

    eval_pct = _parse_float(raw.get("evaluate_rate"))
    rating = round((eval_pct / 100.0) * 5.0, 1) if eval_pct > 5.0 else round(eval_pct, 1)
    sales = _parse_int(raw.get("lastest_volume"))

    video_url = str(raw.get("product_video_url") or "").strip()
    image_url = str(raw.get("product_main_image_url") or "").strip()
    affiliate_url = str(raw.get("promotion_link") or raw.get("product_detail_url") or "").strip()
    detail_url = str(raw.get("product_detail_url") or affiliate_url).strip()

    if not affiliate_url:
        return None

    estimated_commission_brl = round(price_val * (commission_pct / 100.0), 2) if price_val > 0 else 0.0
    category = _infer_studio_category(full_title, niche_hint)
    short_title = _clean_display_title(full_title)
    score = _compute_radar_score(
        commission_pct=commission_pct,
        estimated_commission_brl=estimated_commission_brl,
        sales=sales,
        rating=rating,
        discount_pct=discount_pct,
        has_video=bool(video_url),
    )

    return {
        "id": f"ali_{product_id}",
        "source": "aliexpress",
        "source_label": "AliExpress",
        "product_id": product_id,
        "title": short_title,
        "full_title": full_title,
        "category": category,
        "price_value": price_val,
        "price_formatted": _format_brl(price_val),
        "original_price_formatted": _format_brl(original_val) if original_val > price_val else "",
        "discount_pct": discount_pct,
        "commission_pct": round(commission_pct, 2),
        "estimated_commission_brl": estimated_commission_brl,
        "estimated_commission_formatted": _format_brl(estimated_commission_brl),
        "sales": sales,
        "rating": rating,
        "video_url": video_url,
        "has_video": bool(video_url),
        "image_url": image_url,
        "affiliate_url": affiliate_url,
        "detail_url": detail_url,
        "shop_name": str(raw.get("shop_name") or "").strip(),
        "keyword_matched": keyword_matched,
        "score": score,
    }


def _build_keywords_for_search(niche: str, keyword: str) -> list[tuple[str, str]]:
    clean_kw = keyword.strip()
    if clean_kw:
        hint = "decor" if niche == "casa" else (niche if niche in {"tech", "decor", "leitura"} else "")
        return [(clean_kw, hint)]

    # Compatibilidade se vier "decor"
    resolved_niche = "casa" if niche == "decor" else niche
    if resolved_niche in NICHE_KEYWORDS:
        hint = "decor" if resolved_niche == "casa" else ("tech" if resolved_niche == "tech" else "")
        return [(kw, hint) for kw in NICHE_KEYWORDS[resolved_niche][:5]]

    # "all": proporção ponderada Tech > Casa & Décor (4 queries Tech + 2 queries Casa)
    combined: list[tuple[str, str]] = []
    for kw in NICHE_KEYWORDS["tech"][:4]:
        combined.append((kw, "tech"))
    for kw in NICHE_KEYWORDS["casa"][:2]:
        combined.append((kw, "decor"))
    return combined


def search_video_radar(
    *,
    source: str = "aliexpress",
    niche: str = "all",
    keyword: str = "",
    only_with_video: bool = True,
    min_commission: float = 5.0,
    min_sales: int = 20,
    min_rating: float = 4.3,
    sort_by: str = "score",
    limit: int = 24,
    existing_urls: set[str] | None = None,
    credentials: dict[str, str] | None = None,
    ali_client: AliExpressRadarClient | None = None,
) -> dict[str, Any]:
    """Executa busca curada de produtos com boa comissão e vídeo oficial."""
    clean_source = source.strip().lower() or "aliexpress"
    creds = credentials if credentials is not None else load_affiliate_credentials()

    if clean_source == "shopee":
        if not (creds.get("SHOPEE_APP_ID") and creds.get("SHOPEE_SECRET")):
            raise VideoRadarError(
                "Chaves da Shopee ainda não configuradas (SHOPEE_APP_ID / SHOPEE_SECRET). "
                "Assim que o suporte liberar, cole no .env que a Shopee ativa aqui automaticamente."
            )
        raise VideoRadarError("Integração Shopee no Radar pronta para ativação após validação das chaves.")

    if ali_client is None:
        app_key = creds.get("ALIEXPRESS_APP_KEY", "")
        app_secret = creds.get("ALIEXPRESS_APP_SECRET", "")
        tracking_id = creds.get("ALIEXPRESS_TRACKING_ID", "")
        if not (app_key and app_secret and tracking_id):
            raise VideoRadarError(
                "Credenciais do AliExpress não encontradas (ALIEXPRESS_APP_KEY / SECRET / TRACKING_ID)."
            )
        ali_client = AliExpressRadarClient(app_key, app_secret, tracking_id)

    queries = _build_keywords_for_search(niche, keyword)
    raw_pairs: list[tuple[dict[str, Any], str, str]] = []
    errors: list[str] = []

    def _run_one(kw: str, n_hint: str) -> tuple[str, str, list[dict[str, Any]]]:
        api_sort = "LAST_VOLUME_DESC"
        if sort_by == "price_asc":
            api_sort = "SALE_PRICE_ASC"
        items = ali_client.query_products(kw, page=1, page_size=50, sort=api_sort)
        return kw, n_hint, items

    with concurrent.futures.ThreadPoolExecutor(max_workers=min(4, max(1, len(queries)))) as pool:
        futures = [pool.submit(_run_one, kw, n_hint) for kw, n_hint in queries]
        for fut in concurrent.futures.as_completed(futures):
            try:
                kw, n_hint, batch = fut.result()
                for item in batch:
                    raw_pairs.append((item, n_hint, kw))
            except Exception as exc:
                errors.append(str(exc))

    if not raw_pairs and errors:
        raise VideoRadarError(errors[0])

    known_urls = existing_urls or set()
    deduped: dict[str, dict[str, Any]] = {}
    scanned_total = 0

    for raw_item, n_hint, kw in raw_pairs:
        scanned_total += 1
        norm = normalize_aliexpress_product(raw_item, niche_hint=n_hint, keyword_matched=kw)
        if norm is None:
            continue
        if only_with_video and not norm["has_video"]:
            continue
        if norm["commission_pct"] < min_commission:
            continue
        if norm["sales"] < min_sales:
            continue
        if norm["rating"] > 0 and norm["rating"] < min_rating:
            continue

        norm["already_in_vitrine"] = (
            norm["affiliate_url"] in known_urls or norm["detail_url"] in known_urls
        )

        prev = deduped.get(norm["product_id"])
        if prev is None or norm["score"] > prev["score"]:
            deduped[norm["product_id"]] = norm

    results = list(deduped.values())

    if sort_by == "commission":
        results.sort(key=lambda x: (x["commission_pct"], x["estimated_commission_brl"], x["sales"]), reverse=True)
    elif sort_by == "sales":
        results.sort(key=lambda x: (x["sales"], x["commission_pct"]), reverse=True)
    elif sort_by == "price_asc":
        results.sort(key=lambda x: (x["price_value"] or 999999.0, -x["commission_pct"]))
    else:
        results.sort(key=lambda x: (x["score"], x["commission_pct"], x["sales"]), reverse=True)

    trimmed = results[: max(1, min(60, int(limit)))]
    return {
        "ok": True,
        "source": clean_source,
        "scanned": scanned_total,
        "matched": len(results),
        "items": trimmed,
        "warnings": errors,
    }


def download_radar_video(
    video_url: str,
    product_id: str,
    *,
    cache_dir: Path = RADAR_CACHE_DIR,
    timeout: int = 35,
) -> Path:
    """Baixa o .mp4 oficial do produto para cache local dentro de output/_radar_cache/."""
    clean_url = video_url.strip()
    parsed = urllib.parse.urlparse(clean_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise VideoRadarError("URL de vídeo inválida.")

    safe_id = re.sub(r"[^a-zA-Z0-9_-]", "", product_id or "video")[:48] or "video"
    cache_dir.mkdir(parents=True, exist_ok=True)
    dest = cache_dir / f"{safe_id}.mp4"

    # Reaproveita cache se já baixou há pouco tempo e tem tamanho válido
    if dest.exists() and dest.stat().st_size > 10_000:
        return dest

    req = urllib.request.Request(
        clean_url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "video/mp4,video/*,*/*",
        },
    )
    tmp_path = dest.with_suffix(".part")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read()
        if len(data) < 5_000:
            raise VideoRadarError("Arquivo de vídeo baixado está vazio ou corrompido.")
        tmp_path.write_bytes(data)
        tmp_path.replace(dest)
        return dest
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        tmp_path.unlink(missing_ok=True)
        raise VideoRadarError(f"Falha ao baixar vídeo do produto: {exc}") from exc
