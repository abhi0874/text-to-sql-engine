"use strict";
// The only browser preference we retain is the workspace color scheme.
try {
  if (localStorage.getItem("text2sql-theme") === "dark") {
    document.documentElement.dataset.theme = "dark";
  }
} catch {
  /* Storage may be unavailable in private browsing. */
}
