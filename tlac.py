"""
Výber a tlač podkladov v Termináli.

Použitie:
    python tlac.py            # predchádzajúci mesiac, ovládanie šípkami
    python tlac.py 2026-09
    python tlac.py --text     # textový režim s príkazmi +9 / -10
    python tlac.py 2026-10 --zapis   # len zápis do evidencie, bez výberu

Šípkový režim:
    ↑ ↓ (PgUp PgDn)  pohyb        MEDZERNÍK  tlač áno/nie      p  prefakturovať (P) áno/nie
    +p9 / -p3-7      P napíš a potvrď Enterom
    +9 / -10 / +3-7  napíš a potvrď Enterom
    ENTER alebo o    náhľad       t          LEN tlač (s potvrdením)
    w                LEN zápis do evidencie (vystup/evidencia_RRRR.xlsx), nič netlačí
    r                návrh z kroku 3 (zruší ručné zmeny)
    q                koniec (výber sa uloží)

Textový režim – príkazy:
    +9        pridať č. 9 do tlače        -10      vyradiť č. 10
    +3-7      pridať rozsah               +9 +12 -4  viac naraz
    o 9       otvoriť č. 9 v Náhľade
    z         zobraziť zoznam znova       t        tlačiť (s potvrdením)
    q         koniec (výber sa uloží)

Tlač: faktúry 1. strana (dodávatelia v config.TLAC_CELE celé), výpis celý, čiernobielo, jednostranne.
Výber sa ukladá do vystup/RRRR-MM/vyber.json.
"""
import csv
import curses
import json
import locale
import re
import shutil
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import config
import evidencia
import kategorie
import tema

BASE = Path(__file__).resolve().parent
CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")


def mesiac_z_argumentov(args):
    for a in args:
        if re.fullmatch(r"\d{4}-\d{2}", a):
            return a
    prvy = date.today().replace(day=1)
    return f"{(prvy - timedelta(days=1)):%Y-%m}"


def najdi_subor(meno, koren):
    for d in (koren / "faktury", BASE / "vstup"):
        p = d / meno
        if p.exists():
            return p
    return None


def html_na_pdf(html: Path):
    pdf = html.with_suffix(".pdf")
    if pdf.exists():
        return pdf
    if not CHROME.exists():
        print(f"  ! Chýba Google Chrome – HTML sa nedá previesť: {html.name}")
        return None
    subprocess.run([str(CHROME), "--headless", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={pdf}", html.resolve().as_uri()],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
    return pdf if pdf.exists() else None


def otoc_na_vysku(pdf: Path, koren: Path) -> Path:
    """Ak má PDF strany na šírku, vytvorí kópiu otočenú na výšku (vystup/RRRR-MM/_tlac/)."""
    try:
        from pypdf import PdfReader, PdfWriter
        r = PdfReader(str(pdf))
        sirka = [p for p in r.pages if float(p.mediabox.width) > float(p.mediabox.height)
                 and (p.get("/Rotate") or 0) % 180 == 0]
        if not sirka:
            return pdf
        w = PdfWriter()
        for p in r.pages:
            if float(p.mediabox.width) > float(p.mediabox.height) and (p.get("/Rotate") or 0) % 180 == 0:
                p.rotate(90)
            w.add_page(p)
        ciel = koren / "_tlac"
        ciel.mkdir(exist_ok=True)
        out = ciel / pdf.name
        with open(out, "wb") as f:
            w.write(f)
        return out
    except Exception as e:
        print(f"  ! otočenie zlyhalo ({e}), tlačím originál")
        return pdf


EVIDENCIA = BASE / "vystup" / "vytlacene.json"
UCENIE = evidencia.nacitaj_ucenie()


def prepni_p(p, pref, hodnota=None):
    """Nastaví P položky a zapamätá si rozhodnutie pre dodávateľa."""
    meno = p["subor"].name
    pref[meno] = (not pref[meno]) if hodnota is None else hodnota
    if p["rozh"] not in ("VÝPIS", "duplicita", "NIE DOKLAD"):
        evidencia.nauc(UCENIE, p["dod"], p["dodavatel"], pref[meno])
        p["p_zdroj"] = "tvoje"


def norm(x):
    return re.sub(r"[^0-9a-z]", "", (x or "").lower())


def sha(p: Path):
    import hashlib
    return hashlib.sha256(p.read_bytes()).hexdigest()


def nacitaj_evidenciu():
    try:
        return json.loads(EVIDENCIA.read_text())
    except Exception:
        return {"sha": {}, "kluc": {}}


def zapis_do_evidencie(evid, polozka, mesiac):
    zaznam = {"datum": date.today().isoformat(), "mesiac": mesiac, "subor": polozka["subor"].name}
    evid["sha"][polozka["sha"]] = zaznam
    if polozka["kluc"]:
        evid["kluc"][polozka["kluc"]] = zaznam
    EVIDENCIA.write_text(json.dumps(evid, ensure_ascii=False, indent=1))


def najdi_v_evidencii(evid, polozka):
    return evid["sha"].get(polozka["sha"]) or (evid["kluc"].get(polozka["kluc"]) if polozka["kluc"] else None)


def nacitaj_polozky(koren):
    polozky = []
    csv_subor = koren / "faktury.csv"
    if not csv_subor.exists():
        sys.exit(f"Chýba {csv_subor} – najprv spusti: python 3_vycitaj.py")
    with open(csv_subor, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f, delimiter=";"):
            p = najdi_subor(r["subor"], koren)
            if not p:
                continue
            ext = p.suffix.lower()
            if ext in (".xml", ".isdoc"):
                continue  # XML sa netlačí ani nezobrazuje
            dup = r.get("duplicita", "")
            rozh = "duplicita" if dup.startswith("duplicita") else r["rozhodnutie"].replace("❓", "?")
            cele = any(d in r.get("odosielatel_mailu", "").lower() or d in p.name.lower() for d in config.TLAC_CELE)
            dod = norm(r.get("dodavatel_ico")) or norm(r.get("dodavatel_nazov"))[:12]
            cis = norm(r.get("cislo_dokladu"))
            kat = kategorie.urci(r)
            vhodny = rozh not in ("duplicita", "NIE DOKLAD", "MIMO")
            naucene = UCENIE.get(dod) if dod else None
            if naucene is not None and vhodny:
                p_def, p_zdroj = naucene["p"], "naučené"
            else:
                p_def = (kat in getattr(config, "PREFAKTURA_KATEGORIE", []) and r.get("smer") != "vydaná" and vhodny)
                p_zdroj = "návrh" if p_def else ""
            polozky.append({
                "kat": kat, "p_default": p_def, "p_zdroj": p_zdroj, "row": r, "dod": dod,
                "sha": sha(p), "kluc": f"{dod}|{cis}" if dod and cis else "",
                "subor": p, "rozh": rozh, "dzp": r.get("dzp") or r.get("datum_vystavenia") or "",
                "dodavatel": r.get("dodavatel_nazov") or r.get("odosielatel_mailu") or "?",
                "cislo": r.get("cislo_dokladu") or "", "suma": r.get("suma_spolu") or "",
                "mena": r.get("mena") or "", "dovod": r.get("dovod", ""), "dup": dup,
                "smer": r.get("smer", ""), "cele": cele,
                "default": rozh in ("TLAČ", "? TLAČ"),
            })
    for p in sorted((koren / "vypisy").glob("*.pdf")) if (koren / "vypisy").exists() else []:
        polozky.append({"kat": "", "p_default": False, "p_zdroj": "", "row": {}, "dod": "", "sha": sha(p), "kluc": "", "subor": p, "rozh": "VÝPIS", "dzp": "", "dodavatel": "výpis z účtu",
                        "cislo": p.stem, "suma": "", "mena": "", "dovod": "", "dup": "",
                        "smer": "", "cele": True, "default": True})
    evid = nacitaj_evidenciu()
    for p in polozky:
        z = najdi_v_evidencii(evid, p)
        p["tlacene"] = z
        if z:
            p["default"] = False
    return polozky


def info_text(p):
    info = p["dup"].replace("duplicita – tlačí sa ", "→ ") if p["dup"] else p["dovod"]
    if p["smer"] == "vydaná":
        info = "VYDANÁ · " + info
    if p["cele"] and p["rozh"] != "VÝPIS":
        info = "celá · " + info
    if p.get("p_zdroj") in ("naučené", "návrh"):
        info = f"P {p['p_zdroj']} · " + info
    if p.get("tlacene"):
        d = p["tlacene"]["datum"]
        info = f"UŽ TLAČENÉ {d[8:10]}.{d[5:7]}. ({p['tlacene']['mesiac']}) · " + info
    return info


def zobraz(polozky, vyber, pref):
    print(f"\n {'#':>3}  tlač  P    {'kategória':13} {'rozhodnutie':11} {'DZP':10}  {'dodávateľ':24} {'suma':>11}")
    print(" " + "-" * 100)
    for i, p in enumerate(polozky, 1):
        x = "[x]" if vyber[p["subor"].name] else "[ ]"
        pp = "[P]" if pref[p["subor"].name] else "[ ]"
        suma = f"{p['suma']} {p['mena']}".strip()
        info = info_text(p)
        print(f" {i:>3}  {x}  {pp}  {p['kat'][:13]:13} {p['rozh'][:11]:11} {p['dzp'][:10]:10}  {p['dodavatel'][:24]:24} "
              f"{suma[:11]:>11}  {info[:40]}")
    n = sum(1 for p in polozky if vyber[p["subor"].name])
    np_ = sum(1 for p in polozky if pref[p["subor"].name])
    print(f"\n Na tlač: {n} · prefakturovať (P): {np_}   (+9 -10 +3-7 · +p9 -p3-7 · o 9 · r návrh · z · t len tlač · w len zápis · q)")


def cisla(token, n):
    m = re.fullmatch(r"(\d+)(?:-(\d+))?", token)
    if not m:
        return []
    a = int(m.group(1)); b = int(m.group(2) or a)
    return [i for i in range(min(a, b), max(a, b) + 1) if 1 <= i <= n]


def tlac(polozky, vyber, mesiac=""):
    uloha = [p for p in polozky if vyber[p["subor"].name]]
    if not uloha:
        print("Nič nie je vybrané.")
        return
    print(f"\nTlačiareň: {config.TLACIAREN} · čiernobielo · jednostranne")
    for p in uloha:
        uz = "  << UŽ TLAČENÉ" if p.get("tlacene") else ""
        print(f"  {'celá' if p['cele'] else '1. str.':7} {p['subor'].name}{uz}")
    evid = nacitaj_evidenciu()
    znova = [p for p in uloha if p.get("tlacene")]
    if znova:
        print(f"\n! {len(znova)} z vybraných dokladov už bolo vytlačených.")
        odp = input("  Vytlačiť ich znova? (a = áno / n = vynechať ich / z = zrušiť tlač): ").strip().lower()
        if odp in ("z", ""):
            print("Zrušené.")
            return
        if odp not in ("a", "ano", "áno", "y"):
            uloha = [p for p in uloha if not p.get("tlacene")]
            for p in znova:
                vyber[p["subor"].name] = False
            if not uloha:
                print("Nič nové na tlač.")
                return
    if input(f"\nVytlačiť {len(uloha)} dokumentov? (a/n): ").strip().lower() not in ("a", "ano", "áno", "y"):
        print("Zrušené.")
        return
    archiv = BASE / "vystup" / mesiac / "rucna_tlac" / date.today().isoformat()
    archiv.mkdir(parents=True, exist_ok=True)
    poradie = len([x for x in archiv.iterdir() if x.is_file()])
    for p in uloha:
        subor = p["subor"]
        if subor.suffix.lower() == ".html":
            subor = html_na_pdf(subor)
            if not subor:
                continue
        subor = otoc_na_vysku(subor, p["subor"].parents[1] if p["subor"].parent.name in ("faktury", "vypisy") else BASE)
        volby = ["-o", "fit-to-page"] + ([] if p["cele"] else ["-o", "page-ranges=1"])
        poradie += 1
        try:   # kópia pre ručnú tlač – aj keby tlačiareň zlyhala
            shutil.copy2(subor, archiv / f"{poradie:02d}_{'CELA_' if p['cele'] else ''}{subor.name}")
        except OSError as e:
            print(f"  ! kópia do {archiv.name} zlyhala: {e}")
        r = subprocess.run(["lp", "-d", config.TLACIAREN, *config.TLAC_VOLBY, *volby, str(subor)],
                           capture_output=True, text=True)
        print(f"  {'OK' if r.returncode == 0 else 'X ' + r.stderr.strip()} {subor.name}")
        if r.returncode == 0:
            zapis_do_evidencie(evid, p, mesiac)
            p["tlacene"] = evid["sha"][p["sha"]]
            vyber[p["subor"].name] = False   # vytlačené -> odznačiť, nech sa netlačí dvakrát


# numerická klávesnica v "aplikačnom" režime posiela ESC O <znak>
NUMPAD = {"k": "+", "m": "-", "M": "\n", "n": ".", **{chr(ord("p") + i): str(i) for i in range(10)}}
NUMPAD_KODY = {curses.KEY_C1: "1", curses.KEY_C3: "3", curses.KEY_B2: "5",
               curses.KEY_A1: "7", curses.KEY_A3: "9", 580: "-", 579: "+"}


def citaj_klaves(scr):
    """Vráti (kód, znak). Rozumie slovenskej klávesnici aj numerickej klávesnici."""
    try:
        wk = scr.get_wch()
    except curses.error:
        return None, ""
    if isinstance(wk, int):
        z = NUMPAD_KODY.get(wk)
        if z:
            return ord(z), z
        return wk, ""
    if wk == "\x1b":                       # ESC – samostatný, alebo začiatok sekvencie numpadu
        scr.nodelay(True)
        try:
            dalsie = ""
            for _ in range(2):
                try:
                    dalsie += scr.get_wch()
                except curses.error:
                    break
        finally:
            scr.nodelay(False)
        if len(dalsie) == 2 and dalsie[0] == "O" and dalsie[1] in NUMPAD:
            z = NUMPAD[dalsie[1]]
            return ord(z), z
        return 27, ""
    return ord(wk) if len(wk) == 1 else -1, wk


def sipkovy_rezim(polozky, vyber, pref, uloz):
    """Vráti 't' ak chce používateľ tlačiť, inak None."""
    locale.setlocale(locale.LC_ALL, "")
    ZELENY = getattr(config, "TEMA", "normal") == "zeleny"

    def kresli(scr, kurzor, hore):
        scr.erase()
        vys, sir = scr.getmaxyx()
        n = sum(1 for p in polozky if vyber[p["subor"].name])
        np_ = sum(1 for p in polozky if pref[p["subor"].name])
        hlav = f" P: {np_} | ↑↓ · MEDZERA tlač · p prefakt. · +9 +p9 · ENTER náhľad · r návrh · t LEN TLAČ · w LEN ZÁPIS · q koniec"
        z = curses.color_pair(10) if ZELENY else 0
        scr.addnstr(0, 0, f" Vybraných na tlač: {n}/{len(polozky)}  |" + hlav, sir - 1, curses.A_BOLD | z)
        scr.addnstr(1, 0, f"  {'#':>3} tlač  P   {'kategória':13} {'rozhodnutie':11} {'DZP':10} {'dodávateľ':24} {'suma':>12}  info",
                    sir - 1, curses.A_UNDERLINE | z)
        riadkov = vys - 3
        for j, i in enumerate(range(hore, min(hore + riadkov, len(polozky)))):
            p = polozky[i]
            x = "[x]" if vyber[p["subor"].name] else "[ ]"
            pp = "[P]" if pref[p["subor"].name] else "[ ]"
            rozh = p["rozh"]
            suma = f"{p['suma']} {p['mena']}".strip()
            info = info_text(p)
            text = (f"  {i + 1:>3} {x} {pp}  {p['kat'][:13]:13} {rozh[:11]:11} {p['dzp'][:10]:10} "
                    f"{p['dodavatel'][:24]:24} {suma[:12]:>12}  {info}")
            attr = curses.A_NORMAL
            if ZELENY:
                if vyber[p["subor"].name]:
                    attr = curses.color_pair(11) | curses.A_BOLD
                else:
                    attr = curses.color_pair(12)
            elif curses.has_colors():
                if vyber[p["subor"].name]:
                    attr = curses.color_pair(1)
                elif p["rozh"] in ("MIMO", "NIE DOKLAD", "duplicita"):
                    attr = curses.color_pair(3)
                if p["rozh"].startswith("?"):
                    attr |= curses.A_BOLD
            if i == kurzor:
                attr |= curses.A_REVERSE
            scr.addnstr(2 + j, 0, text, sir - 1, attr)
        p = polozky[kurzor]
        scr.addnstr(vys - 1, 0, f" {p['subor'].name}", sir - 1, curses.A_DIM | z)
        scr.refresh()

    def beh(scr):
        nonlocal ZELENY
        curses.curs_set(0)
        # numerickú klávesnicu prepneme do "číselného" režimu -> posiela + - 0-9 ako bežné znaky
        sys.stdout.write("\033>")
        sys.stdout.flush()
        if curses.has_colors():
            curses.start_color(); curses.use_default_colors()
            curses.init_pair(1, curses.COLOR_GREEN, -1)
            curses.init_pair(3, 8 if curses.COLORS > 8 else curses.COLOR_WHITE, -1)
            if ZELENY:
                v256 = curses.COLORS >= 256
                cierna = 16 if v256 else curses.COLOR_BLACK
                f = lambda k, d: getattr(config, k, d) if v256 else curses.COLOR_GREEN
                curses.init_pair(10, f("FARBA_TEXT", 40), cierna)        # text, hlavička
                curses.init_pair(11, f("FARBA_VYBRANE", 46), cierna)     # vybrané
                curses.init_pair(12, f("FARBA_NEVYBRANE", 28), cierna)   # nevybrané
                scr.bkgd(" ", curses.color_pair(10))
        else:
            ZELENY = False
        kurzor, hore = 0, 0
        prikaz = ""
        while True:
            vys = scr.getmaxyx()[0]
            riadkov = max(1, vys - 3)
            if kurzor < hore:
                hore = kurzor
            elif kurzor >= hore + riadkov:
                hore = kurzor - riadkov + 1
            kresli(scr, kurzor, hore)
            if prikaz:
                vys2, sir2 = scr.getmaxyx()
                z = curses.color_pair(11) | curses.A_BOLD if ZELENY else curses.A_BOLD
                scr.addnstr(vys2 - 1, 0, f" > {prikaz}_   (Enter potvrdiť · Esc zrušiť)".ljust(sir2 - 1), sir2 - 1, z)
                scr.refresh()
            k, _ = citaj_klaves(scr)
            if k is None:
                continue
            # rozpísaný príkaz +9 / -3-7 / +2 +5
            if prikaz or k in (ord("+"), ord("-")):
                if k in (10, 13, curses.KEY_ENTER):
                    for t in re.findall(r"[+-]p?[\d-]+", prikaz):
                        for i in cisla(t.lstrip("+-p"), len(polozky)):
                            if t[1:2] == "p":
                                prepni_p(polozky[i - 1], pref, t[0] == "+")
                            else:
                                vyber[polozky[i - 1]["subor"].name] = t[0] == "+"
                    uloz()
                    prikaz = ""
                elif k == 27:
                    prikaz = ""
                elif k in (curses.KEY_BACKSPACE, 127, 8):
                    prikaz = prikaz[:-1]
                elif 0 <= k < 0x110000 and chr(k) in "+-0123456789 pP":
                    if chr(k) == "P":
                        k = ord("p")
                    prikaz += chr(k)
                continue
            if k in (curses.KEY_UP, ord("k")):
                kurzor = max(0, kurzor - 1)
            elif k in (curses.KEY_DOWN, ord("j")):
                kurzor = min(len(polozky) - 1, kurzor + 1)
            elif k == curses.KEY_PPAGE:
                kurzor = max(0, kurzor - riadkov)
            elif k == curses.KEY_NPAGE:
                kurzor = min(len(polozky) - 1, kurzor + riadkov)
            elif k == ord(" "):
                meno = polozky[kurzor]["subor"].name
                vyber[meno] = not vyber[meno]
                uloz()
                kurzor = min(len(polozky) - 1, kurzor + 1)
            elif k in (ord("p"), ord("P")):
                prepni_p(polozky[kurzor], pref)
                uloz()
            elif k in (ord("w"), ord("W")):
                return "w"
            elif k in (10, 13, curses.KEY_ENTER, ord("o")):
                subprocess.Popen(["open", str(polozky[kurzor]["subor"])])
            elif k == ord("r"):
                for p in polozky:
                    vyber[p["subor"].name] = p["default"]
                uloz()
            elif k == ord("t"):
                return "t"
            elif k == ord("q"):
                return None

    return curses.wrapper(beh)


def zapis_evidencie(mesiac, polozky, pref):
    try:
        nove, akt, ods, cesta = evidencia.zapis(mesiac, polozky, pref)
    except RuntimeError as e:
        print(f"\n! {e}")
        return
    np_ = sum(1 for p in polozky if pref[p["subor"].name])
    print(f"\nZapísané do {cesta.name}: nové {nove}, aktualizované {akt}, odstránené {ods} · P (prefakturovať): {np_}")
    print(f"  {cesta}")


def main():
    mesiac = mesiac_z_argumentov(sys.argv[1:])
    koren = BASE / "vystup" / mesiac
    polozky = nacitaj_polozky(koren)
    if not polozky:
        sys.exit("Nič na zobrazenie.")
    vyber_subor = koren / "vyber.json"
    ulozene = {}
    csv_subor = koren / "faktury.csv"
    if vyber_subor.exists() and vyber_subor.stat().st_mtime > csv_subor.stat().st_mtime:
        ulozene = json.loads(vyber_subor.read_text())
    vyber = {p["subor"].name: ulozene.get(p["subor"].name, p["default"]) for p in polozky}
    pref_subor = koren / "prefakturacia.json"
    try:
        pref_ulozene = json.loads(pref_subor.read_text())
    except Exception:
        pref_ulozene = {}
    pref = {p["subor"].name: pref_ulozene.get(p["subor"].name, p["p_default"]) for p in polozky}

    def uloz():
        vyber_subor.write_text(json.dumps(vyber, ensure_ascii=False, indent=1))
        pref_subor.write_text(json.dumps(pref, ensure_ascii=False, indent=1))

    if "--zapis" in sys.argv:
        uloz()
        zapis_evidencie(mesiac, polozky, pref)
        return

    if "--text" not in sys.argv:
        while True:
            akcia = sipkovy_rezim(polozky, vyber, pref, uloz)
            uloz()
            tema.obrazovka(tema.ZELENA)
            if akcia == "w":
                zapis_evidencie(mesiac, polozky, pref)
                if input("\nSpäť do výberu? (a/n): ").strip().lower() in ("a", "ano", "áno", "y"):
                    continue
            if akcia == "t":
                tlac(polozky, vyber, mesiac)
                uloz()
                if input("\nSpäť do výberu? (a/n): ").strip().lower() in ("a", "ano", "áno", "y"):
                    continue
            print("Výber uložený.")
            tema.koniec()
            return

    tema.obrazovka(tema.ZELENA)
    print(f"\nPodklady za {mesiac}")
    zobraz(polozky, vyber, pref)
    while True:
        try:
            cmd = input("\n> ").strip()
        except (EOFError, KeyboardInterrupt):
            cmd = "q"
        if not cmd:
            continue
        if cmd == "q":
            uloz(); print("Výber uložený."); tema.koniec(); return
        if cmd == "z":
            zobraz(polozky, vyber, pref); continue
        if cmd == "r":
            for p in polozky:
                vyber[p["subor"].name] = p["default"]
            uloz(); zobraz(polozky, vyber, pref); continue
        if cmd == "t":
            uloz(); tlac(polozky, vyber, mesiac); uloz(); continue
        if cmd == "w":
            uloz(); zapis_evidencie(mesiac, polozky, pref); continue
        if cmd.startswith("o"):
            for t in cmd[1:].split():
                for i in cisla(t, len(polozky)):
                    subprocess.run(["open", str(polozky[i - 1]["subor"])])
            continue
        zmena = False
        for t in re.findall(r"[+-]p?[\d-]+", cmd.lower()):
            for i in cisla(t.lstrip("+-p"), len(polozky)):
                if t[1:2] == "p":
                    prepni_p(polozky[i - 1], pref, t[0] == "+")
                else:
                    vyber[polozky[i - 1]["subor"].name] = t[0] == "+"
                zmena = True
        if zmena:
            uloz(); zobraz(polozky, vyber, pref)
        else:
            print(f"Nerozumiem alebo číslo mimo 1–{len(polozky)}. Príklady: +9  -10  +3-7  +p9  -p3-7  o 9  z  t  w  q")


if __name__ == "__main__":
    main()
