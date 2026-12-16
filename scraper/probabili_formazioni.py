"""Probabili formazioni Serie A da Fantacalcio.it."""
import datetime as dt
import json
import re
import time
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

try:
    from unisci import norm_squadra, somiglianza
except ImportError:  # pragma: no cover
    from scraper.unisci import norm_squadra, somiglianza

URL = "https://www.fantacalcio.it/probabili-formazioni-serie-a"
CACHE = Path(__file__).resolve().parent.parent / "dati" / "cache_probabili_formazioni.json"
TTL = 30 * 60
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/129.0 Safari/537.36"
ALIAS = {
    "internazionale": "inter", "hellas verona": "verona", "atalanta bergamasca": "atalanta",
    "ac milan": "milan", "as roma": "roma", "ss lazio": "lazio", "juventus fc": "juventus",
    "udinese calcio": "udinese", "como 1907": "como",
}
MODULO = re.compile(r"^\d(?:-\d){2,3}$")


def chiave(nome):
    n = norm_squadra(nome or "")
    return ALIAS.get(n, n)


class Parser(HTMLParser):
    """Legge le sezioni squadra: intestazione, modulo e gli undici titolari prima della panchina."""
    def __init__(self, squadre):
        super().__init__(convert_charrefs=True)
        self.squadre = {chiave(x) for x in squadre}
        self.team = None
        self.heading = None
        self.in_heading = False
        self.module = ""
        self.players = []
        self.bench = False
        self.in_anchor = False
        self.anchor_text = []
        self.last_player = None
        self.out = {}

    def handle_starttag(self, tag, attrs):
        if tag in ("h3", "h4"):
            self._salva()
            self.in_anchor = False
            self.in_heading = True
            self.heading = []
        elif tag == "a" and self.team and self.module and not self.bench and not self.in_heading:
            self.in_anchor = True
            self.anchor_text = []

    def handle_endtag(self, tag):
        if tag in ("h3", "h4") and self.in_heading:
            name = " ".join(" ".join(self.heading).split())
            k = chiave(name)
            if k in self.squadre:
                self.team, self.module, self.players, self.bench = k, "", [], False
                self.last_player = None
            self.in_heading = False
            self.heading = None
        elif tag == "a" and self.in_anchor:
            name = " ".join(" ".join(self.anchor_text).split())
            if name and len(name) <= 42 and not re.search(r"campetto|fantacalcio|immagine", name, re.I):
                self.players.append({"nome": name, "percentuale": None})
                self.last_player = self.players[-1]
            self.in_anchor = False
            self.anchor_text = []

    def handle_data(self, data):
        s = " ".join(data.split())
        if not s:
            return
        if self.in_heading:
            self.heading.append(s)
            return
        if self.in_anchor:
            self.anchor_text.append(s)
            return
        if not self.team:
            return
        if MODULO.fullmatch(s) and not self.module:
            self.module = s
            return
        if s.lower() == "panchina":
            self.bench = True
            self.last_player = None
            return
        if self.last_player and re.fullmatch(r"\d{1,3}%", s):
            self.last_player["percentuale"] = int(s[:-1])
            return
        if self.module and len(self.players) >= 11:
            self._salva()

    def _salva(self):
        if self.team and self.module and len(self.players) >= 11:
            self.out[self.team] = {"modulo": self.module, "titolari": self.players[:11]}
        self.team = None
        self.module = ""
        self.players = []
        self.bench = False
        self.last_player = None

    def close(self):
        super().close()
        self._salva()


def scarica(squadre, cache_file=CACHE, log=print):
    try:
        c = json.loads(Path(cache_file).read_text(encoding="utf-8"))
        if time.time() - c.get("t", 0) < TTL and c.get("squadre"):
            return c["squadre"]
    except (OSError, ValueError, TypeError):
        pass
    req = urllib.request.Request(URL, headers={"User-Agent": UA, "Accept": "text/html"})
    with urllib.request.urlopen(req, timeout=25) as r:
        raw = r.read().decode("utf-8", "replace")
    p = Parser(squadre)
    p.feed(raw)
    p.close()
    if len(p.out) < min(8, len(set(chiave(x) for x in squadre))):
        raise ValueError(f"Fantacalcio: formazioni estratte insufficienti ({len(p.out)})")
    Path(cache_file).parent.mkdir(parents=True, exist_ok=True)
    Path(cache_file).write_text(json.dumps({"t": time.time(), "squadre": p.out}, ensure_ascii=False), encoding="utf-8")
    log(f"  Fantacalcio probabili formazioni: {len(p.out)} squadre")
    return p.out


def trova_squadra(nome, dati):
    k = chiave(nome)
    if k in dati:
        return dati[k]
    for key, value in dati.items():
        if somiglianza(k, key) >= 0.86:
            return value
    return None


def probabili_fantacalcio(squadre, log=print):
    try:
        return scarica(squadre, log=log)
    except Exception as ex:  # fonte facoltativa: non deve bloccare il palinsesto
        log(f"  Fantacalcio probabili formazioni: {ex}")
        return {}
