"use strict";

// 读取 data/briefings.json，按日期展示简报，支持分类筛选与往期切换。
// 无构建依赖；本地用 python3 -m http.server 预览，GitHub Pages 可直接部署。

const els = {
  status: document.getElementById("status"),
  briefing: document.getElementById("briefing"),
  date: document.getElementById("briefing-date"),
  highlights: document.getElementById("highlights"),
  focusPanel: document.getElementById("focus-panel"),
  focus: document.getElementById("focus"),
  filters: document.getElementById("filters"),
  cards: document.getElementById("cards"),
  empty: document.getElementById("empty"),
  select: document.getElementById("date-select"),
  prev: document.getElementById("prev-btn"),
  next: document.getElementById("next-btn"),
};

let briefings = []; // 按日期从新到旧
let currentIndex = 0;
let currentCategory = "全部";

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function renderFilters(items) {
  const categories = ["全部", ...new Set(items.map((item) => item.category))];
  if (!categories.includes(currentCategory)) currentCategory = "全部";
  els.filters.replaceChildren(
    ...categories.map((category) => {
      const button = el("button", "", category);
      button.type = "button";
      button.setAttribute("aria-pressed", String(category === currentCategory));
      button.addEventListener("click", () => {
        currentCategory = category;
        render();
      });
      return button;
    })
  );
}

function renderCards(items) {
  const visible =
    currentCategory === "全部"
      ? items
      : items.filter((item) => item.category === currentCategory);
  els.empty.hidden = visible.length > 0;
  els.cards.replaceChildren(
    ...visible.map((item) => {
      const card = el("article", "card");
      card.append(el("span", "category", item.category));
      card.append(el("h4", "", item.title));
      card.append(el("p", "", item.summary));
      const why = el("p", "why");
      why.append(el("strong", "", "为什么重要："), document.createTextNode(item.whyItMatters));
      card.append(why);
      const link = el("a", "", "查看来源 →");
      link.href = item.sourceUrl;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      card.append(link);
      return card;
    })
  );
}

function render() {
  const briefing = briefings[currentIndex];
  if (!briefing) return;
  els.status.hidden = true;
  els.briefing.hidden = false;
  els.date.textContent = `${briefing.date} · 共 ${briefing.items.length} 条`;
  els.highlights.textContent = briefing.highlights;
  els.focusPanel.hidden = !briefing.focus;
  els.focus.textContent = briefing.focus || "";
  els.select.value = briefing.date;
  els.prev.disabled = currentIndex >= briefings.length - 1;
  els.next.disabled = currentIndex <= 0;
  renderFilters(briefing.items);
  renderCards(briefing.items);
}

async function init() {
  try {
    const response = await fetch("data/briefings.json");
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const store = await response.json();
    briefings = (store.briefings || [])
      .filter((b) => b && b.date && Array.isArray(b.items))
      .sort((a, b) => b.date.localeCompare(a.date));
    if (!briefings.length) {
      els.status.textContent = "暂无简报数据。";
      return;
    }
    els.select.replaceChildren(
      ...briefings.map((b) => {
        const option = el("option", "", `${b.date}（${b.items.length} 条）`);
        option.value = b.date;
        return option;
      })
    );
    els.select.addEventListener("change", () => {
      currentIndex = briefings.findIndex((b) => b.date === els.select.value);
      currentCategory = "全部";
      render();
    });
    els.prev.addEventListener("click", () => {
      if (currentIndex < briefings.length - 1) currentIndex += 1;
      currentCategory = "全部";
      render();
    });
    els.next.addEventListener("click", () => {
      if (currentIndex > 0) currentIndex -= 1;
      currentCategory = "全部";
      render();
    });
    render();
  } catch (error) {
    els.status.textContent =
      "加载简报失败。请通过本地服务器或 GitHub Pages 打开本页（直接双击 index.html 时浏览器会拦截读取 JSON）。";
    console.error(error);
  }
}

init();
