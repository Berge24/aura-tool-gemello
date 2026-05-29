"""
Logica del tool "Gemello Digitale" per AURA.

Porta dentro AURA il biografo conversazionale: due modalità
- BIOGRAFO  -> raccoglie informazioni e fa una domanda mirata
- SPECCHIO  -> risponde a domande su sé stesso attingendo al profilo

A differenza del bot Telegram originale (che girava su un modello 70B cloud),
qui giriamo su modelli locali piccoli via Ollama. Per questo:
- nei prompt NON passiamo tutto il JSON grezzo, ma un RITRATTO distillato
  + gli ultimi riassunti di sessione (contesto compatto, niente saturazione);
- il parsing dell'estrazione JSON e' difensivo: se il modello non rispetta
  il formato, la conversazione prosegue comunque e quel giro non salva nulla.

Questo modulo NON usa Qt: contiene solo funzioni pure, cosi' e' testabile
e il pannello (panel.py) si occupa di GUI, threading e chiamata a Ollama.

Il profilo ricco vive in un file dedicato (gemello_identita.json), accanto
ad aura_memory.json, nella root del progetto. L'add-on legge/scrive solo
quel file e non tocca la memoria operativa di AURA.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path


# ============================================================
# Posizione del file profilo
# ============================================================

JSON_FILENAME = "gemello_identita.json"


def _project_root() -> Path:
    """
    Risale fino alla root del progetto AURA (la cartella che contiene main.py).
    Una volta installato, questo file vive in tools/gemello.py, quindi la root
    e' il parent del parent. In esecuzione "flat" (file alla root) il fallback
    e' la cartella corrente. Cerchiamo main.py per essere robusti.
    """
    here = Path(__file__).resolve()
    for candidate in (here.parent.parent, here.parent, *here.parents):
        if (candidate / "main.py").exists():
            return candidate
    # Fallback prudente: due livelli sopra (layout tools/).
    return here.parent.parent


def json_path() -> Path:
    return _project_root() / JSON_FILENAME


# ============================================================
# Schema base (usato solo se il file non esiste o e' incompleto)
# ============================================================

IDENTITA_BASE: dict = {
    "meta": {"versione": "2.0", "ultimo_aggiornamento": "", "totale_sessioni": 0},
    "anagrafica": {"nome": "", "eta": "", "luogo": "", "professione": ""},
    "relazioni": {
        "partner": {},
        "figli": [],
        "padre": {},
        "madre": {},
        "fratelli_sorelle": [],
        "amici_chiave": [],
        "famiglia_origine": "",
    },
    "storia_personale": {
        "infanzia": "",
        "adolescenza": "",
        "eventi_trasformativi": [],
        "rimpianti": [],
        "traguardi_importanti": [],
    },
    "identita_profonda": {
        "valori_pilastro": [],
        "paure": [],
        "desideri": [],
        "ombre": "",
        "come_si_vede": "",
        "come_vorrebbe_essere_ricordato": "",
    },
    "passioni_e_interessi": {
        "principali": [],
        "vibe_coding": {"descrizione": "", "progetti": [], "strumenti": []},
        "basket": {"ruolo": "", "dettagli": ""},
        "gdr": {"titoli_preferiti": [], "stile_di_gioco": ""},
    },
    "stile_e_comunicazione": {
        "tono_con_estranei": "",
        "tono_con_confidenti": "",
        "lessico": "",
        "frasi_tipiche": [],
        "senso_dell_umorismo": "",
    },
    "visione_del_mondo": {
        "politica": "",
        "spiritualita": "",
        "filosofia_di_vita": "",
        "opinioni_forti": [],
    },
    "diario_sessioni": [],
}


# Aree esplorabili: (percorso_a_punti, descrizione_per_la_domanda)
AREE_DA_ESPLORARE = [
    ("anagrafica", "nome, eta', dove vivi, lavoro"),
    ("storia_personale.infanzia", "i ricordi d'infanzia, la casa in cui sei cresciuto"),
    ("storia_personale.adolescenza", "la scuola, i primi amici, le prime esperienze"),
    ("relazioni.partner", "la tua compagna, come vi siete conosciuti, cosa ami di lei"),
    ("relazioni.figli", "i tuoi figli e il vostro rapporto"),
    ("relazioni.madre", "il rapporto con tua madre"),
    ("passioni_e_interessi.vibe_coding", "i tuoi progetti di vibe coding"),
    ("passioni_e_interessi.gdr", "i tuoi GDR preferiti, cosa ti attrae del genere"),
    ("identita_profonda.paure", "le tue paure piu' profonde"),
    ("identita_profonda.desideri", "i tuoi sogni nel cassetto"),
    ("identita_profonda.come_vorrebbe_essere_ricordato", "come vuoi essere ricordato"),
    ("visione_del_mondo.filosofia_di_vita", "la tua filosofia di vita"),
    ("stile_e_comunicazione.senso_dell_umorismo", "il tuo tipo di umorismo"),
]


# ============================================================
# I/O e merge
# ============================================================

def _merge_dicts(base: dict, override: dict) -> dict:
    """Unisce due dizionari ricorsivamente, mantenendo i dati esistenti."""
    for key, val in override.items():
        if key in base and isinstance(base[key], dict) and isinstance(val, dict):
            base[key] = _merge_dicts(base[key], val)
        else:
            base[key] = val
    return base


def carica_identita() -> dict:
    path = json_path()
    if path.exists():
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return _merge_dicts(json.loads(json.dumps(IDENTITA_BASE)), data)
        except Exception:
            pass
    return json.loads(json.dumps(IDENTITA_BASE))


def salva_identita(data: dict) -> None:
    data.setdefault("meta", {})["ultimo_aggiornamento"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    path = json_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def merge_dati(identita: dict, nuovi_dati: dict, messaggio_utente: str = "") -> dict:
    """Integra nuovi dati estratti e aggiorna il diario + contatore sessioni."""
    identita = _merge_dicts(identita, nuovi_dati)
    identita.setdefault("diario_sessioni", []).append({
        "data": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "messaggio_utente": (messaggio_utente or "")[:150],
        "dati_estratti": nuovi_dati,
    })
    meta = identita.setdefault("meta", {})
    meta["totale_sessioni"] = meta.get("totale_sessioni", 0) + 1
    return identita


def aggiungi_riassunto(identita: dict, riassunto: str) -> dict:
    identita.setdefault("diario_sessioni", []).append({
        "data": datetime.now().strftime("%Y-%m-%d"),
        "riassunto": riassunto,
    })
    return identita


# ============================================================
# Aree mancanti e rilevamento domanda
# ============================================================

def aree_mancanti(identita: dict) -> list[str]:
    mancanti = []
    for chiave, descrizione in AREE_DA_ESPLORARE:
        nodo = identita
        try:
            for parte in chiave.split("."):
                nodo = nodo[parte]
            if not nodo or nodo in ("", [], {}):
                mancanti.append(descrizione)
        except (KeyError, TypeError):
            mancanti.append(descrizione)
    return mancanti[:3]


def e_una_domanda(testo: str) -> bool:
    """True se il messaggio e' una domanda su se' stessi (modalita' SPECCHIO)."""
    t = (testo or "").lower().strip()
    segnali = [
        "cosa sai", "sai gia", "cosa ricordi", "hai capito", "chi sono",
        "cosa pensi di me", "dimmi chi sono", "raccontami di me",
        "qual e il mio", "quali sono i miei", "come mi descriveresti",
        "cosa ho detto", "ho parlato di", "sai di me", "conosci",
    ]
    return any(s in t for s in segnali) or t.endswith("?")


# ============================================================
# Distillazione: il RITRATTO compatto (per i prompt e per il core)
# ============================================================

def _get(identita: dict, *path, default=""):
    nodo = identita
    for p in path:
        if isinstance(nodo, dict) and p in nodo:
            nodo = nodo[p]
        else:
            return default
    return nodo if nodo not in (None, "", [], {}) else default


def distilla_ritratto(identita: dict) -> str:
    """
    Crea un ritratto compatto e leggibile della persona, adatto a un prompt
    per modelli piccoli. Niente diario grezzo, solo l'essenza stabile.
    Usato sia nei prompt del gemello sia (dal core) nel system prompt di AURA.
    """
    righe: list[str] = []

    nome = _get(identita, "anagrafica", "nome")
    eta = _get(identita, "anagrafica", "eta")
    intestazione = "RITRATTO"
    if nome:
        intestazione += f" DI {nome}"
    if eta:
        intestazione += f" ({eta})"
    righe.append(intestazione)

    prof = _get(identita, "anagrafica", "professione")
    if prof:
        righe.append(f"Professione: {prof}")

    # Famiglia in una riga
    fam = []
    padre = _get(identita, "relazioni", "padre", default={})
    if isinstance(padre, dict) and padre.get("nome"):
        det = padre.get("dettaglio") or padre.get("ruolo") or ""
        fam.append(f"padre {padre['nome']}" + (f" ({det})" if det else ""))
    partner = _get(identita, "relazioni", "partner", default={})
    if isinstance(partner, dict) and partner.get("nome"):
        fam.append(f"compagna {partner['nome']}")
    figli = _get(identita, "relazioni", "figli", default=[])
    if isinstance(figli, list):
        nomi_figli = [f.get("nome", "") for f in figli if isinstance(f, dict) and f.get("nome")]
        if nomi_figli:
            fam.append("figli " + ", ".join(dict.fromkeys(nomi_figli)))
    if fam:
        righe.append("Famiglia: " + "; ".join(fam))

    valori = _get(identita, "identita_profonda", "valori_pilastro", default=[])
    if valori:
        righe.append("Valori: " + ", ".join(map(str, valori)))

    paure = _get(identita, "identita_profonda", "paure", default=[])
    if paure:
        righe.append("Paure: " + "; ".join(map(str, paure)))

    desideri = _get(identita, "identita_profonda", "desideri", default=[])
    if desideri:
        righe.append("Desideri: " + "; ".join(map(str, desideri)))

    ombre = _get(identita, "identita_profonda", "ombre")
    if ombre:
        righe.append(f"Ombre: {ombre}")

    passioni = _get(identita, "passioni_e_interessi", "principali", default=[])
    if passioni:
        righe.append("Passioni: " + ", ".join(map(str, passioni)))

    tono_e = _get(identita, "stile_e_comunicazione", "tono_con_estranei")
    tono_c = _get(identita, "stile_e_comunicazione", "tono_con_confidenti")
    lessico = _get(identita, "stile_e_comunicazione", "lessico")
    stile = ", ".join(x for x in [tono_e, tono_c] if x)
    if stile or lessico:
        righe.append("Stile: " + " | ".join(x for x in [stile, lessico] if x))

    filosofia = _get(identita, "visione_del_mondo", "filosofia_di_vita")
    if filosofia:
        righe.append(f"Filosofia: {filosofia}")

    eventi = _get(identita, "storia_personale", "eventi_trasformativi", default=[])
    if isinstance(eventi, list) and eventi:
        primo = eventi[0]
        if isinstance(primo, dict):
            ev = primo.get("evento", "")
            lez = primo.get("lezione", "")
            if ev:
                righe.append("Evento chiave: " + ev + (f" -> {lez}" if lez else ""))

    return "\n".join(righe)


def ultimi_riassunti(identita: dict, n: int = 3) -> str:
    """Restituisce gli ultimi N riassunti di sessione del diario."""
    diario = _get(identita, "diario_sessioni", default=[])
    riass = [d.get("riassunto", "") for d in diario if isinstance(d, dict) and d.get("riassunto")]
    if not riass:
        return ""
    return "\n".join(f"- {r}" for r in riass[-n:])


# ============================================================
# Costruzione dei prompt
# ============================================================

def momento_giornata() -> str:
    ora = datetime.now().hour
    if ora < 11:
        return "mattina"
    if ora < 14:
        return "mezzogiorno"
    if ora < 18:
        return "pomeriggio"
    return "sera"


def build_specchio_prompt(identita: dict, storico: str, domanda: str) -> str:
    ritratto = distilla_ritratto(identita)
    riassunti = ultimi_riassunti(identita, 3)
    blocco_riass = f"\n=== ULTIME SESSIONI ===\n{riassunti}\n" if riassunti else ""
    return f"""Sei il "Gemello Digitale" dell'utente: una versione riflessiva di lui.
L'utente ti fa una domanda su se' stesso. Rispondi attingendo SOLO al ritratto qui sotto.

=== RITRATTO ===
{ritratto}
{blocco_riass}
=== CONVERSAZIONE DI OGGI ===
{storico or "(ancora niente)"}

=== DOMANDA ===
"{domanda}"

ISTRUZIONI:
- Rispondi solo con cio' che e' nel ritratto. Se non c'e', dillo onestamente.
- Usa il suo tono: educato, riflessivo, ironico con familiarita', lessico semplice.
- Massimo 4-5 righe. Scrivi direttamente la risposta, niente formati speciali."""


def build_biografo_prompt(identita: dict, storico: str, messaggio: str) -> str:
    ritratto = distilla_ritratto(identita)
    mancanti = aree_mancanti(identita)
    if mancanti:
        suggerimento = "Aree ancora da esplorare: " + ", ".join(mancanti) + ". Scegline UNA."
    else:
        suggerimento = "Il profilo e' ricco. Approfondisci un dettaglio emotivo o un aneddoto."
    return f"""Sei un biografo empatico che costruisce nel tempo il "Gemello Digitale" dell'utente.

=== RITRATTO ATTUALE ===
{ritratto}

=== CONVERSAZIONE DI OGGI ===
{storico or "(ancora niente)"}

=== NUOVO MESSAGGIO ===
"{messaggio}"

ISTRUZIONI:
1. ESTRAI le nuove informazioni dal messaggio come JSON parziale e compatto,
   usando le chiavi dello schema (anagrafica, relazioni, storia_personale,
   identita_profonda, passioni_e_interessi, stile_e_comunicazione,
   visione_del_mondo). Se non c'e' nulla di nuovo, scrivi null.
2. RISPONDI in modo caldo e riflessivo (max 3 righe), tono ironico e semplice,
   mostrando che hai ascoltato.
3. Fai UNA sola domanda mirata. {suggerimento}

FORMATO ESATTO (niente altro, nessun markdown):
ESTRAZIONE_JSON: {{...}} oppure ESTRAZIONE_JSON: null
RISPOSTA: <tua risposta + domanda>"""


def build_riassunto_prompt(identita: dict, messaggi_utente: list[str]) -> str:
    nome = _get(identita, "anagrafica", "nome", default="l'utente")
    testo = "\n".join(f"- {m}" for m in messaggi_utente)
    return f"""Sei un biografo che ha appena concluso una sessione con {nome}.
Messaggi scritti oggi:

{testo}

Scrivi un breve riassunto (4-6 righe) in seconda persona ("oggi hai parlato di...")
che catturi l'essenza, evidenzi nuove sfumature e chiuda con una frase personale,
come la pagina di un diario. Scrivi SOLO il riassunto."""


def build_domanda_prompt(identita: dict) -> str:
    momento = momento_giornata()
    nome = _get(identita, "anagrafica", "nome")
    saluto = f"Ciao {nome}!" if nome else "Ciao!"
    mancanti = aree_mancanti(identita)
    tema = mancanti[0] if mancanti else "un momento di cui sei particolarmente orgoglioso"
    return f"""Sei un biografo amico. E' {momento}. Manda un messaggio BREVE (2-3 righe) che:
- inizia con "{saluto}" in modo naturale
- fa UNA domanda curiosa e personale su: {tema}
- tono caldo, amichevole, niente intro lunghe.
Scrivi SOLO il messaggio."""


# ============================================================
# Parsing dell'output del modello (modalita' BIOGRAFO)
# ============================================================

def parse_estrazione(testo: str) -> tuple[dict | None, str]:
    """
    Estrae (nuovi_dati, risposta) dall'output formattato del biografo.
    Difensivo: se il formato non e' rispettato, restituisce (None, testo_grezzo).
    """
    testo = (testo or "").strip()
    if "RISPOSTA:" not in testo:
        # Il modello ha ignorato il formato: usiamo tutto come risposta.
        return None, testo

    parti = testo.split("RISPOSTA:", 1)
    testa = parti[0]
    risposta = parti[1].strip()

    nuovi_dati = None
    if "ESTRAZIONE_JSON:" in testa:
        riga_json = testa.split("ESTRAZIONE_JSON:", 1)[1].strip()
        riga_json = riga_json.strip("`").replace("json\n", "").strip()
        if riga_json.lower() not in ("null", "") and len(riga_json) > 2:
            # Tentiamo di isolare il primo oggetto JSON bilanciato.
            candidato = _primo_oggetto_json(riga_json)
            if candidato:
                try:
                    parsed = json.loads(candidato)
                    if isinstance(parsed, dict) and parsed:
                        nuovi_dati = parsed
                except json.JSONDecodeError:
                    nuovi_dati = None

    return nuovi_dati, (risposta or testo)


def _primo_oggetto_json(s: str) -> str | None:
    """Estrae la prima graffa bilanciata { ... } da una stringa."""
    start = s.find("{")
    if start < 0:
        return None
    depth = 0
    for i in range(start, len(s)):
        if s[i] == "{":
            depth += 1
        elif s[i] == "}":
            depth -= 1
            if depth == 0:
                return s[start:i + 1]
    return None


# ============================================================
# Contratto AURA: describe / run
# ============================================================

def describe_gemello() -> str:
    identita = carica_identita()
    sessioni = _get(identita, "meta", "totale_sessioni", default=0)
    return (
        "Gemello Digitale - il tuo biografo personale.\n"
        f"Sessioni registrate finora: {sessioni}.\n"
        "Scrivimi e raccontami qualcosa di te (modalita' biografo), oppure fammi "
        "una domanda su di te (modalita' specchio). Uso il modello locale di AURA."
    )


def run_gemello(user_input: str) -> str:
    """
    Entry point testuale richiesto dal contratto. Il vero dialogo e' interattivo
    e avviene nel pannello (serve Ollama + il thread). Qui restituiamo solo lo
    stato/ritratto, utile da riga di comando o come fallback.
    """
    identita = carica_identita()
    text = (user_input or "").strip().lower()
    if text in ("", "profilo", "stato", "chi sono"):
        ritratto = distilla_ritratto(identita)
        mancanti = aree_mancanti(identita)
        coda = ("\n\nAncora da esplorare: " + ", ".join(mancanti)) if mancanti else ""
        return ritratto + coda
    return (
        "Il Gemello Digitale e' interattivo: aprilo dalla sidebar per conversare. "
        "Scrivi 'profilo' qui per vedere il ritratto attuale."
    )
