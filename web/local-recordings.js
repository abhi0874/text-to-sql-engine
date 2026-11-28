"use strict";

async function readJSON(url) {
  const response = await fetch(url, { credentials: "same-origin", cache: "no-store" });
  if (!response.ok) throw new Error("Recording unavailable");
  return response.json();
}
