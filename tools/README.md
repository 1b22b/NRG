# Tools

## interlink.py: link names across the site

`tools/interlink.py` finds a name (or any text) on your pages and turns its
**first mention in the body text of each page** into a link to that person's
page. It never changes anything unless you add `--apply`, so you can look over
the list first.

Run it from the NRG folder.

**1. Preview** (nothing is changed):

    python3 tools/interlink.py "George Percy" families/percy.html

The second item is the page to link to, written from the top folder of the
site. The script works out the right link for each page by itself: a page in
`families/` gets `percy.html`, a page in `notes/` gets `../families/percy.html`,
and a page in the top folder gets `families/percy.html`.

For each page it would change, it shows a short "before" and "after" snippet.

**2. Apply**, once the preview looks right:

    python3 tools/interlink.py "George Percy" families/percy.html --apply

Then check the changes with `git diff`, and commit and upload as usual.
If something looks wrong, `git checkout -- .` puts the pages back.

**Several names at once.** Make a plain text file, for example `links.csv`,
with one name and target per line (a spreadsheet can save this as CSV):

    George Percy,families/percy.html
    John Smith,families/people/smith-john.html

    python3 tools/interlink.py --batch links.csv
    python3 tools/interlink.py --batch links.csv --apply

**Useful options**

- `--only notes,articles` searches only those folders (or single files).
- `--exclude notes/pipe-bowl.html` leaves out a file or folder; repeat it to leave out more.
- `--ignore-case` also matches other capitalizations; the page keeps its own spelling in the link.
- `--include-headings` also allows links inside headings.
- `--include-indexes` also searches the index pages listed below.
- `--show-already-linked` lists the pages skipped because they already link to the target.
- `--replace "new text"` replaces the text instead of making a link, for example
  `python3 tools/interlink.py "old wording" --replace "new wording"`.

**What it skips**

- Everything outside the body: the `<head>`, the browser title, scripts, styles and comments.
- Attributes such as image alt text, and text that is already inside a link.
- Headings (h1 to h6), unless you add `--include-headings`.
- The target page itself, and any page that already links to the target.
- Matches that are part of a longer word ("George Percyville" is not matched), and
  different capitalization unless `--ignore-case` is used. A possessive such as
  "John Smith's" does match "John Smith".
- Folders that are not site content: `tools/`, `searchapp/`, `games/`, `downloads/`,
  `images/` and `fonts/`.
- Index pages: `notes.html`, `families.html`, `counties.html`, `letters/index.html`,
  `letters/dunmore-index.html` and `jhj.html`. `notes.html` is rebuilt by the page
  builder, and its rows come partly from each note's description.

**Pages made with the page builder**

Notes, family, article and county pages that have a text file in
`tools/nrg-page-builder/content/` are rewritten whenever you click "Build Site".
For those pages the script adds the same link to the text file too, written as
`[George Percy](../families/percy.html)` (or as an `<a href=...>` link in pages
saved with `Format: html`), so the link stays after a rebuild. The preview shows
a "source:" line for each text file it would change. If it shows a WARNING
instead, the text file does not contain the name, and a rebuild would remove
the link from that page.

Always look at the preview: a name can belong to more than one person. For
example, "John Smith" also appears in 1811 Giles County court records, which
are about a different John Smith.
