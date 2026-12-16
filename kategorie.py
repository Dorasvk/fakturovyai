"""Kategória nákladu podľa dodávateľa / predmetu (pravidlá; Claude ju pri nových dokladoch určí sám)."""
import re

# poradie je dôležité – prvé pravidlo, ktoré sedí, vyhráva
PRAVIDLA = [
    ("prenájom auta", r"europcar|hertz|sixt|avis|cars on booking|cars\.booking|rentalcars|požičovň|car rental"),
    ("ubytovanie",    r"hotel|ubytovan|booking|pension|penzi[oó]n|apartm|ospitalit|accommodation|recepcia|airbnb|hostel"),
    ("parkovanie",    r"parkdots|parking|parkovan|park & ride|garáž|garaz|easypark"),
    ("taxi",          r"\bbolt\b|bolt\.eu|uber|taxi|hopin|liftago|gerny|sazss"),
    ("letenky",       r"pelikan|pelican|letenk|austrian|ryanair|wizz|lufthansa|airline|airways|flight|boarding|letisk"),
    ("PHM",           r"\bomv\b|omv\.com|shell|slovnaft|orlen|\bmol\b|benzin|čerpac|tankov|phm"),
    ("diaľnice",      r"známk|dialnic|dálnic|mýto|myto|vignet|asfinag|edalnice|elektronicke-znamky"),
    ("MHD/vlak",      r"zssk|regiojet|leo express|\bmhd\b|linien|öbb|oebb|cestovn\w* lístok|vlak|railjet|dopravn\w* podnik"),
    ("telekom",       r"telekom|o2 slovakia|o2\.sk|o2 faktúra|orange slovensko|\b4ka\b|mcnet|swan|magio"),
    ("softvér/cloud", r"hetzner|google|microsoft|openai|anthropic|mailjet|contabo|webglobe|apple|github|adobe|"
                      r"stripe|journalclub|doklado|sk-nic"),
    ("materiál",      r"alza|thomann|houseland|knihy|libristo|drotik|euromotor|autogumy|mall\.sk|datart|nay"),
]
KATEGORIE = [k for k, _ in PRAVIDLA] + ["ostatné"]


def urci(riadok: dict) -> str:
    """riadok = záznam z faktury.csv (alebo údaje vyčítané z dokladu)."""
    if riadok.get("kategoria") in KATEGORIE:
        return riadok["kategoria"]
    text = " ".join(str(riadok.get(k) or "") for k in
                    ("dodavatel_nazov", "odosielatel_mailu", "predmet", "predmet_mailu", "subor")).lower()
    for kat, vzor in PRAVIDLA:
        if re.search(vzor, text, re.I):
            return kat
    return "ostatné"
