"use strict";

const sections = [...document.querySelectorAll("[data-view]")];
const links = [...document.querySelectorAll("[data-nav]")];
const menuToggle = byId("nav-toggle");
const themeToggle = byId("theme");

function closeMenu() {
  document.body.classList.remove("menu-open");
  menuToggle.setAttribute("aria-expanded", "false");
}
function routeWorkspace(focus) {
  const url = new URL(location.href);
  const requested = url.hash.slice(1) || (url.searchParams.has("session") ? "workbench" : "overview");
  const current = links.find((link) => link.dataset.nav === requested) || links[0];
  for (const link of links) {
    if (link === current) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  for (const section of sections) {
    section.hidden = section.dataset.view !== current.dataset.nav;
    if (!section.hidden && focus) section.querySelector("h1").focus({ preventScroll: true });
  }
  byId("section-name").textContent = current.textContent.trim();
  document.title = current.textContent.trim() + " · Text-to-SQL";
  closeMenu();
  window.scrollTo(0, 0);
}
menuToggle.addEventListener("click", () => {
  const open = document.body.classList.toggle("menu-open");
  menuToggle.setAttribute("aria-expanded", String(open));
  if (open) document.querySelector("[aria-current='page']").focus();
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && document.body.classList.contains("menu-open")) {
    closeMenu();
    menuToggle.focus();
  }
});
document.addEventListener("click", (event) => {
  if (!event.target.closest(".rail, #nav-toggle")) closeMenu();
});
for (const link of links)
  link.addEventListener("click", () => {
    if (link.hash === location.hash) routeWorkspace(true);
  });
window.addEventListener("hashchange", () => routeWorkspace(true));
routeWorkspace(false);

function themeLabel() {
  themeToggle.setAttribute(
    "aria-label",
    document.documentElement.dataset.theme === "dark" ? "Switch to light theme" : "Switch to dark theme",
  );
}
themeToggle.addEventListener("click", () => {
  const theme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = theme;
  try {
    localStorage.setItem("text2sql-theme", theme);
  } catch {
    /* Session-only preference. */
  }
  themeLabel();
});
themeLabel();

const chartButtons = [...document.querySelectorAll("[data-chart]")];
for (const button of chartButtons)
  button.addEventListener("click", () => {
    for (const option of chartButtons) {
      byId("plot-" + option.dataset.chart).hidden = option !== button;
      option.setAttribute("aria-pressed", String(option === button));
    }
  });

for (const [name, columns] of Object.entries(businessSchema)) {
  const detail = element("details", undefined, "schema-table");
  const summary = element("summary");
  summary.append(element("b", name), element("span", columns.length + " columns"));
  const scroll = element("div", undefined, "table-scroll");
  scroll.tabIndex = 0;
  scroll.setAttribute("role", "region");
  scroll.setAttribute("aria-label", name + " columns and relationships");
  const rows = columns.map((column) => [
    column.name,
    column.type,
    [column.primary ? "Primary key" : "", column.references].filter(Boolean).join(" · ") || "—",
  ]);
  drawTable(scroll, ["Column", "Type", "Key or FK target"], rows);
  detail.append(summary, scroll);
  byId("directory").append(detail);
}
const directory = [...byId("directory").querySelectorAll("details")];
byId("schema-search").addEventListener("input", (event) => {
  const term = event.target.value.trim().toLowerCase();
  let count = 0;
  for (const table of directory) {
    table.hidden = !table.textContent.toLowerCase().includes(term);
    if (!table.hidden) count += 1;
  }
  text(
    "schema-count",
    count
      ? count + (count === 1 ? " table" : " tables")
      : "No matching tables. Try a table, column or relationship name.",
  );
});

for (const button of document.querySelectorAll("[data-copy]")) {
  button.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(byId(button.dataset.copy).textContent);
      text("copy-status", "SQL copied to clipboard.");
      button.lastChild.textContent = " Copied";
      setTimeout(() => {
        button.lastChild.textContent = " Copy";
      }, 1600);
    } catch {
      text("copy-status", "Clipboard unavailable. Select the SQL to copy it manually.");
    }
  });
}

const inspectorTabs = [...document.querySelectorAll(".inspector-tabs [role=tab]")];
function activateInspector(tab) {
  for (const option of inspectorTabs) {
    const selected = option === tab;
    option.setAttribute("aria-selected", String(selected));
    option.tabIndex = selected ? 0 : -1;
    byId(option.getAttribute("aria-controls")).hidden = !selected;
  }
}
for (const [index, tab] of inspectorTabs.entries()) {
  tab.addEventListener("click", () => activateInspector(tab));
  tab.addEventListener("keydown", (event) => {
    const targets = {
      ArrowRight: (index + 1) % inspectorTabs.length,
      ArrowLeft: (index + inspectorTabs.length - 1) % inspectorTabs.length,
      Home: 0,
      End: inspectorTabs.length - 1,
    };
    if (!Object.hasOwn(targets, event.key)) return;
    event.preventDefault();
    const next = inspectorTabs[targets[event.key]];
    activateInspector(next);
    next.focus();
  });
}

document.querySelector(".skip").addEventListener("click", (event) => {
  event.preventDefault();
  byId("content").focus();
});

// Session shortcuts can point back to the current URL after a mode switch.
for (const shortcut of document.querySelectorAll('a[href^="?session="]')) {
  shortcut.addEventListener("click", (event) => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    const target = new URL(shortcut.href);
    history.pushState(null, "", target);
    document.getElementById("choose-recorded")?.click();
    activateInspector(inspectorTabs[0]);
    routeWorkspace(true);
    selectSession(target.searchParams.get("session"));
  });
}
window.addEventListener("popstate", () => {
  const session = new URL(location.href).searchParams.get("session");
  if (session && location.hash === "#workbench") selectSession(session, false);
});
