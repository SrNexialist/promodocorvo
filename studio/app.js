(function () {
  const form = document.getElementById("generateForm");
  const epInput = document.getElementById("epInput");
  const submitBtn = document.getElementById("submitBtn");
  const statusBox = document.getElementById("statusBox");
  const resultPanel = document.getElementById("resultPanel");
  const resultTitle = document.getElementById("resultTitle");
  const resultVideo = document.getElementById("resultVideo");
  const resultCover = document.getElementById("resultCover");
  const resultCaption = document.getElementById("resultCaption");
  const copyCaptionBtn = document.getElementById("copyCaptionBtn");
  const openFolderBtn = document.getElementById("openFolderBtn");
  const publishTopBtn = document.getElementById("publishTopBtn");
  const copyPromptBtn = document.getElementById("copyPromptBtn");
  const toolLog = document.getElementById("toolLog");
  const itemsList = document.getElementById("itemsList");
  const countBadge = document.getElementById("countBadge");

  let lastOutputDir = "";
  let goldenHourPrompt = "";

  function showBox(el, text, isOk) {
    el.textContent = text;
    el.classList.remove("hidden", "ok", "err");
    el.classList.add(isOk ? "ok" : "err");
  }

  function applyState(state) {
    if (!state) return;
    goldenHourPrompt = state.golden_hour_prompt || "";
    if (!epInput.value || Number(epInput.value) < state.next_ep) {
      epInput.value = String(state.next_ep || 1);
    }

    const items = Array.isArray(state.items) ? state.items : [];
    countBadge.textContent = String(items.length);
    itemsList.innerHTML = "";

    if (items.length === 0) {
      const p = document.createElement("p");
      p.className = "muted";
      p.textContent = "Nenhum episódio cadastrado na vitrine ainda.";
      itemsList.appendChild(p);
      return;
    }

    items.forEach((item) => {
      const row = document.createElement("div");
      row.className = "item-row";

      if (item.cover) {
        const img = document.createElement("img");
        img.src = `/vitrine/${item.cover}?t=${Date.now()}`;
        img.alt = item.title || "";
        row.appendChild(img);
      }

      const info = document.createElement("div");
      info.className = "item-info";
      const title = document.createElement("strong");
      title.textContent = `${item.code || `#${item.ep}`} — ${item.title}`;
      const sub = document.createElement("small");
      const sched = item.publish_at ? ` • Agenda: ${item.publish_at.slice(0, 16).replace("T", " ")}` : "";
      sub.textContent = `${item.category || "Tech"}${item.price ? ` • ${item.price}` : ""}${sched}`;
      info.appendChild(title);
      info.appendChild(sub);
      row.appendChild(info);

      const actions = document.createElement("div");
      actions.className = "item-actions";

      const openLink = document.createElement("a");
      openLink.className = "btn btn-outline btn-sm";
      openLink.href = `/vitrine/?ep=${item.ep}`;
      openLink.target = "_blank";
      openLink.rel = "noopener";
      openLink.textContent = `?ep=${item.ep}`;
      actions.appendChild(openLink);

      const delBtn = document.createElement("button");
      delBtn.className = "btn btn-danger btn-sm";
      delBtn.type = "button";
      delBtn.textContent = "Remover";
      delBtn.addEventListener("click", async () => {
        if (!confirm(`Remover ${item.code} da vitrine?`)) return;
        const resp = await fetch("/api/delete-item", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ep: item.ep }),
        });
        const data = await resp.json();
        if (data.state) applyState(data.state);
      });
      actions.appendChild(delBtn);

      row.appendChild(actions);
      itemsList.appendChild(row);
    });
  }

  async function loadState() {
    const resp = await fetch("/api/state");
    const data = await resp.json();
    applyState(data);
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    submitBtn.disabled = true;
    submitBtn.textContent = "Renderizando vídeo e capa...";
    showBox(statusBox, "Processando com FFmpeg + Pillow. Aguarde alguns segundos...", true);

    try {
      const fd = new FormData(form);
      fd.set("enhance_video", form.elements.enhance_video.checked ? "true" : "false");
      fd.set("update_docs", form.elements.update_docs.checked ? "true" : "false");
      fd.set("auto_push", form.elements.auto_push.checked ? "true" : "false");

      const resp = await fetch("/api/generate", { method: "POST", body: fd });
      const data = await resp.json();

      if (!resp.ok || !data.ok) {
        throw new Error(data.error || "Erro ao gerar episódio.");
      }

      lastOutputDir = data.output_dir || "";
      resultTitle.textContent = `Episódio ${data.episode_code} pronto`;
      const stamp = Date.now();
      resultVideo.src = `${data.video_url}?t=${stamp}`;
      resultCover.src = `${data.cover_url}?t=${stamp}`;
      resultCaption.value = data.caption || "";
      resultPanel.classList.remove("hidden");

      let msg = `Episódio ${data.episode_code} gerado com sucesso em:\n${data.output_dir}`;
      if (data.git) {
        msg += `\n\nGitHub Pages (${data.git.ok ? "OK" : "Erro"}):\n${data.git.log}`;
      }
      showBox(statusBox, msg, !data.git || data.git.ok);
      if (data.state) applyState(data.state);
      epInput.value = String(data.state ? data.state.next_ep : Number(epInput.value) + 1);
    } catch (err) {
      const text = err.message === "Failed to fetch"
        ? "Conexão perdida com o Estúdio local. Deixe a janela preta do 'Abrir Estudio Corvo.bat' aberta enquanto usa o painel (se fechou, abra ela de novo e clique em Gerar)."
        : `Falha: ${err.message}`;
      showBox(statusBox, text, false);
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = "Gerar Reel + Capa + Legenda";
    }
  });

  copyCaptionBtn.addEventListener("click", async () => {
    await navigator.clipboard.writeText(resultCaption.value);
    copyCaptionBtn.textContent = "Legenda copiada!";
    setTimeout(() => {
      copyCaptionBtn.textContent = "Copiar Legenda";
    }, 1800);
  });

  openFolderBtn.addEventListener("click", async () => {
    await fetch("/api/open-folder", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path: lastOutputDir }),
    });
  });

  copyPromptBtn.addEventListener("click", async () => {
    if (!goldenHourPrompt) return;
    await navigator.clipboard.writeText(goldenHourPrompt);
    copyPromptBtn.textContent = "Prompt copiado!";
    setTimeout(() => {
      copyPromptBtn.textContent = "Copiar Prompt Mesa + Golden Hour";
    }, 1800);
  });

  publishTopBtn.addEventListener("click", async () => {
    publishTopBtn.disabled = true;
    publishTopBtn.textContent = "Publicando...";
    showBox(toolLog, "Enviando alterações de docs/ para o GitHub Pages...", true);
    try {
      const resp = await fetch("/api/publish", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({}),
      });
      const data = await resp.json();
      showBox(toolLog, data.log || (data.ok ? "Publicado!" : "Erro no push."), Boolean(data.ok));
    } catch (err) {
      showBox(toolLog, `Erro: ${err.message}`, false);
    } finally {
      publishTopBtn.disabled = false;
      publishTopBtn.textContent = "Publicar no GitHub";
    }
  });

  loadState();
})();
