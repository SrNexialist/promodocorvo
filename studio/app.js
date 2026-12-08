(function () {
  const form = document.getElementById("generateForm");
  const epInput = document.getElementById("epInput");
  const videoFileInput = document.getElementById("videoFileInput");
  const radarVideoPathInput = document.getElementById("radarVideoPathInput");
  const importedVideoChip = document.getElementById("importedVideoChip");
  const importedVideoText = document.getElementById("importedVideoText");
  const clearImportedVideoBtn = document.getElementById("clearImportedVideoBtn");
  const submitBtn = document.getElementById("submitBtn");

  const tabStudioBtn = document.getElementById("tabStudioBtn");
  const tabRadarBtn = document.getElementById("tabRadarBtn");
  const studioView = document.getElementById("studioView");
  const radarView = document.getElementById("radarView");
  const radarSourcesBadges = document.getElementById("radarSourcesBadges");
  const radarForm = document.getElementById("radarForm");
  const radarSource = document.getElementById("radarSource");
  const radarNiche = document.getElementById("radarNiche");
  const radarKeyword = document.getElementById("radarKeyword");
  const radarMinComm = document.getElementById("radarMinComm");
  const radarSort = document.getElementById("radarSort");
  const radarOnlyVideo = document.getElementById("radarOnlyVideo");
  const radarSearchBtn = document.getElementById("radarSearchBtn");
  const radarStatus = document.getElementById("radarStatus");
  const radarGrid = document.getElementById("radarGrid");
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

  const editModal = document.getElementById("editModal");
  const editModalTitle = document.getElementById("editModalTitle");
  const editForm = document.getElementById("editForm");
  const editEp = document.getElementById("editEp");
  const editTitle = document.getElementById("editTitle");
  const editCategory = document.getElementById("editCategory");
  const editPrice = document.getElementById("editPrice");
  const editUrl = document.getElementById("editUrl");
  const editPublishAt = document.getElementById("editPublishAt");
  const editAutoPush = document.getElementById("editAutoPush");
  const saveEditBtn = document.getElementById("saveEditBtn");
  const closeEditBtn = document.getElementById("closeEditBtn");
  const cancelEditBtn = document.getElementById("cancelEditBtn");
  const clearScheduleBtn = document.getElementById("clearScheduleBtn");

  let lastOutputDir = "";
  let goldenHourPrompt = "";
  let radarLoadedOnce = false;

  function switchTab(tabName) {
    const isRadar = tabName === "radar";
    studioView.classList.toggle("hidden", isRadar);
    radarView.classList.toggle("hidden", !isRadar);
    tabStudioBtn.classList.toggle("active", !isRadar);
    tabRadarBtn.classList.toggle("active", isRadar);
    tabStudioBtn.setAttribute("aria-selected", String(!isRadar));
    tabRadarBtn.setAttribute("aria-selected", String(isRadar));
    if (isRadar && !radarLoadedOnce) {
      radarLoadedOnce = true;
      loadRadarStatus().then(() => runRadarSearch());
    }
  }

  function setImportedVideo(relPath, labelText) {
    radarVideoPathInput.value = relPath || "";
    if (relPath) {
      videoFileInput.value = "";
      videoFileInput.required = false;
      importedVideoText.textContent = labelText;
      importedVideoChip.classList.remove("hidden");
    } else {
      videoFileInput.required = true;
      importedVideoText.textContent = "";
      importedVideoChip.classList.add("hidden");
    }
  }

  function formatSalesCount(sales) {
    const n = Number(sales || 0);
    if (n >= 1000) return `${(n / 1000).toFixed(1).replace(".0", "")}k vendas`;
    return `${n} vendas`;
  }

  async function loadRadarStatus() {
    try {
      const resp = await fetch("/api/radar/status");
      const data = await resp.json();
      radarSourcesBadges.innerHTML = "";
      const sources = data.sources || {};
      Object.entries(sources).forEach(([key, info]) => {
        const badge = document.createElement("span");
        badge.className = `source-badge${info.ready ? " ready" : ""}`;
        badge.textContent = `${info.label}: ${info.ready ? "Conectado" : "Aguardando chave"}`;
        badge.title = info.note || "";
        radarSourcesBadges.appendChild(badge);
        const opt = radarSource.querySelector(`option[value="${key}"]`);
        if (opt) {
          opt.textContent = `${info.label} (${info.ready ? "API ativa" : "Aguardando chave"})`;
        }
      });
    } catch {
      // ignora erro de status inicial
    }
  }

  async function importRadarItemToStudio(item, triggerBtn) {
    const originalLabel = triggerBtn.textContent;
    triggerBtn.disabled = true;
    try {
      let cachedPath = "";
      let chipLabel = "";
      let finalLink = item.affiliate_url || "";
      if (item.has_video && item.video_url) {
        triggerBtn.textContent = "Baixando .mp4...";
        const dlResp = await fetch("/api/radar/download-video", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            video_url: item.video_url,
            product_id: item.product_id,
            detail_url: item.detail_url || "",
            source: item.source || "aliexpress",
          }),
        });
        const dlData = await dlResp.json();
        if (!dlResp.ok || !dlData.ok) {
          throw new Error(dlData.error || "Falha ao baixar o vídeo .mp4.");
        }
        cachedPath = dlData.radar_video_path;
        if (dlData.short_url) finalLink = dlData.short_url;
        const sizeMb = (Number(dlData.size_bytes || 0) / (1024 * 1024)).toFixed(1);
        chipLabel = `Vídeo importado do Radar (${dlData.filename} • ${sizeMb} MB)`;
      }

      form.elements.category.value = item.category || "tech";
      form.elements.title.value = item.title || "";
      form.elements.link.value = finalLink;
      form.elements.price.value = item.price_formatted || "";
      form.elements.hook.value =
        `Achado garimpado no ${item.source_label || "AliExpress"}` +
        `${item.price_formatted ? ` por ${item.price_formatted}` : ""}. ` +
        "Prático, bem avaliado e pronto para facilitar o seu dia a dia.";

      setImportedVideo(cachedPath, chipLabel);
      switchTab("studio");
      window.scrollTo({ top: 0, behavior: "smooth" });
      showBox(
        statusBox,
        cachedPath
          ? `Produto importado do Radar! Revise o título/gancho e clique em "Gerar Reel + Capa + Legenda".`
          : "Dados do produto importados! Agora selecione o arquivo de vídeo (.mp4) e gere o episódio.",
        true,
      );
    } catch (err) {
      showBox(radarStatus, `Erro ao importar: ${err.message}`, false);
    } finally {
      triggerBtn.disabled = false;
      triggerBtn.textContent = originalLabel;
    }
  }

  function renderRadarItems(items) {
    radarGrid.innerHTML = "";
    if (!items || items.length === 0) {
      const empty = document.createElement("div");
      empty.className = "panel";
      empty.innerHTML =
        "<p class=\"muted\">Nenhum produto encontrado com esses filtros. Tente baixar a comissão mínima ou desmarcar 'Só com vídeo .mp4'.</p>";
      radarGrid.appendChild(empty);
      return;
    }

    items.forEach((item) => {
      const card = document.createElement("article");
      card.className = "radar-card";

      const media = document.createElement("div");
      media.className = "radar-media";
      if (item.has_video && item.video_url) {
        const video = document.createElement("video");
        video.controls = true;
        video.playsInline = true;
        video.preload = "none";
        if (item.image_url) video.poster = item.image_url;
        video.src = item.video_url;
        media.appendChild(video);
      } else if (item.image_url) {
        const img = document.createElement("img");
        img.src = item.image_url;
        img.alt = item.title || "";
        img.loading = "lazy";
        media.appendChild(img);
      }

      const tag = document.createElement("span");
      tag.className = "media-tag";
      tag.textContent = item.has_video ? "MP4 oficial" : "Sem vídeo";
      media.appendChild(tag);

      if (item.already_in_vitrine) {
        const dup = document.createElement("span");
        dup.className = "media-tag dup";
        dup.textContent = "Já na vitrine";
        media.appendChild(dup);
      }

      const body = document.createElement("div");
      body.className = "radar-body";

      const title = document.createElement("h3");
      title.className = "radar-title";
      title.textContent = item.title;
      title.title = item.full_title || item.title;
      body.appendChild(title);

      const metrics = document.createElement("div");
      metrics.className = "radar-metrics";

      const commPill = document.createElement("span");
      commPill.className = "metric-pill comm";
      commPill.textContent = item.estimated_commission_formatted
        ? `${item.commission_pct}% (~${item.estimated_commission_formatted})`
        : `${item.commission_pct}% com.`;
      metrics.appendChild(commPill);

      if (item.price_formatted) {
        const pricePill = document.createElement("span");
        pricePill.className = "metric-pill price";
        pricePill.textContent =
          item.discount_pct > 0
            ? `${item.price_formatted} (-${item.discount_pct}%)`
            : item.price_formatted;
        metrics.appendChild(pricePill);
      }

      if (item.rating > 0) {
        const ratingPill = document.createElement("span");
        ratingPill.className = "metric-pill";
        ratingPill.textContent = `⭐ ${item.rating.toFixed(1)}`;
        metrics.appendChild(ratingPill);
      }

      const salesPill = document.createElement("span");
      salesPill.className = "metric-pill";
      salesPill.textContent = formatSalesCount(item.sales);
      metrics.appendChild(salesPill);

      body.appendChild(metrics);

      const actions = document.createElement("div");
      actions.className = "radar-actions";

      const importBtn = document.createElement("button");
      importBtn.className = "btn btn-ember btn-sm";
      importBtn.type = "button";
      importBtn.textContent = item.has_video ? "Importar pro Estúdio" : "Usar dados";
      importBtn.addEventListener("click", () => importRadarItemToStudio(item, importBtn));
      actions.appendChild(importBtn);

      const openAd = document.createElement("a");
      openAd.className = "btn btn-outline btn-sm";
      openAd.href = item.affiliate_url || item.detail_url;
      openAd.target = "_blank";
      openAd.rel = "noopener";
      openAd.textContent = "Abrir";
      actions.appendChild(openAd);

      body.appendChild(actions);
      card.appendChild(media);
      card.appendChild(body);
      radarGrid.appendChild(card);
    });
  }

  async function runRadarSearch() {
    radarSearchBtn.disabled = true;
    radarSearchBtn.textContent = "Garimpando...";
    showBox(radarStatus, "Consultando API oficial de afiliados e filtrando vídeos .mp4...", true);
    try {
      const resp = await fetch("/api/radar/search", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          source: radarSource.value,
          niche: radarNiche.value,
          keyword: radarKeyword.value.trim(),
          min_commission: Number(radarMinComm.value || 0),
          sort_by: radarSort.value,
          only_with_video: radarOnlyVideo.checked,
        }),
      });
      const data = await resp.json();
      if (!resp.ok || !data.ok) {
        throw new Error(data.error || "Falha ao consultar o Radar de Vídeos.");
      }
      renderRadarItems(data.items || []);
      const count = (data.items || []).length;
      showBox(
        radarStatus,
        `${count} produto(s) encontrado(s) (de ${data.scanned || 0} analisados). Dê play no card ou clique em "Importar pro Estúdio".`,
        true,
      );
    } catch (err) {
      radarGrid.innerHTML = "";
      showBox(radarStatus, `Erro no Radar: ${err.message}`, false);
    } finally {
      radarSearchBtn.disabled = false;
      radarSearchBtn.textContent = "Garimpar agora";
    }
  }

  function openEditModal(item) {
    editEp.value = String(item.ep);
    editModalTitle.textContent = `Editar ${item.code || `#${item.ep}`}`;
    editTitle.value = item.title || "";
    editCategory.value = item.category || "Tech";
    editPrice.value = item.price || "";
    editUrl.value = item.url || "";
    editPublishAt.value = item.publish_at ? String(item.publish_at).slice(0, 16) : "";
    editModal.classList.remove("hidden");
    editTitle.focus();
  }

  function closeEditModal() {
    editModal.classList.add("hidden");
  }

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

      const editBtn = document.createElement("button");
      editBtn.className = "btn btn-outline btn-sm";
      editBtn.type = "button";
      editBtn.textContent = "Editar";
      editBtn.addEventListener("click", () => openEditModal(item));
      actions.appendChild(editBtn);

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
      setImportedVideo("", "");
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

  closeEditBtn.addEventListener("click", closeEditModal);
  cancelEditBtn.addEventListener("click", closeEditModal);
  clearScheduleBtn.addEventListener("click", () => {
    editPublishAt.value = "";
  });
  editModal.addEventListener("click", (event) => {
    if (event.target === editModal) closeEditModal();
  });

  editForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    saveEditBtn.disabled = true;
    saveEditBtn.textContent = "Salvando...";
    try {
      const resp = await fetch("/api/update-item", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          ep: Number(editEp.value),
          title: editTitle.value.trim(),
          category: editCategory.value,
          price: editPrice.value.trim(),
          url: editUrl.value.trim(),
          publish_at: editPublishAt.value.trim(),
          auto_push: editAutoPush.checked,
        }),
      });
      const data = await resp.json();
      if (!resp.ok || !data.ok) throw new Error(data.error || "Erro ao salvar alterações.");
      if (data.state) applyState(data.state);
      closeEditModal();
      let msg = `Episódio ${data.item.code} atualizado com sucesso!`;
      if (data.git) {
        msg += `\n\nGitHub Pages (${data.git.ok ? "OK" : "Erro"}):\n${data.git.log}`;
      }
      showBox(toolLog, msg, !data.git || data.git.ok);
    } catch (err) {
      showBox(toolLog, `Erro ao editar: ${err.message}`, false);
    } finally {
      saveEditBtn.disabled = false;
      saveEditBtn.textContent = "Salvar alterações";
    }
  });

  tabStudioBtn.addEventListener("click", () => switchTab("studio"));
  tabRadarBtn.addEventListener("click", () => switchTab("radar"));
  clearImportedVideoBtn.addEventListener("click", () => setImportedVideo("", ""));
  videoFileInput.addEventListener("change", () => {
    if (videoFileInput.files && videoFileInput.files.length > 0) {
      setImportedVideo("", "");
    }
  });
  radarForm.addEventListener("submit", (event) => {
    event.preventDefault();
    runRadarSearch();
  });

  loadState();
  loadRadarStatus();
})();
