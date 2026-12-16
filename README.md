# Faktúrový AI agent

Párovanie faktúr z Gmailu s pohybmi na účte (SLSP výpis v PDF).
Hybrid: pevná pipeline (sťahovanie, parsovanie, párovanie podľa VS a sumy) + AI agent na dohľadanie nespárovaných položiek.

**Gmail je pripojený len na čítanie (`gmail.readonly`)** – skript nič neodosiela ani nemaže.

## Rozbehnutie na novom počítači (macOS, Apple Silicon)

```bash
git clone git@github.com:Dorasvk/fakturovyai.git faktury-agent
cd faktury-agent
CONDA_SUBDIR=osx-arm64 conda create -n faktury python=3.12 -y
conda activate faktury
conda config --env --set subdir osx-arm64
pip install -r requirements.txt
mkdir -p secrets vstup vystup
```

Do `secrets/` treba ručne doplniť (nie sú v gite):
- `credentials.json` – OAuth klient (Desktop app) z Google Cloud projektu s Gmail API, scope `gmail.readonly`
- neskôr API kľúč Claude

Test prihlásenia:
```bash
python 0_test_gmail.py
```

## Použitie (mesačne)

```bash
conda activate faktury
cd ~/faktury-agent
python faktury.py              # predchádzajúci mesiac – všetko jedným príkazom
python faktury.py 2026-09      # konkrétny mesiac
python faktury.py --bez-gmailu # bez sťahovania, len vyčítanie + výber
python faktury.py --tlac       # rovno výber a tlač
```
Oranžová obrazovka = agent pracuje sám, zelená = výber a tlač, biela = platby z výpisu bez dokladu (čo dorobiť ručne) (výber šípkami, medzera, Enter = náhľad, t = tlač, q = koniec).

Nastavenia (dodávatelia, ignorovaní, tlačiareň, čo tlačiť celé, farby): `config.py`.
Heslo k ZIP výpisom SLSP: `secrets/zip_hesla.txt`. API kľúč Claude: `secrets/anthropic_key.txt`.

## Prefakturácia – stĺpec P a ročná evidencia

Vo výbere (`python faktury.py` alebo `python tlac.py`) má každý doklad **kategóriu** a stĺpec **P** (prefakturovať):
- `p` = P áno/nie na riadku, `+p9` / `-p3-7` + Enter = P pre čísla
- P agent predvyplní: podľa **tvojho posledného rozhodnutia pre dodávateľa** („P naučené“), inak podľa kategórie („P návrh“ – cestovné náklady, `config.PREFAKTURA_KATEGORIE`)
- `t` = **len tlač**, `w` = **len zápis** do `vystup/evidencia_RRRR.xlsx`, `q` = koniec (výber a P sa uložia)

`evidencia_RRRR.xlsx`: riadok = doklad (nákladové doklady mesiaca + všetko s P). Stĺpce **Komu**, **Prefakturované č. FA**, **Poznámka** vypĺňaš ty – agent ich nikdy neprepíše. Odkaz v stĺpci Doklad otvorí PDF.
Zápis bez výberu: `python tlac.py 2026-11 --zapis`. Učenie: `vystup/ucenie.json`, kategórie: `kategorie.py`.

## Čo nie je v repozitári
`secrets/`, `vstup/`, `vystup/`, všetky PDF, Excel a CSV súbory – výpisy a faktúry zostávajú len lokálne.

## Stav
- [x] Krok 0 – prostredie, prihlásenie do Gmailu
- [x] Krok 1 – sken Gmailu so skórovaním
- [x] Krok 2 – sťahovanie faktúr, rozbaľovanie ZIP
- [x] Krok 3 – vyčítanie údajov (Claude API), DZP, duplicity
- [x] Tlač – výber v termináli, 1. strana / celé, otočenie na výšku
- [x] Krok 4 – výpis SLSP: platby bez dokladu, výnimky v config.py
- [ ] Krok 5 – agent na nespárované položky
- [x] Prefakturácia: kategórie, stĺpec P, učenie, ročná evidencia v Exceli
- [ ] Pekné GUI
