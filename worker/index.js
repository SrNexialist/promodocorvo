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
  STORY_REPLY_ENABLED: "true",
  STORY_FOLLOWUP_ENABLED: "true",
  STORY_FOLLOWUP_DELAY_MS: "20000",
  GRAPH_API_VERSION: "v22.0",
  TELEGRAM_URL: "https://t.me/promosdocorvo",
  IG_USER_ID: "17841468531352436",
  PAGE_ID: "1408657562338353",
  GITHUB_BOT_REPO: "SrNexialist/promodocorvo-bot",
  GITHUB_BOT_WORKFLOW: "shopee_bot.yml",
  GITHUB_BOT_REF: "main",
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
  "Olá, Sr(a). {user}! Pousei na sua DM! — ass: Corvo",
  "Pousei direto na sua DM com o acesso, Sr(a). {user}. — ass: Corvo",
  "Pousei na sua DM antes que o estoque acabe, Sr(a). {user}! — ass: Corvo",
];

function formatPublicReply(rawUsername) {
  const template = pickRandom(PUBLIC_COMMENT_REPLIES);
  const cleanUser = String(rawUsername || "").trim().replace(/^@+/, "");
  const mention = cleanUser ? `@${cleanUser}` : "por aqui";
  return template.replace(/\{user\}/g, mention);
}

const WELCOME_BUTTON_LABEL = "Segui! pode mandar!";
const VERIFY_BUTTON_LABEL = "Já segui! Verificar";

const MENU_HOW_IT_WORKS_PAYLOAD = "MENU_HOW_IT_WORKS";
const MENU_OFFERS_GROUP_PAYLOAD = "MENU_OFFERS_GROUP";

const MENU_ITEMS = [
  { title: "🤔 Como funciona?", payload: MENU_HOW_IT_WORKS_PAYLOAD },
  { title: "⚡ Grupo de Ofertas", payload: MENU_OFFERS_GROUP_PAYLOAD },
];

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

function buildWelcomeMessage(epNumber, rawUsername) {
  const payload = epNumber !== null ? `SEND_EP:${epNumber}` : "SEND_EP:0";
  const cleanUser = String(rawUsername || "").trim().replace(/^@+/, "");
  const greeting = cleanUser ? `Olá, Sr(a). ${cleanUser}!` : "Olá, Sr(a).!";
  return {
    attachment: {
      type: "template",
      payload: {
        template_type: "button",
        text:
          `${greeting} O corvo pousou por aqui. 🧐🐦\n\n` +
          "Mas antes, já está me seguindo? Se sim, clica aqui embaixo que eu te mando o link!",
        buttons: [
          {
            type: "postback",
            title: WELCOME_BUTTON_LABEL,
            payload,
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
    const priceLine = item.price ? `\n💰 ${item.price}` : "";
    const buttons = [
      {
        type: "web_url",
        title: `Produto | EP.${epNum}`,
        url: item.url,
      },
    ];
    if (telegramUrl) {
      buttons.push({
        type: "web_url",
        title: "Ofertas no Telegram",
        url: telegramUrl,
      });
    }
    buttons.push({
      type: "web_url",
      title: "Vitrine do Corvo",
      url: `${cleanBase}/`,
    });
    return {
      attachment: {
        type: "template",
        payload: {
          template_type: "button",
          text:
            `${DELIVERY_TITLE}\n\n${item.title}${priceLine}\n\n` +
            "As quedas de preço em tempo real saem primeiro no nosso Telegram.",
          buttons,
        },
      },
    };
  }

  return buildExploreLinksMessage(cleanBase, telegramUrl);
}

function buildExploreLinksMessage(vitrineBaseUrl, telegramUrl) {
  const cleanBase = vitrineBaseUrl.replace(/\/+$/, "");
  return {
    attachment: {
      type: "template",
      payload: {
        template_type: "button",
        text: "O ninho está aberto! Escolha por onde quer começar: 🐦🖤",
        buttons: [
          {
            type: "web_url",
            title: "Vitrine do Corvo",
            url: `${cleanBase}/`,
          },
          {
            type: "web_url",
            title: "Ofertas no Telegram",
            url: telegramUrl,
          },
        ],
      },
    },
  };
}

function buildHowItWorksMessage(fullName, vitrineBaseUrl) {
  const cleanBase = vitrineBaseUrl.replace(/\/+$/, "");
  const cleanName = String(fullName || "").trim();
  const greeting = cleanName
    ? `Olá, Sr.(a) ${cleanName}! O corvo pousou por aqui.`
    : "Olá, Sr.(a)! O corvo pousou por aqui.";
  return {
    attachment: {
      type: "template",
      payload: {
        template_type: "button",
        text:
          `${greeting}\n\n` +
          "Todos os achados dos vídeos ficam organizados pelo próprio post/número na nossa vitrine oficial. " +
          "É só clicar abaixo e pesquisar pelo número ou nome do item.\n\n" +
          'Se quiser algo específico que não achou por lá, é só me seguir e comentar "CORVO" no post do item que deseja e terá o link diretamente! Até outro voo.',
        buttons: [
          {
            type: "web_url",
            title: "Abrir Vitrine Oficial",
            url: `${cleanBase}/`,
          },
        ],
      },
    },
  };
}

function buildOffersGroupMessage(fullName, telegramUrl) {
  const cleanName = String(fullName || "").trim();
  const text = cleanName
    ? `Crá-crá Crá-crá, aqui está sr.(a) ${cleanName}`
    : "Crá-crá Crá-crá, aqui está!";
  return {
    attachment: {
      type: "template",
      payload: {
        template_type: "button",
        text,
        buttons: [
          {
            type: "web_url",
            title: "Grupo de Ofertas",
            url: telegramUrl,
          },
        ],
      },
    },
  };
}

function buildStoryReplyMessage(vitrineBaseUrl, epNumber = null) {
  const cleanBase = vitrineBaseUrl.replace(/\/+$/, "");
  const targetUrl = epNumber && epNumber > 0 ? `${cleanBase}/?ep=${epNumber}` : `${cleanBase}/`;
  return {
    attachment: {
      type: "template",
      payload: {
        template_type: "button",
        text:
          "Pousei na sua DM! 🐦\n\n" +
          "Aqui está o acesso direto ao ninho do Corvo. É só tocar no botão abaixo e procurar pelo número do episódio que você viu nos Stories (#01, #02, #03...):",
        buttons: [
          {
            type: "web_url",
            title: "Abrir",
            url: targetUrl,
          },
        ],
      },
    },
  };
}

const STORY_FOLLOWUP_TEXT =
  "Passando rápido só para confirmar se o link abriu certinho aí para você. 🖤\n\n" +
  "Se não encontrar o item pelo número ou precisar de ajuda, é só responder aqui que eu te envio direto!";

function sleepMs(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function buildFallbackText(item, vitrineBaseUrl, telegramUrl) {
  const cleanBase = vitrineBaseUrl.replace(/\/+$/, "");
  if (item && item.url) {
    const code = item.code || `#${String(item.ep).padStart(2, "0")}`;
    const tgLine = telegramUrl ? `\n\nOfertas em tempo real no Telegram:\n${telegramUrl}` : "";
    return `${DELIVERY_TITLE}\n\nProduto | EP.${item.ep} (${code}):\n${item.url}${tgLine}`;
  }
  return `O ninho está aberto!\n\nVitrine do Corvo: ${cleanBase}/\nOfertas no Telegram: ${telegramUrl}`;
}

async function fetchPageAccessToken(pageId, accessToken, apiVersion) {
  if (!pageId || !accessToken || !String(accessToken).startsWith("EAA")) return "";
  try {
    const url = `https://graph.facebook.com/${apiVersion}/${encodeURIComponent(pageId)}?fields=access_token`;
    const resp = await fetch(url, {
      headers: { Authorization: `Bearer ${accessToken}` },
    });
    if (!resp.ok) return "";
    const data = await resp.json();
    return String(data.access_token || "").trim();
  } catch {
    return "";
  }
}

async function tryTakeThreadControl(recipientId, accessToken, apiVersion, igUserId, pageId) {
  if (!recipientId || !accessToken || !String(accessToken).startsWith("EAA")) return false;
  const pageToken = (await fetchPageAccessToken(pageId, accessToken, apiVersion)) || accessToken;
  const targets = [];
  if (pageId) targets.push({ id: pageId, token: pageToken });
  if (igUserId && igUserId !== pageId) targets.push({ id: igUserId, token: accessToken });

  for (const target of targets) {
    try {
      const url = `https://graph.facebook.com/${apiVersion}/${encodeURIComponent(target.id)}/take_thread_control`;
      const resp = await fetch(url, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${target.token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          recipient: { id: recipientId },
          metadata: "promos_corvo_auto_reply",
        }),
      });
      const bodyText = await resp.text();
      if (resp.ok) {
        console.log("take_thread_control OK em:", target.id, bodyText);
        return true;
      }
      console.warn("take_thread_control falhou em:", target.id, resp.status, bodyText);
    } catch (err) {
      console.warn("Erro de rede em take_thread_control:", target.id, err);
    }
  }
  return false;
}

async function sendInstagramMessage(
  recipient,
  messageBody,
  accessToken,
  apiVersion,
  igUserId,
  fallbackText = "",
  pageId = DEFAULTS.PAGE_ID,
) {
  const apiBase = getApiBase(accessToken, apiVersion);
  const targetId = getMessageTargetId(accessToken, igUserId);
  const url = `${apiBase}/${encodeURIComponent(targetId)}/messages`;

  const postMessage = (message) =>
    fetch(url, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        recipient,
        message,
      }),
    });

  let resp = await postMessage(messageBody);
  if (resp.ok) return true;

  let errText = await resp.text();
  if (errText.includes("2534037") && recipient && recipient.id) {
    console.warn("Erro 2534037 (não é dono do tópico). Tentando take_thread_control...");
    const took = await tryTakeThreadControl(recipient.id, accessToken, apiVersion, igUserId, pageId);
    if (took) {
      resp = await postMessage(messageBody);
      if (resp.ok) return true;
      errText = await resp.text();
    }
  }

  console.warn("Falha ao enviar template no Instagram:", resp.status, errText);
  if (!fallbackText) return false;

  const fallbackResp = await postMessage({ text: fallbackText });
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

  const welcomeMsg = buildWelcomeMessage(epNumber, rawFromUsername);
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

async function fetchSenderProfile(senderId, accessToken, apiVersion, pageId = DEFAULTS.PAGE_ID) {
  /**
   * Consulta perfil do remetente no Instagram (name, username, is_user_follow_business).
   */
  const empty = { name: "", username: "", isFollowing: null };
  if (!senderId || !accessToken) return empty;
  const apiBase = getApiBase(accessToken, apiVersion);
  const url = `${apiBase}/${encodeURIComponent(senderId)}?fields=name,username,is_user_follow_business`;

  const tokensToTry = [accessToken];
  if (String(accessToken).startsWith("EAA") && pageId) {
    const pageToken = await fetchPageAccessToken(pageId, accessToken, apiVersion);
    if (pageToken && pageToken !== accessToken) {
      tokensToTry.push(pageToken);
    }
  }

  for (const token of tokensToTry) {
    try {
      const resp = await fetch(url, {
        headers: { Authorization: `Bearer ${token}` },
      });
      const rawText = await resp.text();
      if (!resp.ok) {
        console.warn("Não foi possível consultar perfil IG:", resp.status, rawText);
        continue;
      }
      const data = JSON.parse(rawText);
      console.log("Perfil IG consultado:", rawText);
      return {
        name: String(data.name || "").trim(),
        username: String(data.username || "").trim(),
        isFollowing: typeof data.is_user_follow_business === "boolean" ? data.is_user_follow_business : null,
      };
    } catch (err) {
      console.warn("Erro ao consultar perfil IG:", err);
    }
  }
  return empty;
}

async function checkUserFollowsBusiness(senderId, accessToken, apiVersion, pageId = DEFAULTS.PAGE_ID) {
  const profile = await fetchSenderProfile(senderId, accessToken, apiVersion, pageId);
  return profile.isFollowing;
}

function buildNotFollowingMessage(epNumber, botUsername) {
  const cleanUser = String(botUsername || "promo.corvo").replace(/^@/, "");
  const payload = epNumber !== null && epNumber > 0 ? `SEND_EP:${epNumber}` : "SEND_EP:0";
  return {
    attachment: {
      type: "template",
      payload: {
        template_type: "button",
        text:
          "Opa, ainda não te vi no ninho! 👀🐦\n\n" +
          `Segue o @${cleanUser} rapidinho e depois toca em verificar que o link sai na hora!`,
        buttons: [
          {
            type: "web_url",
            title: `Seguir @${cleanUser}`,
            url: `https://www.instagram.com/${cleanUser}/`,
          },
          {
            type: "postback",
            title: VERIFY_BUTTON_LABEL,
            payload,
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
  const pageId = getCfg(env, "PAGE_ID");

  if (verifyFollow && getCfg(env, "REQUIRE_FOLLOW").toLowerCase() === "true") {
    const isFollowing = await checkUserFollowsBusiness(senderId, accessToken, apiVersion, pageId);
    console.log("Checagem de seguidor:", { senderId, isFollowing });
    if (isFollowing === false) {
      const notFollowingMsg = buildNotFollowingMessage(epNumber, botUsername);
      const fallback = `Opa, ainda não te vi no ninho! Segue o @${botUsername} em https://www.instagram.com/${botUsername}/ e tente novamente.`;
      await sendInstagramMessage(
        { id: senderId },
        notFollowingMsg,
        accessToken,
        apiVersion,
        igUserId,
        fallback,
        pageId,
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
    pageId,
  );
}

async function deliverExploreLinks(senderId, igUserId, env) {
  const accessToken = (env.INSTAGRAM_ACCESS_TOKEN || "").trim();
  if (!accessToken || !senderId) return;

  const apiVersion = getCfg(env, "GRAPH_API_VERSION");
  const vitrineBaseUrl = getCfg(env, "VITRINE_BASE_URL");
  const telegramUrl = getCfg(env, "TELEGRAM_URL");
  const pageId = getCfg(env, "PAGE_ID");

  const exploreMsg = buildExploreLinksMessage(vitrineBaseUrl, telegramUrl);
  const fallback = buildFallbackText(null, vitrineBaseUrl, telegramUrl);
  await sendInstagramMessage(
    { id: senderId },
    exploreMsg,
    accessToken,
    apiVersion,
    igUserId,
    fallback,
    pageId,
  );
}

async function deliverHowItWorks(senderId, igUserId, env) {
  const accessToken = (env.INSTAGRAM_ACCESS_TOKEN || "").trim();
  if (!accessToken || !senderId) return;

  const apiVersion = getCfg(env, "GRAPH_API_VERSION");
  const vitrineBaseUrl = getCfg(env, "VITRINE_BASE_URL");
  const pageId = getCfg(env, "PAGE_ID");

  const profile = await fetchSenderProfile(senderId, accessToken, apiVersion, pageId);
  const fullName = profile.name || profile.username;
  const msg = buildHowItWorksMessage(fullName, vitrineBaseUrl);
  const cleanBase = vitrineBaseUrl.replace(/\/+$/, "");
  const fallback = `${msg.attachment.payload.text}\n\nVitrine Oficial: ${cleanBase}/`;

  await sendInstagramMessage(
    { id: senderId },
    msg,
    accessToken,
    apiVersion,
    igUserId,
    fallback,
    pageId,
  );
}

async function deliverOffersGroup(senderId, igUserId, env) {
  const accessToken = (env.INSTAGRAM_ACCESS_TOKEN || "").trim();
  if (!accessToken || !senderId) return;

  const apiVersion = getCfg(env, "GRAPH_API_VERSION");
  const telegramUrl = getCfg(env, "TELEGRAM_URL");
  const pageId = getCfg(env, "PAGE_ID");

  const profile = await fetchSenderProfile(senderId, accessToken, apiVersion, pageId);
  const fullName = profile.name || profile.username;
  const msg = buildOffersGroupMessage(fullName, telegramUrl);
  const fallback = `${msg.attachment.payload.text}\n${telegramUrl}`;

  await sendInstagramMessage(
    { id: senderId },
    msg,
    accessToken,
    apiVersion,
    igUserId,
    fallback,
    pageId,
  );
}

async function deliverStoryReply(senderId, igUserId, replyText, env) {
  const accessToken = (env.INSTAGRAM_ACCESS_TOKEN || "").trim();
  if (!accessToken || !senderId) return;
  if (getCfg(env, "STORY_REPLY_ENABLED").toLowerCase() !== "true") return;

  const apiVersion = getCfg(env, "GRAPH_API_VERSION");
  const vitrineBaseUrl = getCfg(env, "VITRINE_BASE_URL");
  const pageId = getCfg(env, "PAGE_ID");
  const cleanBase = vitrineBaseUrl.replace(/\/+$/, "");
  const epNumber = extractEpisodeNumber(replyText);

  const storyMsg = buildStoryReplyMessage(vitrineBaseUrl, epNumber);
  const targetUrl = epNumber && epNumber > 0 ? `${cleanBase}/?ep=${epNumber}` : `${cleanBase}/`;
  const fallback = `${storyMsg.attachment.payload.text}\n\n${targetUrl}`;

  const sent = await sendInstagramMessage(
    { id: senderId },
    storyMsg,
    accessToken,
    apiVersion,
    igUserId,
    fallback,
    pageId,
  );

  if (sent && getCfg(env, "STORY_FOLLOWUP_ENABLED").toLowerCase() === "true") {
    const rawDelay = parseInt(getCfg(env, "STORY_FOLLOWUP_DELAY_MS"), 10);
    const delayMs = Number.isNaN(rawDelay) ? 20000 : Math.max(0, Math.min(25000, rawDelay));
    if (delayMs > 0) {
      await sleepMs(delayMs);
    }
    await sendInstagramMessage(
      { id: senderId },
      { text: STORY_FOLLOWUP_TEXT },
      accessToken,
      apiVersion,
      igUserId,
      "",
      pageId,
    );
  }
}

async function processDirectMessage(entryId, messagingEvent, env) {
  const senderId = String((messagingEvent.sender && messagingEvent.sender.id) || "").trim();
  const igUserId = String(entryId || getCfg(env, "IG_USER_ID")).trim();
  console.log("Evento DM/Postback recebido:", JSON.stringify(messagingEvent).slice(0, 600));
  if (!senderId) return;
  if (senderId === igUserId) return;

  // Etapa 2: clique nos botões ("Segui! pode mandar!", "Já segui! Verificar", "Quero!" e Menu da DM)
  if (messagingEvent.postback) {
    const payload = String(messagingEvent.postback.payload || "");
    const normTitle = normalizeText(messagingEvent.postback.title || "");
    if (payload === MENU_HOW_IT_WORKS_PAYLOAD || normTitle.includes("como funciona")) {
      await deliverHowItWorks(senderId, igUserId, env);
      return;
    }
    if (payload === MENU_OFFERS_GROUP_PAYLOAD || normTitle.includes("grupo de ofertas")) {
      await deliverOffersGroup(senderId, igUserId, env);
      return;
    }
    if (payload === "EXPLORE_MORE" || normTitle === "quero!" || normTitle === "quero") {
      await deliverExploreLinks(senderId, igUserId, env);
      return;
    }
    if (payload.startsWith("SEND_EP:")) {
      const epNum = parseInt(payload.slice("SEND_EP:".length), 10);
      await deliverEpisodeBySender(
        senderId,
        Number.isNaN(epNum) ? null : epNum,
        igUserId,
        env,
        true,
      );
      return;
    }
    if (
      normTitle === normalizeText(WELCOME_BUTTON_LABEL) ||
      normTitle === normalizeText(VERIFY_BUTTON_LABEL)
    ) {
      await deliverEpisodeBySender(senderId, null, igUserId, env, true);
    }
    return;
  }

  const message = messagingEvent.message;
  if (!message || message.is_echo) return;

  // Resposta ou reação em qualquer Story (envia o acesso à vitrine + acompanhamento)
  if (message.reply_to && message.reply_to.story) {
    console.log("Resposta/reação em Story recebida:", {
      senderId,
      storyId: message.reply_to.story.id || "",
      text: String(message.text || "").slice(0, 120),
    });
    await deliverStoryReply(senderId, igUserId, String(message.text || ""), env);
    return;
  }

  const text = String(message.text || "").trim();
  if (!text) return;

  // Fallback se o clique do botão ou menu chegar como texto de mensagem
  const normText = normalizeText(text);
  if (normText.includes("como funciona")) {
    await deliverHowItWorks(senderId, igUserId, env);
    return;
  }
  if (normText.includes("grupo de ofertas")) {
    await deliverOffersGroup(senderId, igUserId, env);
    return;
  }
  if (normText === "quero!" || normText === "quero") {
    await deliverExploreLinks(senderId, igUserId, env);
    return;
  }
  if (
    normText === normalizeText(WELCOME_BUTTON_LABEL) ||
    normText === normalizeText(VERIFY_BUTTON_LABEL)
  ) {
    await deliverEpisodeBySender(senderId, null, igUserId, env, true);
    return;
  }

  const keyword = getCfg(env, "TRIGGER_KEYWORD");
  if (!matchesTrigger(text, keyword)) return;

  const epNumber = extractEpisodeNumber(text);
  await deliverEpisodeBySender(senderId, epNumber, igUserId, env, false);
}

async function handleWebhookPayload(payload, env) {
  console.log("WEBHOOK_POST:", JSON.stringify(payload).slice(0, 1500));
  if (!payload || payload.object !== "instagram" || !Array.isArray(payload.entry)) {
    return;
  }

  const tasks = [];
  for (const entry of payload.entry) {
    if (Array.isArray(entry.changes)) {
      for (const change of entry.changes) {
        if (!change || !change.value) continue;
        if (change.field === "comments") {
          tasks.push(processCommentChange(entry.id, change.value, env));
        } else if (change.field === "messaging_postbacks" || change.field === "messages") {
          tasks.push(processDirectMessage(entry.id, change.value, env));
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

async function handleSetupRouting(url, env) {
  const tokenParam = (url.searchParams.get("token") || "").trim();
  const expectedToken = (env.WEBHOOK_VERIFY_TOKEN || "").trim();
  if (!expectedToken || !timingSafeEqualHex(tokenParam, expectedToken)) {
    return new Response("Forbidden", { status: 403 });
  }

  const accessToken = (env.INSTAGRAM_ACCESS_TOKEN || "").trim();
  if (!accessToken) {
    return new Response(JSON.stringify({ error: "INSTAGRAM_ACCESS_TOKEN ausente" }), {
      status: 500,
      headers: { "Content-Type": "application/json; charset=utf-8" },
    });
  }

  const apiVersion = getCfg(env, "GRAPH_API_VERSION");
  const pageId = getCfg(env, "PAGE_ID");
  const igUserId = getCfg(env, "IG_USER_ID");
  const isFacebookToken = accessToken.startsWith("EAA");

  const result = {
    token_type: isFacebookToken ? "EAA (graph.facebook.com)" : "IG (graph.instagram.com)",
    page_id: pageId,
    ig_user_id: igUserId,
  };

  if (isFacebookToken) {
    const pageToken = (await fetchPageAccessToken(pageId, accessToken, apiVersion)) || accessToken;
    result.got_page_token = pageToken !== accessToken;

    const subResp = await fetch(
      `https://graph.facebook.com/${apiVersion}/${encodeURIComponent(pageId)}/subscribed_apps`,
      {
        method: "POST",
        headers: {
          Authorization: `Bearer ${pageToken}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          subscribed_fields: ["messages", "messaging_postbacks", "messaging_handovers"],
        }),
      },
    );
    result.subscribe_page_status = subResp.status;
    result.subscribe_page_body = await subResp.json().catch(() => ({}));

    const listResp = await fetch(
      `https://graph.facebook.com/${apiVersion}/${encodeURIComponent(pageId)}/subscribed_apps`,
      {
        headers: { Authorization: `Bearer ${pageToken}` },
      },
    );
    result.page_subscribed_apps_status = listResp.status;
    result.page_subscribed_apps = await listResp.json().catch(() => ({}));
  } else {
    const subIgResp = await fetch(
      `https://graph.instagram.com/${apiVersion}/me/subscribed_apps?subscribed_fields=comments,messages,messaging_postbacks`,
      {
        method: "POST",
        headers: { Authorization: `Bearer ${accessToken}` },
      },
    );
    result.subscribe_ig_status = subIgResp.status;
    result.subscribe_ig_body = await subIgResp.json().catch(() => ({}));
  }

  return new Response(JSON.stringify(result, null, 2), {
    status: 200,
    headers: { "Content-Type": "application/json; charset=utf-8" },
  });
}

async function handleSetupMenu(url, env) {
  const tokenParam = (url.searchParams.get("token") || "").trim();
  const expectedToken = (env.WEBHOOK_VERIFY_TOKEN || "").trim();
  if (!expectedToken || !timingSafeEqualHex(tokenParam, expectedToken)) {
    return new Response("Forbidden", { status: 403 });
  }

  const accessToken = (env.INSTAGRAM_ACCESS_TOKEN || "").trim();
  if (!accessToken) {
    return new Response(JSON.stringify({ error: "INSTAGRAM_ACCESS_TOKEN ausente" }), {
      status: 500,
      headers: { "Content-Type": "application/json; charset=utf-8" },
    });
  }

  const apiVersion = getCfg(env, "GRAPH_API_VERSION");
  const pageId = getCfg(env, "PAGE_ID");
  const igUserId = getCfg(env, "IG_USER_ID");
  const isFacebookToken = accessToken.startsWith("EAA");
  const apiBase = getApiBase(accessToken, apiVersion);

  const pageToken = isFacebookToken
    ? (await fetchPageAccessToken(pageId, accessToken, apiVersion)) || accessToken
    : accessToken;
  const targetId = isFacebookToken ? pageId : "me";

  const iceBreakersPayload = {
    platform: "instagram",
    ice_breakers: [
      {
        locale: "default",
        call_to_actions: MENU_ITEMS.map((item) => ({
          question: item.title,
          payload: item.payload,
        })),
      },
    ],
  };

  const persistentMenuPayload = {
    platform: "instagram",
    persistent_menu: [
      {
        locale: "default",
        call_to_actions: MENU_ITEMS.map((item) => ({
          type: "postback",
          title: item.title,
          payload: item.payload,
        })),
      },
    ],
  };

  const callProfile = async (method, endpointId, token, body = null, query = "platform=instagram") => {
    const init = {
      method,
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json",
      },
    };
    if (body !== null) {
      init.body = JSON.stringify(body);
    }
    const resp = await fetch(
      `${apiBase}/${encodeURIComponent(endpointId)}/messenger_profile?${query}`,
      init,
    );
    return {
      status: resp.status,
      body: await resp.json().catch(() => ({})),
    };
  };

  // Limpa menu/quebra-gelos antigos (ex.: sobras do ManyChat) antes de gravar os 2 novos
  const clearRes = await callProfile("DELETE", targetId, pageToken, {
    platform: "instagram",
    fields: ["ice_breakers", "persistent_menu"],
  });

  let iceRes = await callProfile("POST", targetId, pageToken, iceBreakersPayload);
  let menuRes = await callProfile("POST", targetId, pageToken, persistentMenuPayload);

  // Também tenta atualizar direto no nó do IG se o token for EAA
  let igSync = null;
  if (isFacebookToken) {
    const igIce = await callProfile("POST", igUserId, accessToken, iceBreakersPayload);
    const igMenu = await callProfile("POST", igUserId, accessToken, persistentMenuPayload);
    igSync = { ice_breakers: igIce, persistent_menu: igMenu };
    if (iceRes.status >= 400 && igIce.status < 400) iceRes = igIce;
    if (menuRes.status >= 400 && igMenu.status < 400) menuRes = igMenu;
  }

  const currentProfile = await callProfile(
    "GET",
    targetId,
    pageToken,
    null,
    "fields=ice_breakers,persistent_menu&platform=instagram",
  );

  return new Response(
    JSON.stringify(
      {
        ok: iceRes.status < 400 || menuRes.status < 400,
        cleared_old: clearRes,
        ice_breakers: iceRes,
        persistent_menu: menuRes,
        ig_node_sync: igSync,
        current_profile: currentProfile,
        items: MENU_ITEMS,
      },
      null,
      2,
    ),
    {
      status: 200,
      headers: { "Content-Type": "application/json; charset=utf-8" },
    },
  );
}

async function triggerTelegramBotWorkflow(env, mode = "normal") {
  const ghToken = (env.GITHUB_DISPATCH_TOKEN || "").trim();
  if (!ghToken) {
    console.warn("GITHUB_DISPATCH_TOKEN não configurado; pulando dispatch do bot do Telegram.");
    return { ok: false, status: 500, error: "GITHUB_DISPATCH_TOKEN ausente" };
  }

  const repo = getCfg(env, "GITHUB_BOT_REPO");
  const workflow = getCfg(env, "GITHUB_BOT_WORKFLOW");
  const ref = getCfg(env, "GITHUB_BOT_REF");
  const cleanMode = mode === "recycle" ? "recycle" : "normal";
  const endpoint = `https://api.github.com/repos/${repo}/actions/workflows/${encodeURIComponent(workflow)}/dispatches`;

  const resp = await fetch(endpoint, {
    method: "POST",
    headers: {
      Accept: "application/vnd.github+json",
      Authorization: `Bearer ${ghToken}`,
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "promos-corvo-worker",
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ ref, inputs: { mode: cleanMode } }),
  });

  if (resp.status === 204) {
    console.log("Bot do Telegram disparado via workflow_dispatch:", repo, workflow, cleanMode);
    return { ok: true, status: 204, repo, workflow, ref, mode: cleanMode };
  }

  const body = await resp.text();
  console.error("Falha ao disparar bot do Telegram:", resp.status, body);
  return { ok: false, status: resp.status, error: body, mode: cleanMode };
}

function isNewTelegramMemberJoin(payload) {
  // Canais e grupos (requer allowed_updates=["chat_member"])
  const cm = payload?.chat_member;
  if (cm && cm.new_chat_member && cm.old_chat_member) {
    const oldStatus = String(cm.old_chat_member.status || "").toLowerCase();
    const newStatus = String(cm.new_chat_member.status || "").toLowerCase();
    const isBot = Boolean(cm.new_chat_member.user?.is_bot);
    const wasOutside = oldStatus === "left" || oldStatus === "kicked" || oldStatus === "restricted";
    const isNowInside = newStatus === "member" || newStatus === "administrator";
    if (!isBot && wasOutside && isNowInside) {
      return true;
    }
  }
  // Fallback para grupos tradicionais (message.new_chat_members)
  const newMembers = payload?.message?.new_chat_members;
  if (Array.isArray(newMembers) && newMembers.some((u) => u && !u.is_bot)) {
    return true;
  }
  return false;
}

async function handleTelegramMemberRecycle(env) {
  const cooldownSeconds = 45 * 60; // 45 min anti-flood na edge (além da trava persistente em posted_offers.json)
  const cacheKey = new Request("https://internal.promocorvo.local/telegram-recycle-cooldown");
  const cached = await caches.default.match(cacheKey);
  if (cached) {
    console.log("Telegram recycle em cooldown na edge; ignorando.");
    return { ok: true, skipped: "cooldown" };
  }
  await caches.default.put(
    cacheKey,
    new Response("1", { headers: { "Cache-Control": `max-age=${cooldownSeconds}` } }),
  );
  return triggerTelegramBotWorkflow(env, "recycle");
}

async function handleSetupTelegramWebhook(url, env) {
  const token = (url.searchParams.get("token") || "").trim();
  const expectedToken = (env.WEBHOOK_VERIFY_TOKEN || "").trim();
  if (!expectedToken || !token || !timingSafeEqualHex(token, expectedToken)) {
    return new Response("Forbidden", { status: 403 });
  }
  const botToken = (env.TELEGRAM_BOT_TOKEN || "").trim();
  if (!botToken) {
    return new Response(
      JSON.stringify({ ok: false, error: "Secret TELEGRAM_BOT_TOKEN não configurado no Cloudflare." }, null, 2),
      { status: 500, headers: { "Content-Type": "application/json; charset=utf-8" } },
    );
  }
  const webhookUrl = `${url.origin}/telegram-webhook`;
  const resp = await fetch(`https://api.telegram.org/bot${botToken}/setWebhook`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      url: webhookUrl,
      secret_token: expectedToken,
      allowed_updates: ["chat_member", "message"],
      drop_pending_updates: true,
    }),
  });
  const data = await resp.json().catch(() => ({}));
  return new Response(JSON.stringify({ webhook_url: webhookUrl, telegram: data }, null, 2), {
    status: resp.ok ? 200 : 500,
    headers: { "Content-Type": "application/json; charset=utf-8" },
  });
}

async function handleTriggerTelegramBot(url, env) {
  const token = (url.searchParams.get("token") || "").trim();
  const expectedToken = (env.WEBHOOK_VERIFY_TOKEN || "").trim();
  if (!expectedToken || !token || !timingSafeEqualHex(token, expectedToken)) {
    return new Response("Forbidden", { status: 403 });
  }
  const mode = (url.searchParams.get("mode") || "normal").trim().toLowerCase();
  const result = await triggerTelegramBotWorkflow(env, mode);
  return new Response(JSON.stringify(result, null, 2), {
    status: result.ok ? 200 : 500,
    headers: { "Content-Type": "application/json; charset=utf-8" },
  });
}

export default {
  async scheduled(event, env, ctx) {
    ctx.waitUntil(triggerTelegramBotWorkflow(env, "normal"));
  },

  async fetch(request, env, ctx) {
    const url = new URL(request.url);

    // Healthcheck simples no navegador
    if (request.method === "GET" && (url.pathname === "/" || url.pathname === "/health")) {
      return new Response(
        JSON.stringify({ status: "ok", service: "promos-do-corvo-instagram-webhook" }),
        { status: 200, headers: { "Content-Type": "application/json; charset=utf-8" } },
      );
    }

    // Disparo manual de teste do bot do Telegram via GitHub Actions (?mode=normal ou ?mode=recycle)
    if (request.method === "GET" && url.pathname === "/trigger-telegram-bot") {
      return handleTriggerTelegramBot(url, env);
    }

    // Registra o webhook do Telegram com allowed_updates=["chat_member","message"]
    if (request.method === "GET" && url.pathname === "/setup-telegram-webhook") {
      return handleSetupTelegramWebhook(url, env);
    }

    // Webhook do Telegram: detecta entrada de novo membro no canal e recicla 1 achado antigo (com cooldown)
    if (request.method === "POST" && url.pathname === "/telegram-webhook") {
      const secretHeader = (request.headers.get("X-Telegram-Bot-Api-Secret-Token") || "").trim();
      const expectedToken = (env.WEBHOOK_VERIFY_TOKEN || "").trim();
      if (!expectedToken || !secretHeader || !timingSafeEqualHex(secretHeader, expectedToken)) {
        return new Response("Forbidden", { status: 403 });
      }
      let tgPayload;
      try {
        tgPayload = await request.json();
      } catch {
        return new Response("Invalid JSON", { status: 400 });
      }
      if (isNewTelegramMemberJoin(tgPayload)) {
        ctx.waitUntil(handleTelegramMemberRecycle(env));
      }
      return new Response("OK", { status: 200 });
    }

    // Diagnóstico/inscrição da Página no roteamento da Meta (protegido pelo WEBHOOK_VERIFY_TOKEN)
    if (request.method === "GET" && url.pathname === "/setup-routing") {
      return handleSetupRouting(url, env);
    }

    // Configura o menu da DM ("Mais opções" / Ice Breakers + Persistent Menu) na Meta
    if (request.method === "GET" && url.pathname === "/setup-menu") {
      return handleSetupMenu(url, env);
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
