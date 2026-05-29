# Gemello Digitale — add-on per AURA 🪞

Porta dentro AURA il biografo conversazionale che costruisce e interroga il tuo
**Gemello Digitale**. È la versione locale (modello Ollama) del bot Telegram
originale che girava su Groq.

## Cosa fa

Due modalità, scelte in automatico dal messaggio:

- **BIOGRAFO** — quando racconti qualcosa: estrae le nuove informazioni, le
  salva nel profilo e ti fa una domanda mirata su un'area ancora poco esplorata.
- **SPECCHIO** — quando fai una domanda su di te ("cosa sai di me?", "chi sono?"):
  risponde attingendo al ritratto, con il tuo tono.

In più: **Domanda del giorno** (spunto proattivo), **Profilo** (mostra il
ritratto distillato + aree mancanti), **Chiudi sessione** (genera un riassunto
da diario e lo salva).

## File del pacchetto

| File | Ruolo |
|------|-------|
| `tool.json` | manifest dell'add-on |
| `logic.py` | logica pura: schema, I/O del profilo, prompt, parsing, distillazione |
| `panel.py` | GUI (`build_gemello_panel`), threading e chiamata a Ollama |
| `README.md` | questo file |

File di supporto (NON installati dal Marketplace, da gestire a mano):

| File | Ruolo |
|------|-------|
| `gemello_identita.json` | il tuo profilo (seed dai 42 sessioni del bot). Va messo nella **root di AURA** (accanto a `aura_memory.json`). |
| `system_prompt_PATCHED.py` | versione di `tools/system_prompt.py` con il ponte verso il gemello. |

## Dove vive il profilo

L'add-on legge/scrive **`gemello_identita.json`** nella root del progetto AURA.
Non tocca `aura_memory.json`: il gemello è autonomo e rimovibile pulito.

Lo schema è quello "umano" del bot (relazioni, storia_personale,
identita_profonda, passioni, stile, visione_del_mondo, diario_sessioni), così i
tuoi dati passano 1:1.

## Come AURA ti "capisce" (la patch al core)

L'add-on da solo è uno strumento a parte. Per far sì che **AURA in chat** usi il
ritratto, serve una piccola patch a `tools/system_prompt.py`:

- aggiunge `build_gemello_block()` che, **se** l'add-on è installato e il profilo
  ha sostanza, inietta nel system prompt un **ritratto distillato** (non il JSON
  grezzo: niente saturazione del contesto sui modelli piccoli);
- se l'add-on non c'è, è un **no-op**: AURA funziona esattamente come prima.

Usa `system_prompt_PATCHED.py` come riferimento (cerca i marker
`AURA_GEMELLO_BRIDGE_START/END`).

## Installazione (pipeline Marketplace)

1. Crea il repo GitHub `aura-tool-gemello` con `tool.json`, `logic.py`,
   `panel.py`, `README.md`.
2. Marketplace → installa da URL con un `tool_id` temporaneo, testa.
3. Copia `gemello_identita.json` nella root di AURA.
4. Applica la patch a `tools/system_prompt.py`.
5. Riavvia AURA: trovi **🪞 Gemello Digitale** nella sidebar.
6. Quando sei soddisfatto, reinstalla con il `tool_id` canonico `gemello`.

## Nota sui modelli locali

Il bot originale usava un modello da 70B. In locale AURA usa modelli piccoli
(es. `llama3.2:3b`). La parte **conversazionale** funziona bene; l'**estrazione
JSON strutturata** è meno affidabile su un 3B. Il parsing è difensivo: se il
modello ignora il formato, la conversazione prosegue e quel giro semplicemente
non salva nulla. Per un'estrazione migliore, punta AURA su un modello più
grande quando usi il gemello.

## Privacy

Tutto resta in locale: profilo su disco, conversazione sul modello Ollama della
tua macchina. Nessun dato esce verso il cloud.
