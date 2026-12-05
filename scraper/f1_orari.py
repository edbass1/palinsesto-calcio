"""Orari ufficiali delle sessioni F1 tramite il calendario OpenF1.

OpenF1 pubblica gli orari futuri delle sessioni, aggiornati quotidianamente
sulla base del sito ufficiale Formula 1. I timestamp dell'API sono UTC.
"""
import datetime as dt
import json
import re
import urllib.request
from zoneinfo import ZoneInfo

ROMA = ZoneInfo("Europe/Rome")
UTC = dt.timezone.utc
URL = "https://api.openf1.org/v1/sessions?year={}"
UA = "Mozilla/5.0 (compatible; PalinsestoCalcio/1.0)"
_CACHE = {}
ERRORE = None


def _data(s):
    if not s:
        return None
    try:
        x = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return x.replace(tzinfo=UTC) if x.tzinfo is None else x
    except (TypeError, ValueError):
        return None


def carica(anno):
    """Scarica una volta per anno le sessioni programmate; in errore restituisce []."""
    global ERRORE
    if anno in _CACHE:
        return _CACHE[anno]
    ERRORE = None
    req = urllib.request.Request(URL.format(int(anno)), headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            dati = json.loads(r.read().decode("utf-8"))
        if not isinstance(dati, list):
            raise ValueError("risposta API non valida")
        sessioni = [x for x in dati if isinstance(x, dict) and x.get("date_start")
                    and not x.get("is_cancelled", False)]
        _CACHE[anno] = sessioni
        return sessioni
    except Exception as e:  # noqa: BLE001 - il palinsesto deve continuare anche se l'API F1 non risponde
        ERRORE = f"{type(e).__name__}: {str(e)[:100]}"
        return []


def _tipo(testo):
    """Restituisce il tipo sessione canonico dal titolo/sottotitolo/descrizione EPG."""
    t = re.sub(r"\s+", " ", (testo or "").lower())
    if re.search(r"sprint\s*(?:qualifying|shootout)|(?:qualifiche?|qualifica(?:zione|zioni|ção|cao)?|calificari|calificări)\s+(?:della?\s+|da\s+|de\s+)?sprint", t):
        return "sprint_qualifying"
    m = (re.search(r"\bfp\s*([123])\b", t)
         or re.search(r"\b(?:free practice|practice|prove libere|prova libera|freie[sr]?s? training|training|essais libres|entrenamientos libres|vrije training|treino livre|treino|antrenamente libere|antrenament liber|antrenament)\s*([123])\b", t)
         or re.search(r"\b([123])\s*\.?\s*(?:freie[sr]?s? training|training|essais libres)\b", t))
    if m:
        return "practice" + m.group(1)
    if re.search(r"\b(qualifying|qualification|qualifica|qualifiche|qualificação|qualificacao|calificari|calificări|calificare|qualifikation|qualifications?)\b", t):
        return "qualifying"
    if re.search(r"\bsprint\b", t):
        return "sprint"
    if re.search(r"\b(race|gara|rennen|carrera|course|corrida|cursa|cursă)\b", t):
        return "race"
    return None


def abbina_vicina(testo, ts_epg, sessioni, max_distanza=60 * 60, margine=30 * 60):
    """Usa l'orario fonte solo per identificare la sessione se è molto vicino.

    Non riutilizza mai quell'orario nell'evento: restituisce comunque date_start
    del calendario. Utile per feed streaming che anticipano di pochi minuti.
    """
    try:
        ts_fonte = int(ts_epg)
    except (TypeError, ValueError, OverflowError):
        return None
    tipo = _tipo(testo)
    candidati = []
    for s in sessioni or []:
        inizio = _data(s.get("date_start"))
        if not inizio or (tipo and _tipo_sessione(s) != tipo):
            continue
        distanza = abs(inizio.timestamp() - ts_fonte)
        if distanza <= max_distanza:
            candidati.append((distanza, inizio))
    if not candidati:
        return None
    candidati.sort(key=lambda x: x[0])
    if len(candidati) > 1 and candidati[1][0] - candidati[0][0] < margine:
        return None
    return int(candidati[0][1].timestamp())


def tipo_da_testo(testo):
    """Tipo sessione riconosciuto nel titolo EPG o streaming, oppure None."""
    return _tipo(testo)


def _tipo_sessione(sessione):
    nome = str(sessione.get("session_name") or "")
    tipo = _tipo(nome)
    if tipo:
        return tipo
    nome = nome.lower()
    if "practice" in nome:
        m = re.search(r"([123])", nome)
        return "practice" + m.group(1) if m else None
    return None


def abbina(testo, ts_epg, sessioni):
    """Timestamp UTC ufficiale della sessione corrispondente, o None se ambigua/non trovata.

    L'EPG serve solo a identificare la sessione: fino a sei ore di anticipo; per un titolo
    con sessione esplicita ammette fino a tre ore di ritardo, per un titolo generico quindici minuti.
    mai scegliere a intuito tra FP1/FP2 o Sprint/Qualifiche.
    """
    if not sessioni:
        return None
    try:
        ts_tv = int(ts_epg)
    except (TypeError, ValueError, OverflowError):
        return None
    # La trasmissione può iniziare in anticipo; un titolo con sessione esplicita
    # può anche essere una differita, ma un programma generico non va confuso con
    # una sessione già terminata da molto tempo.
    tipo = _tipo(testo)
    ritardo_massimo = 3 * 3600 if tipo else 15 * 60
    vicine = []
    for s in sessioni:
        inizio = _data(s.get("date_start"))
        if inizio:
            delta = inizio.timestamp() - ts_tv
            if -ritardo_massimo <= delta <= 6 * 3600:
                vicine.append((s, inizio))
    if not vicine:
        return None
    if tipo:
        candidati = [(s, d) for s, d in vicine if _tipo_sessione(s) == tipo]
    else:
        candidati = vicine
    if len(candidati) != 1:
        return None
    return int(candidati[0][1].timestamp())
