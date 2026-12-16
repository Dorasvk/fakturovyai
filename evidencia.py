"""
Ročná evidencia nákladov na prefakturáciu: vystup/evidencia_RRRR.xlsx

- agent zapisuje/aktualizuje všetky nákladové doklady mesiaca so stĺpcom P (riadok = doklad, kľúč = ID);
  filtruj podľa stĺpca P
- stĺpce, ktoré vypĺňaš ručne (Komu, Prefakturované č. FA, Poznámka), agent NIKDY neprepíše
- učenie: vystup/ucenie.json – posledné rozhodnutie P pre každého dodávateľa
"""
import json
from datetime import date
from pathlib import Path

BASE = Path(__file__).resolve().parent
UCENIE = BASE / "vystup" / "ucenie.json"

STLPCE = ["ID", "Mesiac", "Dátum (DZP)", "Dodávateľ", "IČO", "Číslo dokladu", "Kategória",
          "Bez DPH", "DPH", "Spolu", "Mena", "P", "Komu", "Prefakturované č. FA", "Poznámka",
          "Doklad", "Stav"]
RUCNE = {"Komu", "Prefakturované č. FA", "Poznámka"}
SIRKY = {"ID": 6, "Mesiac": 9, "Dátum (DZP)": 11, "Dodávateľ": 30, "IČO": 11, "Číslo dokladu": 18,
         "Kategória": 14, "Bez DPH": 11, "DPH": 9, "Spolu": 11, "Mena": 6, "P": 5, "Komu": 20,
         "Prefakturované č. FA": 20, "Poznámka": 28, "Doklad": 40, "Stav": 10}


# ---------- učenie ----------
def nacitaj_ucenie():
    try:
        return json.loads(UCENIE.read_text())
    except Exception:
        return {}


def nauc(ucenie, dod_kluc, dodavatel, hodnota):
    if not dod_kluc:
        return
    ucenie[dod_kluc] = {"p": bool(hodnota), "dodavatel": dodavatel, "datum": date.today().isoformat()}
    UCENIE.write_text(json.dumps(ucenie, ensure_ascii=False, indent=1))


# ---------- Excel ----------
def _cislo(x):
    try:
        return round(float(str(x).replace(" ", "").replace(",", ".")), 2)
    except (TypeError, ValueError):
        return None


def _relativny(cesta: Path):
    """Odkaz relatívny k priečinku vystup/ (funguje aj po presune priečinka)."""
    try:
        return cesta.resolve().relative_to((BASE / "vystup").resolve()).as_posix()
    except ValueError:
        return cesta.resolve().as_uri()


def subor_evidencie(mesiac):
    return BASE / "vystup" / f"evidencia_{mesiac[:4]}.xlsx"


def zapis(mesiac, polozky, pref):
    """Zapíše doklady mesiaca do ročnej tabuľky. Vráti (nove, aktualizovane, odstranene, cesta)."""
    from openpyxl import Workbook, load_workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    cesta = subor_evidencie(mesiac)
    riadky = {}                 # ID -> dict
    if cesta.exists():
        wb = load_workbook(cesta)
        ws = wb.active
        hlav = [c.value for c in ws[1]]
        for r in ws.iter_rows(min_row=2, values_only=False):
            d = {hlav[i]: c.value for i, c in enumerate(r) if i < len(hlav) and hlav[i]}
            odkaz = r[hlav.index("Doklad")].hyperlink.target if "Doklad" in hlav and r[hlav.index("Doklad")].hyperlink else None
            d["_odkaz"] = odkaz
            if d.get("ID"):
                riadky[str(d["ID"])] = d

    vybrane = {}
    for p in polozky:
        if p["rozh"] == "VÝPIS":
            continue
        r = p.get("row", {})
        je_naklad = p["rozh"] in ("TLAČ", "? TLAČ") and r.get("smer") != "vydaná"
        if not (je_naklad or pref.get(p["subor"].name)):
            continue            # všetky nákladové doklady mesiaca + čokoľvek s P
        spolu, dph = _cislo(r.get("suma_spolu")), _cislo(r.get("suma_dph"))
        vybrane[p["sha"][:12]] = {
            "ID": p["sha"][:12], "Mesiac": mesiac,
            "Dátum (DZP)": r.get("dzp") or r.get("datum_vystavenia") or r.get("obdobie_od") or "",
            "Dodávateľ": r.get("dodavatel_nazov") or p["dodavatel"], "IČO": r.get("dodavatel_ico") or "",
            "Číslo dokladu": r.get("cislo_dokladu") or "", "Kategória": p["kat"],
            "Bez DPH": round(spolu - dph, 2) if spolu is not None and dph is not None else None,
            "DPH": dph, "Spolu": spolu, "Mena": r.get("mena") or "",
            "P": "áno" if pref.get(p["subor"].name) else "",
            "Doklad": p["subor"].name, "_odkaz": _relativny(p["subor"]),
            "Stav": "? overiť" if p["rozh"] == "? TLAČ" else "",
        }

    nove = aktualizovane = odstranene = 0
    for i, d in vybrane.items():
        if i in riadky and riadky[i].get("Mesiac") not in (None, "", mesiac):
            # doklad je zapísaný v inom mesiaci: presunieme ho sem, len ak sem patrí podľa dátumu
            if str(d["Dátum (DZP)"])[:7] != mesiac:
                continue
            riadky[i]["Mesiac"] = mesiac
        if i in riadky:
            for k in STLPCE:
                if k not in RUCNE:
                    riadky[i][k] = d[k]
            riadky[i]["_odkaz"] = d["_odkaz"]
            aktualizovane += 1
        else:
            riadky[i] = d
            nove += 1
    # riadky tohto mesiaca, ktoré už nespĺňajú podmienky a nemajú ručné údaje -> preč
    for i in list(riadky):
        d = riadky[i]
        if d.get("Mesiac") == mesiac and i not in vybrane and not any(d.get(k) for k in RUCNE):
            del riadky[i]
            odstranene += 1

    wb = Workbook()
    ws = wb.active
    ws.title = f"Evidencia {mesiac[:4]}"
    ws.append(STLPCE)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F3B2D")
        c.alignment = Alignment(vertical="center", wrap_text=True)
    for d in sorted(riadky.values(), key=lambda d: (str(d.get("Mesiac") or ""), str(d.get("Dátum (DZP)") or ""),
                                                    str(d.get("Dodávateľ") or ""))):
        ws.append([d.get(k) for k in STLPCE])
        row = ws.max_row
        bunka = ws.cell(row=row, column=STLPCE.index("Doklad") + 1)
        if d.get("_odkaz"):
            bunka.hyperlink = d["_odkaz"]
            bunka.font = Font(color="0563C1", underline="single")
        for k in ("Bez DPH", "DPH", "Spolu"):
            ws.cell(row=row, column=STLPCE.index(k) + 1).number_format = "#,##0.00"
        if d.get("P") == "áno":
            ws.cell(row=row, column=STLPCE.index("P") + 1).font = Font(bold=True)
    for k, w in SIRKY.items():
        ws.column_dimensions[get_column_letter(STLPCE.index(k) + 1)].width = w
    ws.freeze_panes = "D2"
    ws.auto_filter.ref = ws.dimensions
    try:
        wb.save(cesta)
    except PermissionError:
        raise RuntimeError(f"{cesta.name} je otvorený v Exceli – zavri ho a skús znova (w).")
    return nove, aktualizovane, odstranene, cesta
