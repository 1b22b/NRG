# New River Genealogy site search

Fuzzy, variant-tolerant search for NewRiverGenealogy.org.

`search.html` calls `/searchapi/api/search?q=...`. The server answers with:

```json
{ "results": [ { "title": "...", "url": "/families/pauley.html", "excerpt": "...",
                 "highlights": ["Pauley", "Pawley"], "matchedVariants": ["Pauley"] } ],
  "query": "Pawley", "mode": "and", "total": 25 }
```

`title`, `url` and `excerpt` are always present, as before. `highlights` lists the
words as they appear on the page, and `search.html` bolds them. `matchedVariants`
appears only when a page matched through another spelling, and `search.html` shows
it as "Also matched: ...". `mode` is `and` when every word matched, `or` when no
page had every word and pages matching some words are shown, and `none` otherwise.

## What it does

- **Word order.** The query is split into words, and pages containing all of them
  match, in any order ("Mary Ingles" and "Ingles Mary"). If no page contains all
  the words, pages containing some of them are returned, ranked by how many match.
- **Spelling variants.** `variants.json` lists groups of spellings that find each
  other (see below).
- **Sound-alike names.** Each word of 3 or more letters is indexed by American
  Soundex and Double Metaphone. A sound-alike word counts only if it starts with
  the same letter, is close in length and spelling (at most 3 edits), and is not
  an ordinary English word (see `common-words.txt`). This lets Pauley, Pawley and
  Polly find each other without "Mary" matching "more".
- **Typos.** MiniSearch fuzzy matching allows 1 edit for words of 4 to 7 letters
  and 2 edits for words of 8 or more, none for shorter words. Typo matches must
  start with the same letter and must not be ordinary English words.
- **Prefix.** The last word of the query also matches longer words that begin
  with it, so "Mary Ing" finds Ingles.
- **Normalization.** Case, accents, apostrophes and punctuation are ignored
  (O'Dell = Odell). Possessives are dropped (Ingles's = Ingles). Mc and Mac are
  treated as the same (MacDonald = McDonald). St., Ste. and Saint are treated as
  the same. The old long s (ſ) is read as s.
- **Ranking.** Pages matching more of the words come first. Then exact matches
  (including prefix completions) come before variant-list matches, then
  sound-alike matches, then typo matches. Within each of those, a match in the
  title counts most, a match in a heading (h1 to h3) counts next, and body text
  counts least. A page whose file name is the searched word, such as
  `families/draper.html` for "Draper", gets an extra boost.
- **Excerpts** start near the first place any matched spelling appears.

## Files

| File | Purpose |
| --- | --- |
| `app.js` | The search server (Express). Startup file. |
| `variants.json` | Editable list of spelling variants. |
| `common-words.txt` | Ordinary English words that sound-alike and typo matching skip. |
| `double-metaphone.js` | Double Metaphone code, vendored from the MIT-licensed `double-metaphone` package (license in the file header). |
| `package.json` | Dependencies: express, cheerio, minisearch. |
| `test-search.js` | Test script: `node test-search.js`. |
| `search bar/` | Older development copy, not used by the server. |

Requires Node 14 or newer. The code is CommonJS and uses no newer syntax.

## variants.json format

```json
{
  "groups": [
    ["batte", "batt", "batts", "battes"],
    ["kanawha", "kenawha"],
    ["pauley", "pawley"]
  ]
}
```

Each group is a list of single words that should find each other. Searching any
word in a group also finds pages that use the other spellings. Case, accents and
apostrophes do not matter. A plain JSON array of groups also works. After saving
the file, the server picks up the change within 5 minutes, or immediately after a
restart or a rebuild (below).

"Fallam" is deliberately not grouped with Hallam or Hallom. The site explains that
"Batts and Fallam" is a transcription error and that Batte and Hallam is correct.

## Keeping the index current

The server reads every page once at startup and keeps a MiniSearch index in
memory. Every 5 minutes it checks the list of HTML files and their modification
times and sizes, and rebuilds the index if anything changed, including
`variants.json`. It only checks file details, so this is cheap. This works on
shared hosting, where file-change notifications are often unreliable and the app
may be restarted at any time (a restart rebuilds the index anyway).

Settings, as environment variables:

| Variable | Default | Meaning |
| --- | --- | --- |
| `HTML_ROOT` | `/home/newrgagy/public_html` | Site folder to index. |
| `PORT` | `3000` | Port when started with `node app.js`. cPanel's Node.js App sets this itself. |
| `SEARCH_CHECK_SECONDS` | `300` | Seconds between change checks. `0` turns checks off. Never more than 300. |
| `SEARCH_REBUILD_TOKEN` | unset | Secret for the rebuild link. If unset, the link is disabled. |
| `SEARCH_VARIANTS` | `variants.json` next to `app.js` | Alternate location of the variant list. |

To rebuild immediately, set `SEARCH_REBUILD_TOKEN` in the Node.js app settings and open:

```
https://newrivergenealogy.org/searchapi/api/rebuild?token=YOUR_SECRET
```

`/searchapi/api/status` (or `/api/status`) shows the page count and when the index was built.

Pages skipped: everything in `searchapp`, `node_modules`, `images`, `fonts`,
`downloads`, `tools`, `cgi-bin`, `tmp`, `logs`, `vendor` and hidden folders, plus
`search.html` and `confirmation.html`. Symbolic links are never followed.

## Deploying to the web host

The search app lives in its cPanel application root, a folder in the home
directory one level above `public_html` (not inside it, so its files are not
publicly downloadable), and is served by
cPanel's **Setup Node.js App** with the application URL `searchapi` and the
startup file `app.js`.

1. Pull the latest files from the repository.
2. Upload these files from the `searchapp` folder into the app's application
   root (shown in Setup Node.js App; outside `public_html`), replacing the old ones:
   - `app.js`
   - `variants.json`
   - `common-words.txt`
   - `double-metaphone.js`
   - `package.json`
   - `package-lock.json`
3. Upload `search.html` into `public_html`.
4. In cPanel, open **Setup Node.js App**, open the search application, and make
   sure **Application startup file** is `app.js` and the Node.js version is 14 or
   newer.
5. Click **Run NPM Install** in that screen. (Or, in the terminal, enter the
   virtual environment with the command cPanel shows, `cd` to
   the application root, and run `npm install`.) The older setup script's
   `npm install express cheerio` is no longer enough, because `minisearch` is
   needed too. `npm install` reads `package.json` and installs all three.
6. Click **Restart**. From the terminal, the same thing is done by creating the
   restart file: `mkdir -p <app root>/tmp && touch <app root>/tmp/restart.txt`
7. Check it: open
   `https://newrivergenealogy.org/searchapi/api/search?q=Ingles%20Mary` and
   `https://newrivergenealogy.org/search.html?q=Pawley`.

If `node_modules` is a symlink created by cPanel, leave it as it is.

## Testing

```
cd searchapp
npm install
node test-search.js
```

The test starts the server on a free port with the site folder above
`searchapp` as `HTML_ROOT`, checks word order, variants, sound-alike names,
typos, prefixes, apostrophes, Mc/Mac, St./Saint, title ranking, nonsense queries
and response limits, prints index build and query times, and stops the server.
To test a running server instead: `node test-search.js http://localhost:3000`.
