// New River Genealogy site search: fuzzy, variant-tolerant search API.
//
// Routes (both serve the same handler, so the app works whether the host mounts
// it at the site root or under /searchapi):
//   GET /api/search?q=...            GET /searchapi/api/search?q=...
//   GET /api/status                  GET /searchapi/api/status
//   GET /api/rebuild?token=SECRET    GET /searchapi/api/rebuild?token=SECRET
//
// Response: { results: [{ title, url, excerpt, highlights, matchedVariants }],
//             query, mode, total }
// title, url and excerpt are always present (backward compatible).
//
// Requires Node 14 or newer. CommonJS.

"use strict";

const express = require("express");
const cheerio = require("cheerio");
const MiniSearch = require("minisearch");
const fs = require("fs");
const fsp = fs.promises;
const path = require("path");
const crypto = require("crypto");
const { doubleMetaphone } = require("./double-metaphone");

const app = express();
const HTML_ROOT = path.resolve(process.env.HTML_ROOT || "/home/newrgagy/public_html");
const PORT = process.env.PORT || 3000;

const MAX_RESULTS = 30;
const MAX_FILES = 10000;
const MAX_QUERY_LENGTH = 200;
const MAX_QUERY_TERMS = 12;
const MAX_FILE_BYTES = 5 * 1024 * 1024;

// How often to check whether any page changed (seconds). 0 turns checks off.
// Capped at 300 seconds (5 minutes).
const CHECK_SECONDS = Math.min(
  300,
  Math.max(0, Number(process.env.SEARCH_CHECK_SECONDS === undefined ? 300 : process.env.SEARCH_CHECK_SECONDS) || 0)
);
const REBUILD_TOKEN = process.env.SEARCH_REBUILD_TOKEN || "";

// Folders that never hold public page content.
const SKIP_DIRS = new Set([
  "searchapp", "node_modules", "images", "fonts", "downloads", "tools",
  "cgi-bin", "tmp", "logs", "vendor"
]);
// Pages that are not useful search results.
const SKIP_FILES = new Set(["search.html", "confirmation.html"]);
// Files that are part of the search app's own folder but are not content.
const SKIP_NAMES = new Set(["file.html"]);

const VARIANTS_FILE = process.env.SEARCH_VARIANTS || path.join(__dirname, "variants.json");
const COMMON_WORDS_FILE = path.join(__dirname, "common-words.txt");

// Ordinary English words (generated from the site's own text: words that usually
// appear in lowercase). Phonetic and typo matching never treat these as
// alternative spellings of a name, which keeps "Mary" from matching "more".
let commonWords = new Set();
function loadCommonWords() {
  try {
    const text = fs.readFileSync(COMMON_WORDS_FILE, "utf8");
    commonWords = new Set(text.split(/\s+/).filter(function (w) { return w && w.charAt(0) !== "#"; }));
  } catch (e) {
    commonWords = new Set();
  }
}
loadCommonWords();

// ---------------------------------------------------------------------------
// Normalization and tokenization
// ---------------------------------------------------------------------------

// Matches words, keeping inner apostrophes (O'Dell, Walker's) inside the word.
const WORD_RE = /[0-9A-Za-z\u00C0-\u024F\u1E9E\u017F]+(?:['\u2019\u02BC][0-9A-Za-z\u00C0-\u024F\u1E9E\u017F]+)*/g;

function stripAccents(s) {
  return s.normalize("NFD").replace(/[\u0300-\u036f]/g, "");
}

// Normalize one word: lowercase, no accents, no apostrophes, long s to s,
// Mac- spelled Mc-, St./Ste./Saint spelled saint.
function normalizeWord(word) {
  let w = stripAccents(String(word).replace(/\u017F/g, "s")).toLowerCase();
  // Possessives: "Ingles's" and "Ingles'" count as "Ingles".
  w = w.replace(/['\u2019\u02BC]s$/, "").replace(/s['\u2019\u02BC]$/, "s");
  w = w.replace(/['\u2019\u02BC]/g, "");
  w = w.replace(/[^0-9a-z]/g, "");
  if (!w) return "";
  // MacDonald -> mcdonald, but keep Mack, Macon, Macomb as they are.
  if (/^mac[a-z]{3,}$/.test(w) && !/^mack/.test(w) && w !== "macon" && w !== "macomb") {
    w = "mc" + w.slice(3);
  }
  if (w === "st" || w === "ste" || w === "saint" || w === "sainte") w = "saint";
  return w;
}

// Split text into words with their positions in the text.
function splitWords(text) {
  const out = [];
  WORD_RE.lastIndex = 0;
  let m;
  while ((m = WORD_RE.exec(text)) !== null) {
    out.push({ raw: m[0], start: m.index, end: m.index + m[0].length });
  }
  return out;
}

function tokenizeNormalized(text) {
  const words = splitWords(text);
  const out = [];
  for (let i = 0; i < words.length; i++) {
    const n = normalizeWord(words[i].raw);
    if (n) out.push(n);
  }
  return out;
}

// ---------------------------------------------------------------------------
// Phonetic codes
// ---------------------------------------------------------------------------

const SOUNDEX_MAP = {
  b: "1", f: "1", p: "1", v: "1",
  c: "2", g: "2", j: "2", k: "2", q: "2", s: "2", x: "2", z: "2",
  d: "3", t: "3",
  l: "4",
  m: "5", n: "5",
  r: "6"
};

// American Soundex.
function soundex(word) {
  const w = word.toLowerCase().replace(/[^a-z]/g, "");
  if (!w) return "";
  let code = w[0].toUpperCase();
  let prev = SOUNDEX_MAP[w[0]] || "";
  for (let i = 1; i < w.length && code.length < 4; i++) {
    const c = w[i];
    if (c === "h" || c === "w") continue; // ignored, and do not separate doubles
    const d = SOUNDEX_MAP[c] || "";
    if (d && d !== prev) code += d;
    prev = d; // vowels reset, so the same code can appear twice
  }
  while (code.length < 4) code += "0";
  return code;
}

function isPhoneticWord(term) {
  return term.length >= 3 && /^[a-z]+$/.test(term);
}

// Phonetic keys for a normalized word: "s:" + Soundex and "m:" + each
// Double Metaphone code. Empty for short or non-alphabetic words.
function phoneticKeys(term) {
  if (!isPhoneticWord(term)) return [];
  const keys = [];
  const sx = soundex(term);
  if (sx) keys.push("s:" + sx);
  let dm = [];
  try {
    dm = doubleMetaphone(term) || [];
  } catch (e) {
    dm = [];
  }
  for (let i = 0; i < dm.length; i++) {
    const k = "m:" + dm[i];
    if (dm[i] && keys.indexOf(k) === -1) keys.push(k);
  }
  return keys;
}

// ---------------------------------------------------------------------------
// Variant list
// ---------------------------------------------------------------------------

// variants: { groups: [[...]], map: Map(term -> [group indexes]), mtime }
let variants = { groups: [], map: new Map(), mtime: 0 };

function loadVariants() {
  let groups = [];
  let mtime = 0;
  try {
    mtime = fs.statSync(VARIANTS_FILE).mtimeMs;
    const parsed = JSON.parse(fs.readFileSync(VARIANTS_FILE, "utf8"));
    const list = Array.isArray(parsed) ? parsed : parsed && parsed.groups;
    if (Array.isArray(list)) groups = list;
  } catch (e) {
    if (e.code !== "ENOENT") console.error("Could not read variants file:", e.message);
  }
  const normGroups = [];
  const map = new Map();
  for (let g = 0; g < groups.length; g++) {
    if (!Array.isArray(groups[g])) continue;
    const idx = normGroups.length;
    const members = [];
    for (let j = 0; j < groups[g].length; j++) {
      const n = normalizeWord(String(groups[g][j]));
      if (n && members.indexOf(n) === -1) members.push(n);
    }
    if (members.length < 2) continue;
    normGroups.push(members);
    for (let j = 0; j < members.length; j++) {
      const arr = map.get(members[j]) || [];
      if (arr.indexOf(idx) === -1) arr.push(idx);
      map.set(members[j], arr);
    }
  }
  variants = { groups: normGroups, map: map, mtime: mtime };
}

function variantKeys(term) {
  const ids = variants.map.get(term) || [];
  return ids.map(function (i) { return "v:" + i; });
}

// ---------------------------------------------------------------------------
// Crawling and indexing
// ---------------------------------------------------------------------------

const SKIP_TAGS = { script: 1, style: 1, noscript: 1, template: 1, svg: 1, select: 1, button: 1, textarea: 1 };
const BLOCK_TAGS = {
  address: 1, article: 1, aside: 1, blockquote: 1, br: 1, center: 1, dd: 1, div: 1, dl: 1, dt: 1,
  fieldset: 1, figcaption: 1, figure: 1, footer: 1, form: 1, h1: 1, h2: 1, h3: 1, h4: 1, h5: 1,
  h6: 1, header: 1, hr: 1, li: 1, main: 1, nav: 1, ol: 1, p: 1, pre: 1, section: 1, table: 1,
  tbody: 1, td: 1, tfoot: 1, th: 1, thead: 1, tr: 1, ul: 1
};

// Collect visible text, adding spaces around block elements and line breaks
// between blocks so words never run together.
function collectText(node, parts) {
  if (!node) return;
  if (node.type === "text") {
    parts.push(node.data);
    return;
  }
  const name = node.name;
  if (name && SKIP_TAGS[name]) return;
  const block = name && BLOCK_TAGS[name];
  if (block) parts.push("\n");
  const kids = node.children || [];
  for (let i = 0; i < kids.length; i++) collectText(kids[i], parts);
  if (block) parts.push("\n");
}

function cleanLines(parts) {
  return parts
    .join("")
    .replace(/\u00a0/g, " ")
    .split("\n")
    .map(function (line) { return line.replace(/\s+/g, " ").trim(); })
    .filter(function (line) { return line.length > 0; })
    .join("\n");
}

async function findHtmlFiles(directory, files) {
  files = files || [];
  let entries;
  try {
    entries = await fsp.readdir(directory, { withFileTypes: true });
  } catch (e) {
    return files;
  }
  entries.sort(function (a, b) { return a.name < b.name ? -1 : a.name > b.name ? 1 : 0; });
  for (let i = 0; i < entries.length; i++) {
    const entry = entries[i];
    const fullPath = path.join(directory, entry.name);
    // Do not follow symlinks, so nothing outside the site directory is read.
    if (entry.isSymbolicLink()) continue;
    if (entry.isDirectory()) {
      if (SKIP_DIRS.has(entry.name) || entry.name.charAt(0) === ".") continue;
      await findHtmlFiles(fullPath, files);
    } else if (entry.isFile() && /\.html?$/i.test(entry.name)) {
      const rel = path.relative(HTML_ROOT, fullPath).split(path.sep).join("/");
      if (SKIP_FILES.has(rel) || SKIP_NAMES.has(entry.name)) continue;
      files.push(fullPath);
      if (files.length >= MAX_FILES) return files;
    }
  }
  return files;
}

async function fileSignature(files) {
  const parts = [];
  for (let i = 0; i < files.length; i++) {
    try {
      const st = await fsp.stat(files[i]);
      parts.push(files[i] + "|" + st.mtimeMs + "|" + st.size);
    } catch (e) {
      parts.push(files[i] + "|missing");
    }
  }
  let vmtime = 0;
  try { vmtime = fs.statSync(VARIANTS_FILE).mtimeMs; } catch (e) { vmtime = 0; }
  parts.push("variants|" + vmtime);
  return crypto.createHash("sha1").update(parts.join("\n")).digest("hex");
}

function extractPage(html, file) {
  const $ = cheerio.load(html);
  const title = $("title").first().text().replace(/\s+/g, " ").trim() || path.basename(file);
  const headingParts = [];
  $("h1, h2, h3").each(function (_, el) {
    collectText(el, headingParts);
    headingParts.push("\n");
  });
  const bodyParts = [];
  const body = $("body").get(0);
  collectText(body || $.root().get(0), bodyParts);
  return {
    title: title,
    headings: cleanLines(headingParts),
    body: cleanLines(bodyParts)
  };
}

// The current index. Replaced as a whole after each rebuild.
let current = null;
let signature = "";
let building = null;
let lastBuild = null;

function makeMiniSearch() {
  return new MiniSearch({
    idField: "id",
    fields: ["title", "headings", "body", "phon", "phonHead", "phonTitle", "vars", "varsHead", "varsTitle"],
    tokenize: function (text) { return text.split(/\s+/).filter(Boolean); },
    processTerm: function (t) { return t.toLowerCase(); }
  });
}

function buildDocFields(page) {
  const fields = { title: [], headings: [], body: [], phonTitle: [], phonHead: [], phon: [], varsTitle: [], varsHead: [], vars: [] };
  const areas = [["title", "phonTitle", "varsTitle"], ["headings", "phonHead", "varsHead"], ["body", "phon", "vars"]];
  for (let a = 0; a < areas.length; a++) {
    const terms = tokenizeNormalized(page[areas[a][0]]);
    const phonSeen = new Set();
    const varSeen = new Set();
    for (let i = 0; i < terms.length; i++) {
      const t = terms[i];
      fields[areas[a][0]].push(t);
      const pk = phoneticKeys(t);
      for (let k = 0; k < pk.length; k++) {
        if (!phonSeen.has(pk[k])) { phonSeen.add(pk[k]); fields[areas[a][1]].push(pk[k]); }
      }
      const vk = variantKeys(t);
      for (let k = 0; k < vk.length; k++) {
        if (!varSeen.has(vk[k])) { varSeen.add(vk[k]); fields[areas[a][2]].push(vk[k]); }
      }
    }
  }
  const out = {};
  Object.keys(fields).forEach(function (k) { out[k] = fields[k].join(" "); });
  return out;
}

async function buildIndex() {
  const started = Date.now();
  loadVariants();
  const files = await findHtmlFiles(HTML_ROOT);
  const sig = await fileSignature(files);
  const mini = makeMiniSearch();
  const docs = [];
  for (let i = 0; i < files.length; i++) {
    const file = files[i];
    try {
      const st = await fsp.stat(file);
      if (st.size > MAX_FILE_BYTES) continue;
      const html = await fsp.readFile(file, "utf8");
      const page = extractPage(html, file);
      const rel = path.relative(HTML_ROOT, file).split(path.sep).join("/");
      const id = docs.length;
      const doc = buildDocFields(page);
      doc.id = id;
      mini.add(doc);
      docs.push({
        id: id,
        title: page.title,
        url: "/" + rel,
        body: page.body,
        headings: page.headings,
        slug: normalizeWord(path.basename(rel).replace(/\.html?$/i, ""))
      });
    } catch (e) {
      console.error("Skipping " + file + ": " + e.message);
    }
  }
  current = { mini: mini, docs: docs, builtAt: new Date(), buildMs: Date.now() - started };
  signature = sig;
  lastBuild = current.builtAt;
  console.log("Search index built: " + docs.length + " pages in " + current.buildMs + " ms");
  return current;
}

function rebuild() {
  if (!building) {
    building = buildIndex().then(
      function (idx) { building = null; return idx; },
      function (err) { building = null; throw err; }
    );
  }
  return building;
}

async function ensureIndex() {
  if (current) return current;
  return rebuild();
}

// Periodically compare file lists, modification times and sizes; rebuild if
// anything changed. Cheap: it only stats files, it does not read them.
let checking = false;
async function checkForChanges() {
  if (checking || building) return;
  checking = true;
  try {
    const files = await findHtmlFiles(HTML_ROOT);
    const sig = await fileSignature(files);
    if (sig !== signature) await rebuild();
  } catch (e) {
    console.error("Index check failed:", e.message);
  } finally {
    checking = false;
  }
}

// ---------------------------------------------------------------------------
// Querying
// ---------------------------------------------------------------------------

// Match tiers, best first.
const TIER = { exact: 0, prefix: 0, variant: 1, phonetic: 2, fuzzy: 3 };
const TIER_WEIGHT = { exact: 1, variant: 0.85, phonetic: 0.6, fuzzy: 0.45, prefix: 0.9 };
const AREA_WEIGHT = { title: 6, headings: 2.5, body: 1 };

function fuzzyDistance(term) {
  if (term.length >= 8) return 2;
  if (term.length >= 4) return 1;
  return 0;
}

function levenshtein(a, b, max) {
  if (Math.abs(a.length - b.length) > max) return max + 1;
  let prev = [];
  for (let j = 0; j <= b.length; j++) prev[j] = j;
  for (let i = 1; i <= a.length; i++) {
    const cur = [i];
    let rowMin = i;
    for (let j = 1; j <= b.length; j++) {
      const cost = a[i - 1] === b[j - 1] ? 0 : 1;
      cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost);
      if (cur[j] < rowMin) rowMin = cur[j];
    }
    if (rowMin > max) return max + 1;
    prev = cur;
  }
  return prev[b.length];
}

function areaOfField(field) {
  if (/title$/i.test(field)) return "title";
  if (/head$/i.test(field)) return "headings";
  return "body";
}

// For one query term, find every index term that matches it and how.
// Returns Map(indexTerm -> tier).
function expansionsFor(mini, term, isLast) {
  const found = new Map();
  function note(indexTerm, tier) {
    const prev = found.get(indexTerm);
    if (prev === undefined || TIER[tier] < TIER[prev]) found.set(indexTerm, tier);
  }

  // Exact.
  const exact = mini.search(term, { fields: ["title", "headings", "body"], prefix: false, fuzzy: false });
  if (exact.length) note(term, "exact");

  // Variant list.
  const vkeys = variantKeys(term);
  for (let i = 0; i < vkeys.length; i++) {
    const res = mini.search(vkeys[i], { fields: ["vars", "varsHead", "varsTitle"], prefix: false, fuzzy: false });
    if (!res.length) continue;
    const ids = variants.map.get(term) || [];
    for (let g = 0; g < ids.length; g++) {
      if ("v:" + ids[g] !== vkeys[i]) continue;
      const members = variants.groups[ids[g]];
      for (let m = 0; m < members.length; m++) {
        if (members[m] !== term) note(members[m], "variant");
      }
    }
  }

  // Phonetic.
  const pkeys = phoneticKeys(term);
  for (let i = 0; i < pkeys.length; i++) {
    const res = mini.search(pkeys[i], { fields: ["phon", "phonHead", "phonTitle"], prefix: false, fuzzy: false });
    for (let r = 0; r < res.length; r++) {
      // Collect the page words that carry this code, from the stored page text later.
      phoneticDocs.add(res[r].id);
    }
    if (res.length) phoneticKeyDocs.set(pkeys[i], res.map(function (x) { return x.id; }));
  }

  // Fuzzy and prefix through MiniSearch.
  const fd = fuzzyDistance(term);
  if (fd > 0 || (isLast && term.length >= 2)) {
    const res = mini.search(term, {
      fields: ["title", "headings", "body"],
      prefix: isLast && term.length >= 2,
      fuzzy: fd > 0 ? fd : false,
      maxFuzzy: 2
    });
    for (let r = 0; r < res.length; r++) {
      const matched = res[r].terms || [];
      for (let m = 0; m < matched.length; m++) {
        const it = matched[m];
        if (it === term) continue;
        if (isLast && it.length > term.length && it.indexOf(term) === 0) {
          note(it, "prefix");
        } else if (fd > 0) {
          const d = levenshtein(term, it, fd);
          // Do not let fuzzy matching turn a short word into an unrelated one
          // that merely shares letters; require the same first letter.
          if (d > 0 && d <= fd && it.charAt(0) === term.charAt(0) && !commonWords.has(it)) note(it, "fuzzy");
        }
      }
    }
  }
  return found;
}

// Filled during expansionsFor; reset per query.
let phoneticDocs = new Set();
let phoneticKeyDocs = new Map();

// Work out, for each page, how each query term matched.
function runQuery(idx, terms) {
  const mini = idx.mini;
  phoneticDocs = new Set();
  phoneticKeyDocs = new Map();

  const perTerm = [];
  for (let q = 0; q < terms.length; q++) {
    const term = terms[q];
    const isLast = q === terms.length - 1;
    const expansions = expansionsFor(mini, term, isLast);
    // docId -> { tier, area, forms:Set }
    const hits = new Map();

    function addHit(docId, tier, area, form) {
      let h = hits.get(docId);
      if (!h) { h = { tier: tier, area: area, forms: new Set(), exact: false }; hits.set(docId, h); }
      if (tier === "exact" && form === term) h.exact = true;
      if (TIER[tier] < TIER[h.tier]) h.tier = tier;
      if (AREA_WEIGHT[area] > AREA_WEIGHT[h.area]) h.area = area;
      if (form) h.forms.add(form);
    }

    expansions.forEach(function (tier, indexTerm) {
      const res = mini.search(indexTerm, { fields: ["title", "headings", "body"], prefix: false, fuzzy: false });
      for (let r = 0; r < res.length; r++) {
        const fields = res[r].match[indexTerm] || [];
        let area = "body";
        for (let f = 0; f < fields.length; f++) {
          const a = areaOfField(fields[f]);
          if (AREA_WEIGHT[a] > AREA_WEIGHT[area]) area = a;
        }
        if (!fields.length) area = "body";
        addHit(res[r].id, tier, area, indexTerm);
      }
    });

    // Phonetic matches: find which words on each candidate page carry the code.
    // A page word counts only if it passes phoneticAcceptable().
    const allowPhonetic = isPhoneticWord(term) && !commonWords.has(term);
    const pkeys = phoneticKeys(term);
    for (let i = 0; i < pkeys.length; i++) {
      const ids = phoneticKeyDocs.get(pkeys[i]);
      if (!ids) continue;
      const res = mini.search(pkeys[i], { fields: ["phon", "phonHead", "phonTitle"], prefix: false, fuzzy: false });
      for (let r = 0; r < res.length; r++) {
        const doc = idx.docs[res[r].id];
        if (!doc) continue;
        const fields = res[r].match[pkeys[i]] || [];
        const words = pageWordSet(doc);
        words.forEach(function (w) {
          if (!allowPhonetic || !phoneticAcceptable(term, w)) return;
          if (phoneticKeys(w).indexOf(pkeys[i]) !== -1) {
            // Area: title if in title, headings if in headings, else body.
            let area = "body";
            if (fields.indexOf("phonTitle") !== -1 && tokenizeNormalized(doc.title).indexOf(w) !== -1) area = "title";
            else if (fields.indexOf("phonHead") !== -1 && tokenizeNormalized(doc.headings).indexOf(w) !== -1) area = "headings";
            addHit(doc.id, "phonetic", area, w);
          }
        });
      }
    }

    perTerm.push(hits);
  }
  return perTerm;
}

// Phonetic matching is deliberately strict so it does not flood results:
// the page word must start with the same letter, be close in length, be within
// 3 edits (so Pauley and Polly, 3 edits apart, still meet), share the Soundex
// code or a Double Metaphone code, and not be an ordinary English word.
function phoneticAcceptable(term, w) {
  if (w === term || !isPhoneticWord(w)) return false;
  if (w.charAt(0) !== term.charAt(0)) return false;
  if (commonWords.has(w)) return false;
  if (Math.abs(w.length - term.length) > 2) return false;
  if (levenshtein(term, w, 3) > 3) return false;
  const a = phoneticKeys(term);
  const b = phoneticKeys(w);
  for (let i = 0; i < a.length; i++) if (b.indexOf(a[i]) !== -1) return true;
  return false;
}

const wordSetCache = new WeakMap();
function pageWordSet(doc) {
  let s = wordSetCache.get(doc);
  if (!s) {
    s = new Set(tokenizeNormalized(doc.title + "\n" + doc.body));
    wordSetCache.set(doc, s);
  }
  return s;
}

function searchIndex(idx, query) {
  let terms = tokenizeNormalized(query);
  // Drop duplicate terms, keep order.
  terms = terms.filter(function (t, i) { return terms.indexOf(t) === i; }).slice(0, MAX_QUERY_TERMS);
  if (!terms.length) return { results: [], mode: "none", terms: terms };

  const perTerm = runQuery(idx, terms);

  function combine(requireAll) {
    const out = [];
    const candidates = new Set();
    perTerm.forEach(function (hits) { hits.forEach(function (_, id) { candidates.add(id); }); });
    candidates.forEach(function (id) {
      let matchedCount = 0;
      let worstTier = 0;
      let score = 0;
      const forms = new Set();
      const altForms = new Set();
      let titleHit = false;
      let slugHit = false;
      const slug = idx.docs[id].slug || [];
      for (let q = 0; q < perTerm.length; q++) {
        const h = perTerm[q].get(id);
        if (!h) continue;
        matchedCount++;
        if (TIER[h.tier] > worstTier) worstTier = TIER[h.tier];
        score += TIER_WEIGHT[h.tier] * AREA_WEIGHT[h.area];
        if (h.area === "title") titleHit = true;
        h.forms.forEach(function (f) {
          forms.add(f);
          // Spellings other than the query term, only for terms the page does
          // not already contain exactly.
          if (!h.exact && f !== terms[q]) altForms.add(f);
        });
        if (slug === terms[q]) slugHit = true;
      }
      if (requireAll && matchedCount < perTerm.length) return;
      if (!matchedCount) return;
      // A page named after the search term, such as families/draper.html for
      // "Draper", gets a boost on top of its title match.
      if (slugHit) score += 3;
      out.push({ id: id, matchedCount: matchedCount, worstTier: worstTier, score: score, forms: forms, altForms: altForms, titleHit: titleHit });
    });
    return out;
  }

  let mode = "and";
  let combined = combine(true);
  if (!combined.length && terms.length > 1) {
    mode = "or";
    combined = combine(false);
  }
  if (!combined.length) mode = "none";

  combined.sort(function (a, b) {
    if (b.matchedCount !== a.matchedCount) return b.matchedCount - a.matchedCount;
    // Exact matches, then variant-list, phonetic, fuzzy and prefix matches.
    if (a.worstTier !== b.worstTier) return a.worstTier - b.worstTier;
    // Within a tier, the score rewards title matches most, then headings.
    if (b.score !== a.score) return b.score - a.score;
    if (a.titleHit !== b.titleHit) return a.titleHit ? -1 : 1;
    return idx.docs[a.id].url < idx.docs[b.id].url ? -1 : 1;
  });

  const total = combined.length;
  const results = combined.slice(0, MAX_RESULTS).map(function (c) {
    return formatResult(idx.docs[c.id], c, terms, query);
  });
  return { results: results, mode: mode, terms: terms, total: total };
}

// Map normalized forms back to the words as written on the page.
function formatResult(doc, c, terms, query) {
  const forms = c.forms; // normalized page words that matched
  const termSet = new Set(terms);
  const highlights = [];
  const highlightSeen = new Set();
  const matchedVariants = [];
  const variantSeen = new Set();

  const pieces = [
    { text: doc.title, inBody: false },
    { text: doc.body, inBody: true }
  ];
  let excerptPos = -1;
  let excerptLen = 0;
  const bodyWords = splitWords(doc.body);

  for (let p = 0; p < pieces.length; p++) {
    const words = p === 0 ? splitWords(pieces[p].text) : bodyWords;
    for (let i = 0; i < words.length; i++) {
      const raw = words[i].raw;
      const n = normalizeWord(raw);
      if (!n || !forms.has(n)) continue;
      const key = raw.toLowerCase();
      if (!highlightSeen.has(key)) { highlightSeen.add(key); highlights.push(raw); }
      if (c.altForms && c.altForms.has(n) && !termSet.has(n) && !variantSeen.has(n)) {
        variantSeen.add(n);
        matchedVariants.push(raw);
      }
      if (p === 1 && excerptPos === -1) {
        excerptPos = words[i].start;
        excerptLen = raw.length;
      }
    }
  }

  // Whole-phrase bonus for the excerpt: prefer the literal phrase if present.
  const phrase = query.trim().toLowerCase();
  if (phrase.indexOf(" ") !== -1) {
    const at = doc.body.toLowerCase().indexOf(phrase);
    if (at !== -1) { excerptPos = at; excerptLen = phrase.length; }
  }

  const excerpt = makeExcerpt(doc.body, excerptPos, excerptLen);
  const result = { title: doc.title, url: doc.url, excerpt: excerpt, highlights: highlights.slice(0, 20) };
  if (matchedVariants.length) result.matchedVariants = matchedVariants.slice(0, 8);
  return result;
}

function makeExcerpt(text, index, length, context) {
  context = context || 90;
  const flat = text.replace(/\n/g, " ");
  if (index < 0) {
    const head = flat.slice(0, context * 2).trim();
    return head + (flat.length > context * 2 ? "\u2026" : "");
  }
  let start = Math.max(0, index - context);
  let end = Math.min(flat.length, index + length + context);
  // Avoid cutting words in half.
  if (start > 0) {
    const sp = flat.indexOf(" ", start);
    if (sp !== -1 && sp < index) start = sp + 1;
  }
  if (end < flat.length) {
    const sp = flat.lastIndexOf(" ", end);
    if (sp > index + length) end = sp;
  }
  return (start > 0 ? "\u2026" : "") + flat.slice(start, end).trim() + (end < flat.length ? "\u2026" : "");
}

// ---------------------------------------------------------------------------
// Routes
// ---------------------------------------------------------------------------

async function handleSearch(req, res) {
  const query = String(req.query.q || "").trim().slice(0, MAX_QUERY_LENGTH);
  if (query.length < 2) {
    return res.json({ results: [] });
  }
  try {
    const idx = await ensureIndex();
    const started = process.hrtime();
    const out = searchIndex(idx, query);
    const diff = process.hrtime(started);
    res.set("X-Search-Time-Ms", (diff[0] * 1000 + diff[1] / 1e6).toFixed(2));
    res.set("Cache-Control", "no-store");
    res.json({ results: out.results, query: query, mode: out.mode, total: out.total });
  } catch (error) {
    console.error("Search failed:", error);
    res.status(500).json({ error: "Search is temporarily unavailable." });
  }
}

async function handleStatus(req, res) {
  try {
    const idx = await ensureIndex();
    res.json({
      ok: true,
      pages: idx.docs.length,
      builtAt: idx.builtAt,
      buildMs: idx.buildMs,
      variantGroups: variants.groups.length,
      checkSeconds: CHECK_SECONDS
    });
  } catch (e) {
    res.status(500).json({ ok: false });
  }
}

async function handleRebuild(req, res) {
  if (!REBUILD_TOKEN) return res.status(404).json({ error: "Not found." });
  const given = String(req.query.token || req.get("x-rebuild-token") || "");
  const a = Buffer.from(given);
  const b = Buffer.from(REBUILD_TOKEN);
  if (a.length !== b.length || !crypto.timingSafeEqual(a, b)) {
    return res.status(403).json({ error: "Forbidden." });
  }
  try {
    const idx = await rebuild();
    res.json({ ok: true, pages: idx.docs.length, buildMs: idx.buildMs });
  } catch (e) {
    res.status(500).json({ ok: false });
  }
}

app.get(["/api/search", "/searchapi/api/search"], handleSearch);
app.get(["/api/status", "/searchapi/api/status"], handleStatus);
app.get(["/api/rebuild", "/searchapi/api/rebuild"], handleRebuild);

function startBackgroundWork() {
  rebuild().catch(function (e) { console.error("Initial index build failed:", e); });
  if (CHECK_SECONDS > 0) {
    const timer = setInterval(checkForChanges, CHECK_SECONDS * 1000);
    if (timer.unref) timer.unref();
  }
}

if (require.main === module) {
  app.listen(PORT, function () {
    console.log("Search API listening on port " + PORT + ", serving " + HTML_ROOT);
  });
}
startBackgroundWork();

module.exports = app;
module.exports.searchIndex = searchIndex;
module.exports.rebuild = rebuild;
module.exports.ensureIndex = ensureIndex;
module.exports._internals = { normalizeWord: normalizeWord, soundex: soundex, phoneticKeys: phoneticKeys, tokenizeNormalized: tokenizeNormalized };
