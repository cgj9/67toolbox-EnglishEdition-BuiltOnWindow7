# -*- coding: utf-8 -*-
import tkinter as tk
from tkinter import messagebox, scrolledtext, filedialog, simpledialog, ttk, font as tkfont
import os, sys, subprocess, shutil, random, configparser, ctypes, csv, io, traceback
import re, threading, urllib.request, hashlib, time, tempfile, base64

VERSION = "1.0"

# ===== Crash log: a -w build has no console, so errors must go to disk, otherwise it is "the window flashes and vanishes" =====
LOG_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "67toolbox")
LOG_PATH = os.path.join(LOG_DIR, "_error.log")


def log_crash(where, exc_type, exc, tb):
    try:
        if not os.path.isdir(LOG_DIR):
            os.makedirs(LOG_DIR)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write("=== %s  %s ===\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), where))
            f.write("".join(traceback.format_exception(exc_type, exc, tb)))
            f.write("\n")
    except Exception:
        pass

# ===== Single instance: only one 67 Toolbox may run =====
_MUTEX_HANDLE = None


def _focus_existing_window():
    """Bring the already-running window to the front; return False if none"""
    try:
        u32 = ctypes.windll.user32
        hwnd = u32.FindWindowW(None, "67 Toolbox v" + VERSION)
        if hwnd:
            u32.ShowWindow(hwnd, 9)          # SW_RESTORE: restores even when minimized
            u32.SetForegroundWindow(hwnd)
            return True
    except Exception:
        pass
    return False


def single_instance():
    """True on first launch; False when an instance is already running"""
    global _MUTEX_HANDLE
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.restype = ctypes.c_void_p
        k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
        _MUTEX_HANDLE = k32.CreateMutexW(None, False, "67Toolbox_SingleInstance")
        if ctypes.get_last_error() == 183:   # ERROR_ALREADY_EXISTS
            return False
    except Exception:
        pass                                  # no mutex is not an error, keep starting
    return True




# Draw in real pixels, or at 125% scaling Windows stretches the window and hides half of it
try:
    ctypes.windll.user32.SetProcessDPIAware()
except Exception:
    pass


def is_admin():
    try:
        return ctypes.windll.shell32.IsUserAnAdmin()
    except Exception:
        return False


# Elevate on start: from source we relaunch ourselves once; a frozen exe is elevated by its manifest, never relaunched
_IS_FROZEN = getattr(sys, "frozen", False)


def _tip(title, text, flags=0x30):
    """Native message box for the moments before Tk exists, so we never exit silently"""
    try:
        ctypes.windll.user32.MessageBoxW(None, text, title, flags)
    except Exception:
        pass


if not is_admin() and not os.environ.get("67_NO_ELEV"):
    if _IS_FROZEN:
        # The manifest asks for admin, so reaching this point means the right was stripped: say so
        _tip("Administrator rights required",
             "67 Toolbox has to run as administrator, otherwise memory cleanup and killing processes cannot work.\n\n"
             "Right-click this program and choose \"Run as administrator\".")
        sys.exit()
    if _focus_existing_window():
        sys.exit()
    params = subprocess.list2cmdline(sys.argv[1:]) if len(sys.argv) > 1 else ""
    cwd = os.getcwd()
    ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, params, cwd, 1)
    sys.exit()

def net_exe():
    """Absolute path to net.exe: survives trimmed systems that drop System32 from PATH"""
    return os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'net.exe')

def sys_exe(name):
    """Absolute path under System32, so PATH cannot hide it on a trimmed system"""
    root = os.environ.get('SystemRoot', r'C:\Windows')
    return os.path.join(root, 'System32', name)


def call(exe, args, timeout=8):
    """Silent run with a timeout; returns None on timeout or error, never blocks the main thread"""
    try:
        return subprocess.run([exe] + list(args), timeout=timeout,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return None
    except Exception:
        return None


def run_in_thread(parent, work, on_done=None, interval=250):
    """Run slow work in a worker thread and poll from the main loop so the UI never freezes"""
    box = {"done": False, "val": None, "err": None}

    def worker():
        try:
            box["val"] = work()
        except Exception as e:
            box["err"] = e
        finally:
            box["done"] = True

    t = threading.Thread(target=worker)
    t.daemon = True
    t.start()

    def poll():
        try:
            if parent is not None and not parent.winfo_exists():
                return
        except Exception:
            return
        if not box["done"]:
            try:
                parent.after(interval, poll)
            except Exception:
                return
            return
        if on_done is None:
            return
        try:
            on_done(box["val"], box["err"])
        except Exception:
            pass

    try:
        parent.after(interval, poll)
    except Exception:
        pass



if getattr(sys, 'frozen', False):
    BASE_DIR = sys._MEIPASS
    EXE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    EXE_DIR = BASE_DIR


# ===== Matrix rain / 67 mode (same engine, swappable charset) =====
RAIN_MAXTRAIL = 16
# ===== Game list (add one line here to add a game) =====
# Format: ("folder under Games", "launcher exe", "name shown in the UI")
# Example: ("pvz", "2.exe", "1. Plants vs. Zombies")
GAMES = [
]

# ===== Website list (add one line here to add a site) =====
# Format: ("display name", "full url", "what the site is for")
SITES = [
    ("GitHub", "https://github.com",
     "The largest code host: find open-source projects, grab tools, read other people's code"),
    ("CurseForge", "https://www.curseforge.com",
     "Mods, modpacks and plugins for Minecraft and other games"),
    ("Modrinth", "https://modrinth.com",
     "Minecraft mod and modpack downloads: open source, no ads, fast updates"),
    ("MCMod Wiki", "https://www.mcmod.cn",
     "Chinese Minecraft wiki: mods, items, crafting recipes and tutorials"),
    ("Wikipedia", "https://zh.wikipedia.org",
     "Wikipedia: entries on people, history, science and more"),
    ("Microsoft", "https://www.microsoft.com/zh-cn",
     "Microsoft official site: system images, Office and runtimes"),
    ("MSDN", "https://msdn.itellyou.cn",
     "MSDN, I Tell You: original Microsoft images and a tool archive"),
    ("Afdian", "https://afdian.com",
     "Creator sponsorship platform: support authors and projects you like"),
    ("Google Play", "https://play.google.com/store",
     "Official Google Play store: Android apps and games"),
    ("CSDN Blog", "https://blog.csdn.net",
     "Blog community of Chinese developers: search errors, read tutorials"),
    ("China Honker Union", "https://www.chinesehongker.com",
     "Security community and forum: news and technical posts"),
    ("WeChat", "https://weixin.qq.com",
     "WeChat official site: desktop and mobile clients"),
    ("QQ", "https://im.qq.com",
     "QQ official site: desktop and mobile clients"),
    ("DingTalk", "https://www.dingtalk.com",
     "DingTalk official site: office and online classroom client"),
    ("Duolingo", "https://www.duolingo.com",
     "Duolingo: free language learning site"),
    ("Minecraft", "https://www.minecraft.net/zh-hans",
     "Minecraft international site: buy the game, read the news"),
    ("Minecraft China", "https://mc.163.com",
     "NetEase's Minecraft China site: free client download"),
]

# 3D globe: real frame source plus the regex that strips ANSI codes
EARTH_URL = "https://ascii.live/earth"
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[a-zA-Z]")
CONFIG = {}


def effect_matrix_rain(chars="01", title="Matrix Rain", overlay=""):
    win = tk.Toplevel()
    win.title(title)
    win.configure(bg="#000000")
    SW = win.winfo_screenwidth()
    SH = win.winfo_screenheight()
    WW = min(900, SW - 80)
    WH = min(620, SH - 140)
    win.geometry("%dx%d+%d+%d" % (WW, WH, (SW - WW) // 2, (SH - WH) // 2))
    # Drag the edge, maximize, go fullscreen: any size works
    win.resizable(True, True)
    win.minsize(360, 240)

    cv = tk.Canvas(win, bg="#000000", highlightthickness=0, bd=0)
    cv.pack(fill="both", expand=True)
    win.update_idletasks()

    CW, CH = 26, 30
    FONT = ("Consolas", 22, "bold")
    SPEEDS = (0.35, 0.45, 0.55, 0.7, 0.85)
    MIN_TRAIL = 8
    MT = RAIN_MAXTRAIL
    st = {"alive": True, "job": None, "cols": 0, "rows": 0,
          "pool": [], "rain": [], "w": 0, "h": 0}

    def rebuild():
        """Rebuild columns from the canvas size so the rain still fills the screen after a resize"""
        if not st["alive"]:
            return
        try:
            w = max(1, cv.winfo_width())
            h = max(1, cv.winfo_height())
        except tk.TclError:
            st["alive"] = False
            return
        if w < 60 or h < 60:
            return
        st["w"], st["h"] = w, h
        cols = max(1, w // CW)
        rows = max(2, h // CH)
        st["cols"], st["rows"] = cols, rows
        cv.delete("all")
        st["pool"] = []
        st["rain"] = []
        for c in range(cols):
            items = []
            for _ in range(MT):
                items.append(cv.create_text(c * CW + CW // 2, 0, text="",
                                            fill="#000000", font=FONT, state="hidden"))
            st["pool"].append(items)
            st["rain"].append({
                "y": float(-random.randint(0, rows * 2)),
                "spd": random.choice(SPEEDS),
                "trail": random.randint(MIN_TRAIL, max(MIN_TRAIL, min(MT, rows - 1))),
                "chars": [random.choice(chars) for _ in range(MT)],
            })
        if overlay:
            cv.create_text(w // 2, 40, text=overlay, fill="#00ff66",
                           font=("Segoe UI", 22, "bold"))
        tip = cv.create_text(w - 96, h - 24, text="ESC / Enter to exit",
                             fill="#1f5c1f", font=("Segoe UI", 11))
        win.after(4000, lambda: cv.delete(tip))

    def on_resize(event=None):
        if not st["alive"]:
            return
        if st["job"]:
            try:
                win.after_cancel(st["job"])
            except Exception:
                pass
        try:
            st["job"] = win.after(160, rebuild)
        except tk.TclError:
            st["alive"] = False

    def tick():
        if not st["alive"]:
            return
        try:
            if not win.winfo_exists():
                st["alive"] = False
                return
            cols, rows = st["cols"], st["rows"]
            if cols and rows:
                rain, pool = st["rain"], st["pool"]
                for c in range(cols):
                    col = rain[c]
                    col["y"] += col["spd"]
                    if col["y"] - col["trail"] > rows:
                        col["y"] = float(-random.randint(0, rows))
                        col["spd"] = random.choice(SPEEDS)
                        col["trail"] = random.randint(MIN_TRAIL,
                                                      max(MIN_TRAIL, min(MT, rows - 1)))
                        col["chars"] = [random.choice(chars) for _ in range(MT)]
                    for i in range(MT):
                        if random.random() < 0.04:
                            col["chars"][i] = random.choice(chars)

                    head = int(col["y"])
                    tl = min(col["trail"], MT)
                    items = pool[c]
                    for k in range(MT):
                        it = items[k]
                        if k < tl:
                            r = head - k
                            if 0 <= r < rows:
                                if k == 0:
                                    color = "#e8ffe8"
                                elif k == 1:
                                    color = "#7dff7d"
                                else:
                                    t = 1.0 - float(k) / tl
                                    g = int(255 * (t ** 1.1))
                                    if g < 14:
                                        g = 0
                                    color = "#00%02x00" % g
                                cv.coords(it, c * CW + CW // 2, r * CH + CH // 2)
                                cv.itemconfig(it, text=col["chars"][k], fill=color,
                                              state="normal")
                                continue
                        cv.itemconfig(it, state="hidden")
        except tk.TclError:
            # The main window closed and took the canvas with it; stop quietly
            st["alive"] = False
            return
        try:
            win.after(70, tick)
        except tk.TclError:
            st["alive"] = False

    def close_rain(event=None):
        st["alive"] = False
        try:
            win.destroy()
        except Exception:
            pass

    def on_destroy(event=None):
        try:
            if event is None or event.widget is win:
                st["alive"] = False
        except Exception:
            st["alive"] = False

    win.bind("<Escape>", close_rain)
    win.bind("<Return>", close_rain)
    win.bind("<KP_Enter>", close_rain)
    cv.bind("<Escape>", close_rain)
    cv.bind("<Return>", close_rain)
    cv.bind("<Configure>", on_resize)
    win.bind("<Destroy>", on_destroy)
    win.protocol("WM_DELETE_WINDOW", close_rain)
    win.focus_force()
    rebuild()
    tick()

# ==================== V4.4: shared fullscreen helpers ====================
FULLSCREEN_TIP = "Press ESC or Enter to exit"


def _fx_win(title, bg="#000000"):
    """Fullscreen effect window: borderless, topmost, covers the whole screen. Returns (win, canvas, sw, sh)"""
    win = tk.Toplevel()
    win.title(title)
    try:
        win.overrideredirect(True)
        win.attributes("-topmost", True)
    except Exception:
        pass
    sw = win.winfo_screenwidth()
    sh = win.winfo_screenheight()
    win.geometry("%dx%d+0+0" % (sw, sh))
    win.configure(bg=bg)
    cv = tk.Canvas(win, bg=bg, highlightthickness=0, bd=0)
    cv.pack(fill="both", expand=True)
    return win, cv, sw, sh


def _fx_tip(cv, w, h, text=FULLSCREEN_TIP, color="#4a4a4a", size=11):
    """Bottom-centered exit hint that every fullscreen window shows so the user knows how to leave"""
    cv.create_text(w // 2, h - 28, text=text, fill=color,
                   font=("Segoe UI", size), tags="tip")


def _fx_exit(win, cv, state):
    """ESC, Enter and the close button all exit cleanly and clear the running flag"""
    def close(event=None):
        state["alive"] = False
        try:
            win.destroy()
        except Exception:
            pass

    for w in (win, cv):
        w.bind("<Escape>", close)
        w.bind("<Return>", close)
        w.bind("<KP_Enter>", close)
    win.bind("<Destroy>", lambda e: state.update(alive=False))
    win.protocol("WM_DELETE_WINDOW", close)
    try:
        win.focus_force()
    except Exception:
        pass
    return close


def effect_starfield():
    """Star field: dots rush out from the center, close ones stretch into speed lines"""
    win, cv, sw, sh = _fx_win("Star Field    " + FULLSCREEN_TIP)
    cx, cy = sw / 2.0, sh / 2.0
    base = min(sw, sh) * 0.55
    st = {"alive": True}
    N = 190
    stars = []
    items = []
    for _ in range(N):
        stars.append([random.uniform(-1.0, 1.0),
                      random.uniform(-1.0, 1.0),
                      random.uniform(0.12, 1.0)])
        items.append(cv.create_line(0, 0, 0, 0, fill="#ffffff"))

    _fx_tip(cv, sw, sh)

    def proj(x, y, z):
        s = 0.16 / z
        return cx + x * s * base, cy + y * s * base

    def tick():
        if not st["alive"]:
            return
        try:
            for i in range(N):
                s = stars[i]
                z0 = s[2]
                # The closer they get, the faster they run: that sells the "flying at your face" feel
                s[2] = z0 - (0.010 + 0.028 * (1.0 - z0))
                if s[2] <= 0.10:
                    s[0] = random.uniform(-1.0, 1.0)
                    s[1] = random.uniform(-1.0, 1.0)
                    s[2] = 1.0
                    cv.coords(items[i], 0, 0, 0, 0)
                    continue
                x1, y1 = proj(s[0], s[1], z0)
                x2, y2 = proj(s[0], s[1], s[2])
                cv.coords(items[i], x1, y1, x2, y2)
                near = 1.0 - s[2]
                g = int(120 + 135 * near)
                if g > 255:
                    g = 255
                cv.itemconfig(items[i],
                              fill="#%02x%02x%02x" % (g, g, min(255, g + 18)),
                              width=1 if near < 0.55 else 2)
            win.after(40, tick)
        except tk.TclError:
            st["alive"] = False

    _fx_exit(win, cv, st)
    tick()


def effect_plasma():
    """Plasma cloud: full-screen color blotches drifting slowly, purple red blue green bleeding together"""
    import math, colorsys
    win, cv, sw, sh = _fx_win("Plasma Cloud    " + FULLSCREEN_TIP, bg="#08000f")
    cell = max(26, min(sw, sh) // 20)
    cols = sw // cell + 1
    rows = sh // cell + 1
    rects = []
    for r in range(rows):
        for c in range(cols):
            rects.append(cv.create_rectangle(c * cell, r * cell,
                                             c * cell + cell, r * cell + cell,
                                             outline="", fill="#000000"))
    # 256-entry palette: each frame only looks up a table instead of computing HSV, fast enough on old machines
    # Hue stays within cyan-blue-purple-pink and shadows sink near black, so it reads as fog, not a thermal camera
    pal = []
    for i in range(256):
        v = i / 255.0
        rr, gg, bb = colorsys.hsv_to_rgb(0.52 + 0.42 * v, 0.74, 0.22 + 0.78 * (v ** 1.2))
        pal.append("#%02x%02x%02x" % (int(rr * 255), int(gg * 255), int(bb * 255)))

    st = {"alive": True, "t": 0.0}
    _fx_tip(cv, sw, sh, color="#6b5b7a")

    def tick():
        if not st["alive"]:
            return
        try:
            t = st["t"]
            st["t"] = t + 0.085
            k = 0
            for r in range(rows):
                yy = r * 0.26
                for c in range(cols):
                    xx = c * 0.26
                    v = (math.sin(xx + t)
                         + math.sin(yy * 1.13 + t * 1.17)
                         + math.sin((xx + yy) * 0.55 + t * 0.79)
                         + math.sin(math.sqrt(xx * xx + yy * yy) * 0.9 - t * 1.23))
                    idx = int((v / 4.0 + 0.5) * 255.0) & 255
                    cv.itemconfig(rects[k], fill=pal[idx])
                    k += 1
            win.after(115, tick)
        except tk.TclError:
            st["alive"] = False

    _fx_exit(win, cv, st)
    tick()


def effect_kaleidoscope():
    """Kaleidoscope: one freehand stroke mirrored into 24 directions, filling up over time"""
    import math, colorsys
    win, cv, sw, sh = _fx_win("Kaleidoscope    " + FULLSCREEN_TIP, bg="#050505")
    cx, cy = sw / 2.0, sh / 2.0
    R = min(sw, sh) * 0.46
    st = {"alive": True, "hue": random.random(), "groups": []}
    SEG = 12
    TAU = 2.0 * math.pi

    _fx_tip(cv, sw, sh)

    def tick():
        if not st["alive"]:
            return
        try:
            st["hue"] = (st["hue"] + 0.026) % 1.0
            rr, gg, bb = colorsys.hsv_to_rgb(st["hue"], 0.72, 1.0)
            col = "#%02x%02x%02x" % (int(rr * 255), int(gg * 255), int(bb * 255))

            # One stroke: a random start point and a random direction in polar space
            r1 = random.uniform(0.10, 1.0) * R
            a1 = random.uniform(0.0, TAU)
            ln = random.uniform(0.05, 0.34) * R
            ang = random.uniform(0.0, TAU)
            x1 = math.cos(a1) * r1
            y1 = math.sin(a1) * r1
            x2 = x1 + math.cos(ang) * ln
            y2 = y1 + math.sin(ang) * ln

            g = []
            for k in range(SEG):
                th = k * TAU / SEG
                ca, sa = math.cos(th), math.sin(th)
                for mirror in (1, -1):
                    px, py = x1 * mirror, y1
                    qx, qy = x2 * mirror, y2
                    X1 = cx + px * ca - py * sa
                    Y1 = cy + px * sa + py * ca
                    X2 = cx + qx * ca - qy * sa
                    Y2 = cy + qx * sa + qy * ca
                    g.append(cv.create_line(X1, Y1, X2, Y2, fill=col, width=2))
            st["groups"].append(g)
            # When full, wipe the oldest batch so the density stays constant instead of smearing
            if len(st["groups"]) > 24:
                for it in st["groups"].pop(0):
                    cv.delete(it)
            win.after(85, tick)
        except tk.TclError:
            st["alive"] = False

    _fx_exit(win, cv, st)
    tick()


def effect_cube():
    """Rotating cube: a wireframe spinning with its eight vertices labeled A to H"""
    import math
    win, cv, sw, sh = _fx_win("Rotating Cube    " + FULLSCREEN_TIP)
    cx, cy = sw / 2.0, sh / 2.0
    S = min(sw, sh) * 0.26
    V = [(-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1),
         (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]
    E = [(0, 1), (1, 2), (2, 3), (3, 0),
         (4, 5), (5, 6), (6, 7), (7, 4),
         (0, 4), (1, 5), (2, 6), (3, 7)]
    LET = "ABCDEFGH"

    cv.create_text(cx, cy - S * 1.75, text="wireframe cube", fill="#2f5c3f",
                   font=("Segoe UI", 13))
    lines = [cv.create_line(0, 0, 0, 0, fill="#00c853", width=2) for _ in E]
    dots = [cv.create_oval(0, 0, 0, 0, outline="", fill="#ffffff") for _ in V]
    labs = [cv.create_text(0, 0, text=LET[i], fill="#69f0ae",
                           font=("Consolas", 13, "bold")) for i in range(8)]

    _fx_tip(cv, sw, sh)

    st = {"alive": True, "a": 0.0, "b": 0.0}

    def tick():
        if not st["alive"]:
            return
        try:
            st["a"] += 0.021
            st["b"] += 0.013
            ca, sa = math.cos(st["a"]), math.sin(st["a"])
            cb, sb = math.cos(st["b"]), math.sin(st["b"])
            P = []
            for (x, y, z) in V:
                x1 = x * cb + z * sb
                z1 = -x * sb + z * cb
                y2 = y * ca - z1 * sa
                z2 = y * sa + z1 * ca
                d = 3.4
                k = d / (d - z2)
                P.append((cx + x1 * S * k, cy + y2 * S * k, z2))
            for i, (p, q) in enumerate(E):
                x1, y1, z1 = P[p]
                x2, y2, z2 = P[q]
                cv.coords(lines[i], x1, y1, x2, y2)
                # Nearer edges glow brighter, which is what gives it depth
                g = int(120 + 110 * ((z1 + z2) / 2.0 + 1.0) / 2.0)
                cv.itemconfig(lines[i], fill="#%02x%02x%02x" % (0, min(255, g), int(g * 0.55)))
            for i, (x, y, z) in enumerate(P):
                cv.coords(dots[i], x - 3, y - 3, x + 3, y + 3)
                cv.coords(labs[i], x + 13, y - 13)
            win.after(40, tick)
        except tk.TclError:
            st["alive"] = False

    _fx_exit(win, cv, st)
    tick()


def effect_particle_text(text="THIS IS NOT A BSOD"):
    """Text particles: a sentence explodes into hundreds of dots, then reassembles itself"""
    win, cv, sw, sh = _fx_win("Text Particles    " + FULLSCREEN_TIP)
    scale = max(4, min(sw, sh) // 150)
    H = 16 * scale
    cells = []
    for ch in text:
        cells.append(_char_rows(ch, scale))
    gap = scale * 6
    total = sum(w for w, _ in cells) + gap * max(0, len(cells) - 1)
    x0 = max(8, (sw - total) // 2)
    y0 = max(8, (sh - H) // 2)

    # Collect every lit pixel of the glyph mask and use them as the particles' landing spots
    pts = []
    px0 = x0
    for (w, rows) in cells:
        for ry, bits in enumerate(rows):
            if not bits:
                continue
            for rx in range(w):
                if bits & (1 << (w - 1 - rx)):
                    pts.append((px0 + rx, y0 + ry))
        px0 += w + gap
    if len(pts) > 400:
        stepf = len(pts) / 400.0
        pts = [pts[int(i * stepf)] for i in range(400)]
    if not pts:
        pts = [(sw // 2, sh // 2)]

    P = []
    for (tx, ty) in pts:
        P.append([random.uniform(0.0, float(sw)), random.uniform(0.0, float(sh)),
                  random.uniform(-3.2, 3.2), random.uniform(-3.2, 3.2),
                  float(tx), float(ty)])
    ovals = [cv.create_oval(0, 0, 0, 0, outline="", fill="#00e676") for _ in P]
    lab = cv.create_text(sw // 2, 46, text="", fill="#1f5c3f", font=("Segoe UI", 13))

    _fx_tip(cv, sw, sh)

    st = {"alive": True, "f": 0}
    FS, GS, HD = 42, 48, 46      # frames for scatter, gather and hold

    def scatter():
        for p in P:
            p[2] = random.uniform(-3.2, 3.2)
            p[3] = random.uniform(-3.2, 3.2)

    def tick():
        if not st["alive"]:
            return
        try:
            st["f"] += 1
            f = st["f"]
            if f < FS:
                mode = "free"
            elif f < FS + GS:
                mode = "gather"
            elif f < FS + GS + HD:
                mode = "hold"
            else:
                st["f"] = 0
                scatter()
                mode = "free"

            if mode == "free":
                for i in range(len(P)):
                    p = P[i]
                    p[0] += p[2]
                    p[1] += p[3]
                    if p[0] < 0.0:
                        p[0] = 0.0
                        p[2] = -p[2]
                    elif p[0] > sw:
                        p[0] = float(sw)
                        p[2] = -p[2]
                    if p[1] < 0.0:
                        p[1] = 0.0
                        p[3] = -p[3]
                    elif p[1] > sh:
                        p[1] = float(sh)
                        p[3] = -p[3]
                    cv.coords(ovals[i], p[0] - 2, p[1] - 2, p[0] + 2, p[1] + 2)
                cv.itemconfig(lab, text="")
            elif mode == "gather":
                for i in range(len(P)):
                    p = P[i]
                    p[0] += (p[4] - p[0]) * 0.14
                    p[1] += (p[5] - p[1]) * 0.14
                    cv.coords(ovals[i], p[0] - 2, p[1] - 2, p[0] + 2, p[1] + 2)
            else:
                cv.itemconfig(lab, text="all back in place")

            win.after(45, tick)
        except tk.TclError:
            st["alive"] = False

    _fx_exit(win, cv, st)
    tick()


def effect_tunnel():
    """Time tunnel: square frames rush outward from the center, faster and faster"""
    win, cv, sw, sh = _fx_win("Time Tunnel    " + FULLSCREEN_TIP)
    cx, cy = sw / 2.0, sh / 2.0
    S = min(sw, sh) * 0.16
    N = 34
    SPAN = 0.085
    zs = []
    rects = []
    for i in range(N):
        zs.append(0.10 + i * SPAN)
        rects.append(cv.create_rectangle(0, 0, 0, 0, outline="#0a2438", width=2))

    _fx_tip(cv, sw, sh)

    st = {"alive": True}

    def tick():
        if not st["alive"]:
            return
        try:
            for i in range(N):
                zs[i] -= 0.052
                if zs[i] < 0.10:
                    zs[i] += N * SPAN
                z = zs[i]
                hw = S / z
                hh = hw * 0.62
                cv.coords(rects[i], cx - hw, cy - hh, cx + hw, cy + hh)
                # Far frames stay dark, near ones fade to white-blue: that is the whole depth cue
                g = min(255, int(30 + 225 * (1.0 - (z - 0.10) / (N * SPAN))))
                cv.itemconfig(rects[i],
                              outline="#%02x%02x%02x" % (int(g * 0.45), int(g * 0.8), g),
                              width=1 if z > 1.6 else (2 if z > 0.6 else 3))
            win.after(40, tick)
        except tk.TclError:
            st["alive"] = False

    _fx_exit(win, cv, st)
    tick()


def effect_static_snow():
    """Static snow: full-screen noise like a dead TV, plus one bright horizontal rolling band"""
    win, cv, sw, sh = _fx_win("Static Snow    " + FULLSCREEN_TIP)
    cell = max(14, sw // 46)
    cols = max(20, sw // cell)
    rows = max(12, sh // cell)
    total = cols * rows
    rects = []
    for r in range(rows):
        for c in range(cols):
            rects.append(cv.create_rectangle(c * cell, r * cell,
                                             c * cell + cell, r * cell + cell,
                                             outline="", fill="#000000"))
    band = cv.create_rectangle(0, 0, sw, cell + 6, outline="", fill="#3a3a3a")
    _fx_tip(cv, sw, sh, color="#7a7a7a")
    cv.tag_raise(band)
    cv.tag_raise("tip")

    st = {"alive": True, "by": -40.0}

    def tick():
        if not st["alive"]:
            return
        try:
            # Refresh only a third of the cells per frame: a full refresh becomes a slideshow on old machines
            for _ in range(total // 3):
                k = random.randrange(total)
                if random.random() < 0.11:
                    g = random.randint(150, 255)
                else:
                    g = random.randint(0, 64)
                cv.itemconfig(rects[k], fill="#%02x%02x%02x" % (g, g, g))
            st["by"] += 11.0
            if st["by"] > sh:
                st["by"] = -40.0
            cv.coords(band, 0, st["by"], sw, st["by"] + cell + 6)
            win.after(55, tick)
        except tk.TclError:
            st["alive"] = False

    _fx_exit(win, cv, st)
    tick()


def effect_life():
    """Game of Life: black and white cells growing patterns that move and die on their own"""
    win, cv, sw, sh = _fx_win("Game of Life    " + FULLSCREEN_TIP)
    cols = max(24, min(44, sw // 44))
    cell = sw // cols
    rows = max(12, sh // cell)
    rects = []
    for r in range(rows):
        for c in range(cols):
            rects.append(cv.create_rectangle(c * cell, r * cell,
                                             c * cell + cell - 1, r * cell + cell - 1,
                                             outline="", fill="#000000"))
    cur = bytearray(cols * rows)
    for i in range(cols * rows):
        if random.random() < 0.22:
            cur[i] = 1
            cv.itemconfig(rects[i], fill="#00e676")
    lab = cv.create_text(sw // 2, 40, text="", fill="#1f5c3f", font=("Segoe UI", 13))
    _fx_tip(cv, sw, sh)

    st = {"alive": True, "gen": 0}

    def step():
        nxt = bytearray(cols * rows)
        for r in range(rows):
            r0 = (r - 1) % rows
            r1 = (r + 1) % rows
            base = r * cols
            b0 = r0 * cols
            b1 = r1 * cols
            for c in range(cols):
                c0 = (c - 1) % cols
                c1 = (c + 1) % cols
                n = (cur[b0 + c0] + cur[b0 + c] + cur[b0 + c1]
                     + cur[base + c0] + cur[base + c1]
                     + cur[b1 + c0] + cur[b1 + c] + cur[b1 + c1])
                alive = cur[base + c]
                if n == 3 or (alive and n == 2):
                    nxt[base + c] = 1
        return nxt

    def tick():
        if not st["alive"]:
            return
        try:
            nxt = step()
            for i in range(cols * rows):
                if nxt[i] != cur[i]:
                    cv.itemconfig(rects[i],
                                  fill="#00e676" if nxt[i] else "#000000")
            cur[:] = nxt
            st["gen"] += 1
            cv.itemconfig(lab, text="generation %d" % st["gen"])
            win.after(130, tick)
        except tk.TclError:
            st["alive"] = False

    _fx_exit(win, cv, st)
    tick()


def effect_3d_earth():
    win = tk.Toplevel()
    win.title("3D ASCII Globe    ESC / Enter to exit")
    win.configure(bg="#000000")
    cv = tk.Canvas(win, bg="#000000", highlightthickness=0, bd=0)
    cv.pack(fill="both", expand=True)

    SW = win.winfo_screenwidth()
    SH = win.winfo_screenheight()
    WW = min(900, SW - 60)
    WH = min(660, SH - 110)
    win.geometry("%dx%d+%d+%d" % (WW, WH,
                                  max(0, (SW - WW) // 2), max(0, (SH - WH) // 2)))
    win.resizable(True, True)
    win.minsize(360, 260)

    items = []
    for r in range(40):
        items.append(cv.create_text(9, 9, text="", anchor="nw", fill="#d8d8d8"))

    state = {"alive": True, "frame": None, "err": None, "got": False,
             "laid": False, "job": None, "sig": None, "seq": 0, "drawn": -1}

    def reader():
        try:
            req = urllib.request.Request(EARTH_URL, headers={"User-Agent": "Mozilla/5.0"})
            resp = urllib.request.urlopen(req, timeout=10)
            buf = ""
            while state["alive"]:
                chunk = resp.read(2048)
                if not chunk:
                    break
                buf += chunk.decode("utf-8", "ignore")
                if "\x1b[2J" in buf:
                    parts = buf.split("\x1b[2J")
                    buf = parts[-1]
                    for part in parts[:-1]:
                        txt = ANSI_RE.sub("", part).strip("\n")
                        if txt.strip():
                            state["frame"] = txt
                            state["got"] = True
                            state["seq"] += 1
            if not state["got"]:
                state["err"] = "the server returned no frame"
        except Exception as e:
            state["err"] = str(e)

    def shape_of(lines):
        """Quantize the frame shape so tiny per-frame differences never trigger a relayout"""
        if not lines:
            return (0, 0)
        return (len(lines), max(len(l.rstrip()) for l in lines) // 4)

    def layout(lines):
        """Pick the font size from the window: bigger window means bigger glyphs and a fully visible frame"""
        if not lines or state["frame"] is None:
            return
        try:
            avail_w = max(200, cv.winfo_width() - 24)
            avail_h = max(160, cv.winfo_height() - 24)
        except tk.TclError:
            state["alive"] = False
            return
        chosen = None
        for sz in range(40, 5, -1):
            f = tkfont.Font(family="Consolas", size=sz)
            w = max(f.measure(l.rstrip()) for l in lines)
            lh = max(10, f.metrics("linespace"))
            need_w = w + 8
            need_h = len(lines) * lh + 8
            chosen = (sz, f, lh, need_w, need_h)
            if need_w <= avail_w and need_h <= avail_h:
                break
        sz, f, lh, need_w, need_h = chosen
        x0 = max(6, (avail_w - need_w) // 2 + 12)
        y0 = max(6, (avail_h - need_h) // 2 + 12)
        for r in range(len(items)):
            cv.itemconfig(items[r], font=f)
            cv.coords(items[r], x0, y0 + r * lh)
        state["laid"] = True
        state["sig"] = shape_of(lines)

    def on_resize(event=None):
        if not state["alive"] or not state["frame"]:
            return
        if state["job"]:
            try:
                win.after_cancel(state["job"])
            except Exception:
                pass
        try:
            state["job"] = win.after(160, lambda: layout(state["frame"].split("\n")))
        except tk.TclError:
            state["alive"] = False

    def tick():
        if not state["alive"]:
            return
        try:
            if not win.winfo_exists():
                state["alive"] = False
                return
            if state["frame"]:
                lines = state["frame"].split("\n")
                while lines and not lines[-1].strip():
                    lines.pop()
                # Frame size changed (for example the first real frame just arrived): recompute the font size
                if not state["laid"] or shape_of(lines) != state["sig"]:
                    layout(lines)
                if state["drawn"] != state["seq"]:
                    for r in range(len(items)):
                        cv.itemconfig(items[r], text=lines[r] if r < len(lines) else "",
                                      fill="#d8d8d8")
                    state["drawn"] = state["seq"]
            elif state["err"]:
                cv.coords(items[0], 20, 20)
                cv.coords(items[1], 20, 60)
                cv.itemconfig(items[0], text="Connection failed: " + state["err"][:70], fill="#ff8888")
                cv.itemconfig(items[1], text="needs network access to ascii.live", fill="#888888")
            else:
                cv.coords(items[0], 20, 20)
                cv.itemconfig(items[0], text="connecting to ascii.live ...", fill="#888888")
        except tk.TclError:
            state["alive"] = False
            return
        try:
            win.after(90, tick)
        except tk.TclError:
            state["alive"] = False

    def close_earth(event=None):
        state["alive"] = False
        try:
            win.destroy()
        except Exception:
            pass

    def on_destroy(event=None):
        try:
            if event is None or event.widget is win:
                state["alive"] = False
        except Exception:
            state["alive"] = False

    win.bind("<Escape>", close_earth)
    win.bind("<Return>", close_earth)
    win.bind("<KP_Enter>", close_earth)
    cv.bind("<Escape>", close_earth)
    cv.bind("<Return>", close_earth)
    cv.bind("<Configure>", on_resize)
    win.bind("<Destroy>", on_destroy)
    win.protocol("WM_DELETE_WINDOW", close_earth)

    th = threading.Thread(target=reader)
    th.daemon = True
    th.start()
    tick()
    set_status("Connecting to ascii.live, the first frame takes 2-5 seconds")
    flash_tip(root_window(), "Connecting to ascii.live ...\n\nNeeds a network, the first frame takes 2-5 seconds.\n"
                             "The window resizes freely, double-click the title bar to maximize;\n"
                             "press ESC or Enter to close when you are done.", 7000)


def effect_disk_scan():
    messagebox.showinfo("Notice", "A CMD window will list every file on drive C, which can be very slow!\n\n"
                                "The CMD window is a normal window: drag it bigger, maximize it, "
                                "close it or press Ctrl+C to stop.")
    try:
        subprocess.Popen([sys_exe("cmd.exe"), "/k",
                          "title Disk Scanner && color 0A && dir C:\\ /s /b"],
                         cwd=os.environ.get("SystemRoot", "C:\\Windows"),
                         creationflags=0x00000010)
    except Exception as e:
        messagebox.showerror("Launch failed", "Cannot start the disk window:\n%s" % e)


def prank_user_split():
    if not ask_warn("Extreme risk", "About to create 3 local user accounts!\nNever do this on a shared computer!\n\nContinue?", key="user"):
        return
    exe = net_exe()
    if not os.path.exists(exe):
        messagebox.showerror("Failed", "System component net.exe not found:\n%s\n\nYour system may be trimmed." % exe)
        return
    parent = root_window()

    def work():
        success = 0
        failed = []
        for i in range(1, 4):
            uname = "SplitUser%d" % i
            chk = call(exe, ["user", uname], timeout=8)
            if chk is None:
                failed.append("%s: query timed out (no answer in 8s)" % uname)
                continue
            if chk.returncode == 0:
                failed.append("%s: already exists, skipped" % uname)
                continue
            ret = call(exe, ["user", uname, "123456", "/add"], timeout=12)
            if ret is None:
                failed.append("%s: creation timed out (no answer in 12s)" % uname)
            elif ret.returncode == 0:
                success += 1
            else:
                failed.append("%s: creation failed (exit code %s)" % (uname, ret.returncode))
        return success, failed

    def done(res, err):
        if err:
            messagebox.showerror("Failed", "Error while creating users:\n%s" % err)
            return
        success, failed = res
        tip = "Created %d users." % success
        if failed:
            tip += "\n\nNot created:\n" + "\n".join(failed)
        set_status("Users split: %d created" % success)
        if success:
            messagebox.showinfo("Done", tip)
        else:
            messagebox.showwarning("Done", tip)

    set_status("Creating split users, the UI will not freeze...")
    run_in_thread(parent, work, done)



# ==================== V4.4: pranks (all use long warnings, never muted) ====================
def prank_guard(name, lines):
    """Long warning shown before a prank. Deliberately has no "do not show again":
    every click requires reading it again, and these entries never enter the mute list."""
    body = "\n".join(lines)
    return messagebox.askokcancel(
        "Read this to the end first: " + name,
        body,
        icon="warning",
        default="cancel",
        parent=root_window())


def prank_win_update():
    """Fake Windows Update: the percentage swings around 35 and never finishes"""
    if not prank_guard("Fake Windows Update", [
        "A fullscreen \"Configuring Windows updates\" screen will appear.",
        "",
        "It is fake: no update is installed, no file is touched",
        "and nothing restarts. The percentage stays stuck near 35%, ",
        "on purpose. Your computer is fine.",
        "",
        "The fullscreen window covers everything, so save your work first.",
        "To leave: press ESC or Enter at any time.",
    ]):
        return
    win, cv, sw, sh = _fx_win("Configuring Windows updates", bg="#0b3d91")
    cv.create_text(56, 64, text="Configuring Windows updates", anchor="nw",
                   fill="#ffffff", font=("Segoe UI", 26, "bold"))
    cv.create_text(58, 108, text="Stage 3 of 3: installing updates", anchor="nw",
                   fill="#cfe0ff", font=("Segoe UI", 14))

    cy = sh // 2
    arc = cv.create_arc(sw // 2 - 34, cy - 96, sw // 2 + 34, cy - 28,
                        start=0, extent=110, style="arc",
                        outline="#ffffff", width=5)
    pct = cv.create_text(sw // 2, cy + 18, text="0%", fill="#ffffff",
                         font=("Segoe UI", 46, "bold"))
    sub = cv.create_text(sw // 2, cy + 66, text="Installing update 1 of 24",
                         fill="#cfe0ff", font=("Segoe UI", 13))
    cv.create_text(sw // 2, sh - 92, text="Please do not turn off your computer.", fill="#ffffff",
                   font=("Segoe UI", 15))
    _fx_tip(cv, sw, sh, color="#7f9fd6", text="Simulated screen · press ESC or Enter to exit")

    st = {"alive": True, "p": 0.0, "ang": 0.0, "f": 0}

    def tick():
        if not st["alive"]:
            return
        try:
            st["f"] += 1
            st["ang"] = (st["ang"] - 14) % 360
            cv.itemconfig(arc, start=st["ang"])
            if st["p"] < 35.0:
                st["p"] = min(35.0, st["p"] + random.uniform(0.3, 1.1))
            else:
                # Once stuck it swings between 34 and 36 and never reaches 100
                st["p"] += random.uniform(-0.6, 0.6)
                if st["p"] > 36.0:
                    st["p"] = 36.0
                elif st["p"] < 34.0:
                    st["p"] = 34.0
                if st["f"] % 60 == 0:
                    st["p"] = 33.0
            cv.itemconfig(pct, text="%d%%" % int(st["p"]))
            done_n = max(1, int(st["p"] / 35.0 * 24))
            if done_n > 24:
                done_n = 24
            cv.itemconfig(sub, text="Installing update %d of 24" % done_n)
            win.after(160, tick)
        except tk.TclError:
            st["alive"] = False

    _fx_exit(win, cv, st)
    tick()


def prank_chkdsk():
    """Fake disk check: a black screen scanning drive C, then an error and a fake restart"""
    if not prank_guard("Fake Disk Check", [
        "A full black chkdsk screen follows",
        "scrolling file records line by line and ending with \"errors found, restarting in 5 seconds\".",
        "",
        "It is entirely fake: no disk is scanned, nothing is repaired",
        "and the countdown never really restarts anything: the window just closes.",
        "",
        "The fullscreen window covers everything. ESC or Enter leaves at any time.",
    ]):
        return
    win = tk.Toplevel()
    win.title("Checking disk")
    try:
        win.overrideredirect(True)
        win.attributes("-topmost", True)
    except Exception:
        pass
    sw = win.winfo_screenwidth()
    sh = win.winfo_screenheight()
    win.geometry("%dx%d+0+0" % (sw, sh))
    win.configure(bg="#000000")
    txt = tk.Text(win, bg="#000000", fg="#d6d6d6", font=("Consolas", 12),
                  relief="flat", bd=0, insertwidth=0, padx=40, pady=24)
    txt.pack(fill="both", expand=True)
    tip = tk.Label(win, text="Simulated screen · press ESC or Enter to exit",
                   bg="#000000", fg="#4a4a4a", font=("Segoe UI", 11))
    tip.pack(pady=(0, 18))

    st = {"alive": True, "stop": False}

    def put(s):
        txt.insert("end", s + "\n")
        txt.see("end")

    def phase1(i=0):
        if not st["alive"]:
            return
        if i == 0:
            put("Checking file system...")
            put("")
            put("The type of the file system is NTFS.")
            put("Volume label is Windows 7.")
            put("")
            put("Stage 1: Examining basic file system structure...")
        if i >= 100:
            win.after(300, phase2)
            return
        put("  %d file records processed." % (1374521 + i * 2381))
        win.after(70, lambda: phase1(i + 4))

    def phase2():
        if not st["alive"]:
            return
        put("")
        put("Stage 2: Examining file name linkage...")
        for k in range(6):
            put("  %d index entries processed." % (84312 + k * 9127))
            win.update_idletasks()
            time.sleep(0.05)
        put("")
        put("Stage 3: Examining security descriptors...")
        put("  12847 files processed.")
        put("")
        put("Stage 4: Looking for bad file names in 12847 files...")
        win.after(200, phase3)

    def phase3():
        if not st["alive"]:
            return
        for k in range(8):
            put("  %d%% completed" % (k * 12 + 4))
            win.update_idletasks()
            time.sleep(0.06)
        put("")
        put("Stage 5: Looking for bad sectors...")
        for k in range(5):
            put("  %d sectors checked." % (2097152 + k * 524288))
            win.update_idletasks()
            time.sleep(0.05)
        put("")
        win.after(300, result)

    def result():
        if not st["alive"]:
            return
        put("Windows has checked the file system and found some problems.")
        put("")
        put("  Error type: index entry errors (3)")
        put("  Error type: security descriptor inconsistencies (1)")
        put("")
        put("Repairing...")
        for k in range(4):
            put("  Repair progress %d%%" % (k * 25 + 25))
            win.update_idletasks()
            time.sleep(0.08)
        put("")
        put("Windows will restart the computer in 5 seconds.")
        put("")
        countdown(5)

    def countdown(n):
        if not st["alive"] or st["stop"]:
            return
        if n <= 0:
            put("(simulation over: no restart, nothing happened)")
            win.after(900, close)
            return
        put("  %d ..." % n)
        win.after(1000, lambda: countdown(n - 1))

    def close(event=None):
        st["alive"] = False
        try:
            win.destroy()
        except Exception:
            pass

    for w in (win, txt, tip):
        w.bind("<Escape>", close)
        w.bind("<Return>", close)
        w.bind("<KP_Enter>", close)
    win.protocol("WM_DELETE_WINDOW", close)
    try:
        win.focus_force()
    except Exception:
        pass
    win.after(200, phase1)


def prank_antivirus():
    """Fake antivirus: a fullscreen deep scan scrolling paths, ending with 312 threats"""
    if not prank_guard("Fake Antivirus Scan", [
        "A fullscreen \"deep scan\" appears, scrolling file paths very fast",
        "and when the bar fills it reports \"312 threats found\" in red.",
        "",
        "All of it is made up: no file on your disk is read",
        "nothing is quarantined or deleted, and 312 is a hard-coded number.",
        "",
        "The fullscreen window covers everything. ESC or Enter leaves at any time.",
    ]):
        return
    win = tk.Toplevel()
    win.title("Deep Scan")
    try:
        win.overrideredirect(True)
        win.attributes("-topmost", True)
    except Exception:
        pass
    sw = win.winfo_screenwidth()
    sh = win.winfo_screenheight()
    win.geometry("%dx%d+0+0" % (sw, sh))
    win.configure(bg="#0d1117")

    cv = tk.Canvas(win, height=210, bg="#0d1117", highlightthickness=0, bd=0)
    cv.pack(fill="x")
    cv.create_text(56, 46, text="Deep Scan", anchor="nw", fill="#e6edf3",
                   font=("Segoe UI", 24, "bold"))
    cv.create_text(56, 88, text="Scanning memory, startup items and system drive", anchor="nw",
                   fill="#7d8590", font=("Segoe UI", 12))
    bw = sw - 112
    cv.create_rectangle(56, 126, 56 + bw, 142, outline="", fill="#21262d")
    bar = cv.create_rectangle(56, 126, 56, 142, outline="", fill="#2f81f7")
    files = cv.create_text(56, 162, text="0 files scanned", anchor="nw",
                           fill="#7d8590", font=("Segoe UI", 11))
    threat = cv.create_text(sw - 56, 162, text="0 threats found", anchor="ne",
                            fill="#7d8590", font=("Segoe UI", 11))

    scan = tk.Text(win, bg="#0d1117", fg="#58a6ff", font=("Consolas", 11),
                   relief="flat", bd=0, insertwidth=0, padx=56, pady=4)
    scan.pack(fill="both", expand=True)
    done = tk.Label(win, text="", bg="#0d1117", fg="#ff4444",
                    font=("Segoe UI", 20, "bold"))
    done.pack(pady=(6, 2))
    tip = tk.Label(win, text="Simulated screen · press ESC or Enter to exit",
                   bg="#0d1117", fg="#4a4a4a", font=("Segoe UI", 11))
    tip.pack(pady=(0, 16))

    dirs = ["System32\\drivers\\", "System32\\config\\", "Program Files\\Common Files\\",
            "Users\\Public\\AppData\\Local\\Temp\\", "Windows\\Prefetch\\",
            "ProgramData\\Microsoft\\Windows\\", "System32\\catroot\\"]
    names = ["ndis.sys", "tcpip.sys", "kernel32.dll", "shell32.dll", "wininet.dll",
             "setup.exe", "update.dat", "cache.db", "index.tmp", "plugin.dll",
             "runtime.bin", "profile.cfg"]
    st = {"alive": True, "p": 0.0, "cnt": 0}

    def tick():
        if not st["alive"]:
            return
        try:
            st["p"] = min(1.0, st["p"] + random.uniform(0.006, 0.02))
            for _ in range(3):
                ext = random.choice(["C", "D"])
                line = "%s:\\Windows\\%s%s" % (
                    ext, random.choice(dirs), random.choice(names))
                scan.insert("end", line + "\n")
                st["cnt"] += random.randint(7, 41)
            scan.see("end")
            # An endless Text widget eats memory, so keep only the last 400 lines
            if int(scan.index("end-1c").split(".")[0]) > 400:
                scan.delete("1.0", "120.0")
            cv.coords(bar, 56, 126, 56 + bw * st["p"], 142)
            cv.itemconfig(files, text="%s files scanned" % format(st["cnt"], ","))
            if st["p"] >= 1.0:
                finish()
                return
            win.after(110, tick)
        except tk.TclError:
            st["alive"] = False

    def finish():
        if not st["alive"]:
            return
        try:
            scan.delete("1.0", "end")
            cv.itemconfig(threat, text="312 threats found", fill="#ff4444")
            cv.itemconfig(bar, fill="#f85149")
            done.config(text="Scan complete: 312 threats found, quarantined automatically (simulated)")
            for line in ["Threat: Trojan.Win32.Fake.gen    Location: C:\\Windows\\System32\\cache.db",
                         "Threat: Backdoor.Agent.Fake        Location: C:\\Users\\Public\\AppData\\Local\\Temp\\plugin.dll",
                         "Threat: Worm.AutoRun.Fake          Location: D:\\setup.exe"]:
                scan.insert("end", line + "\n")
        except tk.TclError:
            st["alive"] = False

    def close(event=None):
        st["alive"] = False
        try:
            win.destroy()
        except Exception:
            pass

    for w in (win, cv, scan, done, tip):
        w.bind("<Escape>", close)
        w.bind("<Return>", close)
        w.bind("<KP_Enter>", close)
    win.protocol("WM_DELETE_WINDOW", close)
    try:
        win.focus_force()
    except Exception:
        pass
    tick()


def prank_lock_screen():
    """Fake lock screen: claims the PC is locked and asks for the author's name as password"""
    if not prank_guard("Fake Lock Screen", [
        "The whole screen turns into \"This computer has been locked\" and asks for a password.",
        "",
        "It is only a window on top: the system is not locked, no setting is changed",
        "and ESC gets you out without any password.",
        "",
        "To play along, the password is the author's name (three letters and one digit).",
        "A wrong password only shakes the window, nothing else happens.",
    ]):
        return
    win, cv, sw, sh = _fx_win("This computer has been locked", bg="#121417")
    cx = sw // 2

    # A padlock: an arc for the shackle and a rounded rectangle for the body (a plain square is fine)
    cv.create_arc(cx - 30, 168, cx + 30, 236, start=0, extent=180,
                  style="arc", outline="#8b949e", width=7)
    cv.create_rectangle(cx - 44, 216, cx + 44, 282, outline="", fill="#8b949e")
    cv.create_oval(cx - 7, 240, cx + 7, 254, outline="", fill="#121417")
    cv.create_rectangle(cx - 3, 250, cx + 3, 264, outline="", fill="#121417")

    cv.create_text(cx, 330, text="This computer has been locked", fill="#ffffff",
                   font=("Segoe UI", 32, "bold"))
    cv.create_text(cx, 378, text="Rules violation detected. This device is paused. Ask an administrator to unlock it",
                   fill="#8b949e", font=("Segoe UI", 13))
    cv.create_text(cx, sh - 78, text="Type the password and press Enter to unlock · press ESC to leave",
                   fill="#4a4a4a", font=("Segoe UI", 11))

    box = tk.Frame(win, bg="#121417")
    box.place(relx=0.5, rely=0.62, anchor="center")
    ent = tk.Entry(box, font=("Consolas", 18), width=20, justify="center",
                   bg="#0d1117", fg="#ffffff", insertbackground="#ffffff",
                   relief="flat", bd=0, highlightthickness=1,
                   highlightbackground="#30363d", highlightcolor="#2f81f7")
    ent.pack(ipady=8, padx=2)
    hint = tk.Label(box, text="Hint: the password is the author's name", bg="#121417", fg="#6e7681",
                    font=("Segoe UI", 12))
    hint.pack(pady=(12, 0))

    st = {"alive": True, "shake": 0}

    def finish():
        st["alive"] = False
        try:
            win.destroy()
        except Exception:
            pass

    def try_unlock(event=None):
        if not st["alive"]:
            return
        if ent.get().strip().lower() == "cgj9":
            hint.config(text="Unlocked", fg="#3fb950")
            ent.config(state="disabled")
            win.after(750, finish)
            return "break"
        ent.delete(0, "end")
        hint.config(text="Wrong password. Hint: the author's name", fg="#f85149")
        shake(0)
        return "break"

    def shake(n):
        # Shake three times: 7 pixels each way, then back in place
        if not st["alive"]:
            return
        if n >= 6:
            try:
                win.geometry("%dx%d+0+0" % (sw, sh))
            except tk.TclError:
                pass
            return
        off = 7 if n % 2 == 0 else -7
        try:
            win.geometry("%dx%d+%d+0" % (sw, sh, off))
        except tk.TclError:
            return
        win.after(45, lambda: shake(n + 1))

    def on_close(event=None):
        st["alive"] = False
        try:
            win.destroy()
        except Exception:
            pass

    ent.bind("<Return>", try_unlock)
    ent.bind("<KP_Enter>", try_unlock)
    for w in (win, cv):
        w.bind("<Escape>", on_close)
    win.bind("<Return>", lambda e: try_unlock())
    win.protocol("WM_DELETE_WINDOW", on_close)
    try:
        win.focus_force()
        ent.focus_force()
    except Exception:
        pass


def prank_screen_crack():
    """Screen crack: a fake desktop first, then cracks bursting from the middle"""
    if not prank_guard("Screen Crack", [
        "A fake \"desktop\" covers the screen, then cracks burst out from the middle.",
        "",
        "They are just lines drawn on top: the GPU, the screen and the system are all fine",
        "close the window and it is gone, no reboot needed.",
        "",
        "If this is not your own computer, skip this one: it tends to get you yelled at.",
        "Press ESC or Enter to leave at any time.",
    ]):
        return
    import math
    win, cv, sw, sh = _fx_win("Screen Crack", bg="#16324f")
    cx, cy = sw / 2.0, sh / 2.0
    maxr = ((sw / 2.0) ** 2 + (sh / 2.0) ** 2) ** 0.5

    # Fake desktop: wallpaper, icons and taskbar, all drawn
    for i, name in enumerate(["My Computer", "Recycle Bin", "Study Materials", "67 Toolbox", "Games"]):
        x = 40
        y = 40 + i * 96
        cv.create_rectangle(x, y, x + 52, y + 52, outline="", fill="#dfe8f5")
        cv.create_text(x + 26, y + 26, text=name[0], fill="#16324f",
                       font=("Segoe UI", 20, "bold"))
        cv.create_text(x + 26, y + 68, text=name, fill="#e8eef7",
                       font=("Segoe UI", 10))
    cv.create_rectangle(0, sh - 40, sw, sh, outline="", fill="#1f1f1f")
    cv.create_rectangle(6, sh - 35, 96, sh - 5, outline="", fill="#2d6cdf")
    cv.create_text(51, sh - 20, text="Start", fill="#ffffff", font=("Segoe UI", 10))
    cv.create_text(sw - 96, sh - 20, text="14:26", fill="#cfcfcf", font=("Segoe UI", 10))
    _fx_tip(cv, sw, sh, color="#7f9ec4", text="Simulated screen · press ESC or Enter to exit")

    st = {"alive": True, "i": 0}
    N = 26

    def one_crack(i):
        if not st["alive"]:
            return
        ang = (i * 2.0 * math.pi / N) + random.uniform(-0.12, 0.12)
        x, y = cx, cy
        pts = [x, y]
        for _ in range(random.randint(5, 9)):
            ang += random.uniform(-0.38, 0.38)
            step = random.uniform(0.10, 0.22) * maxr
            x += step * math.cos(ang)
            y += step * math.sin(ang)
            pts.append(x)
            pts.append(y)
            # Branch halfway through, which makes the crack look real
            if random.random() < 0.22:
                ba = ang + random.uniform(-1.1, 1.1)
                bl = random.uniform(0.05, 0.16) * maxr
                cv.create_line(x, y,
                               x + bl * math.cos(ba),
                               y + bl * math.sin(ba),
                               fill="#e8f1ff", width=1)
        cv.create_line(*pts, fill="#ffffff", width=2, smooth=False)

    def tick():
        if not st["alive"]:
            return
        try:
            if st["i"] < N:
                one_crack(st["i"])
                st["i"] += 1
                win.after(35, tick)
            else:
                # Add a few glass shards once the crack finishes
                for _ in range(14):
                    px = cx + random.uniform(-0.9, 0.9) * sw * 0.45
                    py = cy + random.uniform(-0.9, 0.9) * sh * 0.45
                    s = random.uniform(14, 46)
                    cv.create_polygon(px, py, px + s, py + s * 0.4,
                                      px + s * 0.3, py + s,
                                      outline="#ffffff", fill="", width=1)
                st["i"] = -1
        except tk.TclError:
            st["alive"] = False

    _fx_exit(win, cv, st)
    tick()


def prank_recycle():
    """Fake recycle bin: a native confirm box first, then a small "deleting" progress window"""
    if not prank_guard("Fake Recycle Bin Wipe", [
        "Next comes a real Windows confirm box, asking whether to permanently delete over ten thousand items.",
        "Click Yes and a small window appears, copying how Windows looks while deleting files.",
        "",
        "Not one file is touched: it never reads the recycle bin and deletes nothing",
        "and every file name scrolling by is randomly assembled.",
        "",
        "When it finishes it says the bin is empty, then closes itself.",
        "Press ESC or Enter in the progress window to leave at any time.",
    ]):
        return
    root = root_window()
    kw = {"parent": root} if root is not None else {}
    try:
        go = messagebox.askyesno(
            "Delete File",
            "Are you sure you want to permanently delete these 12847 items?\n\n"
            "Once deleted from the Recycle Bin, these items cannot be restored.",
            icon="warning", **kw)
    except Exception:
        go = True
    if not go:
        try:
            messagebox.showinfo("Recycle Bin", "Cancelled - nothing in the bin was touched.", **kw)
        except Exception:
            pass
        return
    _recycle_progress(root)


def _recycle_progress(root):
    """Imitation of the system "deleting" box: 460x176, 9pt SimSun, native progress bar"""
    win = tk.Toplevel(root) if root is not None else tk.Toplevel()
    win.title("Deleting")
    win.configure(bg="#f0f0f0")
    win.resizable(False, False)
    try:
        win.attributes("-topmost", True)
    except Exception:
        pass
    ww, hh = 460, 176
    sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
    win.geometry("%dx%d+%d+%d" % (ww, hh, (sw - ww) // 2, (sh - hh) // 2))

    tk.Label(win, text="Deleting 12847 items...", font=("SimSun", 9),
             bg="#f0f0f0", fg="#000000").place(x=16, y=12)
    cur = tk.Label(win, text="", font=("SimSun", 9), bg="#f0f0f0", fg="#000000",
                   anchor="w", width=48)
    cur.place(x=16, y=34)
    bar = ttk.Progressbar(win, orient="horizontal", mode="determinate",
                          maximum=100, length=428)
    bar.place(x=16, y=62)
    lab = tk.Label(win, text="Deleted 0 of 12847 items", font=("SimSun", 9),
                   bg="#f0f0f0", fg="#000000")
    lab.place(x=16, y=90)

    st = {"alive": True, "p": 0.0}
    docs = ["Final-Review-Outline.docx", "Math-Mistake-Book.xlsx", "Essay-Material.txt", "English-Wordlist.pdf",
            "Physics-Lab-Report.doc", "History-Notes.md", "Summer-Plan.pptx", "Photo_001.jpg"]

    def close(event=None):
        st["alive"] = False
        try:
            win.destroy()
        except Exception:
            pass

    tk.Button(win, text="Cancel", font=("SimSun", 9), width=8,
              command=close).place(x=ww - 90, y=hh - 42)
    tk.Label(win, text="Simulated screen - press ESC or Enter to exit", font=("SimSun", 8),
             bg="#f0f0f0", fg="#a0a0a0").place(x=16, y=hh - 34)

    def tick():
        if not st["alive"]:
            return
        try:
            st["p"] = min(1.0, st["p"] + random.uniform(0.008, 0.022))
            cur.config(text="C:\\$Recycle.Bin\\S-1-5-21\\" + random.choice(docs))
            bar["value"] = st["p"] * 100.0
            n = int(st["p"] * 12847)
            lab.config(text="Deleted %d of 12847 items" % n)
            if st["p"] >= 1.0:
                st["alive"] = False
                win.after(500, finish)
                return
            win.after(80, tick)
        except tk.TclError:
            st["alive"] = False

    def finish():
        try:
            win.destroy()
        except Exception:
            pass
        kw = {"parent": root} if root is not None else {}
        try:
            messagebox.showinfo("Recycle Bin", "The Recycle Bin is now empty.", **kw)
        except Exception:
            pass

    for w in (win, bar, cur, lab):
        w.bind("<Escape>", close)
        w.bind("<Return>", close)
        w.bind("<KP_Enter>", close)
    win.protocol("WM_DELETE_WINDOW", close)
    try:
        win.focus_force()
    except Exception:
        pass
    tick()


def prank_lowmem():
    """Fake out of memory: real Windows MessageBoxes, one after another"""
    if not prank_guard("Fake Out of Memory", [
        "Next you get 8 real Windows out-of-memory dialogs, one after another.",
        "",
        "The boxes are genuine system dialogs (native MessageBox), the words are made up:",
        "the toolbox allocates no memory, changes no setting and touches no program.",
        "",
        "Click OK and the next one follows; after 8 the show is over.",
        "ESC or Enter closes the current box as well.",
    ]):
        return
    root = root_window()
    kw = {"parent": root} if root is not None else {}
    total = 8
    texts = [
        ("Out of Memory", "Cannot open this program.\n\nThere is not enough memory to run it. Close some windows and try again."),
        ("Out of Memory", "Not enough system resources to complete the requested service."),
        ("Windows - Low Virtual Memory", "Your system is low on virtual memory.\n\nWindows is increasing the size of your virtual memory paging file."),
        ("Out of Memory", "More memory is needed to complete this operation.\n\nClose some programs, then try again."),
    ]
    st = {"i": 0, "go": True}

    def next_one():
        if not st["go"] or st["i"] >= total:
            return
        title, text = texts[st["i"] % len(texts)]
        st["i"] += 1
        try:
            messagebox.showerror(title, text, **kw)
        except Exception:
            st["go"] = False
            return
        if st["go"] and st["i"] < total and root is not None:
            root.after(120, next_one)

    next_one()


def prank_disk_split():
    if not ask_warn("Confirm", "Create a pile of fake drive shortcuts on the desktop?\n(Clean them up later in Settings > Clean Fake Drives)",
                    key="disk", danger=False, yes="Create"):
        return
    desktop = os.path.join(os.environ.get('USERPROFILE', ''), 'Desktop')
    if not os.path.isdir(desktop):
        messagebox.showerror("Failed", "Desktop folder not found:\n%s" % desktop)
        return
    parent = root_window()

    def work():
        target_txt = os.path.join(EXE_DIR, "_67tool_target.txt")
        with open(target_txt, "w", encoding="utf-8") as f:
            f.write("A fake drive made for a prank.")

        vbs_path = os.path.join(EXE_DIR, "_67tool_c.vbs")
        # Double every quote inside VBS strings, or one quote in a path kills the script
        tgt = target_txt.replace('"', '""')
        lines = ['Set oWS = WScript.CreateObject("WScript.Shell")']
        for i in range(1, 31):
            lnk = os.path.join(desktop, "Local Disk (Z%d).lnk" % i).replace('"', '""')
            lines.append('Set oL = oWS.CreateShortcut("%s")' % lnk)
            lines.append('oL.TargetPath = "%s"' % tgt)
            lines.append("oL.Save")
        script = "\r\n".join(lines) + "\r\n"
        try:
            with open(vbs_path, "w", encoding="gbk") as f:
                f.write(script)
        except UnicodeEncodeError:
            raise RuntimeError("The program folder path contains characters VBS cannot write (rare glyphs or emoji).\n"
                               "Move the whole 67 Toolbox folder to a plain path such as D:\\67 and try again.")
        ret = subprocess.run([sys_exe("cscript.exe"), "//nologo", vbs_path],
                             timeout=20, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return ret

    def done(res, err):
        if isinstance(err, PermissionError):
            messagebox.showerror("Failed", "Write failed: the program folder is not writable.\n"
                                       "Move the whole 67 Toolbox folder to the desktop or drive D and try again.")
            return
        if err:
            messagebox.showerror("Failed", "Error while creating fake drives:\n%s" % err)
            return
        if res.returncode == 0:
            set_status("Created 30 fake drives")
            messagebox.showinfo("Done", "Created 30 fake drives.")
        else:
            detail = (res.stdout or res.stderr or b"").decode("gbk", "replace").strip()
            messagebox.showerror("Failed", "Creation failed (exit code %s), a security tool may have blocked it.\n\n%s"
                                 % (res.returncode, detail[:300]))

    set_status("Creating fake drives, the UI will not freeze...")
    run_in_thread(parent, work, done)


def self_restore_users():
    exe = net_exe()
    if not os.path.exists(exe):
        messagebox.showerror("Failed", "System component net.exe not found:\n%s" % exe)
        return
    parent = root_window()

    def work():
        success = 0
        timeout = 0
        for i in range(1, 4):
            ret = call(exe, ["user", "SplitUser%d" % i, "/delete"], timeout=8)
            if ret is None:
                timeout += 1
            elif ret.returncode == 0:
                success += 1
        return success, timeout

    def done(res, err):
        if err:
            messagebox.showerror("Failed", "Error while deleting users:\n%s" % err)
            return
        success, timeout = res
        msg = "Deleted %d split users." % success if success else \
              "No split users found to delete, they may never have been created."
        if timeout:
            msg += "\n\n%d queries timed out (the system is too slow), try again later." % timeout
        set_status("Restore split users: %d deleted" % success)
        messagebox.showinfo("Restore", msg)

    set_status("Deleting split users, the UI will not freeze...")
    run_in_thread(parent, work, done)


def self_clean_fake_drives():
    try:
        desktop = os.path.join(os.environ['USERPROFILE'], 'Desktop')
        if not os.path.isdir(desktop):
            messagebox.showerror("Failed", "Desktop folder not found:\n%s" % desktop)
            return
        count = 0
        for f in os.listdir(desktop):
            if (f.startswith("Local Disk (Z") or f.startswith("Local Disk(Z")) and f.endswith(".lnk"):
                try:
                    os.remove(os.path.join(desktop, f))
                    count += 1
                except Exception:
                    pass
        lost = 0
        for extra in ["_67tool_target.txt", "_67tool_c.vbs"]:
            p = os.path.join(EXE_DIR, extra)
            if os.path.exists(p):
                try:
                    os.remove(p)
                except Exception:
                    lost += 1
        msg = "Cleaned %d fake drives and temp files." % count
        if lost:
            msg += "\n(%d temp files could not be deleted, they may be in use)" % lost
        if count == 0 and lost == 0:
            msg = "No fake drives found on the desktop, they may already be cleaned."
        messagebox.showinfo("Restore", msg)
    except Exception as e:
        messagebox.showerror("Failed", "Error while cleaning:\n%s" % e)

def clean_memory():
    if not ask_warn("High risk", "Forcibly closing high-memory processes!\nUnsaved data will be lost!\n\nContinue?", key="mem"):
        return
    self_exe = os.path.basename(sys.executable).lower()

    # ================= Kill whitelist (Win7 only) =================
    # [1] Win7 kernel and logon session: killing them means BSOD, logoff or no desktop
    core_sys = {"system", "system idle process", "registry", "memory compression",
                "smss.exe", "csrss.exe", "wininit.exe", "winlogon.exe", "services.exe",
                "lsass.exe", "lsm.exe", "svchost.exe", "userinit.exe", "logonui.exe",
                "consent.exe", "dwm.exe", "conhost.exe", "fontdrvhost.exe",
                "wudfhost.exe", "spoolsv.exe", "audiodg.exe", "dllhost.exe",
                "sihost.exe", "rundll32.exe", "msdtc.exe", "wmiprvse.exe",
                "sppsvc.exe", "vssvc.exe", "wlanext.exe"}
    # [2] Win7 shell: killing it makes the taskbar and Start menu blink and restart
    shell_ui = {"explorer.exe", "tabtip.exe", "ctfmon.exe",
                "taskhost.exe", "taskhostw.exe", "taskmgr.exe"}
    # [3] Win7 index service: holds hundreds of MB, killing it rebuilds the index and hammers the disk
    index_svc = {"searchindexer.exe", "searchprotocolhost.exe", "searchfilterhost.exe"}
    # [4] Setup, update, Defender itself, Remote Desktop: killing them mid-way breaks the system or drops the link
    system_misc = {"trustedinstaller.exe", "tiworker.exe", "msiexec.exe",
                   "wuauclt.exe", "msmpeng.exe", "nissrv.exe",
                   "mstsc.exe", "rdpclip.exe", "tscon.exe"}
    # [5] Ourselves: main.exe when packaged, python.exe when run from source
    self_chain = {"python.exe", "pythonw.exe", "python3.exe", "python3.8.exe",
                  "py.exe", "pyw.exe", self_exe}
    # [6] Win10/11 fallbacks (absent on Win7, kept so a friend on a newer system is safe)
    win10_backup = {"searchhost.exe", "startmenuexperiencehost.exe",
                    "shellexperiencehost.exe", "textinputhost.exe",
                    "runtimebroker.exe", "applicationframehost.exe", "lockapp.exe",
                    "securityhealthservice.exe", "securityhealthsystray.exe",
                    "smartscreen.exe", "usoclient.exe", "musnotification.exe"}

    safe = (core_sys | shell_ui | index_svc | system_misc | self_chain | win10_backup)
    parent = root_window()

    def work():
        killed = 0
        failed = 0
        try:
            out = subprocess.run([sys_exe("tasklist.exe"), "/fo", "csv", "/nh"],
                                 timeout=15, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL).stdout
            text = out.decode("gbk", errors="replace")
        except subprocess.TimeoutExpired:
            raise RuntimeError("Reading the process list timed out (15s), the system may be stuck")

        for row in csv.reader(io.StringIO(text)):
            if len(row) < 5:
                continue
            name = row[0].lower()
            pid = row[1]
            mem_str = row[4].replace(',', '').replace(' K', '').strip()
            try:
                mem_kb = int(mem_str)
            except ValueError:
                continue
            if name in safe or mem_kb <= 102400:
                continue
            try:
                ret = subprocess.run([sys_exe("taskkill.exe"), "/f", "/pid", pid],
                                     timeout=6, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL)
                if ret.returncode == 0:
                    killed += 1
                else:
                    failed += 1
            except subprocess.TimeoutExpired:
                failed += 1
            except Exception:
                failed += 1
        return (killed, failed)

    def done(res, err):
        if err:
            messagebox.showerror("Error", "Memory cleanup failed:\n%s" % err)
            return
        killed, failed = res
        set_status("Memory cleanup done: %d processes ended" % killed)
        if killed or failed:
            messagebox.showinfo("Done", "Released %d processes, %d blocked." % (killed, failed))
        else:
            messagebox.showinfo("Done", "No process over 100MB to clean, memory is already tidy.")

    set_status("Scanning and cleaning high-memory processes, the UI will not freeze...")
    run_in_thread(parent, work, done)


def clean_temp(parent=None):
    if not ask_warn("Notice", "Clean the Temp folder and the Recycle Bin?\nWith many files this takes tens of seconds, the UI stays responsive.",
                    key="temp", danger=False, yes="Clean"):
        return
    if parent is None:
        parent = root_window()

    def work():
        count = 0
        temp = os.environ.get('TEMP')
        if temp and os.path.isdir(temp):
            try:
                entries = os.listdir(temp)
            except Exception:
                entries = []
            for i in entries:
                # Skip ourselves: PyInstaller one-file mode unpacks into %TEMP%\_MEIxxxx
                if i.upper().startswith("_MEI"):
                    continue
                p = os.path.join(temp, i)
                try:
                    if os.path.isdir(p) and not os.path.islink(p):
                        shutil.rmtree(p, ignore_errors=True)
                    else:
                        os.remove(p)
                except Exception:
                    pass
                # Count only what was really deleted, never inflate a locked file
                try:
                    if not os.path.exists(p):
                        count += 1
                except Exception:
                    pass
        # Recycle Bin: call shell32 directly, since PowerShell 2.0 on Win7 has no Clear-RecycleBin
        try:
            hr = ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 7)
            rb = "cleared" if hr == 0 else "skipped (code %s)" % hr
        except Exception as e:
            rb = "failed: %s" % e
        return (count, rb)

    def done(res, err):
        if err:
            messagebox.showerror("Cleanup failed", "Error while cleaning:\n%s" % err)
            return
        count, rb = res
        set_status("Cleanup done: Temp %d items, Recycle Bin %s" % (count, rb))
        if count == 0:
            messagebox.showinfo("Done", "The Temp folder is basically empty.\n\nRecycle Bin: " + rb)
        else:
            messagebox.showinfo("Done", "Cleanup finished.\n\nTemp items deleted: %d\nRecycle Bin: %s" % (count, rb))

    set_status("Cleaning Temp and the Recycle Bin, please wait...")
    run_in_thread(parent, work, done)


def prank_screen_flash(root):
    win = tk.Toplevel(root)
    win.attributes("-fullscreen", True, "-topmost", True)
    win.configure(bg="black")
    win.focus_force()
    state = {"stop": False}

    def stop_flash(_=None):
        if state["stop"]:
            return
        state["stop"] = True
        try:
            win.destroy()
        except Exception:
            pass

    label = tk.Label(win, text="Screen flashing\npress ESC or Enter to exit",
                     font=("Segoe UI", 20, "bold"), bg="black", fg="white")
    label.pack(pady=60)

    def loop():
        if state["stop"]:
            return
        try:
            if not win.winfo_exists():
                return
        except Exception:
            return
        c = random.choice(["#ff0000", "#00ff00", "#0000ff", "#ffffff", "#ffff00"])
        try:
            win.configure(bg=c)
            label.configure(bg=c)
        except Exception:
            return
        win.after(300, loop)

    win.bind("<Escape>", stop_flash)
    win.bind("<Return>", stop_flash)
    win.bind("<KP_Enter>", stop_flash)
    win.bind("<Destroy>", lambda e: state.update(stop=True))
    win.protocol("WM_DELETE_WINDOW", stop_flash)
    set_status("Screen flash running · press ESC or Enter to exit")
    loop()


STATUS = {"var": None}

# Nav red bar: the highlight under the current tab
NAV_BAR = "#e53935"
NAV_BAR_H = 4


def root_window():
    try:
        return tk._default_root
    except Exception:
        return None


def set_status(text):
    """Refresh the status bar at the bottom of the main window"""
    v = STATUS.get("var")
    if v is not None:
        try:
            v.set(text)
        except Exception:
            pass


def flash_tip(parent, text, ms=6000):
    """Toast in the bottom-right corner that fades out after a few seconds"""
    try:
        win = tk.Toplevel(parent)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg="#111111")
        tk.Label(win, text=text, font=("Segoe UI", 10), bg="#111111", fg="#00ff88",
                 justify="left", wraplength=430).pack(padx=16, pady=12)
        win.update_idletasks()
        sw = win.winfo_screenwidth()
        sh = win.winfo_screenheight()
        w = win.winfo_width()
        h = win.winfo_height()
        win.geometry("+%d+%d" % (max(0, sw - w - 30), max(0, sh - h - 70)))
        win.after(ms, win.destroy)
    except Exception:
        pass


# ===== Developer options / hidden mode (unlocked by repeat clicks) =====
# Only a hash is stored, the plain password never appears in the source
HIDDEN_PWD_SHA = "c5f2f671dcf6a61216966f0b0ac3f68501145c66c6302c4f9c137da78dd71cdb"
DEV_CLICKS = 5          # click the version this many times to unlock developer options
AUTHOR_CLICKS = 5       # click the author this many times to get the password box


def sha256_text(t):
    return hashlib.sha256(t.encode("utf-8")).hexdigest()


def pick_source_file():
    """Locate the current .py source: sys.argv[0] first, otherwise the newest .py in the program folder"""
    out = []
    try:
        me = os.path.abspath(sys.argv[0])
        if me.lower().endswith(".py") and os.path.isfile(me):
            out.append(me)
    except Exception:
        pass
    try:
        for n in os.listdir(EXE_DIR):
            if n.lower().endswith(".py"):
                p = os.path.join(EXE_DIR, n)
                if p not in out:
                    out.append(p)
    except Exception:
        pass
    try:
        out.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    except Exception:
        pass
    return out[0] if out else None


def restart_self(root):
    """Restart with the new code: wait 3 seconds so this process can exit before the single-instance lock"""
    try:
        exe = sys.executable
        args = subprocess.list2cmdline(sys.argv[1:])
        cmd = 'ping -n 3 127.0.0.1 >nul & start "" "%s" %s' % (exe, args)
        subprocess.Popen([sys_exe("cmd.exe"), "/c", cmd],
                         creationflags=0x00000008 | 0x00000200)
    except Exception as e:
        messagebox.showerror("Restart failed", "Could not start a new process:\n%s" % e)
        return
    try:
        root.destroy()
    except Exception:
        pass


# ===== Fake system delete: material for the prank flow =====
def collect_pictures(n=10):
    """Pick random images from Desktop, Pictures and Downloads; fill shortfalls with None to keep the rhythm"""
    home = os.path.expanduser("~")
    roots = [os.path.join(home, "Desktop"), os.path.join(home, "OneDrive", "Desktop"),
             os.path.join(home, "Pictures"), os.path.join(home, "OneDrive", "Pictures"),
             os.path.join(home, "Downloads")]
    found = []
    for r in roots:
        if not os.path.isdir(r):
            continue
        for dirpath, dirnames, filenames in os.walk(r):
            try:
                if dirpath[len(r):].count(os.sep) > 2:
                    dirnames[:] = []
                    continue
            except Exception:
                dirnames[:] = []
            for fn in filenames:
                if fn.lower().endswith((".png", ".gif")):
                    found.append(os.path.join(dirpath, fn))
    random.shuffle(found)
    found = found[:n]
    while len(found) < n:
        found.append(None)
    return found


def collect_audio(n=3):
    home = os.path.expanduser("~")
    roots = [os.path.join(home, "Music"), os.path.join(home, "Downloads"),
             os.path.join(home, "Desktop")]
    found = []
    for r in roots:
        if not os.path.isdir(r):
            continue
        for dirpath, dirnames, filenames in os.walk(r):
            try:
                if dirpath[len(r):].count(os.sep) > 2:
                    dirnames[:] = []
                    continue
            except Exception:
                dirnames[:] = []
            for fn in filenames:
                if fn.lower().endswith((".mp3", ".wav")):
                    found.append(os.path.join(dirpath, fn))
    random.shuffle(found)
    return found[:n]


def pop_picture(root, path):
    """Pop one image at a random screen position; the caller closes it after 5 seconds"""
    win = tk.Toplevel(root)
    try:
        win.overrideredirect(True)
        win.attributes("-topmost", True)
    except Exception:
        pass
    img = None
    if path:
        try:
            img = tk.PhotoImage(file=path, master=root)
            k = max(1, int(max(img.width() / 520.0, img.height() / 420.0, 1)))
            if k > 1:
                img = img.subsample(k)
        except Exception:
            img = None
    if img is not None:
        lab = tk.Label(win, image=img, bd=0, bg="#000000")
        lab.image = img
        lab.pack()
    else:
        bgc = random.choice(["#1b2430", "#2b1b1b", "#1b2b1b", "#20182b"])
        win.configure(bg=bgc, width=360, height=260)
        tk.Label(win, text="?", font=("Segoe UI", 60, "bold"),
                 bg=bgc, fg="#5a6b7a").place(relx=0.5, rely=0.5, anchor="center")
    win.update_idletasks()
    w = win.winfo_width()
    h = win.winfo_height()
    sw = win.winfo_screenwidth()
    sh = win.winfo_screenheight()
    x = random.randint(10, max(11, sw - w - 10))
    y = random.randint(10, max(11, sh - h - 60))
    win.geometry("+%d+%d" % (x, y))
    try:
        win.lift()
    except Exception:
        pass
    return win


def play_audio_series(root, paths, done):
    """Play mp3/wav through Windows MCI and close when done; skip straight ahead with no audio"""
    if not paths:
        root.after(300, done)
        return
    try:
        winmm = ctypes.windll.winmm
    except Exception:
        root.after(300, done)
        return
    st = {"i": 0, "alias": None, "t0": 0.0}

    def close_one():
        if st["alias"]:
            try:
                winmm.mciSendStringW("close %s" % st["alias"], None, 0, None)
            except Exception:
                pass
            st["alias"] = None

    def next_one():
        close_one()
        if st["i"] >= len(paths):
            done()
            return
        p = paths[st["i"]]
        st["i"] += 1
        alias = "f67a%d" % st["i"]
        opened = False
        for cmd in ('open "%s" type mpegvideo alias %s' % (p, alias),
                    'open "%s" alias %s' % (p, alias)):
            try:
                if winmm.mciSendStringW(cmd, None, 0, None) == 0:
                    opened = True
                    break
            except Exception:
                pass
        if not opened:
            root.after(150, next_one)
            return
        try:
            winmm.mciSendStringW("play %s" % alias, None, 0, None)
        except Exception:
            pass
        st["alias"] = alias
        st["t0"] = time.time()

        def poll():
            if st["alias"] != alias:
                return
            buf = ctypes.create_unicode_buffer(32)
            ok = False
            try:
                ok = winmm.mciSendStringW("status %s mode" % alias, buf, 32, None) == 0
            except Exception:
                pass
            mode = buf.value.lower() if ok else ""
            if mode in ("stopped", "") or (time.time() - st["t0"] > 45):
                close_one()
                root.after(250, next_one)
            else:
                root.after(500, poll)

        root.after(500, poll)

    next_one()


BOX_LINES = [
    "Don't rush to delete the system: one reboot and the world is back",
    "This computer helped you write 67 Toolbox",
    "If it lags, take a break: it is not its fault",
    "You even fixed the keyboard, so a blue screen is nothing",
    "Deleted things never come back, back up first",
    "IT class next Wednesday: do not be late",
    "The RAM is tired too, it wants to go home",
    "You are tougher than any blue screen",
    "Put your files away, and put your mind at ease",
    "When it cannot go on, a reboot is not the end",
    "I am watching you, so do not click at random",
    "365 days, and the fan never stopped once",
    "Before shutting down, check for anything unsaved",
    "May your hard disk never click",
    "A system can be reinstalled, homework cannot be rewritten",
    "Data is priceless, keep a steady hand",
]


def show_box_wall(root, done):
    """Real Windows windows (Toplevel) pop up in a grid until they cover the screen;
    after the last one appears they wait 5 seconds and vanish together. Every position is computed so none overlap."""
    try:
        sw = root.winfo_screenwidth()
        sh = root.winfo_screenheight()
    except Exception:
        sw, sh = 1366, 768

    # Keep 6px on every side, or the last row sticks to the edge and DPI scaling cuts it in half
    aw = sw - 12
    ah = sh - 12
    cols = max(2, int(aw / 250))
    rows = max(2, int(ah / 115))
    n = cols * rows
    lines = []
    while len(lines) < n:
        lines.extend(BOX_LINES)
    lines = lines[:n]
    cw = int(aw / cols)
    chh = int(ah / rows)
    bw = cw - 12
    bh = chh - 12

    wins = []
    st = {"closed": False}

    def close_all():
        if st["closed"]:
            return
        st["closed"] = True
        for w in wins:
            try:
                w.destroy()
            except Exception:
                pass
        del wins[:]
        done()

    def fade_in(w, a=0.25):
        if st["closed"]:
            return
        try:
            if a >= 1.0:
                w.attributes("-alpha", 1.0)
                return
            w.attributes("-alpha", a)
            w.after(28, lambda: fade_in(w, a + 0.25))
        except Exception:
            pass          # no compositor means no fade-in, just show it

    def make(idx):
        if st["closed"]:
            return
        if idx >= n:
            root.after(5000, close_all)      # hold 5 seconds after the last one appears
            return
        c = idx % cols
        r = idx // cols
        x = 6 + c * cw
        y = 6 + r * chh
        try:
            w = tk.Toplevel(root)
            w.overrideredirect(True)
            w.geometry("%dx%d+%d+%d" % (bw, bh, x, y))
            w.configure(bg="#9aa4ad")                    # a thin border
            try:
                w.attributes("-topmost", True)
                w.attributes("-alpha", 0.25)
            except Exception:
                pass
            box = tk.Frame(w, bg="#ffffff")
            box.pack(fill="both", expand=True, padx=1, pady=1)
            bar = tk.Frame(box, bg="#cfe4f7", height=20)
            bar.pack(fill="x")
            bar.pack_propagate(False)
            tk.Label(bar, text="NOTICE", font=("Segoe UI", 9, "bold"),
                     bg="#cfe4f7", fg="#123c66", anchor="w",
                     padx=8).pack(fill="both", expand=True)
            tk.Label(box, text=lines[idx], font=("Segoe UI", 10),
                     bg="#ffffff", fg="#111111", justify="center",
                     wraplength=max(120, bw - 26)).pack(
                         fill="both", expand=True, padx=10, pady=(2, 8))
            for seq in ("<Escape>", "<Return>", "<KP_Enter>"):
                w.bind(seq, lambda e: close_all())
            wins.append(w)
            fade_in(w)
        except Exception:
            pass
        root.after(260, lambda: make(idx + 1))

    root.after(300, lambda: make(0))


BSOD_TEXT = """A problem has been detected and Windows has been shut down to prevent damage
to your computer.

CRITICAL_PROCESS_DIED

If this is the first time you've seen this stop error screen,
restart your computer. If this screen appears again, follow
these steps:

Check to make sure any new hardware or software is properly installed.
If this is a new installation, ask your hardware or software manufacturer
for any Windows updates you might need.

If problems continue, disable or remove any newly installed hardware
or software. Disable BIOS memory options such as caching or shadowing.
If you need to use Safe Mode to remove or disable components, restart
your computer, press F8 to select Advanced Startup Options, and then
select Safe Mode.

Technical information:

*** STOP: 0x000000EF (0xFFFFFFFFC0000005, 0xFFFFF80002E8B000,
0x0000000000000000, 0x0000000000000000)

*** ntoskrnl.exe - Address 0xFFFFF80002C9B000 base at 0xFFFFF80002C1A000,
DateStamp 0x4ce78a09

Collecting data for crash dump ...
Initializing disk for crash dump ...
Beginning dump of physical memory."""


# 8x16 bitmap font (ASCII 32-126, 16 bytes per glyph); stretched 2x horizontally it looks flat and rough like an old BSOD
VGA16_B64 = (
    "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"
)


# ================= Retro bitmap glyphs: 16x16 masks =================
# CJK glyphs and rare symbols are stored as 16x16 masks (box drawing and blocks drawn to terminal rules),
# stretched 1.5x horizontally to 24x16 on screen: flat, hard and completely aliased.
GLYPH16_ORDER_B64 = (
    "wrfigJTigJjigJnigJzigJ3igKbjgIHjgILjgIjjgInjgIrjgIvjgIzjgI3jgI7jgI/jgJDjgJHkuIDkuIrkuIvkuI3kuKrkuK3k"
    "uYjkuZ/kubHkuobku4Dku6Xku7bkv53lgYflhajlhbHlhbPlh7rliIbliLDliLbliqjljYflj5blj6/lkI7lkJHlkK/lkozlm57l"
    "m77lnKjlnLDlpI3lpKflronlrozlr7zlsIblsLHlsY/lt7Lluo/lvIDlvJXlvZXlv4XmiJDmiJbmiYDmiY3miormi5/mjInmlofm"
    "lrDml7bmmK/mnInmnKzmnLrmnZ/mnaXmoLzmo4DmqKHmraPmraXmrrXmsqHmupDmvJTngrnnhLbniYjnjrDnlKjnlLXnlLvnlZnn"
    "moTnm5jnm67noIHnpLrnqIvnrpfns7vnuqbnuqfnu4Tnu4/nu5Pnu5/nu6fnu63nva7og73oh6rok53onILoo4XopoHorqHorr7o"
    "r7fovabova/ov4fov5npgIDpg73ph43pkp/pl63pmLbpmo/pnIDpobvpo47puKPpu5HvvIHvvIjvvInvvIzvvJrvvJvvvJ/vvZ7i"
    "lIDilILilIzilJDilJTilJjilJzilKTilKzilLTilLzilIHilIPilI/ilJPilJfilJvilKPilKvilLPilLvilYvilZDilZHilZTi"
    "lZfilZrilZ3ilaDilaPilabilanilazilpHilpLilpPilojiloTiloDilozilpDilqDilqHilqrilqvilrLilrbilrzil4ril4vi"
    "l4/imabimaPimaDimaXCscOXw7fiiYjiiaDiiaTiiaXiiaHiiJ7iiIXiiIfiiILiiKviiK7iiJHiiI/iiJriiJ3iiKDiiqXiipni"
    "gLvigYLigKDigKHigKLigKXigKbigLDigLLigLPihpDihpHihpLihpPihpTihpXih5Dih5Lih5TCpOKCqcKlwqLCo+KCrMK1wrbC"
    "p8KwwqnCruKEosOkw7bDvMOfw7HDp8Olw6bDuMOww77Fk8O/w4XDhsOYw5DDns6xzrLOs860zrXOts63zrjOu868zr3Ovs+Az4HP"
    "g8+Ez4bPh8+Iz4nOlM6jzqnQltCm0KfQqNCp0KrQq9Cs0K3QrtCv0LbRhtGH0YjRidGK0YvRjNGN0Y7Rj+KFoOKFoeKFouKFo+KF"
    "pOKFpeKFpuKFp+KFqOKFqQ=="
)

GLYPH16_B64 = (
    "AAAAAAAAAAAAAAEAAQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAP/wAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAEAAQAB"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAGAAYAAgAEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAQACQAJAAkAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAADYANgASACAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAhCCEIAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAABAADAAMAAQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAEgACABIAHAAAAAAAAAAAAAAAAAAAAQABAAIABAAIABA"
    "AIAAgABAACAAEAAIAAwABAAAAABAAEAAIAAQAAgABAACAAIABAAIABAAIABgAEAAAAAAAAAAABAAFAAoACgAUAAQAKAAoAAQAFAA"
    "KAAoABQAEAAAAAAQAFAAKAAoABQAEAAKAAoAEAAUACgAKABQABAAAAAAAAA8ACAAIAAgACAAIAAgACAAIAAgAAAAAAAAAAAAAAAA"
    "AAAAAAgACAAIAAgACAAIAAgACAAIAHgAAAAAAAAAAAAAfgBCAFwAQABAAEAAQABAAEAAQABgAAAAAAAAAAAAAAAADAAEAAQABAAE"
    "AAQABAAEAHQAhAD8AAAAAAAAAAB8AHgAcABwAGAAYABgAGAAYABgAGAAcABwAHgAfAAAfAA8ABwAHAAMAAwADAAMAAwADAAMABwA"
    "HAA8AHwAAAAAAAAAAAAAAAAIf/wAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAQADAAMAAwADAAMYA/gDAAMAAwADAAMAAwB//AAAAAB/"
    "/AMAAwADAAOAA2ADMAMYAwADAAMAAwADAAEAAAAAAH/8AYABAAMAB0ANMBkYIQxBBAEAAQABAAEAAQAAAAMAAwAGgARACTARGCEM"
    "AQABAAEAAQABAAEAAQABAAAAAQABAAEAf/xhDGEIYQhhCH/4YQgBAAEAAQABAAEAAAACAAYABgAMAAiAGIAxgCEAAgAGQAQwCBg/"
    "+DgMAAAAAAAAAYARABEAETgRyB8IGQhRGBEYERARMBAEGAQP/AAAAiAfYGhgCGAJYH9gCGAIYH9gYWBhYGFkYWR/PEAAAAAAAD/4"
    "ABgAIAAAAQABAAEAAQABAAEAAQABAAcAAwAAAAhACEAYQBBAMEA3/HBAUEAQQBBAEEAQQBBAEEAQQAAAAAAwCDAYMhgxGDGYMJAw"
    "EDAwMCAWYDjYYYwCBAgEAAAIQBpAEkASSDf8NEB4QDBEN/wwQDBAMEAwQDBAAEAAABgAG/gSCDIIMggz+HBAMEQ3/DHgMdAyWDRM"
    "OEQgQAAAEAA/vDyMLIwvjGy8bAAv/CwMLCgtOC8QLDgsTCQEAAABAAOABkAEYAgwEBw//AEAAQABEB/wAQABAAEMf/wAAAQgDGAM"
    "YAxof/wMYAxgDGAMbH/8BAAMIBgYMAxABAAACGAEYARABJAf8AEAAQABGB/4A4ACAAJABCAIOAAIAAABAAEIMRgxGDEYMRg/+CEQ"
    "IQwhCCEIIQghCD/4IAgAAAQABEAMIAggEBggDF/0AhACMAYwBDAEIAggEeAgwAAAAAR/pBgkEiQTJH2kACQIJAkkfyQIJAgkDwR4"
    "DEAIAAAABCgkKSR/JEgkf6QIJAgkf6RJJEkkSQRLBEkMCAgAAABABEA8QABEAfx+RBBEEEQ0RCTMRox6jEEIAigAGAAAASAGIDwg"
    "DCAMIAwgDCR//AwgCCAIIAggECAgIAAgAAAAAH+AIgAi/D6MIggiSD5YIlAiMC4wcnBCWAKMAgAAAAAAf/wAEAAQPxAhECEQIRAh"
    "ED8QIRAgEAAQABAAMAAAADAD4DAAMAAwDD/8MAAwADf4JBgkGCQYRBhH+AQAAAABAAMAAgB//GAMYExn7GRMZExkTGfMZExgDGAM"
    "YAgAAAAwH+AQAB/4EAgQCBAIH/gwAD/4KAgoCCgIT/gICAAABgA8AFj8CIwKjH6MGIw8jDqMKIxIjAj8CIwIiAgAAAAAAH/8YAhg"
    "CGfoZEhkSGRIZEhnyGRIYAhgCH/4IAgAAAAAf/xmCGfobEhqiGGIYuhsOGGIYAhjiGBIf/gACAAAAgACAAYIf/wMQAhAGEAwSDP4"
    "EEAQQBBAEEAf/BAAAAAAABBgMkAyQDJMOnx7zDZMMkwySDJIOlhiREMEA/wAAAQADDAP8B/gCCAP4AggD+AKAAfgDEAagAGABvAQ"
    "EAAAAQABAAEAAQABDH/8AwACgAKABkAEQAggGBggHEAEAAABAAEAP/wgDGIIBgB//AQgDGAIQBzAE8AD8A4YMAgAAAEAAQA//CAM"
    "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"
    "eCRD/AAMAAgAGAAAAAA/+DE4NVg1WDEYP/ABGD/4AQB//AAAJJhmTEBEAAAAAAEAAQABAAEAAQABAAEAAQABAAAAAAABAAEAAAAA"
    "AAAEAAgAEAAwACAAIAAgACAAIAAgADAAEAAIAAQAAAAAQAAgABAAGAAIAAgACAAIAAgACAAYABAAIABAAAAAAAAAAAAAAAAAAAAA"
    "AABgADAAIAAgAAAAAAAAAAAAAAAAAAAAAAAAAAAAA4ABAAAAAAAAAAAAAAABAAEAAAAAAAAAAAAAAAAAAQABAAAAAAAAAAAAAQAD"
    "gAGAAQAAAAAAAAAAAAMADMAIYABgAGAAwAGAAwACAAAAAAADAAIAAAAAAAAAAAAAAAAAPgBDhAD4AAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAD/////AAAAAAAAAAAAAAAAAAABgAGAAYABgAGAAYABgAGAAYABgAGAAYABgAGAAYABgAAAAAAAAAAAAAAA"
    "AAAAAf8B/wGAAYABgAGAAYABgAGAAAAAAAAAAAAAAAAAAAD/gP+AAYABgAGAAYABgAGAAYABgAGAAYABgAGAAYABgAH/Af8AAAAA"
    "AAAAAAAAAAAAAAGAAYABgAGAAYABgAGA/4D/gAAAAAAAAAAAAAAAAAAAAYABgAGAAYABgAGAAYAB/wH/AYABgAGAAYABgAGAAYAB"
    "gAGAAYABgAGAAYABgP+A/4ABgAGAAYABgAGAAYABgAAAAAAAAAAAAAAAAAAA/////wGAAYABgAGAAYABgAGAAYABgAGAAYABgAGA"
    "AYD/////AAAAAAAAAAAAAAAAAAABgAGAAYABgAGAAYABgP////8BgAGAAYABgAGAAYABgAAAAAAAAAAAAAAAAAAA/////wAAAAAA"
    "AAAAAAAAAAAAAYABgAGAAYABgAGAAYABgAGAAYABgAGAAYABgAGAAYAAAAAAAAAAAAAAAAAAAAH/Af8BgAGAAYABgAGAAYABgAAA"
    "AAAAAAAAAAAAAAAA/4D/gAGAAYABgAGAAYABgAGAAYABgAGAAYABgAGAAYAB/wH/AAAAAAAAAAAAAAAAAAABgAGAAYABgAGAAYAB"
    "gP+A/4AAAAAAAAAAAAAAAAAAAAGAAYABgAGAAYABgAGAAf8B/wGAAYABgAGAAYABgAGAAYABgAGAAYABgAGAAYD/gP+AAYABgAGA"
    "AYABgAGAAYAAAAAAAAAAAAAAAAAAAP////8BgAGAAYABgAGAAYABgAGAAYABgAGAAYABgAGA/////wAAAAAAAAAAAAAAAAAAAYAB"
    "gAGAAYABgAGAAYD/////AYABgAGAAYABgAGAAYAAAAAAAAAAAAAAAAAAAP////8AAAAAAAAAAAAAAAAAAAGAAYABgAGAAYABgAGA"
    "AYABgAGAAYABgAGAAYABgAGAAAAAAAAAAAAAAAAAAAAB/wH/AYABgAGAAYABgAGAAYAAAAAAAAAAAAAAAAAAAP+A/4ABgAGAAYAB"
    "gAGAAYABgAGAAYABgAGAAYABgAGAAf8B/wAAAAAAAAAAAAAAAAAAAYABgAGAAYABgAGAAYD/gP+AAAAAAAAAAAAAAAAAAAABgAGA"
    "AYABgAGAAYABgAH/Af8BgAGAAYABgAGAAYABgAGAAYABgAGAAYABgAGA/4D/gAGAAYABgAGAAYABgAGAAAAAAAAAAAAAAAAAAAD/"
    "////AYABgAGAAYABgAGAAYABgAGAAYABgAGAAYABgP////8AAAAAAAAAAAAAAAAAAAGAAYABgAGAAYABgAGA/////wGAAYABgAGA"
    "AYABgAGAqqoAAKqqAACqqgAAqqoAAKqqAACqqgAAqqoAAKqqAACqqlVVqqpVVaqqVVWqqlVVqqpVVaqqVVWqqlVVqqpVVVVV//9V"
    "Vf//VVX//1VV//9VVf//VVX//1VV//9VVf////////////////////////////////////////////8AAAAAAAAAAAAAAAAAAAAA"
    "//////////////////////////////////////////8AAAAAAAAAAAAAAAAAAAAA/wD/AP8A/wD/AP8A/wD/AP8A/wD/AP8A/wD/"
    "AP8A/wAA/wD/AP8A/wD/AP8A/wD/AP8A/wD/AP8A/wD/AP8A/wAAf/5//n/+f/5//n/+f/5//n/+f/5//n/+P/wAAAAAAAA//EAC"
    "QAJAAkACQAJAAkACQAJAAkACQAJAAj/8AAAAAAAAAAAAAAPAA8ADwAPAA8AAAAAAAAAAAAAAAAAAAAAAAAAAAAPAAkACQAJAAkAD"
    "wAAAAAAAAAAAAAAAAAAAAAAAAAAAAYADwAPAB+AH4A/wD/Af+D/8P/x//n/+AAAAACAAOAA+AD8AP8A/8D/8P/4/+D/wP8A/AD4A"
    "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"
    "gAGAAMACQARgBCAceAAAAAA="
)

_REV_BITS = bytes(int("{:08b}".format(i)[::-1], 2) for i in range(256))
_G16_IDX = None
_G16_RAW = None
_G16_CACHE = {}
_VGA_RAW = None


def _g16_init():
    global _G16_IDX, _G16_RAW
    if _G16_IDX is not None:
        return
    order = base64.b64decode(GLYPH16_ORDER_B64).decode("utf-8")
    _G16_RAW = base64.b64decode(GLYPH16_B64)
    _G16_IDX = dict((c, i) for i, c in enumerate(order))


def _vga_raw():
    global _VGA_RAW
    if _VGA_RAW is None:
        _VGA_RAW = base64.b64decode(VGA16_B64)
    return _VGA_RAW


def _char_rows(ch, scale=1):
    """One character to (cell width, list of rows). A row is an integer of that width, top bit is the left pixel.
    CJK and symbols are 16 wide stretched to 24 (1.5x, flat), ASCII is 8 stretched to 16 (2x, square).
    The 24:16 ratio is exactly how Chinese DOS laid out double-byte text."""
    key = (ch, scale)
    got = _G16_CACHE.get(key)
    if got is not None:
        return got
    _g16_init()
    idx = _G16_IDX.get(ch)
    if idx is not None:
        raw = _G16_RAW[idx * 32:(idx + 1) * 32]
        srcw = 16
        src = [(raw[r * 2] << 8) | raw[r * 2 + 1] for r in range(16)]
        w = 24 * scale
    elif 32 <= ord(ch) <= 126:
        vg = _vga_raw()
        base = (ord(ch) - 32) * 16
        srcw = 8
        src = [vg[base + y] for y in range(16)]
        w = 16 * scale
    else:
        srcw = 16
        src = [0] * 16
        w = 24 * scale
    rows = []
    for y in range(16):
        v = src[y]
        bits = 0
        for px in range(w):
            sx = px * srcw // w
            if v & (1 << (srcw - 1 - sx)):
                bits |= 1 << (w - 1 - px)
        for _ in range(scale):
            rows.append(bits)
    _G16_CACHE[key] = (w, rows)
    return (w, rows)


def xbm_text(text, scale=1, name="lin"):
    """Draw one line of text as an XBM bitmap (fed straight into tk.BitmapImage(data=...)),
    never touching the disk, so any number of lines can be built without temp files."""
    if not text:
        text = " "
    H = 16 * scale
    bits = [0] * H
    W = 0
    for ch in text:
        cw, g = _char_rows(ch, scale)
        for y in range(H):
            bits[y] = (bits[y] << cw) | g[y]
        W += cw
    nb = (W + 7) // 8
    pad = nb * 8 - W
    head = ["#define %s_width %d" % (name, W),
            "#define %s_height %d" % (name, H),
            "static unsigned char %s_bits[] = {" % name]
    blob = bytearray()
    for y in range(H):
        blob += (bits[y] << pad).to_bytes(nb, "big").translate(_REV_BITS)
    body = []
    for i in range(0, len(blob), 24):
        body.append(",".join("0x%02x" % b for b in blob[i:i + 24]) + ",")
    head.extend(body)
    head.append("};")
    return "\n".join(head) + "\n"


def dot_label(parent, text, fg="#ffffff", bg="#000000", scale=1, master=None):
    """One line of text to a bitmap label. Every retro screen goes through here: hard, flat glyphs."""
    bm = tk.BitmapImage(data=xbm_text(text, scale), foreground=fg,
                        background=bg, master=master)
    lab = tk.Label(parent, image=bm, bg=bg, bd=0, highlightthickness=0)
    lab._bm = bm
    return lab


def _bsod_xbm(path, text, cw=16, lh=22, ch=1):
    """Render BSOD text as a 1-bit bitmap (XBM) from an 8x16 mask, stretched cw/8 wide.
    Returns (width, height). Tk colors the bitmap and no antialiasing is applied, so the glyphs stay rough."""
    glyphs = base64.b64decode(VGA16_B64)
    lines = text.split("\n")
    maxlen = max(len(l) for l in lines) if lines else 1
    xr = max(1, cw // 8)               # horizontal stretch factor
    cw = xr * 8                        # align to 8 pixels so every XBM row is whole bytes
    W = maxlen * cw
    H = len(lines) * lh
    rows = []
    for line in lines:
        padded = line.ljust(maxlen)
        for r in range(16):
            payload = bytearray()
            byte, nbits = 0, 0
            for cc in padded:
                o = ord(cc)
                bits = glyphs[(o - 32) * 16 + r] if 32 <= o <= 126 else 0
                for b in range(8):
                    v = 1 if (bits & (0x80 >> b)) else 0
                    for _ in range(xr):
                        byte |= v << nbits
                        nbits += 1
                        if nbits == 8:
                            payload.append(byte)
                            byte, nbits = 0, 0
            if nbits:
                payload.append(byte)
            row = bytes(payload)
            for _ in range(ch):         # vertical factor: repeat whole rows, taller glyphs with hard edges
                rows.append(row)
        for _ in range(max(0, lh - 16 * ch)):   # blank lines left under the glyph
            rows.append(bytes((W + 7) // 8))
    with io.open(path, "w", encoding="ascii", newline="\n") as f:
        f.write("#define bsod_width %d\n" % W)
        f.write("#define bsod_height %d\n" % H)
        f.write("static unsigned char bsod_bits[] = {\n")
        blob = b"".join(rows)
        for i in range(0, len(blob), 24):
            f.write(",".join("0x%02x" % b for b in blob[i:i + 24]) + ",\n")
        f.write("};\n")
    return W, H


def fake_bsod_screen(root):
    """Fullscreen fake BSOD: only the Win7 message itself, bitmap glyphs, flat and rough.
    ESC or Enter closes it at any time and nothing is changed."""
    win = tk.Toplevel(root)
    try:
        win.overrideredirect(True)
        win.attributes("-topmost", True)
    except Exception:
        pass
    try:
        sw = root.winfo_screenwidth()
        sh = root.winfo_screenheight()
    except Exception:
        sw, sh = 1366, 768
    win.geometry("%dx%d+0+0" % (sw, sh))
    win.configure(bg="#0000aa")

    lines = BSOD_TEXT.split("\n")
    maxlen = max(len(l) for l in lines)
    cw = 16 if maxlen * 16 <= sw - 24 else 8      # no horizontal stretch on a narrow screen
    lh = 22                                        # wider leading, so 30 lines fill the lower screen

    img = None
    try:
        xbm = os.path.join(tempfile.gettempdir(), "_67bsod.xbm")
        w, h = _bsod_xbm(xbm, BSOD_TEXT, cw, lh)
        img = tk.BitmapImage(file=xbm, foreground="#ffffff",
                             background="#0000aa", master=root)
        if int(img.width()) < 32 or int(img.height()) < 32:
            img = None
    except Exception:
        img = None

    if img is not None:
        lab = tk.Label(win, image=img, bd=0, bg="#0000aa")
        lab._bm = img          # keep a reference or the bitmap is collected and the text goes blank
        lab.place(x=12, y=10)
    else:
        tk.Label(win, text=BSOD_TEXT, font=(pick_dos_font(), 10), bg="#0000aa",
                 fg="#ffffff", justify="left", anchor="nw").place(x=12, y=10)

    dot_label(win, "Simulated · ESC or Enter to exit", "#8a8ae0", "#0000aa",
              master=root).place(relx=1.0, rely=1.0, anchor="se", x=-14, y=-12)

    def close_all(_e=None):
        try:
            win.destroy()
        except Exception:
            pass
        set_status("BSOD demo over · nothing happened")

    for seq in ("<Escape>", "<Return>", "<KP_Enter>"):
        win.bind(seq, close_all)
    win.protocol("WM_DELETE_WINDOW", close_all)
    win.focus_force()


def pick_dos_font():
    """Pick the most bitmap-looking font available: Terminal or Fixedsys when present"""
    for fam in ("Terminal", "Fixedsys", "MS Gothic", "Consolas"):
        try:
            f = tkfont.Font(family=fam, size=12)
            real = str(f.actual("family") or "")
            if real and real.strip().lower().split(" ")[0] == fam.strip().lower().split(" ")[0]:
                return fam
        except Exception:
            continue
    return "Consolas"


# Garbage glyphs scrolling down the 3.1 BSOD: box drawing, blocks, currency, accents and Cyrillic you never see
NOISE = ("\u2500\u2502\u250c\u2510\u2514\u2518\u251c\u2524\u252c\u2534\u253c"
         "\u2501\u2503\u250f\u2513\u2517\u251b\u2523\u252b\u2533\u253b\u254b"
         "\u2550\u2551\u2554\u2557\u255a\u255d\u2560\u2563\u2566\u2569\u256c"
         "\u2591\u2592\u2593\u2588\u2584\u2580\u258c\u2590\u25a0\u25a1\u25aa\u25ab"
         "\u25b2\u25b6\u25bc\u25ca\u25cb\u25cf\u2666\u2663\u2660\u2665"
         "\u00b1\u00d7\u00f7\u2248\u2260\u2264\u2265\u2261\u221e\u2205\u2207\u2202"
         "\u222b\u222e\u2211\u220f\u221a\u221d\u2220\u22a5\u2299\u203b\u2042"
         "\u2020\u2021\u2022\u2025\u2026\u2030\u2032\u2033"
         "\u2190\u2191\u2192\u2193\u2194\u2195\u21d0\u21d2\u21d4"
         "\u00a4\u20a9\u00a5\u00a2\u00a3\u20ac\u00b5\u00b6\u00a7\u00b0"
         "\u00a9\u00ae\u2122\u2020\u2021"
         "\u00e4\u00f6\u00fc\u00df\u00f1\u00e7\u00e5\u00e6\u00f8\u00f0\u00fe"
         "\u0153\u00ff\u00c5\u00c6\u00d8\u00d0\u00de"
         "\u03b1\u03b2\u03b3\u03b4\u03b5\u03b6\u03b7\u03b8\u03bb\u03bc\u03bd"
         "\u03be\u03c0\u03c1\u03c3\u03c4\u03c6\u03c7\u03c8\u03c9\u0394\u03a3\u03a9"
         "\u0416\u0426\u0427\u0428\u0429\u042a\u042b\u042c\u042d\u042e\u042f"
         "\u0436\u0446\u0447\u0448\u0449\u044a\u044b\u044c\u044d\u044e\u044f"
         "\u2160\u2161\u2162\u2163\u2164\u2165\u2166\u2167\u2168\u2169"
         "0123456789ABCDEFabcdef#$%&@!?/\\|~^`[]{}<>")


def pick_cjk_font():
    """CJK text uses SimSun: at small sizes it renders as a bitmap, which matches Terminal"""
    for fam in ("SimSun", "NSimSun", "Fixedsys", "Terminal", "Segoe UI"):
        try:
            f = tkfont.Font(family=fam, size=12)
            if f.actual("family"):
                return fam
        except Exception:
            continue
    return "SimSun"


def _beep_loop(stop):
    """Beeps through the system Beep API, the tick-tick sound a fake BSOD needs"""
    try:
        import winsound
    except Exception:
        return
    while not stop():
        try:
            winsound.Beep(random.choice([520, 620, 740, 880]), 90)
        except Exception:
            return
        time.sleep(random.uniform(0.45, 0.9))


def fake_upgrade_screen(root):
    """Pretend to upgrade to Windows 3.1: setup wizard, shutdown, black screen, POST,
    Microsoft splash, then a 3.1-style BSOD of garbage. All drawn, ESC or Enter exits anytime."""
    DOS = pick_dos_font()
    CJK = pick_cjk_font()
    win = tk.Toplevel(root)
    try:
        win.overrideredirect(True)
        win.attributes("-topmost", True)
    except Exception:
        pass
    try:
        sw = root.winfo_screenwidth()
        sh = root.winfo_screenheight()
    except Exception:
        sw, sh = 1366, 768
    win.geometry("%dx%d+0+0" % (sw, sh))
    win.configure(bg="#000000")

    st = {"stop": False, "step": 0, "beep": False}
    tmpdir = tempfile.gettempdir()
    tmpn = [0]

    def clear_stage():
        for c in win.winfo_children():
            try:
                c.destroy()
            except Exception:
                pass

    def close_all(_e=None):
        if st["stop"]:
            return
        st["stop"] = True
        st["beep"] = False
        try:
            win.destroy()
        except Exception:
            pass
        set_status("Upgrade demo over · nothing was installed or shut down")

    def make_bmp(text, cw, ch):
        tmpn[0] += 1
        p = os.path.join(tmpdir, "_67up%d.xbm" % tmpn[0])
        _bsod_xbm(p, text, cw, 16 * ch, ch)
        return tk.BitmapImage(file=p, foreground="#ffffff",
                              background="#0000aa", master=root)

    def mkimg(parent, text, fg="#ffffff", bg="#0000a8", scale=1, pad=None):
        bm = tk.BitmapImage(data=xbm_text(text, scale), foreground=fg,
                            background=bg, master=root)
        lab = tk.Label(parent, image=bm, bg=bg, bd=0, highlightthickness=0)
        lab._bm = bm                       # keep a reference or the image is garbage collected
        return lab

    def setimg(lab, text, fg="#ffffff", scale=1):
        bg = lab.cget("bg")
        bm = tk.BitmapImage(data=xbm_text(text, scale), foreground=fg,
                            background=bg, master=root)
        lab.configure(image=bm)
        lab._bm = bm

    def btn(parent, text, cmd, width=14, state="normal"):
        bm = tk.BitmapImage(data=xbm_text(text, 1), foreground="#000000",
                            background="#c0c0c0", master=root)
        b = tk.Button(parent, image=bm, bg="#c0c0c0", relief="raised", bd=2,
                      state=state, cursor="hand2", activebackground="#a8a8a8",
                      command=cmd, padx=10, pady=4)
        b._bm = bm
        return b

    # ---------- Stage 1: setup wizard ----------
    def stage1():
        clear_stage()
        st["step"] = 0
        win.configure(bg="#000000")
        dlg = tk.Frame(win, bg="#c0c0c0", bd=2, relief="raised")
        dlg.place(relx=0.5, rely=0.5, anchor="center", width=700, height=470)
        tbar = tk.Frame(dlg, bg="#000080", height=28)
        tbar.pack(fill="x")
        tbar.pack_propagate(False)
        mkimg(tbar, " Windows 3.1 Setup", "#ffffff", "#000080").pack(
            side="left", fill="y")
        mkimg(tbar, "Windows Setup ", "#b8c4e0", "#000080").pack(
            side="right", fill="y")
        body = tk.Frame(dlg, bg="#0000a8")
        body.pack(fill="both", expand=True, padx=3, pady=3)
        foot = tk.Frame(dlg, bg="#c0c0c0", height=48)
        foot.pack(fill="x")
        foot.pack_propagate(False)

        def put(text, size=10, bold=False, fam=None):
            if not text:
                tk.Frame(body, bg="#0000a8", height=14).pack(anchor="w")
                return
            mkimg(body, text, "#ffffff", "#0000a8", 2 if size >= 16 else 1).pack(
                anchor="w", padx=18, pady=(4 if size >= 16 else 2))

        def next_step():
            st["step"] += 1
            draw()

        def restart():
            stage2()

        def draw():
            if st["stop"]:
                return
            for c in body.winfo_children():
                c.destroy()
            for c in foot.winfo_children():
                c.destroy()
            s = st["step"]
            if s == 0:
                put("Microsoft Windows 3.1", 18, True, DOS)
                put("")
                put("This setup will upgrade this computer to", 10)
                put("Microsoft Windows 3.1.", 10)
                put("Do not turn off the computer during the upgrade.", 10)
                put("")
                put("Press Next to continue.", 10)
                btn(foot, "Next >", next_step).pack(side="right", padx=12, pady=10)
            elif s == 1:
                put("Install directory", 12, True)
                put("")
                put("  C:\\WINDOWS", 11)
                put("")
                put("Existing system settings and program groups will be kept.", 10)
                put("This installation takes about 8 minutes.", 10)
                btn(foot, "Next >", next_step).pack(side="right", padx=12, pady=10)
                btn(foot, "< Back", lambda: (st.update(step=0), draw())).pack(side="right", padx=4, pady=10)
            elif s == 2:
                put("Copying files ...", 12, True)
                put("")
                holder = tk.Frame(body, bg="#0000a8")
                holder.pack(anchor="w", padx=22, pady=(6, 2))
                outer = tk.Frame(holder, bg="#c0c0c0", bd=2, relief="sunken", width=380, height=22)
                outer.pack()
                outer.pack_propagate(False)
                fill = tk.Frame(outer, bg="#000080", width=0, height=18)
                fill.place(x=2, y=2)
                pct = mkimg(body, "0%", "#ffffff", "#0000a8")
                pct.pack(anchor="w", padx=18)
                files = ["SYSTEM.INI", "WIN.INI", "PROGMAN.EXE", "KRNL386.EXE",
                         "GDI.EXE", "USER.EXE", "WIN.COM", "SETUP.INF"]
                fname = mkimg(body, "", "#a8b8d8", "#0000a8")
                fname.pack(anchor="w", padx=18, pady=(8, 0))
                go = btn(foot, "Next >", next_step, state="disabled")
                go.pack(side="right", padx=12, pady=10)

                def tick(p=0):
                    if st["stop"]:
                        return
                    try:
                        fill.place_configure(width=int(376 * p / 100))
                        setimg(pct, "%d%%" % p)
                        setimg(fname, "C:\\WINDOWS\\SYSTEM\\" + files[(p // 13) % len(files)],
                               "#a8b8d8")
                    except Exception:
                        return
                    if p < 100:
                        win.after(110, lambda: tick(min(100, p + random.randint(1, 4))))
                    else:
                        try:
                            setimg(pct, "100%  copy complete")
                            setimg(fname, "412 files copied", "#a8b8d8")
                            go.config(state="normal")
                        except Exception:
                            pass

                tick()
            else:
                put("Setup complete", 16, True)
                put("")
                put("Windows 3.1 is now installed in C:\\WINDOWS.", 10)
                put("You must restart the computer to finish the upgrade.", 10)
                put("")
                put("Remove all floppy disks, then click Restart Computer.", 10)
                btn(foot, "Restart Computer", restart, width=18).pack(side="right", padx=12, pady=10)

        draw()

    # ---------- Stage 2: fake shutdown ----------
    def stage2():
        clear_stage()
        win.configure(bg="#000000")
        lab = mkimg(win, "Windows is shutting down ...", "#ffffff", "#000000", 2)
        lab.place(relx=0.5, rely=0.44, anchor="center")

        def step2b():
            if st["stop"]:
                return
            try:
                setimg(lab, "It is now safe to turn off your computer.", "#ffffff", 1)
            except Exception:
                pass
            win.after(2200, stage3)

        win.after(2000, step2b)

    # ---------- Stage 3: black screen ----------
    def stage3():
        clear_stage()
        win.configure(bg="#000000")
        win.after(1500, stage4)

    # ---------- Stage 4: power-on self test ----------
    def stage4():
        clear_stage()
        win.configure(bg="#000000")
        box = tk.Frame(win, bg="#000000")
        box.place(x=46, y=34)
        lines = [
            "AMIBIOS (C) 1992 American Megatrends Inc.",
            "BIOS Version 1.00.03.CS0",
            "",
            "Pentium-S CPU at 133MHz",
            "Memory Test :  16384K OK",
            "",
            "Detecting IDE Primary Master   ... WDC AC21600H",
            "Detecting IDE Primary Slave    ... None",
            "Detecting IDE Secondary Master ... CD-ROM 4X",
            "Detecting IDE Secondary Slave  ... None",
            "",
            "Starting MS-DOS...",
            "",
            "HIMEM: DOS XMS Driver, Version 2.77 - 07/27/94",
            "XMS Specification Version 3.0",
            "",
            "C:\\>WIN",
        ]

        def add(i=0):
            if st["stop"]:
                return
            if i >= len(lines):
                win.after(600, logo)
                return
            mkimg(box, lines[i], "#c8c8c8", "#000000").pack(anchor="w")
            win.after(230, lambda: add(i + 1))

        def logo():
            if st["stop"]:
                return
            clear_stage()
            win.configure(bg="#0000aa")
            try:
                m = make_bmp("Microsoft", 48, 4)
                w31 = make_bmp("Windows 3.1", 24, 2)
                tk.Label(win, image=m, bd=0, bg="#0000aa").place(
                    relx=0.5, rely=0.36, anchor="center")
                tk.Label(win, image=w31, bd=0, bg="#0000aa").place(
                    relx=0.5, rely=0.52, anchor="center")
                win._up_refs = (m, w31)
            except Exception:
                tk.Label(win, text="Microsoft\nWindows 3.1", font=(DOS, 28, "bold"),
                         bg="#0000aa", fg="#ffffff").place(relx=0.5, rely=0.42, anchor="center")
            win.after(1700, stage5)

        add()

    # ---------- Stage 5: 3.1-style BSOD + garbage + beeps ----------
    def stage5():
        clear_stage()
        win.configure(bg="#0000aa")
        try:
            m = make_bmp("Microsoft", 34, 3)
            tk.Label(win, image=m, bd=0, bg="#0000aa").place(x=40, y=24)
            win._up_refs2 = (m,)
        except Exception:
            tk.Label(win, text="Microsoft", font=(DOS, 30, "bold"), bg="#0000aa",
                     fg="#ffffff").place(x=40, y=24)
        tk.Frame(win, bg="#ffffff", height=2).place(x=40, y=100, width=sw - 80)

        head_lines = [
            "Windows 3.1", "",
            "A fatal exception 0E has occurred at 0028:C0011E36 in VXD",
            "VMM(01) + 00010E36. The current application will be terminated.", "",
            "*  Press any key to terminate the current application.",
            "*  Press CTRL+ALT+DEL again to restart your computer. You will",
            "   lose any unsaved information in all applications.",
        ]
        hy = 112
        for ln in head_lines:
            if ln:
                mkimg(win, ln, "#ffffff", "#0000aa").place(x=40, y=hy)
            hy += 18

        top = 286
        wpx = sw - 76
        hpx = sh - top - 44
        cv = tk.Canvas(win, bg="#0000aa", highlightthickness=0, bd=0)
        cv.place(x=38, y=top, width=wpx, height=hpx)
        lh_ = 18
        nmax = wpx // 24
        rows = []

        def make_line(y):
            n = random.randint(int(nmax * 0.55), nmax)
            txtline = "".join(random.choice(NOISE) for _ in range(n))
            r = random.random()
            col = ("#ff5050" if r < 0.05 else
                   "#55ff88" if r < 0.09 else
                   "#8890c0" if r < 0.42 else "#d8dcff")
            bm = tk.BitmapImage(data=xbm_text(txtline, 1), foreground=col,
                                background="#0000aa", master=root)
            iid = cv.create_image(0, y, anchor="nw", image=bm)
            rows.append([y, bm, iid])

        st["beep"] = True
        try:
            threading.Thread(target=_beep_loop,
                             args=(lambda: st["stop"] or not st["beep"],),
                             daemon=True).start()
        except Exception:
            pass

        yy = 0
        while yy + 16 <= hpx:
            make_line(yy)
            yy += lh_

        def roll(n=0):
            if st["stop"]:
                return
            try:
                pulls = 2 if (n and n % 13 == 0) else 1    # now and then push two lines at once
                for _ in range(pulls):
                    cv.move("all", 0, -lh_)                # jump a whole line, never a per-pixel scroll
                    for r in rows:
                        r[0] -= lh_
                    while rows and rows[0][0] <= -lh_:
                        cv.delete(rows[0][2])
                        rows.pop(0)
                    tail = rows[-1][0] if rows else -lh_
                    while tail + lh_ <= hpx:
                        tail += lh_
                        make_line(tail)
            except Exception:
                return
            if n and n % 23 == 0:
                gap = 380                                   # time for the old machine to stutter
            elif random.random() < 0.18:
                gap = 75                                    # after a long pause, spit out one line
            else:
                gap = random.choice((115, 130, 145, 165, 190))
            win.after(gap, lambda: roll(n + 1))

        roll()

        mkimg(win, "Simulated · ESC or Enter to exit", "#8a8ae0", "#0000aa").place(
            relx=1.0, rely=1.0, anchor="se", x=-14, y=-12)

    for seq in ("<Escape>", "<Return>", "<KP_Enter>"):
        win.bind(seq, close_all)
    win.protocol("WM_DELETE_WINDOW", close_all)
    win.focus_force()
    stage1()


def _center_win(win, w, h):
    sw = win.winfo_screenwidth()
    sh = win.winfo_screenheight()
    win.geometry("%dx%d+%d+%d" % (w, h, max(0, (sw - w) // 2), max(0, (sh - h) // 2)))


def fake_root_bounce(root, on_unlock):
    """Fullscreen after the delete: the delete UI is cleared and only two lines bounce on black,
    bouncing off every edge, with a hint below to press ESC or Enter to unlock."""
    sw = root.winfo_screenwidth()
    sh = root.winfo_screenheight()
    win = tk.Toplevel(root)
    try:
        win.overrideredirect(True)
        win.attributes("-topmost", True)
    except Exception:
        pass
    win.geometry("%dx%d+0+0" % (sw, sh))
    win.configure(bg="#000000")

    cv = tk.Canvas(win, bg="#000000", highlightthickness=0, bd=0,
                   width=sw, height=sh)
    cv.pack(fill="both", expand=True)

    lines = [("No kid cries every day, no effort loses every time", "#ff3b30", 34, 5.0, 3.4),
             ("ROOT failed, little spicy stick: join the channel for the unlock code", "#2f9bff", 27, -3.6, -4.6)]
    items = []
    for i, (t, col, sz, vx, vy) in enumerate(lines):
        x0 = float(70 + i * 210)
        y0 = float(110 + i * 230)
        tid = cv.create_text(x0, y0, text=t, anchor="nw", fill=col,
                             font=("Segoe UI", sz, "bold"))
        try:
            cv.update_idletasks()
            b = cv.bbox(tid)
        except Exception:
            b = None
        if b:
            w, h = max(1, b[2] - b[0]), max(1, b[3] - b[1])
        else:
            w, h = len(t) * sz, sz + 12
        items.append({"id": tid, "w": w, "h": h, "x": x0, "y": y0,
                      "vx": vx, "vy": vy})

    state = {"stop": False}
    BOTTOM = 64                      # space kept at the bottom for the hint bar

    def tick():
        if state["stop"]:
            return
        for it in items:
            it["x"] += it["vx"]
            it["y"] += it["vy"]
            if it["x"] <= 0:
                it["x"] = 0.0
                it["vx"] = abs(it["vx"])
            elif it["x"] + it["w"] >= sw:
                it["x"] = float(max(0, sw - it["w"]))
                it["vx"] = -abs(it["vx"])
            if it["y"] <= 0:
                it["y"] = 0.0
                it["vy"] = abs(it["vy"])
            elif it["y"] + it["h"] >= sh - BOTTOM:
                it["y"] = float(max(0, sh - BOTTOM - it["h"]))
                it["vy"] = -abs(it["vy"])
            try:
                cv.coords(it["id"], it["x"], it["y"])
            except Exception:
                return
        win.after(16, tick)

    cv.create_text(sw // 2, sh - 30, text="press ESC or Enter to unlock", fill="#6a6a72",
                   font=("Segoe UI", 12))

    def close(_e=None):
        if state["stop"]:
            return
        state["stop"] = True
        try:
            win.destroy()
        except Exception:
            pass
        on_unlock()

    for seq in ("<Escape>", "<Return>", "<KP_Enter>"):
        win.bind(seq, close)
    win.protocol("WM_DELETE_WINDOW", close)
    win.focus_force()
    tick()


def fake_root_screen(root):
    """One-Click Root Master: a serious-looking window that spins and always fails after 5 seconds.
    Then a fake system delete runs, followed by the classic "no kid cries every day" line,
    ESC or Enter opens a password box whose answer is cgj9.
    Everything is drawn: no file is deleted, no privilege is gained."""
    ROOT_PWD = "cgj9"
    state = {"stop": False, "joke": False}

    # ---------------- 1. One-Click Root Master ----------------
    win = tk.Toplevel(root)
    win.title("One-Click Root Master")
    win.configure(bg="#12141a")
    win.resizable(False, False)
    _center_win(win, 520, 372)
    try:
        win.attributes("-topmost", True)
    except Exception:
        pass

    top = tk.Frame(win, bg="#0e7c46", height=52)
    top.pack(fill="x")
    top.pack_propagate(False)
    tk.Label(top, text="  ROOT MASTER  PRO", bg="#0e7c46", fg="#d6ffe8",
             font=("Segoe UI", 13, "bold")).pack(side="left", pady=12)
    tk.Label(top, text="v9.9.9 Premium  ", bg="#0e7c46", fg="#8fd9b3",
             font=("Segoe UI", 8)).pack(side="right", pady=16)

    tk.Label(win, text="One-Click Root Master", bg="#12141a", fg="#f2f6f4",
             font=("Segoe UI", 24, "bold")).pack(pady=(24, 6))
    tk.Label(win, text="All models · deep authorization · one click", bg="#12141a",
             fg="#6b7a72", font=("Segoe UI", 9)).pack()

    stat = tk.Label(win, text="Device connected, ready to start", bg="#12141a", fg="#8d9a94",
                    font=("Segoe UI", 11))
    stat.pack(pady=(22, 10))

    bar_bg = tk.Frame(win, bg="#1e2329", height=12, width=380)
    bar_bg.pack()
    bar_bg.pack_propagate(False)
    bar = tk.Frame(bar_bg, bg="#22c55e", height=12)
    bar.place(x=0, y=0, relheight=1, relwidth=0)

    btn = tk.Button(win, text="START ROOT", font=("Segoe UI", 14, "bold"),
                    bg="#0e7c46", fg="#ffffff", activebackground="#0a6b3c",
                    activeforeground="#ffffff", relief="flat", bd=0,
                    cursor="hand2", width=18)
    btn.pack(pady=20)
    tk.Label(win, text="One click, nothing else for you to do", bg="#12141a", fg="#4a5550",
             font=("Segoe UI", 8)).pack()

    # ---------------- 2. Click root ----------------
    def do_root():
        if state["stop"]:
            return
        btn.config(state="disabled", text="ROOTING ...", bg="#1e2329", fg="#7e8b85")
        stat.config(text="Requesting the highest privileges, please wait ...", fg="#e0a33a")
        p = {"v": 0.0}

        def step():
            if state["stop"]:
                return
            p["v"] = min(96.0, p["v"] + random.uniform(2, 7))
            try:
                bar.place_configure(relwidth=p["v"] / 100.0)
            except Exception:
                return
            if p["v"] < 96.0:
                win.after(140, step)

        step()
        win.after(5000, fail)

    def fail():
        if state["stop"]:
            return
        try:
            bar.place_configure(relwidth=1.0)
            bar.config(bg="#e33b3b")
            stat.config(text="ROOT failed: access denied (error 0x80070005)", fg="#ff5a5a")
            btn.config(text="ROOT FAILED", bg="#3a1f1f", fg="#c96a6a")
        except Exception:
            pass
        win.after(1500, go_delete)

    def go_delete():
        if state["stop"]:
            return
        try:
            win.destroy()
        except Exception:
            pass
        set_status("One-click root · fake delete screen (not one file is deleted)")
        fake_delete_screen(root, show_bounce, show_bounce)

    btn.config(command=do_root)

    def close_main(_e=None):
        state["stop"] = True
        try:
            win.destroy()
        except Exception:
            pass

    win.bind("<Escape>", close_main)
    win.protocol("WM_DELETE_WINDOW", close_main)

    # ---------------- 3. Clear the delete screen, bounce two lines ----------------
    def show_bounce():
        if state["stop"] or state["joke"]:
            return
        state["joke"] = True
        fake_root_bounce(root, ask_pwd)

    # ---------------- 4. Password box ----------------
    def ask_pwd():
        if state["stop"]:
            return
        d = tk.Toplevel(root)
        d.title("Unlock")
        d.configure(bg="#f0f0f0")
        d.resizable(False, False)
        _center_win(d, 440, 236)
        try:
            d.attributes("-topmost", True)
        except Exception:
            pass

        tk.Label(d, text="Enter the unlock password", bg="#f0f0f0", fg="#111111",
                 font=("Segoe UI", 12, "bold")).pack(pady=(24, 12))
        ent = tk.Entry(d, show="*", font=("Segoe UI", 13), width=18,
                       relief="sunken", bd=2, justify="center")
        ent.pack()
        tip = tk.Label(d, text="Hint: the password is the author's name", bg="#f0f0f0",
                       fg="#8a8a8a", font=("Segoe UI", 9))
        tip.pack(pady=(14, 4))

        row = tk.Frame(d, bg="#f0f0f0")
        row.pack(pady=8)

        def close(ok):
            try:
                d.destroy()
            except Exception:
                pass
            if ok:
                set_status("One-click root over · right password, though one-click root never existed")
            else:
                set_status("One-click root over · nothing happened")

        def submit(_e=None):
            if ent.get().strip().lower() == ROOT_PWD:
                close(True)
            else:
                tip.config(text="Wrong password. Hint: the author's name", fg="#d32f2f")
                ent.select_range(0, "end")
                ent.focus_set()

        tk.Button(row, text="UNLOCK", font=("Segoe UI", 10, "bold"), width=9,
                  bg="#0e7c46", fg="#ffffff", relief="flat", cursor="hand2",
                  command=submit).pack(side="left", padx=8)
        tk.Button(row, text="CANCEL", font=("Segoe UI", 10), width=9,
                  bg="#dcdcdc", fg="#333333", relief="flat", cursor="hand2",
                  command=lambda: close(False)).pack(side="left", padx=8)
        ent.bind("<Return>", submit)
        d.protocol("WM_DELETE_WINDOW", lambda: close(False))
        d.focus_force()
        ent.focus_set()


def move_console_window(pid, x, y, w, h):
    """Move a console window to a given rect so four of them tile without overlapping"""
    try:
        u32 = ctypes.windll.user32
        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        hits = []

        def cb(hwnd, lparam):
            p = ctypes.c_ulong(0)
            try:
                u32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
            except Exception:
                return True
            if int(p.value) == int(pid):
                buf = ctypes.create_unicode_buffer(64)
                try:
                    u32.GetClassNameW(hwnd, buf, 64)
                except Exception:
                    return True
                if buf.value == "ConsoleWindowClass":
                    hits.append(hwnd)
                    return False
            return True

        u32.EnumWindows(WNDENUMPROC(cb), 0)
        for hwnd in hits:
            u32.SetWindowPos(ctypes.c_void_p(hwnd), 0, int(x), int(y),
                             int(w), int(h), 0x0040)
        return bool(hits)
    except Exception:
        return False


def spawn_scanners(root, done):
    """Four cmd windows fake-scanning disks at once, tiled in a 2x2 grid"""
    try:
        sw = root.winfo_screenwidth()
        sh = root.winfo_screenheight()
    except Exception:
        sw, sh = 1280, 720
    qw = sw // 2
    qh = sh // 2
    pos = [(0, 0), (qw, 0), (0, qh), (qw, qh)]
    disks = ["C", "D", "E", "F"]
    subs = ["Windows\\System32\\drivers", "Windows\\System32", "Program Files",
            "Users", "Windows\\WinSxS", "Windows\\SysWOW64"]
    tmp = tempfile.gettempdir()
    procs = []
    for i, d in enumerate(disks):
        bat = os.path.join(tmp, "_67scan%d.bat" % i)
        rows = ["@echo off", "title Disk Check - %s:" % d, "color 0a",
                "echo Scanning %s: building index..." % d]
        for _ in range(14):
            for _ in range(3):
                rows.append("echo   Scanning %s:\\%s\\%s" % (
                    d, random.choice(subs),
                    random.choice(["dll", "sys", "exe", "dat", "log"])))
            rows.append("ping -n 2 127.0.0.1 >nul")     # about 1 second, localhost is reliable
        rows.append("echo Scan complete: 0 problems found")
        rows.append("ping -n 6 127.0.0.1 >nul")         # keep the result 5 seconds before closing
        rows.append("exit")
        try:
            with io.open(bat, "w", encoding="mbcs", errors="ignore") as f:
                f.write("\r\n".join(rows))
        except Exception:
            continue
        try:
            procs.append(subprocess.Popen([sys_exe("cmd.exe"), "/c", bat],
                                          creationflags=0x00000010))
        except Exception:
            pass

    def place():
        for i, p in enumerate(procs):
            x, y = pos[i % 4]
            move_console_window(p.pid, x, y, qw, qh)

    root.after(800, place)
    t0 = time.time()

    def wait():
        alive = []
        for p in procs:
            try:
                if p.poll() is None:
                    alive.append(p)
            except Exception:
                pass
        if alive and time.time() - t0 < 26:
            root.after(400, wait)
            return
        for p in procs:
            try:
                if p.poll() is None:
                    p.kill()
            except Exception:
                pass
        done()

    root.after(1500, wait)


def fake_delete_screen(root, on_finish, on_abort=None):
    """Fake delete screen: calls on_finish when the bar completes, on_abort when closed early"""
    win = tk.Toplevel(root)
    try:
        win.overrideredirect(True)
        win.attributes("-topmost", True)
    except Exception:
        pass
    sw = root.winfo_screenwidth()
    sh = root.winfo_screenheight()
    win.geometry("%dx%d+0+0" % (sw, sh))
    win.configure(bg="#000000")

    tk.Label(win, text="Deleting  C:\\Windows\\System32", font=("Segoe UI", 20, "bold"),
             bg="#000000", fg="#ff3b30").pack(pady=(34, 4))
    tk.Label(win, text="Do not turn off the power", font=("Segoe UI", 10),
             bg="#000000", fg="#888888").pack()
    txt = tk.Text(win, bg="#000000", fg="#b9c6d2", font=("Consolas", 10),
                 relief="flat", bd=0, height=18)
    txt.pack(fill="both", expand=True, padx=60, pady=(10, 6))
    bar_bg = tk.Frame(win, bg="#242424", height=16)
    bar_bg.pack(fill="x", padx=60)
    bar = tk.Frame(bar_bg, bg="#ff3b30", height=16)
    bar.place(x=0, y=0, relheight=1, relwidth=0)
    lab = tk.Label(win, text="0%", font=("Segoe UI", 13, "bold"),
                   bg="#000000", fg="#ffffff")
    lab.pack(pady=8)
    tk.Label(win, text="(this is fake, no file is deleted · press ESC or Enter to close)",
             font=("Segoe UI", 9), bg="#000000", fg="#555555").pack(pady=(0, 24))

    st = {"p": 0.0, "stop": False}

    names = ["ntoskrnl.exe", "hal.dll", "win32k.sys", "ntdll.dll", "kernel32.dll",
             "user32.dll", "gdi32.dll", "advapi32.dll", "shell32.dll", "csrss.exe",
             "smss.exe", "lsass.exe", "services.exe", "winlogon.exe", "explorer.exe"]

    def tick():
        if st["stop"]:
            return
        st["p"] += random.uniform(0.004, 0.014)
        if st["p"] > 1:
            st["p"] = 1.0
        for _ in range(random.randint(2, 5)):
            sub = random.choice(["drivers", "config", "catroot", "spool", "wbem"])
            nm = random.choice(names)
            txt.insert("end", "Deleting %s\\%s\\%s  OK\n" % (
                random.choice(["C:\\Windows\\System32", "C:\\Windows\\SysWOW64",
                               "C:\\Windows\\winsxs"]), sub, nm))
        txt.see("end")
        try:
            bar.place_configure(relwidth=st["p"])
        except Exception:
            pass
        lab.config(text="%d%%" % int(st["p"] * 100))
        if st["p"] >= 1.0:
            root.after(700, finish)
            return
        win.after(random.randint(50, 110), tick)

    def close_now():
        st["stop"] = True
        try:
            win.destroy()
        except Exception:
            pass
        set_status("Fake delete aborted · nothing happened")
        if on_abort is not None:
            on_abort()

    def finish():
        st["stop"] = True
        try:
            win.destroy()
        except Exception:
            pass
        on_finish()

    for seq in ("<Escape>", "<Return>", "<KP_Enter>"):
        win.bind(seq, lambda e: close_now())
    win.protocol("WM_DELETE_WINDOW", close_now)
    tick()


def do_reboot():
    """Actually restart: 5 seconds of grace, and shutdown /a takes it back"""
    try:
        subprocess.Popen([sys_exe("shutdown.exe"), "/r", "/t", "5",
                          "/c", "67 Toolbox: simulated delete finished, the system is restarting"])
    except Exception:
        try:
            os.system("shutdown /r /t 5")
        except Exception:
            pass


def reboot_countdown(root):
    """The last 5 seconds before the restart, where ESC can cancel it"""
    win = tk.Toplevel(root)
    try:
        win.overrideredirect(True)
        win.attributes("-topmost", True)
    except Exception:
        pass
    sw = root.winfo_screenwidth()
    sh = root.winfo_screenheight()
    win.geometry("%dx%d+0+0" % (sw, sh))
    win.configure(bg="#000000")
    box = tk.Frame(win, bg="#000000")
    box.place(relx=0.5, rely=0.45, anchor="center")
    tk.Label(box, text="Restarting in", font=("Segoe UI", 20), bg="#000000",
             fg="#ffffff").pack()
    num = tk.Label(box, text="5", font=("Segoe UI", 72, "bold"), bg="#000000",
                   fg="#ff3b30")
    num.pack(pady=6)
    tk.Label(box, text="seconds · press ESC to cancel (cancelling really stops it)",
             font=("Segoe UI", 11), bg="#000000", fg="#888888").pack()
    st = {"n": 5, "off": False}

    def cancel():
        st["off"] = True
        try:
            win.destroy()
        except Exception:
            pass
        set_status("Restart cancelled · the computer will not restart")

    def step():
        if st["off"]:
            return
        st["n"] -= 1
        if st["n"] <= 0:
            try:
                win.destroy()
            except Exception:
                pass
            do_reboot()
            return
        num.config(text=str(st["n"]))
        root.after(1000, step)

    win.bind("<Escape>", lambda e: cancel())
    win.bind("<Return>", lambda e: cancel())
    win.bind("<KP_Enter>", lambda e: cancel())
    win.protocol("WM_DELETE_WINDOW", cancel)
    root.after(1000, step)


# ===== Confirm box with a "do not show again" checkbox =====
# Only repeated reminders get the checkbox; boxes carrying key information (install notes, quitting with work left) do not
WARN_DEFS = {
    "mem": "Memory cleanup (forcibly closing high-memory processes)",
    "user": "User split (creating 3 local accounts)",
    "disk": "Creating fake drive shortcuts",
    "temp": "Cleaning Temp and the Recycle Bin",
    "game": "Waiting hint on the first game launch",
    "url": "Website jump warning",
}


def cfg_get(key, default=""):
    cfg = CONFIG.get("cfg")
    if cfg is None:
        return default
    try:
        return cfg.get("Settings", key, fallback=default)
    except Exception:
        return default


def cfg_set(key, value):
    cfg = CONFIG.get("cfg")
    path = CONFIG.get("file")
    if cfg is None:
        return
    try:
        if not cfg.has_section("Settings"):
            cfg.add_section("Settings")
        cfg.set("Settings", key, str(value))
        if path:
            with open(path, "w", encoding="utf-8") as f:
                cfg.write(f)
    except Exception:
        pass


def warn_hidden(key):
    return cfg_get("skip_" + key, "no") == "yes"


def set_warn_hidden(key, hidden=True):
    cfg_set("skip_" + key, "yes" if hidden else "no")


def warn_hidden_list():
    return [k for k in WARN_DEFS if warn_hidden(k)]


def ask_warn(title, msg, key=None, danger=True, yes="Continue", no="Cancel",
             parent=None, skip_tip=None):
    """Custom confirm box with a "do not show again" checkbox. Returns True to continue.
    An empty key hides the checkbox (for boxes that must be confirmed every time)."""
    if key and warn_hidden(key):
        return True
    if parent is None:
        parent = root_window()
    try:
        dlg = tk.Toplevel(parent) if parent is not None else tk.Toplevel()
    except Exception:
        return messagebox.askyesno(title, msg)

    th = THEMES[THEME["cur"]]
    res = {"ok": False}
    dlg.title(title)
    dlg.configure(bg=th["win"])
    dlg.resizable(False, False)
    try:
        if parent is not None and parent.winfo_viewable():
            dlg.transient(parent)
    except Exception:
        pass

    body = tk.Frame(dlg, bg=th["win"])
    body.pack(fill="both", expand=True, padx=20, pady=(16, 6))
    tk.Label(body, text=msg, font=("Segoe UI", 10), justify="left", wraplength=420,
             bg=th["win"], fg=th["text"]).pack(anchor="w")

    skip_var = tk.BooleanVar(value=False)
    if key:
        tk.Checkbutton(body, text="Do not show this reminder again (Settings > Restore Hidden Warnings)",
                       variable=skip_var, bg=th["win"], fg=th["dim"],
                       activebackground=th["win"], activeforeground=th["text"],
                       selectcolor=th["panel"], font=("Segoe UI", 9),
                       anchor="w", cursor="hand2").pack(fill="x", pady=(12, 0))

    row = tk.Frame(dlg, bg=th["win"])
    row.pack(fill="x", padx=20, pady=(6, 16))

    def close(ok):
        res["ok"] = ok
        hid = False
        if ok and key and skip_var.get():
            set_warn_hidden(key, True)
            hid = True
        try:
            dlg.grab_release()
        except Exception:
            pass
        dlg.destroy()
        if hid and skip_tip:          # close the box first, then explain the scope separately
            try:
                messagebox.showinfo("Reminder hidden", skip_tip, parent=parent)
            except Exception:
                pass

    bg_yes = "#c62828" if danger else th["nav_cur"]
    btn_yes = tk.Button(row, text=yes, command=lambda: close(True), width=10,
                        font=("Segoe UI", 10, "bold"), bg=bg_yes, fg="#ffffff",
                        activebackground=bg_yes, activeforeground="#ffffff",
                        relief="flat", cursor="hand2")
    btn_yes.pack(side="right")
    btn_no = tk.Button(row, text=no, command=lambda: close(False), width=10,
                       font=("Segoe UI", 10), bg=th["btn"], fg=th["btn_fg"],
                       activebackground=th["nav"], activeforeground=th["nav_fg"],
                       relief="flat", cursor="hand2")
    btn_no.pack(side="right", padx=(0, 8))

    dlg.bind("<Return>", lambda e: close(True))
    dlg.bind("<Escape>", lambda e: close(False))
    dlg.protocol("WM_DELETE_WINDOW", lambda: close(False))

    dlg.update_idletasks()
    w, h = dlg.winfo_width(), dlg.winfo_height()
    try:
        pw, ph = parent.winfo_width(), parent.winfo_height()
        px, py = parent.winfo_rootx(), parent.winfo_rooty()
    except Exception:
        pw = ph = 0
        px = py = 0
    if pw > 1 and ph > 1:
        x = px + (pw - w) // 2
        y = py + (ph - h) // 3
    else:
        x = (dlg.winfo_screenwidth() - w) // 2
        y = (dlg.winfo_screenheight() - h) // 3
    dlg.geometry("+%d+%d" % (max(0, x), max(0, y)))

    try:
        dlg.grab_set()
        dlg.lift()
        (btn_no if danger else btn_yes).focus_set()
        dlg.focus_force()
        dlg.wait_window()
    except Exception:
        pass
    return res["ok"]


def restore_warns():
    """One-click restore in Settings: bring back every reminder hidden by the 'do not show again' option."""
    hidden = warn_hidden_list()
    if not hidden:
        messagebox.showinfo("Reminder settings", "Nothing is hidden right now, every warning will show again.")
        return
    names = "\n".join("· " + WARN_DEFS[k] for k in hidden)
    if not messagebox.askyesno("Restore reminders",
                               "These reminders are muted right now:\n\n%s\n\nRestore all of them so they appear every time again?" % names):
        return
    for k in hidden:
        set_warn_hidden(k, False)
    set_status("Restored %d hidden reminders" % len(hidden))
    messagebox.showinfo("Restored", "Restored %d reminders, they will pop up again next time." % len(hidden))


def run_game(folder_name, exe_name, title):
    path = os.path.join(EXE_DIR, "Games", folder_name, exe_name)
    if not os.path.exists(path):
        set_status("Missing file: " + path)
        messagebox.showwarning("Missing",
                               "%s not found\n\nIt belongs at:\nGames\\%s\\%s\n\n"
                               "Check the folder name and whether the exe was renamed to %s.exe.exe"
                               % (exe_name, folder_name, exe_name, exe_name.rsplit(".", 1)[0]))
        return
    if not ask_warn("Launch",
                    "Launch %s?\n\nThe first run loads game assets and can take 1-3 minutes,\n"
                    "so no window for a while is normal. Do not click twice." % title,
                    key="game", danger=False, yes="Launch"):
        return
    try:
        subprocess.Popen([path], cwd=os.path.dirname(path))
        set_status("Launched: " + title + " (the first load may be slow)")
        flash_tip(root_window(), "Launching: %s\n\nThe first load can take 1-3 minutes, please be patient.\n"
                                 "Do not click again until a new window shows on the taskbar." % title, 9000)
    except OSError as e:
        set_status("Launch failed: " + title)
        messagebox.showerror("Launch failed",
                             "%s could not start:\n%s\n\n"
                             "Common causes:\n"
                             "1. The file is broken or not really an exe (a bat renamed to exe)\n"
                             "2. A missing runtime (.NET 4.8 / VC++ / DirectX 9)\n"
                             "3. Blocked by antivirus: add it to the trusted list\n"
                             "4. The path is too deep or contains odd characters" % (title, e))
    except Exception as e:
        set_status("Launch failed: " + title)
        messagebox.showerror("Launch failed", "%s could not start:\n%s" % (title, e))


def run_pack(exe_name, title, hint=""):
    path = os.path.join(EXE_DIR, "Packs", exe_name)
    msg = "Run %s?" % title
    if hint:
        msg += "\n\n" + hint
    if not messagebox.askyesno("Confirm", msg):
        return
    if not os.path.exists(path):
        set_status("Missing file: " + path)
        messagebox.showwarning("Missing",
                               "%s not found\n\nIt belongs at:\nPacks\\%s" % (exe_name, exe_name))
        return
    try:
        # Run with the working directory set to Packs: some installers look for files next to the current directory
        if path.lower().endswith(('.bat', '.cmd')):
            # No string building and no shell, so & or quotes in a path are harmless
            subprocess.Popen([sys_exe("cmd.exe"), "/c", path],
                             cwd=os.path.dirname(path))
        else:
            subprocess.Popen([path], cwd=os.path.dirname(path))
        set_status("Running: " + title)
        flash_tip(root_window(), "Running: %s\n\nThe installer pops up by itself, just follow its prompts."
                                 "\nIf nothing happens for half a minute, antivirus probably blocked it." % title, 8000)
    except OSError as e:
        messagebox.showerror("Launch failed",
                             "%s could not start:\n%s\n\n"
                             "Common causes:\n"
                             "1. The file is broken or not really an exe (a bat renamed)\n"
                             "2. A missing runtime (.NET / VC++)\n"
                             "3. Blocked by a security tool" % (title, e))
    except Exception as e:
        messagebox.showerror("Launch failed", "%s could not start:\n%s" % (title, e))


GITHUB_URL = "https://github.com/cgj9"


def detect_windows_version():
    """Detect the OS version, returning (is Windows 7 family, readable description)"""
    try:
        v = sys.getwindowsversion()
    except Exception:
        return False, "unrecognized (not a Windows system)"
    major, minor, build = v.major, v.minor, v.build
    sp = (getattr(v, "service_pack", "") or "").strip()
    names = {(5, 0): "Windows 2000",
             (5, 1): "Windows XP",
             (5, 2): "Windows XP x64 / Server 2003",
             (6, 0): "Windows Vista / Server 2008",
             (6, 1): "Windows 7 / Server 2008 R2",
             (6, 2): "Windows 8 / Server 2012",
             (6, 3): "Windows 8.1 / Server 2012 R2"}
    if (major, minor) == (10, 0):
        name = "Windows 11" if build >= 22000 else "Windows 10"
    else:
        name = names.get((major, minor), "Unknown system")
    arch = os.environ.get("PROCESSOR_ARCHITEW6432") or os.environ.get("PROCESSOR_ARCHITECTURE", "")
    bits = "64-bit" if arch.endswith("64") else "32-bit"
    text = "%s (%d.%d.%d%s, %s)" % (name, major, minor, build,
                                    (" " + sp) if sp else "", bits)
    return (major == 6 and minor == 1), text


_ROOT = None      # filled in by create_gui so module-level functions can reach the window


def open_url(url, title="Open page"):
    """Open a URL in the default browser; on total failure hand the address to the user"""
    last = None
    # Put the address on the clipboard first, so a paste works if the browser never opens
    if _ROOT is not None:
        try:
            _ROOT.clipboard_clear()
            _ROOT.clipboard_append(url)
        except Exception:
            pass
    if os.name == "nt":
        try:
            os.startfile(url)      # goes through the file association, like double-clicking the URL in Explorer
            set_status("Opened in the browser: " + url)
            return True
        except Exception as e:
            last = e
    try:
        import webbrowser
        if webbrowser.open(url, new=2):
            set_status("Opened in the browser: " + url)
            return True
        last = "webbrowser reported no success"
    except Exception as e:
        last = e
    try:
        # Last resort: cmd start, which tolerates & in the path
        subprocess.Popen([sys_exe("cmd.exe"), "/c", "start", "", url])
        set_status("Opened in the browser: " + url)
        return True
    except Exception as e:
        last = e
    set_status("Open failed: " + url)
    messagebox.showerror(title,
                         "The browser did not open it:\n%s\n\n"
                         "The address is on your clipboard, paste it into the browser address bar:\n%s\n\n"
                         "Common causes:\n"
                         "1. No default browser is set\n"
                         "2. The browser is broken or a security tool blocked it" % (last, url))
    return False


def open_github():
    return open_url(GITHUB_URL, "Open GitHub")


def open_tool(cmd, title):
    """Open system components by absolute path, .msc and .cpl through their native entries"""
    sysroot = os.environ.get("SystemRoot", "C:\\Windows")
    sys32 = os.path.join(sysroot, "System32")

    table = {
        "cmd": os.path.join(sys32, "cmd.exe"),
        "powershell": os.path.join(sys32, "WindowsPowerShell", "v1.0", "powershell.exe"),
        "osk": os.path.join(sys32, "osk.exe"),
        "mstsc": os.path.join(sys32, "mstsc.exe"),
        "regedit": os.path.join(sysroot, "regedit.exe"),
        "dxdiag": os.path.join(sys32, "dxdiag.exe"),
        "control.exe": os.path.join(sys32, "control.exe"),
        "sysdm.cpl": os.path.join(sys32, "sysdm.cpl"),
        "eventvwr.msc": os.path.join(sys32, "eventvwr.msc"),
    }
    low = cmd.lower()
    path = table.get(low, cmd)

    if os.path.isabs(path) and not os.path.exists(path):
        set_status("Missing component: " + path)
        messagebox.showwarning("Missing component",
                               "Not found:\n%s\n\n"
                               "Your system may be trimmed and this component removed.\n"
                               "This is not the toolbox: only a reinstall or an original image brings it back." % path)
        return

    try:
        if low.endswith(".msc"):
            mmc = os.path.join(sys32, "mmc.exe")
            if not os.path.exists(mmc):
                raise OSError("mmc.exe not found")
            subprocess.Popen([mmc, path])
        elif low.endswith(".cpl"):
            rundll = os.path.join(sys32, "rundll32.exe")
            subprocess.Popen([rundll, "shell32.dll,Control_RunDLL", path])
        elif low in ("cmd", "powershell"):
            # A GUI build (-w) has no console, so create one explicitly
            subprocess.Popen([path], cwd=sys32, creationflags=0x00000010)
        else:
            subprocess.Popen([path], cwd=os.path.dirname(path))
        set_status("Opened: " + title)
    except Exception as e:
        set_status("Open failed: " + title)
        messagebox.showerror("Open failed",
                             "%s will not open:\n%s\n\n"
                             "Possible causes:\n"
                             "1. The trimmed system removed this component\n"
                             "2. Blocked by antivirus\n"
                             "3. A system file is damaged" % (title, e))


EULA_TEXT = """[ 67 Toolbox End User License Agreement, Risk Notice and Disclaimer ]
Document version: V1.0
Effective date: 2024 (from the day you download, install or use this software)

[ Part 1: Extremely high risk warnings (read every word) ]
1. [Severe warning for photosensitive epilepsy and cardiovascular disease]: the Cool Effects and Pranks modules contain screen flashing and high-frequency color changes. They produce very strong full-screen high-frequency flashing. If you or anyone watching has photosensitive epilepsy, heart disease, high blood pressure, is pregnant or elderly, or has any neurological or cardiovascular condition, you must NOT use or watch any effect in this software. The developer (hereafter "the developer") accepts no legal or medical liability for discomfort, seizures, fainting or any injury caused by ignoring this warning.
2. [System-level damage and data loss risk]: this software requests very high system privileges (administrator UAC elevation).
   - Memory cleanup forcibly ends high-memory background processes and can instantly lose unsaved documents, code or chat logs.
   - Junk cleanup permanently deletes temp files and empties the Recycle Bin; deleted data cannot be recovered by ordinary means.
   - Patches and runtimes are built for Windows 7; forcing them on Windows 10/11 can cause a BSOD, endless reboots or a dead installation.
   - Pranks modify the registry, create local users and drop many junk files on the desktop, which can break accounts or trip antivirus software.
   Back up important data before you start. The developer pays no compensation for data loss, system crashes or hardware damage of any kind.
3. [Never use this on public or unauthorized devices]: the pranks and system-modifying features must not be used in school labs, internet cafes, company office PCs, someone else's private computer or on servers. Using them on a shared computer can violate the Cybersecurity Law or the Public Security Administration Punishments Law of the PRC. Any disciplinary action, administrative penalty or legal dispute caused by such use is borne entirely by the user; the developer has no knowledge of it and accepts no joint liability.

[ Part 2: End User License Agreement (EULA) ]
Important: this agreement is between you ("the user") and the developer (cgj) regarding 67 Toolbox ("the software"). Downloading, installing, copying or using it means you fully understand and accept every term below.
1. [License grant]: the developer grants you a personal, non-exclusive, non-transferable, royalty-free limited license to install and use the software on your own devices. You may not use it for commercial profit (selling, renting, bundling for sale). You may not reverse engineer, decompile, disassemble or otherwise try to obtain the source code. You may not remove or alter any copyright notice.
2. [Acceptable use]: you agree to use the software only for lawful personal study and entertainment. You must not use it to harm network security, break into other computer systems, steal private data, commit fraud or spread malicious code.
3. [As is, no warranty]: the software is provided "AS IS" and "AS AVAILABLE". The developer disclaims all express or implied warranties, including merchantability, fitness for a particular purpose, freedom from viruses, uninterrupted operation and non-infringement, and does not promise it runs perfectly on every machine or system.
4. [Limitation of liability]: to the fullest extent permitted by law the developer is not liable, whether in contract, tort, negligence or any other theory, for any direct, indirect, incidental, special, punitive or consequential damage (including lost profit, lost data, system damage, hardware damage, business interruption, a bricked device or a banned account) arising from use of or inability to use the software.
5. [Third-party software]: the software can launch external tools (runtimes, games and so on) that remain under their own licenses. The developer makes no promise about their legality, safety or availability, and you bear every consequence of using them.
6. [Changes and final interpretation]: the developer may change this notice and agreement at any time without prior notice; a change takes effect as soon as it ships inside the software, and the developer keeps the right of final interpretation.
7. [Governing law]: formation, performance, interpretation and dispute resolution follow the laws of the People's Republic of China. Disputes should first be settled by friendly negotiation; otherwise you agree to litigate in a competent court where the developer resides.

If you disagree with any term, stop using the software and remove it completely from your device. Continuing to use it means you accept all of the terms above without condition.

Thanks for using 67 Toolbox. Enjoy it!"""


def show_agreement(root, on_agree):
    """First launch: read the EULA, tick the box to enter. Returning False means the user declined."""
    state = {"ok": False}
    win = tk.Toplevel(root)
    win.title("EULA · 67 Toolbox")
    win.geometry("780x660")
    win.configure(bg="#1e1e1e")
    # root is withdrawn here and transient makes the window invisible on some Win7 builds
    try:
        if root is not None and root.winfo_viewable():
            win.transient(root)
    except Exception:
        pass
    win.resizable(False, False)
    win.grab_set()

    tk.Label(win, text="67 Toolbox EULA, Risk Notice and Disclaimer",
             font=("Segoe UI", 14, "bold"), bg="#1e1e1e", fg="#ff4444").pack(pady=(12, 2))
    tk.Label(win, text="Read this agreement first. Without ticking the box you cannot enter.",
             font=("Segoe UI", 9), bg="#1e1e1e", fg="#999999").pack(pady=(0, 8))

    box = tk.Frame(win, bg="#2b2b2b")
    box.pack(fill="both", expand=True, padx=16, pady=(0, 8))
    t = scrolledtext.ScrolledText(box, bg="#151515", fg="#bbbbbb", font=("Segoe UI", 9),
                                  wrap="word", relief="flat", padx=10, pady=8)
    t.pack(fill="both", expand=True, padx=6, pady=6)
    t.insert("1.0", EULA_ZH)
    t.config(state="disabled")

    bar = tk.Frame(win, bg="#1e1e1e")
    bar.pack(fill="x", padx=16, pady=(0, 6))
    hint = tk.Label(bar, text="Scroll to the end before ticking", font=("Segoe UI", 9),
                    bg="#1e1e1e", fg="#ffaa00")
    hint.pack(side="left")

    var = tk.BooleanVar(value=False)
    ok_btn = tk.Button(win, text="I have read and agree, enter", font=("Segoe UI", 12, "bold"),
                       bg="#005500", fg="white", relief="flat", height=2, state="disabled",
                       disabledforeground="#666666")

    def on_toggle():
        ok_btn.config(state="normal" if var.get() else "disabled")

    def check_scrolled(event=None):
        try:
            # Swap the hint only once scrolled to the end (one line of slack)
            pos = t.yview()
            if pos[1] >= 0.995:
                hint.config(text="End reached, you can tick now", fg="#00cc66")
        except Exception:
            pass

    t.bind("<MouseWheel>", check_scrolled)
    t.bind("<ButtonRelease-1>", check_scrolled)
    t.bind("<KeyRelease>", check_scrolled)
    t.bind("<Configure>", check_scrolled)

    chk = tk.Checkbutton(win, text="I have read and agree to all terms (photosensitive and data loss risks included)",
                         variable=var, command=on_toggle, font=("Segoe UI", 10),
                         bg="#1e1e1e", fg="white", selectcolor="#333333",
                         activebackground="#1e1e1e", activeforeground="white",
                         anchor="w", padx=14)
    chk.pack(fill="x", padx=16, pady=(0, 8))

    def agree():
        if not var.get():
            return
        state["ok"] = True
        win.destroy()
        on_agree()

    def refuse():
        win.destroy()
        try:
            root.destroy()
        except Exception:
            pass

    ok_btn.config(command=agree)
    ok_btn.pack(fill="x", padx=30, pady=(0, 6))
    tk.Button(win, text="Decline and quit", font=("Segoe UI", 9), bg="#3a3a3a", fg="#cccccc",
              relief="flat", command=refuse).pack(pady=(0, 14))
    win.protocol("WM_DELETE_WINDOW", refuse)
    win.update_idletasks()
    win.lift()
    win.focus_force()
    # This must block until the user answers: returning at once makes create_gui return early,
    # and the window flashes out together with the process
    try:
        win.wait_window()
    except Exception:
        pass
    return state




# ==========================================================
#  Credits: fullscreen movie credits, looping scroll, Enter closes
# ==========================================================
CREDITS = [
    ("Author", "cgj9"),
    ("", ""),
    ("Partner", "Qin Shichen"),
    ("", ""),
    ("Partner", "Luo Ziming"),
    ("", ""),
    ("Partner", "Wang Zongbaopi"),
]


def show_credits():
    win = tk.Toplevel()
    win.title("Credits")
    win.configure(bg="#000000")
    try:
        win.attributes("-fullscreen", True)
        win.attributes("-topmost", True)
    except Exception:
        win.geometry("1366x768")

    cv = tk.Canvas(win, bg="#000000", highlightthickness=0, bd=0)
    cv.pack(fill="both", expand=True)

    hint = tk.Label(win, text="Credits        press Enter to close",
                    font=("Segoe UI", 15, "bold"), bg="#000000", fg="#00ff66")
    hint.place(relx=0.5, y=26, anchor="n")

    win.update_idletasks()
    W = win.winfo_screenwidth()
    H = win.winfo_screenheight()

    # One credit block: two blocks chained end to end loop seamlessly when one screen is not enough
    block_parts = []
    for role, name in CREDITS:
        if not role:
            block_parts.append("")
        else:
            block_parts.append("%s    %s" % (role, name))
    block = "\n\n".join(block_parts)

    font_credit = ("Segoe UI", 30, "bold")
    items = []
    for k in range(2):
        items.append(cv.create_text(W // 2, H + 400 + k * 900, text=block,
                                    font=font_credit, fill="#ffffff", justify="center"))

    # Measure the real block height so the recycle point is exact
    win.update_idletasks()
    bbox = cv.bbox(items[0])
    block_h = (bbox[3] - bbox[1]) if bbox else 600
    gap = 260
    step = block_h + gap

    cv.coords(items[0], W // 2, H + 60)
    cv.coords(items[1], W // 2, H + 60 + step)

    speed = [2.0]

    def close(event=None):
        try:
            win.destroy()
        except Exception:
            pass

    def tick():
        try:
            for it in items:
                cv.move(it, 0, -speed[0])
            for i in (0, 1):
                y = cv.coords(items[i])[1]
                if y < -block_h - 120:
                    other_y = cv.coords(items[1 - i])[1]
                    cv.coords(items[i], W // 2, other_y + step)
            win.after(40, tick)
        except Exception:
            pass

    win.bind("<Return>", close)
    win.bind("<KP_Enter>", close)
    win.bind("<Escape>", close)
    win.protocol("WM_DELETE_WINDOW", close)
    win.focus_force()
    tick()


# ==========================================================
#  Color presets (Appearance)
# ==========================================================
THEMES = {
    "Classic Black-Green": {"win": "#1e1e1e", "panel": "#2b2b2b", "btn": "#333333", "btn_fg": "#ffffff",
             "nav": "#444444", "nav_fg": "#ffffff", "nav_cur": "#00aa00", "accent": "#00ff00",
             "status_bg": "#151515", "status_fg": "#8adf8a", "dim": "#8a8a8a", "text": "#aaaaaa"},
    "Deep Blue": {"win": "#0b1622", "panel": "#16263a", "btn": "#22364f", "btn_fg": "#e6f0ff",
             "nav": "#2b4767", "nav_fg": "#e6f0ff", "nav_cur": "#1e88e5", "accent": "#4fc3f7",
             "status_bg": "#071018", "status_fg": "#4fc3f7", "dim": "#8fa8c0", "text": "#c3d4e6"},
    "Light Clean": {"win": "#eceff1", "panel": "#ffffff", "btn": "#dfe6ec", "btn_fg": "#102027",
             "nav": "#cfd8dc", "nav_fg": "#102027", "nav_cur": "#64b5f6", "accent": "#00796b",
             "status_bg": "#dde4e8", "status_fg": "#00695c", "dim": "#607d8b", "text": "#37474f"},
}
THEME = {"cur": "Classic Black-Green"}


def create_gui():
    global _ROOT
    root = tk.Tk()
    _ROOT = root
    root.geometry("700x690")

    def on_error(exc, val, tb):
        """Last resort: any unexpected exception is shown and logged, never swallowed"""
        log_crash("UI callback", exc, val, tb)
        detail = "".join(traceback.format_exception(exc, val, tb))
        messagebox.showerror("Program error",
                             "That action failed:\n%s\n\nDetails:\n%s" % (val, detail[-600:]))
    root.report_callback_exception = on_error

    appdata_dir = os.path.join(os.environ.get('APPDATA', EXE_DIR), "67toolbox")
    if not os.path.exists(appdata_dir):
        try:
            os.makedirs(appdata_dir)
        except Exception:
            pass
    config_file = os.path.join(appdata_dir, "config.ini")
    config = configparser.ConfigParser()
    CONFIG["cfg"] = config
    CONFIG["file"] = config_file

    # ===== Game list: built-in GAMES plus whatever the user added (stored in [Games] of config.ini) =====
    def load_added_games():
        out = []
        try:
            if config.has_section("Games"):
                for _, v in sorted(config.items("Games")):
                    parts = v.split("|")
                    if len(parts) == 3:
                        out.append((parts[0], parts[1], parts[2]))
        except Exception:
            pass
        return out

    def all_games():
        return list(GAMES) + load_added_games()

    def save_added_game(folder, exe, title):
        try:
            if not config.has_section("Games"):
                config.add_section("Games")
            n = 1
            while config.has_option("Games", "g%d" % n):
                n += 1
            config.set("Games", "g%d" % n, "%s|%s|%s" % (folder, exe, title))
            with open(config_file, "w", encoding='utf-8') as f:
                config.write(f)
            return True
        except Exception:
            return False

    def delete_saved_games(keys):
        """Remove the ticked entries from [Games] in config.ini, returning (saved, how many removed)"""
        try:
            added = load_added_games()
            keep = [t for t in added if ("%s|%s|%s" % t) not in keys]
            removed = len(added) - len(keep)
            if config.has_section("Games"):
                config.remove_section("Games")
            if keep:
                config.add_section("Games")
                for i, t in enumerate(keep, 1):
                    config.set("Games", "g%d" % i, "%s|%s|%s" % t)
            with open(config_file, "w", encoding='utf-8') as f:
                config.write(f)
            return True, removed
        except Exception:
            return False, 0

    def open_game_del():
        if not all_games():
            return
        ui["game_checked"] = []
        ui["game_del"] = True
        render()

    def exit_game_del():
        ui["game_del"] = False
        ui["game_checked"] = []
        render()

    def do_delete_games():
        keys = list(ui["game_checked"])
        if not keys:
            messagebox.showinfo("Nothing ticked", "Tick the games you want to remove first.")
            return
        names = [k.split("|")[2] for k in keys]
        if not messagebox.askyesno("Delete",
                                   "Remove these %d games from the list?\n\n%s\n\n"
                                   "This only changes the list; files inside Games are not deleted."
                                   % (len(keys), "\n".join(names))):
            return
        ok, removed = delete_saved_games(keys)
        if not ok:
            messagebox.showerror("Delete failed", "Cannot write the config file, the folder may be read-only.")
            return
        ui["game_del"] = False
        ui["game_checked"] = []
        set_status("Removed %d games from the list (files untouched)" % removed)
        render()
        if removed < len(keys):
            messagebox.showinfo(
                "One could not be removed",
                "%d of them are built into the GAMES table and cannot be removed from the UI,\n"
                "so edit the GAMES list at the top of the source to remove those." % (len(keys) - removed))

    def add_game():
        gdir = os.path.join(EXE_DIR, "Games")
        try:
            os.makedirs(gdir)
        except Exception:
            pass
        path = filedialog.askopenfilename(title="Choose the game program (.exe)",
                                          initialdir=gdir,
                                          filetypes=[("Programs", "*.exe"),
                                                     ("All files", "*.*")])
        if not path:
            return
        exe = os.path.basename(path)
        folder = os.path.dirname(os.path.abspath(path))
        base = os.path.abspath(gdir)
        inside = False
        try:
            inside = os.path.normcase(os.path.commonpath([folder, base])) == os.path.normcase(base)
        except Exception:
            inside = False
        if not inside:
            messagebox.showwarning("Wrong location",
                                   "This program is not inside the Games folder.\n\n"
                                   "Put the whole game folder into:\n%s\n\n"
                                   "then click Add Game again and pick its exe.\n\n"
                                   "Note: moving the exe alone will not work, the game needs the files beside it."
                                   % base)
            return
        rel_folder = "." if os.path.normcase(folder) == os.path.normcase(base) \
            else os.path.relpath(folder, base)
        title = os.path.splitext(exe)[0]
        for f, e, _t in all_games():
            if os.path.normcase(f) == os.path.normcase(rel_folder) and \
               os.path.normcase(e) == os.path.normcase(exe):
                messagebox.showinfo("Already there", "\"%s\" is already in the list." % title)
                return
        if not save_added_game(rel_folder, exe, title):
            messagebox.showerror("Save failed", "Cannot write the config file, the folder may be read-only.")
            return
        set_status("Game added: " + title)
        render()


    is_first_run = True
    if os.path.exists(config_file):
        try:
            config.read(config_file, encoding='utf-8')
            if config.get("Settings", "agreed_disclaimer", fallback="no") == "yes":
                is_first_run = False
            saved_theme = config.get("Settings", "theme", fallback="Classic Black-Green")
            if saved_theme in THEMES:
                THEME["cur"] = saved_theme
        except Exception:
            pass

    root.title("67 Toolbox v" + VERSION)
    root.configure(bg=THEMES[THEME["cur"]]["win"])

    def safe_exit():
        if messagebox.askyesno("Quit safely", "Quit now? Make sure no install is still running!"):
            root.destroy()
    root.protocol("WM_DELETE_WINDOW", safe_exit)

    status_var = tk.StringVar(value="Ready · a slow first start (5-15s) is normal, please wait")
    STATUS["var"] = status_var
    ui = {"page": "PC Tools", "sub": None, "game_del": False, "game_checked": []}
    PAGES = ["PC Tools", "PC Software", "Cool Effects", "Pranks", "Games", "Websites", "Settings"]

    def set_theme(name):
        if name not in THEMES:
            return
        THEME["cur"] = name
        try:
            if not config.has_section("Settings"):
                config.add_section("Settings")
            config.set("Settings", "theme", name)
            with open(config_file, "w", encoding='utf-8') as f:
                config.write(f)
        except Exception:
            pass
        build_ui()
        ui["page"] = "Settings"
        ui["sub"] = "Appearance"
        render()
        flash_tip(root, "Switched to the \"%s\" theme" % name, 3500)

    def build_ui():
        """Rebuild the whole shell with the current theme (a redraw avoids leftover colors)"""
        for w in root.winfo_children():
            w.destroy()
        th = THEMES[THEME["cur"]]
        root.configure(bg=th["win"])

        nav_frame = tk.Frame(root, bg=th["win"])
        nav_frame.pack(fill="x", padx=16, pady=5)

        status_bar = tk.Label(root, textvariable=status_var, font=("Segoe UI", 9),
                              bg=th["status_bg"], fg=th["status_fg"], anchor="w", padx=10,
                              height=2, justify="left", wraplength=660)
        status_bar.pack(side="bottom", fill="x")

        tk.Button(root, text="Quit", font=("Segoe UI", 12, "bold"), bg="#8b0000",
                  fg="white", relief="flat", command=safe_exit).pack(side="bottom", pady=12)

        content_frame = tk.Frame(root, bg=th["panel"])
        content_frame.pack(fill="both", expand=True, padx=16, pady=10)
        content_holder, _c_canvas, content_relayout = make_scroll_holder(
            content_frame, th["panel"])
        ui["scroll_relayout"] = content_relayout
        ui["scroll_canvas"] = _c_canvas

        def goto(cat):
            ui["page"] = cat
            ui["sub"] = None
            render()

        # Each tab is a button plus an indicator bar; the bar turns red and follows the current page
        ui["nav_cells"] = []
        for cat in PAGES:
            cur = (cat == ui["page"])
            cell = tk.Frame(nav_frame, bg=th["win"])
            cell.pack(side="left", padx=3, expand=True, fill="x")
            btn = tk.Button(cell, text=cat, font=("Segoe UI", 10, "bold"),
                            bg=(th["nav_cur"] if cur else th["nav"]),
                            fg=th["nav_fg"], relief="flat", width=9,
                            cursor="hand2", command=lambda c=cat: goto(c))
            btn.pack(fill="x")
            bar = tk.Frame(cell, height=NAV_BAR_H,
                           bg=(NAV_BAR if cur else th["win"]))
            bar.pack(fill="x")
            ui["nav_cells"].append((cat, btn, bar))

        ui["nav_frame"] = nav_frame
        ui["content"] = content_holder
        render()

    def refresh_nav():
        """Recolor only the nav buttons and move the red bar under the current page"""
        th = THEMES[THEME["cur"]]
        for cat, btn, bar in ui.get("nav_cells") or []:
            try:
                btn.config(bg=(th["nav_cur"] if cat == ui["page"] else th["nav"]),
                           fg=th["nav_fg"])
                bar.config(bg=(NAV_BAR if cat == ui["page"] else th["win"]))
            except Exception:
                pass

    def clear():
        for w in ui["content"].winfo_children():
            w.destroy()

    def head(title, sub_title=None):
        th = THEMES[THEME["cur"]]
        bar = tk.Frame(ui["content"], bg=th["panel"])
        bar.pack(fill="x", pady=(2, 2))
        tk.Label(bar, text="[%s]" % title, font=("Segoe UI", 16, "bold"),
                 fg=th["accent"], bg=th["panel"]).pack(side="left", padx=8)
        if sub_title:
            tk.Button(bar, text="← Back to Settings", font=("Segoe UI", 9), bg=th["btn"],
                      fg=th["btn_fg"], relief="flat",
                      command=lambda: (ui.update(sub=None), render())).pack(side="right", padx=8)
            tk.Label(ui["content"], text=sub_title, font=("Segoe UI", 10),
                     fg=th["dim"], bg=th["panel"]).pack(pady=(0, 6))

    def make_scroll_holder(parent, bg):
        """Shared scrolling container: a vertical bar appears only when content overflows, and the wheel works only inside"""
        canvas = tk.Canvas(parent, bg=bg, highlightthickness=0, bd=0)
        vsb = tk.Scrollbar(parent, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=vsb.set)
        canvas.pack(side="left", fill="both", expand=True)
        holder = tk.Frame(canvas, bg=bg)
        win = canvas.create_window((0, 0), window=holder, anchor="nw")
        state = {"shown": False}

        def relayout(_e=None):
            try:
                w = canvas.winfo_width()
                canvas.itemconfigure(win, width=w)
                canvas.configure(scrollregion=(0, 0, w, holder.winfo_reqheight()))
                need = holder.winfo_reqheight() > (canvas.winfo_height() + 2)
            except Exception:
                return
            if need and not state["shown"]:
                vsb.pack(side="right", fill="y")
                state["shown"] = True
            elif not need and state["shown"]:
                vsb.pack_forget()
                state["shown"] = False
                canvas.yview_moveto(0)

        def wheel(e):
            try:
                if not str(e.widget).startswith(str(canvas)):
                    return          # the wheel is over another window, not ours
                if e.widget.winfo_class() in ("Text", "Scrollbar", "Listbox"):
                    return          # text boxes and scrollbars handle their own wheel, do not double scroll
                if holder.winfo_reqheight() <= canvas.winfo_height():
                    return
                canvas.yview_scroll(-2 if getattr(e, "delta", 0) > 0 else 2, "units")
            except Exception:
                pass

        holder.bind("<Configure>", relayout)
        canvas.bind("<Configure>", relayout)
        canvas.bind("<MouseWheel>", wheel)
        canvas.bind_all("<MouseWheel>", wheel)     # scrolls even with the pointer over a button
        canvas.bind("<Button-4>", lambda e: canvas.yview_scroll(-2, "units"))
        canvas.bind("<Button-5>", lambda e: canvas.yview_scroll(2, "units"))
        return holder, canvas, relayout

    def go_site(name, url, desc):
        """Clicking a site: ask first and explain what it is; supports \"do not show again\""""
        if not ask_warn("Go to website",
                        "Open \"%s\"?\n\n%s\n\n%s" % (name, desc, url),
                        key="url", danger=False, yes="Go",
                        skip_tip="Every website confirmation in this tab will be hidden.\n\n"
                                 "Any site will then open straight away without asking.\n\n"
                                 "To restore: Settings > 7. Restore Hidden Warnings"):
            return
        open_url(url, name)

    def _scroll_by(step):
        cv = ui.get("scroll_canvas")
        if cv is None:
            return
        try:
            if ui["content"].winfo_reqheight() > cv.winfo_height():
                cv.yview_scroll(step * 2, "units")
        except Exception:
            pass

    def content_wheel(e):
        try:
            d = int(getattr(e, "delta", 0))
        except Exception:
            d = 0
        _scroll_by(-1 if d > 0 else 1)
        return "break"

    def bind_wheel_tree(w, handler):
        """Bind the wheel to every widget on the page: otherwise the wheel over a button does nothing"""
        try:
            w.bind("<MouseWheel>", handler, add="+")
            w.bind("<Button-4>", lambda e: (_scroll_by(-1), "break")[1], add="+")
            w.bind("<Button-5>", lambda e: (_scroll_by(1), "break")[1], add="+")
        except Exception:
            pass
        for c in w.winfo_children():
            bind_wheel_tree(c, handler)

    # ===== About page: repeat-click the version or the author to unlock =====
    def on_version_click():
        if cfg_get("dev_unlocked", "no") == "yes":
            flash_tip(root, "Developer Options is already inside Settings", 3000)
            return
        n = ui.get("v_click", 0) + 1
        ui["v_click"] = n
        if n < DEV_CLICKS:
            flash_tip(root, "Version · %d more clicks" % (DEV_CLICKS - n), 1500)
            return
        ui["v_click"] = 0
        cfg_set("dev_unlocked", "yes")
        messagebox.showinfo("Unlocked",
                            "Developer Options was added to Settings\n\nSettings > 8. Developer Options")
        if ui["page"] == "Settings" and not ui["sub"]:
            render()

    def on_author_click():
        if cfg_get("hidden_unlocked", "no") == "yes":
            flash_tip(root, "Hidden Mode is already inside Settings", 3000)
            return
        n = ui.get("a_click", 0) + 1
        ui["a_click"] = n
        if n < AUTHOR_CLICKS:
            flash_tip(root, "Author · %d more clicks" % (AUTHOR_CLICKS - n), 1500)
            return
        ui["a_click"] = 0
        pwd = simpledialog.askstring("Password check", "Enter the hidden mode password:",
                                     show="*", parent=root)
        if pwd is None:
            return
        if sha256_text(pwd.strip()) != HIDDEN_PWD_SHA:
            messagebox.showerror("Wrong password", "Wrong password, nothing was unlocked.")
            return
        cfg_set("hidden_unlocked", "yes")
        messagebox.showinfo("Unlocked", "Hidden Mode was added to Settings\n\nSettings > 9. Hidden Mode")
        if ui["page"] == "Settings" and not ui["sub"]:
            render()

    # ===== Developer options: source, debug, test =====
    def dev_open_source(src):
        if not src:
            messagebox.showwarning("No source file",
                                   "No .py file was found in the program folder.\n\n"
                                   "Put the source next to main.exe and try again.")
            return
        try:
            os.startfile(src)
            set_status("Opened the source: " + os.path.basename(src))
        except Exception as e:
            messagebox.showerror("Cannot open",
                                 "%s\n\nOpen this file in Notepad by hand:\n%s" % (e, src))

    def dev_open_python(src):
        if not src:
            messagebox.showwarning("No source file",
                                   "No .py file was found in the program folder.\n\n"
                                   "Put the source next to main.exe and try again.")
            return
        py = (shutil.which("pythonw") or shutil.which("python")
              or shutil.which("py"))
        if not py:
            messagebox.showerror("Python not installed",
                                 "Python was not found on this computer (or it is not on PATH).\n\n"
                                 "Debugging only works on a machine that has Python installed,\n"
                                 "so a copy handed to a classmate only shows this message.")
            return
        try:
            subprocess.Popen([py, "-m", "idlelib", src],
                             cwd=os.path.dirname(src) or EXE_DIR)
            set_status("Opened in IDLE: " + os.path.basename(src) + " (remember to save)")
        except Exception as e:
            messagebox.showerror("Cannot open IDLE",
                                 "%s\n\nYou can also right-click the source and open it in an editor." % e)

    def dev_restart():
        if not messagebox.askyesno("Test",
                                   "Make sure the code is saved in the editor first (Ctrl+S).\n\n"
                                   "The toolbox will close and start again with the new code.\n"
                                   "Any running install will be interrupted.\n\nRestart now?"):
            return
        restart_self(root)

    # ===== Hidden mode: delete system (full prank flow) =====
    def confirm_prank(name, fake_note, think_note):
        """Four confirmations: state it is fake, think twice, disclaimer, then typing I AGREE"""
        if not messagebox.askyesno(
                name,
                "Let us be clear: this is fake.\n\n" + fake_note + "\n\nTry it anyway?",
                parent=root):
            return False
        if not messagebox.askokcancel(
                "Think twice",
                think_note + "\n\nSave anything unsaved right now.\n\nKeep going?",
                icon="warning", parent=root):
            return False
        if not messagebox.askokcancel(
                "Disclaimer",
                "This effect is for fun only: no file is deleted or changed, "
                "no process is really ended, and the names and PIDs scrolling by are decoration.\n\n"
                "The fullscreen window hides everything else, so make sure your work is saved.\n"
                "You bear every consequence of this.\n\nAgree and continue?",
                parent=root):
            return False
        t = simpledialog.askstring("Final confirmation",
                                   "Type I AGREE to actually start:",
                                   parent=root)
        if t is None or t.strip() != "I AGREE":
            messagebox.showinfo("Cancelled", "Wrong input, nothing was started.")
            return False
        return True

    def fake_delete_flow():
        if not confirm_prank(
                "Delete system",
                "No system file is deleted and nothing breaks: it is a whole set of prank effects.",
                "The screen will look alarming:\n\n"
                "· images pop up all over the desktop, each for 5 seconds\n"
                "· a few music clips play\n"
                "· white message boxes fill the screen\n"
                "· four black windows scan disks at once\n"
                "· after the fake format screen the computer really does restart"):
            return
        run_fake_delete()

    def fake_upgrade_flow():
        if not confirm_prank(
                "System upgrade",
                "Nothing is installed and the machine never really shuts down, "
                "the whole thing is drawn, and ESC brings you back.",
                "This happens in order:\n\n"
                "· a Windows 3.1 setup appears, click Next all the way\n"
                "· fake shutdown, black screen, fake POST\n"
                "· a big Microsoft splash, then straight into a BSOD\n"
                "· garbage pours down the BSOD while the machine beeps\n\n"
                "ESC or Enter leaves at any point"):
            return
        fake_upgrade_screen(root)

    def fake_root_flow():
        if not confirm_prank(
                "One-click root",
                "No device is rooted, no file changes and no permission moves. "
                "It is a screen drawn to look like a shady phone app: it looks like elevation and does nothing.",
                "This happens in order:\n\n"
                "· a One-Click Root Master window appears, click START ROOT\n"
                "· it spins for 5 seconds and reports ROOT failed\n"
                "· a fullscreen fake system delete then runs through its list\n"
                "· the screen then clears and two lines bounce around it\n"
                "· ESC or Enter opens a password box whose answer is the author's name\n\n"
                "ESC or Enter leaves anytime, and not one file is deleted"):
            return
        fake_root_screen(root)

    def fake_bsod_flow():
        if not confirm_prank(
                "Blue screen",
                "There is no real BSOD and no process is really killed, "
                "just a fake blue screen: ESC brings you back.",
                "The whole screen turns blue with white text:\n\n"
                "· the Win7 CRITICAL_PROCESS_DIED message laid out as it was\n"
                "· bitmap glyphs, flat and rough, no antialiasing: the old machine look\n\n"
                "ESC or Enter exits at any time, nothing restarts"):
            return
        fake_bsod_screen(root)

    def run_fake_delete():
        set_status("Delete system · prank running (fake, not one file is deleted)")
        pics = collect_pictures(10)
        audios = collect_audio(3)

        def after_cmds():
            def on_finish():
                reboot_countdown(root)
            fake_delete_screen(root, on_finish)

        def after_boxes():
            spawn_scanners(root, after_cmds)

        def after_audio():
            show_box_wall(root, after_boxes)

        def after_pics():
            play_audio_series(root, audios, after_audio)

        # Each image holds 5 seconds, the next pops up 1 second later
        idx = {"n": 0}

        def one_pic():
            if idx["n"] >= len(pics):
                root.after(500, after_pics)
                return
            p = pics[idx["n"]]
            idx["n"] += 1
            win = pop_picture(root, p)

            def close_it():
                try:
                    win.destroy()
                except Exception:
                    pass
                root.after(1000, one_pic)

            root.after(5000, close_it)

        root.after(400, one_pic)

    def render():
        th = THEMES[THEME["cur"]]
        clear()
        refresh_nav()
        page, sub = ui["page"], ui["sub"]

        btn_s = {"font": ("Segoe UI", 11), "bg": th["btn"], "fg": th["btn_fg"],
                 "activebackground": th["accent"], "activeforeground": th["win"],
                 "relief": "flat", "width": 20, "height": 2}
        btn_s2 = dict(btn_s, width=15)
        btn_g = {"font": ("Segoe UI", 10), "bg": th["btn"], "fg": th["btn_fg"],
                 "activebackground": th["accent"], "activeforeground": th["win"],
                 "relief": "flat", "width": 17, "height": 2}

        if page == "Settings" and sub:
            head("Settings", {"About": "Version and author", "EULA": "Read it before you start",
                          "Appearance": "Pick another color theme",
                          "Developer Options": "Source · debug · test",
                          "Hidden Mode": "All fake, do not worry"}.get(sub, ""))
            if sub == "About":
                tk.Label(ui["content"], text="67 Toolbox", font=("Segoe UI", 18, "bold"),
                         fg=th["accent"], bg=th["panel"]).pack(pady=(30, 4))
                tk.Button(ui["content"], text="Version: V%s" % VERSION,
                          font=("Segoe UI", 13), bg=th["panel"], fg=th["text"],
                          activebackground=th["btn"], activeforeground=th["text"],
                          relief="flat", bd=0, cursor="hand2",
                          command=on_version_click).pack(pady=4)
                tk.Button(ui["content"], text="Author: cgj9",
                          font=("Segoe UI", 13), bg=th["panel"], fg=th["text"],
                          activebackground=th["btn"], activeforeground=th["text"],
                          relief="flat", bd=0, cursor="hand2",
                          command=on_author_click).pack(pady=4)
                tk.Label(ui["content"], text="GitHub: github.com/cgj9",
                         font=("Segoe UI", 10), fg=th["dim"], bg=th["panel"]).pack(pady=(14, 4))
                tk.Button(ui["content"], text="Open the GitHub project page →",
                          font=("Segoe UI", 11, "bold"), bg=th["nav_cur"],
                          fg=th["nav_fg"], activebackground=th["nav_cur"],
                          activeforeground=th["nav_fg"], relief="flat", cursor="hand2",
                          padx=20, pady=6, command=open_github).pack(pady=8)
                tk.Label(ui["content"], text="Opens in your default browser; the repos are on that page, scroll down",
                         font=("Segoe UI", 9), fg=th["dim"], bg=th["panel"]).pack()
                return
            if sub == "EULA":
                t = scrolledtext.ScrolledText(ui["content"], bg=th["status_bg"],
                                              fg=th["text"], font=("Segoe UI", 9),
                                              wrap="word", relief="flat", padx=8, pady=6)
                t.pack(fill="both", expand=True, padx=6, pady=(0, 6))
                t.insert("1.0", EULA_ZH)
                t.config(state="disabled")
                return
            if sub == "Appearance":
                tk.Label(ui["content"], text="Three presets: click one and it applies at once and is saved",
                         font=("Segoe UI", 9), fg=th["dim"], bg=th["panel"]).pack(pady=(0, 10))
                box = tk.Frame(ui["content"], bg=th["panel"])
                box.pack(pady=6)
                for i, (name, col) in enumerate(THEMES.items()):
                    card = tk.Frame(box, bg=col["panel"], highlightthickness=2,
                                    highlightbackground=(th["accent"] if name == THEME["cur"] else col["nav"]))
                    card.grid(row=0, column=i, padx=10)
                    tk.Label(card, text=name, font=("Segoe UI", 11, "bold"),
                             bg=col["panel"], fg=col["accent"], width=12).pack(padx=6, pady=(10, 4))
                    tk.Label(card, text="Background / text", font=("Segoe UI", 8),
                             bg=col["panel"], fg=col["dim"]).pack()
                    tk.Label(card, text="■ ■ ■", font=("Segoe UI", 12, "bold"),
                             bg=col["panel"], fg=col["btn"]).pack(pady=(2, 4))
                    tk.Button(card, text=("In use" if name == THEME["cur"] else "Use"),
                              font=("Segoe UI", 9), bg=col["btn"], fg=col["btn_fg"],
                              relief="flat", width=10,
                              command=lambda n=name: set_theme(n)).pack(pady=(0, 10))
                tk.Label(ui["content"], text="Switching themes redraws the window; running tasks are unaffected",
                         font=("Segoe UI", 8), fg=th["dim"], bg=th["panel"]).pack(pady=(14, 0))
                return

            if sub == "Developer Options":
                src = pick_source_file()
                tk.Label(ui["content"],
                         text="Author-only entry: in a copy handed out, debugging says Python is missing",
                         font=("Segoe UI", 9), fg=th["dim"], bg=th["panel"]).pack(pady=(0, 12))
                tk.Label(ui["content"],
                         text="Current source: %s" % (src or "not found (the .py must sit next to main.exe)"),
                         font=("Segoe UI", 10), fg=th["text"], bg=th["panel"],
                         wraplength=620, justify="left").pack(pady=(0, 14))
                dbox = tk.Frame(ui["content"], bg=th["panel"])
                dbox.pack()
                dbtns = [("1. Open the source", lambda: dev_open_source(src)),
                         ("2. Debug with Python", lambda: dev_open_python(src)),
                         ("3. Test (save and restart)", lambda: dev_restart())]
                for i, (label, cmd) in enumerate(dbtns):
                    tk.Button(dbox, text=label, command=cmd, **btn_g).grid(
                        row=i // 2, column=i % 2, padx=6, pady=6)
                tk.Label(ui["content"],
                         text="Open the source = open this .py in its default program\n"
                              "Debug with Python = open the same file in IDLE, edit it and press Ctrl+S\n"
                              "Test = close this window and restart with the edited code",
                         font=("Segoe UI", 9), fg=th["dim"], bg=th["panel"],
                         justify="left", wraplength=620).pack(pady=(18, 0))
                return
            if sub == "Hidden Mode":
                tk.Label(ui["content"], text="All four are fake: effects only, nothing is touched",
                         font=("Segoe UI", 10, "bold"), fg="#ff4444",
                         bg=th["panel"]).pack(pady=(0, 12))
                hbox = tk.Frame(ui["content"], bg=th["panel"])
                hbox.pack()
                hbtns = [("1. Delete system", fake_delete_flow),
                         ("2. Blue screen", fake_bsod_flow),
                         ("3. System upgrade", fake_upgrade_flow),
                         ("4. One-click root", fake_root_flow)]
                for i, (label, cmd) in enumerate(hbtns):
                    tk.Button(hbox, text=label, command=cmd, **btn_g).grid(
                        row=i // 2, column=i % 2, padx=6, pady=6)
                tk.Label(ui["content"],
                         text="The first item needs four confirmations and typing I AGREE;\n"
                              "the fake delete screen closes on ESC or Enter, and the real restart gives 5 seconds to cancel.",
                         font=("Segoe UI", 9), fg=th["dim"], bg=th["panel"],
                         justify="left", wraplength=620).pack(pady=(18, 0))
                return

        if page == "PC Tools":
            head("PC Tools")
            tk.Label(ui["content"], text="Warning: patches and runtimes are for Win7 only",
                     font=("Segoe UI", 10, "bold"), fg="#ff4444",
                     bg=th["panel"]).pack(pady=2)
            tk.Label(ui["content"], text="The first start is slow, please wait; installers pop up on their own, close them when done",
                     font=("Segoe UI", 9), fg=th["dim"], bg=th["panel"]).pack(pady=(0, 6))
            packs = [("3. Win7 patches", "patch.exe", "Win7 patch pack (UpdatePack7R2)",
                      "Patch collection, about 800MB.\nTakes 10-30 minutes and restarts several times.\nDo not shut down during the install."),
                     ("4. Runtimes", "runtime.exe", "Common Microsoft runtimes",
                      "VC++ 2005-2022 plus UCRT, both 32 and 64 bit.\nUncheck the bundled offers during setup."),
                     ("5. Game restore pack", "restore.exe", "Game restore pack",
                      "Restores game components removed by security software."),
                     ("6. .NET Framework 4.8", "dotnet48.exe", ".NET Framework 4.8",
                      "Some launchers and game components need it; skip it if you do not play.\nTakes 3-10 minutes and needs a restart."),
                     ("7. DirectX 9.0c", "dx9.exe", "DirectX 9.0c",
                      "Required by Plants vs. Zombies.\nThis is a self-extracting archive: pick a folder, extract,\nthen run DXSETUP.exe inside that folder.")]
            items = [("1. Memory cleanup", clean_memory),
                     ("2. Junk cleanup", lambda: clean_temp(root))]
            for label, exe, title, hint in packs:
                items.append((label, lambda e=exe, t=title, h=hint: run_pack(e, t, h)))
            grid = tk.Frame(ui["content"], bg=th["panel"])
            grid.pack(pady=4)
            for i, (label, cmd) in enumerate(items):
                tk.Button(grid, text=label, command=cmd, **btn_g).grid(
                    row=i // 2, column=i % 2, padx=6, pady=5)

        elif page == "PC Software":
            head("PC Software")
            tools = [("Command Prompt", "cmd"), ("PowerShell", "powershell"), ("On-Screen Keyboard", "osk"),
                     ("Remote Desktop", "mstsc"), ("System Properties", "sysdm.cpl"), ("Control Panel", "control.exe"),
                     ("Event Viewer", "eventvwr.msc"), ("DxDiag", "dxdiag"), ("Registry Editor", "regedit")]
            f = tk.Frame(ui["content"], bg=th["panel"])
            f.pack(pady=5)
            for idx, (t, c) in enumerate(tools):
                tk.Button(f, text=t, font=("Segoe UI", 11), bg=th["btn"], fg=th["btn_fg"],
                          relief="flat", width=18,
                          command=lambda cmd=c, title=t: open_tool(cmd, title)).grid(
                    row=idx // 2, column=idx % 2, padx=5, pady=5)

        elif page == "Cool Effects":
            head("Cool Effects")
            effects = [("1. Matrix Rain", effect_matrix_rain),
                       ("2. Disk Scan", effect_disk_scan),
                       ("3. 3D ASCII Globe", effect_3d_earth),
                       ("4. Star Field", effect_starfield),
                       ("5. Plasma Cloud", effect_plasma),
                       ("6. Kaleidoscope", effect_kaleidoscope),
                       ("7. Rotating Cube", effect_cube),
                       ("8. Text Particles", effect_particle_text),
                       ("9. Time Tunnel", effect_tunnel),
                       ("10. Static Snow", effect_static_snow),
                       ("11. Game of Life", effect_life)]
            fg = tk.Frame(ui["content"], bg=th["panel"])
            fg.pack(pady=6)
            for i, (t, cmd) in enumerate(effects):
                tk.Button(fg, text=t, command=cmd, **btn_s2).grid(
                    row=i // 2, column=i % 2, padx=6, pady=6)

        elif page == "Pranks":
            head("Pranks")
            tk.Label(ui["content"],
                     text="Everything below is only an illusion on screen. A long note appears first, "
                          "and that note cannot be muted by \"do not show again\"",
                     font=("Segoe UI", 9), fg=th["dim"], bg=th["panel"],
                     wraplength=660, justify="left").pack(pady=(0, 8))
            pranks = [("1. Drive Split", prank_disk_split),
                      ("2. Screen Flash", lambda: prank_screen_flash(root)),
                      ("3. User Split", prank_user_split),
                      ("4. Fake Windows Update", prank_win_update),
                      ("5. Fake Disk Check", prank_chkdsk),
                      ("6. Fake Antivirus Scan", prank_antivirus),
                      ("7. Fake Lock Screen", prank_lock_screen),
                      ("8. Screen Crack", prank_screen_crack),
                      ("9. Fake Recycle Bin Wipe", prank_recycle),
                      ("10. Fake Out of Memory", prank_lowmem)]
            pg = tk.Frame(ui["content"], bg=th["panel"])
            pg.pack(pady=6)
            for i, (t, cmd) in enumerate(pranks):
                tk.Button(pg, text=t, command=cmd, **btn_s2).grid(
                    row=i // 2, column=i % 2, padx=6, pady=6)

        elif page == "Games":
            head("Games")
            games = all_games()
            if not games:
                ui["game_del"] = False
                ui["game_checked"] = []
                row = tk.Frame(ui["content"], bg=th["panel"])
                row.pack(pady=(46, 2))
                tk.Label(row, text="No games here", font=("Segoe UI", 11),
                         fg=th["dim"], bg=th["panel"]).pack(side="left")
                q = tk.Label(row, text="?", font=("Segoe UI", 12, "bold"),
                             fg="#2196f3", bg=th["panel"], cursor="hand2")
                q.pack(side="left", padx=(5, 0))
                q.bind("<Button-1>", lambda e: messagebox.showinfo(
                    "How to add a game",
                    "1. Put the whole game folder into the Games directory\n"
                    "   path: %s\n\n"
                    "2. Come back, click Add Game and pick its exe\n\n"
                    "3. Keep the file name as it is, never xxx.exe.exe\n\n"
                    "Added games are remembered and stay after a restart."
                    % os.path.join(EXE_DIR, "Games")))
                tk.Button(ui["content"], text="+ Add Game", command=add_game,
                          **btn_g).pack(pady=(20, 6))
            else:
                holder = tk.Frame(ui["content"], bg=th["panel"])
                holder.pack(fill="both", expand=True)
                holder.grid_columnconfigure(0, weight=1)
                holder.grid_columnconfigure(1, weight=1)
                if ui["game_del"]:
                    tip = ("Tick the games to remove, then click Delete Selected\n"
                           "It only changes the list; files inside Games are kept")
                else:
                    tip = "The first game load takes 1-3 minutes, wait and do not click twice"
                tk.Label(holder, text=tip, font=("Segoe UI", 9), fg="#ffaa00",
                         bg=th["panel"], justify="center").grid(
                    row=0, column=0, columnspan=2, pady=(0, 8))
                for i, (folder, exe, title) in enumerate(games):
                    r_idx, c_idx = 1 + i // 2, i % 2
                    if ui["game_del"]:
                        key = "%s|%s|%s" % (folder, exe, title)
                        var = tk.BooleanVar(value=(key in ui["game_checked"]))

                        def _toggle(k=key, v=var):
                            if v.get():
                                if k not in ui["game_checked"]:
                                    ui["game_checked"].append(k)
                            else:
                                if k in ui["game_checked"]:
                                    ui["game_checked"].remove(k)

                        tk.Checkbutton(holder, text=title, variable=var, command=_toggle,
                                       font=("Segoe UI", 10), fg=th["text"], bg=th["panel"],
                                       selectcolor=th["btn"], activebackground=th["panel"],
                                       activeforeground=th["accent"], anchor="w", width=15,
                                       relief="flat", highlightthickness=0).grid(
                            row=r_idx, column=c_idx, sticky="w", padx=8, pady=4)
                    else:
                        tk.Button(holder, text=title,
                                  command=lambda f=folder, e=exe, t=title: run_game(f, e, t),
                                  **btn_s2).grid(row=r_idx, column=c_idx, padx=6, pady=5)
                act = tk.Frame(holder, bg=th["panel"])
                act.grid(row=1 + (len(games) + 1) // 2, column=0, columnspan=2, pady=(14, 8))
                if ui["game_del"]:
                    tk.Button(act, text="Delete Selected", command=do_delete_games,
                              **btn_g).pack(side="left", padx=6)
                    tk.Button(act, text="Cancel", command=exit_game_del,
                              **btn_g).pack(side="left", padx=6)
                else:
                    tk.Button(act, text="+ Add Game", command=add_game,
                              **btn_g).pack(side="left", padx=6)
                    tk.Button(act, text="Delete", command=open_game_del,
                              **btn_g).pack(side="left", padx=6)

        elif page == "Websites":
            head("Websites")
            tk.Label(ui["content"],
                     text="Clicking asks first and explains what the site is for",
                     font=("Segoe UI", 9), fg=th["dim"],
                     bg=th["panel"]).pack(pady=(0, 8))
            holder = tk.Frame(ui["content"], bg=th["panel"])
            holder.pack(fill="both", expand=True)
            holder.grid_columnconfigure(0, weight=1)
            holder.grid_columnconfigure(1, weight=1)
            for i, (name, url, desc) in enumerate(SITES):
                tk.Button(holder, text=name,
                          command=lambda n=name, u=url, d=desc: go_site(n, u, d),
                          **btn_s2).grid(row=i // 2, column=i % 2, padx=6, pady=5)

        elif page == "Settings":
            head("Settings")
            tk.Label(ui["content"], text="Click any item below",
                     font=("Segoe UI", 9), fg=th["dim"], bg=th["panel"]).pack(pady=(0, 12))
            warn_label = "7. Restore hidden warnings"
            _hidden = warn_hidden_list()
            if _hidden:
                warn_label += " (%d muted)" % len(_hidden)
            entries = [("1. Credits", show_credits),
                       ("2. Appearance", lambda: (ui.update(sub="Appearance"), render())),
                       ("3. Restore split users", self_restore_users),
                       ("4. Clean fake drives", self_clean_fake_drives),
                       ("5. EULA", lambda: (ui.update(sub="EULA"), render())),
                       ("6. About", lambda: (ui.update(sub="About"), render())),
                       (warn_label, restore_warns)]
            if cfg_get("dev_unlocked", "no") == "yes":
                entries.append(("8. Developer Options",
                                lambda: (ui.update(sub="Developer Options"), render())))
            if cfg_get("hidden_unlocked", "no") == "yes":
                entries.append(("9. Hidden Mode",
                                lambda: (ui.update(sub="Hidden Mode"), render())))
            grid = tk.Frame(ui["content"], bg=th["panel"])
            grid.pack(pady=4)
            for i, (label, cmd) in enumerate(entries):
                tk.Button(grid, text=label, command=cmd, **btn_g).grid(
                    row=i // 2, column=i % 2, padx=6, pady=6)

        # Page finished: bind the wheel to every widget, then recompute the scroll range
        bind_wheel_tree(ui["content"], content_wheel)
        try:
            ui["scroll_relayout"]()
        except Exception:
            pass

    def version_screen(on_ok, scanning=True):
        """Gate before the main UI: refuse anything that is not Win7
        scanning=True shows a detecting message first, False jumps to the verdict"""
        th = THEMES[THEME["cur"]]
        root.deiconify()
        root.configure(bg=th["win"])

        def clear():
            for w in root.winfo_children():
                w.destroy()

        def show_mismatch(ver_text):
            clear()
            box = tk.Frame(root, bg=th["win"])
            box.place(relx=0.5, rely=0.42, anchor="center")
            tk.Label(box, text="Wrong version", font=("Segoe UI", 18, "bold"),
                     fg="#e53935", bg=th["win"]).pack(pady=(0, 10))
            tk.Label(box,
                     text="67 Toolbox only supports Windows 7 (any edition, SP1, 32 or 64 bit)\n\n"
                          "Detected: %s\n\n"
                          "On another system the patches, runtimes and system tools will not work,\n"
                          "so by default you cannot come in." % ver_text,
                     font=("Segoe UI", 10), fg=th["dim"], bg=th["win"],
                     justify="center").pack(pady=(0, 16))
            row = tk.Frame(box, bg=th["win"])
            row.pack()
            tk.Button(row, text="Exit", font=("Segoe UI", 10),
                      bg=th["btn"], fg=th["btn_fg"], activebackground=th["accent"],
                      activeforeground=th["win"], relief="flat", width=8, height=2,
                      command=lambda: root.destroy()).pack(side="left", padx=8)
            tk.Button(row, text="Get a matching build from the author's GitHub", font=("Segoe UI", 10),
                      bg=th["btn"], fg=th["btn_fg"], activebackground=th["accent"],
                      activeforeground=th["win"], relief="flat", width=30, height=2,
                      command=lambda: open_url(GITHUB_URL, "Open GitHub")
                      ).pack(side="left", padx=8)

            # Test passphrase: the right one skips the system check
            pass_box = tk.Frame(box, bg=th["win"])
            pass_box.pack(pady=(18, 0))
            tk.Label(pass_box, text="Test passphrase (skips the check):", font=("Segoe UI", 9),
                     fg=th["dim"], bg=th["win"]).pack(side="left", padx=(0, 6))
            pwd_ent = tk.Entry(pass_box, show="*", width=18, font=("Segoe UI", 10),
                               bg=th["panel"], fg=th["text"],
                               insertbackground=th["text"], relief="flat")
            pwd_ent.pack(side="left", padx=(0, 6))
            pwd_ent.focus_set()

            def try_pass(_e=None):
                if sha256_text(pwd_ent.get().strip()) == HIDDEN_PWD_SHA:
                    set_status("System check skipped with the test passphrase")
                    on_ok()
                else:
                    pwd_ent.delete(0, "end")
                    set_status("Wrong test passphrase")

            tk.Button(pass_box, text="Bypass", font=("Segoe UI", 9),
                      bg=th["btn"], fg=th["btn_fg"], activebackground=th["accent"],
                      activeforeground=th["win"], relief="flat", width=6,
                      command=try_pass).pack(side="left")
            pwd_ent.bind("<Return>", try_pass)

        def check():
            is_win7, ver_text = detect_windows_version()
            if is_win7:
                on_ok()
            else:
                show_mismatch(ver_text)

        if not scanning:
            check()
            return
        box = tk.Frame(root, bg=th["win"])
        box.place(relx=0.5, rely=0.42, anchor="center")
        tk.Label(box, text="Detecting the system version, please wait...", font=("Segoe UI", 13, "bold"),
                 fg=th["accent"], bg=th["win"]).pack(pady=(0, 8))
        tk.Label(box, text="Checking whether 67 Toolbox can run on this computer", font=("Segoe UI", 9),
                 fg=th["dim"], bg=th["win"]).pack()
        root.after(1400, check)

    def enter():
        root.deiconify()
        ui["page"] = "PC Tools"
        ui["sub"] = None
        build_ui()
        root.after(1200, lambda: flash_tip(
            root,
            "Tips\n\n"
            "- The first start is slow (5-15s), later starts are quicker\n"
            "- The first game load takes 1-3 minutes, do not click twice\n"
            "- For patches and runtimes, finish the dialogs before closing\n"
            "- After a click the status bar at the bottom shows the result",
            9000))

    if is_first_run:
        def on_agree():
            try:
                if not config.has_section("Settings"):
                    config.add_section("Settings")
                config.set("Settings", "agreed_disclaimer", "yes")
                config.set("Settings", "theme", THEME["cur"])
                with open(config_file, "w", encoding='utf-8') as f:
                    config.write(f)
            except Exception:
                pass
            version_screen(enter)

        root.withdraw()
        state = show_agreement(root, on_agree)
        if not state["ok"]:
            return
    else:
        version_screen(enter, scanning=False)

    root.mainloop()


if __name__ == "__main__":
    if not single_instance():
        if not _focus_existing_window():
            try:
                messagebox.showwarning(
                    "Already running",
                    "One 67 Toolbox is already open.\n\n"
                    "just click its window on the taskbar.\n"
                    "If it is not on the taskbar either, the previous one is probably stuck in the background:\n"
                    "open Task Manager, end 67 Toolbox, then start it again.")
            except Exception:
                pass
        sys.exit(0)
    sys.excepthook = lambda t, e, tb: log_crash("Uncaught", t, e, tb)
    try:
        create_gui()
    except SystemExit:
        raise
    except BaseException:
        log_crash("Startup", *sys.exc_info())
        _tip("Startup failed",
             "67 Toolbox crashed during startup and never reached the main UI.\n\n"
             "The error was written to:\n%s\n\n"
             "Send me the last few lines and I can find the cause." % LOG_PATH)
        raise
#（注：内容由AI生成）
