"""Un numero nel banner deve essere un numero che nella clip si sente.

Il 5/12 e uscito questo banner:

    «Sonno polifasico recuperi 20 anni di vita»

su una clip che dice «Leonardo dormiva 20 minuti ogni 4 ore» e chiude con
«hai molto piu tempo per vivere». Di ANNI non si parla mai. Il modello ha
preso un numero vero — il 20 dei minuti — e gli ha cambiato unita, e il
risultato e la promessa da guru che il brand dice di combattere, cotta nel
banner, su un profilo personale.

I due controlli che c'erano non potevano vederlo:

  nomina_argomento  guarda se il banner nomina l'argomento della clip. Il
                    sonno polifasico lo nomina, quindi passa.
  radicato          chiede UNA parola piena in comune col parlato. Ce
                    n'erano tre (sonno, polifasico, 20).

E alzare la soglia di radicato non era la strada: misurato sulle sette clip
di cui avevo il testo, il banner BUONO «Il sonno polifasico funziona
davvero? Zero studi» prende 2 su 6 perche parafrasa — piu basso di questo,
che ne prende 3 su 6. Lo stesso controllo piu severo avrebbe bocciato il
buono e tenuto il cattivo. Serviva un controllo diverso, non lo stesso con
la soglia alzata.

    python prove/promesse.py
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


# Il parlato vero della clip del 5/12.
SONNO = ("Leonardo dormiva 20 minuti ogni 4 ore, che più o meno equivale ad "
         "un totale di 2 ore a notte, dormite, non so se 2 ore per un intero "
         "giorno, a distanza di 4 ore l'una dall'altra, 20 minuti, questa "
         "cosa non finirà bene. Facendo qualche ricerca, questi sono i "
         "benefici principali del sonno polifasico. Il primo, banalmente, è "
         "che hai molto più tempo da sveglio, hai molto più tempo per vivere.")

print("— il caso del 5/12 —")
fuori = A.numeri_non_detti("Sonno polifasico recuperi 20 anni di vita", SONNO)
check(f"«20 anni» non passa ({fuori})", fuori == ["20 anni"])
# Il 20 c'e davvero nel parlato: non basta cercare la cifra, serve l'unita.
check("e non e perche manca il 20: il 20 c'e, dei minuti", "20" in SONNO)
check("«20 minuti», che si sente, passa",
      A.numeri_non_detti("Leonardo dormiva 20 minuti ogni 4 ore", SONNO) == [])
check("e anche «4 ore»",
      A.numeri_non_detti("Dormire ogni 4 ore è una tortura", SONNO) == [])

print("\n— i banner veri degli ultimi giorni non si toccano —")
VERI = [
    ("Dopo i 21 anni il tempo accelera",
     "Ho letto una statistica che diceva che dopo i 21 anni le persone hanno "
     "già vissuto metà della loro vita."),
    ("Lavori per 3 euro l'ora? Scappa",
     "Io ho amici che si sono fatti sfruttare per anni a lavorare per 3 euro "
     "l'ora a fare i camerieri."),
    ("Bill Gates: 30 milioni per un quaderno",
     "uno di questi è stato venduto a 30 milioni di dollari a Bill Gates"),
    ("Lavoro online da quando ho 16 anni",
     "lavoro online da quando ho 16 anni, ho cominciato con le prime cose"),
]
for banner, parlato in VERI:
    check(f"«{banner}»", A.numeri_non_detti(banner, parlato) == [])

print("\n— e i banner senza numeri non passano nemmeno di qui —")
for banner in ("Il sonno polifasico funziona davvero? Zero studi",
               "Perché Leonardo scriveva gli appunti al contrario",
               "Hai solo lavorato oggi? Giornata sprecata"):
    check(f"«{banner[:34]}…»", A.numeri_non_detti(banner, SONNO) == [])

print("\n— Whisper scrive i numeri come gli pare: niente falsi allarmi —")
# Tre modi di dire la stessa cosa. Si cerca l'UNITA come pezzo di testo,
# cosi tutte e tre passano. Inseguire la cifra ne boccerebbe due su tre, e
# un falso allarme qui costa una clip: il banner va a riscrittura e, se
# cade anche quella, la clip si butta.
for detto in ("ho perso vent'anni dietro a questa cosa",
              "ho perso venti anni dietro a questa cosa",
              "ho perso 20 anni dietro a questa cosa"):
    check(f"«{detto[9:21]}…» non e un falso allarme",
          A.numeri_non_detti("Come ho perso 20 anni di vita", detto) == [])

print("\n— i casi vuoti non accusano nessuno —")
check("senza parlato non si sa, quindi non si boccia",
      A.numeri_non_detti("Recuperi 20 anni di vita", "") == [])
check("un numero in fondo al banner, senza unita dopo, non si controlla",
      A.numeri_non_detti("Ho dormito solo 2", SONNO) == [])
check("una parola che non e un'unita non fa scattare niente",
      A.numeri_non_detti("L'azienda cresce se testa 10 cose insieme",
                         "qui si parla d'altro") == [])
check("due numeri sbagliati si riportano entrambi",
      A.numeri_non_detti("20 anni e 3 mesi", "non dico nessuno dei due")
      == ["20 anni", "3 mesi"])

print("\n— ed e collegato alla strada principale —")
cervello = (RADICE / "src" / "brain.py").read_text(encoding="utf-8")
check("brain.py lo chiama", "aggancio.numeri_non_detti(" in cervello)
check("e lo chiama sul parlato della clip, non sull'argomento",
      "numeri_non_detti(c.hook, finestra)" in cervello)
check("un banner cosi va a riscrittura come gli altri bocciati",
      'fuori_tema[i] = (f"il banner promette' in cervello)
# Il controllo prima (radicato) deve chiudere col suo continue: se no, una
# clip bocciata da lui si prende anche il motivo di questo, e nel log si
# legge il secondo invece del primo.
check("e i due controlli non si pestano i piedi: radicato chiude col suo "
      "continue", "parole piene si sentono nella clip\")\n            continue"
      in cervello)

print(f"\n{ok} verdi, {rotti} rotti")
sys.exit(1 if rotti else 0)
