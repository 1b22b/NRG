#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ctb_import.py - read CherryTree .ctb files (SQLite databases) using only the
Python standard library (sqlite3 + xml.etree.ElementTree).

Works with Python 3.6+.

Command line:
    python3 ctb_import.py "Primary Source Series.ctb" --list
    python3 ctb_import.py "Primary Source Series.ctb" --node 54
    python3 ctb_import.py "Primary Source Series.ctb" --search drake

The extracted text uses the same plain-text markup as content/notes/*.txt:
    *italics*      **bold**      ==yellow highlight==
    ++purple highlight++         ^superscript^
Lines that are small text in CherryTree (Brian's [F] footnotes) are kept as-is;
the builder shows any line starting with [F] in small type.
"""
import argparse
import sqlite3
import sys
import xml.etree.ElementTree as ET

# CherryTree stores colours as 16 bits per channel (#RRRRGGGGBBBB).
YELLOW = "#f8f8e4e45c5c"
PURPLE = "#c0c06161cbcb"


def _short_colour(value):
    h = (value or "").lstrip("#").lower()
    if len(h) == 12:
        return "#" + h[0:2] + h[4:6] + h[8:10]
    return "#" + h


def open_ctb(path):
    conn = sqlite3.connect(path)
    names = set(r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"))
    if "node" not in names:
        conn.close()
        raise ValueError("Not a CherryTree .ctb database (no 'node' table): %s" % path)
    return conn


def list_nodes(path):
    """Return nodes in tree order as dicts: id, name, father, depth, path."""
    conn = open_ctb(path)
    try:
        nodes = {}
        for nid, name in conn.execute("SELECT node_id, name FROM node"):
            nodes[nid] = name or ""
        children = {}
        placed = set()
        try:
            rows = conn.execute(
                "SELECT node_id, father_id, sequence FROM children "
                "ORDER BY father_id, sequence").fetchall()
        except sqlite3.Error:
            rows = []
        for nid, father, seq in rows:
            children.setdefault(father or 0, []).append(nid)
            placed.add(nid)
    finally:
        conn.close()

    result = []
    seen = set()

    def walk(father, depth, prefix):
        for nid in children.get(father, []):
            if nid in seen or nid not in nodes:
                continue
            seen.add(nid)
            name = nodes[nid]
            full = prefix + " / " + name if prefix else name
            result.append({"id": nid, "name": name, "depth": depth, "path": full})
            walk(nid, depth + 1, full)

    walk(0, 0, "")
    # Nodes missing from the children table (or orphaned) are listed at the end.
    for nid in sorted(nodes):
        if nid not in seen:
            result.append({"id": nid, "name": nodes[nid], "depth": 0,
                           "path": nodes[nid]})
    return result


def _node_xml(path, node_id):
    conn = open_ctb(path)
    try:
        row = conn.execute("SELECT name, txt FROM node WHERE node_id=?",
                           (int(node_id),)).fetchone()
    finally:
        conn.close()
    if row is None:
        raise KeyError("No node with id %s" % node_id)
    return row[0] or "", row[1] or ""


def _wrap(text, before, after):
    """Wrap text in markers, keeping leading/trailing whitespace outside."""
    if not text.strip():
        return text
    lead = text[:len(text) - len(text.lstrip())]
    trail = text[len(text.rstrip()):]
    return lead + before + text.strip() + after + trail


def _segment_markup(text, attrib):
    style = attrib.get("style", "")
    scale = attrib.get("scale", "")
    bg = attrib.get("background", "")
    # Apply innermost first.
    if style == "italic":
        text = _wrap(text, "*", "*")
    elif style == "bold":
        text = _wrap(text, "**", "**")
    if scale == "sup":
        text = _wrap(text, "^", "^")
    if bg:
        if bg.lower() == PURPLE:
            text = _wrap(text, "++", "++")
        else:
            # Yellow and any other highlight colour become ==highlight==.
            text = _wrap(text, "==", "==")
    return text


def node_to_markup(xml_text):
    """Convert a CherryTree node XML string to plain-text markup."""
    if not xml_text.strip():
        return ""
    root = ET.fromstring(xml_text)
    pieces = []
    for el in root:
        text = el.text or ""
        if el.tag == "rich_text":
            pieces.append(_segment_markup(text, el.attrib))
        elif el.tag in ("encoded_png", "table", "codebox"):
            pieces.append("")
        else:
            pieces.append(text)
    body = "".join(pieces)
    body = body.lstrip("\n")
    body = body.rstrip()
    return body + "\n" if body else ""


def get_node(path, node_id):
    """Return (name, markup_text) for one node."""
    name, xml_text = _node_xml(path, node_id)
    return name, node_to_markup(xml_text)


def find_nodes(path, query):
    q = (query or "").lower()
    return [n for n in list_nodes(path)
            if q in n["name"].lower() or q == str(n["id"])]


def main(argv=None):
    ap = argparse.ArgumentParser(description="List or extract nodes from a CherryTree .ctb file.")
    ap.add_argument("ctb", help="path to the .ctb file")
    ap.add_argument("--list", action="store_true", help="list all nodes in tree order")
    ap.add_argument("--node", help="node id to extract")
    ap.add_argument("--search", help="list nodes whose name contains this text")
    args = ap.parse_args(argv)

    if args.node is not None:
        name, text = get_node(args.ctb, args.node)
        sys.stdout.write("# %s (node %s)\n" % (name, args.node))
        sys.stdout.write(text)
        return 0
    nodes = find_nodes(args.ctb, args.search) if args.search else list_nodes(args.ctb)
    for n in nodes:
        sys.stdout.write("%5s  %s%s\n" % (n["id"], "    " * n["depth"], n["name"]))
    sys.stdout.write("%d node(s)\n" % len(nodes))
    return 0


if __name__ == "__main__":
    sys.exit(main())
