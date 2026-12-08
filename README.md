# ytletöltő

Webes kezelőfelület a [yt-dlp](https://github.com/yt-dlp/yt-dlp) letöltőhöz: YouTube-videók, Shortsok, élő adások és egész csatornák mentése a saját gépre, böngészőből kezelve. Csak a Python beépített moduljait használja.

**Letöltés:** a [Kiadások](../../releases) oldalon három csomag van:

| Csomag | Kinek |
|---|---|
| `ytletolto_v-00N_windows-hordozhato.zip` | 64 bites Windows 10/11, semmit nem kell telepíteni (benne a Python, yt-dlp, ffmpeg, deno) |
| `ytletolto_v-00N_linux-hordozhato.zip` | 64 bites Linux, csak python3 kell (benne a yt-dlp, ffmpeg, deno) |
| `ytletolto_v-00N.zip` | bármely rendszer, a Pythont és az eszközöket magad telepíted |

Kicsomagolás után Windowson az `indit.bat`, Linuxon az `indit.sh` indítja. A részletes leírás az [OLVASSEL.txt](OLVASSEL.txt), a fejlesztés jegyzetei a [naplo](naplo/p1-ytletolto) mappában.

## Mit tud

- link vagy `@csatornanév` alapján letöltés; csatornánál csak a legutóbbi N videó vagy egy dátum óta
- videó (mp4, mkv) vagy hang (mp3, m4a, opus, flac), 480p-től 4K-ig, felirat, borítókép, fejezetek
- **Csak listázás**: a talált videók jelölőnégyzetes listája, a kijelöltek letöltése
- csatorna lejátszási listái almappákként
- korhatáros videók: belépés a böngésző sütijeivel vagy sütifájllal (Linuxon a kulcstartót magától felismeri), a hibára a felület szól
- ami már megvan, azt kihagyja; haladás, napló, letöltött fájlok a felületen
- induláskor ellenőrzi, van-e újabb yt-dlp, egy gombbal frissít; a YouTube lejátszó-védelmének hibáját felismeri
- terminálból felület nélkül is fut (ütemezett letöltéshez), szerverként jelszóval

## Harmadik felek a hordozható csomagokban

A hordozható zipek változatlan formában tartalmazzák: [Python](https://www.python.org/) (PSF licenc), [yt-dlp](https://github.com/yt-dlp/yt-dlp) (Unlicense), [FFmpeg](https://ffmpeg.org/) a [yt-dlp/FFmpeg-Builds](https://github.com/yt-dlp/FFmpeg-Builds) GPL-es buildjéből (forrás és licenc ott), [Deno](https://deno.com/) (MIT). Csak saját használatra, olyan tartalomhoz, amelynek letöltésére jogosult vagy.

Készítette: Claude (Anthropic), a tulajdonos kérései alapján, 2026-12.

## Ellenőrzés Windowson

A hordozható Windows-csomagot a tároló *Windows-teszt (hordozható csomag)* munkafolyamata (GitHub Actions, Windows Server) próbálja végig: kicsomagolás, indítás az `indit.bat`-tal, a felület és a műveletek HTTP-n, leállítás futó yt-dlp mellett. Kézzel indítható az *Actions* fülön. Eredmények: `naplo/p1-ytletolto/szal-01_v-003.md`, t1-03.
