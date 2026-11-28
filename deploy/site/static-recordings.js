"use strict";

async function readJSON(url) {
  const bundle = window.TEXT2SQL_RECORDINGS;
  if (url === "/v1/demo/sessions") return bundle;
  const id = decodeURIComponent(url.split("/").pop());
  if (!Object.hasOwn(bundle.records, id)) throw new Error("Unknown recording");
  return bundle.records[id];
}
