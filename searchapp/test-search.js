"use strict";
// Tests for the New River Genealogy fuzzy search.
//
// Usage, from the searchapp folder:
//   node test-search.js
//       Starts the server itself on a free port, with HTML_ROOT set to the
//       site folder above searchapp (or set HTML_ROOT), runs the checks, stops it.
//   node test-search.js http://localhost:3000
//       Tests a server that is already running.
//
// Exit code is 0 when every check passes, 1 otherwise.

const path = require("path");
const { spawn } = require("child_process");
const http = require("http");

const externalBase = process.argv[2];
const HTML_ROOT = path.resolve(process.env.HTML_ROOT || path.join(__dirname, ".."));

let passed = 0;
let failed = 0;

function check(name, ok, detail) {
  if (ok) {
    passed++;
    console.log("PASS  " + name + (detail ? "  (" + detail + ")" : ""));
  } else {
    failed++;
    console.log("FAIL  " + name + (detail ? "  (" + detail + ")" : ""));
  }
}

function getJson(base, pathname) {
  return new Promise(function (resolve, reject) {
    const started = process.hrtime();
    http.get(base + pathname, function (res) {
      let body = "";
      res.setEncoding("utf8");
      res.on("data", function (c) { body += c; });
      res.on("end", function () {
        const d = process.hrtime(started);
        let json = null;
        try { json = JSON.parse(body); } catch (e) { /* reported by caller */ }
        resolve({ status: res.statusCode, json: json, ms: d[0] * 1000 + d[1] / 1e6, headers: res.headers });
      });
    }).on("error", reject);
  });
}

async function search(base, q) {
  const r = await getJson(base, "/searchapi/api/search?q=" + encodeURIComponent(q));
  const results = r.json && Array.isArray(r.json.results) ? r.json.results : [];
  return { status: r.status, json: r.json, results: results, ms: r.ms };
}

function urls(results) {
  return results.map(function (r) { return r.url; });
}

function top(results, n) {
  return results.slice(0, n || 3).map(function (r) { return r.url; }).join(", ") || "(none)";
}

function rankOf(results, url) {
  return urls(results).indexOf(url);
}

function waitForServer(base, tries) {
  return new Promise(function (resolve, reject) {
    (function attempt(n) {
      getJson(base, "/searchapi/api/status").then(function (r) {
        if (r.status === 200 && r.json && r.json.ok) return resolve(r.json);
        if (n <= 0) return reject(new Error("server did not become ready"));
        setTimeout(function () { attempt(n - 1); }, 250);
      }, function () {
        if (n <= 0) return reject(new Error("server did not start"));
        setTimeout(function () { attempt(n - 1); }, 250);
      });
    })(tries);
  });
}

async function run(base) {
  const status = await waitForServer(base, 80);
  console.log("Index: " + status.pages + " pages, built in " + status.buildMs + " ms, " + status.variantGroups + " variant groups");
  console.log("");

  // Both route spellings work.
  const alt = await getJson(base, "/api/search?q=pauley");
  check("route /api/search responds", alt.status === 200 && alt.json && Array.isArray(alt.json.results));

  // 1. Word order.
  const a = await search(base, "Mary Ingles");
  const b = await search(base, "Ingles Mary");
  const inglesPages = ["/families/ingles.html", "/families/people/ingles-mary.html"];
  check("word order: 'Mary Ingles' finds an Ingles page", a.results.some(function (r) { return inglesPages.indexOf(r.url) !== -1; }), "top: " + top(a.results));
  check("word order: 'Ingles Mary' finds an Ingles page", b.results.some(function (r) { return inglesPages.indexOf(r.url) !== -1; }), "top: " + top(b.results));
  check("word order: both orders give the same top result", a.results[0] && b.results[0] && a.results[0].url === b.results[0].url, a.results[0] && a.results[0].url);

  // 2. Variant list and phonetic matching.
  const pawley = await search(base, "Pawley");
  check("variant: 'Pawley' finds the Pauley page", rankOf(pawley.results, "/families/pauley.html") !== -1, "rank " + (rankOf(pawley.results, "/families/pauley.html") + 1) + ", top: " + top(pawley.results));
  check("variant: result notes the spelling on the page", pawley.results.some(function (r) { return (r.matchedVariants || []).some(function (v) { return /^pauley/i.test(v); }); }));
  const polly = await search(base, "Polly Pauley");
  check("phonetic: 'Polly' is accepted alongside Pauley", rankOf(polly.results, "/families/pauley.html") === 0, "top: " + top(polly.results));
  const hatfeild = await search(base, "Hatfeild");
  check("variant: 'Hatfeild' finds Hatfield pages", hatfeild.results.some(function (r) { return /hatfield/.test(r.url); }), "top: " + top(hatfeild.results));
  const batts = await search(base, "Batts");
  check("variant: 'Batts' finds the Batte family page", rankOf(batts.results, "/families/batte.html") !== -1, "top: " + top(batts.results));
  const kenawha = await search(base, "Kenawha");
  check("variant: 'Kenawha' finds Kanawha pages", kenawha.results.length > 0 && kenawha.results.some(function (r) { return (r.highlights || []).some(function (h) { return /kanawha/i.test(h); }); }), kenawha.results.length + " results");

  // 3. Typos.
  const typo = await search(base, "Pearisberg");
  check("typo: 'Pearisberg' finds Pearisburg pages", typo.results.length > 0 && typo.results.some(function (r) { return (r.highlights || []).some(function (h) { return /pearisburg/i.test(h); }); }), typo.results.length + " results, top: " + top(typo.results));
  const typo2 = await search(base, "Blankenshp");
  check("typo: 'Blankenshp' finds Blankenship", typo2.results.some(function (r) { return /blankenship/.test(r.url); }), "top: " + top(typo2.results));

  // Prefix on the last term.
  const prefix = await search(base, "Mary Ing");
  check("prefix: 'Mary Ing' finds an Ingles page", prefix.results.some(function (r) { return inglesPages.indexOf(r.url) !== -1; }), "top: " + top(prefix.results));

  // 4. Apostrophes.
  const apo1 = await search(base, "O'Brien");
  const apo2 = await search(base, "OBrien");
  check("apostrophe: 'O'Brien' finds pages", apo1.results.length > 0, apo1.results.length + " results");
  check("apostrophe: 'OBrien' finds the same pages as 'O'Brien'", apo2.results.length === apo1.results.length && apo2.results.length > 0 && apo2.results[0].url === apo1.results[0].url, "top: " + top(apo2.results));

  // 5. Mc / Mac.
  const mc = await search(base, "McDonald");
  const mac = await search(base, "MacDonald");
  check("Mc/Mac: 'MacDonald' finds the McDonald family page", rankOf(mac.results, "/families/mcdonald.html") === 0, "top: " + top(mac.results));
  check("Mc/Mac: 'MacDonald' and 'McDonald' agree", mac.results.length === mc.results.length && mc.results.length > 0);

  // St. / Saint.
  const st = await search(base, "St. Lawrence");
  const saint = await search(base, "Saint Lawrence");
  check("St./Saint: both find the same pages", st.results.length > 0 && st.results.length === saint.results.length, st.results.length + " results");

  // 6. Title boost.
  const surnames = [["Pauley", "/families/pauley.html"], ["Ingles", "/families/ingles.html"], ["McDonald", "/families/mcdonald.html"], ["Draper", "/families/draper.html"], ["Batte", "/families/batte.html"], ["Hallom", "/families/hallom.html"]];
  for (let i = 0; i < surnames.length; i++) {
    const r = await search(base, surnames[i][0]);
    check("title boost: '" + surnames[i][0] + "' ranks " + surnames[i][1] + " first", r.results[0] && r.results[0].url === surnames[i][1], "top: " + top(r.results, 2));
  }

  // 7. Nonsense.
  const nonsense = ["zzqxwv", "xqzvbn plmokn", "qwrtypsdfg"];
  for (let i = 0; i < nonsense.length; i++) {
    const r = await search(base, nonsense[i]);
    check("nonsense: '" + nonsense[i] + "' returns nothing", r.results.length === 0, r.results.length + " results");
  }

  // Response shape and limits.
  const shape = await search(base, "Ingles");
  check("response keeps title, url and excerpt", shape.results.length > 0 && shape.results.every(function (r) { return typeof r.title === "string" && typeof r.url === "string" && typeof r.excerpt === "string"; }));
  check("results include highlights", shape.results.every(function (r) { return Array.isArray(r.highlights); }));
  const many = await search(base, "county");
  check("at most 30 results", many.results.length <= 30, many.results.length + " results");
  const short = await search(base, "a");
  check("one-character query returns no results", short.results.length === 0);
  const long = await search(base, new Array(60).join("ingles "));
  check("very long query is handled", long.status === 200, "status " + long.status);

  // Timings.
  const times = [];
  const sample = ["Mary Ingles", "Ingles Mary", "Pawley", "Pearisberg", "MacDonald", "OBrien", "Draper", "Kanawha", "New River", "Shawnee"];
  for (let round = 0; round < 3; round++) {
    for (let i = 0; i < sample.length; i++) {
      const r = await search(base, sample[i]);
      times.push(r.ms);
    }
  }
  times.sort(function (x, y) { return x - y; });
  const avg = times.reduce(function (s, t) { return s + t; }, 0) / times.length;
  console.log("");
  console.log("Query time over " + times.length + " requests: average " + avg.toFixed(1) + " ms, median " + times[Math.floor(times.length / 2)].toFixed(1) + " ms, max " + times[times.length - 1].toFixed(1) + " ms");
  console.log("Index build: " + status.buildMs + " ms for " + status.pages + " pages");
  console.log("");
  console.log(passed + " passed, " + failed + " failed");
}

async function main() {
  let child = null;
  let base = externalBase;
  if (!base) {
    const port = 3900 + Math.floor(Math.random() * 500);
    base = "http://127.0.0.1:" + port;
    child = spawn(process.execPath, [path.join(__dirname, "app.js")], {
      env: Object.assign({}, process.env, { HTML_ROOT: HTML_ROOT, PORT: String(port), SEARCH_CHECK_SECONDS: "0" }),
      stdio: ["ignore", "inherit", "inherit"]
    });
  }
  try {
    await run(base);
  } catch (e) {
    failed++;
    console.log("FAIL  " + e.message);
  } finally {
    if (child) child.kill();
  }
  process.exit(failed ? 1 : 0);
}

main();
