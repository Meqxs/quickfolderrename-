#!/usr/bin/env python3
"""
Quick Folder Rename

Cross-platform (Windows/macOS/Linux) GUI to batch rename:
- Subfolders of a selected folder, or
- Files in a selected folder (optionally recursive)

Features:
- Preview before applying (dry run)
- Prefix/suffix + find/replace (case-sensitive optional)
- Optional "preserve extension" for file renames
- Conflict handling (skip or auto-resolve)
- Safer batch renames using a two-phase (temp -> final) strategy
- Modern-ish dark UI with subtle transparency + small animations
"""

import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from pathlib import Path
import platform
import queue
import re
import threading
import uuid
from typing import List, Tuple, Optional, Set

ARROW = "→"


def _platform_name() -> str:
    system = platform.system().lower()
    if system.startswith("darwin"):
        return "macOS"
    if system.startswith("windows"):
        return "Windows"
    return platform.system()


def _safe_text(s: str) -> str:
    # Avoid newlines in listbox rows
    return s.replace("\n", " ").replace("\r", " ")


class RenameRule:
    def __init__(
        self,
        prefix: str,
        suffix: str,
        find_text: str,
        replace_text: str,
        case_sensitive: bool,
        preserve_extension: bool,
    ):
        self.prefix = prefix
        self.suffix = suffix
        self.find_text = find_text
        self.replace_text = replace_text
        self.case_sensitive = case_sensitive
        self.preserve_extension = preserve_extension

    def _replace(self, s: str) -> str:
        if not self.find_text:
            return s
        if self.case_sensitive:
            return s.replace(self.find_text, self.replace_text)
        return re.sub(re.escape(self.find_text), self.replace_text, s, flags=re.IGNORECASE)

    def apply_to_folder_name(self, name: str) -> str:
        core = self._replace(name)
        return f"{self.prefix}{core}{self.suffix}"

    def apply_to_file_name(self, name: str) -> str:
        if not self.preserve_extension:
            core = self._replace(name)
            return f"{self.prefix}{core}{self.suffix}"

        p = Path(name)
        full_ext = "".join(p.suffixes)
        base = name[: -len(full_ext)] if full_ext else name
        base = self._replace(base)
        return f"{self.prefix}{base}{self.suffix}{full_ext}"


class QuickFolderRenameApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Quick Folder Rename")
        self.root.geometry("860x620")
        self.root.minsize(760, 540)

        # Visual polish (best-effort on each OS)
        self._target_alpha = 0.95
        self._apply_transparency_best_effort()
        self._setup_styles()

        # State
        self.selected_folder = None  # type: Optional[Path]
        self._preview_plan = []  # type: List[Tuple[Path, Path]]
        self._worker_thread = None  # type: Optional[threading.Thread]
        self._worker_queue: queue.Queue = queue.Queue()
        self._busy = False

        # Variables
        self.folder_var = tk.StringVar()
        self.scope_var = tk.StringVar(value="subfolders")  # subfolders | files_here | files_recursive
        self.prefix_var = tk.StringVar(value="")
        self.suffix_var = tk.StringVar(value="1")
        self.find_var = tk.StringVar(value="")
        self.replace_var = tk.StringVar(value="")
        self.case_sensitive_var = tk.BooleanVar(value=True)
        self.preserve_extension_var = tk.BooleanVar(value=True)
        self.auto_resolve_var = tk.BooleanVar(value=True)
        self.alpha_var = tk.DoubleVar(value=self._target_alpha)

        self.status_var = tk.StringVar(value=f"Ready ({_platform_name()})")
        self.count_var = tk.StringVar(value="")

        self._build_ui()
        self._fade_in()

    # -----------------------------
    # UI
    # -----------------------------
    def _apply_transparency_best_effort(self) -> None:
        try:
            self.root.attributes("-alpha", 0.0)  # we fade in
        except tk.TclError:
            # Some window managers may not support alpha; ignore.
            self._target_alpha = 1.0

    def _setup_styles(self) -> None:
        self.style = ttk.Style(self.root)
        try:
            self.style.theme_use("clam")
        except tk.TclError:
            pass

        self._bg = "#0f1115"
        self._panel = "#141823"
        self._fg = "#e7eaf0"
        self._muted = "#9aa4b2"
        self._accent = "#7aa2ff"
        self._danger = "#ff5c7a"

        self.root.configure(bg=self._bg)

        self.style.configure("TFrame", background=self._bg)
        self.style.configure("Card.TFrame", background=self._panel)
        self.style.configure("TLabel", background=self._bg, foreground=self._fg)
        self.style.configure("Muted.TLabel", background=self._bg, foreground=self._muted)
        self.style.configure("Title.TLabel", background=self._bg, foreground=self._fg, font=("Segoe UI", 18, "bold"))
        self.style.configure("Section.TLabel", background=self._bg, foreground=self._fg, font=("Segoe UI", 11, "bold"))

        self.style.configure(
            "Accent.TButton",
            padding=(14, 10),
            background=self._accent,
            foreground="#0b0d12",
            borderwidth=0,
            focusthickness=0,
            focuscolor="none",
        )
        self.style.map(
            "Accent.TButton",
            background=[("pressed", "#5f87ff"), ("active", "#8db0ff")],
            foreground=[("disabled", "#243048")],
        )

        self.style.configure(
            "Ghost.TButton",
            padding=(12, 10),
            background=self._panel,
            foreground=self._fg,
            borderwidth=1,
            focusthickness=0,
            focuscolor="none",
        )
        self.style.map(
            "Ghost.TButton",
            background=[("pressed", "#1b2233"), ("active", "#182034")],
            foreground=[("disabled", "#5b6678")],
        )

        self.style.configure("TEntry", fieldbackground="#101522", background=self._panel, foreground=self._fg)
        self.style.configure("TCheckbutton", background=self._bg, foreground=self._fg)
        self.style.configure("TRadiobutton", background=self._bg, foreground=self._fg)
        self.style.configure("TSeparator", background=self._panel)
        self.style.configure("TProgressbar", troughcolor="#0d1018", background=self._accent, bordercolor="#0d1018", lightcolor=self._accent, darkcolor=self._accent)

    def _build_ui(self) -> None:
        outer = ttk.Frame(self.root, padding=18)
        outer.grid(row=0, column=0, sticky="nsew")
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        outer.columnconfigure(0, weight=1)
        outer.rowconfigure(2, weight=1)

        header = ttk.Frame(outer)
        header.grid(row=0, column=0, sticky="ew")
        header.columnconfigure(0, weight=1)

        ttk.Label(header, text="Quick Folder Rename", style="Title.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(header, text="Fast batch renaming with preview & safety", style="Muted.TLabel").grid(row=1, column=0, sticky="w", pady=(2, 0))

        # Controls card
        card = ttk.Frame(outer, style="Card.TFrame", padding=14)
        card.grid(row=1, column=0, sticky="ew", pady=(14, 12))
        card.columnconfigure(1, weight=1)

        # Folder chooser
        ttk.Label(card, text="Target folder", style="Section.TLabel").grid(row=0, column=0, sticky="w", columnspan=3, pady=(0, 10))
        ttk.Entry(card, textvariable=self.folder_var, state="readonly").grid(row=1, column=0, sticky="ew", columnspan=2, padx=(0, 10))
        ttk.Button(card, text="Browse…", style="Ghost.TButton", command=self._on_browse).grid(row=1, column=2, sticky="e")

        # Scope + rule
        ttk.Separator(card, orient="horizontal").grid(row=2, column=0, columnspan=3, sticky="ew", pady=12)
        ttk.Label(card, text="What to rename", style="Section.TLabel").grid(row=3, column=0, sticky="w", columnspan=3, pady=(0, 8))

        scope_row = ttk.Frame(card, style="Card.TFrame")
        scope_row.grid(row=4, column=0, columnspan=3, sticky="ew")
        ttk.Radiobutton(scope_row, text="Subfolders (1 level)", variable=self.scope_var, value="subfolders", command=self._refresh_preview_if_any).pack(side="left", padx=(0, 14))
        ttk.Radiobutton(scope_row, text="Files (this folder)", variable=self.scope_var, value="files_here", command=self._refresh_preview_if_any).pack(side="left", padx=(0, 14))
        ttk.Radiobutton(scope_row, text="Files (recursive)", variable=self.scope_var, value="files_recursive", command=self._refresh_preview_if_any).pack(side="left")

        ttk.Label(card, text="Rename rule", style="Section.TLabel").grid(row=5, column=0, sticky="w", columnspan=3, pady=(14, 8))

        rule_grid = ttk.Frame(card, style="Card.TFrame")
        rule_grid.grid(row=6, column=0, columnspan=3, sticky="ew")
        rule_grid.columnconfigure(1, weight=1)
        rule_grid.columnconfigure(3, weight=1)

        ttk.Label(rule_grid, text="Prefix", style="Muted.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Entry(rule_grid, textvariable=self.prefix_var).grid(row=0, column=1, sticky="ew", padx=(8, 18))
        ttk.Label(rule_grid, text="Suffix", style="Muted.TLabel").grid(row=0, column=2, sticky="w")
        ttk.Entry(rule_grid, textvariable=self.suffix_var).grid(row=0, column=3, sticky="ew", padx=(8, 0))

        ttk.Label(rule_grid, text="Find", style="Muted.TLabel").grid(row=1, column=0, sticky="w", pady=(10, 0))
        ttk.Entry(rule_grid, textvariable=self.find_var).grid(row=1, column=1, sticky="ew", padx=(8, 18), pady=(10, 0))
        ttk.Label(rule_grid, text="Replace", style="Muted.TLabel").grid(row=1, column=2, sticky="w", pady=(10, 0))
        ttk.Entry(rule_grid, textvariable=self.replace_var).grid(row=1, column=3, sticky="ew", padx=(8, 0), pady=(10, 0))

        options_row = ttk.Frame(card, style="Card.TFrame")
        options_row.grid(row=7, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        ttk.Checkbutton(options_row, text="Case-sensitive find/replace", variable=self.case_sensitive_var, command=self._refresh_preview_if_any).pack(side="left", padx=(0, 14))
        ttk.Checkbutton(options_row, text="Preserve file extensions", variable=self.preserve_extension_var, command=self._refresh_preview_if_any).pack(side="left", padx=(0, 14))
        ttk.Checkbutton(options_row, text="Auto-resolve name conflicts", variable=self.auto_resolve_var).pack(side="left")

        # Transparency slider
        alpha_row = ttk.Frame(card, style="Card.TFrame")
        alpha_row.grid(row=8, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        ttk.Label(alpha_row, text="Transparency", style="Muted.TLabel").pack(side="left", padx=(0, 10))
        alpha_scale = ttk.Scale(alpha_row, from_=0.78, to=1.0, variable=self.alpha_var, command=self._on_alpha_change)
        alpha_scale.pack(side="left", fill="x", expand=True)

        # Preview card
        preview = ttk.Frame(outer, style="Card.TFrame", padding=14)
        preview.grid(row=2, column=0, sticky="nsew")
        preview.columnconfigure(0, weight=1)
        preview.rowconfigure(1, weight=1)

        topbar = ttk.Frame(preview, style="Card.TFrame")
        topbar.grid(row=0, column=0, sticky="ew")
        topbar.columnconfigure(0, weight=1)

        ttk.Label(topbar, text="Preview", style="Section.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(topbar, textvariable=self.count_var, style="Muted.TLabel").grid(row=0, column=1, sticky="e")

        list_frame = ttk.Frame(preview, style="Card.TFrame")
        list_frame.grid(row=1, column=0, sticky="nsew", pady=(10, 10))
        list_frame.columnconfigure(0, weight=1)
        list_frame.rowconfigure(0, weight=1)

        self.preview_list = tk.Listbox(
            list_frame,
            height=14,
            bg="#0d1018",
            fg=self._fg,
            highlightthickness=0,
            selectbackground="#223055",
            selectforeground=self._fg,
            activestyle="none",
        )
        self.preview_list.grid(row=0, column=0, sticky="nsew")
        sb = ttk.Scrollbar(list_frame, orient="vertical", command=self.preview_list.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.preview_list.configure(yscrollcommand=sb.set)

        # Bottom actions
        actions = ttk.Frame(preview, style="Card.TFrame")
        actions.grid(row=2, column=0, sticky="ew")
        actions.columnconfigure(0, weight=1)

        left = ttk.Frame(actions, style="Card.TFrame")
        left.grid(row=0, column=0, sticky="w")
        self.preview_btn = ttk.Button(left, text="Preview", style="Ghost.TButton", command=self._on_preview)
        self.preview_btn.pack(side="left", padx=(0, 10))
        self.apply_btn = ttk.Button(left, text="Apply rename", style="Accent.TButton", command=self._on_apply, state="disabled")
        self.apply_btn.pack(side="left")

        right = ttk.Frame(actions, style="Card.TFrame")
        right.grid(row=0, column=1, sticky="e")
        self.progress = ttk.Progressbar(right, length=180, mode="determinate")
        self.progress.pack(side="right", padx=(10, 0))
        ttk.Button(right, text="Clear", style="Ghost.TButton", command=self._on_clear).pack(side="right")

        # Status bar
        status = ttk.Frame(outer)
        status.grid(row=3, column=0, sticky="ew", pady=(10, 0))
        status.columnconfigure(0, weight=1)
        ttk.Label(status, textvariable=self.status_var, style="Muted.TLabel").grid(row=0, column=0, sticky="w")

        # Bindings for quick iteration
        for var in (self.prefix_var, self.suffix_var, self.find_var, self.replace_var):
            var.trace_add("write", lambda *_: self._refresh_preview_if_any())

    # -----------------------------
    # Animation
    # -----------------------------
    def _fade_in(self) -> None:
        try:
            start = 0.0
            end = float(self.alpha_var.get())
        except Exception:
            return

        steps = 14
        duration_ms = 220
        delta = (end - start) / max(1, steps)
        interval = max(10, duration_ms // max(1, steps))

        def tick(i: int, a: float) -> None:
            try:
                self.root.attributes("-alpha", max(0.0, min(1.0, a)))
            except tk.TclError:
                return
            if i < steps:
                self.root.after(interval, lambda: tick(i + 1, a + delta))

        self.root.after(0, lambda: tick(0, start))

    def _on_alpha_change(self, _value: str) -> None:
        a = float(self.alpha_var.get())
        self._target_alpha = a
        try:
            self.root.attributes("-alpha", a)
        except tk.TclError:
            # Not supported; ignore
            pass

    # -----------------------------
    # Data / planning
    # -----------------------------
    def _current_rule(self) -> RenameRule:
        return RenameRule(
            prefix=self.prefix_var.get(),
            suffix=self.suffix_var.get(),
            find_text=self.find_var.get(),
            replace_text=self.replace_var.get(),
            case_sensitive=bool(self.case_sensitive_var.get()),
            preserve_extension=bool(self.preserve_extension_var.get()),
        )

    def _iter_targets(self, base: Path) -> list[Path]:
        scope = self.scope_var.get()
        if scope == "subfolders":
            return sorted([p for p in base.iterdir() if p.is_dir()], key=lambda p: p.name.lower())
        if scope == "files_here":
            return sorted([p for p in base.iterdir() if p.is_file()], key=lambda p: p.name.lower())
        # recursive files
        files = []  # type: List[Path]
        for p in base.rglob("*"):
            if p.is_file():
                files.append(p)
        return sorted(files, key=lambda p: str(p).lower())

    def _make_plan(self, base: Path) -> List[Tuple[Path, Path]]:
        rule = self._current_rule()
        scope = self.scope_var.get()
        plan = []  # type: List[Tuple[Path, Path]]

        for p in self._iter_targets(base):
            old_name = p.name
            if scope == "subfolders":
                new_name = rule.apply_to_folder_name(old_name)
            else:
                new_name = rule.apply_to_file_name(old_name)
            if new_name == old_name:
                continue
            plan.append((p, p.with_name(new_name)))

        return plan

    def _validate_plan(self, plan: List[Tuple[Path, Path]]) -> Tuple[bool, str]:
        if not plan:
            return False, "Nothing to rename (rule produced no changes)."

        # Ensure unique destinations
        dsts = [dst for _, dst in plan]
        seen = set()  # type: Set[Path]
        for d in dsts:
            if d in seen:
                return False, "Your rule produces duplicate destination names. Adjust the rule."
            seen.add(d)

        return True, ""

    def _unique_destination(self, desired: Path) -> Path:
        if not desired.exists():
            return desired

        parent = desired.parent
        name = desired.name
        p = Path(name)
        full_ext = "".join(p.suffixes)
        if full_ext:
            base = name[: -len(full_ext)] if full_ext else name
            for i in range(2, 10000):
                candidate = parent / f"{base} ({i}){full_ext}"
                if not candidate.exists():
                    return candidate
            return desired

        for i in range(2, 10000):
            candidate = parent / f"{name} ({i})"
            if not candidate.exists():
                return candidate
        return desired

    # -----------------------------
    # Actions
    # -----------------------------
    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        state = "disabled" if busy else "normal"
        self.preview_btn.configure(state=state)
        self.apply_btn.configure(state="disabled" if busy else ("normal" if self._preview_plan else "disabled"))

    def _on_browse(self) -> None:
        if self._busy:
            return
        folder_path = filedialog.askdirectory(title="Choose a folder")
        if not folder_path:
            return
        self.selected_folder = Path(folder_path)
        self.folder_var.set(str(self.selected_folder))
        self.status_var.set("Selected folder. Click Preview.")
        self._preview_plan = []
        self._render_preview([])
        self.apply_btn.configure(state="disabled")

    def _on_clear(self) -> None:
        if self._busy:
            return
        self.selected_folder = None
        self.folder_var.set("")
        self._preview_plan = []
        self._render_preview([])
        self.apply_btn.configure(state="disabled")
        self.progress.configure(value=0, maximum=1)
        self.count_var.set("")
        self.status_var.set(f"Ready ({_platform_name()})")

    def _refresh_preview_if_any(self) -> None:
        # If the user already previewed once, keep it live-updating.
        if self.selected_folder and self._preview_plan and not self._busy:
            self._on_preview(silent=True)

    def _on_preview(self, silent: bool = False) -> None:
        if self._busy:
            return
        if not self.selected_folder:
            if not silent:
                messagebox.showwarning("Select a folder", "Please choose a target folder first.")
            return

        try:
            base = self.selected_folder
            plan = self._make_plan(base)
            ok, msg = self._validate_plan(plan)
            if not ok:
                self._preview_plan = []
                self._render_preview([])
                self.apply_btn.configure(state="disabled")
                self.status_var.set(msg)
                if not silent:
                    messagebox.showinfo("Preview", msg)
                return

            # Apply conflict policy to preview only (final apply does it again).
            display_plan = []  # type: List[Tuple[Path, Path]]
            auto = bool(self.auto_resolve_var.get())
            for src, dst in plan:
                if dst.exists():
                    display_plan.append((src, self._unique_destination(dst) if auto else dst))
                else:
                    display_plan.append((src, dst))

            self._preview_plan = plan
            self._render_preview(display_plan)
            self.apply_btn.configure(state="normal")
            self.status_var.set("Preview ready. Click Apply rename when you’re ready.")
        except Exception as e:
            self.status_var.set("Preview failed.")
            if not silent:
                messagebox.showerror("Error", f"Could not build preview:\n\n{e}")

    def _render_preview(self, plan: List[Tuple[Path, Path]]) -> None:
        self.preview_list.delete(0, tk.END)
        if not plan:
            self.preview_list.insert(tk.END, "No preview yet. Choose a folder and click Preview.")
            self.count_var.set("")
            self.progress.configure(value=0, maximum=1)
            return

        max_rows = 800
        for i, (src, dst) in enumerate(plan[:max_rows]):
            left = src.name
            right = dst.name
            self.preview_list.insert(tk.END, f"{_safe_text(left)}  {ARROW}  {_safe_text(right)}")

        hidden = max(0, len(plan) - max_rows)
        if hidden:
            self.preview_list.insert(tk.END, f"... and {hidden} more")

        self.count_var.set(f"{len(plan)} item(s)")
        self.progress.configure(value=0, maximum=max(1, len(plan)))

    def _on_apply(self) -> None:
        if self._busy:
            return
        if not self.selected_folder:
            messagebox.showwarning("Select a folder", "Please choose a target folder first.")
            return
        if not self._preview_plan:
            messagebox.showwarning("No preview", "Click Preview first so you can verify the changes.")
            return

        # Confirm
        if not messagebox.askyesno("Apply rename", f"Apply renames for {len(self._preview_plan)} item(s)?"):
            return

        self._set_busy(True)
        self.status_var.set("Renaming…")
        self.progress.configure(value=0, maximum=max(1, len(self._preview_plan)))

        # Start worker thread
        auto = bool(self.auto_resolve_var.get())
        scope = self.scope_var.get()
        base = self.selected_folder
        plan = self._preview_plan.copy()

        self._worker_thread = threading.Thread(
            target=self._worker_rename,
            args=(base, scope, plan, auto),
            daemon=True,
        )
        self._worker_thread.start()
        self.root.after(60, self._poll_worker_queue)

    def _worker_rename(self, base: Path, scope: str, plan: List[Tuple[Path, Path]], auto_resolve: bool) -> None:
        moved_to_temp = 0
        final_renamed = 0
        skipped = []  # type: List[str]
        failed = []  # type: List[str]

        # Recompute destinations at apply-time in case inputs changed on disk.
        final_plan = []  # type: List[Tuple[Path, Path]]
        for src, desired in plan:
            if not src.exists():
                skipped.append(f"Missing: {src.name}")
                continue

            dst = desired
            if dst.exists():
                if auto_resolve:
                    dst = self._unique_destination(dst)
                else:
                    skipped.append(f"Exists: {src.name} {ARROW} {dst.name}")
                    continue
            final_plan.append((src, dst))

        # Validate unique destinations (again)
        dsts = [dst for _, dst in final_plan]
        if len(dsts) != len(set(dsts)):
            self._worker_queue.put(("done", final_renamed, skipped, ["Duplicate destination names after conflict resolution."]))
            return

        # Two-phase rename avoids collisions when names overlap.
        temp_map = []  # type: List[Tuple[Path, Path, Path]]
        for src, dst in final_plan:
            token = uuid.uuid4().hex[:10]
            tmp = src.with_name(f".__qfr_tmp__{token}__{src.name}")
            temp_map.append((src, tmp, dst))

        # Phase 1: src -> tmp
        for i, (src, tmp, _dst) in enumerate(temp_map, start=1):
            try:
                src.rename(tmp)
                moved_to_temp += 1
                self._worker_queue.put(("progress", i))
            except Exception as e:
                failed.append(f"{src.name}: {e}")
                # best-effort: keep going
                self._worker_queue.put(("progress", i))

        # Phase 2: tmp -> dst (only for tmp that exist)
        for i, (_src, tmp, dst) in enumerate(temp_map, start=1):
            if not tmp.exists():
                continue
            try:
                tmp.rename(dst)
                final_renamed += 1
            except Exception as e:
                failed.append(f"{tmp.name} {ARROW} {dst.name}: {e}")

        self._worker_queue.put(("done", final_renamed, skipped, failed))

    def _poll_worker_queue(self) -> None:
        try:
            while True:
                msg = self._worker_queue.get_nowait()
                kind = msg[0]
                if kind == "progress":
                    i = int(msg[1])
                    self.progress.configure(value=i)
                elif kind == "done":
                    _kind, renamed, skipped, failed = msg
                    self._set_busy(False)
                    self.progress.configure(value=self.progress["maximum"])

                    # Refresh preview after apply
                    self._preview_plan = []
                    self._on_preview(silent=True)

                    summary = [f"Renamed: {renamed}"]
                    if skipped:
                        summary.append(f"Skipped: {len(skipped)}")
                    if failed:
                        summary.append(f"Failed: {len(failed)}")
                    self.status_var.set(" | ".join(summary))

                    details = []
                    if skipped:
                        details.append("Skipped:\n" + "\n".join(skipped[:80]) + ("\n…" if len(skipped) > 80 else ""))
                    if failed:
                        details.append("Failed:\n" + "\n".join(failed[:80]) + ("\n…" if len(failed) > 80 else ""))
                    if details:
                        messagebox.showwarning("Rename completed (with notes)", "\n\n".join(details))
                    else:
                        messagebox.showinfo("Rename completed", "All renames applied successfully.")
                    return
        except queue.Empty:
            pass

        # Keep polling while busy
        if self._busy:
            self.root.after(60, self._poll_worker_queue)

def main():
    """Main function"""
    root = tk.Tk()
    app = QuickFolderRenameApp(root)
    root.mainloop()

if __name__ == "__main__":
    main()
