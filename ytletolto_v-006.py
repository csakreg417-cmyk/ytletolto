#!/usr/bin/env python3
"""ytletöltő v-006 – webes kezelőfelület a yt-dlp-hez.

Indítás a saját gépen (megnyitja a böngészőt):
    python ytletolto_v-006.py

Indítás felhőben / szerveren (jelszó kötelező):
    YTL_JELSZO="valami-hosszu-jelszo" python ytletolto_v-006.py --host 0.0.0.0 --port 8080

Terminálból, felület nélkül (induláskor megnézi, van-e újabb yt-dlp, és a mellé tettet frissíti):
    python ytletolto_v-006.py @csatornanev --utolso 10 --formatum mp3

Csak a Python beépített moduljait használja. Kell hozzá: yt-dlp, ffmpeg (YouTube-hoz deno is).
Felhasználói leírás: a mellette lévő OLVASSEL.txt.
A kezelőfelület a program mellett lévő, azonos nevű .html fájl.

Hordozható: a beállításait a mellette lévő ytletolto.json fájlban tartja, és ha a
yt-dlp, az ffmpeg vagy a deno ott van mellette (vagy az "eszkozok" almappában),
azt használja a gépre telepített helyett. Linuxon és Windowson is fut.

Androidon az alkalmazás (android/ mappa) ugyanezt a programot futtatja a mellékelt Pythonnal:
YTL_ANDROID=1, YTL_PYTHON (ezzel indítja a yt-dlp-t), YTL_ALAP_MAPPA, YTL_STDIN_FIGYEL.

Készítette: Claude (Anthropic) – 2026-12-02, v-003: 2026-12-04, v-004: 2026-12-08, v-005: 2026-12-19, v-006: 2026-12-29
"""

import argparse
import datetime
import hmac
import json
import os
import re
import secrets
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
import webbrowser
from collections import deque
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse
from urllib.request import Request, urlopen

VERZIO = "v-006"
HTML_FAJL = Path(__file__).with_suffix(".html")
HELYI_NEVEK = {"127.0.0.1", "localhost", "::1"}
PROG = Path(__file__).resolve().parent
MEDIA = {".mp4", ".mkv", ".webm", ".mov", ".m4v", ".mp3", ".m4a", ".opus", ".ogg",
         ".flac", ".wav", ".aac", ".srt", ".vtt"}


def mellette(*nevek):
    """Hordozható mód: a program mellé (vagy az eszkozok almappába) tett programot keresi."""
    # A .exe csak Windowson számít: közös (pendrive) mappában Linuxon ne a Windows-változatot találja meg.
    vegek = (".exe", "") if os.name == "nt" else ("",)   # Windowson a .exe az első: közös mappában ott a Linux-fájl is
    for mappa in (PROG, PROG / "eszkozok"):
        for nev in nevek:
            for veg in vegek:
                jelolt = mappa / (nev + veg)
                if jelolt.is_file() and (os.name == "nt" or os.access(jelolt, os.X_OK)):
                    return str(jelolt)
    return None


class Hiba(ValueError):
    """Olyan hiba, amit a felhasználónak ki kell írni."""


# ───────────────────────── Beállítások ─────────────────────────

class Beallitas:
    def __init__(self, host, port, mappa, jelszo):
        self.host = host
        self.port = port
        self.mappa = Path(mappa).expanduser().resolve()
        self.jelszo = jelszo or ""
        self.helyi = host in HELYI_NEVEK
        self.android = bool(os.environ.get("YTL_ANDROID"))
        self.ytdlp = (os.environ.get("YTL_YTDLP") or mellette("yt-dlp", "yt-dlp_linux")
                      or shutil.which("yt-dlp"))
        # Androidon az alkalmazás adatmappájából nem indítható program, csak a mellékelt Python:
        # a yt-dlp (Python-csomag egy fájlban) ezzel az értelmezővel fut.
        self.ytdlp_elotag = [os.environ["YTL_PYTHON"]] if os.environ.get("YTL_PYTHON") else []
        self.ffmpeg_helyi = mellette("ffmpeg")
        self.ffmpeg = bool(self.ffmpeg_helyi or shutil.which("ffmpeg"))
        # A YouTube-hoz JavaScript-futtató kell. A deno magától működik,
        # a node-ot és a bunt külön engedélyezni kell a yt-dlp-nek.
        deno, qjs = mellette("deno"), mellette("qjs")
        if deno:
            self.js_nev, self.js_kapcsolo = "deno", "deno:" + deno
        elif qjs:   # QuickJS: kicsi, ezt viszi magával az androidos alkalmazás
            self.js_nev, self.js_kapcsolo = "quickjs", "quickjs:" + qjs
        else:
            self.js_nev = next((n for n in ("deno", "node", "bun") if shutil.which(n)), None)
            self.js_kapcsolo = self.js_nev if self.js_nev in ("node", "bun") else None
        self.ytdlp_verzio = self._verzio()
        self.ytdlp_legujabb = None      # a GitHubon elérhető legfrissebb kiadás
        self.ellenorizve = None         # mikor néztük meg
        self.frissites_mod = self._frissites_mod()
        self._kulcstartok, self._kulcstartok_ido = None, 0.0
        self._bongeszok, self._bongeszok_ido = None, 0.0

    def bongeszok(self):
        """Melyik böngésző sütitára van meg a gépen, percenként frissítve (Androidon nincs ilyen menü)."""
        if self.android:
            return {}
        if self._bongeszok is None or time.monotonic() - self._bongeszok_ido > 60:
            self._bongeszok, self._bongeszok_ido = bongeszo_felismeres(), time.monotonic()
        return self._bongeszok

    def kulcstartok(self):
        """Böngészőnkénti kulcstartó-tipp Linuxon, percenként frissítve (a /proc átnézése nem ingyen van)."""
        if self._kulcstartok is None or time.monotonic() - self._kulcstartok_ido > 60:
            self._kulcstartok, self._kulcstartok_ido = kulcstarto_tippek(), time.monotonic()
        return self._kulcstartok

    def kulcstarto(self, bongeszo):
        return self.kulcstartok().get(bongeszo)

    def ytdlp_parancs(self):
        """A yt-dlp indítása listaként (Androidon elé kerül a mellékelt Python)."""
        return self.ytdlp_elotag + [self.ytdlp or "yt-dlp"]

    def _frissites_mod(self):
        """Hogyan frissíthető a yt-dlp: "sajat" (maga frissíti magát), "pacman", "pip" vagy "kezi"."""
        if not self.ytdlp:
            return "kezi"
        p = Path(self.ytdlp)
        if self.ytdlp_elotag:   # saját Pythonnal futtatott, egyfájlos yt-dlp: az is frissíti magát
            return "sajat" if os.access(p, os.W_OK) and os.access(p.parent, os.W_OK) else "kezi"
        try:
            with open(p, "rb") as f:
                szkript = f.read(2) == b"#!"
        except OSError:
            szkript = True
        if not szkript and os.access(p, os.W_OK):
            return "sajat"          # önálló futtatható (yt-dlp_linux, yt-dlp.exe): yt-dlp -U
        if str(p).startswith(("/usr/bin", "/usr/lib")) and shutil.which("pacman"):
            return "pacman"
        if szkript:
            return "pip"
        return "kezi"

    def legujabb_lekerdez(self):
        """Megnézi a GitHubon a legfrissebb yt-dlp kiadást (internet nélkül csendben None)."""
        try:
            k = Request("https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest",
                        headers={"User-Agent": "ytletolto", "Accept": "application/vnd.github+json"})
            with urlopen(k, timeout=8) as v:
                self.ytdlp_legujabb = json.load(v).get("tag_name") or None
        except Exception:
            self.ytdlp_legujabb = None
        self.ellenorizve = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        return self.ytdlp_legujabb

    def ellenoriz(self):
        """Háttérben: van-e újabb yt-dlp? Nem akaszthatja meg az indulást."""
        threading.Thread(target=self.legujabb_lekerdez, daemon=True).start()

    def frissites_parancs(self):
        """Mit tegyen a felhasználó, ha a yt-dlp nem a program által frissíthető."""
        if self.frissites_mod == "pacman":
            return "sudo pacman -Syu yt-dlp"
        if self.frissites_mod == "pip":
            return "pip install -U yt-dlp"
        return f"töltsd le a frisset (github.com/yt-dlp/yt-dlp/releases), és cseréld ki: {self.ytdlp}"

    def frissit(self):
        """yt-dlp -U az önálló futtathatón; visszaadja a kimenetet és az új verziót."""
        if self.frissites_mod != "sajat":
            raise Hiba("Ezt a yt-dlp-t nem a program frissíti (csomagkezelővel telepített).")
        try:
            ki = subprocess.run(self.ytdlp_parancs() + ["-U"], capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=240)
        except subprocess.TimeoutExpired:
            raise Hiba("A frissítés túl sokáig tartott (nincs internet?).")
        except OSError as e:
            raise Hiba(f"Nem sikerült elindítani a frissítést: {e}")
        self.ytdlp_verzio = self._verzio()
        self.ellenoriz()
        return {"kimenet": (ki.stdout + ki.stderr).strip()[-1500:], "kod": ki.returncode,
                "verzio": self.ytdlp_verzio}

    def _verzio(self):
        if not self.ytdlp:
            return None
        try:
            ki = subprocess.run(self.ytdlp_parancs() + ["--version"], capture_output=True,
                                text=True, timeout=90, stdin=subprocess.DEVNULL)
            return ki.stdout.strip() or None
        except Exception:
            return None


def alap_mappa():
    if os.environ.get("YTL_ALAP_MAPPA"):   # Android: az alkalmazás mondja meg, hova írhat
        return Path(os.environ["YTL_ALAP_MAPPA"])
    try:
        ki = subprocess.run(["xdg-user-dir", "VIDEOS"], capture_output=True,
                            text=True, timeout=3).stdout.strip()
        if ki and Path(ki) != Path.home():
            return Path(ki) / "yt"
    except Exception:
        pass
    for nev in ("Videók", "Videos"):
        if (Path.home() / nev).is_dir():
            return Path.home() / nev / "yt"
    return Path.home() / "Videos" / "yt"


# ───────────────────────── Parancs összeállítása ─────────────────────────

KEZELO_RE = re.compile(r"^@[\w.\-]{1,100}$")
CSATORNA_RE = re.compile(
    r"^https?://(?:www\.|m\.)?youtube\.com/"
    r"(@[^/?#]+|channel/[^/?#]+|c/[^/?#]+|user/[^/?#]+)"
    r"(?:/(?:videos|shorts|streams|featured)?)?/?(?:[?#].*)?$",
    re.I,
)
FULEK = {
    "videok": ["videos"],
    "shorts": ["shorts"],
    "elo": ["streams"],
    "mind": ["videos", "shorts", "streams"],
}
HANG = ("mp3", "m4a", "opus", "flac")
VIDEO = ("mp4", "mkv")
MINOSEG = ("legjobb", "2160", "1440", "1080", "720", "480")
FELIRAT = ("nincs", "hu,en", "hu", "en")
SUTI = ("nincs", "firefox", "chromium", "chrome", "brave", "edge", "vivaldi", "opera", "safari")
CHROMIUM_FELE = ("chromium", "chrome", "brave", "edge", "vivaldi", "opera")
# Linuxon a Chromium-félék a sütik kulcsát a rendszer kulcstartójában tartják (vagy egy beégetett
# alapkulccsal titkosítanak); a yt-dlp az asztali környezet nevéből találgatja, melyikkel.
KULCSTARTO = ("auto", "gnomekeyring", "kwallet", "kwallet5", "kwallet6", "basictext")
NEVSABLON = {
    "csatorna_datum": "%(channel,uploader|Ismeretlen)s/%(upload_date>%Y-%m-%d|0000-00-00)s - %(title).150B [%(id)s].%(ext)s",
    # A csatorna lejátszási listái almappák; a listán kívüli videók a csatorna mappájába.
    # Az ytl_mappa mezőt a --parse-metadata tölti ki, csak PL-azonosítójú (saját) listáknál; listán
    # kívül üres, és a dupla perjel kiesik (a perjelnek a sablon szövegében kell lennie, mezőben nem él túl).
    "csatorna_listak": "%(channel,uploader|Ismeretlen)s/%(ytl_mappa|)s/%(upload_date>%Y-%m-%d|0000-00-00)s - %(title).150B [%(id)s].%(ext)s",
    "csatorna": "%(channel,uploader|Ismeretlen)s/%(title).150B [%(id)s].%(ext)s",
    "datum": "%(upload_date>%Y-%m-%d|0000-00-00)s - %(title).150B [%(id)s].%(ext)s",
    "cim": "%(title).150B [%(id)s].%(ext)s",
}


LISTAK_MEZO = r"%(playlist_id)s|%(playlist_title)s:^PL[^|]*\|(?P<ytl_mappa>.+)$"


def listak_szerint(o):
    return isinstance(o, dict) and o.get("nevsablon") == "csatorna_listak"


# Amiből a Chromium-féle böngészők indítási kapcsolói kiolvashatók (Arch-féle rendszereken).
FLAGS_FAJLOK = {
    "chromium": ("chromium-flags.conf", "chromium.conf"),
    "chrome": ("chrome-flags.conf", "google-chrome-flags.conf"),
    "brave": ("brave-flags.conf",),
    "edge": ("microsoft-edge-flags.conf",),
    "vivaldi": ("vivaldi-flags.conf",),
    "opera": ("opera-flags.conf",),
}
FOLYAMAT_NEV = {"chromium": "chromium", "chrome": "chrome", "brave": "brave", "edge": "msedge",
                "vivaldi": "vivaldi", "opera": "opera"}
PASSWORD_STORE = {"gnome-libsecret": "gnomekeyring", "gnome": "gnomekeyring", "kwallet": "kwallet",
                  "kwallet5": "kwallet5", "kwallet6": "kwallet6", "basic": "basictext"}
# Ezeket az asztalokat a yt-dlp maga is felismeri; a többinél (pl. Hyprland, Sway) rosszul tippel.
ISMERT_ASZTALOK = ("gnome", "kde", "xfce", "unity", "cinnamon", "deepin", "lxqt", "mate", "pantheon", "ukui")


def kulcstarto_tippek():
    """Linuxon: Chromium-féle böngészőnként melyik kulcstartót adjuk a yt-dlp-nek (vagy None = döntse el ő).

    Forrás sorrendben: a böngésző *-flags.conf fájlja, a futó böngésző parancssora (--password-store=…),
    végül ismeretlen asztalon a futó kulcstartó-démon (gnome-keyring-daemon, kwalletd5/6).
    """
    tippek = {b: None for b in CHROMIUM_FELE}
    if not sys.platform.startswith("linux"):
        return tippek
    parancssorok, nevek = {b: [] for b in CHROMIUM_FELE}, set()
    for b, fajlok in FLAGS_FAJLOK.items():
        for f in fajlok:
            try:
                parancssorok[b].append((Path.home() / ".config" / f).read_text(errors="replace"))
            except OSError:
                pass
    try:
        for p in Path("/proc").iterdir():
            if not p.name.isdigit():
                continue
            try:
                nevek.add((p / "comm").read_text().strip())
                cmd = (p / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
            except OSError:
                continue
            if "--password-store=" in cmd:
                for b, resz in FOLYAMAT_NEV.items():
                    if resz in cmd.lower():
                        parancssorok[b].append(cmd)
    except OSError:
        pass
    asztal = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
    ismeretlen_asztal = not any(n in asztal for n in ISMERT_ASZTALOK)
    for b in CHROMIUM_FELE:
        for sz in parancssorok[b]:
            m = re.search(r"--password-store=([\w-]+)", sz)
            if m and m.group(1) in PASSWORD_STORE:
                tippek[b] = PASSWORD_STORE[m.group(1)]
                break
        if tippek[b] is None and ismeretlen_asztal:
            if "gnome-keyring-daemon" in nevek or "gnome-keyring-d" in nevek:
                tippek[b] = "gnomekeyring"
            elif "kwalletd6" in nevek:
                tippek[b] = "kwallet6"
            elif "kwalletd5" in nevek:
                tippek[b] = "kwallet5"
    return tippek


def sutitarak():
    """Böngészőnként azok a helyek, ahol a yt-dlp a sütiket keresi ezen a rendszeren (üres: nem tudjuk)."""
    haza = Path.home()
    if sys.platform.startswith("linux"):
        k = Path(os.environ.get("XDG_CONFIG_HOME") or haza / ".config")
        return {
            "firefox": (haza / ".mozilla/firefox", k / "mozilla/firefox",
                        haza / "snap/firefox/common/.mozilla/firefox",
                        haza / ".var/app/org.mozilla.firefox/.mozilla/firefox"),
            "chromium": (k / "chromium",), "chrome": (k / "google-chrome",),
            "brave": (k / "BraveSoftware/Brave-Browser",), "edge": (k / "microsoft-edge",),
            "vivaldi": (k / "vivaldi",), "opera": (k / "opera",), "safari": (),
        }
    if os.name == "nt":
        helyi = Path(os.environ.get("LOCALAPPDATA") or haza / "AppData/Local")
        vandor = Path(os.environ.get("APPDATA") or haza / "AppData/Roaming")
        return {
            "firefox": (vandor / "Mozilla/Firefox/Profiles",
                        helyi / "Packages/Mozilla.Firefox_n80bbvh6b1yt2/LocalCache/Roaming/Mozilla/Firefox/Profiles"),
            "chromium": (helyi / "Chromium/User Data",), "chrome": (helyi / "Google/Chrome/User Data",),
            "brave": (helyi / "BraveSoftware/Brave-Browser/User Data",),
            "edge": (helyi / "Microsoft/Edge/User Data",), "vivaldi": (helyi / "Vivaldi/User Data",),
            "opera": (vandor / "Opera Software/Opera Stable",), "safari": (),
        }
    if sys.platform == "darwin":
        t = haza / "Library/Application Support"
        return {
            "firefox": (t / "Firefox/Profiles",), "chromium": (t / "Chromium",),
            "chrome": (t / "Google/Chrome",), "brave": (t / "BraveSoftware/Brave-Browser",),
            "edge": (t / "Microsoft Edge",), "vivaldi": (t / "Vivaldi",),
            "opera": (t / "com.operasoftware.Opera",),
            "safari": (haza / "Library/Cookies/Cookies.binarycookies",
                       haza / "Library/Containers/com.apple.Safari/Data/Library/Cookies/Cookies.binarycookies"),
        }
    return {}


def bongeszo_felismeres():
    """Melyik böngészőnek van sütitára ezen a gépen: {böngésző: True/False}; üres, ha a rendszer ismeretlen.

    Csak tájékoztat (a felület megjelöli, a terminál szól): a letöltést nem tiltja, mert egy szokatlan
    telepítést (pl. Flatpak) nem biztos, hogy észrevesz.
    """
    talalt = {}
    try:
        tarak = sutitarak()
    except (OSError, RuntimeError):   # pl. nincs megállapítható saját mappa
        return talalt
    for b, helyek in tarak.items():
        try:
            talalt[b] = any(van_sutiadatbazis(b, h) for h in helyek)
        except OSError:
            talalt[b] = False
    return talalt


def van_sutiadatbazis(bongeszo, hely):
    """Maga a sütiadatbázis megvan-e: a mappa önmagában kevés, más programok is létrehozzák üresen
    (pl. a NativeMessagingHosts almappa kedvéért), a yt-dlp pedig az adatbázist keresi benne."""
    if bongeszo == "safari":
        return hely.is_file()
    if bongeszo == "firefox":
        mintak = ("*/cookies.sqlite",)
    else:   # Chromium-félék: profilonként, újabban a Network almappában; az Opera a gyökérben tartja
        mintak = ("Cookies", "Network/Cookies", "*/Cookies", "*/Network/Cookies")
    return any(next(hely.glob(m), None) is not None for m in mintak)


def ujabb_mellette():
    """Ha a verziók egymás mellett állnak (ytletolto_v-00N/ytletolto/), az ennél frissebbek közül a legújabb."""
    sajat = re.fullmatch(r"v-(\d+)", VERZIO)
    legjobb = None
    try:
        for f in PROG.parent.parent.glob("ytletolto_v-*/ytletolto/ytletolto_v-*.py"):
            m = re.fullmatch(r"ytletolto_v-(\d+)\.py", f.name)
            if sajat and m and int(m.group(1)) > max(int(sajat.group(1)), legjobb[0] if legjobb else 0):
                legjobb = (int(m.group(1)), f.parent)
    except OSError:
        pass
    return {"verzio": f"v-{legjobb[0]:03d}", "mappa": str(legjobb[1])} if legjobb else None


def valaszt(o, kulcs, lehetosegek, alap):
    ertek = o.get(kulcs, alap)
    if ertek not in lehetosegek:
        raise Hiba(f"Ismeretlen beállítás: {kulcs} = {ertek!r}")
    return ertek


def kivalasztott_linkek(o):
    """A listából kijelölt videók linkjei (ha vannak), ellenőrizve."""
    v = o.get("videok")
    if not v:
        return []
    if not isinstance(v, list) or len(v) > 5000:
        raise Hiba("Hibás kijelölés.")
    ki = []
    for u in v:
        u = str(u).strip()
        if not re.match(r"^https?://\S{1,1990}$", u):
            raise Hiba("A kijelölt videók között hibás link van.")
        ki.append(u)
    return ki


def celok(o):
    """Visszaadja a letöltendő linkeket és azt, hogy csatornáról van-e szó."""
    kijelolt = kivalasztott_linkek(o)
    if kijelolt:
        return kijelolt, False
    cel = str(o.get("cel", "")).strip()
    if not cel:
        raise Hiba("Adj meg egy linket vagy egy @csatornanevet.")
    if len(cel) > 2000 or re.search(r"\s", cel):
        raise Hiba("A link nem tartalmazhat szóközt vagy sortörést.")
    if KEZELO_RE.match(cel):
        alap = "https://www.youtube.com/" + cel
    else:
        if not re.match(r"^https?://", cel, re.I):
            raise Hiba("A link http:// vagy https:// kezdetű legyen, vagy @csatornanév.")
        m = CSATORNA_RE.match(cel)
        if not m:
            return [cel], False
        alap = "https://www.youtube.com/" + m.group(1)
    tartalom = valaszt(o, "tartalom", FULEK, "videok")
    linkek = [f"{alap}/{ful}" for ful in FULEK[tartalom]]
    if listak_szerint(o):   # előbb a lejátszási listák, hogy a videó a lista mappájába kerüljön
        linkek = [f"{alap}/playlists"] + linkek
    return linkek, True


def parancs(o, cfg):
    """A felület beállításaiból összerakja a yt-dlp parancsot (listaként)."""
    if not isinstance(o, dict):
        raise Hiba("Hibás kérés.")
    linkek, csatorna = celok(o)
    a = cfg.ytdlp_parancs() + ["--ignore-config", "--newline", "--color", "never",
                               "--ignore-errors", "--no-overwrites"]
    if cfg.js_kapcsolo:
        a += ["--js-runtimes", cfg.js_kapcsolo]
    if cfg.ffmpeg_helyi:
        a += ["--ffmpeg-location", str(Path(cfg.ffmpeg_helyi).parent)]
    if os.name == "nt":   # Windowson így jönnek át jól az ékezetek a naplóba
        a += ["--encoding", "utf-8"]
    if cfg.android:   # a telefon közös tárhelye nem enged : ? " * < > | jelet a fájlnévben
        a.append("--windows-filenames")

    lista = bool(o.get("lista"))
    mennyit = valaszt(o, "mennyit", ("mind", "utolso", "datum"), "mind")
    if kivalasztott_linkek(o):   # konkrét videók: a "mennyit" szűrőknek nincs értelme
        mennyit = "mind"
    if mennyit == "utolso":
        try:
            darab = int(o.get("darab", 10))
        except (TypeError, ValueError):
            raise Hiba("A darabszám egész szám legyen.")
        if not 1 <= darab <= 5000:
            raise Hiba("A darabszám 1 és 5000 között legyen.")
        a += ["--playlist-end", str(darab)]
    elif mennyit == "datum":
        try:
            nap = datetime.date.fromisoformat(str(o.get("datum", "")))
        except ValueError:
            raise Hiba("Válassz kezdődátumot.")
        ymd = nap.strftime("%Y%m%d")
        if csatorna and not listak_szerint(o):   # a lejátszási listák nem dátum szerint állnak
            # A csatorna fülei a legújabbal kezdődnek: az első régebbi videónál megáll.
            a += ["--break-match-filters", f"upload_date>={ymd}", "--break-per-input"]
        else:
            a += ["--dateafter", ymd]

    # Belépés: sütifájl (Netscape formátum, böngészőkiegészítő exportálja) vagy a böngésző saját sütijei.
    sutifajl = str(o.get("sutifajl") or "").strip()
    suti = valaszt(o, "suti", SUTI, "nincs")
    if cfg.android:   # telefonon más alkalmazás (böngésző) adatai nem olvashatók, csak sütifájl megy
        suti = "nincs"
    if (sutifajl or suti != "nincs") and not cfg.helyi:
        raise Hiba("Böngésző-sütit vagy sütifájlt csak a saját gépeden futtatva lehet használni.")
    if sutifajl:
        ut = Path(sutifajl).expanduser()
        if len(sutifajl) > 300 or not ut.is_file():
            raise Hiba(f"A sütifájl nem található: {sutifajl}")
        a += ["--cookies", str(ut)]
    elif suti != "nincs":
        kulcs = valaszt(o, "kulcstarto", KULCSTARTO, "auto")
        if suti not in CHROMIUM_FELE:
            kulcs = None            # Firefox, Safari: nincs kulcstartó
        elif kulcs == "auto":
            kulcs = cfg.kulcstarto(suti)
        a += ["--cookies-from-browser", suti + (f"+{kulcs}" if kulcs else "")]

    if lista:
        if mennyit != "datum":
            a.append("--flat-playlist")
        # Géppel olvasható sor a felület választólistájához (a @@ jelöli):
        # id, cím, hossz, dátum, nézettség, link – tabulátorral elválasztva.
        a += ["--print", LISTA_SOR]
        return a + ["--"] + linkek

    sablon = NEVSABLON[valaszt(o, "nevsablon", NEVSABLON, "csatorna_datum")]
    a += ["-P", str(cfg.mappa), "-o", sablon]
    if listak_szerint(o):
        a += ["--parse-metadata", LISTAK_MEZO]

    formatum = valaszt(o, "formatum", VIDEO + HANG, "mp4")
    if formatum in HANG:
        a += ["-f", "ba/b", "-x", "--audio-format", formatum, "--audio-quality", "0"]
    else:
        q = valaszt(o, "minoseg", MINOSEG, "1080")
        f = "bv*+ba/b" if q == "legjobb" else f"bv*[height<={q}]+ba/b[height<={q}]/b"
        a += ["-f", f, "--merge-output-format", formatum]
        felirat = valaszt(o, "felirat", FELIRAT, "nincs")
        if felirat != "nincs":
            a += ["--embed-subs", "--sub-langs", felirat]

    if o.get("beagyaz", True):
        a += ["--embed-metadata", "--embed-thumbnail"]
        if formatum in VIDEO:
            a.append("--embed-chapters")
    if o.get("szponzor"):
        a += ["--sponsorblock-remove", "sponsor,selfpromo"]
    if o.get("ekezet_nelkul"):
        a.append("--restrict-filenames")
    if o.get("archiv", True) or listak_szerint(o):   # listáknál kötelező: így nem lesz kétszer ugyanaz
        a += ["--download-archive", str(cfg.mappa / "archive.txt")]

    # Kíméletes tempó, hogy a YouTube ne tiltson le nagy csatornánál.
    a += ["--sleep-requests", "1", "--sleep-interval", "3", "--max-sleep-interval", "10",
          "--concurrent-fragments", "4"]
    return a + ["--"] + linkek


LISTA_SOR = ("@@\t%(id)s\t%(title)s\t%(duration_string|)s\t%(upload_date>%Y-%m-%d|)s"
             "\t%(view_count|)s\t%(url,webpage_url|)s\t%(playlist_title|)s")
JS_HIBA_RE = re.compile(r"n challenge solving failed|Error solving n challenge|"
                        r"challenge solver script|nsig extraction failed|Signature extraction failed", re.I)


def ujabb(a, b):
    """Igaz, ha az a verzió (ÉÉÉÉ.HH.NN[.N]) újabb b-nél."""
    def sz(v):
        return tuple(int(x) if x.isdigit() else 0 for x in str(v or "").split("."))
    return bool(a and b) and sz(a) > sz(b)


def lista_elem(sor):
    """A @@-sorból szótár; None, ha nem az."""
    r = sor.split("\t")
    if len(r) != 8 or r[0] != "@@":
        return None
    lista = r[7] if not re.search(r" - (Videos|Shorts|Live|Playlists)$", r[7]) else ""
    return {"id": r[1], "cim": r[2], "hossz": r[3], "datum": r[4],
            "nezettseg": r[5], "url": r[6], "lista": lista}


def archivban(cfg):
    """Az archive.txt-ben szereplő videóazonosítók (ami már megvan)."""
    ki = set()
    try:
        with open(cfg.mappa / "archive.txt", encoding="utf-8", errors="replace") as f:
            for sor in f:
                r = sor.split()
                if len(r) >= 2:
                    ki.add(r[1])
    except OSError:
        pass
    return ki


# ───────────────────────── A futó letöltés ─────────────────────────

HALAD_RE = re.compile(
    r"^\[download\]\s+([\d.]+)%\s+of\s+~?\s*(\S+)(?:\s+at\s+(\S+))?(?:\s+ETA\s+(\S+))?")
ELEM_RE = re.compile(r"^\[download\] Downloading (?:item|video) (\d+) of (\d+)")
CEL_RE = re.compile(r"^\[download\] Destination: (.+)$")
# "Minden" tartalomnál a csatornának nem biztos, hogy van minden füle: ez nem hiba.
FUL_HIANY_RE = re.compile(r"does not have a (videos|shorts|streams|live) tab")
KORHATAR_RE = re.compile(r"Sign in to confirm your age|age-restricted", re.I)
BOT_RE = re.compile(r"confirm you.re not a bot", re.I)
SUTI_HIBA_RE = re.compile(r"could not find \w+ cookies database|cannot decrypt|could not decrypt|"
                          r"no key found|secretstorage not available|Failed to decrypt with DPAPI|"
                          r"failed to decrypt cookie|could not copy \w+ cookie database", re.I)


SUTI_NINCS_RE = re.compile(r"could not find (\w+) cookies database", re.I)


class Munka:
    """Egyszerre egy letöltés fut; a felület ennek az állapotát kérdezi le."""

    def __init__(self):
        self.zar = threading.Lock()
        self.sorok = deque(maxlen=3000)
        self.kov = 0            # a következő sor sorszáma
        self.proc = None
        self.fut = False
        self.volt = False
        self.kod = None
        self.lista = False
        self.leallitva = False
        self.hibak = 0
        self.halad = {}
        self.naplo = None
        self.talalt = []        # a legutóbbi listázás videói
        self.js_hiba = False    # a YouTube lejátszó-védelmét nem sikerült feloldani
        self.korhatar = False   # korhatáros videó: bejelentkezés (süti) kell hozzá
        self.bot = False        # a YouTube bot-ellenőrzést kér (gyakori adatközponti címről)
        self.suti_hiba = False  # a böngésző sütijeit nem sikerült kiolvasni
        self.suti_nincs = ""    # ennek a böngészőnek nincs sütitára a gépen (a yt-dlp szerint)

    def indit(self, args, cfg, lista):
        with self.zar:
            if self.fut:
                raise Hiba("Már fut egy letöltés. Várd meg, vagy állítsd le.")
            cfg.mappa.mkdir(parents=True, exist_ok=True)
            naplo_mappa = cfg.mappa / "naplo"
            naplo_mappa.mkdir(exist_ok=True)
            most = datetime.datetime.now()
            self.naplo = open(naplo_mappa / f"{most:%Y-%m-%d_%H%M%S}.log", "w",
                              encoding="utf-8")
            self.naplo.write(f"# ytletöltő {VERZIO} – {most:%Y-%m-%d %H:%M:%S}\n"
                             f"# {shlex.join(args)}\n\n")
            try:
                self.proc = subprocess.Popen(
                    args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    stdin=subprocess.DEVNULL, text=True, encoding="utf-8",
                    errors="replace", bufsize=1,
                    env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"},
                    start_new_session=(os.name == "posix"))
            except OSError as e:
                self.naplo.close()
                raise Hiba(f"Nem sikerült elindítani a yt-dlp-t: {e}")
            self.sorok.clear()
            self.fut, self.volt, self.kod = True, True, None
            self.lista, self.leallitva, self.hibak, self.halad = lista, False, 0, {}
            self.js_hiba = self.korhatar = self.bot = self.suti_hiba = False
            self.suti_nincs = ""
            if lista:
                self.talalt = []
        threading.Thread(target=self._olvas, daemon=True).start()

    def _olvas(self):
        for nyers in self.proc.stdout:
            self._sor(nyers.rstrip("\r\n"))
        kod = self.proc.wait()
        with self.zar:
            self.fut, self.kod = False, kod
            self.naplo.write(f"\n# vége – kilépési kód: {kod}, hibák: {self.hibak}\n")
            self.naplo.close()

    def _sor(self, sor):
        with self.zar:
            m = HALAD_RE.match(sor)
            if m:   # a százalékos sorok csak az állapotot frissítik, a naplót nem töltik meg
                self.halad.update(szazalek=float(m.group(1)), meret=m.group(2),
                                  sebesseg=m.group(3) or "", eta=m.group(4) or "")
                return
            m = ELEM_RE.match(sor)
            if m:
                self.halad.update(elem=int(m.group(1)), osszes=int(m.group(2)),
                                  szazalek=0.0, fajl="")
            m = CEL_RE.match(sor)
            if m:
                self.halad.update(fajl=Path(m.group(1)).name, szazalek=0.0)
            if sor.startswith("ERROR:"):
                if FUL_HIANY_RE.search(sor):
                    sor = "WARNING:" + sor[len("ERROR:"):] + " (nincs ilyen füle, kihagyom)"
                else:
                    self.hibak += 1
            if JS_HIBA_RE.search(sor):
                self.js_hiba = True
            if KORHATAR_RE.search(sor):
                self.korhatar = True
            if BOT_RE.search(sor):
                self.bot = True
            if SUTI_HIBA_RE.search(sor):
                self.suti_hiba = True
                nincs = SUTI_NINCS_RE.search(sor)
                if nincs:
                    self.suti_nincs = nincs.group(1).lower()
            e = lista_elem(sor)
            if e:   # a választólistába kerül, a naplóban olvasható alak marad
                if len(self.talalt) < 5000:
                    self.talalt.append(e)
                sor = f"{e['cim']}  [{e['hossz'] or '?'}]"
            self.sorok.append(sor)
            self.kov += 1
            self.naplo.write(sor + "\n")

    def leallit(self):
        with self.zar:
            if not self.fut or not self.proc:
                return
            self.leallitva = True
            try:
                if os.name == "posix":
                    os.killpg(self.proc.pid, signal.SIGTERM)   # az ffmpeg-et is leállítja
                else:   # Windows: a gyerekfolyamatokkal (ffmpeg) együtt
                    subprocess.run(["taskkill", "/PID", str(self.proc.pid), "/T", "/F"],
                                   capture_output=True, timeout=10)
            except (OSError, subprocess.SubprocessError):
                pass

    def allapot(self, tol):
        with self.zar:
            elso = self.kov - len(self.sorok)
            tol = max(tol, elso)
            uj = list(self.sorok)[tol - elso:]
            return {"fut": self.fut, "volt": self.volt, "kod": self.kod,
                    "lista": self.lista, "leallitva": self.leallitva,
                    "hibak": self.hibak, "halad": dict(self.halad),
                    "sorok": uj, "kov": self.kov, "talalt_db": len(self.talalt),
                    "js_hiba": self.js_hiba, "korhatar": self.korhatar, "bot": self.bot,
                    "suti_hiba": self.suti_hiba, "suti_nincs": self.suti_nincs}

    def talalt_lista(self, cfg):
        with self.zar:
            elemek = [dict(e) for e in self.talalt]
        megvan = archivban(cfg)
        for e in elemek:
            e["megvan"] = e["id"] in megvan
        return {"videok": elemek, "fut": self.fut}


# ───────────────────────── Fájlok ─────────────────────────

def biztos_ut(cfg, rel):
    """Csak a letöltési mappán belüli, létező médiafájlt enged."""
    if not rel:
        raise Hiba("Hiányzó fájlnév.")
    gyoker = cfg.mappa
    cel = (gyoker / rel).resolve()
    if gyoker not in cel.parents or not cel.is_file() or cel.suffix.lower() not in MEDIA:
        raise Hiba("Nincs ilyen fájl.")
    return cel


def fajl_lista(cfg):
    """A letöltési mappa médiafájljai, legfeljebb két almappa mélyen."""
    ki, gyoker, atnezve = [], str(cfg.mappa), 0
    for mappa, almappak, fajlok in os.walk(gyoker):
        melyseg = 0 if mappa == gyoker else os.path.relpath(mappa, gyoker).count(os.sep) + 1
        almappak[:] = [] if melyseg >= 2 else [
            m for m in almappak if m != "naplo" and not m.startswith(".")]
        for nev in fajlok:
            atnezve += 1
            if os.path.splitext(nev)[1].lower() not in MEDIA:
                continue
            ut = Path(mappa) / nev
            try:
                st = ut.stat()
            except OSError:
                continue
            ki.append({"ut": ut.relative_to(gyoker).as_posix(), "meret": st.st_size,
                       "ido": int(st.st_mtime)})
        if atnezve > 50000:
            break
    ki.sort(key=lambda f: f["ido"], reverse=True)
    return ki[:300]


# ───────────────────────── Mappaválasztó ─────────────────────────

def teljes_ut(szoveg):
    """Szövegből útvonal; a nem teljes útvonal a program mappájához képest értendő."""
    szoveg = str(szoveg).strip()
    if not szoveg or len(szoveg) > 1000 or "\0" in szoveg:
        raise Hiba("Adj meg egy mappát.")
    p = Path(szoveg).expanduser()
    return (p if p.is_absolute() else PROG / p).resolve()


def mappa_lista(szoveg):
    p = teljes_ut(szoveg)
    while not p.is_dir() and p != p.parent:
        p = p.parent
    nevek = []
    try:
        for e in os.scandir(p):
            try:
                if e.is_dir() and not e.name.startswith("."):
                    nevek.append(e.name)
            except OSError:
                pass
    except OSError:
        pass
    meghajtok = []
    if os.name == "nt":
        meghajtok = [f"{b}:\\" for b in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if os.path.exists(f"{b}:\\")]
    return {"ut": str(p), "szulo": str(p.parent) if p.parent != p else "",
            "mappak": sorted(nevek, key=str.lower)[:500], "meghajtok": meghajtok}


def mappa_beallit(cfg, tarolo, szoveg):
    p = teljes_ut(szoveg)
    try:
        p.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise Hiba(f"Nem tudom létrehozni a mappát: {e.strerror or e}")
    if not os.access(p, os.W_OK):
        raise Hiba("Ebbe a mappába nincs írási jogod.")
    cfg.mappa = p
    tarolo.mappa_ment(p)


def uj_mappa(szulo, nev):
    szulo, nev = teljes_ut(szulo), str(nev).strip()
    if (not nev or nev in (".", "..") or len(nev) > 100
            or any(c in nev for c in '/\\:*?"<>|\0')):
        raise Hiba('A mappanévben nem lehet / \\ : * ? " < > | jel.')
    if not szulo.is_dir():
        raise Hiba("Nincs ilyen mappa.")
    try:
        (szulo / nev).mkdir(exist_ok=True)
    except OSError as e:
        raise Hiba(f"Nem tudom létrehozni: {e.strerror or e}")
    return str(szulo / nev)


# ───────────────────────── Megjegyzett beállítások ─────────────────────────

URLAP_KULCSOK = ("mennyit", "darab", "datum", "tartalom", "formatum", "minoseg", "felirat",
                 "nevsablon", "suti", "kulcstarto", "sutifajl", "archiv", "beagyaz", "szponzor",
                 "ekezet_nelkul")


class Tarolo:
    """A beállítások a program mellett, a ytletolto.json fájlban élnek (hordozható).
    Ha a program mappája nem írható, a ~/.config/ytletolto mappába kerülnek."""

    def __init__(self):
        self.zar = threading.Lock()
        helyben = PROG / "ytletolto.json"
        if helyben.is_file() or os.access(PROG, os.W_OK):
            self.fajl = helyben
        else:
            self.fajl = Path.home() / ".config" / "ytletolto" / "ytletolto.json"
        self.hordozhato = self.fajl == helyben
        try:
            self.adat = json.loads(self.fajl.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.adat = {}
        if not isinstance(self.adat, dict):
            self.adat = {}

    def _ment(self):   # zár alatt hívandó
        try:
            self.fajl.parent.mkdir(parents=True, exist_ok=True)
            ideigl = self.fajl.with_name(self.fajl.name + ".tmp")
            ideigl.write_text(json.dumps(self.adat, ensure_ascii=False, indent=2),
                              encoding="utf-8")
            os.replace(ideigl, self.fajl)
        except OSError:
            pass   # megjegyzés nélkül is működik

    def mappa(self):
        m = self.adat.get("mappa")
        if not isinstance(m, str) or not m:
            return None
        p = Path(m).expanduser()
        return p if p.is_absolute() else PROG / p

    def mappa_ment(self, p):
        try:   # a program mappáján belül viszonylagos útvonal: pendrive-on is megmarad
            szoveg = p.relative_to(PROG).as_posix()
        except ValueError:
            szoveg = str(p)
        with self.zar:
            self.adat["mappa"] = szoveg
            self._ment()

    def urlap(self):
        u = self.adat.get("urlap")
        return u if isinstance(u, dict) else {}

    def urlap_ment(self, o):
        tiszta = {k: o[k] for k in URLAP_KULCSOK
                  if isinstance(o.get(k), bool) or (isinstance(o.get(k), str) and len(o[k]) <= 300)}
        with self.zar:
            self.adat["urlap"] = tiszta
            self._ment()

    def korabbi(self):
        k = self.adat.get("korabbi")
        return [x for x in k if isinstance(x, str)][:15] if isinstance(k, list) else []

    def korabbi_hozzaad(self, cel):
        if not cel:
            return
        with self.zar:
            self.adat["korabbi"] = ([cel] + [x for x in self.korabbi() if x != cel])[:15]
            self._ment()


# ───────────────────────── Webszerver ─────────────────────────

class Belepesek:
    def __init__(self):
        self.zar = threading.Lock()
        self.jegyek = set()
        self.kudarcok = deque(maxlen=50)

    def tiltva(self):
        hatar = time.time() - 600
        with self.zar:
            return sum(1 for t in self.kudarcok if t > hatar) >= 10

    def kudarc(self):
        with self.zar:
            self.kudarcok.append(time.time())

    def uj(self):
        jegy = secrets.token_urlsafe(32)
        with self.zar:
            if len(self.jegyek) > 50:
                self.jegyek.clear()
            self.jegyek.add(jegy)
        return jegy

    def ervenyes(self, jegy):
        with self.zar:
            return bool(jegy) and jegy in self.jegyek

    def torol(self, jegy):
        with self.zar:
            self.jegyek.discard(jegy)


def kezelo_osztaly(cfg, munka, belepesek, tarolo):

    def csak_helyi():
        if not cfg.helyi:
            raise Hiba("Szerveren a mappát a --mappa kapcsoló vagy a YTL_MAPPA állítja be.")

    class Kezelo(BaseHTTPRequestHandler):
        server_version = "ytletolto/" + VERZIO
        sys_version = ""

        def log_message(self, *a):   # ne szemetelje tele a terminált
            pass

        # ── segédek ──
        def _json(self, adat, kod=200, fejlec=None):
            test = json.dumps(adat, ensure_ascii=False).encode("utf-8")
            self.send_response(kod)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(test)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (fejlec or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(test)

        def _jegy(self):
            suti = SimpleCookie(self.headers.get("Cookie", ""))
            return suti["ytl"].value if "ytl" in suti else ""

        def _jo_gazda(self):
            """Jelszó nélkül csak a saját gépről, a saját címén fogad kérést."""
            if cfg.jelszo:
                return True
            gazda = self.headers.get("Host", "")
            nev = gazda.rsplit(":", 1)[0] if not gazda.startswith("[") else gazda.split("]")[0][1:]
            return nev in HELYI_NEVEK

        def _belepve(self):
            return not cfg.jelszo or belepesek.ervenyes(self._jegy())

        def _test(self):
            if "application/json" not in self.headers.get("Content-Type", ""):
                raise Hiba("Hibás kérés.")
            hossz = int(self.headers.get("Content-Length", 0) or 0)
            if hossz > 65536:
                raise Hiba("Túl nagy kérés.")
            try:
                adat = json.loads(self.rfile.read(hossz) or b"{}")
            except ValueError:
                raise Hiba("Hibás kérés.")
            if not isinstance(adat, dict):
                raise Hiba("Hibás kérés.")
            return adat

        # ── GET ──
        def do_GET(self):
            if not self._jo_gazda():
                return self._json({"hiba": "Tiltott."}, 403)
            u = urlparse(self.path)
            q = parse_qs(u.query)
            try:
                if u.path == "/":
                    return self._html()
                if not self._belepve():
                    return self._json({"hiba": "Lépj be."}, 401)
                if u.path == "/api/info":
                    return self._json({
                        "verzio": VERZIO, "ytdlp": cfg.ytdlp_verzio, "ffmpeg": cfg.ffmpeg,
                        "ytdlp_legujabb": cfg.ytdlp_legujabb, "ytdlp_ut": cfg.ytdlp,
                        "frissites_mod": cfg.frissites_mod, "ellenorizve": cfg.ellenorizve,
                        "js": cfg.js_nev, "mappa": str(cfg.mappa), "helyi": cfg.helyi,
                        "jelszo": bool(cfg.jelszo), "urlap": tarolo.urlap(),
                        "korabbi": tarolo.korabbi(), "hordozhato": tarolo.hordozhato,
                        "linux": sys.platform.startswith("linux") and not cfg.android,
                        "windows": os.name == "nt", "android": cfg.android,
                        "kulcstartok": cfg.kulcstartok(), "bongeszok": cfg.bongeszok(),
                        "ujabb_verzio": None if cfg.android else ujabb_mellette()})
                if u.path == "/api/talalt":
                    return self._json(munka.talalt_lista(cfg))
                if u.path == "/api/allapot":
                    try:
                        tol = int(q.get("tol", ["0"])[0])
                    except ValueError:
                        tol = 0
                    return self._json(munka.allapot(tol))
                if u.path == "/api/mappak":
                    csak_helyi()
                    return self._json(mappa_lista(q.get("ut", [""])[0] or str(cfg.mappa)))
                if u.path == "/api/fajlok":
                    return self._json({"fajlok": fajl_lista(cfg)})
                if u.path == "/fajl":
                    return self._fajl(biztos_ut(cfg, q.get("ut", [""])[0]))
                self._json({"hiba": "Nincs ilyen oldal."}, 404)
            except Hiba as e:
                self._json({"hiba": str(e)}, 400)

        def _html(self):
            try:
                test = HTML_FAJL.read_bytes()
            except OSError:
                test = (f"<meta charset=utf-8><p>Hiányzik a kezelőfelület: "
                        f"<b>{HTML_FAJL.name}</b>. Tedd a program mellé.").encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(test)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(test)

        def _fajl(self, ut):
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(ut.stat().st_size))
            self.send_header("Content-Disposition",
                             "attachment; filename*=UTF-8''" + quote(ut.name))
            self.end_headers()
            try:
                with open(ut, "rb") as f:
                    shutil.copyfileobj(f, self.wfile, 1024 * 256)
            except (BrokenPipeError, ConnectionResetError):
                pass

        # ── POST ──
        def do_POST(self):
            if not self._jo_gazda():
                return self._json({"hiba": "Tiltott."}, 403)
            ut = urlparse(self.path).path
            try:
                o = self._test()
                if ut == "/api/belepes":
                    return self._belepes(o)
                if not self._belepve():
                    return self._json({"hiba": "Lépj be."}, 401)
                if ut == "/api/kilepes":
                    belepesek.torol(self._jegy())
                    return self._json({"ok": True},
                                      fejlec={"Set-Cookie": "ytl=; Path=/; Max-Age=0"})
                if ut == "/api/parancs":
                    return self._json({"parancs": shlex.join(parancs(o, cfg))})
                if ut == "/api/indit":
                    if not cfg.ytdlp:
                        raise Hiba("A yt-dlp nincs telepítve. Arch/Omarchy: "
                                   "sudo pacman -S yt-dlp ffmpeg")
                    args = parancs(o, cfg)
                    munka.indit(args, cfg, bool(o.get("lista")))
                    tarolo.korabbi_hozzaad(str(o.get("cel", "")).strip())
                    return self._json({"ok": True, "parancs": shlex.join(args)})
                if ut == "/api/urlap":
                    tarolo.urlap_ment(o)
                    return self._json({"ok": True})
                if ut == "/api/mappa":
                    csak_helyi()
                    if munka.fut:
                        raise Hiba("Letöltés közben nem lehet mappát váltani.")
                    mappa_beallit(cfg, tarolo, o.get("mappa", ""))
                    return self._json({"ok": True, "mappa": str(cfg.mappa)})
                if ut == "/api/ujmappa":
                    csak_helyi()
                    return self._json({"ok": True, "ut": uj_mappa(o.get("szulo", ""),
                                                                  o.get("nev", ""))})
                if ut == "/api/frissit":
                    if munka.fut:
                        raise Hiba("Letöltés közben nem lehet frissíteni.")
                    return self._json({"ok": True, **cfg.frissit()})
                if ut == "/api/leallit":
                    munka.leallit()
                    return self._json({"ok": True})
                if ut == "/api/torol":
                    biztos_ut(cfg, str(o.get("ut", ""))).unlink()
                    return self._json({"ok": True})
                self._json({"hiba": "Nincs ilyen művelet."}, 404)
            except Hiba as e:
                self._json({"hiba": str(e)}, 400)
            except OSError as e:
                self._json({"hiba": f"Fájlhiba: {e}"}, 500)

        def _belepes(self, o):
            if not cfg.jelszo:
                return self._json({"ok": True})
            if belepesek.tiltva():
                return self._json({"hiba": "Túl sok hibás próbálkozás. Várj 10 percet."}, 429)
            if not hmac.compare_digest(str(o.get("jelszo", "")).encode(), cfg.jelszo.encode()):
                belepesek.kudarc()
                time.sleep(1.5)
                return self._json({"hiba": "Hibás jelszó."}, 401)
            suti = f"ytl={belepesek.uj()}; Path=/; HttpOnly; SameSite=Strict; Max-Age=2592000"
            if self.headers.get("X-Forwarded-Proto", "") == "https":
                suti += "; Secure"
            self._json({"ok": True}, fejlec={"Set-Cookie": suti})

    return Kezelo


# ───────────────────────── Indítás ─────────────────────────

def main():
    p = argparse.ArgumentParser(
        description="ytletöltő – webes kezelőfelület a yt-dlp-hez. "
                    "Link nélkül indítva a böngészős felületet nyitja meg.")
    p.add_argument("cel", nargs="?", help="link vagy @csatornanév (ekkor a terminálban tölt le)")
    p.add_argument("--host", default=os.environ.get("YTL_HOST", "127.0.0.1"))
    p.add_argument("--port", type=int,
                   default=int(os.environ.get("YTL_PORT") or os.environ.get("PORT") or 8765))
    p.add_argument("--mappa", default=os.environ.get("YTL_MAPPA"),
                   help="ide menti a fájlokat (enélkül a felületen beállított mappába)")
    p.add_argument("--nincs-bongeszo", action="store_true", help="ne nyissa meg a böngészőt")
    t = p.add_argument_group("terminálos letöltés beállításai")
    t.add_argument("--formatum", choices=VIDEO + HANG, default="mp4")
    t.add_argument("--minoseg", choices=MINOSEG, default="1080")
    t.add_argument("--tartalom", choices=list(FULEK), default="videok")
    t.add_argument("--utolso", type=int, metavar="N", help="csak a legutóbbi N videó")
    t.add_argument("--ota", metavar="ÉÉÉÉ-HH-NN", help="csak az ennél újabb videók")
    t.add_argument("--felirat", choices=FELIRAT, default="nincs")
    t.add_argument("--szponzor", action="store_true", help="szponzorrészek kivágása")
    t.add_argument("--lista", action="store_true", help="csak felsorolja, nem tölt le")
    t.add_argument("--suti", choices=SUTI[1:], metavar="BÖNGÉSZŐ",
                   help="belépés a böngésző sütijeivel (korhatáros videóhoz): " + ", ".join(SUTI[1:]))
    t.add_argument("--kulcstarto", choices=KULCSTARTO, default="auto",
                   help="Linuxon a Chromium-félék kulcstartója (alap: auto = a program felismeri)")
    t.add_argument("--sutifajl", metavar="ÚT", help="Netscape-formátumú sütifájl (böngészőkiegészítő exportja)")
    t.add_argument("--nincs-frissites", action="store_true",
                   help="ne nézze meg induláskor, van-e újabb yt-dlp (és ne frissítse)")
    a = p.parse_args()

    for folyam in (sys.stdout, sys.stderr):   # Windows-konzolon se akadjon el az ékezeten
        try:
            folyam.reconfigure(errors="replace")
        except Exception:
            pass
    tarolo = Tarolo()
    cfg = Beallitas(a.host, a.port, a.mappa or tarolo.mappa() or alap_mappa(),
                    os.environ.get("YTL_JELSZO"))

    if a.cel:   # terminálos mód
        try:
            sys.stdout.reconfigure(line_buffering=True)   # az üzenetek sorrendben, a yt-dlp kimenete mellé
        except (AttributeError, ValueError):
            pass
        o = {"cel": a.cel, "formatum": a.formatum, "minoseg": a.minoseg,
             "tartalom": a.tartalom, "felirat": a.felirat, "szponzor": a.szponzor,
             "lista": a.lista, "mennyit": "mind", "suti": a.suti or "nincs",
             "kulcstarto": a.kulcstarto, "sutifajl": a.sutifajl or ""}
        if a.utolso:
            o.update(mennyit="utolso", darab=a.utolso)
        elif a.ota:
            o.update(mennyit="datum", datum=a.ota)
        try:
            args = parancs(o, cfg)
        except Hiba as e:
            sys.exit(f"Hiba: {e}")
        if a.suti and not a.sutifajl and cfg.bongeszok().get(a.suti) is False:
            vannak = ", ".join(b for b, van in cfg.bongeszok().items() if van) or "egyik ismert böngészőét sem"
            print(f"Figyelem: a(z) {a.suti} sütijeit nem találom ezen a gépen. Amit találtam: {vannak}.")
        if not cfg.ytdlp:
            sys.exit("A yt-dlp nincs telepítve. Arch/Omarchy: sudo pacman -S yt-dlp ffmpeg")
        if not a.nincs_frissites:   # ütemezett futásnál nincs, aki a gombra kattintson: itt magától megy
            legujabb = cfg.legujabb_lekerdez()
            if legujabb is None:
                print("A yt-dlp frissességét nem tudtam megnézni (nincs internet?), megyek tovább.")
            elif ujabb(legujabb, cfg.ytdlp_verzio):
                print(f"Újabb yt-dlp érhető el: {legujabb} (ez itt: {cfg.ytdlp_verzio}).")
                if cfg.frissites_mod == "sajat":
                    try:
                        r = cfg.frissit()
                        print("Frissítve:" if r["kod"] == 0 else "A frissítés nem sikerült:",
                              r["verzio"] or "?", "\n", r["kimenet"].splitlines()[-1] if r["kimenet"] else "")
                    except Hiba as e:
                        print(f"A frissítés nem sikerült: {e}")
                else:
                    print("Frissítsd így: " + cfg.frissites_parancs())
            else:
                print(f"yt-dlp {cfg.ytdlp_verzio}: friss.")
        cfg.mappa.mkdir(parents=True, exist_ok=True)
        args.remove("--newline")
        if LISTA_SOR in args:   # a terminálban olvasható lista kell, nem a felület gépi sora
            args[args.index(LISTA_SOR)] = "%(title)s  [%(duration_string|?)s]"
        print("»", shlex.join(args), "\n")
        sys.exit(subprocess.call(args))

    if not cfg.helyi and not cfg.jelszo:
        sys.exit("Nem a saját gépen (--host) csak jelszóval indul el.\n"
                 "Állíts be egyet:  YTL_JELSZO=\"hosszu-jelszo\" python "
                 f"{Path(__file__).name} --host {a.host}")
    try:
        cfg.mappa.mkdir(parents=True, exist_ok=True)
    except OSError as e:   # pl. Androidon visszavont tárhely-engedély: az alapmappával megy tovább
        print(f"A mentési mappa nem használható ({cfg.mappa}): {e.strerror or e}")
        cfg.mappa = Path(alap_mappa()).expanduser().resolve()
        cfg.mappa.mkdir(parents=True, exist_ok=True)
    cfg.ellenoriz()   # háttérben: van-e újabb yt-dlp

    # Ha a port foglalt (pl. fut még egy előző példány), a következő tízet próbálja.
    munka = Munka()
    kezelo = kezelo_osztaly(cfg, munka, Belepesek(), tarolo)
    szerver = None
    for port in range(a.port, a.port + 10):
        try:
            szerver = ThreadingHTTPServer((a.host, port), kezelo)
            break
        except OSError as e:
            if e.errno not in (98, 48, 10048, 10013) or port == a.port + 9:   # EADDRINUSE Linux/Mac/Win
                sys.exit(f"Nem tudom elindítani a {a.host}:{port} címen: {e.strerror or e}")
            print(f"A {port} port foglalt, próbálom a következőt.")
    szerver.daemon_threads = True
    cim = f"http://{'127.0.0.1' if cfg.helyi else a.host}:{port}/"
    print(f"ytletöltő {VERZIO} fut: {cim}\nMentés ide: {cfg.mappa}\n"
          f"Beállítások: {tarolo.fajl}\nLeállítás: Ctrl+C")
    if not cfg.ytdlp:
        print("Figyelem: a yt-dlp nincs telepítve (sudo pacman -S yt-dlp ffmpeg).")
    frissebb = None if cfg.android else ujabb_mellette()
    if frissebb:
        print(f"Figyelem: ez a {VERZIO}, de mellette újabb verzió is van: "
              f"{frissebb['verzio']} ({frissebb['mappa']}). Azt érdemes indítani.")
    if cfg.helyi and not a.nincs_bongeszo:
        threading.Timer(0.6, webbrowser.open, [cim]).start()
    if os.environ.get("YTL_STDIN_FIGYEL"):
        # Az indító alkalmazás nyitva tartja a bemenetet; ha bezárja (vagy megszűnik), a program
        # a futó letöltéssel együtt leáll, nem marad árván a háttérben.
        def szulo_figyel():
            try:
                while sys.stdin.buffer.read(4096):
                    pass
            except (OSError, ValueError):
                pass
            munka.leallit()
            time.sleep(0.5)
            os._exit(0)
        threading.Thread(target=szulo_figyel, daemon=True).start()
    try:
        szerver.serve_forever()
    except KeyboardInterrupt:
        print("\nLeállt.")


if __name__ == "__main__":
    main()
