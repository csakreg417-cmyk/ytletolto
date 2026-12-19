#!/usr/bin/env python3
"""A ytletöltő androidos alkalmazásának gépi próbája emulátoron (GitHub Actions futtatja).

Telepíti a próba-APK-t, elindítja, megvárja a telefonon futó kiszolgálót, és az adb-n átirányított
porton végigpróbálja: belépés-védelem, /api/info, parancs, új mappa, letöltés a futtató gépről
(ffmpeg-gel), leállítás, yt-dlp-frissítés, megosztott link, kilépés az értesítésből. A YouTube-os
próbák tájékoztató jellegűek (az adatközponti címet a YouTube tilthatja).

Használat: emulator_proba.py PROBA.apk   (a futtató gépen a 8000-es porton legyen a proba.mp4)
Készítette: Claude (Anthropic) – 2026-12-19
"""
import base64
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

PKG = "io.github.csakreg417.ytletolto"
CIM = "http://127.0.0.1:18765"
CSAT = "https://www.youtube.com/@AJChristian_AJC"
hibak, suti = [], ""


def adb(*a, idokorlat=120, hibas_is=True):
    r = subprocess.run(["adb", *a], capture_output=True, text=True, timeout=idokorlat, errors="replace")
    if r.returncode != 0 and not hibas_is:
        raise RuntimeError(f"adb {' '.join(a)}: {r.stdout}{r.stderr}")
    return (r.stdout + r.stderr).strip()


def csoport(nev):
    print(f"::endgroup::\n::group::{nev}", flush=True)


def ell(felt, uzenet):
    print(("OK   " if felt else "HIBA ") + uzenet, flush=True)
    if not felt:
        hibak.append(uzenet)
    return bool(felt)


def keres(ut, test=None, sutivel=True, idokorlat=30):
    k = urllib.request.Request(CIM + ut)
    if sutivel and suti:
        k.add_header("Cookie", suti)
    if test is not None:
        k.data = json.dumps(test).encode()
        k.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(k, timeout=idokorlat) as v:
            return v.status, json.loads(v.read() or b"{}"), v.headers
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}"), e.headers
        except ValueError:
            return e.code, {}, e.headers


def var_vegere(mp):
    a = {}
    for _ in range(mp):
        a = keres("/api/allapot?tol=0")[1]
        if not a.get("fut"):
            return a
        time.sleep(1)
    return a


def kep(nev):
    """Képernyőkép kicsinyítve, base64-ben a naplóba (a naplóból visszaalakítható)."""
    try:
        png = subprocess.run(["adb", "exec-out", "screencap", "-p"], capture_output=True, timeout=30).stdout
        open(f"{nev}.png", "wb").write(png)
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", f"{nev}.png", "-vf", "scale=432:-1",
                        "-q:v", "9", f"{nev}.jpg"], check=True, timeout=30)
        b = base64.b64encode(open(f"{nev}.jpg", "rb").read()).decode()
        print(f"@@KEP {nev} {b} @@VEGE", flush=True)
    except Exception as e:
        print(f"::warning::képernyőkép ({nev}) nem sikerült: {e}")


def folyamatok():
    ki = adb("shell", "ps", "-A", "-o", "PID,PPID,NAME,ARGS")
    return [s for s in ki.splitlines() if "libpython" in s or "libffmpeg" in s or "libqjs" in s]


def main():
    global suti
    apk = sys.argv[1]
    print("::group::Telepítés és indítás", flush=True)
    print(adb("install", "-r", apk, idokorlat=300, hibas_is=False))
    print(adb("shell", "getprop", "ro.build.version.release"), adb("shell", "getprop", "ro.product.cpu.abi"))
    adb("shell", "appops", "set", PKG, "MANAGE_EXTERNAL_STORAGE", "allow")
    adb("shell", "pm", "grant", PKG, "android.permission.POST_NOTIFICATIONS")
    adb("logcat", "-c")
    t0 = time.time()
    print(adb("shell", "am", "start", "-W", "-n", f"{PKG}/.FoAblak"))
    adat = None
    for i in range(150):
        ki = adb("shell", "run-as", PKG, "cat", "files/szerver.json")
        if ki.startswith("{"):
            adat = json.loads(ki)
            break
        if i in (5, 20):
            kep(f"indulas{i}")
        time.sleep(2)
    if not ell(adat is not None, f"a kiszolgáló elindult a telefonon ({time.time() - t0:.0f} mp alatt)"):
        return
    print(adb("forward", "tcp:18765", f"tcp:{adat['port']}"))

    csoport("Belépés-védelem")
    kod = keres("/api/info", sutivel=False)[0]
    ell(kod == 401, f"jelszó nélkül az /api/info nem ad adatot (kód: {kod})")
    kod = keres("/api/belepes", {"jelszo": "rossz"}, sutivel=False)[0]
    ell(kod == 401, f"rossz jelszóval nincs belépés (kód: {kod})")
    kod, _, fej = keres("/api/belepes", {"jelszo": adat["jelszo"]}, sutivel=False)
    suti = (fej.get("Set-Cookie") or "").split(";")[0]
    ell(kod == 200 and suti.startswith("ytl="), "az alkalmazás jelszavával van belépés")

    csoport("/api/info")
    info = keres("/api/info")[1]
    print(json.dumps(info, ensure_ascii=False, indent=1))
    ell(info.get("verzio") == "v-005", f"verzió: {info.get('verzio')}")
    ell(info.get("android") is True and info.get("linux") is False, "Android-mód")
    ell(bool(info.get("ytdlp")), f"a yt-dlp fut a mellékelt Pythonnal, verziója: {info.get('ytdlp')}")
    ell(info.get("ffmpeg") is True, "ffmpeg megtalálva")
    ell(info.get("js") == "quickjs", f"JavaScript-futtató: {info.get('js')}")
    ell(info.get("frissites_mod") == "sajat", f"frissítés módja: {info.get('frissites_mod')}")
    ell(info.get("helyi") is True, "helyi mód (mappaválasztás engedélyezve)")
    mappa = info.get("mappa", "")
    ell(mappa == "/storage/emulated/0/Download/ytletolto", f"mentési mappa: {mappa}")
    kep("felulet")

    csoport("Parancs és új mappa")
    p = keres("/api/parancs", {"cel": CSAT, "nevsablon": "csatorna_listak", "mennyit": "utolso", "darab": "3",
                               "tartalom": "videok", "formatum": "mp4", "minoseg": "1080", "suti": "firefox"})[1]
    print(p.get("parancs"))
    par = p.get("parancs", "")
    ell(re.match(r"\S*/libpython\.so \S*/ytdlp/yt-dlp ", par), "a yt-dlp-t a mellékelt Python indítja")
    ell("--js-runtimes quickjs:" in par, "QuickJS átadva JS-futtatónak")
    ell("--ffmpeg-location" in par, "a mellékelt ffmpeg átadva")
    ell("--windows-filenames" in par, "a közös tárhelyen tiltott jelek kiszűrve (--windows-filenames)")
    ell("--cookies-from-browser" not in par, "böngésző-süti telefonon nincs (a mentett beállítás sem viszi be)")
    m = keres("/api/ujmappa", {"szulo": mappa, "nev": "Próba mappa ékezettel"})[1]
    ki = adb("shell", "ls", "-d", m.get("ut", "/nincs"))
    ell("Próba mappa" in ki and "No such" not in ki, f"az új mappa létrejött: {ki}")

    for formatum, veg in (("mp4", ".mp4"), ("mp3", ".mp3")):
        csoport(f"Letöltés a futtató gépről, {formatum} (yt-dlp + ffmpeg + közös tárhely)")
        nev = urllib.parse.quote('Próba: "videó"? ' + formatum + ".mp4")
        r = keres("/api/indit", {"cel": f"http://10.0.2.2:8000/{nev}", "formatum": formatum, "minoseg": "1080",
                                 "nevsablon": "cim", "mennyit": "mind", "archiv": False, "beagyaz": True})[1]
        print(r)
        a = var_vegere(180)
        print("\n".join(a.get("sorok", [])[-30:]))
        ell(a.get("fut") is False and a.get("kod") == 0 and a.get("hibak") == 0,
            f"a letöltés hibátlanul lefutott (kód: {a.get('kod')}, hibák: {a.get('hibak')})")
        fajlok = [f for f in keres("/api/fajlok")[1].get("fajlok", []) if formatum in f["ut"]]
        print(fajlok)
        ell(any(f["ut"].endswith(veg) and f["meret"] > 2000 for f in fajlok), f"a {veg} fájl megvan a mappában")
        ell(all(not re.search(r'[:"?*<>|]', f["ut"]) for f in fajlok), "a fájlnévben nincs tiltott jel")
    print(adb("shell", "ls", "-la", mappa))

    csoport("Leállítás futó yt-dlp mellett")
    keres("/api/indit", {"cel": CSAT, "lista": True, "mennyit": "mind", "tartalom": "mind"})
    time.sleep(4)
    elotte = keres("/api/allapot?tol=0")[1].get("fut")
    print("leállítás előtt fut:", elotte, *folyamatok(), sep="\n")
    keres("/api/leallit", {})
    a = var_vegere(25)
    ell(a.get("fut") is False, f"a munka leállt (kód: {a.get('kod')})")
    time.sleep(2)
    f = folyamatok()
    print(*f, sep="\n")
    ell(len(f) == 1, f"csak a kiszolgáló Pythonja maradt ({len(f)} folyamat)")
    if not elotte:
        print("::warning::A yt-dlp a leállítás előtt kilépett, a leállítást ez a futás nem próbálta ki igazán.")

    csoport("yt-dlp frissítése a felület gombjával (yt-dlp -U)")
    kod, r, _ = keres("/api/frissit", {}, idokorlat=300)
    print(kod, r)
    ell(kod == 200 and r.get("kod") == 0 and r.get("verzio"), f"a frissítés lefutott, verzió: {r.get('verzio')}")

    csoport("Tájékoztató: YouTube az emulátorról (adatközponti cím, a YouTube tilthatja)")
    try:
        keres("/api/indit", {"cel": CSAT, "lista": True, "mennyit": "utolso", "darab": "3", "tartalom": "videok"})
        a = var_vegere(150)
        print(f"listázás: kód={a.get('kod')} hibák={a.get('hibak')} talált={a.get('talalt_db')} js_hiba={a.get('js_hiba')} bot={a.get('bot')}")
        print("\n".join(a.get("sorok", [])[-15:]))
        if a.get("kod") != 0:
            print("::warning::A YouTube-listázás itt nem sikerült (adatközponti címről gyakori).")
        keres("/api/indit", {"cel": "https://www.youtube.com/watch?v=jNQXAC9IVRw", "formatum": "mp4",
                             "minoseg": "480", "nevsablon": "cim", "mennyit": "mind", "archiv": False})
        a = var_vegere(240)
        if a.get("fut"):
            keres("/api/leallit", {})
        print(f"letöltés: kód={a.get('kod')} hibák={a.get('hibak')} js_hiba={a.get('js_hiba')} bot={a.get('bot')}")
        print("\n".join(a.get("sorok", [])[-40:]))
        if a.get("kod") != 0:
            print("::warning::A YouTube-letöltés itt nem sikerült (adatközponti címről gyakori).")
        print(adb("shell", "ls", "-la", mappa))
    except Exception as e:
        print(f"::warning::A tájékoztató YouTube-próba hibával ért véget: {e}")

    csoport("Megosztott link (YouTube alkalmazás → Megosztás)")
    print(adb("shell", "am", "start", "-n", f"{PKG}/.FoAblak", "-a", "android.intent.action.SEND", "-t", "text/plain",
              "--es", "android.intent.extra.TEXT", "'Ezt nézd meg: https://youtu.be/jNQXAC9IVRw'"))
    time.sleep(4)
    kep("megosztas")
    adb("shell", "uiautomator", "dump", "/sdcard/ablak.xml")
    xml = adb("shell", "cat", "/sdcard/ablak.xml")
    ell("https://youtu.be/jNQXAC9IVRw" in xml, "a megosztott link a letöltő mezőjébe került")

    csoport("Kilépés az értesítésből")
    adb("shell", "cmd", "statusbar", "expand-notifications")
    time.sleep(3)
    kep("ertesites")
    adb("shell", "uiautomator", "dump", "/sdcard/ert.xml")
    xml = adb("shell", "cat", "/sdcard/ert.xml")
    ell("ytletöltő" in xml, "az értesítés látszik")
    m = re.search(r'text="Kilépés"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', xml, re.I)
    if not m:   # összecsukott értesítés: lenyitjuk
        m2 = re.search(r'text="ytletöltő"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', xml)
        if m2:
            x, y = (int(m2[1]) + int(m2[3])) // 2, (int(m2[2]) + int(m2[4])) // 2
            adb("shell", "input", "swipe", str(x), str(y), str(x), str(y + 400), "300")
            time.sleep(2)
            adb("shell", "uiautomator", "dump", "/sdcard/ert.xml")
            xml = adb("shell", "cat", "/sdcard/ert.xml")
            m = re.search(r'text="Kilépés"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', xml, re.I)
    if m:
        adb("shell", "input", "tap", str((int(m[1]) + int(m[3])) // 2), str((int(m[2]) + int(m[4])) // 2))
        time.sleep(8)
        f = folyamatok()
        print(*f, sep="\n")
        ell(len(f) == 0, f"kilépés után nem maradt futó program ({len(f)} folyamat)")
        ki = adb("shell", "dumpsys", "activity", "services", PKG)
        ell("Szolgaltatas" not in ki, "a háttérszolgáltatás leállt")
    else:
        print("::warning::A Kilépés gombot nem találtam az értesítésen, ezt a futás nem próbálta ki.")
        print(xml[:3000])
    adb("shell", "cmd", "statusbar", "collapse")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:   # a napló akkor is kerüljön ki
        import traceback
        traceback.print_exc()
        hibak.append(f"a próba megszakadt: {e}")
    print("::endgroup::\n::group::Az alkalmazás naplója (logcat)", flush=True)
    print(adb("logcat", "-d", "-v", "time", "-s", "ytletolto:*", "AndroidRuntime:E", "ActivityManager:W")[-20000:])
    print("::endgroup::", flush=True)
    if hibak:
        print(f"\n{len(hibak)} HIBA:", *hibak, sep="\n  ")
        sys.exit(1)
    print("\nMinden ellenőrzés rendben.")
