"""I workflow devono essere validi PER GITHUB, non solo come YAML.

Il 25/09 un commento a cui mancava il cancelletto ha rotto il workflow
degli Shorts. La riga era:

    Quante caricarne al giorno sta in config.yaml (shorts.al_giorno): quattro

e il controllo che facevo — yaml.safe_load — diceva verde. Giustamente:
quella riga E' YAML valido, diventa una chiave «Quante caricarne al giorno
sta in config.yaml (shorts.al_giorno)» che vale «quattro». E' GitHub a
rifiutarla, perche in cima a un workflow ci vanno solo certe chiavi.

Il guasto si e visto solo provando a far partire il workflow. Questa prova
lo trova prima, e senza rete: controlla che in cima a ogni workflow ci
siano solo le chiavi che GitHub conosce.

    python prove/workflow.py
"""
import re
import sys
from pathlib import Path

import yaml

RADICE = Path(__file__).resolve().parent.parent.parent
FLUSSI = sorted((RADICE / ".github" / "workflows").glob("*.yml"))

# Le chiavi ammesse in cima a un workflow. `True` e la sorpresa: YAML legge
# «on:» come il booleano vero, non come la stringa "on".
AMMESSE = {"name", "run-name", True, "on", "permissions", "env", "defaults",
           "concurrency", "jobs"}
OBBLIGATORIE = {"jobs"}

verdi = rotti = 0


def prova(nome, condizione, dettaglio=""):
    global verdi, rotti
    if condizione:
        verdi += 1
        print(f"  OK     {nome}")
    else:
        rotti += 1
        print(f"  ROTTO  {nome}  {dettaglio}")


prova("i workflow ci sono", len(FLUSSI) > 0, str(RADICE))
print()

for f in FLUSSI:
    testo = f.read_text(encoding="utf-8")
    try:
        d = yaml.safe_load(testo)
    except yaml.YAMLError as e:
        prova(f"{f.name}: si legge come YAML", False, str(e)[:120])
        continue

    if not isinstance(d, dict):
        prova(f"{f.name}: e una mappa", False, type(d).__name__)
        continue

    intruse = set(d) - AMMESSE
    prova(f"{f.name}: nessuna chiave che GitHub non conosce",
          not intruse,
          "probabile commento senza cancelletto -> " +
          "; ".join(repr(k)[:70] for k in intruse))

    prova(f"{f.name}: ha i jobs", OBBLIGATORIE <= set(d),
          f"chiavi trovate: {sorted(str(k) for k in d)}")

    for nome_job, job in (d.get("jobs") or {}).items():
        if not isinstance(job, dict):
            prova(f"{f.name}: il job {nome_job} e una mappa", False)
            continue
        prova(f"{f.name}: il job {nome_job} sa dove girare",
              "runs-on" in job or "uses" in job,
              f"chiavi: {sorted(job)}")

print()
# La riga vera che ha rotto tutto, tenuta come campione.
ROTTA = ("# in testa va bene\n"
         "Quante caricarne sta in config.yaml (shorts.al_giorno): quattro\n"
         "name: prova\n"
         "jobs:\n  x:\n    runs-on: ubuntu-latest\n")
letta = yaml.safe_load(ROTTA)
prova("la riga del 25/09 e YAML valido (per questo era sfuggita)",
      isinstance(letta, dict))
prova("ma questa prova la riconosce come intrusa",
      bool(set(letta) - AMMESSE),
      str(sorted(str(k) for k in letta)))

print()
# --- Chi lancia la fabbrica deve installare TUTTE le dipendenze ---------
# Il 25/09 il workflow degli Shorts installava tre pacchetti scelti a mano —
# quelli che servono a caricare un video — ed e morto su "No module named
# anthropic". src/main.py importa tutti i moduli in cima, anche quelli che
# quel comando non usa: un elenco curato a mano si rompe ogni volta che
# qualcuno aggiunge un import da un'altra parte.
for f in FLUSSI:
    testo = f.read_text(encoding="utf-8")
    if "src.main" not in testo:
        continue
    prova(f"{f.name}: installa da requirements.txt, non a mano",
          "requirements.txt" in testo,
          "lancia src.main ma si sceglie i pacchetti da solo")

print()
# --- Chi tocca le clip deve ricevere i segreti di R2 --------------------
# Terzo inciampo della stessa famiglia in un'ora: il passo gira, ma
# nell'ambiente gli manca qualcosa che il codice usa. Il 25/09 il workflow
# degli Shorts ha saltato tutte e 37 le clip con «non ricavo l'indirizzo
# ('R2_ACCOUNT_ID')»: i file stanno su R2 e i segreti non arrivavano.
for f in FLUSSI:
    testo = f.read_text(encoding="utf-8")
    tocca_clip = any(c in testo for c in ("src.main shorts",
                                          "src.main publish",
                                          "src.main ingest"))
    if not tocca_clip:
        continue
    prova(f"{f.name}: riceve i segreti di R2",
          "R2_ACCOUNT_ID" in testo and "R2_PUBLIC_BASE_URL" in testo,
          "scarica o carica clip ma non ha le credenziali di R2")

print("\n— NESSUNA ASSEGNAZIONE DA $( ) SENZA GUARDIA —")
# Il 5 e il 6/12 tre corse di ingest sono morte su questa riga sola:
#
#     uscita=$(curl -s --max-time 20 https://api.ipify.org)
#
# La shell dei passi e `bash -e`, e sotto -e un'assegnazione da sostituzione
# di comando che fallisce fa uscire il passo immediatamente, mentre una
# AND-list no:
#
#     bash -ec 'x=$(false); echo "non ci arrivo"'   → esce, 1
#     bash -ec 'false && y=si; echo "ci arrivo"'    → continua
#
# Quindi un ipify lento non bocciava il giro: ammazzava il passo a meta,
# DOPO che il tunnel era stato alzato. Nessuno lo abbassava piu e tutto il
# resto del job usciva dall'IP Cloudflare, da cui api.anthropic.com non si
# raggiunge. Tre corse perse e il 6/12 a zero Reel.
#
# E il motivo si leggeva nel log del passo DOPO, non in questo: ecco perche
# ci sono volute tre corse per vederlo.
RIGA = re.compile(r"^\s*[A-Za-z_][A-Za-z_0-9]*=\$\((?!\()")
for f in FLUSSI:
    for n, riga in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
        if not RIGA.match(riga):
            continue
        # Se la sostituzione continua sulla riga dopo (una pipeline spezzata)
        # il valore e quello dell'ULTIMO comando della pipe, che e un'altra
        # cosa: quelle si controllano a mano, non qui.
        if riga.count("$(") > riga.count(")"):
            continue
        prova(f"{f.name}:{n} {riga.strip()[:46]}",
              "|| true" in riga or "|| echo" in riga or "||:" in riga,
              "sotto `bash -e`, se il comando fallisce questa riga fa uscire "
              "il passo a meta invece di lasciare il valore vuoto")


# ---------------------------------------------------------------------------
# UN TUNNEL SENZA USCITA SI ABBASSA
#
# Misurato sulle corse 445-453, separazione totale: con un IP d'uscita vero
# (o senza tunnel) il feed si legge in 0,11-0,47 secondi, cinque volte su
# cinque; con l'IP d'uscita VUOTO il feed e morto, quattro volte su quattro —
# due corse cancellate dopo otto minuti (448, 449) e una salvata solo dalla
# scadenza sulla lettura (451). Nove su nove.
#
# Quando wg-quick dice di essere su ma ipify non risponde, il tunnel e un buco
# nero e ci passa dentro tutto: feed, Anthropic, yt-dlp. Tenerlo su non
# protegge niente, perche senza uscita non scarica neanche.
# ---------------------------------------------------------------------------
ingest = [f for f in FLUSSI if f.name == "reels-ingest.yml"][0]
testo_ingest = ingest.read_text(encoding="utf-8")
prova("l'IP d'uscita finisce in una variabile, non solo in un echo",
      'uscita=$(curl -s --max-time 15 https://api.ipify.org || true)'
      in testo_ingest,
      "se l'IP non si cattura non lo si puo controllare")
# CORRETTO L'1/01: la domanda non e piu «ipify risponde?» ma «YouTube
# risponde?». Il tunnel serve a una cosa sola — far uscire yt-dlp da un IP che
# YouTube non rifiuta — e «ipify muto» non e «YouTube muto»: da quella misura
# avevo dedotto troppo. Si abbassa solo quando non passa NIENTE.
prova("si chiede anche a YouTube, non solo a ipify",
      "https://www.youtube.com/generate_204" in testo_ingest,
      "e YouTube la cosa che il tunnel deve raggiungere, non ipify")
prova("e il tunnel resta su se passa almeno uno dei due",
      'if [ -n "${uscita}" ] || { [ -n "${yt}" ] && [ "${yt}" != "000" ]; }; then'
      in testo_ingest and "wg-quick down warp" in testo_ingest,
      "un tunnel che porta a YouTube va tenuto su anche senza ipify")
prova("e tutt'e due le risposte finiscono nel log",
      "YouTube risponde ${yt:-(niente)}" in testo_ingest,
      "se no domani mattina si torna a dedurre quale dei due era vero")
# IL 2/01: la seconda salita del tunnel nasce morta. La prima, nel passo di
# preparazione, era stata verificata buona due minuti prima; qui il tunnel
# sale e non passa niente («YouTube risponde 000»). Non so perche la sessione
# non regga il giu-e-su, quindi non lo invento: si riprova una volta e si
# misura.
prova("la salita del tunnel si riprova una volta",
      "for salita in 1 2; do" in testo_ingest
      and "lo riprovo una volta" in testo_ingest,
      "una sola salita andata male ferma tutta la lavorazione")
prova("e il log dice se il secondo tentativo ha recuperato",
      "Tunnel recuperato al secondo tentativo" in testo_ingest,
      "senza quella riga domani si torna a dedurre se la ripetizione serve")
# E IL DISPOSITIVO NUOVO, DAVVERO. Il messaggio «riprovo con un altro
# dispositivo» era li da mesi e non lo faceva: il dispositivo si registra solo
# se wgcf-account.toml e vuoto, e quel file arriva dalla cache. Tutt'e tre i
# giri riusavano lo stesso dispositivo morto.
prova("il dispositivo in cache si butta prima di riprovare",
      "rm -f /tmp/wgcf-account.toml" in testo_ingest,
      "se no «riprovo con un altro dispositivo» e una frase e basta")
prova("e si tira dritto invece di fallire",
      "lo abbasso e vado avanti senza" in testo_ingest,
      "senza tunnel yt-dlp prova dalla rete del runner, e dietro ci sono "
      "cookie, Apify e la cartella Drive")
prova("e la misura che lo giustifica sta scritta accanto",
      "Nove su nove" in testo_ingest and "0,11-0,47s" in testo_ingest,
      "un numero senza la misura dietro e un numero scelto a occhio")

print(f"\n  {verdi} verdi, {rotti} rotti")
sys.exit(1 if rotti else 0)
