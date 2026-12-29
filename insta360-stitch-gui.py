#!/usr/bin/env python3
"""insta360-stitch-gui.py — one-window batch stitcher for Insta360 Pro shoots.

Single layout: parent folder -> shoot checklist -> options -> output -> start.
Requires tkinter (python-tkinter); no other dependencies (python3 stdlib only).
Requires zenity NOT needed anymore. Runs stitch_insta360.sh as subprocesses.
"""
import os, re, sys, subprocess, threading, queue, time, weakref
from datetime import datetime
import tkinter as tk
from tkinter import ttk, filedialog, scrolledtext

# rounded, modern widgets when available (flatpak ships ttkbootstrap);
# fall back to stock clam elsewhere — GUI must always start
try:
    import ttkbootstrap as tb     # v1.x: rounded widgets (v2 dropped them)
except Exception:
    tb = None

HERE = os.path.dirname(os.path.abspath(__file__))
STITCH = os.environ.get("STITCH", os.path.join(HERE, "stitch_insta360.sh"))

# ---- dark palette (Hyprland-friendly) ----
BG, FG, MUT = "#1e1e2e", "#cdd6f4", "#7f849c"
BTN, SEL, OKC, BAD = "#313244", "#45475a", "#a6e3a1", "#f38ba8"
ACCENT = "#89b4fa"

# ---- Omarchy desktop-theme tracking ----
# Omarchy stages the APPLIED theme (including user overlays) at
# ~/.local/state/omarchy/current/theme/ ; the flatpak sees it via
# --filesystem=home. colors.toml carries mode + all colors.
THEME_PATH = os.path.expanduser("~/.local/state/omarchy/current/theme")

def _hx(v, dflt):
    return v if isinstance(v, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", v) else dflt

def _mix(a, b, t):
    pa = tuple(int(a.lstrip("#")[i:i+2], 16) for i in (0, 2, 4))
    pb = tuple(int(b.lstrip("#")[i:i+2], 16) for i in (0, 2, 4))
    return "#%02x%02x%02x" % tuple(round(pa[i] + (pb[i] - pa[i]) * t) for i in range(3))

def _lum(h):
    r, g, b = (int(h.lstrip("#")[i:i+2], 16) / 255 for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b

def _ink(bg):
    """Readable text color on top of bg."""
    return "#101014" if _lum(bg) > 0.52 else "#f4f7fa"

def read_desktop_theme():
    """(slug, palette) from the applied Omarchy theme, or None."""
    try:
        import tomllib
        with open(os.path.join(THEME_PATH, "colors.toml"), "rb") as f:
            c = tomllib.load(f)
    except Exception:
        return None
    try:
        with open(THEME_PATH + ".name", encoding="utf-8") as f:
            slug = re.sub(r"[^a-zA-Z0-9_-]", "", f.read().strip())
    except Exception:
        slug = ""
    dark = str(c.get("mode", "dark")) != "light"
    mixw = "#ffffff" if dark else "#000000"
    bg = _hx(c.get("background"), "#101a22" if dark else "#eff1f5")
    accent = _hx(c.get("accent"), "#89b4fa")
    return (slug or "desktop", dict(
        mode="dark" if dark else "light", bg=bg,
        fg=_hx(c.get("foreground"), "#d9e4ec" if dark else "#4c4f69"),
        mut=_hx(c.get("light_foreground") or c.get("dark_foreground"),
                _mix(bg, mixw, 0.32)),
        accent=accent,
        panel=_hx(c.get("lighter_background") or c.get("muted"), _mix(bg, mixw, 0.08)),
        sel=_hx(c.get("muted") or c.get("selection"), _mix(bg, mixw, 0.16)),
        ok=_hx(c.get("green"), "#a6e3a1"), bad=_hx(c.get("red"), "#f38ba8"),
        warn=_hx(c.get("yellow"), "#f9e2af"), info=_hx(c.get("cyan"), "#89dceb"),
    ))

def tb_colors(p):
    """palette -> ttkbootstrap USER_THEMES colors dict."""
    return {"primary": p["accent"], "secondary": p["mut"],
            "success": p["ok"], "info": p["info"], "warning": p["warn"],
            "danger": p["bad"], "light": p["panel"], "dark": p["bg"],
            "bg": p["bg"], "fg": p["fg"], "selectbg": p["sel"],
            "selectfg": p["fg"], "border": p["sel"],
            "inputfg": p["fg"], "inputbg": p["panel"], "active": p["sel"]}

def apply_globals(p):
    g = globals()
    g.update(BG=p["bg"], FG=p["fg"], MUT=p["mut"], ACCENT=p["accent"],
             BTN=p["panel"], SEL=p["sel"], OKC=p["ok"], BAD=p["bad"])

def theme_generation():
    """Changes whenever Omarchy writes a new colors.toml (theme set)."""
    try:
        st = os.stat(os.path.join(THEME_PATH, "colors.toml"))
        return (st.st_mtime_ns, st.st_size)
    except Exception:
        return None

class PillButton(tk.Label):
    """Rounded pill button. tk.Button inside ttkbootstrap renders images with
    the alpha channel flattened (verified by pixel probes: corners solid blue
    under tb.Window, correctly transparent under plain Tk) — tk.Label draws
    RGBA images faithfully everywhere, so we implement button semantics on
    it: hover/press states, invoke, disabled."""
    PAL = {   # replaced by palette_for(desktop theme) at startup when present
        "primary": dict(normal="#89b4fa", hover="#9dc0fb", press="#749ff0",
                        dis="#3b3d52", fg="#11111b"),
        "neutral": dict(normal="#45475a", hover="#525468", press="#3b3d52",
                        dis="#31323f", fg="#cdd6f4"),
    }
    _ALL = []
    @staticmethod
    def palette_for(p):
        acc, sel, bg = p["accent"], p["sel"], p["bg"]
        return {
            "primary": dict(normal=acc, hover=_mix(acc, "#ffffff", 0.12),
                            press=_mix(acc, "#000000", 0.14),
                            dis=_mix(sel, bg, 0.45), fg=_ink(acc)),
            "neutral": dict(normal=sel, hover=_mix(sel, "#ffffff", 0.10),
                            press=_mix(sel, "#000000", 0.12),
                            dis=_mix(sel, bg, 0.55), fg=p["fg"]),
        }
    def __init__(self, master, text="", boot="neutral", command=None,
                 state="normal", **kw):
        self._command = command
        self._boot = boot
        self._text = text
        self._state = state
        mbg = getattr(master, "cget", lambda *_: BG)
        try:
            mbg = mbg("bg")
        except Exception:      # ttk parents have no -bg; theme bg == BG here
            mbg = BG
        super().__init__(master, bg=mbg, bd=0, highlightthickness=0, **kw)
        self._build()
        self.bind("<Enter>", lambda e: self._pick("hover"))
        self.bind("<Leave>", lambda e: self._pick("normal"))
        self.bind("<ButtonPress-1>", lambda e: self._pick("press"))
        self.bind("<ButtonRelease-1>", self._release)
        PillButton._ALL.append(weakref.ref(self))
    def _build(self):
        from PIL import Image, ImageDraw, ImageTk
        import tkinter.font as tkfont
        us = self.tk.call("tk", "scaling") / 1.333
        f = tkfont.nametofont("TkDefaultFont")
        h = f.metrics("linespace") + int(8 * us) * 2
        w = f.measure(self._text) + int(16 * us) * 2
        pal = PillButton.PAL[self._boot]
        imgs = {}
        for k in ("normal", "hover", "press", "dis"):
            img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            d.rounded_rectangle([0, 0, w - 1, h - 1], radius=h // 2, fill=pal[k])
            imgs[k] = ImageTk.PhotoImage(img)
        self._imgs = imgs
        tk.Label.configure(self, image=imgs["dis"] if self._state == "disabled"
                           else imgs["normal"], text=self._text,
                           compound="center", fg=pal["fg"],
                           disabledforeground=pal["fg"])
    def _release(self, e):
        self._pick("hover")
        if (self._state != "disabled" and self._command and
                0 <= e.x <= self.winfo_width() and
                0 <= e.y <= self.winfo_height()):
            self._command()
    def _pick(self, k="normal"):
        if self._state == "disabled":
            k = "dis"
        self._key = k
        try:
            super().configure(image=self._imgs[k])
        except Exception:
            pass
    def configure(self, cnf=None, **kw):
        cmd = kw.pop("command", None)
        if cmd is not None:
            self._command = cmd
        st = kw.pop("state", None)
        txt = kw.pop("text", None)
        rv = tk.Label.configure(self, cnf, **kw)
        if txt is not None:
            self._text = txt
            self._build()
        if st is not None:
            self._state = st
            self._pick(getattr(self, "_key", "normal"))
        return rv
    config = configure
    def cget(self, key):
        if key == "state":
            return self._state
        return tk.Label.cget(self, key)
    __getitem__ = cget

def mk_btn(parent, text="", boot="neutral", **kw):
    try:
        return PillButton(parent, text=text, boot=boot, **kw)
    except Exception:
        return ttk.Button(parent, text=text, **kw)

def find_shoots(parent):
    """dir -> list of (label, path) with complete origin_0..5.dng sets (top level + self)."""
    out = []
    def is_shoot(d):
        return all(os.path.isfile(os.path.join(d, f"origin_{i}.dng")) for i in range(6))
    if is_shoot(parent):
        out.append(("<this folder itself>", parent))
    try:
        subs = sorted(e.name for e in os.scandir(parent) if e.is_dir())
    except OSError:
        subs = []
    for s in subs:
        d = os.path.join(parent, s)
        if s.startswith(".") or s == "panoramas_out":
            continue
        if is_shoot(d):
            out.append((s, d))
    return out

def order_chrono(sel):
    """Chronological order, oldest first. Primary key: timestamp embedded in
    the folder name (PIC_2026_12_29_17_28_21, IMG_..., etc.) — immutable and
    immune to sidecars/copies touching mtime. Fallback: folder mtime."""
    import re as _re
    def key(item):
        m = _re.search(r'(\d{4})[-_]?(\d{2})[-_]?(\d{2})[-_](\d{2})[-_]?(\d{2})[-_]?(\d{2})',
                       os.path.basename(item[1]))
        if m:
            try:
                return datetime(*map(int, m.groups())).timestamp()
            except ValueError:
                pass
        try:
            return os.stat(item[1]).st_mtime
        except OSError:
            return 0.0
    return sorted(sel, key=key)

def next_pano_num(outdir):
    """First free pano-NNN number in outdir (chain continues across runs)."""
    mx = 0
    try:
        for e in os.scandir(outdir):
            m = re.fullmatch(r"pano-(\d{3,})\.(?:jpg|tif|tiff)", e.name, re.I)
            if m:
                mx = max(mx, int(m.group(1)))
    except OSError:
        pass
    return mx + 1

class App:
    def __init__(self, root):
        self.root = root
        root.title("Insta360 Pro — batch stitch")
        root.configure(bg=BG)
        # initial size follows the UI scale factor set before App() was built
        us = root.tk.call("tk", "scaling") / 1.333
        root.geometry("%dx%d" % (min(int(760 * min(us, 2.5)), root.winfo_screenwidth() - 80),
                                 min(int(640 * min(us, 2.5)), root.winfo_screenheight() - 140)))
        style = ttk.Style()
        tb_active = tb is not None and isinstance(root, tb.Window)
        if not tb_active:
            style.theme_use("clam")
            for w in ("TFrame","TLabel","TCheckbutton","TRadiobutton","TLabelframe"):
                style.configure(w, background=BG, foreground=FG)
            style.configure("TButton", background=BTN, foreground=FG, focuscolor=BTN)
            style.map("TButton", background=[("active", SEL)])
            style.configure("TEntry", fieldbackground=SEL, foreground=FG, insertcolor=FG)
            style.configure("TLabelframe.Label", background=BG, foreground=ACCENT)
            style.configure("Horizontal.TProgressbar", background=ACCENT, troughcolor=SEL)

        pad = dict(padx=10, pady=4)
        # --- parent folder ---
        row = ttk.Frame(root); row.pack(fill="x", **pad)
        ttk.Label(row, text="Parent folder:").pack(side="left")
        self.parent_var = tk.StringVar(value=os.path.expanduser("~/Pictures/360"))
        ttk.Entry(row, textvariable=self.parent_var).pack(side="left", fill="x", expand=True, padx=6)
        mk_btn(row, text="Browse…", command=self.pick_parent).pack(side="left")
        mk_btn(row, text="Rescan", command=self.scan).pack(side="left", padx=6)

        # --- shoot checklist ---
        lf = ttk.Labelframe(root, text="Shoots (a folder is listed when origin_0..5.dng are all present)")
        lf.pack(fill="x", **pad)
        canvas = tk.Canvas(lf, bg=BG, highlightthickness=0)
        sb = ttk.Scrollbar(lf, orient="vertical", command=canvas.yview)
        self.list_frame = ttk.Frame(canvas)
        self.list_frame.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=self.list_frame, anchor="nw")
        canvas.configure(yscrollcommand=sb.set, height=190)
        canvas.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=6)
        sb.pack(side="right", fill="y")
        self.checks = []          # (tk.BooleanVar, label, path, status_label)
        bar = ttk.Frame(lf); bar.pack(fill="x", padx=8, pady=(0, 6))
        mk_btn(bar, text="Select all", command=lambda: self.set_all(True)).pack(side="left")
        mk_btn(bar, text="Select none", command=lambda: self.set_all(False)).pack(side="left", padx=6)

        # --- options ---
        opts = ttk.Frame(root); opts.pack(fill="x", **pad)
        self.engine = tk.StringVar(value="darktable")
        self.mode = tk.StringVar(value="enblend")
        self.fmt = tk.StringVar(value="jpg")
        e = ttk.Labelframe(opts, text="RAW engine")
        e.pack(side="left", padx=(0, 10))
        import shutil
        self.has_dt = bool(shutil.which('darktable-cli'))
        if self.has_dt:
            ttk.Radiobutton(e, text="darktable (best look)", variable=self.engine, value="darktable").pack(anchor="w")
        else:
            self.engine.set("dcraw")
        ttk.Radiobutton(e, text="dcraw/libraw -a (portable)", variable=self.engine, value="dcraw").pack(anchor="w")
        if not self.has_dt:
            ttk.Label(e, text="darktable-cli not found on this system", foreground=MUT).pack(anchor="w")
        m = ttk.Labelframe(opts, text="Blend"); m.pack(side="left", padx=(0, 10))
        ttk.Radiobutton(m, text="enblend (crisp)", variable=self.mode, value="enblend").pack(anchor="w")
        ttk.Radiobutton(m, text="feather (no seams)", variable=self.mode, value="blend").pack(anchor="w")
        f = ttk.Labelframe(opts, text="Format"); f.pack(side="left")
        ttk.Radiobutton(f, text="jpg (recommended)", variable=self.fmt, value="jpg").pack(anchor="w")
        ttk.Radiobutton(f, text="tif 8-bit lossless", variable=self.fmt, value="tif8").pack(anchor="w")

        # --- output folder ---
        row = ttk.Frame(root); row.pack(fill="x", **pad)
        ttk.Label(row, text="Output folder:").pack(side="left")
        self.out_var = tk.StringVar(value=os.path.expanduser("~/Pictures/360/panoramas_out"))
        ttk.Entry(row, textvariable=self.out_var).pack(side="left", fill="x", expand=True, padx=6)
        mk_btn(row, text="Browse…", command=self.pick_out).pack(side="left")

        # --- run / progress ---
        run = ttk.Frame(root); run.pack(fill="x", **pad)
        self.start_btn = mk_btn(run, text="START BATCH", boot="primary", command=self.start)
        self.start_btn.pack(side="left")
        self.stop_btn = mk_btn(run, text="STOP", command=self.stop, state="disabled")
        self.stop_btn.pack(side="left", padx=8)
        self.open_btn = mk_btn(run, text="Open output", command=self.open_out, state="disabled")
        self.open_btn.pack(side="left", padx=8)
        self.status = tk.StringVar(value="")
        ttk.Label(run, textvariable=self.status).pack(side="left", padx=6)
        self.prog = ttk.Progressbar(root, maximum=100)
        self.prog.pack(fill="x", padx=10, pady=(2, 8))

        # --- log tail ---
        self.log = scrolledtext.ScrolledText(root, height=7, bg="#181825", fg=MUT,
                                             insertbackground=FG, relief="flat")
        self.log.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        self.q = queue.Queue()
        self.running = False
        self.stop_flag = False
        self.proc = None
        root.after(150, self.poll)
        self._gen = theme_generation()
        root.after(3000, self.watch_theme)
        self.scan()

    # ---------- desktop theme follow ----------
    def watch_theme(self):
        g = theme_generation()
        if g != getattr(self, "_gen", None):
            self._gen = g
            try:
                self.apply_theme()
            except Exception:
                pass
        self.root.after(3000, self.watch_theme)

    def apply_theme(self):
        r = read_desktop_theme()
        if not r:
            return
        slug, p = r
        old = {BG, FG, MUT, BTN, SEL}
        fg_old, mut_old = FG, MUT
        apply_globals(p)
        PillButton.PAL = PillButton.palette_for(p)
        if tb is not None and isinstance(self.root, tb.Window):
            try:
                from ttkbootstrap.themes.user import USER_THEMES
                USER_THEMES[slug] = {"type": p["mode"], "colors": tb_colors(p)}
                self.root.style.theme = slug   # restyles every ttk widget
            except Exception:
                pass
        def repaint(w):
            try:
                cls = w.winfo_class()
            except Exception:
                return
            if cls in ("Label", "Frame", "Canvas", "Text", "Toplevel",
                       "Checkbutton", "Radiobutton", "Button", "Entry"):
                try:
                    if str(w.cget("bg")) in old:
                        w.configure(bg=BG)
                    if str(w.cget("fg")) == fg_old:
                        w.configure(fg=FG)
                    elif str(w.cget("fg")) == mut_old:
                        w.configure(fg=MUT)
                    if str(w.cget("insertbackground")) == fg_old:
                        w.configure(insertbackground=FG)
                except Exception:
                    pass
            for c in w.winfo_children():
                repaint(c)
        repaint(self.root)
        for ref in list(PillButton._ALL):
            w = ref()
            if w is not None:
                try:
                    w._build()
                except Exception:
                    pass

    # ---------- UI helpers ----------
    def logline(self, s):
        self.log.configure(state="normal")
        self.log.insert("end", time.strftime("%H:%M:%S  ") + s + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def pick_parent(self):
        d = filedialog.askdirectory(initialdir=self.parent_var.get() or os.path.expanduser("~"))
        if d:
            self.parent_var.set(d)
            if not self.out_var.get() or "panoramas_out" in self.out_var.get():
                self.out_var.set(os.path.join(d, "panoramas_out"))
            self.scan()

    def pick_out(self):
        d = filedialog.askdirectory(initialdir=self.out_var.get() or self.parent_var.get())
        if d:
            self.out_var.set(d)

    def set_all(self, val):
        for c, *_ in self.checks:
            c.set(val)

    def scan(self):
        for w in self.list_frame.winfo_children():
            w.destroy()
        self.checks = []
        parent = self.parent_var.get()
        found = find_shoots(parent) if parent else []
        for label, path in found:
            var = tk.BooleanVar(value=True)
            row = ttk.Frame(self.list_frame); row.pack(fill="x", padx=4, pady=1)
            ttk.Checkbutton(row, text=label, variable=var).pack(side="left")
            stat = tk.Label(row, text="", bg=BG, fg=MUT, width=22, anchor="w")
            stat.pack(side="right")
            self.checks.append((var, label, path, stat))
        if not found:
            ttk.Label(self.list_frame, text=f"No complete shoots found under:\n{parent}",
                      foreground=MUT).pack(anchor="w", padx=8, pady=8)
        self.status.set(f"{len(found)} shoot(s) found")

    # ---------- batch ----------
    def start(self):
        if self.running:
            return
        sel = [(label, path) for c, label, path, _ in self.checks if c.get()]
        if not sel:
            self.status.set("Nothing selected"); return
        outdir = self.out_var.get().strip()
        if not outdir:
            self.status.set("Pick an output folder"); return
        os.makedirs(outdir, exist_ok=True)
        self.running = True
        self.stop_flag = False
        self.start_btn.configure(state="disabled", text="Running…")
        self.stop_btn.configure(state="normal")
        self.open_btn.configure(state="disabled")
        self.prog.configure(maximum=len(sel), value=0)
        self.prog["orient"] = "horizontal"
        ext = "tif" if self.fmt.get() == "tif8" else "jpg"
        threading.Thread(target=self.worker, args=(sel, outdir, ext), daemon=True).start()

    def stop(self):
        if not self.running:
            return
        self.stop_flag = True
        self.status.set("Stopping — killing current stitch…")
        self.stop_btn.configure(state="disabled")
        p = self.proc
        if p is not None and p.poll() is None:
            import signal
            try:
                pgid = os.getpgid(p.pid)
                os.killpg(pgid, signal.SIGTERM)
                threading.Timer(5.0, lambda: p.poll() is None and
                                os.killpg(pgid, signal.SIGKILL)).start()
            except (ProcessLookupError, PermissionError, OSError):
                pass

    def worker(self, sel, outdir, ext):
        logdir = os.path.join(outdir, ".logs"); os.makedirs(logdir, exist_ok=True)
        env = dict(os.environ, RAW_ENGINE=self.engine.get(), MODE=self.mode.get(),
                   OPT_PTO=os.environ.get("OPT_PTO", os.path.join(HERE, "examples", "insta360_pro.geometry.pto")))
        ok = fail = 0
        n = next_pano_num(outdir)
        for label, path in order_chrono(sel):
            if self.stop_flag:
                self.q.put(("log", "batch stopped by user"))
                break
            name = os.path.basename(path)
            # timeline-ready chain: pano-001.ext = oldest shoot (folder name timestamp)
            out = os.path.join(outdir, f"pano-{n:03d}.{ext}")
            logp = os.path.join(logdir, f"pano-{n:03d}_{name}.log")
            self.q.put(("item", label, "running"))
            self.q.put(("log", f"> {os.path.basename(out)} <= {name}: "
                               f"{self.engine.get()}/{self.mode.get()}/.{ext}"))
            t0 = time.time()
            try:
                with open(logp, "wb") as lf:
                    self.proc = subprocess.Popen(["bash", STITCH, path, out],
                                                 env=env, stdout=lf, stderr=subprocess.STDOUT,
                                                 cwd=HERE, start_new_session=True)
                    rc = self.proc.wait()
            except Exception as e:
                rc, _ = 1, self.q.put(("log", f"launch error: {e}"))
            finally:
                self.proc = None
            if self.stop_flag:
                # manual stop: current shoot aborted, number stays free,
                # no gap; drop any partial output the kill interrupted
                try:
                    if os.path.isfile(out):
                        os.remove(out)
                except OSError:
                    pass
                self.q.put(("item", label, "stopped"))
                self.q.put(("progress", 1))
                self.q.put(("log", "batch stopped by user"))
                break
            if rc == 0 and os.path.isfile(out):
                ok += 1
                n += 1   # numbers are only consumed by real files: no gaps
                self.q.put(("item", label, "ok"))
                self.q.put(("log", f"< {name} done in {time.time()-t0:.0f}s -> {out}"))
            else:
                fail += 1
                try:
                    open(out + ".failed", "w").write(path + "\n")
                except OSError:
                    pass
                tail = ""
                try:
                    tail = " | ".join(open(logp, errors="replace").read().splitlines()[-3:])
                except OSError:
                    pass
                self.q.put(("item", label, f"FAIL rc={rc}"))
                self.q.put(("log", f"! {name} FAILED (rc={rc}) log: {logp}"))
                if tail:
                    self.q.put(("log", f"  tail: {tail}"))
            self.q.put(("progress", 1))
        self.q.put(("done", ok, fail, outdir))

    def poll(self):
        try:
            while True:
                msg = self.q.get_nowait()
                kind = msg[0]
                if kind == "progress":
                    self.prog["value"] += 1
                elif kind == "log":
                    self.logline(msg[1])
                elif kind == "item":
                    for c, label, path, stat in self.checks:
                        if label == msg[1]:
                            st = msg[2]
                            stat.configure(text={"running": "stitching…", "ok": "✓ done",
                                                 "stopped": "stopped"}.get(st, st),
                                           fg={"running": ACCENT, "ok": OKC,
                                               "stopped": MUT}.get(st, BAD))
                            break
                elif kind == "done":
                    ok, fail, outdir = msg[1], msg[2], msg[3]
                    self.running = False
                    self.start_btn.configure(state="normal", text="START BATCH")
                    self.stop_btn.configure(state="disabled")
                    self.open_btn.configure(state="normal")
                    verb = "stopped" if self.stop_flag else "complete"
                    self.status.set(f"Batch {verb} — {ok} ok, {fail} failed")
                    if fail == 0:
                        self.q.put(("noop",))
        except queue.Empty:
            pass
        self.root.after(150, self.poll)

    def open_out(self):
        d = self.out_var.get()
        if d and os.path.isdir(d):
            subprocess.Popen(["xdg-open", d])

def apply_ui_scale(root):
    # Tk is not HiDPI-aware: under XWayland with zero-scaling it sees raw
    # pixels and no DPI hint (Xft.dpi/xsettingsd usually absent on wlroots),
    # so default 96-dpi metrics render tiny on high-resolution panels.
    # Override explicitly with INSTA360_UI_SCALE=1.5 etc.
    try:
        s = float(os.environ.get("INSTA360_UI_SCALE", "") or "")
    except ValueError:
        s = None
    if s is None:
        # HiDPI laptop panel (wide physical screen under XWayland
        # zero-scaling): plain Tk metrics are unreadably small there.
        # Override with INSTA360_UI_SCALE (must be passed as
        # flatpak run --env=INSTA360_UI_SCALE=... to reach the sandbox).
        s = 2.0 if root.winfo_screenwidth() >= 2400 else 1.0
    if s != 1.0:
        root.tk.call("tk", "scaling", root.tk.call("tk", "scaling") * s)
        # Xft-backed Tk fonts here ignore 'tk scaling' entirely for px
        # resolution (measured: 10pt stayed 15px at scaling 4.0). Negative
        # font size means PIXELS: convert every named font from its point
        # size to (pt * 96/72 * s) pixels — exact, scaling-independent.
        import tkinter.font as tkfont
        for name in root.tk.splitlist(root.tk.call("font", "names")):
            try:
                f = tkfont.nametofont(str(name))
                z = float(f.cget("size"))
                px = int(round(abs(z) * (96.0 / 72.0) * s))
                f.configure(size=-px)          # negative => pixels
            except Exception:
                pass

if __name__ == "__main__":
    root = None
    desktop = read_desktop_theme()
    if desktop:
        # follow the Omarchy theme applied on the desktop
        slug, p = desktop
        apply_globals(p)
        PillButton.PAL = PillButton.palette_for(p)
    if tb is not None:
        try:
            # v1.13 custom theme route: USER_THEMES registry, merged into
            # STANDARD_THEMES as {'type':.., 'colors':{..}}
            from ttkbootstrap.themes.user import USER_THEMES
            if desktop:
                USER_THEMES[slug] = {"type": p["mode"], "colors": tb_colors(p)}
                root = tb.Window(themename=slug)
            else:
                raise KeyError("no desktop theme; use mocha fallback")
        except Exception:
                USER_THEMES["mocha"] = {"type": "dark", "colors": {
                    "primary": "#89b4fa", "secondary": "#9399b2",
                    "success": "#a6e3a1", "info": "#89dceb", "warning": "#f9e2af",
                    "danger": "#f38ba8", "light": "#313244", "dark": "#11111b",
                    "bg": "#1e1e2e", "fg": "#cdd6f4", "selectbg": "#45475a",
                    "selectfg": "#cdd6f4", "border": "#45475a",
                    "inputfg": "#cdd6f4", "inputbg": "#313244", "active": "#45475a",
            }}
                root = tb.Window(themename="mocha")
        except Exception:
            root = None
    if root is None:
        root = tk.Tk()
    apply_ui_scale(root)
    App(root)
    root.mainloop()
