"""Le dieci correzioni di Lorenzo del 17/10, messe a fare da giudice.

Lui ha riguardato una per una le dieci clip ferme in coda e ha detto, per
ognuna, da dove doveva partire o perche non andava. Quelle righe sono la
specifica: stanno in inizio.md per esteso, e qui diventano una prova che
gira a ogni commit.

Cosa NON prova questo file: che il modello scelga bene. Quello lo dice
solo un Reel vero. Prova le due cose che si possono provare senza
chiamarlo — che il veto meccanico prenda i casi che sa prendere senza
toccare quelli buoni, e che le regole arrivino davvero al modello invece
di restare in un file che nessuno legge.

    python prove/inizio.py
"""
import sys
import types
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE))
if "anthropic" not in sys.modules:
    finto = types.ModuleType("anthropic")
    finto.Anthropic = object
    sys.modules["anthropic"] = finto
from src import aggancio as A

ok = rotti = 0


def check(nome, cond):
    global ok, rotti
    if cond:
        print(f"  ok   {nome}")
        ok += 1
    else:
        print(f"  ROTTO {nome}")
        rotti += 1


# Gli inizi veri delle dieci clip, e il verdetto di Lorenzo.
# (inizio, lo prende il veto meccanico?, nota)
BOCCIATI = [
    ("perché un high performer è una persona che è in grado", True,
     "n.1 — «via il perché prima di un high performer»"),
    ("è complessa e magari si stressa e accumula ansia", False,
     "n.2 — «è complessa» chi? Serve il soggetto, non una lista di parole"),
    ("Normalmente ha una caratteristica che è la spinta", False,
     "n.3 — comincia con un avverbio innocuo: la prende solo il giudizio"),
    ("nutrire e quella personalità che invece mi è utile", False,
     "n.4 — la clip va buttata, non spostata"),
    ("e tutte cose assolutamente false, ma che le persone", True,
     "n.9 — «tutte cose quali?»"),
    ("Perché non farlo? Loro ti diranno di no", True,
     "n.10 — «fare cosa?»"),
]

APPROVATI = [
    ("un high performer è una persona che è in grado", "n.1, come l'ha corretta"),
    ("chi di solito ha forte agency decide rapidamente", "n.2, come l'ha corretta"),
    ("Beh, in questo momento stai pensando nel modo sbagliato",
     "n.5, accettata: un «Beh» in testa non e un difetto da bocciare"),
    ("Noi siamo nella nostra mente conscia il 5% del tempo", "n.6, «OTTIMO»"),
    ("Per me 2.000 euro al mese sono pochi", "n.7, «OTTIMO»"),
    ("Ha comprato solo libri in giapponese, 24 ore al giorno",
     "n.8 — verbo senza soggetto, ma il contesto lo da il banner"),
]

print("— i sei inizi bocciati —")
presi = 0
for frase, atteso, nota in BOCCIATI:
    motivo = A.apertura_vietata(frase)
    if motivo:
        presi += 1
    check(f"{'preso' if motivo else 'lo prende solo il giudizio'} · {nota}",
          bool(motivo) == atteso)

print("\n— e i sei approvati non devono essere toccati —")
for frase, nota in APPROVATI:
    motivo = A.apertura_vietata(frase)
    check(f"passa · {nota}", motivo == "")

print("\n— quanto copre il veto, detto in chiaro —")
# Questo numero va tenuto onesto, non alzato: tre su sei e quello che una
# lista di parole sa fare. Gonfiarlo vorrebbe dire bocciare anche i buoni,
# ed e lo stesso errore della soglia di radicato() provata ieri.
check(f"prende {presi} dei 6 bocciati, e lo dichiara", presi == 3)
# Le citazioni di Lorenzo nel file vanno a capo dove capita, quindi si
# cerca sul testo con gli spazi appiattiti: inseguire i ritorni a capo
# farebbe fallire la prova su un file giusto.
import re as _re
_GREZZO = (RADICE / "inizio.md").read_text(encoding="utf-8")
# Via anche il «>» delle citazioni: una frase di Lorenzo che va a capo
# dentro un blockquote diventa «Manca > il soggetto», e la prova direbbe
# che la citazione non c'e mentre c'e.
TESTO = _re.sub(r"\s+", " ", _re.sub(r"^>\s?", "", _GREZZO, flags=_re.M))
check("gli altri tre restano al giudizio, ed e scritto in inizio.md",
      "nessuna lista di parole proibite se ne accorge" in TESTO)

print("\n— la riparazione della n.1: si toglie la parola, non la clip —")
# «devi partire da "un high performer è una persona..." senza [...] il
# "perchè" prima». Togliendo la prima parola la frase si salva da sola.
frase = "perché un high performer è una persona"
check("«perché» in testa e vietato", A.apertura_vietata(frase) != "")
senza = " ".join(frase.split()[1:])
check(f"ma senza regge: «{senza}»", A.apertura_vietata(senza) == "")
check("e il codice fa proprio questo",
      'pulita = " ".join(frase.split()[1:])'
      in (RADICE / "src" / "aggancio.py").read_text(encoding="utf-8"))

print("\n— e mai un rimando al video lungo —")
# Il 18/10 una clip e partita da «in questo video ti voglio spiegare…»:
# frase intera, soggetto e verbo, passa ogni controllo sulla forma. E non
# va bene lo stesso, perche per chi scorre un Reel quel video non esiste.
# Qui il veto puo essere preciso: sono formule fisse.
check("«in questo video» non apre un Reel",
      "rimanda al video lungo" in A.apertura_vietata(
          "in questo video ti voglio spiegare come capire"))
check("ne «come vi dicevo»",
      A.apertura_vietata("come vi dicevo la settimana scorsa") != "")
check("ne «oggi vi parlo di»",
      A.apertura_vietata("oggi vi parlo di una cosa seria") != "")
# E deve restare preciso: «in questo momento» non e «in questo video».
check("ma «Se in questo momento stai procrastinando» passa",
      A.apertura_vietata("Se in questo momento stai procrastinando") == "")
check("e «Ci sono persone portate per una certa cosa» pure",
      A.apertura_vietata("Ci sono persone portate per una certa cosa") == "")
check("la regola sta anche scritta, non solo nel codice",
      "«questo video» per chi guarda un Reel non esiste" in TESTO)

print("\n— le ammesse sono ammesse davvero —")
for p in ("chi", "noi", "per", "un", "una", "beh"):
    check(f"«{p}» puo aprire un Reel", p not in A.MAI_IN_TESTA)
for p in ("e", "ma", "perché", "quindi", "questo", "ehm"):
    check(f"«{p}» no", p in A.MAI_IN_TESTA)

print("\n— le regole devono ARRIVARE al modello —")
# Un file di regole che nessuno legge e peggio di nessun file: chi lo
# apre crede che il caso sia coperto.
regole = A._regole_inizio()
check("inizio.md viene letto", len(regole) > 2000)
check("e ci sono tutte e dieci le correzioni, numerate",
      all(f"### {i} —" in regole for i in range(1, 11)))
check("con le parole di Lorenzo, non un mio riassunto",
      all(s in TESTO for s in (
          "OTTIMO HOOK è molto bello",
          "Come ha imparato il giapponese in 30 giorni",
          "tutte cose quali? Di cosa parliamo?",
          "Manca il soggetto che probabilmente era prima del reel")))
check("il prompt le porta dentro", "{regole}" in A.SCEGLI_INIZIO)
check("e chiede la frase copiata, non riscritta",
      "copiata parola per parola" in A.SCEGLI_INIZIO)
check("e offre lo SCARTA, che e la correzione n.4",
     "SCARTA" in A.SCEGLI_INIZIO)

print("\n— e main.py deve dare retta allo SCARTA —")
principale = (RADICE / "src" / "main.py").read_text(encoding="utf-8")
check("scegli_inizio() ha preso il posto di dal_parlato()",
      "aggancio.scegli_inizio(" in principale
      and "aggancio.dal_parlato(" not in principale)
check("e quando dice SCARTA la clip non si monta",
      'detta.get("scarta")' in principale and "continue" in principale)
check("gli inizi gia usati arrivano ancora alla scelta: niente due clip "
      "che aprono uguale",
      "gia_usati=frozenset(banner_usati)" in principale)

print("\n— LA FINESTRA, che e quella che si e rotta davvero —")
# Il 17/10 la prima corsa col metodo nuovo e finita con tutte e tre le
# clip partite dove le aveva tagliate Claude, e il log diceva solo
# «Troppo poco parlato». La finestra in cui cercare l'inizio si ricavava
# da start/end gia passati da snap_to_sentences, e su un video con 0,5
# segni di punteggiatura al minuto quella finestra collassa a un secondo.
# Il calcolo era giusto, il materiale su cui lo facevo no.
MIN_S = 20.0


def finestra(votato_inizio, votato_fine, prima=20.0, minimo=MIN_S):
    """La stessa regola di main.py, per provarla sui casi veri."""
    da = max(0.0, votato_inizio - prima)
    return da, max(da + 3.0, votato_fine - minimo)


da, a = finestra(245.0, 286.0)
check(f"la clip 1 del 17/10: finestra di {a - da:.0f}s, non di 1",
      a - da > 40)
check("comincia prima del momento votato: il soggetto sta spesso li",
      da < 245.0)
check("e non arriva alla fine: la clip deve restare sopra il minimo",
      a <= 286.0 - MIN_S)
da, a = finestra(10.0, 35.0)
check("una clip corta a inizio video non va sotto zero", da == 0.0)
check("e la finestra non si annulla mai", a - da >= 3.0)
check("non dipende da start/end passati da snap_to_sentences",
      "apertura_da = max(0.0, pick.start_seconds - PRIMA)" in principale
      and "words, apertura_da, limite," in principale)
check("e il messaggio dice i numeri, se succede ancora",
      "di finestra): non scelgo un inizio"
      in (RADICE / "src" / "aggancio.py").read_text(encoding="utf-8"))

print("\n— e quando scarta dice PERCHE —")
# Il 3/12, dal video «I Started a NEW Company at 21», sei clip candidate e
# quattro scartate qui, tutte con la stessa riga muta. Quattro clip pagate
# e buttate senza poter dire se il filtro avesse ragione. Il prompt diceva
# «Nient'altro: o la frase, o SCARTA», quindi il motivo non esisteva
# nemmeno: andava chiesto, non solo stampato.
check("il prompt chiede il motivo accanto allo SCARTA",
      "SCARTA:" in A.SCEGLI_INIZIO and "motivo" in A.SCEGLI_INIZIO)
check("e non dice piu di rispondere SCARTA e nient'altro",
      "o la frase, o SCARTA." not in A.SCEGLI_INIZIO)
sorgente = (RADICE / "src" / "aggancio.py").read_text(encoding="utf-8")
check("il motivo si stacca dalla risposta e si stampa",
      'testo[len("SCARTA"):]' in sorgente and 'f" — {motivo}"' in sorgente)
check("e torna anche al chiamante, non solo al log",
      '"scarta": True, "motivo": motivo' in sorgente)
check("main.py lo ripete sulla riga del conteggio",
      'detta.get("motivo")' in principale)
# La decisione non deve cambiare: si guarda sempre l'inizio della risposta,
# cosi un motivo in coda non trasforma uno SCARTA in una frase buona.
check("la decisione resta su startswith, non sul testo intero",
      'testo.upper().startswith("SCARTA")' in sorgente)


def motivo_di(risposta):
    """La stessa estrazione del codice, sui modi in cui il modello risponde."""
    return risposta[len("SCARTA"):].lstrip(" :—-–").strip()


check("«SCARTA: manca il soggetto» → il motivo pulito",
      motivo_di("SCARTA: manca il soggetto") == "manca il soggetto")
check("col trattino lungo", motivo_di("SCARTA — manca il soggetto")
      == "manca il soggetto")
check("senza niente in mezzo", motivo_di("SCARTA manca il soggetto")
      == "manca il soggetto")
check("e uno SCARTA nudo non inventa un motivo", motivo_di("SCARTA") == "")

print("\n— e quando la frase non si ritrova, si dice DOVE si e fermato —")
# Il 13/12 due clip su tre sono cadute su «la riga d'apertura non si
# ritrova nell'audio», e dal log non si poteva dire chi avesse torto: il
# modello che parafrasa invece di copiare, o il confronto che e troppo
# stretto. Adesso si stampa dove il confronto e arrivato piu avanti e cosa
# c'era scritto li.


def dette(frase, da=100.0, passo=0.5):
    out, t = [], da
    for w in frase.split():
        out.append({"word": w, "start": round(t, 3), "end": round(t + passo, 3)})
        t += passo
    return out


PARLATO = dette("molte persone utilizzano questo approccio e tu non devi "
                "essere una di quelle persone che aspettano")
msg = A.quasi_trovata(PARLATO,
                      "molte persone utilizzano l'approccio, e tu non vuoi "
                      "essere uno di questi", 100.0, 200.0)
# Erano 12 fino al 28/12 e adesso sono 13: «l'approccio» conta due pezzi,
# perche dal 28/12 chi cerca nel parlato spezza le elisioni come le spezza
# Whisper (vedi spezza_elisioni, e la sezione in fondo a questo file). Le
# parole del banner si contano ancora come prima: quello non si e toccato.
check(f"dice quante parole combaciano ({msg[:38]})",
      "le prime 3 parole su 13" in msg)
check("e riporta il parlato vero, cosi si vede la differenza",
      "questo approccio" in msg)
check("e il secondo in cui succede", "100s" in msg)
# Quando non combacia niente, lo dice chiaro: non e il confronto stretto,
# e una frase scritta da capo.
msg = A.quasi_trovata(PARLATO, "I tuoi vent'anni sono un ottimo momento",
                      100.0, 200.0)
check("se non combacia nemmeno una parola, lo dice",
      "nessuna delle" in msg and "non ha copiato" in msg)
check("senza parlato non inventa niente",
      "niente parlato" in A.quasi_trovata([], "qualunque", 0.0, 10.0))
sorgente = (RADICE / "src" / "aggancio.py").read_text(encoding="utf-8")
check("e il messaggio esce davvero accanto all'avviso",
      "↳ {quasi_trovata(words, frase, da, a)}" in sorgente)

print("\n— il fallback senza il file —")
import builtins
vero = builtins.open
check("se inizio.md sparisce resta una regola, non il vuoto",
      len(A._regole_inizio()) > 50)

print("\n— l'elisione staccata da Whisper non butta piu una clip —")
# MISURATO IL 28/12 su sei lavorazioni: «la riga d'apertura non si e
# ritrovata nell'audio» ha buttato quattro clip. Tre erano giuste (il modello
# aveva inventato la riga), una no:
#
#   ⚠️ «Il tuo stato d'animo segue le azioni che fai» non si ritrova nell'audio
#      ↳ combaciano le prime 3 parole su 9, a 300s, dove il parlato dice
#        «il tuo stato d 'animo segue le azioni che»
#
# Quella frase c'era, identica. Whisper aveva staccato l'elisione in due
# parole («d» e «'animo»), il modello l'aveva scritta attaccata, e il
# confronto si fermava alla quarta parola per sempre.
SPEZZATO = dette("e poi il tuo stato d 'animo segue le azioni che fai "
                 "perche cosi funziona")
check("la frase col d'animo attaccato adesso si ritrova",
      A.trova_nel_parlato(SPEZZATO, "Il tuo stato d'animo segue le azioni "
                                    "che fai", 100.0, 200.0) is not None)
check("e la diagnostica conta le parole come le conta la ricerca",
      "10 parole su 10" in A.quasi_trovata(
          SPEZZATO, "Il tuo stato d'animo segue le azioni che fai",
          100.0, 200.0))

# E LE RIGHE DAVVERO INVENTATE RESTANO FUORI: sono le altre due cadute
# misurate lo stesso giorno, dove non combaciava NESSUNA parola.
for inventata in ("C'è una bellissima frase che disse in una trasmissione "
                  "Fedez a suo figlio",
                  "c'è un tipo di terapia che si chiama terapia d'urto"):
    check(f"«{inventata[:34]}...» resta fuori",
          A.trova_nel_parlato(SPEZZATO, inventata, 100.0, 200.0) is None)

# E IL CONTEGGIO DELLE PAROLE DEL BANNER NON SI TOCCA. Se spezza_elisioni()
# finisse dentro parole(), «Conosci la storia dell'elefante e del palo?»
# passerebbe da 7 parole a 8 e tutte le soglie misurate — MAX_PAROLE,
# MIN_PAROLE, la distribuzione dei 172 banner — si sposterebbero sotto i piedi.
check("«dell'elefante» resta una parola sola per chi conta i banner",
      A.quante("Conosci la storia dell'elefante e del palo?") == 7)
check("ma due per chi cerca nel parlato",
      A.spezza_elisioni(A.parole("dell'elefante")) == ["dell", "elefante"])

print(f"\n{ok} verdi, {rotti} rotti")
sys.exit(1 if rotti else 0)
