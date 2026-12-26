"""Il cold open passa gli stessi controlli di tutto il resto.

Il cold open e la frase piu tagliente della clip, staccata e rimontata in
testa. L'idea e buona. Il guaio e che veniva assemblato DOPO i controlli,
quindi li scavalcava — e ha fatto danni tre volte, sempre per quel motivo:

  11/11  clip uscita a 51 secondi col tetto a 50: taglio 47,8s + 3,2s di
         cold open. Il tetto si verificava su end-start.
  20/11  la prima cosa che si sentiva era «E' chiaro che e una battaglia
         che fai molta fatica a vincere, perche il tuo cervello vede.» La
         riga d'apertura verificata era un'altra: il cold open le stava
         davanti.
  28/11  «Finisco per odiarmi per aver sprecato tempo che non tornera mai.
         E» — si ferma su «E», e la stessa frase si risente nella clip
         trenta secondi dopo.

Il commento in main.py diceva gia «deve stare almeno 6s dopo l'inizio,
altrimenti si sentirebbe due volte di fila»: il problema era visto, ma la
distanza non basta, perche la frase puo ricomparire piu avanti.

Chi non passa non si usa, e la clip esce senza cold open. Il contenuto non
si butta: il difetto sta nella decorazione.

    python prove/coldopen.py
"""
import inspect
import sys
import types
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE))
if "anthropic" not in sys.modules:
    finto = types.ModuleType("anthropic")
    finto.Anthropic = object
    sys.modules["anthropic"] = finto
from src import transcript as T

ok = rotti = 0


def check(nome, cond):
    global ok, rotti
    if cond:
        print(f"  ok   {nome}")
        ok += 1
    else:
        print(f"  ROTTO {nome}")
        rotti += 1


def parla(frase, da=0.0, passo=0.5):
    parole, t = [], da
    for w in frase.split():
        parole.append({"word": w, "start": round(t, 3),
                       "end": round(t + passo, 3)})
        t += passo
    return parole


print("— i secondi del cold open si contano nel tetto —")
# Il caso dell'11/11, coi numeri veri: 47,8s di clip + 3,2s di cold open
# = 51, col tetto a 50.
W = parla("uno due tre quattro cinque sei sette otto nove dieci", da=0.0)
va, perche = T.cold_open_valido(W, (0.0, 3.2), 0.0, 47.8, 50.0)
check(f"47,8 + 3,2 oltre 50 non passa ({perche[:40]})", not va)
check("e il motivo dice i due pezzi",
      "di clip" in perche and "di cold open" in perche)
va, _ = T.cold_open_valido(W, (0.0, 3.2), 0.0, 40.0, 50.0)
check("40 + 3,2 dentro 50 passa", va)

print("\n— non si chiude su una parola orfana —")
# Il caso del 28/11: punto fermo, e poi una parola appesa dopo.
ORFANA = parla("Finisco per odiarmi per aver sprecato tempo che non tornerà mai. È")
# La finestra del punch deve coprire le parole e nient'altro: con (0, 99)
# il cold open risultava da 99 secondi e scattava il tetto, non il
# controllo che volevo provare. La prova era sbagliata, non il codice.
FINE_ORFANA = ORFANA[-1]["end"]
va, perche = T.cold_open_valido(ORFANA, (0.0, FINE_ORFANA), 0.0, 20.0, 50.0)
check(f"«... mai. È» non passa ({perche[:44]})", not va)
check("e il motivo mostra le due parole", "«mai. È»" in perche)
PULITA = parla("Finisco per odiarmi per aver sprecato tempo che non tornerà mai.")
va, _ = T.cold_open_valido(PULITA, (0.0, PULITA[-1]["end"]), 0.0, 20.0, 50.0)
check("la stessa frase senza la parola appesa passa", va)

print("\n— non si dice due volte —")
# Il cold open sta nei primi secondi; la stessa frase torna piu avanti
# nella clip. Il controllo della distanza (6s) non la vedeva.
DOPPIA = parla("la mia mente è cibo spazzatura", da=0.0)
DOPPIA += parla("poi parlo di altre cose per un po", da=10.0)
DOPPIA += parla("la mia mente è cibo spazzatura", da=20.0)
va, perche = T.cold_open_valido(DOPPIA, (0.0, 2.9), 0.0, 30.0, 50.0)
check(f"la frase ripetuta non passa ({perche[:38]})", not va)
UNICA = parla("la mia mente è cibo spazzatura", da=0.0)
UNICA += parla("poi parlo di altre cose per un bel po di tempo", da=10.0)
va, _ = T.cold_open_valido(UNICA, (0.0, 2.9), 0.0, 30.0, 50.0)
check("se si dice una volta sola, passa", va)
# La punteggiatura di Whisper va e viene: il confronto deve ignorarla, se
# no basta una virgola in piu e il doppione non si vede.
VIRGOLA = parla("la mia mente è cibo spazzatura", da=0.0)
VIRGOLA += parla("e poi di nuovo, la mia, mente è cibo spazzatura!", da=10.0)
va, _ = T.cold_open_valido(VIRGOLA, (0.0, 2.9), 0.0, 30.0, 50.0)
check("e una virgola in mezzo non nasconde il doppione", not va)

print("\n— si apre sulle proprie gambe —")
# I due casi veri del 29/11, dal video «I asked a FRIEND how to be more
# ATTRACTIVE». Al primo basta togliere il «Cioè» ed e una frase intera; il
# secondo parte in mezzo a una spiegazione e non si capisce di cosa parli.
REGALO = parla("Cioè, un regalo materiale non è niente.")
va, perche = T.cold_open_valido(REGALO, (0.0, REGALO[-1]["end"]),
                                0.0, 31.0, 50.0)
check(f"«Cioè, un regalo...» non passa ({perche[:28]})", not va)
check("e il motivo nomina la parola", "«Cioè,»" in perche)
ASSET = parla("cioè un asset che si apprezza nel tempo, nel senso che i "
              "soldi continuano a crescere")
va, _ = T.cold_open_valido(ASSET, (0.0, ASSET[-1]["end"]), 0.0, 40.0, 50.0)
check("«cioè un asset...» non passa", not va)
SENZA = parla("un regalo materiale non è niente.")
va, _ = T.cold_open_valido(SENZA, (0.0, SENZA[-1]["end"]), 0.0, 31.0, 50.0)
check("togliendo «Cioè» passa", va)
# La lista e corta per scelta: non si boccia ogni prima parola sospetta.
for apre in ("Nel 2008 ho perso tutto e ho ricominciato da zero.",
             "Tipo, nessuno te lo dice mai in faccia davvero.",
             "Ecco perché i tuoi regali non funzionano mai."):
    P = parla(apre)
    va, perche = T.cold_open_valido(P, (0.0, P[-1]["end"]), 0.0, 25.0, 50.0)
    check(f"«{apre.split()[0]} …» passa", va)

print("\n— e nemmeno con un dito puntato su qualcosa che non si e visto —")
# Il 12/12: «Quella lì, sono cazzate che ti vendono perché così rimani
# povero». Quella quale? Terza volta per lo stesso difetto (20/11 «quale
# battaglia?», 5/12 «quale asset?»), e la lista delle congiunzioni non
# poteva prenderlo: «quella» non e una congiunzione, e un dito puntato.
DITO = parla("Quella lì, sono cazzate che ti vendono perché così rimani povero.")
va, perche = T.cold_open_valido(DITO, (0.0, DITO[-1]["end"]), 0.0, 30.0, 50.0)
check(f"«Quella lì, ...» non passa ({perche[:34]})", not va)
check("e il motivo mostra le due parole", "«Quella lì,»" in perche)
for apre in ("Quel video non l'ho mai pubblicato.",
             "Quelle persone non tornano più indietro."):
    P = parla(apre)
    va, _ = T.cold_open_valido(P, (0.0, P[-1]["end"]), 0.0, 25.0, 50.0)
    check(f"«{apre.split()[0]} {apre.split()[1]} …» non passa", not va)

# L'eccezione viene dallo stesso video: «quello che» e un pronome
# relativo, non punta a niente di prima, e apre benissimo.
REL = parla("Quello che accade è che hanno una estrema sicurezza in loro stessi.")
va, _ = T.cold_open_valido(REL, (0.0, REL[-1]["end"]), 0.0, 25.0, 50.0)
check("«Quello che accade è...» passa", va)
REL2 = parla("Quella che conta è la scelta, non il risultato delle azioni.")
va, _ = T.cold_open_valido(REL2, (0.0, REL2[-1]["end"]), 0.0, 25.0, 50.0)
check("«Quella che conta è...» passa", va)
# «questo» puo introdurre quello che viene dopo: non si tocca.
QUESTO = parla("Questo è il punto che nessuno ti dice mai in faccia.")
va, _ = T.cold_open_valido(QUESTO, (0.0, QUESTO[-1]["end"]), 0.0, 25.0, 50.0)
check("«Questo è il punto...» passa", va)

print("\n— e non si apre con la propria fine —")
# Due volte su due i cold open presi dalla fine erano da buttare:
#
#   5/12   «cioè un asset che si apprezza nel tempo...»  = la chiusura
#   13/12  «Sono quel tipo di azioni queste qua...»      = la chiusura
#
# Il Reel aprirebbe e chiuderebbe sulle stesse parole, con tutto il resto
# in mezzo: non e un gancio, e un anello. Qui non si giudica il senso, si
# guarda il fatto.
ANELLO = parla("Sono quel tipo di azioni che ti rendono una persona su cui "
               "gli altri possono contare.", da=30.0)
FINE_A = ANELLO[-1]["end"]
va, perche = T.cold_open_valido(ANELLO, (30.0, FINE_A), 0.0, FINE_A, 50.0)
check(f"il tratto che finisce con la clip non passa ({perche[:30]})", not va)
check("e il motivo mette i due secondi a confronto",
      "la clip a" in perche and "stesse parole" in perche)
# Un tratto preso in mezzo invece resta: e il cold open che funziona.
MEZZO = parla("un regalo materiale non è niente.", da=6.0)
MEZZO += parla("poi il discorso va avanti per un bel pezzo ancora e si chiude altrove", da=14.0)
va, _ = T.cold_open_valido(MEZZO, (6.0, 8.0), 0.0, 40.0, 50.0)
check("un tratto in mezzo alla clip passa", va)
# Al limite: due secondi prima della fine conta ancora come fine.
va, _ = T.cold_open_valido(MEZZO, (6.0, 38.5), 0.0, 40.0, 60.0)
check("e un tratto che finisce un secondo e mezzo prima e ancora la fine",
      not va)

print("\n— un cold open buono passa, e torna il suo testo —")
BUONO = parla("Le tue cattive abitudini non sono il problema vero.", da=0.0)
BUONO += parla("adesso ti spiego come funziona la faccenda nel dettaglio", da=12.0)
va, testo = T.cold_open_valido(BUONO, (0.0, 4.5), 0.0, 25.0, 50.0)
check("passa", va)
check("e il secondo valore e il testo, non un motivo",
      va and "cattive abitudini" in testo)

print("\n— i casi vuoti non esplodono —")
va, _ = T.cold_open_valido([], (0.0, 3.0), 0.0, 30.0, 50.0)
check("senza parole non passa", not va)
va, _ = T.cold_open_valido(W, (900.0, 903.0), 0.0, 30.0, 50.0)
check("un tratto fuori dal parlato non passa", not va)

print("\n— ed e collegato davvero —")
principale = (RADICE / "src" / "main.py").read_text(encoding="utf-8")
check("main.py chiama il controllo",
      "transcript.cold_open_valido(" in principale)
check("e se non passa mette punch a None",
      "Cold open scartato" in principale and "punch = None" in principale)
# Se il controllo fallisce, la clip deve uscire comunque: il contenuto e
# buono, era la decorazione a essere rotta.
print("\n— un gancio e una riga sola, non un paragrafo —")
# IL CASO DEL 25/12, parole vere:
#
#   «Ecco perché dormi male. Perché questo interferisce con quel sonno
#    profondo che è quello rigenerante, che ti dovrebbe dare più energia.»
#
# 6,1 secondi, DUE frasi intere, dentro un Reel da 32 secondi: tornano al
# secondo sei, perche il cold open si risente SEMPRE — e un tratto della clip
# e la clip poi va per intero. La regola 3 non puo vederlo: cerca una seconda
# occorrenza nel parlato ed esclude proprio il tratto scelto, mentre il
# doppione lo crea il montaggio.
DUE_FRASI = parla("Ecco perché dormi male. Perché questo interferisce con "
                  "quel sonno profondo che è quello rigenerante.")
FINE_DUE = DUE_FRASI[-1]["end"]
va, perche = T.cold_open_valido(DUE_FRASI, (0.0, FINE_DUE), 0.0, 32.0, 50.0)
check(f"due frasi non passano ({perche[:46]})", not va)
check("e il motivo dice dove si spezza",
      "due frasi" in perche and "male. Perché" in perche)

# UNA frase sola passa, anche lunga: il conto non e sui secondi.
UNA_FRASE = parla("Se bevi un caffè alle quattro del pomeriggio alle undici "
                  "di sera hai ancora metà caffeina in corpo.")
FINE_UNA = UNA_FRASE[-1]["end"]
va, perche = T.cold_open_valido(UNA_FRASE, (0.0, FINE_UNA), 0.0, 32.0, 90.0)
check(f"una frase sola passa, anche lunga ({perche[:30]}...)", va)

# E il punto di una sigla o di un numero non conta come fine frase: lo decide
# _closes_sentence, che e lo stesso di tutto il resto del file.
SIGLA = parla("Il dottor Rossi n. 3 dice che dormire poco fa male.")
FINE_SIGLA = SIGLA[-1]["end"]
va, _ = T.cold_open_valido(SIGLA, (0.0, FINE_SIGLA), 0.0, 32.0, 90.0)
check("e il punto di «n. 3» non spezza niente", va)

sorgente = inspect.getsource(T.cold_open_valido)
check("non c'e un tetto ai secondi del cold open, e sta scritto perche",
      "quattro punti non" in sorgente and "1,9s, 3,4s, 4,7s, 6,1s" in sorgente)
check("ed e scritto che il cold open si risente sempre",
      "IL COLD OPEN SI RISENTE SEMPRE" in sorgente)
check("il controllo non butta la clip, torna solo un verdetto",
      "return False, " in sorgente and "continue" not in sorgente)
check("il tetto che usa e quello di config, non un numero scritto a mano",
      'float(clip_cfg["max_seconds"])' in principale)

print(f"\n{ok} verdi, {rotti} rotti")
sys.exit(1 if rotti else 0)
