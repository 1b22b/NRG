#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
nrg_editor.py - desktop editor for New River Genealogy pages.

    python3 nrg_editor.py

Four categories, one tab each: Notes, Family Pages, Articles, Counties.
Edit only the variable content of each page (title, slug, body, ...). The
constant header, navigation and footer come from templates/ and are added
when you click Build Site.

Python 3.6+; standard library and tkinter only.
"""
import os
import sys
import webbrowser

try:
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox
except ImportError:
    sys.stderr.write(
        "Tkinter is not installed.\n"
        "On Linux Mint, run:  sudo apt install python3-tk\n")
    sys.exit(1)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_nrg
import ctb_import


class NodePicker(tk.Toplevel):
    """Searchable list of nodes in a .ctb file."""

    def __init__(self, master, ctb_path):
        tk.Toplevel.__init__(self, master)
        self.title("Choose a node - " + os.path.basename(ctb_path))
        self.geometry("640x480")
        self.transient(master)
        self.ctb_path = ctb_path
        self.result = None
        self.nodes = ctb_import.list_nodes(ctb_path)
        self.shown = []

        top = ttk.Frame(self, padding=8)
        top.pack(fill="x")
        ttk.Label(top, text="Search:").pack(side="left")
        self.query = tk.StringVar()
        entry = ttk.Entry(top, textvariable=self.query)
        entry.pack(side="left", fill="x", expand=True, padx=6)
        self.query.trace("w", lambda *a: self.refresh())

        mid = ttk.Frame(self, padding=(8, 0))
        mid.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(mid, columns=("id", "name"), show="headings",
                                 selectmode="browse")
        self.tree.heading("id", text="Node")
        self.tree.heading("name", text="Name")
        self.tree.column("id", width=60, anchor="e", stretch=False)
        self.tree.column("name", width=520, anchor="w")
        vsb = ttk.Scrollbar(mid, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", lambda e: self.choose())
        self.tree.bind("<Return>", lambda e: self.choose())

        bottom = ttk.Frame(self, padding=8)
        bottom.pack(fill="x")
        self.count = ttk.Label(bottom, text="")
        self.count.pack(side="left")
        ttk.Button(bottom, text="Cancel", command=self.destroy).pack(side="right")
        ttk.Button(bottom, text="Import Selected Node",
                   command=self.choose).pack(side="right", padx=6)

        self.refresh()
        entry.focus_set()
        self.grab_set()

    def refresh(self):
        q = self.query.get().strip().lower()
        self.tree.delete(*self.tree.get_children())
        self.shown = []
        for n in self.nodes:
            if q and q not in n["name"].lower() and q != str(n["id"]):
                continue
            label = "    " * n["depth"] + n["name"]
            self.tree.insert("", "end", iid=str(n["id"]), values=(n["id"], label))
            self.shown.append(n)
        self.count.config(text="%d of %d nodes" % (len(self.shown), len(self.nodes)))
        kids = self.tree.get_children()
        if kids:
            self.tree.selection_set(kids[0])
            self.tree.focus(kids[0])

    def choose(self):
        sel = self.tree.selection()
        if not sel:
            return
        self.result = int(sel[0])
        self.destroy()


class HtmlPicker(tk.Toplevel):
    """Searchable list of existing .html pages in the site folder."""

    def __init__(self, master, paths, folder_label):
        tk.Toplevel.__init__(self, master)
        self.title("Import an existing page from " + folder_label)
        self.geometry("560x480")
        self.transient(master)
        self.paths = paths
        self.result = None

        top = ttk.Frame(self, padding=8)
        top.pack(fill="x")
        ttk.Label(top, text="Search:").pack(side="left")
        self.query = tk.StringVar()
        entry = ttk.Entry(top, textvariable=self.query)
        entry.pack(side="left", fill="x", expand=True, padx=6)
        self.query.trace("w", lambda *a: self.refresh())

        mid = ttk.Frame(self, padding=(8, 0))
        mid.pack(fill="both", expand=True)
        self.listbox = tk.Listbox(mid, exportselection=False)
        vsb = ttk.Scrollbar(mid, orient="vertical", command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=vsb.set)
        self.listbox.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        self.listbox.bind("<Double-1>", lambda e: self.choose())
        self.listbox.bind("<Return>", lambda e: self.choose())

        bottom = ttk.Frame(self, padding=8)
        bottom.pack(fill="x")
        ttk.Button(bottom, text="Browse for a file...",
                   command=self.browse).pack(side="left")
        ttk.Button(bottom, text="Cancel", command=self.destroy).pack(side="right")
        ttk.Button(bottom, text="Import Selected Page",
                   command=self.choose).pack(side="right", padx=6)
        self.shown = []
        self.browse_dir = None
        self.refresh()
        entry.focus_set()
        self.grab_set()

    def refresh(self):
        q = self.query.get().strip().lower()
        self.listbox.delete(0, "end")
        self.shown = []
        for p in self.paths:
            name = os.path.basename(p)
            if q and q not in name.lower():
                continue
            self.listbox.insert("end", name)
            self.shown.append(p)
        if self.shown:
            self.listbox.selection_set(0)

    def choose(self):
        sel = self.listbox.curselection()
        if not sel:
            return
        self.result = self.shown[sel[0]]
        self.destroy()

    def browse(self):
        path = filedialog.askopenfilename(
            parent=self, title="Choose an existing .html page",
            filetypes=[("HTML pages", "*.html"), ("All files", "*.*")])
        if path:
            self.result = path
            self.destroy()


# Fields shown for each category: (label, key)
COMMON_TOP = (("Title", "title"), ("Filename / Slug", "slug"),
              ("Browser Tab Title (optional)", "page_title"))
CATEGORY_FIELDS = {
    "notes": (("Year", "year"), ("Subtitle / Source Line", "subtitle"),
              ("Index Description", "description")),
    "family": (("Surname (for the signup form; blank = guess from title)", "surname"),
               ("Subtitle (optional)", "subtitle")),
    "articles": (("Subtitle (optional)", "subtitle"),
                 ("Section Home link (optional, e.g. ../prehistory.html)", "home_link"),
                 ("Section Home label (e.g. Prehistory Home)", "home_label")),
    "counties": (("Subtitle (optional)", "subtitle"),),
}
ALL_KEYS = ("title", "slug", "page_title", "year", "subtitle", "description",
            "surname", "home_link", "home_label")


class Editor(object):
    def __init__(self, root):
        self.root = root
        root.title("NRG Page Builder")
        sw = root.winfo_screenwidth()
        sh = root.winfo_screenheight()
        win_w = min(1100, max(780, sw - 60))
        win_h = min(660, max(480, sh - 100))
        root.geometry("%dx%d" % (win_w, win_h))
        root.minsize(780, 480)
        self.loading = False
        self.dirty = False
        self.category = "notes"
        self.current = dict((c, None) for c in build_nrg.CATEGORY_KEYS)
        self.stash = {}
        self.files = {}
        self.vars = {}
        self.format = ""
        self.pending_shell = None

        # ---- header: active output folder
        header = ttk.Frame(root, padding=(8, 6, 8, 2))
        header.pack(side="top", fill="x")
        ttk.Label(header, text="NRG Page Builder",
                  font=("DejaVu Sans", 12, "bold")).pack(side="left")
        self.output_label = ttk.Label(header, text="", anchor="e")
        self.output_label.pack(side="right")

        # ---- bottom bar (packed BEFORE outer so it is never clipped on shorter screens)
        bar = ttk.Frame(root, padding=(8, 4, 8, 8))
        bar.pack(side="bottom", fill="x")
        ttk.Button(bar, text="Save", command=self.save).pack(side="left")
        ttk.Button(bar, text="Build Site", command=self.build_site).pack(side="left", padx=4)
        ttk.Button(bar, text="Preview in Browser", command=self.preview).pack(side="left", padx=4)
        ttk.Button(bar, text="Set Output Folder", command=self.set_output).pack(side="left", padx=4)
        ttk.Button(bar, text="Git Pull", command=self.git_pull).pack(side="left", padx=(16, 4))
        ttk.Button(bar, text="Git Push", command=self.git_push).pack(side="left", padx=4)
        self.status = ttk.Label(bar, text="", anchor="w")
        self.status.pack(side="left", fill="x", expand=True, padx=10)

        outer = ttk.Frame(root, padding=8)
        outer.pack(side="top", fill="both", expand=True)

        # ---- left: category tabs with page lists
        left = ttk.Frame(outer)
        left.pack(side="left", fill="y", padx=(0, 8))

        # Pack sidebar action buttons BEFORE notebook so they are never clipped
        btns = ttk.Frame(left)
        btns.pack(side="bottom", fill="x", pady=(6, 0))
        ttk.Button(btns, text="New Page", command=self.new_note).pack(fill="x", pady=2)
        ttk.Button(btns, text="Import from .ctb", command=self.import_ctb).pack(fill="x", pady=2)
        ttk.Button(btns, text="Import Existing .html Page",
                   command=self.import_html).pack(fill="x", pady=2)
        ttk.Button(btns, text="Delete Page", command=self.delete_note).pack(fill="x", pady=2)

        self.notebook = ttk.Notebook(left)
        self.notebook.pack(side="top", fill="both", expand=True)
        self.listboxes = {}
        for c in build_nrg.CATEGORIES:
            tab = ttk.Frame(self.notebook, padding=4)
            self.notebook.add(tab, text=c["label"])
            lb = tk.Listbox(tab, width=30, height=10, exportselection=False)
            sb = ttk.Scrollbar(tab, orient="vertical", command=lb.yview)
            lb.configure(yscrollcommand=sb.set)
            lb.pack(side="left", fill="both", expand=True)
            sb.pack(side="right", fill="y")
            lb.bind("<<ListboxSelect>>", self.on_select)
            self.listboxes[c["key"]] = lb
        self.notebook.bind("<<NotebookTabChanged>>", self.on_tab_changed)

        # ---- right pane
        right = ttk.Frame(outer)
        right.pack(side="left", fill="both", expand=True)
        self.form = ttk.Frame(right)
        self.form.pack(fill="x")
        self.form.columnconfigure(1, weight=1)
        for key in ALL_KEYS:
            var = tk.StringVar()
            var.trace("w", self.on_change)
            self.vars[key] = var
        self.field_widgets = []

        self.format_label = ttk.Label(right, text="")
        self.format_label.pack(anchor="w", pady=(6, 0))
        self.body_help = ttk.Label(right, text="")
        self.body_help.pack(anchor="w", pady=(2, 2))
        body_frame = ttk.Frame(right)
        body_frame.pack(fill="both", expand=True)
        self.body = tk.Text(body_frame, wrap="word", undo=True, height=10, font=("DejaVu Sans", 11))
        bsb = ttk.Scrollbar(body_frame, orient="vertical", command=self.body.yview)
        self.body.configure(yscrollcommand=bsb.set)
        self.body.pack(side="left", fill="both", expand=True)
        bsb.pack(side="right", fill="y")
        self.body.bind("<<Modified>>", self.on_body_modified)

        root.protocol("WM_DELETE_WINDOW", self.on_close)
        for key in build_nrg.CATEGORY_KEYS:
            self.refresh_list(key)
        self.layout_fields()
        files = build_nrg.list_note_files("notes")
        if files:
            self.load_file("notes", files[0])
            self.listboxes["notes"].selection_set(0)
        else:
            self.show_note({})
        self.update_output_label()
        path, why = build_nrg.resolve_output_info()
        self.set_status("Output folder: %s (%s)" % (path, why))

    # ---------------------------------------------------------- helpers
    def set_status(self, text):
        self.status.config(text=text)

    def update_output_label(self):
        path, why = build_nrg.resolve_output_info()
        git = "  [git repo]" if build_nrg.is_git_repo(path) else ""
        self.output_label.config(text="Output folder: %s  (%s)%s" % (path, why, git))

    def on_change(self, *args):
        if not self.loading:
            self.dirty = True

    def on_body_modified(self, event=None):
        if self.body.edit_modified():
            if not self.loading:
                self.dirty = True
            self.body.edit_modified(False)

    def confirm_discard(self):
        if not self.dirty:
            return True
        answer = messagebox.askyesnocancel(
            "Unsaved changes", "Save changes to the current page first?")
        if answer is None:
            return False
        if answer:
            return self.save()
        self.dirty = False
        return True

    def layout_fields(self):
        for w in self.field_widgets:
            w.destroy()
        self.field_widgets = []
        fields = list(COMMON_TOP) + list(CATEGORY_FIELDS[self.category])
        for row, (label, key) in enumerate(fields):
            lab = ttk.Label(self.form, text=label + ":")
            ent = ttk.Entry(self.form, textvariable=self.vars[key])
            lab.grid(row=row, column=0, sticky="w", pady=2)
            ent.grid(row=row, column=1, sticky="ew", padx=(6, 0), pady=2)
            self.field_widgets.extend([lab, ent])
        self.update_body_help()

    def update_body_help(self):
        if self.format == "html":
            self.format_label.config(
                text="Body format: HTML (imported existing page; written to the site unchanged)")
        else:
            self.format_label.config(text="Body format: plain text")
        self.body_help.config(
            text="Body:   *italics*   **bold**   ==highlight==   ++purple++   "
                 "^superscript^   [link text](../page.html)   [F] footnote lines are small")

    def refresh_list(self, category, select=None):
        files = build_nrg.list_note_files(category)
        self.files[category] = files
        lb = self.listboxes[category]
        lb.delete(0, "end")
        for f in files:
            try:
                note = build_nrg.load_note(f, category)
                label = note["title"] or f
                if category == "notes" and note["year"]:
                    label = "%s  -  %s" % (note["year"], label)
            except Exception:
                label = f
            lb.insert("end", label)
        if select and select in files:
            i = files.index(select)
            lb.selection_clear(0, "end")
            lb.selection_set(i)
            lb.see(i)

    def current_note(self):
        note = {}
        for key, var in self.vars.items():
            note[key] = var.get().strip()
        note["body"] = self.body.get("1.0", "end-1c")
        if self.format == "html":
            note["body"] = self.body.get("1.0", "end-1c")
        note["format"] = self.format
        if not note["slug"]:
            note["slug"] = build_nrg.slugify(note["title"])
        else:
            note["slug"] = build_nrg.slugify(note["slug"])
        note["category"] = self.category
        return note

    def show_note(self, note):
        self.pending_shell = None
        self.loading = True
        try:
            for key, var in self.vars.items():
                var.set(note.get(key, "") or "")
            self.format = (note.get("format") or "").lower()
            self.body.delete("1.0", "end")
            self.body.insert("1.0", (note.get("body") or "").lstrip("\n"))
            self.body.edit_modified(False)
        finally:
            # Tk delivers <<Modified>> and variable traces lazily, so keep
            # ignoring them until the pending events have been processed.
            self.root.after_idle(self._finish_loading)
        self.update_body_help()

    def _finish_loading(self):
        self.body.edit_modified(False)
        self.loading = False
        self.dirty = False

    def load_file(self, category, filename):
        try:
            note = build_nrg.load_note(filename, category)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Could not open page", str(exc))
            return
        self.current[category] = filename
        self.show_note(note)
        self.set_status("Opened content/%s/%s" % (category, filename))

    # ---------------------------------------------------------- tabs
    def on_tab_changed(self, event=None):
        idx = self.notebook.index(self.notebook.select())
        new_cat = build_nrg.CATEGORY_KEYS[idx]
        if new_cat == self.category:
            return
        if not self.confirm_discard():
            self.notebook.select(build_nrg.CATEGORY_KEYS.index(self.category))
            return
        # Remember what was open in the old tab, restore the new tab's page.
        self.stash[self.category] = self.current[self.category]
        self.category = new_cat
        self.layout_fields()
        files = build_nrg.list_note_files(new_cat)
        target = self.stash.get(new_cat) or self.current.get(new_cat)
        if target and target in files:
            self.load_file(new_cat, target)
            self.refresh_list(new_cat, target)
        elif files:
            self.load_file(new_cat, files[0])
            self.refresh_list(new_cat, files[0])
        else:
            self.current[new_cat] = None
            self.show_note({})
            self.set_status("No %s pages yet. Click New Page, Import from .ctb, "
                            "or Import Existing .html Page."
                            % build_nrg.category_info(new_cat)["label"])

    def on_select(self, event=None):
        lb = self.listboxes[self.category]
        sel = lb.curselection()
        if not sel:
            return
        filename = self.files[self.category][sel[0]]
        if filename == self.current[self.category]:
            return
        if not self.confirm_discard():
            self.refresh_list(self.category, self.current[self.category])
            return
        self.load_file(self.category, filename)
        self.refresh_list(self.category, filename)

    # ---------------------------------------------------------- actions
    def new_note(self):
        if not self.confirm_discard():
            return
        self.current[self.category] = None
        self.show_note({})
        self.listboxes[self.category].selection_clear(0, "end")
        self.set_status("New page - fill in the fields and click Save.")

    def save(self):
        note = self.current_note()
        cat = self.category
        pending = self.pending_shell
        try:
            filename = build_nrg.save_note(note, self.current[cat], cat)
            slug = os.path.splitext(filename)[0]
            if pending is not None:
                build_nrg.save_shell(cat, slug, pending)
            elif self.format != "html":
                # Plain-text pages use the category template.
                build_nrg.remove_shell(cat, slug)
        except (build_nrg.BuildError, OSError) as exc:
            messagebox.showerror("Could not save", str(exc))
            return False
        self.pending_shell = None
        self.current[cat] = filename
        self.vars["slug"].set(note["slug"])
        self.dirty = False
        self.refresh_list(cat, filename)
        self.set_status("Saved content/%s/%s" % (cat, filename))
        return True

    def delete_note(self):
        cat = self.category
        filename = self.current[cat]
        if not filename:
            return
        if not messagebox.askyesno(
                "Delete page",
                "Delete content/%s/%s?\n\nPages already built from it are not deleted."
                % (cat, filename)):
            return
        try:
            build_nrg.delete_note(filename, cat)
        except OSError as exc:
            messagebox.showerror("Could not delete", str(exc))
            return
        self.current[cat] = None
        self.dirty = False
        self.refresh_list(cat)
        files = self.files[cat]
        if files:
            self.load_file(cat, files[0])
            self.listboxes[cat].selection_set(0)
        else:
            self.show_note({})
        self.set_status("Deleted content/%s/%s" % (cat, filename))

    def _replace_body_ok(self, what):
        body_now = self.body.get("1.0", "end-1c").strip()
        if body_now and not messagebox.askyesno(
                "Replace contents?",
                "Replace the current page's title and body with %s?" % what):
            return False
        return True

    def import_ctb(self):
        path = filedialog.askopenfilename(
            title="Choose a CherryTree .ctb file",
            filetypes=[("CherryTree files", "*.ctb"), ("All files", "*.*")])
        if not path:
            return
        try:
            picker = NodePicker(self.root, path)
        except Exception as exc:
            messagebox.showerror("Could not read .ctb file", str(exc))
            return
        self.root.wait_window(picker)
        if picker.result is None:
            return
        try:
            name, text = ctb_import.get_node(path, picker.result)
        except Exception as exc:
            messagebox.showerror("Could not read node", str(exc))
            return
        if not self._replace_body_ok("node %s (%s)" % (picker.result, name)):
            return
        self.loading = True
        try:
            self.vars["title"].set(name)
            if not self.vars["slug"].get().strip() or self.current[self.category] is None:
                self.vars["slug"].set(build_nrg.slugify(name))
            self.format = ""
            self.pending_shell = None
            self.body.delete("1.0", "end")
            self.body.insert("1.0", text)
            self.body.edit_modified(False)
        finally:
            self.root.after_idle(self._mark_dirty_after_import)
        self.update_body_help()
        self.set_status("Imported node %s (%s). Check the fields, then Save."
                        % (picker.result, name))

    def _mark_dirty_after_import(self):
        self.body.edit_modified(False)
        self.loading = False
        self.dirty = True

    def import_html(self):
        cat = self.category
        site = build_nrg.resolve_output()
        paths = build_nrg.list_site_pages(site, cat)
        picker = HtmlPicker(self.root, paths, site)
        self.root.wait_window(picker)
        if not picker.result:
            return
        try:
            note = build_nrg.import_html_page(picker.result, cat)
        except Exception as exc:
            messagebox.showerror("Could not import page", str(exc))
            return
        if not self._replace_body_ok(os.path.basename(picker.result)):
            return
        # Keep year/description already typed for notes if the import has none.
        if cat == "notes":
            note["year"] = self.vars["year"].get().strip()
            note["description"] = self.vars["description"].get().strip()
        existing = note["slug"] + ".txt"
        self.show_note(note)
        self.pending_shell = note.get("_shell")
        self.loading = True
        self.root.after_idle(self._mark_dirty_after_import)
        if existing in build_nrg.list_note_files(cat):
            self.current[cat] = existing
            self.refresh_list(cat, existing)
        else:
            self.current[cat] = None
        self.set_status("Imported %s as HTML. Check the fields, then Save."
                        % os.path.basename(picker.result))

    def build_site(self):
        if self.dirty:
            if messagebox.askyesno("Unsaved changes",
                                   "Save the current page before building?"):
                if not self.save():
                    return None
        try:
            result = build_nrg.build()
        except Exception as exc:
            messagebox.showerror("Build failed", str(exc))
            return None
        c = result["counts"]
        msg = ("Built into %s: %d notes, %d family, %d articles, %d counties"
               % (result["output"], c.get("notes", 0), c.get("family", 0),
                  c.get("articles", 0), c.get("counties", 0)))
        if result["warnings"]:
            msg += "  |  " + " ".join(result["warnings"])
        self.set_status(msg)
        self.update_output_label()
        return result

    def preview(self):
        result = self.build_site()
        if not result:
            return
        target = None
        filename = self.current[self.category]
        if filename:
            slug = os.path.splitext(filename)[0]
            folder = build_nrg.output_folder_name(self.category, result["output"])
            candidate = os.path.join(result["output"], folder, slug + ".html")
            if os.path.exists(candidate):
                target = candidate
        if target is None:
            idx = os.path.join(result["output"], "notes.html")
            target = idx if os.path.exists(idx) else result["output"]
        try:
            if os.path.isdir(target):
                messagebox.showinfo("Nothing to preview",
                                    "Build a page first, then preview it.")
                return
            webbrowser.open("file://" + os.path.abspath(target))
            self.set_status("Previewing " + target)
        except Exception as exc:
            messagebox.showerror("Could not open browser", str(exc))

    def set_output(self):
        current = build_nrg.resolve_output()
        folder = filedialog.askdirectory(
            title="Choose the NRG site folder where pages should be written",
            initialdir=current if os.path.isdir(current) else build_nrg.BASE_DIR)
        if not folder:
            return
        cfg = build_nrg.load_config()
        cfg["output"] = folder
        build_nrg.save_config(cfg)
        self.update_output_label()
        self.set_status("Output folder set to " + folder)

    # ---------------------------------------------------------- git
    def _git_folder(self):
        folder = build_nrg.resolve_output()
        if not os.path.isdir(folder):
            messagebox.showerror("Git", "The output folder does not exist:\n" + folder)
            return None
        if not build_nrg.is_git_repo(folder):
            messagebox.showinfo("Git", "The output folder is not a git repository:\n"
                                + folder)
            return None
        return folder

    def git_pull(self):
        folder = self._git_folder()
        if not folder:
            return
        code, out = build_nrg.run_git(folder, ["pull", "--ff-only"])
        if code == 0:
            self.set_status("Git pull finished in " + folder)
            messagebox.showinfo("Git Pull", out or "Already up to date.")
        else:
            self.set_status("Git pull failed")
            messagebox.showerror("Git Pull failed", out or "Unknown error")

    def git_push(self):
        folder = self._git_folder()
        if not folder:
            return
        code, status = build_nrg.run_git(folder, ["status", "--short", "--branch"])
        if code != 0:
            messagebox.showerror("Git Push", status or "Could not read git status")
            return
        if not messagebox.askyesno(
                "Git Push",
                "Push committed changes in\n%s\n\nto the remote repository?\n\n"
                "Current status:\n%s\n\n"
                "Note: Git Push sends commits only. Use your usual git commit "
                "(or GitHub Desktop) first if there are uncommitted changes."
                % (folder, status or "(clean)")):
            return
        code, out = build_nrg.run_git(folder, ["push"])
        if code == 0:
            self.set_status("Git push finished from " + folder)
            messagebox.showinfo("Git Push", out or "Push finished.")
        else:
            self.set_status("Git push failed")
            messagebox.showerror("Git Push failed", out or "Unknown error")

    def on_close(self):
        if self.confirm_discard():
            self.root.destroy()


def main():
    root = tk.Tk()
    Editor(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
