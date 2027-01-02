#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_nrg.py - build New River Genealogy notes pages from plain-text content.

    python3 build_nrg.py
    python3 build_nrg.py --output /path/to/nrg-site

Reads:
    templates/note_page.html      constant page frame (head, header, footer)
    templates/notes_index.html    constant notes.html frame
    content/legacy_notes.json     rows already on the live notes.html
                                  (refreshed from <output>/notes.html before each build)
    content/notes/<slug>.txt      one file per managed note
    nrg_builder.json              optional saved output folder

Writes <output>/notes.html and <output>/notes/<slug>.html.
Python 3.6+; standard library only.
"""
import argparse
import html
import json
import os
import re
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "nrg_builder.json")
NOTES_DIR = os.path.join(BASE_DIR, "content", "notes")
LEGACY_PATH = os.path.join(BASE_DIR, "content", "legacy_notes.json")
NOTE_TEMPLATE = os.path.join(BASE_DIR, "templates", "note_page.html")
INDEX_TEMPLATE = os.path.join(BASE_DIR, "templates", "notes_index.html")

HEADER_KEYS = ("title", "year", "slug", "page title", "subtitle", "description",
               "surname", "format", "home link", "home label")

# The four page categories. "folder" is where the HTML is written inside the
# site; family pages live in "families/" on the live site ("family/" gives 404),
# but if a local repo only has a "family" folder that one is used instead.
CATEGORIES = (
    {"key": "notes", "label": "Notes", "content": "notes",
     "folder": "notes", "template": "note_page.html"},
    {"key": "family", "label": "Family Pages", "content": "family",
     "folder": "families", "template": "family_page.html"},
    {"key": "articles", "label": "Articles", "content": "articles",
     "folder": "articles", "template": "article_page.html"},
    {"key": "counties", "label": "Counties", "content": "counties",
     "folder": "articles", "template": "county_page.html"},
)
CATEGORY_KEYS = tuple(c["key"] for c in CATEGORIES)


def category_info(key):
    for c in CATEGORIES:
        if c["key"] == key:
            return c
    raise BuildError("Unknown category: %s" % key)


def content_dir(category):
    return os.path.join(BASE_DIR, "content", category_info(category)["content"])


def output_folder_name(category, out_dir=None):
    info = category_info(category)
    if category == "family" and out_dir:
        cfg = load_config().get("family_folder")
        if cfg:
            return cfg
        if (os.path.isdir(os.path.join(out_dir, "family"))
                and not os.path.isdir(os.path.join(out_dir, "families"))):
            return "family"
    return info["folder"]

PURPLE_RGB = "#c061cb"
YELLOW_RGB = "#f8e45c"


class BuildError(Exception):
    pass


# ---------------------------------------------------------------- config

def load_config():
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
        except (ValueError, OSError):
            pass
    return {}


def save_config(data):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


def _looks_like_site(folder):
    return (os.path.isfile(os.path.join(folder, "notes.html"))
            or os.path.isfile(os.path.join(folder, "index.html")))


def detect_default_output():
    """Find the local NRG site folder when none has been saved.

    Order:
      1. ../.. when the builder lives inside the repo (NRG/tools/nrg-page-builder)
         and that folder contains notes.html or index.html
      2. ../NRG beside this folder
      3. ~/Downloads/NRG
      4. ./site inside the builder folder
    Returns (path, explanation).
    """
    repo_root = os.path.normpath(os.path.join(BASE_DIR, "..", ".."))
    if _looks_like_site(repo_root):
        return repo_root, "the NRG repo this builder is inside"
    sibling = os.path.normpath(os.path.join(BASE_DIR, "..", "NRG"))
    if os.path.isdir(sibling):
        return sibling, "found ../NRG next to the page builder"
    downloads = os.path.expanduser("~/Downloads/NRG")
    if os.path.isdir(downloads):
        return downloads, "found ~/Downloads/NRG"
    return os.path.join(BASE_DIR, "site"), "no local NRG folder found; using site/"


def resolve_output_info(output=None):
    """Return (path, explanation) for the active output folder."""
    if output:
        why = "given with --output"
    else:
        saved = load_config().get("output")
        if saved:
            output = saved
            why = "saved output folder"
        else:
            path, why = detect_default_output()
            return path, why
    output = os.path.expanduser(output)
    if not os.path.isabs(output):
        output = os.path.join(BASE_DIR, output)
    return os.path.normpath(output), why


def resolve_output(output=None):
    return resolve_output_info(output)[0]


# ---------------------------------------------------------------- content files

def slugify(text):
    text = (text or "").strip().lower()
    text = text.replace("'", "").replace("\u2019", "")
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")


def parse_note_text(text, filename=""):
    """Split a content file into its header fields and body."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    fields = {}
    body_start = None
    for i, line in enumerate(lines):
        if line.strip() == "---":
            body_start = i + 1
            break
        if not line.strip():
            continue
        m = re.match(r"^\s*([A-Za-z][A-Za-z ]*?)\s*:\s?(.*)$", line)
        if m and m.group(1).strip().lower() in HEADER_KEYS:
            fields[m.group(1).strip().lower()] = m.group(2).strip()
        else:
            # No header separator found before unexpected text: treat all as body.
            body_start = 0
            fields = {}
            break
    if body_start is None:
        body_start = len(lines)
    body = "\n".join(lines[body_start:])
    stem = os.path.splitext(os.path.basename(filename))[0] if filename else ""
    slug = fields.get("slug") or stem
    return {
        "title": fields.get("title", ""),
        "year": fields.get("year", ""),
        "slug": slugify(slug) if slug else "",
        "page_title": fields.get("page title", ""),
        "subtitle": fields.get("subtitle", ""),
        "description": fields.get("description", ""),
        "surname": fields.get("surname", ""),
        "format": (fields.get("format", "") or "").strip().lower(),
        "home_link": fields.get("home link", ""),
        "home_label": fields.get("home label", ""),
        "body": body,
        "filename": filename,
    }


def format_note_text(note):
    out = []
    out.append("Title: " + (note.get("title") or ""))
    out.append("Year: " + (note.get("year") or ""))
    out.append("Slug: " + (note.get("slug") or ""))
    if note.get("page_title"):
        out.append("Page Title: " + note["page_title"])
    out.append("Subtitle: " + (note.get("subtitle") or ""))
    out.append("Description: " + (note.get("description") or ""))
    if note.get("surname"):
        out.append("Surname: " + note["surname"])
    if note.get("home_link"):
        out.append("Home Link: " + note["home_link"])
    if note.get("home_label"):
        out.append("Home Label: " + note["home_label"])
    if (note.get("format") or "").lower() == "html":
        out.append("Format: html")
    out.append("---")
    body = note.get("body") or ""
    body = body.lstrip("\n")
    return "\n".join(out) + "\n" + body


def list_note_files(category="notes"):
    folder = content_dir(category)
    if not os.path.isdir(folder):
        return []
    files = [f for f in os.listdir(folder)
             if f.lower().endswith(".txt") and not f.startswith(".")]
    return sorted(files)


def load_note(filename, category="notes"):
    path = filename if os.path.isabs(filename) else os.path.join(content_dir(category), filename)
    with open(path, "r", encoding="utf-8") as f:
        note = parse_note_text(f.read(), os.path.basename(path))
    note["category"] = category
    return note


def load_all_notes(category="notes"):
    return [load_note(f, category) for f in list_note_files(category)]


def save_note(note, old_filename=None, category="notes"):
    slug = slugify(note.get("slug") or note.get("title"))
    if not slug:
        raise BuildError("Please give the page a filename / slug (or a title).")
    note["slug"] = slug
    folder = content_dir(category)
    if not os.path.isdir(folder):
        os.makedirs(folder)
    filename = slug + ".txt"
    path = os.path.join(folder, filename)
    if old_filename and old_filename != filename:
        old_path = os.path.join(folder, old_filename)
        if os.path.exists(path):
            raise BuildError("A page named %s already exists in %s." % (filename, category))
        if os.path.exists(old_path):
            os.remove(old_path)
        old_shell = shell_path(category, os.path.splitext(old_filename)[0])
        if os.path.exists(old_shell):
            os.replace(old_shell, shell_path(category, slug))
    elif not old_filename and os.path.exists(path):
        raise BuildError("A page named %s already exists in %s." % (filename, category))
    with open(path, "w", encoding="utf-8") as f:
        f.write(format_note_text(note))
    return filename


def delete_note(filename, category="notes"):
    path = os.path.join(content_dir(category), filename)
    if os.path.exists(path):
        os.remove(path)
    sh = shell_path(category, os.path.splitext(filename)[0])
    if os.path.exists(sh):
        os.remove(sh)


def remove_shell(category, slug):
    sh = shell_path(category, slug)
    if os.path.exists(sh):
        os.remove(sh)


# ---------------------------------------------------------------- markup

_TOKEN_RE = re.compile(r"(\*\*|\*|==|\+\+|\^|\]\()")


def _is_marker_at(text, marker, idx):
    """True if a real marker starts at idx (not half of a ** pair)."""
    if idx < 0 or idx >= len(text) or not text.startswith(marker, idx):
        return False
    if marker == "*":
        if text[idx:idx + 2] == "**":
            return False
        if idx > 0 and text[idx - 1] == "*":
            return False
    return True


def _find_close(text, marker, start):
    idx = text.find(marker, start)
    while idx != -1:
        if _is_marker_at(text, marker, idx) and not text[idx - 1].isspace():
            return idx
        idx = text.find(marker, idx + 1)
    return -1


def inline_markup(text):
    """Convert *italic*, **bold**, ==highlight==, ++purple++, ^sup^ to HTML.
    Text is HTML-escaped first, so raw < and & are safe."""
    return _inline(text)


def _inline(text):
    out = []
    pos = 0
    n = len(text)
    while pos < n:
        # links: [label](url)
        lb = text.find("[", pos)
        m = _TOKEN_RE.search(text, pos)
        if lb != -1 and (m is None or lb < m.start()):
            rb = text.find("](", lb + 1)
            if rb != -1:
                rp = text.find(")", rb + 2)
                label = text[lb + 1:rb]
                if rp != -1 and "\n" not in label and "[" not in label:
                    out.append(html.escape(text[pos:lb], quote=False))
                    url = text[rb + 2:rp].strip()
                    out.append('<a href="%s">%s</a>' % (
                        html.escape(url, quote=True), _inline(label)))
                    pos = rp + 1
                    continue
            out.append(html.escape(text[pos:lb + 1], quote=False))
            pos = lb + 1
            continue
        if m is None:
            out.append(html.escape(text[pos:], quote=False))
            break
        marker = m.group(1)
        start = m.start()
        if marker != "](":
            after = text[start + len(marker):start + len(marker) + 1]
            # A marker must be a real marker and must be followed by text,
            # so a stray "*" (as in "2 * 3") stays a plain asterisk.
            if (not _is_marker_at(text, marker, start) or not after
                    or after.isspace()):
                out.append(html.escape(text[pos:start + 1], quote=False))
                pos = start + 1
                continue
        out.append(html.escape(text[pos:start], quote=False))
        close = _find_close(text, marker, start + len(marker))
        inner = text[start + len(marker):close] if close != -1 else ""
        if close == -1 or not inner.strip() or (marker != "**" and "\n" in inner):
            out.append(html.escape(marker, quote=False))
            pos = start + len(marker)
            continue
        rendered = _inline(inner)
        if marker == "**":
            rendered = "<b>" + rendered + "</b>"
        elif marker == "*":
            rendered = "<i>" + rendered + "</i>"
        elif marker == "==":
            rendered = ('<mark style="background-color: %s; color: #000;">%s</mark>'
                        % (YELLOW_RGB, rendered))
        elif marker == "++":
            rendered = ('<mark style="background-color: %s; color: #000;">%s</mark>'
                        % (PURPLE_RGB, rendered))
        elif marker == "^":
            rendered = "<sup>" + rendered + "</sup>"
        out.append(rendered)
        pos = close + len(marker)
    return "".join(out)


def _small_line(line_html, raw_line):
    """Wrap a [F] footnote line in <small>, keeping the earlier page's pattern
    of <small>[</small><small>F</small><small>] ...</small>."""
    stripped = raw_line.lstrip()
    if stripped.startswith("[") and line_html.startswith("["):
        close = line_html.find("]")
        if close != -1:
            middle = line_html[1:close]
            rest = line_html[close + 1:]
            return ("<small>[</small><small>" + middle + "</small><small>]"
                    + rest + "</small>")
    return "<small>" + line_html + "</small>"


def body_to_html(body):
    body = (body or "").replace("\r\n", "\n").replace("\r", "\n")
    body = body.lstrip("\n").rstrip()
    if not body:
        return ""
    lines = body.split("\n")
    rendered = []
    for line in lines:
        h = _inline(line)
        if line.lstrip().startswith("[F]") or line.lstrip().startswith("[++F++]"):
            h = _small_line(h, line)
        rendered.append(h)
    return "<br>\n".join(rendered)


# ---------------------------------------------------------------- pages

def _read(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def _write(path, text):
    folder = os.path.dirname(path)
    if folder and not os.path.isdir(folder):
        os.makedirs(folder)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def render_note_page(note, category="notes"):
    info = category_info(category)
    if note.get("slug"):
        shell = load_shell(category, note["slug"])
        if shell:
            return render_with_shell(note, shell)
    tpl = _read(os.path.join(BASE_DIR, "templates", info["template"]))
    title = note.get("title") or note.get("slug") or ""
    page_title = note.get("page_title") or title
    subtitle = note.get("subtitle") or ""
    if subtitle:
        subtitle_html = "<h2>" + _inline(subtitle) + "</h2>\n"
    else:
        subtitle_html = ""
    if (note.get("format") or "").lower() == "html":
        # Imported existing pages keep their HTML exactly as it was.
        body_html = (note.get("body") or "").strip("\n")
    else:
        body_html = body_to_html(note.get("body"))
    if category == "family":
        surname = note.get("surname") or _guess_surname(title, note.get("slug"))
        tpl = tpl.replace("{{SURNAME}}", html.escape(surname, quote=True))
    if category == "articles":
        link = (note.get("home_link") or "").strip()
        if link:
            label = (note.get("home_label") or "").strip() or "Home"
            home = ' - <a href="%s">%s</a>' % (html.escape(link, quote=True),
                                              html.escape(label, quote=False))
        else:
            home = ""
        tpl = tpl.replace("{{HOME_LINK}}", home)
    page = tpl.replace("{{PAGE_TITLE}}", html.escape(page_title, quote=False))
    page = page.replace("{{TITLE}}", _inline(title))
    page = page.replace("{{SUBTITLE_HTML}}", subtitle_html)
    page = page.replace("{{BODY_HTML}}", body_html)
    return page


def _guess_surname(title, slug):
    """'Preston Family in the Early New River Valley' -> 'Preston'."""
    t = re.sub(r"<[^>]+>", "", title or "").strip()
    m = re.match(r"(.+?)\s+Family", t)
    if m:
        return m.group(1).strip()
    if t:
        return t.split()[0]
    return (slug or "").replace("-", " ").title()


def load_legacy_rows():
    if not os.path.exists(LEGACY_PATH):
        return []
    with open(LEGACY_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, list) else []


def _year_key(year):
    m = re.search(r"-?\d+", year or "")
    if not m:
        return (1, 0)
    return (0, int(m.group(0)))


def _row_html(year, title_html, desc_html):
    return ("<tr>\n\n<td>%s</td>\n\n<td>%s</td>\n\n<td>%s</td>\n\n</tr>\n"
            % (html.escape(year or "", quote=False), title_html, desc_html))


def managed_row(note):
    title_html = '<a href="notes/%s.html">%s</a>' % (
        html.escape(note["slug"], quote=True), _inline(note.get("title") or note["slug"]))
    return {
        "year": note.get("year", ""),
        "title_html": title_html,
        "description_html": _inline(note.get("description") or ""),
        "href": "notes/%s.html" % note["slug"],
        "managed": True,
    }


def collect_rows(notes, warnings):
    legacy = load_legacy_rows()
    managed = []
    seen = {}
    for note in notes:
        slug = note.get("slug")
        if not slug:
            warnings.append("Skipped %s: no slug." % note.get("filename"))
            continue
        if slug in seen:
            warnings.append("Duplicate slug '%s' in %s and %s; keeping %s."
                            % (slug, seen[slug], note.get("filename"), seen[slug]))
            continue
        seen[slug] = note.get("filename")
        managed.append(note)

    managed_hrefs = set("notes/%s.html" % n["slug"] for n in managed)
    rows = []
    for row in legacy:
        href = row.get("href")
        if href and href in managed_hrefs:
            # A managed note replaces the old hand-made row for the same page.
            continue
        rows.append({
            "year": row.get("year", ""),
            "title_html": row.get("title_html", ""),
            "description_html": row.get("description_html", ""),
            "href": href,
            "managed": False,
            "blank_before": bool(row.get("blank_before")),
        })
    for note in managed:
        rows.append(managed_row(note))

    # Stable sort by year keeps the existing order of rows from the same year.
    rows.sort(key=lambda r: _year_key(r["year"]))
    return rows, managed


_INDEX_ROW_RE = re.compile(
    r"<tr[^>]*>\s*<td[^>]*>(.*?)</td>\s*<td[^>]*>(.*?)</td>\s*<td[^>]*>(.*?)</td>\s*</tr>",
    re.S | re.I)
LEGACY_BACKUP_PATH = os.path.join(BASE_DIR, "content", "legacy_notes.backup.json")


def read_index_rows(index_path):
    """Return the data rows of an existing notes.html (header row skipped)."""
    text = _read(index_path)
    rows = []
    for m in _INDEX_ROW_RE.finditer(text):
        year, title_html, desc_html = (g.strip() for g in m.groups())
        if re.search(r"<b>\s*Year\s*</b>", year, re.I):
            continue
        hm = re.search(r'href\s*=\s*"([^"]+)"', title_html)
        rows.append({
            "year": html.unescape(year),
            "title_html": title_html,
            "description_html": desc_html,
            "href": hm.group(1) if hm else None,
        })
    return rows


def sync_legacy_from_index(out_dir, managed, warnings):
    """Copy hand edits in the live notes.html into content/legacy_notes.json.

    Every row on notes.html that is not a managed note becomes a legacy row,
    so a build keeps hand edits instead of reverting them. The previous
    legacy file is saved as content/legacy_notes.backup.json when it changes.
    Rows for managed notes still come from content/notes/*.txt; a hand edit
    to one of those rows is reported as a warning.
    """
    index_path = os.path.join(out_dir, "notes.html")
    if not os.path.exists(index_path):
        return 0
    try:
        rows = read_index_rows(index_path)
    except (OSError, UnicodeDecodeError) as exc:
        warnings.append("Could not read notes.html to save hand edits: %s" % exc)
        return 0
    if not rows:
        warnings.append("notes.html has no table rows; legacy_notes.json left as it was.")
        return 0
    old = load_legacy_rows()
    managed_by_href = dict(("notes/%s.html" % n["slug"], n) for n in managed if n.get("slug"))
    old_by_href = dict((r.get("href"), r) for r in old if r.get("href"))
    legacy = []
    for r in rows:
        note = managed_by_href.get(r["href"])
        if note is not None:
            want = managed_row(note)
            if (r["title_html"] != want["title_html"]
                    or r["description_html"] != want["description_html"]
                    or r["year"] != want["year"]):
                warnings.append("notes.html row for %s was edited by hand; it is rebuilt "
                                "from its note file, so make that change in the editor."
                                % r["href"])
            continue
        prev = old_by_href.get(r["href"])
        if prev and prev.get("blank_before"):
            r["blank_before"] = True
        legacy.append(r)
    if legacy == old:
        return len(legacy)
    if not legacy and old:
        warnings.append("notes.html has no hand-made rows; legacy_notes.json left as it was.")
        return len(old)
    if os.path.exists(LEGACY_PATH):
        _write(LEGACY_BACKUP_PATH, _read(LEGACY_PATH))
    _write(LEGACY_PATH, json.dumps(legacy, indent=2, ensure_ascii=False) + "\n")
    return len(legacy)


def render_index(rows):
    tpl = _read(INDEX_TEMPLATE)
    parts = []
    for i, r in enumerate(rows):
        if i > 0 and r.get("blank_before"):
            parts.append("\n")
        parts.append(_row_html(r["year"], r["title_html"], r["description_html"]))
    rows_html = "".join(parts)
    return tpl.replace("{{ROWS_HTML}}", rows_html)


def build(output=None):
    """Build all managed pages in all four categories.

    Returns a dict with output, pages, rows, warnings, indexes, skipped.
    notes.html is rewritten only when there is at least one managed note.
    families.html, counties.html and the home page are never rewritten.
    """
    out_dir, why = resolve_output_info(output)
    warnings = []
    pages = []
    skipped = []
    counts = {}
    written_targets = {}

    notes = load_all_notes("notes")
    _, managed = collect_rows(notes, [])
    if managed:
        # Keep hand edits made directly in notes.html (see sync_legacy_from_index).
        sync_legacy_from_index(out_dir, managed, warnings)
    rows, managed = collect_rows(notes, warnings)

    for cat in CATEGORY_KEYS:
        items = managed if cat == "notes" else load_all_notes(cat)
        folder_name = output_folder_name(cat, out_dir)
        seen = {}
        n = 0
        for note in items:
            slug = note.get("slug")
            if not slug:
                warnings.append("Skipped %s/%s: no slug." % (cat, note.get("filename")))
                continue
            if cat != "notes":
                if slug in seen:
                    warnings.append("Duplicate slug '%s' in %s (%s and %s); keeping %s."
                                    % (slug, cat, seen[slug], note.get("filename"), seen[slug]))
                    continue
                seen[slug] = note.get("filename")
            path = os.path.join(out_dir, folder_name, slug + ".html")
            key = os.path.normcase(os.path.abspath(path))
            if key in written_targets:
                warnings.append("%s/%s would overwrite %s written from %s; skipped."
                                % (cat, slug, os.path.relpath(path, out_dir),
                                   written_targets[key]))
                continue
            written_targets[key] = "%s/%s" % (cat, note.get("filename"))
            new_html = render_note_page(note, cat)
            existed = os.path.exists(path)
            if existed:
                try:
                    if _read(path) == new_html:
                        skipped.append(path)
                        n += 1
                        continue
                except (OSError, UnicodeDecodeError):
                    pass
            _write(path, new_html)
            pages.append(path)
            n += 1
        counts[cat] = n

    indexes = []
    index_path = os.path.join(out_dir, "notes.html")
    if managed:
        new_index = render_index(rows)
        if not (os.path.exists(index_path) and _read(index_path) == new_index):
            _write(index_path, new_index)
        indexes.append(index_path)
    return {
        "output": out_dir,
        "output_reason": why,
        "pages": pages,
        "unchanged": skipped,
        "index": index_path if managed else None,
        "indexes": indexes,
        "rows": len(rows),
        "counts": counts,
        "legacy": len(load_legacy_rows()),
        "warnings": warnings,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Build NRG notes, family, article and county pages from content/*/*.txt.")
    ap.add_argument("--output", "-o",
                    help="site folder to write into (default: the saved output folder, "
                         "else ../NRG, else ~/Downloads/NRG, else ./site)")
    ap.add_argument("--show-output", action="store_true",
                    help="print the output folder that would be used, and exit")
    args = ap.parse_args(argv)
    if args.show_output:
        path, why = resolve_output_info(args.output)
        print("%s (%s)" % (path, why))
        return 0
    try:
        result = build(args.output)
    except (BuildError, OSError, ValueError) as exc:
        sys.stderr.write("Build failed: %s\n" % exc)
        return 1
    print("Output folder: %s (%s)" % (result["output"], result["output_reason"]))
    for p in result["pages"]:
        print("  wrote %s" % p)
    for p in result["unchanged"]:
        print("  unchanged %s" % p)
    if result["index"]:
        print("  wrote %s (%d rows)" % (result["index"], result["rows"]))
    else:
        print("  notes.html not rewritten (no managed notes)")
    print("  families.html, counties.html and index.html are not changed by the builder.")
    for w in result["warnings"]:
        print("  warning: %s" % w)
    return 0



# ---------------------------------------------------------------- HTML import

def _strip_tags(fragment):
    text = re.sub(r"<[^>]+>", "", fragment or "")
    return html.unescape(text).strip()


def guess_category_from_path(path):
    """Guess the category from a site file path."""
    parts = os.path.normpath(path).split(os.sep)
    parent = parts[-2].lower() if len(parts) >= 2 else ""
    name = parts[-1].lower()
    if parent == "notes":
        return "notes"
    if parent in ("families", "family"):
        return "family"
    if parent == "articles":
        if name.endswith("-county.html") or "-county-" in name:
            return "counties"
        return "articles"
    return "notes"


def import_html_page(path, category=None):
    """Read an existing NRG .html page and return a note dict for editing.

    The constant header, navigation, footer and (for family pages) the
    signup/contribution block are removed. The remaining page content is kept
    as HTML (Format: html) so that tables, images and links survive unchanged.
    """
    raw = _read(path)
    raw = raw.replace("\r\n", "\n").replace("\r", "\n")
    if category is None:
        category = guess_category_from_path(path)
    slug = slugify(os.path.splitext(os.path.basename(path))[0])

    m = re.search(r"<title>(.*?)</title>", raw, re.S | re.I)
    page_title = _strip_tags(m.group(1)) if m else ""

    h1 = re.search(r"<h1[^>]*>(.*?)</h1>", raw, re.S | re.I)
    if not h1:
        raise BuildError("No <h1> heading found in %s" % os.path.basename(path))
    title = _strip_tags(h1.group(1))
    start = h1.end()
    # Family pages wrap the heading in <center>...</center>.
    after = raw[start:]
    m = re.match(r"\s*</center>", after)
    if m and "<center>" in raw[max(0, h1.start() - 20):h1.start()]:
        start += m.end()

    end = len(raw)
    surname = ""
    club = raw.find('<section class="nrg-club"', start)
    if club != -1:
        end = min(end, club)
        sm = re.search(r'data-surname="([^"]*)"', raw[club:club + 300])
        if sm:
            surname = html.unescape(sm.group(1))
    foot = raw.find('<a href="../index.html">\n<div class="divider-container">', start)
    if foot == -1:
        foot = raw.find('<div class="divider-container">', start)
        if foot != -1:
            a = raw.rfind("<a ", start, foot)
            foot = a if a != -1 else foot
    if foot != -1:
        end = min(end, foot)
    for marker in ("</td>\n</tr>\n</table>", "</body>"):
        k = raw.find(marker, start)
        if k != -1:
            end = min(end, k)
    region_end = end
    body = raw[start:end]
    lead = len(body) - len(body.lstrip("\n"))
    start += lead
    body = body.strip("\n")
    # Drop the blank spacer lines that sit just above the footer.
    body = re.sub(r"(\s*<br>\s*)+$", "", body).rstrip()

    home_link = ""
    home_label = ""
    nav = raw[:h1.start()]
    hm = re.search(r'history\.back\(\)">Back</a>\s*-\s*<a href="([^"]+)">([^<]*)</a>', nav)
    if hm and category == "articles":
        home_link, home_label = hm.group(1), _strip_tags(hm.group(2))

    region = raw[start:region_end]
    subtitle = ""
    if category == "notes":
        sm = re.match(r"\s*<h2[^>]*>(.*?)</h2>", body, re.S | re.I)
        if sm:
            subtitle = sm.group(1).strip()
            subtitle = re.sub(r"(\s*<br>\s*)+$", "", subtitle).strip()
            subtitle = _html_inline_to_markup(subtitle)
            body = body[sm.end():].lstrip("\n")

    note = {
        "title": title,
        "year": "",
        "slug": slug,
        "page_title": page_title if page_title and page_title != title else "",
        "subtitle": subtitle,
        "description": "",
        "surname": surname if category == "family" else "",
        "format": "html",
        "home_link": home_link,
        "home_label": home_label,
        "body": body + "\n",
        "filename": "",
        "category": category,
    }
    # Keep the original page so a rebuild changes only what Brian edits.
    note["_shell"] = {
        "source": raw,
        "start": start,
        "end": region_end,
        "h1": _strip_tags(h1.group(1)),
        "page_title": page_title,
        "subtitle": subtitle,
    }
    note["_body_html"] = body
    return note


def shell_path(category, slug):
    return os.path.join(content_dir(category), ".shells", slug + ".json")


def save_shell(category, slug, shell):
    import json as _json
    path = shell_path(category, slug)
    folder = os.path.dirname(path)
    if not os.path.isdir(folder):
        os.makedirs(folder)
    with open(path, "w", encoding="utf-8") as f:
        _json.dump(shell, f, ensure_ascii=False, indent=1)


def load_shell(category, slug):
    import json as _json
    path = shell_path(category, slug)
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return _json.load(f)
    except (ValueError, OSError):
        return None


def _same_body(a, b):
    """Compare bodies ignoring trailing blank lines and spacer <br> tags."""
    def norm(x):
        x = (x or "").strip()
        return re.sub(r"(\s*<br\s*/?>\s*)+$", "", x).rstrip()
    return norm(a) == norm(b)


def render_with_shell(note, shell):
    """Rebuild an imported page from its original HTML, replacing only the
    heading, browser title, subtitle and body when they were edited."""
    src = shell["source"]
    start, end = shell["start"], shell["end"]
    prefix, body, suffix = src[:start], src[start:end], src[end:]

    title = note.get("title") or ""
    if title and title != shell.get("h1"):
        m = None
        for m in re.finditer(r"(<h1[^>]*>)(.*?)(</h1>)", prefix, re.S | re.I):
            pass
        if m:
            prefix = prefix[:m.start(2)] + _inline(title) + prefix[m.end(2):]

    page_title = note.get("page_title") or title
    orig_page_title = shell.get("page_title") or ""
    if page_title and page_title != orig_page_title and not (
            not note.get("page_title") and shell.get("h1") == orig_page_title and title == shell.get("h1")):
        if not note.get("page_title") and title == shell.get("h1"):
            pass
        else:
            prefix = re.sub(r"(<title>).*?(</title>)",
                            lambda mm: mm.group(1) + html.escape(page_title, quote=False) + mm.group(2),
                            prefix, count=1, flags=re.S | re.I)

    subtitle = note.get("subtitle") or ""
    orig_sub = shell.get("subtitle") or ""
    if (note.get("format") or "").lower() == "html":
        new_body = (note.get("body") or "").strip("\n")
    else:
        new_body = body_to_html(note.get("body"))

    # Split the original region into leading space, the subtitle <h2> (notes),
    # the content, and the trailing spacer lines above the footer.
    lead_m = re.match(r"\s*", body)
    lead = lead_m.group(0)
    rest = body[len(lead):]
    head_part = ""
    if orig_sub:
        sm = re.match(r"<h2[^>]*>.*?</h2>\s*", rest, re.S | re.I)
        if sm:
            head_part = sm.group(0)
            rest = rest[sm.end():]
    trail_m = re.search(r"(?:\s|<br\s*/?>)*$", rest)
    trail = trail_m.group(0) if trail_m else ""
    content = rest[:len(rest) - len(trail)] if trail else rest

    if subtitle != orig_sub:
        if subtitle:
            head_part = "<h2>" + _inline(subtitle) + "</h2>\n\n"
        else:
            head_part = ""
    if not _same_body(new_body, content):
        content = new_body.rstrip()
    body = lead + head_part + content + trail
    rendered = prefix + body + suffix
    head = re.search(r"(<head\b[^>]*>)(.*?)(</head\s*>)", rendered, re.S | re.I)
    if head and not re.search(r"<meta\b[^>]*\bcharset\s*=", head.group(2), re.I):
        nl = "\r\n" if "\r\n" in rendered else "\n"
        rendered = (rendered[:head.end(1)] + nl + '\t<meta charset="utf-8">'
                    + rendered[head.end(1):])
    return rendered


def _html_inline_to_markup(fragment):
    s = fragment
    s = re.sub(r"<i>(.*?)</i>", r"*\1*", s, flags=re.S)
    s = re.sub(r"<em>(.*?)</em>", r"*\1*", s, flags=re.S)
    s = re.sub(r"<br\s*/?>", " ", s)
    s = re.sub(r"<[^>]+>", "", s)
    return html.unescape(s).strip()


def list_site_pages(site_dir, category):
    """Existing .html pages in the site folder for one category."""
    folder = os.path.join(site_dir, output_folder_name(category, site_dir))
    if not os.path.isdir(folder):
        return []
    names = sorted(f for f in os.listdir(folder) if f.lower().endswith(".html"))
    if category in ("articles", "counties"):
        # Articles and counties share the articles/ folder.
        county_names = set(f for f in names
                           if f.lower().endswith("-county.html") or "-county-" in f.lower())
        if category == "counties":
            names = [f for f in names if f in county_names]
        else:
            names = [f for f in names if f not in county_names]
    return [os.path.join(folder, f) for f in names]


# ---------------------------------------------------------------- git helpers

def is_git_repo(folder):
    return os.path.isdir(os.path.join(folder, ".git")) or os.path.isfile(
        os.path.join(folder, ".git"))


def run_git(folder, args):
    """Run git in folder. Returns (returncode, combined_output).

    Uses Popen/communicate so it works on Python 3.6.
    """
    import subprocess
    try:
        proc = subprocess.Popen(["git"] + list(args), cwd=folder,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except OSError as exc:
        return 1, "Could not run git: %s" % exc
    out, err = proc.communicate()
    text = (out or b"").decode("utf-8", "replace") + (err or b"").decode("utf-8", "replace")
    return proc.returncode, text.strip()


if __name__ == "__main__":
    sys.exit(main())
