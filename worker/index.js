/**
 * Cloudflare Worker — Automação oficial de Comentário -> DM do Promos do Corvo (@promo.corvo)
 * Substitui o ManyChat Pro usando Meta Instagram API (Private Replies) + docs/links.json.
 *
 * Variáveis / Secrets no Cloudflare Workers:
 * - WEBHOOK_VERIFY_TOKEN   (obrigatório) senha escolhida por você para validar o webhook na Meta
 * - INSTAGRAM_ACCESS_TOKEN (obrigatório) token de acesso do Instagram Business/Creator
 * - META_APP_SECRET        (recomendado) App Secret da Meta para validar X-Hub-Signature-256
 * - VITRINE_BASE_URL       (opcional)    padrão: https://srnexialist.github.io/promodocorvo
 * - TRIGGER_KEYWORD        (opcional)    padrão: CORVO
 * - BOT_USERNAME           (opcional)    padrão: promo.corvo
 * - REPLY_PUBLIC_COMMENT   (opcional)    "true" ou "false" (padrão: "true")
 * - GRAPH_API_VERSION      (opcional)    padrão: v22.0
 * - TELEGRAM_URL           (opcional)    padrão: https://t.me/promosdocorvo
 */

const DEFAULTS = {
  VITRINE_BASE_URL: "https://srnexialist.github.io/promodocorvo",
  TRIGGER_KEYWORD: "CORVO",
  BOT_USERNAME: "promo.corvo",
  REPLY_PUBLIC_COMMENT: "true",
  GRAPH_API_VERSION: "v22.0",
  TELEGRAM_URL: "https://t.me/promosdocorvo",
};

function getCfg(env, key) {
  const val = env && env[key];
  return val !== undefined && String(val).trim() !== "" ? String(val).trim() : DEFAULTS[key];
}

function normalizeText(text) {
  return String(text || "")
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .trim();
}

function extractEpisodeNumber(text) {
  const raw = String(text || "");
  const patterns = [
    /\bEP\.?\s*0*(\d{1,4})\b/i,
    /#0*(\d{1,4})\b/,
    /\bepisodio\s*0*(\d{1,4})\b/i,
  ];
  for (const regex of patterns) {
    const match = raw.match(regex);
    if (match && match[1]) {
      const num = parseInt(match[1], 10);
      if (num > 0) return num;
    }
  }
  return null;
}

function matchesTrigger(text, keyword) {
  const normText = normalizeText(text);
  const normKey = normalizeText(keyword);
  if (!normText) return false;
  if (normKey && normText.includes(normKey)) return true;
  // Também dispara se a pessoa comentar diretamente o número do episódio (ex.: #05 ou EP 5)
  return extractEpisodeNumber(text) !== null;
}

function timingSafeEqualHex(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || a.length !== b.length) {
    return false;
  }
  let diff = 0;
  for (let i = 0; i < a.length; i += 1) {
    diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  }
  return diff === 0;
}

async function verifyMetaSignature(rawBodyBytes, signatureHeader, appSecret) {
  if (!appSecret) return true;
  if (!signatureHeader || !signatureHeader.startsWith("sha256=")) return false;

  const expectedHex = signatureHeader.slice("sha256=".length).toLowerCase();
  const key = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(appSecret),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"],
  );
  const sigBuffer = await crypto.subtle.sign("HMAC", key, rawBodyBytes);
  const actualHex = Array.from(new Uint8Array(sigBuffer))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");

  return timingSafeEqualHex(actualHex, expectedHex);
}

async function fetchMediaCaption(mediaId, accessToken, apiVersion) {
  if (!mediaId || !accessToken) return "";
  const url = `https://graph.instagram.com/${apiVersion}/${encodeURIComponent(mediaId)}?fields=caption,permalink`;
  const resp = await fetch(url, {
    headers: { Authorization: `Bearer ${accessToken}` },
  });
  if (!resp.ok) {
    console.warn("Falha ao buscar caption da mídia:", mediaId, resp.status, await resp.text());
    return "";
  }
  const data = await resp.json();
  return String(data.caption || "");
}

async function fetchVitrineItems(vitrineBaseUrl) {
  const cleanBase = vitrineBaseUrl.replace(/\/+$/, "");
  const resp = await fetch(`${cleanBase}/links.json?t=${Date.now()}`, {
    cf: { cacheTtl: 30, cacheEverything: false },
  });
  if (!resp.ok) {
    console.warn("Falha ao ler links.json da vitrine:", resp.status);
    return [];
  }
  const data = await resp.json();
  return Array.isArray(data.items) ? data.items : [];
}

function buildReplyMessage(item, vitrineBaseUrl, telegramUrl) {
  const cleanBase = vitrineBaseUrl.replace(/\/+$/, "");
  if (item && item.url) {
    const code = item.code || `#${String(item.ep).padStart(2, "0")}`;
    const priceLine = item.price ? `\n💰 ${item.price}` : "";
    return (
      `🐦 Achado ${code} — ${item.title}${priceLine}\n\n` +
      `✅ Link direto da oferta:\n${item.url}\n\n` +
      `🖤 Ver na vitrine do Corvo:\n${cleanBase}/?ep=${item.ep}\n\n` +
      `🔥 Ofertas diárias no Telegram:\n${telegramUrl}`
    );
  }
  return (
    `🐦 Pousei o link da vitrine completa do Corvo para você:\n${cleanBase}/\n\n` +
    `🔥 Mais achados no Telegram:\n${telegramUrl}`
  );
}

async function sendInstagramDM(recipient, text, accessToken, apiVersion) {
  const url = `https://graph.instagram.com/${apiVersion}/me/messages`;
  const resp = await fetch(url, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${accessToken}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      recipient,
      message: { text },
    }),
  });
  if (!resp.ok) {
    console.error("Erro ao enviar DM no Instagram:", resp.status, await resp.text());
    return false;
  }
  return true;
}

async function replyPublicComment(commentId, message, accessToken, apiVersion) {
  const url = `https://graph.instagram.com/${apiVersion}/${encodeURIComponent(commentId)}/replies`;
  const resp = await fetch(url, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${accessToken}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ message }),
  });
  if (!resp.ok) {
    console.warn("Erro ao responder comentário público:", resp.status, await resp.text());
  }
}

async function processCommentChange(entryId, changeValue, env) {
  const accessToken = (env.INSTAGRAM_ACCESS_TOKEN || "").trim();
  if (!accessToken) {
    console.error("Secret INSTAGRAM_ACCESS_TOKEN não configurado no Worker.");
    return;
  }

  const commentId = String(changeValue.id || "").trim();
  const commentText = String(changeValue.text || "").trim();
  const mediaId = String((changeValue.media && changeValue.media.id) || "").trim();
  const fromId = String((changeValue.from && changeValue.from.id) || "").trim();
  const fromUsername = normalizeText((changeValue.from && changeValue.from.username) || "");
  const botUsername = normalizeText(getCfg(env, "BOT_USERNAME"));

  if (!commentId || !commentText) return;
  if (fromId && entryId && fromId === String(entryId)) return;
  if (fromUsername && botUsername && fromUsername === botUsername) return;

  const keyword = getCfg(env, "TRIGGER_KEYWORD");
  if (!matchesTrigger(commentText, keyword)) return;

  const apiVersion = getCfg(env, "GRAPH_API_VERSION");
  const vitrineBaseUrl = getCfg(env, "VITRINE_BASE_URL");
  const telegramUrl = getCfg(env, "TELEGRAM_URL");

  let epNumber = extractEpisodeNumber(commentText);
  if (epNumber === null && mediaId) {
    const caption = await fetchMediaCaption(mediaId, accessToken, apiVersion);
    epNumber = extractEpisodeNumber(caption);
  }

  let matchedItem = null;
  if (epNumber !== null) {
    const items = await fetchVitrineItems(vitrineBaseUrl);
    matchedItem = items.find((item) => Number(item.ep) === epNumber) || null;
  }

  const dmText = buildReplyMessage(matchedItem, vitrineBaseUrl, telegramUrl);
  const sent = await sendInstagramDM({ comment_id: commentId }, dmText, accessToken, apiVersion);

  if (sent && getCfg(env, "REPLY_PUBLIC_COMMENT").toLowerCase() === "true") {
    await replyPublicComment(commentId, "Pousei o link na sua DM! 🐦🖤", accessToken, apiVersion);
  }
}

async function processDirectMessage(messagingEvent, env) {
  const accessToken = (env.INSTAGRAM_ACCESS_TOKEN || "").trim();
  if (!accessToken) return;

  const message = messagingEvent.message;
  if (!message || message.is_echo) return;

  const senderId = String((messagingEvent.sender && messagingEvent.sender.id) || "").trim();
  const text = String(message.text || "").trim();
  if (!senderId || !text) return;

  const keyword = getCfg(env, "TRIGGER_KEYWORD");
  if (!matchesTrigger(text, keyword)) return;

  const apiVersion = getCfg(env, "GRAPH_API_VERSION");
  const vitrineBaseUrl = getCfg(env, "VITRINE_BASE_URL");
  const telegramUrl = getCfg(env, "TELEGRAM_URL");

  const epNumber = extractEpisodeNumber(text);
  let matchedItem = null;
  if (epNumber !== null) {
    const items = await fetchVitrineItems(vitrineBaseUrl);
    matchedItem = items.find((item) => Number(item.ep) === epNumber) || null;
  }

  const dmText = buildReplyMessage(matchedItem, vitrineBaseUrl, telegramUrl);
  await sendInstagramDM({ id: senderId }, dmText, accessToken, apiVersion);
}

async function handleWebhookPayload(payload, env) {
  if (!payload || payload.object !== "instagram" || !Array.isArray(payload.entry)) {
    return;
  }

  const tasks = [];
  for (const entry of payload.entry) {
    if (Array.isArray(entry.changes)) {
      for (const change of entry.changes) {
        if (change && change.field === "comments" && change.value) {
          tasks.push(processCommentChange(entry.id, change.value, env));
        }
      }
    }
    if (Array.isArray(entry.messaging)) {
      for (const event of entry.messaging) {
        if (event && event.message) {
          tasks.push(processDirectMessage(event, env));
        }
      }
    }
  }
  await Promise.allSettled(tasks);
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);

    // Healthcheck simples no navegador
    if (request.method === "GET" && (url.pathname === "/" || url.pathname === "/health")) {
      return new Response(
        JSON.stringify({ status: "ok", service: "promos-do-corvo-instagram-webhook" }),
        { status: 200, headers: { "Content-Type": "application/json; charset=utf-8" } },
      );
    }

    // Handshake de verificação do Webhook da Meta
    if (request.method === "GET" && url.pathname === "/webhook") {
      const mode = url.searchParams.get("hub.mode");
      const token = url.searchParams.get("hub.verify_token");
      const challenge = url.searchParams.get("hub.challenge") || "";
      const expectedToken = (env.WEBHOOK_VERIFY_TOKEN || "").trim();

      if (mode === "subscribe" && expectedToken && token === expectedToken) {
        return new Response(challenge, { status: 200, headers: { "Content-Type": "text/plain" } });
      }
      return new Response("Forbidden", { status: 403 });
    }

    // Recebimento de eventos da Meta (comentários e DMs)
    if (request.method === "POST" && url.pathname === "/webhook") {
      const rawBytes = new Uint8Array(await request.arrayBuffer());
      const sigHeader = request.headers.get("X-Hub-Signature-256") || "";
      const appSecret = (env.META_APP_SECRET || "").trim();

      const validSig = await verifyMetaSignature(rawBytes, sigHeader, appSecret);
      if (!validSig) {
        return new Response("Invalid signature", { status: 403 });
      }

      let payload;
      try {
        payload = JSON.parse(new TextDecoder().decode(rawBytes));
      } catch {
        return new Response("Invalid JSON", { status: 400 });
      }

      ctx.waitUntil(handleWebhookPayload(payload, env));
      return new Response("EVENT_RECEIVED", { status: 200 });
    }

    return new Response("Not Found", { status: 404 });
  },
};
