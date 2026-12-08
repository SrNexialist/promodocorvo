# Webhook Gratuito (Cloudflare Workers + Meta Instagram API)

Substitui o ManyChat Pro lendo automaticamente o número do episódio (`EP. 05` ou `#05`) da legenda de qualquer Reel e enviando o link exato de `docs/links.json` na DM.

---

## Parte 1 — Subir o Worker grátis no Cloudflare (sem instalar nada)

1. Crie uma conta gratuita em [dash.cloudflare.com](https://dash.cloudflare.com).
2. No menu esquerdo, abra **Compute (Workers) -> Workers & Pages -> Create -> Start with Hello World!**.
3. Dê o nome **`promos-corvo-webhook`** e clique em **Deploy**.
4. Clique em **Edit code**, apague o código de exemplo, cole todo o conteúdo de `worker/index.js` e clique em **Deploy**.
5. Volte para as configurações do Worker -> **Settings -> Variables and Secrets** e adicione:
   * `WEBHOOK_VERIFY_TOKEN` *(Secret)*: escolha uma senha sua (ex.: `corvo_meta_2026`).
   * `INSTAGRAM_ACCESS_TOKEN` *(Secret)*: você vai gerar na Parte 2 abaixo.
   * `META_APP_SECRET` *(Secret)*: você vai copiar na Parte 2 abaixo.
   * `VITRINE_BASE_URL` *(Text)*: `https://srnexialist.github.io/promodocorvo`
   * `TRIGGER_KEYWORD` *(Text)*: `CORVO`
   * `BOT_USERNAME` *(Text)*: `promo.corvo`
   * `REPLY_PUBLIC_COMMENT` *(Text)*: `true`
6. Teste abrindo a URL do seu Worker no navegador (ex.: `https://promos-corvo-webhook.SEU-SUBDOMINIO.workers.dev/`): deve mostrar `{"status":"ok","service":"promos-do-corvo-instagram-webhook"}`.

---

## Parte 2 — Configurar o App na Meta (Instagram API with Instagram Login)

1. Acesse [developers.facebook.com](https://developers.facebook.com) e clique em **Meus aplicativos -> Criar aplicativo**.
2. Em caso de uso, escolha **Outro** (ou **Gerenciar mensagens e conteúdo no Instagram**) -> tipo **Empresa** -> nome **`Promos do Corvo`**.
3. No painel do app, adicione o produto **Instagram** (**API do Instagram com login do Instagram**).
4. Em **Configurações do aplicativo -> Básico**:
   * **URL da Política de Privacidade:** `https://srnexialist.github.io/promodocorvo/privacidade.html`
   * Copie a **Chave secreta do aplicativo (App Secret)** e cole no Secret `META_APP_SECRET` no Cloudflare.
5. Na seção **Instagram -> Configuração da API com login do Instagram**:
   * Conecte sua conta profissional **`@promo.corvo`** e clique em **Gerar token** (salve esse token no Secret `INSTAGRAM_ACCESS_TOKEN` no Cloudflare — lembre que tokens de longa duração do Instagram valem 60 dias e podem ser renovados).
   * Em **Configurar webhooks**:
     * **URL de retorno de chamada:** `https://promos-corvo-webhook.SEU-SUBDOMINIO.workers.dev/webhook`
     * **Verificar token:** a mesma senha que você colocou em `WEBHOOK_VERIFY_TOKEN`.
     * Clique em **Verificar e salvar** e assine os campos **`comments`**, **`messages`** e **`messaging_postbacks`**.

---

## Parte 3 — Testar e liberar para todo público

1. Ainda em modo de desenvolvimento, comente **`CORVO`** em um Reel seu usando uma conta de teste/admin adicionada em **Funções do aplicativo -> Funções** e confira se a DM chega automaticamente com o link exato do episódio.
2. Para responder **qualquer seguidor público** em produção:
   * Ative o botão **Modo do aplicativo: Ao vivo (Live)** no topo do painel da Meta.
   * Caso a Meta exija revisão de acesso avançado para `instagram_business_manage_comments` e `instagram_business_manage_messages`, grave um vídeo curto (30s) mostrando um comentário `CORVO` no Reel e a DM chegando com o link da oferta, e envie em **Revisão do aplicativo**.
