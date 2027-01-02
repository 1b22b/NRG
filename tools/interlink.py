#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
interlink.py - link the first mention of a name (or other text) on each page
of the New River Genealogy site to that person's or topic's page.

    python3 tools/interlink.py "George Percy" families/percy.html
    python3 tools/interlink.py "George Percy" families/percy.html --apply
    python3 tools/interlink.py --batch links.csv

Nothing is changed unless --apply is given: by default the script only shows
what it would change (a dry run).

Runs on Python 3.6+ and uses only the standard library.
"""
import argparse
import csv
import html
import io
import os
import posixpath
import re
import sys
from urllib.parse import unquote, urlsplit

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_ROOT = os.path.dirname(SCRIPT_DIR)
BUILDER_REL = "tools/nrg-page-builder"

# Folders that are never searched (relative to the site root).
DEFAULT_EXCLUDE_DIRS = ("tools", "searchapp", "games", "downloads", "images",
                        "fonts", ".git", "node_modules")
# Index / listing pages left out by default; --include-indexes adds them.
DEFAULT_EXCLUDE_FILES = ("notes.html", "families.html", "counties.html",
                         "letters/index.html", "letters/dunmore-index.html",
                         "jhj.html")

SITE_HOSTS = ("newrivergenealogy.org", "www.newrivergenealogy.org")

# Builder categories: content folder -> folder of the built pages.
BUILDER_CATEGORIES = (("notes", "notes"), ("family", "families"),
                      ("articles", "articles"), ("counties", "articles"))

VOID_TAGS = set(["area", "base", "br", "col", "embed", "hr", "img", "input",
                 "link", "meta", "param", "source", "track", "wbr"])
SKIP_TAGS = set(["head", "title", "script", "style", "textarea", "noscript",
                 "template", "svg", "select", "option", "button", "nav",
                 "header", "a"])
HEADING_TAGS = set(["h1", "h2", "h3", "h4", "h5", "h6"])

TAG_RE = re.compile(
    r"<!--.*?-->"
    r"|<![^>]*>"
    r"|<\?.*?\?>"
    r"|<(/?)([A-Za-z][A-Za-z0-9:-]*)((?:[^>\"']|\"[^\"]*\"|'[^']*')*)>",
    re.S)
ATTR_RE = re.compile(
    r"""([A-Za-z_:][-A-Za-z0-9_:.]*)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))""")
HREF_ATTR_RE = re.compile(
    r"""(\shref\s*=\s*)(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))""", re.I)


class InterlinkError(Exception):
    pass


# ----------------------------------------------------------------- files

def read_text(path):
    with open(path, "rb") as f:
        data = f.read()
    return data.decode("utf-8")


def write_text(path, text):
    data = text.encode("utf-8")
    tmp = path + ".interlink-tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    try:
        os.chmod(tmp, os.stat(path).st_mode)
    except OSError:
        pass
    os.replace(tmp, path)


def rel_posix(path, root):
    return os.path.relpath(path, root).replace(os.sep, "/")


# ----------------------------------------------------------------- links

def normalize_target(target, root):
    """Turn the target given on the command line into a site-root path."""
    t = target.strip().replace("\\", "/")
    parts = urlsplit(t)
    if parts.scheme in ("http", "https") and parts.netloc.lower() in SITE_HOSTS:
        t = parts.path
    elif parts.scheme:
        raise InterlinkError("Target must be a page on this site: %s" % target)
    t = unquote(t.split("#")[0].split("?")[0]).lstrip("/")
    t = posixpath.normpath(t)
    if t.startswith("../"):
        raise InterlinkError("Target is outside the site: %s" % target)
    full = os.path.join(root, t)
    if os.path.isdir(full):
        t = posixpath.join(t, "index.html")
    return t


def resolve_href(href, page_rel):
    """Site-root path an href on page_rel points to, or None if external."""
    h = html.unescape(href).strip()
    if not h or h.startswith("#"):
        return None
    parts = urlsplit(h)
    if parts.scheme or parts.netloc:
        if parts.scheme in ("http", "https") and parts.netloc.lower() in SITE_HOSTS:
            path = parts.path
        else:
            return None
        base = ""
    else:
        path = parts.path
        base = None
    path = unquote(path)
    if not path:
        return None
    if path.startswith("/"):
        full = path.lstrip("/")
    elif base is None:
        full = posixpath.join(posixpath.dirname(page_rel), path)
    else:
        full = path
    full = posixpath.normpath(full)
    if full in (".", ""):
        full = "index.html"
    if full.endswith("/"):
        full += "index.html"
    if os.path.isdir(os.path.join(CURRENT_ROOT[0], full)):
        full = posixpath.join(full, "index.html")
    return full


CURRENT_ROOT = [""]


def relative_href(target_rel, page_rel):
    start = posixpath.dirname(page_rel) or "."
    return posixpath.relpath(target_rel, start)


def html_links_to(text, page_rel, target_rel):
    for m in TAG_RE.finditer(text):
        if m.group(2) is None or m.group(1):
            continue
        for a in ATTR_RE.finditer(m.group(3) or ""):
            if a.group(1).lower() != "href":
                continue
            val = a.group(2)
            if val is None:
                val = a.group(3)
            if val is None:
                val = a.group(4)
            if resolve_href(val or "", page_rel) == target_rel:
                return True
    return False


# ----------------------------------------------------------------- HTML scan

def html_segments(text, include_headings=False):
    """Yield (start, end) spans of body text that may be linked."""
    lower = text.lower()
    body_open = re.search(r"<body\b", lower)
    if body_open:
        body_start = body_open.start()
    else:
        head_close = lower.find("</head")
        body_start = head_close if head_close != -1 else 0
    body_close = lower.rfind("</body")
    body_end = body_close if body_close != -1 else len(text)

    stack = []
    pos = 0
    for m in TAG_RE.finditer(text):
        if m.start() >= body_end:
            break
        if m.start() > pos and pos >= body_start and not _blocked(stack, include_headings):
            yield (pos, m.start())
        pos = max(pos, m.end())
        if m.group(2) is None:
            continue  # comment or declaration
        name = m.group(2).lower()
        closing = bool(m.group(1))
        if closing:
            for i in range(len(stack) - 1, -1, -1):
                if stack[i] == name:
                    del stack[i:]
                    break
        else:
            attrs = m.group(3) or ""
            if name in VOID_TAGS or attrs.rstrip().endswith("/"):
                continue
            if name == "body":
                continue
            stack.append(name)
    if pos < body_end and pos >= body_start and not _blocked(stack, include_headings):
        yield (pos, body_end)


def _blocked(stack, include_headings):
    for name in stack:
        if name in SKIP_TAGS:
            return True
        if not include_headings and name in HEADING_TAGS:
            return True
    return False


def make_matcher(needle, ignore_case):
    flags = re.IGNORECASE if ignore_case else 0
    pattern = re.escape(needle)
    # Whole words: no letter, digit or underscore right before or after.
    if needle[:1].isalnum() or needle[:1] == "_":
        pattern = r"(?<!\w)" + pattern
    if needle[-1:].isalnum() or needle[-1:] == "_":
        pattern = pattern + r"(?!\w)"
    return re.compile(pattern, flags)


def find_in_html(text, matcher, include_headings=False, blocked_spans=()):
    for start, end in html_segments(text, include_headings):
        for m in matcher.finditer(text, start, end):
            if any(a <= m.start() < b for a, b in blocked_spans):
                continue
            return m
    return None


# ----------------------------------------------------------------- text sources

def split_source(text):
    """Return (header_end_offset, format) for a builder content file."""
    fmt = ""
    offset = 0
    lines = text.split("\n")
    body_start = None
    for line in lines:
        stripped = line.strip()
        if stripped == "---":
            body_start = offset + len(line) + 1
            break
        if stripped:
            m = re.match(r"^\s*([A-Za-z][A-Za-z ]*?)\s*:\s?(.*)$", line)
            if m and m.group(1).strip().lower() in (
                    "title", "year", "slug", "page title", "subtitle",
                    "description", "surname", "format", "home link",
                    "home label"):
                if m.group(1).strip().lower() == "format":
                    fmt = m.group(2).strip().lower()
            else:
                body_start = 0
                break
        offset += len(line) + 1
    if body_start is None:
        body_start = len(text)
    return min(body_start, len(text)), fmt


MD_LINK_RE = re.compile(r"\[[^\[\]\n]*\]\([^)\n]*\)")
MD_TARGET_RE = re.compile(r"\]\(([^)\n]*)\)")


def md_links_to(body, page_rel, target_rel):
    for m in MD_TARGET_RE.finditer(body):
        if resolve_href(m.group(1).strip(), page_rel) == target_rel:
            return True
    return False


def find_in_markdown(text, body_start, matcher):
    blocked = [(m.start(), m.end()) for m in MD_LINK_RE.finditer(text, body_start)]
    # Raw HTML inside a plain-text body (rare) is handled by the HTML rules.
    for start, end in html_segments("<body>" + text[body_start:], True):
        pass
    pos = body_start
    while pos < len(text):
        m = matcher.search(text, pos)
        if not m:
            return None
        if any(a <= m.start() < b for a, b in blocked):
            pos = m.start() + 1
            continue
        # Inside a raw HTML tag or anchor?
        if _markdown_position_blocked(text, body_start, m.start()):
            pos = m.start() + 1
            continue
        return m
    return None


def _markdown_position_blocked(text, body_start, index):
    frag = "<body>" + text[body_start:]
    idx = index - body_start + len("<body>")
    for start, end in html_segments(frag, False):
        if start <= idx < end:
            return False
    # Only treat as blocked if the body actually contains tags.
    return "<" in text[body_start:]


# ----------------------------------------------------------------- managed pages

def load_managed(root):
    """Map built page path -> dict(source=..., category=...)."""
    managed = {}
    base = os.path.join(root, BUILDER_REL, "content")
    for category, folder in BUILDER_CATEGORIES:
        cdir = os.path.join(base, category)
        if not os.path.isdir(cdir):
            continue
        if category == "family":
            if (os.path.isdir(os.path.join(root, "family"))
                    and not os.path.isdir(os.path.join(root, "families"))):
                folder = "family"
        for name in sorted(os.listdir(cdir)):
            if not name.endswith(".txt"):
                continue
            path = os.path.join(cdir, name)
            try:
                text = read_text(path)
            except (OSError, UnicodeDecodeError):
                continue
            slug = _source_slug(text, name)
            if not slug:
                continue
            page = folder + "/" + slug + ".html"
            managed[page] = {"source": path, "category": category}
    return managed


def _slugify(text):
    text = (text or "").strip().lower()
    text = text.replace("'", "").replace("\u2019", "")
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")


def _source_slug(text, filename):
    fields_slug = ""
    for line in text.replace("\r\n", "\n").split("\n"):
        if line.strip() == "---":
            break
        m = re.match(r"^\s*slug\s*:\s?(.*)$", line, re.I)
        if m:
            fields_slug = m.group(1).strip()
            break
        if line.strip() and not re.match(r"^\s*[A-Za-z][A-Za-z ]*?\s*:", line):
            break
    stem = os.path.splitext(filename)[0]
    return _slugify(fields_slug or stem)


# ----------------------------------------------------------------- rules

class Rule(object):
    def __init__(self, needle, target=None, replacement=None):
        self.needle = needle
        self.target = target
        self.replacement = replacement


def read_batch(path):
    rules = []
    with open(path, "rb") as f:
        raw = f.read().decode("utf-8-sig")
    delim = "\t" if path.lower().endswith((".tsv", ".tab")) else None
    if delim is None:
        first = next((l for l in raw.splitlines() if l.strip()
                      and not l.lstrip().startswith("#")), "")
        delim = "\t" if "\t" in first else ","
    reader = csv.reader(io.StringIO(raw), delimiter=delim)
    for n, row in enumerate(reader, 1):
        if not row or not "".join(row).strip():
            continue
        if row[0].lstrip().startswith("#"):
            continue
        cells = [c.strip() for c in row]
        if n == 1 and cells[0].lower() in ("text", "find", "name"):
            continue
        if len(cells) < 2 or not cells[0] or not cells[1]:
            raise InterlinkError("%s line %d: need text and target" % (path, n))
        replacement = cells[2] if len(cells) > 2 and cells[2] else None
        rules.append((cells[0], cells[1], replacement))
    return rules


# ----------------------------------------------------------------- pages

def list_pages(root, only, excludes, include_indexes):
    pages = []
    only = [o.strip("/").replace("\\", "/") for o in only if o.strip("/")]
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = rel_posix(dirpath, root)
        if rel_dir == ".":
            rel_dir = ""
        keep = []
        for d in dirnames:
            rd = (rel_dir + "/" + d) if rel_dir else d
            if d.startswith("."):
                continue
            if any(rd == e or rd.startswith(e + "/") for e in DEFAULT_EXCLUDE_DIRS):
                continue
            keep.append(d)
        dirnames[:] = sorted(keep)
        for fn in sorted(filenames):
            if not fn.lower().endswith((".html", ".htm")):
                continue
            rel = (rel_dir + "/" + fn) if rel_dir else fn
            if not include_indexes and rel in DEFAULT_EXCLUDE_FILES:
                continue
            if any(rel == e or rel.startswith(e.rstrip("/") + "/") for e in excludes):
                continue
            if only and not any(rel == o or rel.startswith(o + "/")
                                or posixpath.dirname(rel) == o for o in only):
                continue
            pages.append(rel)
    return pages


def snippet(text, start, end, new_piece, width=45):
    a = max(0, start - width)
    b = min(len(text), end + width)
    before = text[a:start]
    after = text[end:b]
    clean = lambda s: re.sub(r"\s+", " ", s)
    pre = ("..." if a > 0 else "") + clean(before)
    post = clean(after) + ("..." if b < len(text) else "")
    return (pre + text[start:end] + post,
            pre + new_piece + post)


# ----------------------------------------------------------------- main work

def process_rule(rule, root, pages, managed, opts, changes, report):
    matcher = make_matcher(rule.needle, opts.ignore_case)
    target = rule.target
    stats = {"changed": 0, "already": 0, "self": 0, "sources": 0}

    for page in pages:
        path = os.path.join(root, page)
        if target is not None and page == target:
            stats["self"] += 1
            continue
        text = changes.get(page)
        if text is None:
            try:
                text = read_text(path)
            except UnicodeDecodeError:
                report.append("  skipped %s (not UTF-8 text)" % page)
                continue
        info = managed.get(page)
        src_text = None
        src_rel = None
        if info:
            src_rel = rel_posix(info["source"], root)
            src_text = changes.get(src_rel)
            if src_text is None:
                src_text = read_text(info["source"])

        m = find_in_html(text, matcher, opts.include_headings)
        if not m:
            continue

        if target is not None:
            linked = html_links_to(text, page, target)
            if not linked and src_text is not None:
                body_start, fmt = split_source(src_text)
                if fmt == "html":
                    linked = html_links_to(src_text[body_start:], page, target)
                else:
                    linked = (md_links_to(src_text[body_start:], page, target)
                              or html_links_to(src_text[body_start:], page, target))
            if linked:
                stats["already"] += 1
                report.append("  already linked: %s" % page)
                continue

        href = relative_href(target, page) if target is not None else None
        new_piece = build_replacement(rule, m.group(0), href, html_mode=True)
        new_text = text[:m.start()] + new_piece + text[m.end():]
        b, a = snippet(text, m.start(), m.end(), new_piece)
        changes[page] = new_text
        stats["changed"] += 1
        report.append("  %s" % page)
        report.append("      before: %s" % b)
        report.append("      after:  %s" % a)

        if src_text is not None:
            body_start, fmt = split_source(src_text)
            src_href = href
            if fmt == "html":
                sm = find_in_html("<body>" + src_text[body_start:], matcher,
                                  opts.include_headings)
                if sm:
                    s0 = sm.start() - len("<body>") + body_start
                    s1 = sm.end() - len("<body>") + body_start
                    piece = build_replacement(rule, src_text[s0:s1], src_href, True)
                    changes[src_rel] = src_text[:s0] + piece + src_text[s1:]
                    stats["sources"] += 1
                    report.append("      source: %s (HTML body)" % src_rel)
                else:
                    report.append("      WARNING: %s has no matching text; a rebuild "
                                  "would remove this link" % src_rel)
            else:
                sm = find_in_markdown(src_text, body_start, matcher)
                if sm:
                    piece = build_replacement(rule, sm.group(0), src_href, False)
                    changes[src_rel] = (src_text[:sm.start()] + piece
                                        + src_text[sm.end():])
                    stats["sources"] += 1
                    report.append("      source: %s -> %s" % (src_rel, piece))
                else:
                    report.append("      WARNING: %s has no matching text; a rebuild "
                                  "would remove this link" % src_rel)
    return stats


def build_replacement(rule, matched, href, html_mode):
    if rule.replacement is not None:
        rep = rule.replacement
        if href is not None:
            rep = rep.replace("{href}", href)
        if not html_mode and href is not None and rep == rule.replacement and "{href}" not in rule.replacement:
            pass
        return rep
    if html_mode:
        return '<a href="%s">%s</a>' % (html.escape(href, quote=True), matched)
    return "[%s](%s)" % (matched, href)


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="interlink.py",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description=(
            "Link the first mention of a name on each page to that person's page.\n"
            "By default nothing is changed: the script only shows what it would do.\n"
            "Add --apply to write the changes."),
        epilog=(
            "Examples:\n"
            "  Preview linking \"George Percy\" to the Percy family page:\n"
            "    python3 tools/interlink.py \"George Percy\" families/percy.html\n"
            "  Make those changes:\n"
            "    python3 tools/interlink.py \"George Percy\" families/percy.html --apply\n"
            "  Several names at once, listed in a file (one per line: text,target):\n"
            "    python3 tools/interlink.py --batch links.csv\n"
            "    python3 tools/interlink.py --batch links.csv --apply\n"
            "  Only notes and articles:\n"
            "    python3 tools/interlink.py \"John Smith\" families/people/smith-john.html --only notes,articles\n"
            "  Match any capitalization (the page keeps its own spelling):\n"
            "    python3 tools/interlink.py \"pocahontas\" families/people/pocahontas.html --ignore-case\n"
            "  Plain replacement instead of a link:\n"
            "    python3 tools/interlink.py \"old wording\" --replace \"new wording\"\n"
            "\n"
            "The target is given from the site's top folder; each page gets the right\n"
            "relative link (../ is added for pages in subfolders).\n"
            "Only the first matching mention in each page's body text is linked.\n"
            "Skipped: the <head>, page titles, scripts, styles, forms, navigation,\n"
            "text already inside a link, attributes, and headings (unless\n"
            "--include-headings). The target page itself and any page that already\n"
            "links to the target are left alone. Matches are whole words and\n"
            "case-sensitive unless --ignore-case is used.\n"
            "Not searched by default: tools/, searchapp/, games/, downloads/, images/,\n"
            "fonts/, and the index pages notes.html, families.html, counties.html,\n"
            "letters/index.html, letters/dunmore-index.html and jhj.html.\n"
            "Pages made by the page builder are also updated in their .txt source in\n"
            "tools/nrg-page-builder/content/, so the link stays after \"Build Site\"."))
    ap.add_argument("text", nargs="?", help="text to find, e.g. \"George Percy\"")
    ap.add_argument("target", nargs="?",
                    help="page to link to, from the site root, e.g. families/percy.html")
    ap.add_argument("--batch", metavar="FILE",
                    help="CSV or TSV file with one 'text,target' per line")
    ap.add_argument("--replace", metavar="TEXT",
                    help="use this replacement instead of a link; {href} becomes the "
                         "relative link to the target")
    ap.add_argument("--apply", action="store_true",
                    help="write the changes (default: preview only)")
    ap.add_argument("--ignore-case", action="store_true",
                    help="match regardless of capitalization")
    ap.add_argument("--include-headings", action="store_true",
                    help="also allow links inside headings (h1-h6)")
    ap.add_argument("--include-indexes", action="store_true",
                    help="also search the index pages (notes.html, families.html, ...)")
    ap.add_argument("--only", metavar="FOLDERS", default="",
                    help="only search these folders or files, comma-separated, "
                         "e.g. notes,articles")
    ap.add_argument("--exclude", metavar="PATH", action="append", default=[],
                    help="skip this file or folder (may be repeated)")
    ap.add_argument("--root", metavar="DIR", default=DEFAULT_ROOT,
                    help="site folder (default: the folder that contains tools/)")
    ap.add_argument("--show-already-linked", action="store_true",
                    help="list pages skipped because they already link to the target")
    opts = ap.parse_args(argv)

    root = os.path.abspath(opts.root)
    CURRENT_ROOT[0] = root
    if not os.path.isdir(root):
        sys.stderr.write("Site folder not found: %s\n" % root)
        return 2

    try:
        raw_rules = []
        if opts.batch:
            if opts.text or opts.target:
                raise InterlinkError("Use either --batch or text and target, not both.")
            raw_rules = read_batch(opts.batch)
        else:
            if not opts.text:
                raise InterlinkError("Give the text to find, or use --batch FILE.")
            if not opts.target and opts.replace is None:
                raise InterlinkError("Give the page to link to, e.g. families/percy.html")
            raw_rules = [(opts.text, opts.target, opts.replace)]
        rules = []
        for needle, target, replacement in raw_rules:
            if replacement is None and opts.replace is not None and not opts.batch:
                replacement = opts.replace
            t = normalize_target(target, root) if target else None
            if t is not None and not os.path.exists(os.path.join(root, t)):
                print("Note: target %s does not exist (yet)." % t)
            if replacement is None and t is None:
                raise InterlinkError("No target for \"%s\"." % needle)
            rules.append(Rule(needle, t, replacement))
    except (InterlinkError, OSError) as exc:
        sys.stderr.write("Error: %s\n" % exc)
        return 2

    only = [o for o in opts.only.split(",") if o.strip()]
    excludes = [e.strip("/").replace("\\", "/") for e in opts.exclude]
    pages = list_pages(root, only, excludes, opts.include_indexes)
    managed = load_managed(root)

    changes = {}
    total = 0
    for rule in rules:
        label = "\"%s\"" % rule.needle
        if rule.target:
            label += " -> %s" % rule.target
        if rule.replacement is not None:
            label += " (replacement: %s)" % rule.replacement
        print("%s %s" % ("Preview:" if not opts.apply else "Applying:", label))
        report = []
        stats = process_rule(rule, root, pages, managed, opts, changes, report)
        for line in report:
            if line.startswith("  already linked") and not opts.show_already_linked:
                continue
            print(line)
        print("  %d page(s) %s; %d builder source file(s); %d already linked; "
              "%d target page skipped." % (
                  stats["changed"], "changed" if opts.apply else "would change",
                  stats["sources"], stats["already"], stats["self"]))
        total += stats["changed"]
        print("")

    if opts.apply:
        for rel, text in sorted(changes.items()):
            write_text(os.path.join(root, rel), text)
        print("Wrote %d file(s). %d page change(s) in total." % (len(changes), total))
    else:
        print("Dry run: nothing was changed. %d page change(s) in total. "
              "Add --apply to write them." % total)
    return 0


if __name__ == "__main__":
    sys.exit(main())
