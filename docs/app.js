(function () {
  const grid = document.getElementById("grid");
  const emptyState = document.getElementById("emptyState");
  const searchInput = document.getElementById("searchInput");
  const chipsContainer = document.getElementById("categoryChips");

  let allItems = [];
  let activeCategory = "all";
  const urlParams = new URLSearchParams(window.location.search);
  const highlightedEpRaw = (urlParams.get("ep") || window.location.hash || "").replace(/\D/g, "");
  const highlightedEp = highlightedEpRaw ? parseInt(highlightedEpRaw, 10) : null;

  function isReleased(item) {
    if (!item.publish_at) return true;
    const timestamp = Date.parse(item.publish_at);
    if (Number.isNaN(timestamp)) return true;
    return timestamp <= Date.now();
  }

  function normalize(text) {
    return String(text || "")
      .toLowerCase()
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "");
  }

  function buildCard(item, isFeatured) {
    const card = document.createElement("article");
    card.className = isFeatured ? "card card-featured" : "card";

    if (item.cover) {
      const img = document.createElement("img");
      img.className = "card-cover";
      img.src = item.cover;
      img.alt = item.title || item.code || "Achado do Corvo";
      img.loading = "lazy";
      card.appendChild(img);
    }

    const body = document.createElement("div");
    body.className = "card-body";

    const meta = document.createElement("div");
    meta.className = "card-meta";

    const epBadge = document.createElement("span");
    epBadge.className = "badge-ep";
    epBadge.textContent = item.code || `#${item.ep}`;

    const catBadge = document.createElement("span");
    catBadge.className = "badge-cat";
    catBadge.textContent = item.category || "Achado";

    meta.appendChild(epBadge);
    meta.appendChild(catBadge);
    body.appendChild(meta);

    const title = document.createElement("h2");
    title.className = "card-title";
    title.textContent = item.title || "Oferta do Corvo";
    body.appendChild(title);

    if (item.price) {
      const price = document.createElement("p");
      price.className = "card-price";
      price.textContent = item.price;
      body.appendChild(price);
    }

    const link = document.createElement("a");
    link.className = "btn btn-ember";
    link.href = item.url || "#";
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.textContent = "Ver oferta na loja";
    body.appendChild(link);

    card.appendChild(body);
    return card;
  }

  function syncCategoryChips() {
    const releasedCategories = new Set(
      allItems
        .filter(isReleased)
        .map((item) => item.category)
        .filter(Boolean)
    );
    const existingCats = new Set();
    chipsContainer.querySelectorAll("button[data-category]").forEach((chip) => {
      const cat = chip.dataset.category || "all";
      existingCats.add(cat);
      if (cat === "all") return;
      const hasItems = releasedCategories.has(cat);
      chip.hidden = !hasItems;
      chip.classList.toggle("hidden", !hasItems);
    });
    releasedCategories.forEach((cat) => {
      if (existingCats.has(cat)) return;
      const btn = document.createElement("button");
      btn.className = "chip";
      btn.dataset.category = cat;
      btn.type = "button";
      btn.textContent = cat;
      chipsContainer.appendChild(btn);
    });
    if (activeCategory !== "all" && !releasedCategories.has(activeCategory)) {
      activeCategory = "all";
      chipsContainer.querySelectorAll(".chip").forEach((chip) => {
        chip.classList.toggle("active", (chip.dataset.category || "all") === "all");
      });
    }
  }

  function render() {
    syncCategoryChips();
    const query = normalize(searchInput.value.trim());
    const visible = allItems.filter((item) => {
      if (!isReleased(item)) return false;
      if (activeCategory !== "all" && item.category !== activeCategory) return false;
      if (!query) return true;
      const hay = normalize(`${item.code} ${item.ep} ${item.title} ${item.category}`);
      return hay.includes(query);
    });

    grid.innerHTML = "";
    const ordered = [...visible];
    if (highlightedEp !== null) {
      ordered.sort((a, b) => {
        const aHit = Number(a.ep) === highlightedEp ? 1 : 0;
        const bHit = Number(b.ep) === highlightedEp ? 1 : 0;
        return bHit - aHit;
      });
    }
    ordered.forEach((item) => {
      const isFeatured = highlightedEp !== null && Number(item.ep) === highlightedEp;
      grid.appendChild(buildCard(item, isFeatured));
    });
    emptyState.classList.toggle("hidden", ordered.length > 0);
  }

  chipsContainer.addEventListener("click", (event) => {
    const btn = event.target.closest("button[data-category]");
    if (!btn) return;
    activeCategory = btn.dataset.category || "all";
    chipsContainer.querySelectorAll(".chip").forEach((chip) => {
      chip.classList.toggle("active", chip === btn);
    });
    render();
  });

  searchInput.addEventListener("input", render);

  fetch("links.json", { cache: "no-store" })
    .then((res) => (res.ok ? res.json() : { items: [] }))
    .then((data) => {
      allItems = Array.isArray(data.items) ? data.items : [];
      render();
    })
    .catch(() => {
      allItems = [];
      render();
    });
})();
