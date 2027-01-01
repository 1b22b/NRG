# NRG Page Builder

A small desktop tool for creating and editing pages on NewRiverGenealogy.org
without touching the HTML by hand. You edit only the variable content of each
page (title, body, and a few fields). The constant parts of every page (head,
banner, navigation, footer, and the family-page signup form) come from
templates, or from the original page when you import an existing one.

It lives in the NRG repository at `tools/nrg-page-builder/`. It uses only
Python 3 and Tkinter, runs on Python 3.6.9 (Linux Mint), and needs nothing
installed with pip.

## Start the editor

From the NRG repository folder:

    python3 tools/nrg-page-builder/nrg_editor.py

If the editor says Tkinter is missing:

    sudo apt install python3-tk

## Where the pages are written

The header of the editor always shows the active output folder. When no output
folder has been saved, the builder looks in this order:

1. The repository root (`../..`) when this folder is `NRG/tools/nrg-page-builder`
   and that root contains `notes.html` or `index.html`. In your setup that is
   `~/Downloads/NRG`.
2. `../NRG` next to the builder folder, if it exists.
3. `~/Downloads/NRG`, if it exists.
4. Otherwise `site/` inside the builder folder.

**Set Output Folder** saves a different folder (stored in `nrg_builder.json`,
which is not committed). Delete that file to go back to automatic detection.
On the command line, `--output` overrides everything:

    python3 tools/nrg-page-builder/build_nrg.py
    python3 tools/nrg-page-builder/build_nrg.py --output /path/to/site
    python3 tools/nrg-page-builder/build_nrg.py --show-output

## The four categories

| Tab | Content files | Pages written to |
| --- | --- | --- |
| Notes | `content/notes/` | `notes/<slug>.html` |
| Family Pages | `content/family/` | `families/<slug>.html` |
| Articles | `content/articles/` | `articles/<slug>.html` |
| Counties | `content/counties/` | `articles/<slug>.html` |

The live site keeps family pages in `families/` (`family/` returns "not found"),
so the builder writes there. If a site folder has `family/` but no `families/`,
it uses `family/` instead.

### Index pages

- `notes.html` is rebuilt automatically, but only when there is at least one
  managed note in `content/notes/`. It combines the existing rows saved in
  `content/legacy_notes.json` with the managed notes, sorted by year, and a
  managed note replaces the old row for the same page.
- Before each build, the builder reads the current `notes.html` in the output
  folder and copies every row that is not a managed note into
  `content/legacy_notes.json`. Hand edits to those rows (new rows, reworded
  descriptions, deleted rows) are kept instead of reverted. The previous file is
  saved as `content/legacy_notes.backup.json` whenever it changes. Rows for
  managed notes still come from their `.txt` files; if one was edited by hand,
  the build shows a warning so you can make the change in the editor.
- `families.html`, `counties.html` and `index.html` are **not** changed. They
  are hand-arranged (columns, unlinked surnames, section text), so add links to
  new family, article or county pages there yourself.

The builder never deletes files, and it skips writing a page whose output is
already identical.

## Editing

- **New Page** starts a blank page in the current tab.
- **Import from .ctb** lets you pick a CherryTree file and a node. The node name
  becomes the title and the text becomes the body, keeping italics and highlights.
- **Import Existing .html Page** lists the pages of the current category in the
  output folder (or lets you browse). The page is copied into an editable text
  file with `Format: html`, and its original HTML is kept in
  `content/<category>/.shells/`. When rebuilt, an imported page stays exactly
  as it was unless you change the title, subtitle or body, so its own navigation
  links and layout are preserved.
- **Save** writes `content/<category>/<slug>.txt`.
- **Build Site** writes all managed pages in all four categories.
- **Preview in Browser** builds and opens the current page.
- **Delete Page** removes the text file only, not the built HTML.

## Git Pull and Git Push

If the output folder is a git repository, **Git Pull** runs `git pull --ff-only`
and **Git Push** shows `git status` and asks before running `git push`.
Git Push sends commits only; commit your changes first. Neither button commits
anything by itself.

## Text format

    Title: Drake's Circumnavigation
    Year: 1577
    Slug: drakes-circumnavigation
    Page Title: Drake's Circumnavigation, from Purchas, His Pilgrimes (1625)
    Subtitle: from Samuel Purchas, *Purchas, His Pilgrimes* (London, 1625), ...
    Description: Full transcription of ...
    ---
    body text

Optional header lines: `Surname:` (family pages), `Home Link:` and
`Home Label:` (articles, for the section link beside Back), and `Format: html`
(body is HTML and is written unchanged).

In plain-text bodies: `*italics*`, `**bold**`, `==yellow highlight==`,
`++purple highlight++`, `^superscript^`, `[link text](../page.html)`, and a
line starting with `[F]` is shown in small type. Each line break becomes a
line break on the page.

## Changing the look of new pages

Edit the templates once and build again, keeping the `{{...}}` placeholders:

- `templates/note_page.html` (from `notes/great-charter.html`)
- `templates/family_page.html` (from `families/preston.html`, including the signup form)
- `templates/article_page.html` (from `articles/shawnee.html`)
- `templates/county_page.html` (from `articles/giles-county.html`)
- `templates/notes_index.html` (from `notes.html`)

Imported existing pages keep their own original layout instead of the template.
