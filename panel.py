"""
Pannello "Gemello Digitale" per AURA.

GUI del biografo conversazionale. Riceve `window` (la finestra principale) e
usa:
- window.open_tool_card(...)   per la card nella timeline
- window.set_state(...)        per l'avatar/stato
- window.model_combo           per sapere quale modello locale usare
- OllamaWorker                 per parlare col modello (stesso meccanismo chat)

La logica pura (prompt, parsing, salvataggio) vive in tools/gemello.py.
Il pannello e' autonomo: gestisce da solo il proprio worker e lo stato della
sessione, senza dipendere da metodi specifici di main.py oltre a quelli sopra.

API pubblica: build_gemello_panel(window) -> ToolCard
"""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QPushButton, QTextEdit, QVBoxLayout, QWidget,
)

# Worker Ollama: stessi due rami di import usati da main.py
try:
    from ai.ollama_client import OllamaWorker
except Exception:
    from ollama_client import OllamaWorker

# Logica del gemello: ramo tools.* una volta installato, flat in sviluppo
try:
    from tools.gemello import (
        carica_identita, salva_identita, merge_dati, aggiungi_riassunto,
        e_una_domanda, distilla_ritratto, aree_mancanti, parse_estrazione,
        build_specchio_prompt, build_biografo_prompt, build_riassunto_prompt,
        build_domanda_prompt,
    )
except Exception:
    from gemello import (  # type: ignore
        carica_identita, salva_identita, merge_dati, aggiungi_riassunto,
        e_una_domanda, distilla_ritratto, aree_mancanti, parse_estrazione,
        build_specchio_prompt, build_biografo_prompt, build_riassunto_prompt,
        build_domanda_prompt,
    )


# ============================================================
# Stili coerenti col resto di AURA
# ============================================================

STYLE_LOG = (
    "QTextEdit { background: #0b1220; color: #e2e8f0; border: 1px solid #1e293b; "
    "border-radius: 10px; padding: 10px; }"
)
STYLE_INPUT = (
    "QTextEdit { background: #1e293b; color: #f1f5f9; border: 1px solid #334155; "
    "border-radius: 8px; padding: 8px; }"
)
STYLE_BTN_PRIMARY = (
    "QPushButton { background: #2563eb; color: white; border-radius: 8px; "
    "padding: 8px 16px; font-weight: bold; } "
    "QPushButton:hover { background: #1d4ed8; } "
    "QPushButton:disabled { background: #475569; color: #cbd5e1; }"
)
STYLE_BTN_SECONDARY = (
    "QPushButton { background: #334155; color: #f1f5f9; border-radius: 8px; "
    "padding: 6px 12px; } "
    "QPushButton:hover { background: #475569; } "
    "QPushButton:disabled { background: #1e293b; color: #64748b; }"
)


def _qt_alive(window, card) -> bool:
    """La card e' ancora quella attiva nella finestra?"""
    try:
        return getattr(window, "active_tool_card", None) is card
    except RuntimeError:
        return False


def build_gemello_panel(window):
    card = window.open_tool_card(
        "Gemello Digitale",
        "Il tuo biografo personale, in locale",
        "🪞",
    )

    # Stato di sessione (vive finche' la card e' aperta)
    state = {
        "history": [],          # [{"role","content"}] della sessione corrente
        "busy": False,
    }

    # ---- Log conversazione ----
    log = QTextEdit()
    log.setReadOnly(True)
    log.setStyleSheet(STYLE_LOG)
    log.setMinimumHeight(240)
    log.setFont(QFont("Segoe UI", 10))

    def _append(chi: str, testo: str, colore: str):
        log.append(f'<b style="color:{colore}">{chi}:</b> {testo}<br>')
        sb = log.verticalScrollBar()
        sb.setValue(sb.maximum())

    def append_tu(t):
        _append("Tu", t, "#93c5fd")

    def append_gemello(t):
        _append("Gemello", t, "#c4b5fd")

    def append_info(t):
        log.append(f'<i style="color:#94a3b8">{t}</i><br>')

    # ---- Input ----
    input_box = QTextEdit()
    input_box.setStyleSheet(STYLE_INPUT)
    input_box.setPlaceholderText(
        "Raccontami qualcosa di te... oppure fammi una domanda su di te."
    )
    input_box.setFixedHeight(80)

    # ---- Pulsanti ----
    send_btn = QPushButton("Invia")
    send_btn.setStyleSheet(STYLE_BTN_PRIMARY)
    domanda_btn = QPushButton("💬 Domanda del giorno")
    domanda_btn.setStyleSheet(STYLE_BTN_SECONDARY)
    profilo_btn = QPushButton("📊 Profilo")
    profilo_btn.setStyleSheet(STYLE_BTN_SECONDARY)
    chiudi_btn = QPushButton("📖 Chiudi sessione")
    chiudi_btn.setStyleSheet(STYLE_BTN_SECONDARY)

    def set_busy(busy: bool):
        state["busy"] = busy
        for b in (send_btn, domanda_btn, profilo_btn, chiudi_btn):
            b.setEnabled(not busy)

    # ---- Chiamata al modello ----
    def ask_model(prompt: str, on_done):
        """Manda un singolo prompt al modello locale e richiama on_done(testo)."""
        model = ""
        try:
            model = window.model_combo.currentText().strip()
        except Exception:
            model = ""
        if not model:
            append_info("Nessun modello selezionato in AURA.")
            return

        set_busy(True)
        window.set_state("thinking", "il gemello riflette")

        worker = OllamaWorker(
            model_name=model,
            messages=[{"role": "user", "content": prompt}],
            stream=False,
        )
        # Teniamo un riferimento sul window per evitare il garbage collection.
        window._gemello_worker = worker

        def _finished(testo):
            set_busy(False)
            if not _qt_alive(window, card):
                return
            window.set_state("happy", "gemello pronto")
            on_done(testo)

        def _error(msg):
            set_busy(False)
            if not _qt_alive(window, card):
                return
            window.set_state("warning", "problema col modello")
            append_info(f"Errore dal modello: {msg}")

        worker.finished_response.connect(_finished)
        worker.error_response.connect(_error)
        worker.start()

    # ---- Handler: invio messaggio ----
    def on_send():
        if state["busy"]:
            return
        testo = input_box.toPlainText().strip()
        if not testo:
            return
        input_box.clear()
        append_tu(testo)
        state["history"].append({"role": "user", "content": testo})

        identita = carica_identita()
        storico = _format_history(state["history"])

        if e_una_domanda(testo):
            # MODALITA' SPECCHIO
            prompt = build_specchio_prompt(identita, storico, testo)

            def done(out):
                risposta = out.strip()
                append_gemello(risposta)
                state["history"].append({"role": "assistant", "content": risposta})

            ask_model(prompt, done)
        else:
            # MODALITA' BIOGRAFO
            prompt = build_biografo_prompt(identita, storico, testo)

            def done(out):
                nuovi_dati, risposta = parse_estrazione(out)
                if nuovi_dati:
                    try:
                        identita2 = carica_identita()
                        identita2 = merge_dati(identita2, nuovi_dati, testo)
                        salva_identita(identita2)
                        append_info("(ho aggiornato il tuo ritratto)")
                    except Exception as e:
                        append_info(f"(non sono riuscito a salvare: {e})")
                append_gemello(risposta)
                state["history"].append({"role": "assistant", "content": risposta})

            ask_model(prompt, done)

    # ---- Handler: domanda del giorno ----
    def on_domanda():
        if state["busy"]:
            return
        identita = carica_identita()
        prompt = build_domanda_prompt(identita)

        def done(out):
            append_gemello(out.strip())
            state["history"].append({"role": "assistant", "content": out.strip()})

        ask_model(prompt, done)

    # ---- Handler: profilo ----
    def on_profilo():
        identita = carica_identita()
        ritratto = distilla_ritratto(identita).replace("\n", "<br>")
        mancanti = aree_mancanti(identita)
        append_info("Ritratto attuale:")
        log.append(f'<span style="color:#cbd5e1">{ritratto}</span><br>')
        if mancanti:
            append_info("Ancora da esplorare: " + ", ".join(mancanti))

    # ---- Handler: chiudi sessione (riassunto a diario) ----
    def on_chiudi():
        if state["busy"]:
            return
        messaggi_utente = [m["content"] for m in state["history"] if m["role"] == "user"]
        if not messaggi_utente:
            append_info("Non abbiamo ancora parlato in questa sessione.")
            return
        identita = carica_identita()
        prompt = build_riassunto_prompt(identita, messaggi_utente)

        def done(out):
            riassunto = out.strip()
            try:
                identita2 = carica_identita()
                identita2 = aggiungi_riassunto(identita2, riassunto)
                salva_identita(identita2)
            except Exception as e:
                append_info(f"(non sono riuscito a salvare il riassunto: {e})")
            data_oggi = datetime.now().strftime("%d/%m/%Y")
            append_info(f"Sessione del {data_oggi}")
            append_gemello(riassunto)
            append_info("A domani.")
            state["history"] = []

        ask_model(prompt, done)

    send_btn.clicked.connect(on_send)
    domanda_btn.clicked.connect(on_domanda)
    profilo_btn.clicked.connect(on_profilo)
    chiudi_btn.clicked.connect(on_chiudi)

    # ---- Assemblaggio layout ----
    container = QWidget()
    v = QVBoxLayout(container)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(8)

    v.addWidget(log)
    v.addWidget(input_box)

    row1 = QHBoxLayout()
    row1.addWidget(send_btn)
    row1.addStretch()
    v.addLayout(row1)

    row2 = QHBoxLayout()
    row2.addWidget(domanda_btn)
    row2.addWidget(profilo_btn)
    row2.addWidget(chiudi_btn)
    row2.addStretch()
    v.addLayout(row2)

    card.add_content(container)

    # Messaggio di benvenuto
    identita = carica_identita()
    nome = identita.get("anagrafica", {}).get("nome", "")
    saluto = f"Ciao {nome}!" if nome else "Ciao!"
    append_gemello(
        f"{saluto} Sono il tuo Gemello Digitale, ora dentro AURA e in locale. "
        "Raccontami qualcosa di te, oppure chiedimi cosa so di te."
    )
    window.set_state("idle", "gemello pronto")
    return card


def _format_history(history: list[dict]) -> str:
    if not history:
        return ""
    righe = []
    for m in history[-12:]:
        chi = "Utente" if m["role"] == "user" else "Gemello"
        righe.append(f"{chi}: {m['content']}")
    return "\n".join(righe)
