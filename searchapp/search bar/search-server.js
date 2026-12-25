const express = require("express");
const cheerio = require("cheerio");
const fs = require("node:fs/promises");
const path = require("node:path");

const app = express();
const HTML_ROOT = path.resolve(process.env.HTML_ROOT || "./public");
const PORT = process.env.PORT || 3000;

const MAX_RESULTS = 30;
const MAX_FILES = 10_000;
const MAX_QUERY_LENGTH = 200;

async function findHtmlFiles(directory) {
  const files = [];
  const entries = await fs.readdir(directory, { withFileTypes: true });

  for (const entry of entries) {
    const fullPath = path.join(directory, entry.name);

    // Do not follow symlinks outside the configured site directory.
    if (entry.isSymbolicLink()) continue;

    if (entry.isDirectory()) {
      files.push(...await findHtmlFiles(fullPath));
    } else if (entry.isFile() && /\.html?$/i.test(entry.name)) {
      files.push(fullPath);
      if (files.length >= MAX_FILES) return files;
    }
  }

  return files;
}

function makeExcerpt(text, query, context = 90) {
  const index = text.toLowerCase().indexOf(query.toLowerCase());
  if (index < 0) return "";

  const start = Math.max(0, index - context);
  const end = Math.min(text.length, index + query.length + context);

  return `${start > 0 ? "…" : ""}${text.slice(start, end).trim()}${end < text.length ? "…" : ""}`;
}

app.get("/api/search", async (req, res) => {
  const query = String(req.query.q || "").trim().slice(0, MAX_QUERY_LENGTH);

  if (query.length < 2) {
    return res.json({ results: [] });
  }

  try {
    const files = await findHtmlFiles(HTML_ROOT);
    const results = [];

    for (const file of files) {
      const html = await fs.readFile(file, "utf8");
      const $ = cheerio.load(html);

      $("script, style, noscript, template").remove();

      const title = $("title").first().text().trim() || path.basename(file);
      const text = $("body").text().replace(/\s+/g, " ").trim();
      const excerpt = makeExcerpt(text, query);

      if (!excerpt) continue;

      const relativePath = path.relative(HTML_ROOT, file).split(path.sep).join("/");
      const pageUrl = "/" + relativePath;

      results.push({ title, url: pageUrl, excerpt });
      if (results.length >= MAX_RESULTS) break;
    }

    res.json({ results });
  } catch (error) {
    console.error("Search failed:", error);
    res.status(500).json({ error: "Search is temporarily unavailable." });
  }
});

app.listen(PORT, () => {
  console.log(`Search API listening on port ${PORT}`);
});
