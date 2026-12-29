# ytletöltő

Webes kezelőfelület a [yt-dlp](https://github.com/yt-dlp/yt-dlp) letöltőhöz: YouTube-videók, Shortsok, élő adások és egész csatornák mentése a saját gépre, böngészőből kezelve. Csak a Python beépített moduljait használja.

**Letöltés:** a [Kiadások](../../releases) oldalon ezek a csomagok vannak:

| Csomag | Kinek |
|---|---|
| `ytletolto_v-00N_windows-hordozhato.zip` | 64 bites Windows 10/11, semmit nem kell telepíteni (benne a Python, yt-dlp, ffmpeg, deno) |
| `ytletolto_v-00N_linux-hordozhato.zip` | 64 bites Linux, csak python3 kell (benne a yt-dlp, ffmpeg, deno) |
| `ytletolto_v-00N.zip` | bármely rendszer, a Pythont és az eszközöket magad telepíted |
| `ytletolto_v-00N_android.apk` | Android 7 vagy újabb telefon, táblagép; alkalmazásként települ, semmi más nem kell (v-005-től) |

Kicsomagolás után Windowson az `indit.bat`, Linuxon az `indit.sh` indítja. A részletes leírás az [OLVASSEL.txt](OLVASSEL.txt), a fejlesztés jegyzetei a [naplo](naplo/p1-ytletolto) mappában.

## Mit tud

- link vagy `@csatornanév` alapján letöltés; csatornánál csak a legutóbbi N videó vagy egy dátum óta
- videó (mp4, mkv) vagy hang (mp3, m4a, opus, flac), 480p-től 4K-ig, felirat, borítókép, fejezetek
- **Csak listázás**: a talált videók jelölőnégyzetes listája, a kijelöltek letöltése
- csatorna lejátszási listái almappákként
- korhatáros videók: belépés a böngésző sütijeivel vagy sütifájllal (Linuxon a kulcstartót magától felismeri), megjelöli, melyik böngésző nincs a gépen, a hibára a felület szól
- ami már megvan, azt kihagyja; haladás, napló, letöltött fájlok a felületen
- induláskor ellenőrzi, van-e újabb yt-dlp, egy gombbal frissít; a YouTube lejátszó-védelmének hibáját felismeri
- terminálból felület nélkül is fut (ütemezett letöltéshez), szerverként jelszóval
- **Androidon** alkalmazásként: a YouTube „Megosztás” gombjából kapja a linket, a háttérben tölt, a kész fájl a telefon lejátszójában nyílik; korhatáros videóhoz beépített YouTube-belépés

## Harmadik felek a hordozható csomagokban

A hordozható zipek és az androidos APK változatlan formában tartalmazzák: [Python](https://www.python.org/) (PSF licenc), [yt-dlp](https://github.com/yt-dlp/yt-dlp) (Unlicense), [FFmpeg](https://ffmpeg.org/) a [yt-dlp/FFmpeg-Builds](https://github.com/yt-dlp/FFmpeg-Builds) GPL-es buildjéből (forrás és licenc ott), [Deno](https://deno.com/) (MIT); az APK-ban Deno helyett [QuickJS](https://bellard.org/quickjs/) (MIT), a Python és az ffmpeg a YTDLnis csomagjaiból (GPL-3.0). Csak saját használatra, olyan tartalomhoz, amelynek letöltésére jogosult vagy.

Készítette: Claude (Anthropic), a tulajdonos kérései alapján, 2026-12.

## Android

Az [android](android) mappa az alkalmazás forrása (Kotlin, külső könyvtár nélkül). Az alkalmazás ugyanazt a `ytletolto_v-00N.py` programot futtatja a telefonon, a felületet egy beágyazott böngészőablak mutatja. A Python 3.14, a QuickJS és az ffmpeg androidos változata a [YTDLnis](https://github.com/deniscerri/ytdlnis) projekt kész csomagjaiból jön (Maven Central: `io.github.deniscerri:ytdlnis_packages.python`, `…ffmpeg`; GPL-3.0), a yt-dlp a fordításkor legfrissebb kiadás.

Az *Android (fordítás és emulátoros próba)* munkafolyamat lefordítja az APK-t, és Android-emulátoron (API 34 és 29) végigpróbálja: indulás, belépés-védelem, letöltés ffmpeg-gel a közös tárhelyre, leállítás, yt-dlp-frissítés, megosztott link, fájl megnyitása, kilépés. Az APK a futás *Artifacts* részéből tölthető le. Saját fordítás: `gradle -p android assembleRelease` (Android SDK és JDK 17 kell). Állandó aláírókulcs a tároló titkai között adható meg (`ANDROID_KULCSTAR_B64`, `ANDROID_KULCSTAR_JELSZO`, `ANDROID_KULCS_NEV`); enélkül alkalmi kulccsal készül, és új verzió előtt a régit törölni kell.

## Ellenőrzés Windowson

A hordozható Windows-csomagot a tároló *Windows-teszt (hordozható csomag)* munkafolyamata (GitHub Actions, Windows Server) próbálja végig: kicsomagolás, indítás az `indit.bat`-tal, a felület és a műveletek HTTP-n, leállítás futó yt-dlp mellett. Kézzel indítható az *Actions* fülön. Eredmények: `naplo/p1-ytletolto/szal-01_v-003.md`, t1-03.
