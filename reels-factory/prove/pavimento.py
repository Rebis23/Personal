"""Un banner di due parole non e un banner.

Il 19/12 la clip u9w0gYmuYIY-3 e uscita con questo banner:

    «Sono solo»

La clip dice che la fede non rende la vita piu facile. «Sono solo» non lo
dice, e letto da solo promette un'altra cosa — la solitudine — che nella
clip non c'e. Nel log si vede da dove viene: l'aggancio originale parlava
di «...sono solo conoscenti» e l'accorciatore ha tenuto il pezzo sbagliato.

DOVE STAVA IL BUCO. I tre controlli sul banner (nomina l'argomento,
radicato nel parlato, numeri non inventati) girano in brain.py PRIMA che
aggancio.accorcia() riscriva il banner. Quello che esce dall'accorciatore
non viene piu guardato da nessuno: e lo stesso difetto del cold open, che
era sfuggito a sei regole perche veniva montato per ultimo. Un vincolo
controllato prima che qualcosa venga rifatto non e un vincolo.

IL NUMERO NON E' TARATO SU QUESTO CASO. Misurati tutti i 168 banner mai
prodotti:

    2 parole      1   (solo «Sono solo»)
    3 parole      0
    4 parole      3   («La vita e peggiorata», «Tutto nasce dal nulla»,
                       «Zero accesso ai soldi»)
    5 parole     11
    6 parole     34
    7 parole    102
    piu lunghi   17

Fra 2 e 4 c'e il vuoto, e di banner da 3 parole non ne e mai uscito uno:
quindi la misura da sola NON sceglie fra 3 e 4 — tutt'e due prendono «Sono
solo» e lasciano stare tutti e 168. A decidere e un giudizio, e va detto
che e un giudizio: un banner secco di tre parole, «Instagram e morto», e
quello che vorremmo, e a 4 sarebbe vietato per sempre.

Quello che la misura esclude e la soglia tarata sul caso singolo, portata a
5 o 6 «per sicurezza»: li cadrebbero i tre banner da 4 parole, che sono
buoni. Quell'errore l'ho gia fatto due volte, con la frazione di frasi
corte e con RADICI_MINIME.

    python prove/pavimento.py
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


print("— il caso del 19/12 —")
check("«Sono solo» non passa", A.troppo_corto("Sono solo") == (True, 2))
check("l'originale da cui veniva andava bene",
      A.troppo_corto("Sono solo conoscenti, non amici") == (False, 5))

print("\n— i banner corti che devono continuare a passare —")
# I tre da 4 parole che esistono davvero, misurati sui 168.
for buono in ("La vita è peggiorata", "Tutto nasce dal nulla",
              "Zero accesso ai soldi"):
    check(f"«{buono}» passa ({A.quante(buono)} parole)",
          A.troppo_corto(buono) == (False, 4))
# E il caso che fa scegliere 3 invece di 4: un banner secco di tre parole e
# esattamente quello che vorremmo, non un difetto.
check("«Instagram è morto» passa",
      A.troppo_corto("Instagram è morto") == (False, 3))
check("e anche «Le views non pagano»",
      A.troppo_corto("Le views non pagano") == (False, 4))

print("\n— il pavimento e dove serve: 3 —")
check("il minimo e 3", A.MIN_PAROLE == 3)
check("a 2 «Sono solo» passerebbe: il pavimento serve proprio li",
      A.troppo_corto("Sono solo", min_parole=2)[0] is False)
# FRA 3 E 4 LA MISURA NON SCEGLIE, e il commento lo dice invece di fingere.
# Tutt'e due prendono «Sono solo» e lasciano stare tutti e 168 i banner mai
# prodotti, perche di banner da 3 parole non ne e mai uscito uno. A decidere
# e un giudizio: un «Instagram è morto» lo vogliamo, e a 4 sarebbe vietato.
check("anche 4 prenderebbe «Sono solo»",
      A.troppo_corto("Sono solo", min_parole=4)[0] is True)
check("ma a 4 cadrebbe «Instagram è morto», che e il banner che vorremmo",
      A.troppo_corto("Instagram è morto", min_parole=4)[0] is True)
check("e a 5 cadrebbero i tre da 4 parole che sono usciti davvero",
      all(A.troppo_corto(b, min_parole=5)[0] for b in
          ("La vita è peggiorata", "Tutto nasce dal nulla",
           "Zero accesso ai soldi")))
check("e la misura dei 168 sta scritta accanto al numero",
      "168" in inspect.getsource(A) and "7 parole 102" in inspect.getsource(A))
check("e c'e scritto che fra 3 e 4 e un giudizio, non un dato",
      "e un giudizio e non un dato" in inspect.getsource(A))

print("\n— una parola sola, e il vuoto —")
check("una parola non passa", A.troppo_corto("Basta") == (True, 1))
# IL CASO CHE UN INT DA SOLO SBAGLIEREBBE: zero parole. Con un solo numero
# come verdetto, 0 e falso e un banner vuoto passerebbe come «lungo
# abbastanza» — il caso piu corto di tutti scambiato per il piu lungo.
check("il vuoto e bocciato, non promosso", A.troppo_corto("") == (True, 0))
check("e anche i soli spazi", A.troppo_corto("   ") == (True, 0))
check("e la sola punteggiatura, che parole non ne ha",
      A.troppo_corto("...") == (True, 0))

print("\n— e il controllo e DOPO l'accorciatore, non prima —")
sorgente = inspect.getsource(A.accorcia)
check("accorcia filtra i frammenti troppo corti",
      "troppo_corto(buoni[i])" in sorgente)
check("e lo fa dopo tutte e tre le strade (modello, tratto scelto, taglio "
      "a mano)",
      sorgente.index("troppo_corto(buoni[i])") > sorgente.index("spezza(intero"))
check("chi cade non lascia un banner corto: lascia il banner lungo",
      "del buoni[i]" in sorgente)
check("e il conto di quelli ancora lunghi si fa dopo lo scarto",
      sorgente.index("ancora_lunghi =") > sorgente.index("del buoni[i]"))
check("e il perche sta scritto accanto, col cold open",
      "cold open" in sorgente and "non e un vincolo" in sorgente)

import src.brain as B                                        # noqa: E402

print("\n— la «e» isolata: una spia, non una regola —")
# Il 19 e il 20/12 due banner sono usciti con l'accento caduto: «Cura di te
# stesso e una truffa» e «Attacca i guru e peggio dei guru». Tutti e due, a
# schermo, si leggono come un elenco. Misurati i 172 banner mai prodotti: con
# una «e» isolata ce ne sono 12, e DIECI sono congiunzioni giuste. Una regola
# che bocciasse la «e» isolata ne rovinerebbe dieci per prenderne due, quindi
# qui si misura che la spia resti una spia.
check("vede «Cura di te stesso e una truffa»",
      A.e_isolata("Cura di te stesso e una truffa"))
check("e «Attacca i guru e peggio dei guru»",
      A.e_isolata("Attacca i guru e peggio dei guru"))
# I DIECI CHE DEVONO CONTINUARE A USCIRE. La spia li nomina — e giusto cosi,
# e quello il suo mestiere — ma nessuno di loro deve essere bocciato.
BUONI_CON_E = [
    "Cos'è un archetipo? Guarda Gandalf e Yoda",
    "Van Gogh e Steve Jobs",
    "Ho 22 anni e voglio 4 figli",
    "Tre ore di scrolling e zero ricordi",
    "Blackout e io ero felice",
    "Scelse il piacere e diventò un asino",
    "Sai raccontarti? Berlusconi e Trump sì",
    "Ho 21 anni e zero appuntamenti",
]
check(f"la spia nomina anche i {len(BUONI_CON_E)} banner giusti, ed e giusto cosi",
      all(A.e_isolata(b) for b in BUONI_CON_E))
check("ma nessuno di loro e troppo corto",
      not any(A.troppo_corto(b)[0] for b in BUONI_CON_E))
# E non deve accendersi dove la «e» non e isolata.
check("non si accende su «è» accentata",
      not A.e_isolata("Cura di te stesso è una truffa"))
check("ne dentro una parola («bene», «perché»)",
      not A.e_isolata("Stare bene non basta perché serve altro"))
check("ne su «ed»", not A.e_isolata("Gandalf ed Yoda"))

cervello_tutto = inspect.getsource(B)
check("il cervello accende la spia dopo l'accorciatore, sul banner definitivo",
      cervello_tutto.index("aggancio.e_isolata(c.hook)")
      > cervello_tutto.index("corti = aggancio.accorcia("))
check("e NON la usa per bocciare: non finisce in fuori_tema",
      "e_isolata" in cervello_tutto
      and "fuori_tema[i] = (f\"il banner ha una «e»" not in cervello_tutto)
check("e al modello e stato detto di scrivere gli accenti",
      "GLI ACCENTI SI SCRIVONO" in cervello_tutto
      and "gli accenti al loro posto" in cervello_tutto)

print("\n— il banner accorciato ripassa i controlli, perche e un banner nuovo —")
# IL CASO DEL 22/12. Il modello aveva scritto «Fai ciò che ami: la bugia più
# grande»: otto parole, l'argomento nominato, radicato nel parlato («se tu ami
# il lavoro che fai»). L'accorciatore ha tagliato sui due punti e ha tenuto la
# meta sbagliata — «La bugia più grande» — e quella meta i controlli non
# l'hanno mai vista, perche erano gia passati sull'altra frase.
PARLATO_PASSIONE = (
    "Io stesso in primis seguivo queste persone online che dicevano, no, ma "
    "quando tu hai una passione hai un superpotere, perché se tu ami il lavoro "
    "che fai, non lavorerai un giorno della tua vita, queste famose frasi. "
    "Giusto? No. Assolutamente sbagliato. Non c'è niente di più lontano dalla "
    "realtà."
)
check("il banner lungo del modello si reggeva",
      A.radicato("Fai ciò che ami: la bugia più grande", PARLATO_PASSIONE)[0])
check("quello accorciato no, ed e questo il punto",
      A.radicato("La bugia più grande", PARLATO_PASSIONE) == (False, 0, 2))


class FintaClipB:
    def __init__(self, argomento, inizio, fine):
        self.argomento = argomento
        self.start_seconds = inizio
        self.end_seconds = fine


# La finestra vera la costruisce transcript.finestra(): qui si finge, perche
# quello che si misura e il verdetto, non il taglio della trascrizione.
import src.transcript as T                                   # noqa: E402
_vera = T.finestra
T.finestra = lambda *a, **k: PARLATO_PASSIONE
try:
    # L'argomento nomina la bugia, cosi nomina_argomento passa per tutt'e due
    # i banner e a decidere resta il parlato — che e il controllo in prova qui.
    clip = FintaClipB("la bugia della passione come lavoro", 111.8, 139.1)
    perche = B._banner_scollegato("La bugia più grande", clip, "")
    check(f"il controllo all'uscita lo boccia ({perche})", bool(perche))
    check("e dice quante parole si sentono davvero",
          perche is not None and "ne restano 0" in perche)
    check("mentre il banner lungo passa",
          B._banner_scollegato("Fai ciò che ami: la bugia più grande",
                               clip, "") is None)
    # Senza parlato non si accusa nessuno: e la stessa regola di
    # numeri_non_detti e di radicato nel giro principale.
    T.finestra = lambda *a, **k: ""
    check("senza finestra non si inventa un verdetto",
          B._banner_scollegato("La bugia più grande", clip, "") is None)
finally:
    T.finestra = _vera

uscita = inspect.getsource(B._banner_scollegato)
entrata = inspect.getsource(B.select_clips)
check("chi cade lascia il banner lungo, non uno scollegato",
      "tengo quello lungo" in entrata and "continue" in entrata)
# I DUE POSTI DEVONO GUARDARE LE STESSE COSE. Se domani si aggiunge un quarto
# controllo all'entrata e non all'uscita, il difetto del 22/12 torna sotto
# un'altra forma: questa prova lega le due liste.
for funzione in ("nomina_argomento", "radicato", "numeri_non_detti"):
    check(f"«{funzione}» e controllato sia all'entrata sia all'uscita",
          f"aggancio.{funzione}(" in entrata and f"aggancio.{funzione}(" in uscita)
check("e sta scritto che mezza lezione non e una lezione",
      "Mezza lezione imparata non e una lezione" in entrata)
# E LA TERZA PORTA, trovata il 26/12: la RISCRITTURA. Un banner bocciato va a
# riscrittura, e la riga nuova passava solo dalla prova a freddo («regge da
# sola?») e non dai controlli sul parlato — cosi e uscito «Conosci la storia
# dell'elefante e del palo?» su una clip dove elefanti e pali non si nominano
# mai (radicato: 0 parole piene su 4). Stessa porta dell'accorciatore, altro
# cardine. Il caso sta in prove/respinti.py.
check("anche la riscrittura passa dallo stesso controllo",
      "_banner_scollegato(usable[i].hook" in entrata)
# MA SENZA IL CONFRONTO CON L'ETICHETTA, corretto il 29/12 dopo che alla prima
# lavorazione piena aveva tolto tre clip con banner buoni: una riscrittura
# nasce apposta per dire la stessa cosa con altre parole, quindi non puo avere
# parole in comune con l'etichetta scritta prima. Resta il giudice vero, il
# parlato. Il caso sta in prove/respinti.py.
check("e senza il confronto con l'etichetta, che sulle riscritture non vale",
      "timed_transcript, tema=False" in entrata)
check("mentre sull'accorciato il confronto resta",
      "tema=False" not in entrata.split("corti = aggancio.accorcia(")[1]
      .split("# E IL RIFACIMENTO")[0])
check("e lo fa PRIMA della prova a freddo, che e una chiamata a pagamento",
      entrata.index("_banner_scollegato(usable[i].hook")
      < entrata.index("ricontrollo = prova_a_freddo("))

print("\n— e anche sul banner scritto dal modello —")
cervello = inspect.getsource(B.select_clips)
check("brain controlla la lunghezza minima",
      "aggancio.troppo_corto(c.hook)" in cervello)
check("ed e il primo dei controlli del giro, perche non serve la finestra",
      cervello.index("troppo_corto(c.hook)")
      < cervello.index("nomina_argomento(c.hook"))
check("un banner corto va a riscrittura come gli altri bocciati",
      'fuori_tema[i] = (f"il banner e di {quante_p} parole' in cervello)
check("e chiude col suo continue, cosi non si prende il motivo del "
      "controllo dopo",
      "troppo corto\")\n            continue" in cervello)

print("\n— la spia del minimo: avvisa, non boccia —")
# Il 31/12 due banner sono passati con UNA parola piena su quattro e su
# cinque, e in tutt'e due la parola che reggeva il confronto era quella
# generica mentre la specifica — tutto il contenuto della promessa — mancava:
#
#   «Ero perfezionista per colpa di mio padre»  → 1/4, «padre» e «colpa» non
#      si sentono (il padre sta nella clip dopo). Reggeva «ero».
#   «5 video a settimana battono la perfezione» → 1/5, non c'e ne «5», ne
#      «video», ne «settimana», ne «battono». Reggeva «perfezione».
#
# Alzare RADICI_MINIME non e la risposta: il 5/12 e stato misurato che a 2
# cadrebbe «Il sonno polifasico funziona davvero? Zero studi», che e buono.
# Quindi una spia, come per la «e» isolata: nomina, non boccia.
check("la spia c'e, e guarda il minimo",
      "dentro <= aggancio.RADICI_MINIME and piene >= 3" in cervello)
spia = cervello.split("if dentro <= aggancio.RADICI_MINIME")[1] \
               .split("inventati = aggancio.numeri_non_detti")[0]
check("e NON boccia: nel suo blocco non c'e ne fuori_tema ne continue",
      "fuori_tema" not in spia and "continue" not in spia)
check("e sta scritto perche non si alza la soglia",
      "boccia i buoni di domani" in cervello
      and "Zero studi" in cervello)

print(f"\n{ok} verdi, {rotti} rotti")
sys.exit(1 if rotti else 0)
