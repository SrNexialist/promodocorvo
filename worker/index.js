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
  REQUIRE_FOLLOW: "true",
  GRAPH_API_VERSION: "v22.0",
  TELEGRAM_URL: "https://t.me/promosdocorvo",
  IG_USER_ID: "17841468531352436",
};

function getApiBase(accessToken, apiVersion) {
  const host = String(accessToken || "").startsWith("EAA")
    ? "https://graph.facebook.com"
    : "https://graph.instagram.com";
  return `${host}/${apiVersion}`;
}

function getMessageTargetId(accessToken, igUserId) {
  if (String(accessToken || "").startsWith("EAA")) {
    return igUserId || DEFAULTS.IG_USER_ID;
  }
  return "me";
}

// Variações sorteadas automaticamente nas respostas públicas aos comentários ({user} = @ da pessoa)
const PUBLIC_COMMENT_REPLIES = [
  "Olá, {user}! Pousei na sua DM! — ass: Corvo",
  "Pousei direto na sua DM com o acesso, {user}. — ass: Corvo",
  "Pousei na sua DM antes que o estoque acabe, {user}! — ass: Corvo",
];

function formatPublicReply(rawUsername) {
  const template = pickRandom(PUBLIC_COMMENT_REPLIES);
  const cleanUser = String(rawUsername || "").trim().replace(/^@+/, "");
  const mention = cleanUser ? `@${cleanUser}` : "por aqui";
  return template.replace(/\{user\}/g, mention);
}

// Variações opcionais para o texto da 1ª DM de boas-vindas (antes do botão)
const WELCOME_TITLES = [
  "Olá! O corvo pousou por aqui. 🧐🐦",
];

const WELCOME_SUBTITLE =
  "Mas antes, já está me seguindo? Se sim, clica aqui embaixo que eu te mando o link!";

const WELCOME_BUTTON_LABEL = "Segui! pode mandar!";

const NOT_FOLLOWING_TITLE = "Opa, ainda não te vi no ninho! 👀🐦";
const NOT_FOLLOWING_SUBTITLE =
  "Segue o @promo.corvo rapidinho e depois toca em verificar que o link sai na hora!";

const DELIVERY_TITLE = "Aqui está o link! Até o próximo voo! 🐦🖤";

function pickRandom(list) {
  return list[Math.floor(Math.random() * list.length)];
}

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
  const apiBase = getApiBase(accessToken, apiVersion);
  const url = `${apiBase}/${encodeURIComponent(mediaId)}?fields=caption,permalink`;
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

function buildWelcomeMessage(epNumber, vitrineBaseUrl) {
  const cleanBase = vitrineBaseUrl.replace(/\/+$/, "");
  const payload = epNumber !== null ? `SEND_EP:${epNumber}` : "SEND_EP:0";
  return {
    attachment: {
      type: "template",
      payload: {
        template_type: "generic",
        elements: [
          {
            title: pickRandom(WELCOME_TITLES),
            subtitle: WELCOME_SUBTITLE,
            image_url: `${cleanBase}/assets/logo.png`,
            buttons: [
              {
                type: "postback",
                title: WELCOME_BUTTON_LABEL,
                payload,
              },
            ],
          },
        ],
      },
    },
  };
}

function buildDeliveryMessage(item, vitrineBaseUrl, telegramUrl) {
  const cleanBase = vitrineBaseUrl.replace(/\/+$/, "");
  if (item && item.url) {
    const epNum = Number(item.ep);
    const subtitleParts = [item.title];
    if (item.price) subtitleParts.push(item.price);
    const element = {
      title: DELIVERY_TITLE,
      subtitle: subtitleParts.join(" • ").slice(0, 80),
      buttons: [
        {
          type: "web_url",
          title: `Produto | EP.${epNum}`,
          url: item.url,
        },
        {
          type: "web_url",
          title: "Ver vitrine do Corvo",
          url: `${cleanBase}/?ep=${epNum}`,
        },
        {
          type: "web_url",
          title: "Ofertas no Telegram",
          url: telegramUrl,
        },
      ],
    };
    if (item.cover) {
      element.image_url = `${cleanBase}/${String(item.cover).replace(/^\/+/, "")}`;
    }
    return {
      attachment: {
        type: "template",
        payload: {
          template_type: "generic",
          elements: [element],
        },
      },
    };
  }

  return {
    attachment: {
      type: "template",
      payload: {
        template_type: "generic",
        elements: [
          {
            title: DELIVERY_TITLE,
            subtitle: "Acesse todos os achados garimpados na vitrine do Corvo.",
            image_url: `${cleanBase}/assets/logo.png`,
            buttons: [
              {
                type: "web_url",
                title: "Abrir Vitrine do Corvo",
                url: `${cleanBase}/`,
              },
              {
                type: "web_url",
                title: "Ofertas no Telegram",
                url: telegramUrl,
              },
            ],
          },
        ],
      },
    },
  };
}

function buildFallbackText(item, vitrineBaseUrl, telegramUrl) {
  const cleanBase = vitrineBaseUrl.replace(/\/+$/, "");
  if (item && item.url) {
    const code = item.code || `#${String(item.ep).padStart(2, "0")}`;
    return (
      `${DELIVERY_TITLE}\n\n` +
      `Produto | EP.${item.ep} (${code}):\n${item.url}\n\n` +
      `Vitrine: ${cleanBase}/?ep=${item.ep}\n` +
      `Telegram: ${telegramUrl}`
    );
  }
  return `${DELIVERY_TITLE}\n\nVitrine do Corvo: ${cleanBase}/\nTelegram: ${telegramUrl}`;
}

async function sendInstagramMessage(
  recipient,
  messageBody,
  accessToken,
  apiVersion,
  igUserId,
  fallbackText = "",
) {
  const apiBase = getApiBase(accessToken, apiVersion);
  const targetId = getMessageTargetId(accessToken, igUserId);
  const url = `${apiBase}/${encodeURIComponent(targetId)}/messages`;
  const resp = await fetch(url, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${accessToken}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      recipient,
      message: messageBody,
    }),
  });
  if (resp.ok) return true;

  console.warn("Falha ao enviar template no Instagram:", resp.status, await resp.text());
  if (!fallbackText) return false;

  const fallbackResp = await fetch(url, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${accessToken}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      recipient,
      message: { text: fallbackText },
    }),
  });
  if (!fallbackResp.ok) {
    console.error("Erro no fallback de texto no Instagram:", fallbackResp.status, await fallbackResp.text());
    return false;
  }
  return true;
}

async function replyPublicComment(commentId, message, accessToken, apiVersion) {
  const apiBase = getApiBase(accessToken, apiVersion);
  const url = `${apiBase}/${encodeURIComponent(commentId)}/replies`;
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
  const rawFromUsername = String((changeValue.from && changeValue.from.username) || "").trim();
  const fromUsername = normalizeText(rawFromUsername);
  const botUsername = normalizeText(getCfg(env, "BOT_USERNAME"));
  const igUserId = String(entryId || getCfg(env, "IG_USER_ID")).trim();

  console.log("Comentário recebido:", { commentId, fromUsername: rawFromUsername, mediaId, commentText });

  if (!commentId || !commentText) return;
  if (fromId && entryId && fromId === String(entryId)) return;
  if (fromUsername && botUsername && fromUsername === botUsername) return;

  const keyword = getCfg(env, "TRIGGER_KEYWORD");
  if (!matchesTrigger(commentText, keyword)) {
    console.log("Comentário ignorado (não bateu com trigger):", keyword);
    return;
  }

  const apiVersion = getCfg(env, "GRAPH_API_VERSION");
  const vitrineBaseUrl = getCfg(env, "VITRINE_BASE_URL");
  const telegramUrl = getCfg(env, "TELEGRAM_URL");

  let epNumber = extractEpisodeNumber(commentText);
  if (epNumber === null && mediaId) {
    const caption = await fetchMediaCaption(mediaId, accessToken, apiVersion);
    epNumber = extractEpisodeNumber(caption);
  }

  // Etapa 1: envia DM de boas-vindas com o botão "Segui! pode mandar!" carregando o EP
  let fallbackItem = null;
  if (epNumber !== null) {
    const items = await fetchVitrineItems(vitrineBaseUrl);
    fallbackItem = items.find((item) => Number(item.ep) === epNumber) || null;
  }

  const welcomeMsg = buildWelcomeMessage(epNumber, vitrineBaseUrl);
  const fallbackText = buildFallbackText(fallbackItem, vitrineBaseUrl, telegramUrl);
  const sent = await sendInstagramMessage(
    { comment_id: commentId },
    welcomeMsg,
    accessToken,
    apiVersion,
    igUserId,
    fallbackText,
  );

  if (sent && getCfg(env, "REPLY_PUBLIC_COMMENT").toLowerCase() === "true") {
    await replyPublicComment(commentId, formatPublicReply(rawFromUsername), accessToken, apiVersion);
  }
}

async function checkUserFollowsBusiness(senderId, accessToken, apiVersion) {
  /**
   * Consulta em tempo real se o usuário segue a conta (is_user_follow_business).
   * Retorna: true (segue), false (não segue), ou null (erro/sem permissão -> fail-open para não perder venda).
   */
  if (!senderId || !accessToken) return null;
  const apiBase = getApiBase(accessToken, apiVersion);
  const url = `${apiBase}/${encodeURIComponent(senderId)}?fields=is_user_follow_business`;
  try {
    const resp = await fetch(url, {
      headers: { Authorization: `Bearer ${accessToken}` },
    });
    if (!resp.ok) {
      console.warn("Não foi possível checar is_user_follow_business:", resp.status, await resp.text());
      return null;
    }
    const data = await resp.json();
    if (typeof data.is_user_follow_business === "boolean") {
      return data.is_user_follow_business;
    }
    return null;
  } catch (err) {
    console.warn("Erro de rede ao checar seguidor:", err);
    return null;
  }
}

function buildNotFollowingMessage(epNumber, vitrineBaseUrl, botUsername) {
  const cleanBase = vitrineBaseUrl.replace(/\/+$/, "");
  const cleanUser = String(botUsername || "promo.corvo").replace(/^@/, "");
  const payload = epNumber !== null && epNumber > 0 ? `SEND_EP:${epNumber}` : "SEND_EP:0";
  return {
    attachment: {
      type: "template",
      payload: {
        template_type: "generic",
        elements: [
          {
            title: NOT_FOLLOWING_TITLE,
            subtitle: NOT_FOLLOWING_SUBTITLE,
            image_url: `${cleanBase}/assets/logo.png`,
            buttons: [
              {
                type: "web_url",
                title: `Seguir @${cleanUser}`,
                url: `https://www.instagram.com/${cleanUser}/`,
              },
              {
                type: "postback",
                title: "Já segui! Verificar",
                payload,
              },
            ],
          },
        ],
      },
    },
  };
}

async function deliverEpisodeBySender(senderId, epNumber, igUserId, env, verifyFollow = false) {
  const accessToken = (env.INSTAGRAM_ACCESS_TOKEN || "").trim();
  if (!accessToken || !senderId) return;

  const apiVersion = getCfg(env, "GRAPH_API_VERSION");
  const vitrineBaseUrl = getCfg(env, "VITRINE_BASE_URL");
  const telegramUrl = getCfg(env, "TELEGRAM_URL");
  const botUsername = getCfg(env, "BOT_USERNAME");

  if (verifyFollow && getCfg(env, "REQUIRE_FOLLOW").toLowerCase() === "true") {
    const isFollowing = await checkUserFollowsBusiness(senderId, accessToken, apiVersion);
    if (isFollowing === false) {
      const notFollowingMsg = buildNotFollowingMessage(epNumber, vitrineBaseUrl, botUsername);
      const fallback = `${NOT_FOLLOWING_TITLE}\n\n${NOT_FOLLOWING_SUBTITLE}\nhttps://www.instagram.com/${botUsername}/`;
      await sendInstagramMessage(
        { id: senderId },
        notFollowingMsg,
        accessToken,
        apiVersion,
        igUserId,
        fallback,
      );
      return;
    }
  }

  let matchedItem = null;
  if (epNumber !== null && epNumber > 0) {
    const items = await fetchVitrineItems(vitrineBaseUrl);
    matchedItem = items.find((item) => Number(item.ep) === epNumber) || null;
  }

  const deliveryMsg = buildDeliveryMessage(matchedItem, vitrineBaseUrl, telegramUrl);
  const fallbackText = buildFallbackText(matchedItem, vitrineBaseUrl, telegramUrl);
  await sendInstagramMessage(
    { id: senderId },
    deliveryMsg,
    accessToken,
    apiVersion,
    igUserId,
    fallbackText,
  );
}

async function processDirectMessage(entryId, messagingEvent, env) {
  const senderId = String((messagingEvent.sender && messagingEvent.sender.id) || "").trim();
  const igUserId = String(entryId || getCfg(env, "IG_USER_ID")).trim();
  if (!senderId) return;

  // Etapa 2: clique no botão "Segui! pode mandar!" / "Já segui! Verificar"
  if (messagingEvent.postback && messagingEvent.postback.payload) {
    const payload = String(messagingEvent.postback.payload);
    if (payload.startsWith("SEND_EP:")) {
      const epNum = parseInt(payload.slice("SEND_EP:".length), 10);
      await deliverEpisodeBySender(
        senderId,
        Number.isNaN(epNum) ? null : epNum,
        igUserId,
        env,
        true,
      );
    }
    return;
  }

  const message = messagingEvent.message;
  if (!message || message.is_echo) return;

  const text = String(message.text || "").trim();
  if (!text) return;

  const keyword = getCfg(env, "TRIGGER_KEYWORD");
  if (!matchesTrigger(text, keyword)) return;

  const epNumber = extractEpisodeNumber(text);
  await deliverEpisodeBySender(senderId, epNumber, igUserId, env);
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
        if (event && (event.message || event.postback)) {
          tasks.push(processDirectMessage(entry.id, event, env));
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
