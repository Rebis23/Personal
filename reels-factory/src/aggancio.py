"""L'aggancio: la frase corta che si legge a schermo E si sente per prima.

Lorenzo, guardando il Reel del 3/09 (4/09):

    "l'hook scritto e lunghissimo e non attrae, perche quando ti trovi una
     sbrodolata di testo del genere e chiaro che non ti fermerai a guardare.
     [...] in questo caso un hook perfetto e breve era «Pensare e roba da
     stupidi», che e la frase piu d'impatto che c'e dentro questo reel. E
     anche i primi secondi del video sono sbagliati, perche bastava iniziare
     dicendo «Pensare e roba da stupidi» e poi partire."

Due difetti, una causa sola: il banner e il parlato erano scollegati. Il
modello scriveva una frase riassuntiva lunga, e la clip partiva dove
cominciava il ragionamento — quindi chi guardava leggeva quattro righe e
sentiva una premessa.

Qui la frase corta diventa il perno: si accorcia l'aggancio fino a una riga
prendendolo DENTRO le parole gia scritte, poi si cerca dove quelle parole
vengono pronunciate e la clip parte da li. Banner e voce dicono la stessa
cosa, nello stesso istante.

Le due regole sono meccaniche, non raccomandazioni nel prompt: quello diceva
gia "max 12 parole" e "apri sull'hook", e sono usciti agganci da 27 parole
che partivano dieci secondi prima. Un vincolo che il codice non verifica non
e un vincolo.
"""

import json
import os
import re
import time
from pathlib import Path

import anthropic

from . import conto


# Il segreto va SEMPRE passato con .strip(). Quando si incolla una chiave nei
# GitHub Secrets ci resta attaccato un a-capo, e un a-capo dentro un header
# HTTP e illegale: la richiesta non parte nemmeno, e la libreria lo riporta
# come "Connection error." — che sembra la rete e invece e questa riga.
#
# Il 4 e il 5 settembre ho perso due giorni dietro a questo. Avevo scritto
# anthropic.Anthropic() senza chiave in tre punti nuovi, mentre brain.py la
# passava gia con .strip() dal primo giorno. Risultato: le chiamate vecchie
# funzionavano, le mie no, sempre, e io davo la colpa alla rete e a WARP.
# Tre tentativi su tre fallivano perche il guasto era deterministico.
def _cliente() -> anthropic.Anthropic:
    return anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"].strip())


# Una riga sola su Instagram, a corpo grande, sono cinque o sei parole. Sette
# e il tetto oltre il quale si va a capo e si perde l'impatto.
MAX_PAROLE = 7

# E C'E' ANCHE UN PAVIMENTO. Il 19/12 e uscito il banner «Sono solo»: due
# parole, su una clip che dice che la fede non rende la vita piu facile.
# Letto da solo promette solitudine e non nomina niente. Veniva
# dall'accorciatore: l'originale parlava di «...sono solo conoscenti», e il
# taglio ha tenuto il pezzo sbagliato.
#
# Il numero NON e scelto su questo caso. Misurati tutti i 168 banner mai
# prodotti: 2 parole 1 (solo questo), 3 parole 0, 4 parole 3, 5 parole 11,
# 6 parole 34, 7 parole 102, il resto piu lunghi. Fra 2 e 4 c'e il vuoto,
# quindi la misura da sola non sceglie fra 3 e 4: tutt'e due prendono «Sono
# solo» e lasciano stare tutti e 168. A decidere e quello che la misura non
# puo dire, e va detto che e un giudizio e non un dato: un banner secco di
# tre parole — «Instagram e morto» — e il banner che vorremmo, non un
# difetto, e a 4 sarebbe vietato per sempre. Quindi 3.
#
# Quello che la misura esclude davvero e il 4 al contrario, cioe tarare la
# soglia sul caso singolo e portarla a 5 o 6 «per sicurezza»: li cadrebbero
# «La vita e peggiorata», «Tutto nasce dal nulla» e «Zero accesso ai soldi»,
# che sono buoni. Una soglia tarata sul caso singolo e l'errore da evitare —
# l'ho gia fatto due volte, con la frazione di frasi corte e con RADICI_MINIME.
MIN_PAROLE = 3


def ricuci(testo: str) -> str:
    """Rimette insieme le elisioni spezzate da Whisper.

    Whisper italiano restituisce le parole una per una e ogni tanto stacca
    l'elisione: "l" e "'effetto" arrivano separate, e unendole con uno
    spazio esce «l 'effetto». Il 6/09 e finito cosi su un banner vero, in
    cima a un Reel: «Cervello sotto l 'effetto prolungato di pornografia».
    In italiano l'apostrofo non ha spazi ne prima ne dopo.
    """
    testo = re.sub(r"\s+'", "'", testo)
    testo = re.sub(r"'\s+", "'", testo)
    return re.sub(r"\s{2,}", " ", testo).strip()


# Un numero scritto all'italiana e UNA parola: «2.000» si legge "duemila" e
# occupa lo spazio di una parola sul banner. Il separatore va riconosciuto,
# altrimenti il punto spezza il numero in due.
#
# Il 15/10 e uscito in coda «Perché per un ricco 2.000 euro sono pochi»: otto
# parole, contate nove. Non e solo un conteggio sbagliato nel rapporto — e il
# motivo per cui quel banner NON e stato accorciato. Il taglio giusto esisteva
# ed era «Per un ricco 2.000 euro sono pochi», sette parole; per il conteggio
# vecchio ne erano otto, quindi non e mai stato offerto. Al modello sono
# arrivate solo mutilazioni («Perché per un ricco», «per un ricco 2.000») e ha
# fatto bene a rifiutarle tutte. Un errore di misura non resta nella misura:
# si propaga a chi decide.
NUMERO = r"[0-9]+(?:[.,][0-9]+)*"
LETTERE = r"[a-zàèéìòóùç'][a-zàèéìòóùç'0-9]*"


def parole(testo: str) -> list[str]:
    """Solo le parole, senza punteggiatura e senza accenti di comodo."""
    return [p for p in re.findall(f"{NUMERO}|{LETTERE}", testo.lower()) if p]


# Un muro non si attraversa e apre una proposizione nuova.
MURI = ".:;?!—–"
# Il separatore delle migliaia NON e un muro. Stesso banner del 15/10: il
# punto di «2.000» veniva letto come punto fermo, quindi nessun tratto poteva
# attraversarlo e l'unico taglio buono — «Per un ricco 2.000 euro sono pochi»
# — non e mai nato. Le mutilazioni offerte al modello finivano tutte li:
# «Perché per un ricco», «Perché per un ricco 2.000», «per un ricco 2.000».
_SEPARATORE = re.compile(r"(?<=[0-9])[.,](?=[0-9])")


def ha_muro(pezzo: str) -> bool:
    """C'e punteggiatura forte in questa parola? «2.000» non conta."""
    return bool(set(_SEPARATORE.sub("", pezzo)) & set(MURI))


def quante(testo: str) -> int:
    return len(parole(testo))


# Una «e» da sola nel banner: a volte e la congiunzione e va benissimo, a
# volte e una «è» a cui e caduto l'accento, e allora a schermo la frase
# diventa un elenco. Non si puo decidere qui quale delle due sia — vedi
# e_isolata() — ma si puo dirlo nel log.
_E_SOLA = re.compile(r"(?<![\w'àèéìòùÀÈÉÌÒÙ])e(?![\w'àèéìòùÀÈÉÌÒÙ])",
                     re.IGNORECASE)


def e_isolata(testo: str) -> bool:
    """C'e una «e» senza accento, isolata, dentro il banner?

    SERVE SOLO AD AVVISARE, NON A BOCCIARE, e la misura dice perche. Il 19 e
    il 20/12 sono usciti due banner con l'accento caduto — «Cura di te stesso
    e una truffa» e «Attacca i guru e peggio dei guru» — e tutti e due a
    schermo si leggono come un elenco invece che come la frase che il video
    dice. Il banner e cotto dentro il video: dopo non si corregge piu.

    Ma su tutti i 172 banner mai prodotti, quelli con una «e» isolata sono 12,
    e DIECI sono congiunzioni giuste: «Cos'e un archetipo? Guarda Gandalf e
    Yoda», «Van Gogh e Steve Jobs», «Ho 22 anni e voglio 4 figli», «Tre ore di
    scrolling e zero ricordi», «Blackout e io ero felice», «Scelse il piacere
    e diventò un asino», «Sai raccontarti? Berlusconi e Trump sì», «Ho 21 anni
    e zero appuntamenti», e due frasi lunghe. Due su dodici: una regola che
    bocciasse la «e» isolata ne rovinerebbe dieci per prenderne due.

    E nemmeno il parlato decide. Per «e una truffa» il parlato ha sia «è una
    truffa» sia «e una poi non mi soddisfa»; per «e peggio dei guru» non ha ne
    l'una ne l'altra, perche il banner parafrasa («loro di solito sono i
    peggiori»). Distinguere congiunzione e copula vuole la grammatica, non il
    confronto con l'audio.

    Quindi: il modello riceve l'istruzione di scrivere gli accenti (sta nella
    descrizione del campo hook e in RISCRITTURA), e questa funzione accende una
    spia nel log perche la mattina si guardi. Una spia che dice la verita vale
    piu di una regola che sbaglia dieci volte su dodici.
    """
    return bool(_E_SOLA.search(testo))


def troppo_corto(testo: str, min_parole: int = MIN_PAROLE) -> tuple[bool, int]:
    """(e troppo corto?, quante parole ha).

    Torna anche il numero, come radicato(), cosi chi chiama puo scriverlo nel
    log: «2 parole» si legge, «troppo corto» no.

    Il verdetto sta a parte e non si deduce dal numero perche zero parole
    vorrebbe dire «lungo abbastanza» a chiunque scriva `if corto:` — un
    banner vuoto e il caso piu corto di tutti, non il piu lungo.
    """
    n = quante(testo)
    return n < min_parole, n


# Parole troppo comuni per dire qualcosa sull'argomento: se l'unica cosa in
# comune fra banner e argomento e "la", il banner non nomina niente.
VUOTE = {
    "il", "lo", "la", "i", "gli", "le", "un", "uno", "una", "l", "dell",
    "di", "del", "della", "dei", "delle", "a", "al", "alla", "ai", "alle",
    "da", "dal", "dalla", "in", "nel", "nella", "con", "su", "sul", "sulla",
    "per", "tra", "fra", "e", "ed", "o", "ma", "che", "chi", "cui", "come",
    "non", "piu", "più", "sono", "essere", "fare", "cosa", "cose", "tuo",
    "tua", "tuoi", "tue", "mio", "mia", "si", "ti", "ci", "se", "quando",
}


# L'apostrofo in italiano incolla l'articolo alla parola: «l'ego» e «ego»
# sono la stessa parola, ma per il codice sono due stringhe diverse. Il
# 17/09 il banner «Niente ti farebbe cambiare idea? E ego» e stato bocciato
# perche la clip parlava di «l'ego nei dibattiti» — la stessa identica
# parola, respinta da un apostrofo.
ELISIONI = {"l", "d", "un", "all", "dall", "dell", "nell", "sull", "quell",
            "bell", "grand", "sant", "com", "anch", "po"}


def _radice(p: str) -> str:
    """La parola ridotta all'osso, per capire se due parole sono parenti.

    Due tagli, tutti e due nati da un errore misurato il 17/09:

    · Si butta via l'articolo elidato. «l'ego» diventa «ego».

    · Si taglia SEMPRE alla stessa lunghezza. Prima si tagliava a sei solo
      sopra le sette lettere, e questo faceva fallire proprio le parenti:
      «tifoso» ha sei lettere e restava intera, «tifoserie» ne ha nove e
      diventava «tifose». Stessa radice, due stringhe diverse, banner
      bocciato. Tagliare tutte allo stesso punto e l'unico modo perche il
      confronto sia simmetrico.
    """
    if "'" in p:
        testa, _, coda = p.partition("'")
        if coda and testa in ELISIONI:
            p = coda
        else:
            p = p.replace("'", "")
    return p[:5] if len(p) > 5 else p


def nomina_argomento(hook: str, argomento: str) -> bool:
    """Il banner nomina l'argomento della clip, o parla d'altro?

    LA REGOLA CHE MANCAVA. Il 6/09 e uscito un Reel sulla religione col
    titolo «Zanzara che depone le uova negli occhi». La zanzara nel video
    c'e — e l'esempio che porta il discorso — ma chi scorre legge il titolo
    e non capisce di cosa si parla, quindi non si ferma. Lorenzo: "un hook
    perfetto sarebbe stato «Perché Dio permette il male sugli animali?»".

    Il controllo e grezzo di proposito: basta una parola piena in comune fra
    banner e argomento. Non sa riconoscere i sinonimi, quindi ogni tanto
    boccia un banner buono — e per questo un "no" non butta via niente, fa
    solo riscrivere. Ma il caso che conta lo prende: fra «zanzara ... occhi»
    e «la fede in Dio» non c'e una parola in comune, e si vede subito.
    """
    if not argomento.strip():
        return True                     # senza argomento non c'e niente da verificare
    dette = {_radice(x) for x in parole(hook) if x not in VUOTE}
    cercate = {_radice(x) for x in parole(argomento) if x not in VUOTE}
    return bool(dette & cercate)


# Quante parole piene del banner devono sentirsi davvero nella clip.
#
# Misurato il 17/10 sulle dieci clip ferme in coda, contando le radici in
# comune fra banner e parlato della clip:
#
#   5/6  «Vuoi un fisico bestiale? Stai pensando male»
#   4/4  «La tua mente inconscia comanda il 95%»
#   3/5  «Perché per un ricco 2.000 euro sono pochi»
#   3/4  «Perché i più competenti restano invisibili?»
#   3/3  «Giapponese in 30 giorni»
#   2/4  «Essere competitivi è davvero una cosa brutta?»
#   1/4  «Ci metti settimane a prendere una decisione?»
#   1/4  «I soldi non fanno la felicità: falso»
#   0/3  «Prova a urlare in strada»
#   0/5  «Perdere 4 ore sui reel»
#
# Guardando questa colonna avevo messo la soglia a 2: le quattro in fondo
# sono le quattro che non funzionano, e la riga sembrava cadere da sola fra
# 2 e 1. Poi l'ho provata sul caso che ha dato il nome a tutta questa
# faccenda — la zanzara del 6/09 — e la soglia a 2 BOCCIA l'aggancio che
# Lorenzo stesso aveva indicato come quello giusto: «Perché Dio permette il
# male sugli animali?» su una clip dove si sente «zanzara», «occhi»,
# «bambini» e «dio buono». Una parola piena in comune su quattro, come «I
# soldi non fanno la felicità: falso». Il conteggio non sa distinguere un
# banner che GENERALIZZA bene (zanzara → animali, che senso ha → il male)
# da uno che riprende una frase tagliata via un attimo prima.
#
# Quindi la soglia resta a 1, cioe questo controllo risponde solo alla
# domanda che sa decidere: il banner parla di una cosa che in questa clip
# non si dice MAI? Prende due delle quattro — le due a zero — e le altre
# due restano a Lorenzo. Una soglia che boccia il buono insieme al cattivo
# non e piu severa, e solo piu rumorosa.
RADICI_MINIME = 1


def radicato(hook: str, parlato: str) -> tuple[bool, int, int]:
    """Il banner riprende parole che in QUESTA clip si sentono davvero?

    Torna (va bene, quante dentro, quante piene), cosi chi chiama puo dire
    nel log il numero invece di un "si"/"no".

    E' il controllo che nomina_argomento() non poteva fare. Quello confronta
    il banner con `argomento`, ma l'argomento lo scrive lo STESSO modello che
    ha scritto il banner, nello stesso respiro: se si e convinto che la clip
    parli dei reel, scrive «i reel» nell'argomento e «Perdere 4 ore sui reel»
    nel banner, e i due si danno ragione a vicenda. Due cose scritte dalla
    stessa penna non si verificano l'una con l'altra — misurato il 17/10,
    quella clip parlava di archetipi e personalita, zero parole in comune col
    suo banner, e il controllo l'aveva lasciata passare.

    Qui il confronto e con il parlato, che il modello non ha scritto.

    Resta grezzo come l'altro: non conosce i sinonimi, quindi puo bocciare un
    banner buono che parafrasa. Per questo un "no" non butta via la clip, fa
    riscrivere il banner — e la riscrittura adesso legge proprio la finestra
    di parlato di quella clip, quindi nasce con le parole giuste a portata.
    """
    piene = {_radice(x) for x in parole(hook) if x not in VUOTE}
    if not piene or not parlato.strip():
        # Senza parlato non si sa, e "non lo so" non e "colpevole". Chi
        # chiama ha gia la sua guardia, ma una funzione che inventa un
        # verdetto quando non ha il materiale e una trappola per il
        # prossimo che la usa da un altro punto.
        return True, 0, len(piene)
    dette = {_radice(x) for x in parole(parlato)}
    dentro = piene & dette
    basta = len(dentro) >= min(RADICI_MINIME, len(piene))
    return basta, len(dentro), len(piene)


# Le unita che trasformano un numero in una PROMESSA. «20 minuti» e un
# fatto, «20 anni di vita» e una promessa — e se nella clip non si sente, e
# una promessa che Lorenzo non ha fatto.
UNITA = {
    "anni", "anno", "mesi", "mese", "settimane", "settimana", "giorni",
    "giorno", "ore", "ora", "minuti", "minuto", "secondi", "secondo",
    "euro", "dollari", "mila", "milioni", "miliardi", "volte", "chili",
    "chilometri", "km", "clienti", "persone", "iscritti", "follower",
}


def numeri_non_detti(hook: str, parlato: str) -> list[str]:
    """Le coppie numero+unita del banner che nella clip non si sentono.

    Il 5/12 e uscito il banner «Sonno polifasico recuperi 20 anni di vita»
    su una clip che dice «Leonardo dormiva 20 minuti ogni 4 ore» e «hai
    molto piu tempo per vivere». Di anni non si parla mai: il 20 c'era (dei
    minuti) e la parola «anni» no. Il modello ha preso un numero vero e gli
    ha cambiato unita, e il risultato e esattamente la promessa da guru che
    il brand dice di combattere — su un profilo personale, col banner cotto
    nel video.

    Gli altri due controlli non potevano vederlo: nomina_argomento guarda se
    il banner nomina l'argomento (il sonno polifasico, e lo nomina), e
    radicato chiede UNA parola piena in comune col parlato (ce n'erano tre).
    Misurato sulle sette clip di cui ho il testo, alzare quella soglia non
    aiuta: il banner buono «Il sonno polifasico funziona davvero? Zero
    studi» prende 2 su 6 perche parafrasa, piu basso di questo che ne prende
    3 su 6. Serviva un controllo diverso, non lo stesso piu severo.

    LA REGOLA E' PRUDENTE DI PROPOSITO: non si pretende la coppia esatta, si
    pretende che l'UNITA si senta da qualche parte nella clip. Whisper
    scrive i numeri come gli pare — «vent'anni», «venti anni», «20 anni» —
    quindi inseguire la cifra darebbe falsi allarmi, e un falso allarme qui
    costa una clip: il banner va a riscrittura e se cade anche quella la
    clip si butta. Cercare la parola «anni» come pezzo di testo le prende
    tutte e tre.
    """
    if not parlato.strip():
        return []                      # senza parlato non si sa, e non si accusa
    detto = parlato.lower()
    pezzi = parole(hook)
    fuori = []
    for n, p in enumerate(pezzi[:-1]):
        if not p[0].isdigit():
            continue
        unita = pezzi[n + 1]
        if unita in UNITA and unita not in detto:
            fuori.append(f"{p} {unita}")
    return fuori


def e_contiguo(frammento: str, intero: str) -> bool:
    """Vero se `frammento` e un pezzo consecutivo di `intero`.

    Serve a impedire che l'accorciamento diventi una riscrittura: il modello
    puo solo TAGLIARE, non inventare parole nuove. Cosi il banner resta una
    frase che nel video si sente davvero.
    """
    f, i = parole(frammento), parole(intero)
    if not f or len(f) > len(i):
        return False
    return any(i[k:k + len(f)] == f for k in range(len(i) - len(f) + 1))


def trova_nel_parlato(words: list[dict], frase: str,
                      da: float, a: float) -> float | None:
    """A che secondo si comincia a pronunciare `frase`, fra `da` e `a`.

    `words` sono le parole con i tempi (da Whisper). Il confronto e sulle
    parole nude: la trascrizione scrive "perche", il banner "perché", e
    devono combaciare lo stesso.

    Tolleranza: bastano i primi tre quarti delle parole della frase, in
    ordine e consecutive. Whisper ogni tanto attacca o stacca una parola, e
    pretendere il calco esatto farebbe fallire il rilevamento proprio sulle
    frasi lunghe, che sono quelle che ne hanno piu bisogno.
    """
    cercate = parole(frase)
    if not cercate:
        return None

    trovato = _cerca(words, cercate, da, a)
    return trovato[0] if trovato else None


def trova_fine_nel_parlato(words: list[dict], frase: str,
                           da: float, a: float) -> float | None:
    """A che secondo si FINISCE di pronunciare `frase`. Gemella di sopra.

    Serve alla fine della clip come trova_nel_parlato serve all'inizio: il
    modello dice le ultime parole del Reel, e qui si ricava il secondo in
    cui smettono di sentirsi.
    """
    cercate = parole(frase)
    if not cercate:
        return None
    trovato = _cerca(words, cercate, da, a)
    return trovato[1] if trovato else None


def quasi_trovata(words: list[dict], frase: str,
                  da: float, a: float) -> str:
    """Il tratto di parlato piu vicino alla frase cercata. Solo per il log.

    Il 13/12 due clip su tre sono cadute su «la riga d'apertura non si
    ritrova nell'audio», e dal log non si poteva dire chi avesse torto: il
    modello che parafrasa invece di copiare, o il confronto che e troppo
    stretto. Le frasi erano:

        «molte persone utilizzano l'approccio, e tu non vuoi essere uno di
         questi»
        «I tuoi vent'anni, tra i 15 e i 30, sono un ottimo momento per
         prendersi dei rischi.»

    Un messaggio che dice «non l'ho trovata» e basta costringe a
    indovinare. Qui si stampa dove il confronto e arrivato piu avanti e che
    cosa c'era davvero scritto li: se le due righe si somigliano il
    confronto e troppo stretto, se non si somigliano il modello ha
    riscritto. Non decide niente, fa vedere.
    """
    # Le elisioni si spezzano qui come in _cerca(): se il messaggio contasse
    # le parole in un modo e la ricerca in un altro, direbbe «combaciano le
    # prime 3 su 9» mentre il confronto vero ne guarda dieci. Un messaggio
    # che misura una cosa diversa da quella che decide e un indizio falso.
    cercate = spezza_elisioni(parole(frase))
    dentro = [(w, spezza_elisioni(parole(w["word"])))
              for w in words if da - 0.5 <= w["start"] <= a]
    piatte = [(p, w["start"]) for w, pp in dentro for p in pp]
    if not cercate or not piatte:
        return "(niente parlato in questo tratto)"
    testo = [p for p, _ in piatte]
    meglio, dove = 0, 0
    for k in range(len(testo)):
        n = 0
        while (n < len(cercate) and k + n < len(testo)
               and testo[k + n] == cercate[n]):
            n += 1
        if n > meglio:
            meglio, dove = n, k
    if meglio == 0:
        return (f"nessuna delle {len(cercate)} parole combacia nemmeno "
                f"all'inizio: il modello non ha copiato dal parlato")
    coda = " ".join(testo[dove:dove + meglio + 6])
    return (f"combaciano le prime {meglio} parole su {len(cercate)}, a "
            f"{piatte[dove][1]:.0f}s, dove il parlato dice «{coda}»")


def spezza_elisioni(pezzi: list[str]) -> list[str]:
    """Le stesse parole, con le elisioni spezzate come le spezza Whisper.

    SERVE SOLO A CERCARE UNA FRASE DENTRO IL PARLATO, e il 28/12 ho misurato
    quanto costava non averlo. Il 25/12 una clip buona e stata buttata cosi:

        ⚠️ «Il tuo stato d'animo segue le azioni che fai» non si ritrova
           nell'audio
           ↳ combaciano le prime 3 parole su 9, a 300s, dove il parlato dice
             «il tuo stato d 'animo segue le azioni che»

    Quella frase C'ERA, identica. Whisper aveva staccato l'elisione — «d» e
    «'animo» come due parole — e il modello l'aveva scritta attaccata, quindi
    il confronto si fermava alla quarta parola per sempre. E' lo stesso
    difetto per cui a settembre ho scritto ricuci(), applicato ai banner e
    mai alla ricerca nel parlato.

    Spezzare tutt'e due le parti sull'apostrofo le rimette d'accordo: «d'animo»
    diventa «d» + «animo» da una parte e dall'altra.

    NON si tocca parole(): quella conta le parole del banner, e li il numero
    conta davvero (MAX_PAROLE = 7, MIN_PAROLE = 3, e la distribuzione dei 172
    banner che ho misurato il 20/12). Con l'apostrofo spezzato «Conosci la
    storia dell'elefante e del palo?» passerebbe da 7 parole a 8, e tutte le
    soglie misurate si sposterebbero sotto i piedi. Qui invece si cerca, e
    cercare non conta niente.

    Quello che il 28/12 NON cambia: le righe davvero inventate restano fuori.
    Le altre due cadute misurate erano «C'è una bellissima frase che disse in
    una trasmissione Fedez a suo figlio» (nessuna delle 13 parole combacia) e
    «c'è un tipo di terapia che si chiama terapia d'urto» (nessuna delle 10):
    li non c'e elisione che tenga, il modello non ha copiato dal parlato.
    """
    fuori: list[str] = []
    for p in pezzi:
        fuori.extend(x for x in p.split("'") if x)
    return fuori


def _cerca(words: list[dict], cercate: list[str],
           da: float, a: float) -> tuple[float, float] | None:
    """(quando comincia, quando finisce) la frase cercata, o None.

    Il confronto e sulle parole nude: la trascrizione scrive "perche", il
    banner "perché", e devono combaciare lo stesso. Bastano i primi tre
    quarti delle parole, in ordine e consecutive — Whisper ogni tanto
    attacca o stacca una parola, e pretendere il calco esatto farebbe
    fallire proprio sulle frasi lunghe, che sono quelle che ne hanno piu
    bisogno.

    E le elisioni si spezzano da tutt'e due le parti: vedi spezza_elisioni(),
    che e la riparazione del 28/12 e costava una clip a lavorazione.
    """
    dentro = [(w, spezza_elisioni(parole(w["word"])))
              for w in words if da - 0.5 <= w["start"] <= a]
    piatte: list[tuple[str, float, float]] = []
    for w, pp in dentro:
        for p in pp:
            piatte.append((p, w["start"], w["end"]))
    if not piatte:
        return None

    cercate = spezza_elisioni(cercate)
    testo = [p for p, _, _ in piatte]
    minimo = max(3, int(len(cercate) * 0.75))
    # Si prova prima con la frase intera, poi accorciandola dalla coda.
    for lunghezza in range(len(cercate), minimo - 1, -1):
        pezzo = cercate[:lunghezza]
        for k in range(len(testo) - lunghezza + 1):
            if testo[k:k + lunghezza] == pezzo:
                return piatte[k][1], piatte[k + lunghezza - 1][2]
    return None


# Dove una frase italiana si spezza naturalmente. I due punti per primi:
# nella lingua parlata quello che viene dopo i due punti e quasi sempre la
# frase forte, e la premessa sta davanti.
SEPARATORI = r"[:;–—]|,|\s+\bma\b\s+|\s+\bpero\b\s+|\s+\bperò\b\s+|\s+\bquindi\b\s+"


def spezza(intero: str, max_parole: int = MAX_PAROLE) -> str | None:
    """Ritaglia meccanicamente il pezzo migliore, senza chiedere a nessuno.

    E l'ultima rete quando il modello, invece di tagliare, riscrive: il 4/09
    su quattro agganci lunghi ne ha accorciato bene uno solo, e gli altri tre
    erano parafrasi respinte da e_contiguo. La guardia faceva il suo mestiere,
    ma il risultato era comunque un banner lungo.

    Qui non c'e niente da riscrivere: si spezza la frase dove si spezza da
    sola — due punti, punto e virgola, virgola, "ma" — e si tiene il tratto
    che sta nel limite. A parita di lunghezza vince quello piu avanti, perche
    in italiano la premessa sta davanti e la frase che fa male viene dopo.

    Torna None se nessun tratto regge: meglio un aggancio lungo che un
    moncone di due parole che non vuol dire niente.
    """
    # Si spezza tenendo da parte i separatori, perche SERVE sapere quale
    # pezzo viene subito dopo i due punti: e quasi sempre quello buono.
    parti = re.split(f"({SEPARATORI})", intero)
    pezzi: list[str] = []
    dopo_i_due_punti: list[bool] = []
    due_punti_visti = False
    for k, grezzo in enumerate(parti):
        if grezzo is None:
            continue
        if k % 2 == 1:                      # e un separatore
            if ":" in grezzo:
                due_punti_visti = True
            continue
        testo = grezzo.strip(" ,;:—–")
        if testo:
            pezzi.append(testo)
            dopo_i_due_punti.append(due_punti_visti)
    if len(pezzi) < 2:
        return None

    migliore = None
    voto_migliore = (-1, 1, -1)
    for i in range(len(pezzi)):
        for j in range(i + 1, len(pezzi) + 1):
            tratto = " ".join(pezzi[i:j])
            n = quante(tratto)
            # Sotto le tre parole non e una frase, e sopra il limite non e
            # una riga: in mezzo si sceglie.
            if not (3 <= n <= max_parole):
                continue
            # Deve restare un pezzo consecutivo dell'originale, come tutto
            # il resto del meccanismo.
            if not e_contiguo(tratto, intero):
                continue
            # L'ORDINE DI PREFERENZA, corretto il 4/09 dopo averlo visto
            # sbagliare: prima quello che sta DOPO i due punti (in italiano
            # la premessa sta davanti e la frase che fa male viene dopo),
            # poi il PIU VICINO ai due punti — non l'ultimo. Con la regola
            # vecchia, su «...a 25 anni: quello studio e falso, i
            # partecipanti avevano al massimo 20 anni» sceglieva la coda
            # («i partecipanti avevano...») invece del pugno («quello studio
            # e falso»). A parita, il tratto piu lungo porta piu contesto.
            voto = (1 if dopo_i_due_punti[i] else 0, -i, n)
            if voto > voto_migliore:
                voto_migliore, migliore = voto, tratto
    if migliore is None:
        return None
    return migliore[0].upper() + migliore[1:]


def candidati(intero: str, max_parole: int = MAX_PAROLE,
              minimo: int = 4) -> list[str]:
    """Tutti i tratti consecutivi di 4-7 parole dentro l'aggancio.

    E il cambio di impostazione del 5/09. Finora si CHIEDEVA al modello di
    tagliare e poi si controllava se aveva obbedito: su quattro agganci veri
    ne ha tagliati bene uno, gli altri tre erano parafrasi e sono stati
    respinti. Chiedere e controllare e una lotta.

    Qui il taglio lo genera il codice — tutte le finestre possibili — e al
    modello resta solo la cosa che sa fare davvero: dire quale delle frasi
    gia pronte colpisce di piu. Cosi la contiguita non e piu una regola da
    far rispettare: e una proprieta di come le opzioni sono nate. Nessuna
    puo essere una riscrittura, perche nessuna e stata scritta.

    Copre anche i casi senza punteggiatura, dove spezza() alza le mani: su
    «...allena il tuo cervello a fare lo spettatore invece del protagonista»
    non c'e nessun due punti, ma «il tuo cervello a fare lo spettatore» e li
    dentro e si regge.
    """
    # Si lavora sulle parole con la loro punteggiatura attaccata, cosi il
    # tratto scelto si puo restituire leggibile invece che spellato.
    pezzi = intero.split()
    # Nessun tratto puo SCAVALCARE un due punti o un punto fermo. Fra le 62
    # opzioni offerte per l'aggancio sui 25 anni ce n'erano di questo tipo:
    # «di svilupparsi a 25 anni: quello studio» — meta premessa e meta
    # pugno, incollate. Come banner non vogliono dire niente, e offrirle
    # significa dare al modello la possibilita di sceglierne una. La virgola
    # invece si attraversa: «nebbia mentale, ansia, libido a zero» e una
    # riga sola e funziona.
    muro_dopo = [ha_muro(w) for w in pezzi]
    fuori: list[str] = []
    visti: set[str] = set()
    for i in range(len(pezzi)):
        for n in range(minimo, max_parole + 1):
            if i + n > len(pezzi):
                break
            if any(muro_dopo[i:i + n - 1]):
                break                       # oltre il muro non si va
            tratto = " ".join(pezzi[i:i + n]).strip(" ,;:—–.")
            if not (minimo <= quante(tratto) <= max_parole):
                continue
            chiave = " ".join(parole(tratto))
            if chiave in visti:
                continue
            visti.add(chiave)
            fuori.append(tratto)
    return fuori


SCELTA = """Devo mettere UNA RIGA di testo sopra la testa di chi parla in un \
Reel: la frase che ferma lo scroll. L'aggancio che ho e troppo lungo, quindi \
ho gia ritagliato tutti i pezzi possibili e ora devo scegliere.

AGGANCIO INTERO:
{intero}

PEZZI FRA CUI SCEGLIERE:
{elenco}

Scegli il numero del pezzo che:
- si regge DA SOLO per chi non ha visto niente e non legge il resto;
- colpisce di piu — contraddice qualcosa, nomina una cosa concreta, fa male. \
Di solito NON e la premessa;
- comincia e finisce dove comincerebbe e finirebbe una frase, non a meta di \
un'espressione ("a fare lo" no, "il tuo cervello a fare lo spettatore" si).

Rispondi SOLO col numero. Se nessun pezzo si regge da solo, rispondi 0: \
meglio un aggancio lungo che un moncone senza senso."""


def scegli_tratto(intero: str, *, model: str,
                  max_parole: int = MAX_PAROLE) -> str | None:
    """Fa scegliere al modello UNO dei tratti gia ritagliati dal codice."""
    opzioni = candidati(intero, max_parole)
    if not opzioni:
        return None
    elenco = "\n".join(f"{k + 1}. {o}" for k, o in enumerate(opzioni))
    for tentativo in (1, 2, 3):
        try:
            # IL BUDGET NON E' LA LUNGHEZZA DELLA RISPOSTA. Chiedere "dimmi
            # solo un numero" non vuol dire che bastino pochi token: prima
            # della risposta il modello ragiona, e quel ragionamento consuma
            # il budget. Con 200 la risposta usciva VUOTA con
            # stop_reason=max_tokens — il modello veniva tagliato mentre
            # pensava e non arrivava mai a dire il numero. Il 5/09 questo ha
            # spento in silenzio due passaggi su tre della catena.
            r = _cliente().messages.create(
                model=model, max_tokens=3000,
                messages=[{"role": "user", "content": SCELTA.format(
                    intero=intero, elenco=elenco)}],
            )
            conto.segna('scelta tratto', r.usage)
            testo = "".join(b.text for b in r.content if b.type == "text")
            numeri = re.findall(r"\d+", testo)
            if not numeri:
                # Prima si tornava None e basta: il passaggio spariva dal
                # log e sembrava non essere mai stato scritto.
                print(f"      ⚠️ Scelta del tratto senza numero "
                      f"(stop_reason={r.stop_reason}, testo={testo[:40]!r})")
                return None
            k = int(numeri[0])
            if k == 0 or k > len(opzioni):
                return None
            scelto = opzioni[k - 1]
            # Cintura e bretelle: e nato da un taglio, ma si verifica lo stesso.
            if not e_contiguo(scelto, intero):
                return None
            return scelto[0].upper() + scelto[1:]
        except Exception as e:                          # noqa: BLE001
            print(f"      ⚠️ Scelta del tratto, tentativo {tentativo}/3 ({e})")
            if tentativo < 3:
                time.sleep(tentativo * 4)
    return None


PROMPT = """Questi sono gli agganci di alcuni Reel: la frase che compare \
scritta a schermo sopra la testa di chi parla, e che deve fermare lo scroll.

Sono troppo lunghi. A schermo diventano quattro righe di testo, e chi scorre \
non si ferma a leggere un paragrafo: si ferma su UNA RIGA che colpisce.

Per ognuno, estrai il frammento piu forte che c'e gia dentro, al massimo \
{max_parole} parole.

REGOLE FERREE:
- Puoi solo TAGLIARE. Ogni parola che scrivi deve essere presa dall'aggancio \
originale, nello stesso ordine e consecutive. Non aggiungere, non cambiare, \
non riordinare, non coniugare diversamente.
- Scegli il pezzo che colpisce di piu, non il primo che capita: quello che \
contraddice, che nomina la cosa concreta, che fa male. Di solito NON e la \
premessa: e quello che viene dopo i due punti, dopo la virgola, dopo il "ma".
- Deve reggersi da solo per chi non ha visto niente.
- Niente virgolette, niente punto finale.

Esempio del criterio, con le parole di chi lo ha chiesto:
  originale: "selezionando quale comportamento mi e utile e a quel punto \
basta eseguirlo ed e li che pensare diventa roba da stupidi"
  giusto:    "pensare diventa roba da stupidi"

AGGANCI:
{elenco}

Rispondi SOLO con un oggetto JSON {{"numero": "frammento"}}, usando i numeri \
qui sopra. Nessun'altra parola."""


def accorcia(hooks: dict[int, str], *, model: str,
             max_parole: int = MAX_PAROLE) -> dict[int, str]:
    """Riduce a una riga gli agganci troppo lunghi, tagliando e basta.

    Torna solo quelli effettivamente accorciati e verificati. Un frammento
    che non risulta contiguo all'originale viene scartato: meglio tenere
    l'aggancio lungo che metterne a schermo uno che nel video non si sente.
    """
    lunghi = {i: h for i, h in hooks.items() if quante(h) > max_parole}
    if not lunghi:
        return {}

    elenco = "\n".join(f"{i}. {h}" for i, h in sorted(lunghi.items()))

    # Si riprova. Il 4/09 una singola "Connection error." ha fatto uscire
    # tutti e cinque gli agganci lunghi — 20, 28, 23, 22 parole — cioe
    # esattamente il difetto che Lorenzo aveva appena chiesto di togliere.
    # Un inciampo di rete non deve costare la correzione: questo passaggio
    # non e un ornamento, e la regola.
    risposta = None
    for tentativo in (1, 2, 3):
        try:
            risposta = _cliente().messages.create(
                model=model,
                max_tokens=1200,
                messages=[{"role": "user", "content": PROMPT.format(
                    max_parole=max_parole, elenco=elenco)}],
            )
            conto.segna('accorcia banner', risposta.usage)
            break
        except Exception as e:                  # noqa: BLE001
            print(f"      ⚠️ Accorciamento, tentativo {tentativo}/3 fallito ({e})")
            if tentativo < 3:
                time.sleep(tentativo * 4)
    # Qui non si esce MAI in anticipo. Il 5/09 il modello ha risposto senza
    # graffe, questa funzione ha fatto "return {}" e i tre agganci lunghi
    # sono usciti lunghi — 17, 16 e 20 parole. Le due reti scritte apposta
    # sotto (scegli fra i tratti pronti, taglia sui due punti) non sono
    # nemmeno state sfiorate: erano irraggiungibili proprio nel caso in cui
    # servivano. Una rete di sicurezza dopo un return non e una rete.
    grezzo: dict = {}
    if risposta is None:
        print("      ⛔ Accorciamento: nessuna risposta dopo 3 tentativi, "
              "passo alle reti")
    else:
        testo = "".join(b.text for b in risposta.content if b.type == "text")
        inizio, fine = testo.find("{"), testo.rfind("}")
        if inizio < 0 or fine < 0:
            print(f"      ⚠️ Accorciamento senza graffe ({testo[:60]!r}), "
                  f"passo alle reti")
        else:
            try:
                letto = json.loads(testo[inizio:fine + 1])
                grezzo = letto if isinstance(letto, dict) else {}
            except json.JSONDecodeError:
                print("      ⚠️ Accorciamento con JSON rotto, passo alle reti")

    buoni: dict[int, str] = {}
    for chiave, frammento in grezzo.items():
        try:
            i = int(chiave)
        except (TypeError, ValueError):
            continue
        if i not in lunghi or not isinstance(frammento, str):
            continue
        frammento = frammento.strip().strip('"').rstrip(".")
        if not frammento:
            continue
        if quante(frammento) > max_parole:
            print(f"      ⚠️ Frammento ancora lungo, scartato: «{frammento}»")
            continue
        if not e_contiguo(frammento, lunghi[i]):
            # Questo e il controllo che conta: senza, il modello "accorcia"
            # riscrivendo, e il banner torna a dire cose che nel video non
            # si sentono — cioe esattamente il difetto di partenza.
            print(f"      ⚠️ Frammento riscritto invece che tagliato, scartato: "
                  f"«{frammento}»")
            continue
        buoni[i] = frammento[0].upper() + frammento[1:]

    # ULTIMA RETE. Quello che il modello non ha saputo tagliare — perche ha
    # riscritto, o perche non ha risposto per quella riga — lo si taglia a
    # mano, spezzando la frase dove si spezza da sola. Non risolve tutto:
    # sui quattro agganci veri del 4/09 sera ne recupera uno (quello coi due
    # punti) e lascia stare gli altri due, che non hanno un punto di rottura.
    # E' una rete, non una soluzione, e va detto invece che vantato.
    for i, intero in lunghi.items():
        if i in buoni:
            continue
        # Secondo giro, con le carte in tavola: invece di chiedere di
        # tagliare, si mostrano i tagli gia fatti e si chiede solo di
        # scegliere. Cosi una riscrittura non e nemmeno possibile.
        tratto = scegli_tratto(intero, model=model, max_parole=max_parole)
        if tratto:
            print(f"      ✂️ Scelto fra i tratti pronti: «{tratto}»")
            buoni[i] = tratto
            continue
        # Terzo giro, senza chiedere niente a nessuno.
        tratto = spezza(intero, max_parole)
        if tratto:
            print(f"      ✂️ Tagliato a mano sui due punti: «{tratto}»")
            buoni[i] = tratto
    # E IL PAVIMENTO SI CONTROLLA QUI, DOPO TUTTE E TRE LE STRADE. I controlli
    # sul banner (nomina l'argomento, radicato nel parlato, numeri non
    # inventati) girano in brain.py PRIMA di questa funzione, e questa
    # funzione riscrive il banner dopo: qualunque cosa esca di qui non viene
    # piu guardata da nessuno. E' lo stesso difetto del cold open, che era
    # sfuggito a sei regole perche veniva montato per ultimo — un vincolo
    # controllato prima che qualcosa venga rifatto non e un vincolo.
    #
    # Quindi il pavimento sta all'uscita, e copre tutte e tre le strade: il
    # frammento del modello, il tratto scelto e il taglio a mano. Chi cade
    # non lascia un banner corto: lascia il banner lungo, che e brutto ma
    # dice di cosa si parla.
    for i in list(buoni):
        corto, n = troppo_corto(buoni[i])
        if corto:
            print(f"      ⚠️ Frammento di {n} parole, troppo corto per dire "
                  f"qualcosa, scartato: «{buoni[i]}»")
            del buoni[i]
    ancora_lunghi = [i for i in lunghi if i not in buoni]
    if ancora_lunghi:
        print(f"      ⚠️ {len(ancora_lunghi)} agganci restano lunghi: non c'e "
              f"un punto dove spezzarli senza mutilarli")
    return buoni


# ---------------------------------------------------------------------------
# IL BANNER PRESO DAL PARLATO
#
# Il 5/09, su cinque clip su cinque, il log diceva "L'aggancio non si ritrova
# nel parlato". Non era un caso sfortunato: era garantito. Il banner nasce
# come frase SCRITTA dal modello (e poi riscritta, se la prova a freddo la
# boccia), e accorcia() ne ritaglia un pezzo — ma un pezzo di una frase
# scritta resta una frase scritta. Cercarla nel sonoro non poteva funzionare.
#
# Quindi la si prende dall'altra parte. Le righe candidate sono pezzi di
# parlato veri, con dentro il secondo esatto in cui vengono pronunciate: al
# modello resta solo da dire quale ferma lo scroll. Banner e voce non
# possono divergere, perche sono la stessa cosa.
#
# Lorenzo, 4/09: «bastava iniziare dicendo "pensare e roba da stupidi" e poi
# partire». Quella frase lui l'ha presa dal video, non l'ha inventata.
# ---------------------------------------------------------------------------

# (MURI e ha_muro() stanno in cima al file: servono gia a candidati().)
# Dopo una virgola si puo tirare dritto, ma li comincia anche una riga buona.
VIRGOLE = ","
# Nel parlato la punteggiatura di Whisper salta; il silenzio no.
PAUSA = 0.45
# Parole con cui una riga NON puo cominciare: sono legature, e chi le legge
# da sole sente che manca qualcosa prima.
#
# Mancavano gli articoli. Il 13/10 Lorenzo ha guardato i Reel e ha detto che
# «la conversazione spesso parte a metà, quindi il Reel non parte in un
# momento interessante». Nel log della lavorazione di sabato, due clip su tre:
#
#     ▶️ «i buoni propositi non funzionano»            manca "il motivo per cui"
#     ▶️ «prossimi 90 giorni sono fuori da Instagram»  manca "i"
#
# "i" e "prossimi" non erano in questa lista, quindi passavano.
LEGATURE = {"e", "ed", "che", "di", "del", "della", "dello", "dei", "delle",
            "degli", "a", "al", "allo", "alla", "ai", "alle", "agli",
            "da", "dal", "dallo", "dalla", "dai", "dalle", "dagli",
            "in", "nel", "nello", "nella", "nei", "nelle", "negli",
            "con", "col", "coi", "su", "sul", "sullo", "sulla", "sui",
            "sulle", "sugli", "per", "tra", "fra", "come", "se", "o",
            "oppure", "cioe", "cioè", "ecco", "poi", "anche", "pure",
            "appunto", "gia", "già", "li", "lì", "ci", "ne", "il", "lo",
            "la", "i", "le", "gli", "un", "uno", "una", "mi", "ti", "si", "vi"}

# Perche una lista di parole non basta. «prossimi 90 giorni sono fuori da
# Instagram» comincia con un aggettivo: nessuna lista di legature lo fermera
# mai, perche il difetto non e la parola, e il POSTO. Serviva una prova che
# li cominci qualcosa, e le prove possibili sono tre:
#
#     muro     la parola prima finisce con . : ; ? !  → proposizione nuova
#     virgola  la parola prima finisce con una virgola
#     pausa    fra le due parole c'e silenzio (>= PAUSA secondi)
#
# Chi non ne ha nessuna non viene offerto. Questo e l'opposto di come stava
# scritto prima — «si taglia dappertutto e si scarta solo cio che comincia
# con una legatura» — e il motivo per cui si puo cambiare adesso e che il
# mestiere di questa riga e cambiato: il banner lo scrive un altro pezzo di
# codice da settembre, qui resta SOLO da dove parte la clip. Una riga che fa
# da titolo puo stare in mezzo a un periodo («pensare diventa roba da
# stupidi»); un punto da cui far partire l'audio, no.
#
# Il prezzo: dove Whisper non mette punteggiatura per minuti e non ci sono
# pause, non si offre niente e la clip parte dove l'ha tagliata la selezione,
# che segue le frasi. E' il prezzo giusto: nel Reel dell'11/09 la prima cosa
# che si sentiva era «a credere fermamente nel dio cristiano» — una "a"
# appesa a una frase che chi guarda non ha sentito. Meglio nessuna riga.
PROVE_APERTURA = ("muro", "pausa_forte", "svolta", "virgola", "pausa")

# Un secondo di silenzio vale un punto. La prima versione di questa regola
# metteva tutte le pause nello stesso mazzo, e cosi «il problema e un altro»
# dopo SEI secondi di silenzio veniva scartato perche comincia con "il":
# prova debole + legatura in testa. Ma dopo sei secondi li comincia una frase
# quanto dopo un punto.
PAUSA_FORTE = 1.0

# Le parole che aprono una proposizione da sole, senza bisogno che prima ci
# sia un segno o un silenzio: segnano una svolta nel discorso. Era nel
# disegno originale («dopo un ma») e serve ancora — «Ma i clienti non
# arrivano lo stesso» e un buon punto da cui far partire un Reel.
SVOLTE = {"ma", "pero", "però", "invece", "anzi", "eppure", "tuttavia"}

# Le prove che bastano a giustificare una legatura in testa: dopo di loro
# comincia una frase nuova, e un articolo e il suo inizio naturale.
PROVE_FORTI = ("muro", "pausa_forte")

# Dopo un punto, un articolo o una preposizione in testa non e un troncone:
# e l'inizio di una frase. «Gli obiettivi annuali non funzionano mai» e «In
# Cina nessuno vede Gesù» — il secondo e fra i Reel piu visti del profilo —
# comincerebbero entrambi con una legatura, e scartarli sarebbe sbagliato.
# La prima versione di questa regola lo faceva: la prova la trovava e poi la
# legatura la buttava via. Le congiunzioni e i pronomi atoni invece restano
# fuori anche dopo un punto, perche «E quindi...» o «Gli ho detto...» suonano
# come una continuazione comunque.
AMMESSE_DOPO_MURO = {"il", "lo", "la", "i", "le", "gli", "un", "uno", "una",
                     "di", "del", "dello", "della", "dei", "delle", "degli",
                     "a", "al", "allo", "alla", "ai", "alle", "agli",
                     "da", "dal", "dallo", "dalla", "dai", "dalle", "dagli",
                     "in", "nel", "nello", "nella", "nei", "nelle", "negli",
                     "con", "col", "coi", "su", "sul", "sullo", "sulla",
                     "sui", "sulle", "sugli", "per", "tra", "fra"}


def _attacco(dentro: list[dict], i: int, *, pausa: float) -> str:
    """Che prova c'e che a `dentro[i]` cominci qualcosa. Stringa vuota = nessuna.

    La prima parola della finestra non vale come inizio: la finestra comincia
    dove l'ha tagliata la selezione, non dove comincia una frase. Era proprio
    la rete di sicurezza che l'11/09 ha fatto passare la "a" sospesa.
    """
    if i == 0:
        return ""
    prima = dentro[i - 1]
    testo = prima["word"].strip()
    silenzio = dentro[i]["start"] - prima["end"]
    if testo.endswith(tuple(MURI)):
        return "muro"
    if silenzio >= PAUSA_FORTE:
        return "pausa_forte"
    mia = parole(dentro[i]["word"])
    if mia and mia[0] in SVOLTE:
        return "svolta"
    if testo.endswith(tuple(VIRGOLE)):
        return "virgola"
    if silenzio >= pausa:
        return "pausa"
    return ""


def tratti_parlati(words: list[dict], da: float, a: float, *,
                   max_parole: int = MAX_PAROLE, minimo: int = 4,
                   pausa: float = PAUSA,
                   gia_usati: frozenset[str] = frozenset()) -> list[dict]:
    """Le righe da 4-7 parole realmente pronunciate fra `da` e `a`.

    Ognuna comincia dove c'e una PROVA che cominci una proposizione — un
    muro di punteggiatura, una virgola, o una pausa misurata fra le parole —
    e non comincia con una legatura. E ognuna porta il secondo in cui parte:
    e quello il punto da cui far partire la clip.

    Questa riga di docstring ha detto il falso per un mese: diceva "inizio
    frase, dopo una virgola, dopo una pausa" mentre il codice sotto offriva
    ogni singola parola che non fosse una legatura. Misurato sul parlato vero
    dell'11/09: 255 righe offerte in 26 secondi, tutte frammenti a meta
    frase. Chi rileggeva il file credeva che il caso fosse coperto.
    """
    dentro = [w for w in words if da - 0.5 <= w["start"] <= a]
    if len(dentro) < minimo:
        return []

    testi = [w["word"].strip() for w in dentro]
    muro = [ha_muro(t) for t in testi]

    # Due filtri che fanno due lavori diversi: la PROVA dice che li comincia
    # qualcosa, la legatura dice che quella parola non puo stare in testa.
    # Servono entrambi — dopo una virgola puo esserci «e poi», che una prova
    # ce l'ha ma in testa non si regge.
    inizi = []
    for i, t in enumerate(testi):
        prova = _attacco(dentro, i, pausa=pausa)
        if not prova:
            continue
        primo = parole(t)[0] if parole(t) else ""
        if primo in LEGATURE and not (prova in PROVE_FORTI
                                      and primo in AMMESSE_DOPO_MURO):
            continue
        inizi.append((i, prova))

    fuori: list[dict] = []
    visti: set[str] = set()
    for i, prova in inizi:
        for n in range(minimo, max_parole + 1):
            if i + n > len(testi):
                break
            if any(muro[i:i + n - 1]):
                break                       # oltre il muro non si va
            testo = ricuci(" ".join(testi[i:i + n]).strip(" ,;:—–."))
            if not (minimo <= quante(testo) <= max_parole):
                continue
            chiave = " ".join(parole(testo))
            if chiave in visti or chiave in gia_usati:
                continue
            visti.add(chiave)
            fuori.append({"testo": testo, "start": dentro[i]["start"],
                          "attacco": prova})
    return fuori


DAL_PARLATO = """Devo mettere UNA RIGA di testo sopra la testa di chi parla in \
un Reel — la frase che ferma lo scroll — e il video deve PARTIRE esattamente \
da quella frase. Quindi la riga non posso scriverla: devo pescarla fra le \
cose che nel video vengono dette davvero.

Qui sotto ci sono tutte le righe pronunciate in questa clip, gia ritagliate. \
Scegline UNA.

Di cosa parla la clip: {tema}

RIGHE PRONUNCIATE:
{elenco}

Scegli quella che:
- si regge DA SOLA per chi non ha visto niente e non sa nulla del video;
- colpisce di piu: contraddice qualcosa che si da per scontato, nomina una \
cosa concreta, fa male. Di solito NON e la premessa;
- funziona come PRIMA COSA che si sente, non come conclusione di un \
ragionamento (niente "quindi", "ecco perche", "come dicevo").

Esempio del criterio, con le parole di chi lo ha chiesto: in un video che \
diceva "selezionando quale comportamento mi e utile e a quel punto basta \
eseguirlo ed e li che pensare diventa roba da stupidi", la riga giusta era \
"pensare diventa roba da stupidi".

Se NESSUNA regge da sola davanti a uno che non ha contesto, rispondi \
NESSUNA: meglio niente che una riga che non vuol dire niente.

Rispondi SOLO col numero, oppure NESSUNA. Nessun'altra parola."""


# I budget da provare, in ordine, per la scelta della riga parlata.
#
# 3000 e nato dopo due tentativi sbagliati nella stessa serata. Prima 16,
# pensando "tanto deve dire solo un numero": risposta vuota su cinque clip su
# cinque (run 101). Poi 200: ancora vuota su quattro su cinque (run 104), e
# stavolta lo stop_reason l'ha detto — max_tokens. Il modello non veniva
# tagliato mentre scriveva la risposta: veniva tagliato mentre RAGIONAVA,
# prima di arrivare a scriverla. Il budget non e la lunghezza della risposta,
# e tutto cio che serve per produrla.
#
# E 3000 non basta sempre. Il 27/09 la clip 3 del video sull'ateismo e uscita
# con questa riga nel log:
#
#     ⚠️ Scelta dal parlato: risposta vuota (stop_reason=max_tokens)
#     ▶️ Nessuna riga d'apertura scelta: la clip parte dove l'ha tagliata Claude
#
# Tre tentativi c'erano gia, ma li consumavano solo le ECCEZIONI: una
# risposta vuota tornava None al primo colpo. Quindi il codice sapeva dal
# stop_reason che il budget era corto, e si arrendeva invece di allargarlo —
# l'informazione c'era e non veniva usata. Adesso ogni tentativo e piu largo
# del precedente.
BUDGET_PARLATO = (3000, 8000, 20000)


def scegli_parlato(tratti: list[dict], *, tema: str, model: str) -> dict | None:
    """Fa scegliere al modello quale riga pronunciata diventa il banner."""
    if not tratti:
        return None
    elenco = "\n".join(f"{i}. {t['testo']}" for i, t in enumerate(tratti))
    for tentativo, budget in enumerate(BUDGET_PARLATO, start=1):
        try:
            r = _cliente().messages.create(
                model=model, max_tokens=budget,
                messages=[{"role": "user", "content": DAL_PARLATO.format(
                    tema=tema, elenco=elenco)}],
            )
            conto.segna('riga parlata', r.usage)
            testo = "".join(b.text for b in r.content if b.type == "text").strip()
            if not testo:
                # Il motivo dello stop e l'unica cosa che distingue "il
                # modello non ha risposto" da "l'ho tagliato io": senza,
                # si ricomincia a indovinare. E se e stato il budget, si
                # riprova piu larghi invece di rinunciare alla clip.
                print(f"      ⚠️ Scelta dal parlato: risposta vuota "
                      f"(stop_reason={r.stop_reason}, budget={budget})")
                if (r.stop_reason == "max_tokens"
                        and tentativo < len(BUDGET_PARLATO)):
                    print(f"      ↗️ Riprovo con {BUDGET_PARLATO[tentativo]} "
                          f"token: il ragionamento non ci stava")
                    continue
                return None
            if "NESSUN" in testo.upper():
                print("      ▶️ Nessuna riga pronunciata regge da sola: "
                      "tengo il banner scritto")
                return None
            numeri = re.findall(r"\d+", testo)
            if numeri and 0 <= int(numeri[0]) < len(tratti):
                return tratti[int(numeri[0])]
            print(f"      ⚠️ Scelta dal parlato illeggibile ({testo[:40]!r})")
            return None
        except Exception as e:                  # noqa: BLE001
            print(f"      ⚠️ Scelta dal parlato, tentativo "
                  f"{tentativo}/{len(BUDGET_PARLATO)} ({e})")
            if tentativo < len(BUDGET_PARLATO):
                time.sleep(tentativo * 4)
    return None


def dal_parlato(words: list[dict], da: float, a: float, *, tema: str,
                model: str, max_parole: int = MAX_PAROLE,
                gia_usati: frozenset[str] = frozenset()) -> dict | None:
    """La riga del banner, presa dalle parole davvero pronunciate.

    Torna {"testo", "start"} — la frase e il secondo in cui parte — oppure
    None, e allora si tiene il banner scritto e la clip parte dov'era.
    """
    # `gia_usati` sono i banner gia assegnati alle altre clip di questo
    # video. Il 6/09 le clip 3 e 4 sono uscite col banner identico — «perdi
    # la voglia di fare letteralmente tutto» tutte e due — perche le loro
    # finestre si sovrapponevano e la frase migliore era la stessa. Due Reel
    # di fila con lo stesso titolo in cima sembrano un errore, e lo sono.
    tratti = tratti_parlati(words, da, a, max_parole=max_parole,
                            gia_usati=gia_usati)

    # Da quale prova nascono le candidate. Serve perche la soglia PAUSA non
    # l'ho scelta su dati veri: nella trascrizione di prova che abbiamo in
    # archivio TUTTI gli stacchi fra parole sono 0.00s e non c'e un segno di
    # punteggiatura in 94 parole, ma quel file viene da un percorso vecchio.
    # Whisper large oggi gira con word_timestamps=True, che i tempi veri li
    # da: questa riga dice quanto valgono i tre segnali sul parlato di
    # Lorenzo, e la soglia si aggiusta su quei numeri invece che a intuito.
    if tratti:
        conto: dict[str, int] = {}
        for t in tratti:
            conto[t["attacco"]] = conto.get(t["attacco"], 0) + 1
        pezzi = " · ".join(f"{p}:{conto.get(p, 0)}" for p in PROVE_APERTURA)
        print(f"      🔎 Attacchi offerti: {len(tratti)} ({pezzi})")
    else:
        # Non e un guasto: in questo tratto non c'e nessuna prova che
        # cominci una frase, e offrire una partenza a caso e' peggio.
        print("      ⚠️ Nessun attacco pulito qui: niente punteggiatura e "
              "niente pause. La clip resta dove l'ha tagliata la selezione")
        return None
    return scegli_parlato(tratti, tema=tema, model=model)


# ---------------------------------------------------------------------------
# DA DOVE PARTE LA CLIP — a giudizio, non a misura
#
# Lorenzo, 17/10: «Ora non utilizzare più le whisper, le venlabs, perché vedo
# che non stai facendo un buon lavoro, parlo direttamente tu, senza utilizzare
# software esterni».
#
# Fino a oggi l'inizio nasceva da tre SEGNALI MISURATI nella trascrizione —
# muri di punteggiatura, virgole, silenzi fra le parole — e il modello sceglieva
# fra quello che i segnali offrivano. Misurato il 17/10 su 34 secondi di voce
# vera: 111 stacchi su 115 sono esattamente zero, zero pause sopra 0.45s, un
# segno di punteggiatura in tutta la clip. Due delle cinque prove non potevano
# scattare mai, e le opzioni che arrivavano al modello erano quasi tutte
# frammenti a meta frase. Si sceglieva bene fra cose sbagliate.
#
# Adesso il taglio e una LETTURA: il testo della finestra, le regole di
# inizio.md con le dieci correzioni di Lorenzo, e la frase da cui partire detta
# per esteso. I tempi servono ancora a una cosa sola — ritrovare quella frase
# nell'audio — e a niente altro. La trascrizione torna a essere una dettatura.
#
# Resta un veto meccanico, corto e certo, sulle parole che in testa non ci
# vanno mai. Non e il controllo principale: la correzione n. 3 («Normalmente
# ha una caratteristica…») comincia con un avverbio innocuo e nessuna lista di
# parole se ne accorge. E il pavimento, non il metro.
# ---------------------------------------------------------------------------

# Congiunzioni, connettivi e dimostrativi senza referente. Ricavati uno per
# uno dalle correzioni: «perché» (n.1 e n.10), «e» (n.9), «tutte cose» (n.9).
# Sono AMMESSE e si trovano negli inizi approvati: «chi» (n.2), «noi» (n.6),
# «per» (n.7), «un» (n.1 corretta), «beh» (n.5, accettata esplicitamente).
MAI_IN_TESTA = {
    "e", "ed", "ma", "pero", "però", "perche", "perché", "perchè",
    "quindi", "allora", "cioe", "cioè", "anzi", "invece", "dunque",
    "comunque", "tuttavia", "eppure",
    "questo", "questa", "questi", "queste", "quello", "quella",
    "quelli", "quelle", "cio", "ciò",
    "ehm", "ehmm", "mmh", "uhm", "mh",
}


# Le cerniere del video lungo. Qui il veto meccanico puo essere preciso,
# al contrario della lista di parole singole: sono formule fisse, e in un
# Reel non vogliono mai dire niente. Il 18/10 una clip e partita da «in
# questo video ti voglio spiegare…»: frase intera, soggetto e verbo, passa
# ogni controllo sulla forma — e annuncia a chi scorre un video che non
# vedra mai.
RIMANDI = (
    "in questo video", "in questa puntata", "nel video di prima",
    "nel video precedente", "come vi dicevo", "come ti dicevo",
    "come dicevo prima", "oggi vi parlo", "oggi ti parlo",
    "prima di cominciare", "prima di iniziare", "nel prossimo video",
    "torniamo a noi", "riprendiamo da dove",
)


def apertura_vietata(frase: str) -> str:
    """Perche questa frase non puo aprire un Reel. Stringa vuota = va bene.

    Corta di proposito. Il controllo vero e la domanda «di chi stiamo
    parlando?», che una lista di parole non sa fare: su sei inizi bocciati
    da Lorenzo questa ne prende tre.
    """
    pz = parole(frase)
    if not pz:
        return "frase vuota"
    primo = pz[0]
    if primo in MAI_IN_TESTA:
        return f"comincia con «{primo}»: rimanda a quello che e stato detto prima"
    if primo == "tutte" and len(pz) > 1 and pz[1] in {"cose", "queste"}:
        return "«tutte cose» senza le cose: chi guarda non sa quali"
    inizio = " ".join(pz[:4])
    for rimando in RIMANDI:
        if inizio.startswith(rimando):
            return (f"«{rimando}» rimanda al video lungo: per chi guarda un "
                    f"Reel quel video non esiste")
    return ""


SCEGLI_INIZIO = """Devo decidere il PRIMO FOTOGRAMMA di un Reel verticale \
ritagliato da un video lungo. Chi lo guarda non ha visto niente del video, non \
sa chi parla, e arriva qui scorrendo.

{regole}

Di cosa parla questa clip: {tema}
{evitare}
Qui sotto c'e il parlato di questo tratto, cosi come si sente. Devi dirmi da \
quale frase far partire il Reel.

PARLATO:
{parlato}

Rispondi con la frase esatta da cui comincia il Reel, copiata parola per \
parola dal parlato qui sopra — le prime 4-10 parole bastano, non riscriverle \
e non correggerle, nemmeno la punteggiatura.

Se in tutto questo tratto non c'e un punto da cui un Reel possa partire e \
reggersi da solo, rispondi «SCARTA:» seguito dal motivo in una riga — per \
esempio «SCARTA: si riferisce a una cosa detta prima e manca il soggetto». \
Meglio un Reel in meno che uno che comincia a meta di un ragionamento, ma il \
motivo mi serve per capire se sto scartando troppo.

Nient'altro: o la frase, o SCARTA col suo motivo."""


def _regole_inizio() -> str:
    """Le regole di Lorenzo, dal file che lui puo correggere senza toccare
    il codice. Se il file sparisce resta la regola in una riga: meglio una
    frase giusta che un prompt vuoto."""
    f = Path(__file__).resolve().parent.parent / "inizio.md"
    try:
        return f.read_text(encoding="utf-8")
    except OSError:
        return ("La prima frase deve bastare a chi non ha visto niente: deve "
                "dire di chi o di cosa si parla, reggersi da sola, e non "
                "cominciare con una congiunzione o un dimostrativo.")


def scegli_inizio(words: list[dict], da: float, a: float, *, tema: str,
                  model: str,
                  gia_usati: frozenset[str] = frozenset()) -> dict | None:
    """Da quale frase parte la clip. Torna {"testo", "start"} oppure None.

    None vuol dire due cose diverse, e il log le distingue: o il modello ha
    detto SCARTA (qui dentro non c'e un inizio), o non sono riuscito a
    ritrovare la frase nell'audio. Nel primo caso la clip non vale, nel
    secondo resta dove l'ha tagliata la selezione.
    """
    dentro = [w for w in words if da - 0.5 <= w["start"] <= a]
    if len(dentro) < 8:
        # I NUMERI NEL MESSAGGIO, non solo la lamentela. Il 17/10 questa
        # riga e uscita su tutte e tre le clip e mi ha detto solo che
        # qualcosa non andava: per capire che la finestra era larga un
        # secondo ho dovuto rifare il conto a mano dal log. Una diagnosi
        # che costa mezz'ora e una diagnosi che la prossima volta non si fa.
        print(f"      ⚠️ Solo {len(dentro)} parole fra {da:.0f}s e {a:.0f}s "
              f"({a - da:.0f}s di finestra): non scelgo un inizio")
        return None
    parlato = ricuci(" ".join(w["word"].strip() for w in dentro))

    # Le finestre di due clip dello stesso video si sovrappongono, e la
    # frase migliore e spesso la stessa: il 6/09 le clip 3 e 4 sono uscite
    # identiche in apertura. Si dice qui, prima, invece di accorgersene
    # dopo — e si ricontrolla sotto, perche dirlo non basta a garantirlo.
    evitare = ""
    if gia_usati:
        elenco = "\n".join(f"- {t}" for t in sorted(gia_usati))
        evitare = ("\nQueste frasi aprono gia un'altra clip di questo stesso "
                   f"video, quindi non sceglierle:\n{elenco}\n")

    for tentativo, budget in enumerate(BUDGET_PARLATO, start=1):
        try:
            r = _cliente().messages.create(
                model=model, max_tokens=budget,
                messages=[{"role": "user", "content": SCEGLI_INIZIO.format(
                    regole=_regole_inizio(), tema=tema, parlato=parlato,
                    evitare=evitare)}],
            )
            conto.segna('inizio clip', r.usage)
            testo = "".join(b.text for b in r.content if b.type == "text").strip()
            if not testo:
                print(f"      ⚠️ Inizio: risposta vuota "
                      f"(stop_reason={r.stop_reason}, budget={budget})")
                if (r.stop_reason == "max_tokens"
                        and tentativo < len(BUDGET_PARLATO)):
                    continue
                return None
            if testo.upper().startswith("SCARTA"):
                # IL MOTIVO SI STAMPA. Il 3/12, dal video «I Started a NEW
                # Company at 21», sei clip candidate e QUATTRO scartate qui,
                # tutte con la stessa riga muta: «Nessun inizio che regga da
                # solo». Quattro clip pagate e buttate senza sapere se il
                # filtro avesse ragione o fosse troppo severo. E' lo stesso
                # difetto del giro sulle riscritture, riparato il 27/11: due
                # filtri identici, uno parla e l'altro no.
                #
                # La decisione non cambia — si guarda sempre se la risposta
                # comincia per SCARTA — cambia solo cosa si legge dopo.
                motivo = testo[len("SCARTA"):].lstrip(" :—-–").strip()
                print("      🗑️ Nessun inizio che regga da solo: clip "
                      "scartata" + (f" — {motivo}" if motivo else ""))
                return {"scarta": True, "motivo": motivo}
            frase = testo.strip().strip('"«»')
            vietata = apertura_vietata(frase)
            if vietata:
                # Non si litiga col modello: si taglia la testa alla frase.
                # Se togliendo la parola proibita resta qualcosa di sensato,
                # e esattamente la correzione n.1 di Lorenzo — «via il perché
                # prima di "un high performer"».
                pulita = " ".join(frase.split()[1:])
                print(f"      ✂️ Inizio da ripulire ({vietata}) → «{pulita[:52]}»")
                frase = pulita
                if apertura_vietata(frase):
                    print("      ⚠️ Anche togliendo la prima parola non regge")
                    return None
            if " ".join(parole(frase)) in gia_usati:
                print(f"      ⚠️ «{frase[:46]}» apre gia un'altra clip: "
                      f"la clip resta dove l'ha tagliata la selezione")
                return None
            quando = trova_nel_parlato(dentro, frase, da - 0.5, a)
            if quando is None:
                # LA FRASE INTERA, non i primi 46 caratteri. Dal 22/11 questo
                # ramo non lascia piu passare la clip — si butta — quindi
                # ogni volta che scatta costa un Reel, e la domanda «perche
                # non si ritrova?» e diventata quella che conta.
                #
                # Col taglio a 46 caratteri non si puo rispondere. Il 21 e
                # il 22/11 le due frasi comparivano nel log cosi:
                #     «nell'ultimo anno, piu o meno, ho smesso, in un»
                #     «ho l'impressione che nel mondo di oggi tu poss»
                # tagliate a meta parola, e mi ero convinto che fosse la
                # frase cercata a essere mozzata. Non lo era: era solo
                # l'ellissi della stampa. Ho perso tempo su un sospetto che
                # il log stesso aveva creato.
                #
                # Un messaggio che tronca la cosa su cui si indaga non e un
                # messaggio: e un indizio falso. Qui non si tronca piu.
                print(f"      ⚠️ «{frase}» non si ritrova nell'audio")
                # E si dice anche DOVE il confronto e arrivato piu avanti:
                # senza, non si puo sapere se il modello ha parafrasato o se
                # il confronto e troppo stretto. Il 13/12 due clip su tre
                # sono cadute qui e il log non permetteva di dirlo.
                print(f"         ↳ {quasi_trovata(words, frase, da, a)}")
                return None
            return {"testo": frase, "start": quando}
        except Exception as e:                  # noqa: BLE001
            print(f"      ⚠️ Scelta dell'inizio, tentativo "
                  f"{tentativo}/{len(BUDGET_PARLATO)} ({e})")
            if tentativo < len(BUDGET_PARLATO):
                time.sleep(tentativo * 4)
    return None


def limite_apertura(start: float, end: float, votato_fine: float, *,
                    min_seconds: float, max_seconds: float) -> float:
    """L'ultimo secondo in cui puo cominciare la riga d'apertura.

    La clip parte dalla riga d'apertura: se quella riga si pesca fuori dal
    momento che Claude ha votato, la clip che esce non e quella che e stata
    valutata. E cosi che l'11/09 la clip 2 — votata [204-265] — e uscita da
    [265-303], zero secondi in comune col momento scelto.

    Tre vincoli, il piu stretto vince:
      · non oltre la fine della finestra vera (`end`);
      · non oltre la fine del momento votato da Claude;
      · non oltre il tetto sulla durata a partire da `start`;
    e in ogni caso abbastanza presto da lasciare `min_seconds` di clip.
    """
    ultimo = min(end, votato_fine, start + max_seconds)
    return max(start + 1.0, ultimo - min_seconds)


def stesso_spezzone(a: tuple[float, float], b: tuple[float, float]) -> bool:
    """Due clip mostrano lo stesso pezzo di video.

    Si guardano i tempi, non i titoli: l'11/09 le clip 3 e 4 sono uscite con
    banner diversi e filmato identico (0.78s di sfasamento, correlazione
    0.99 sull'audio), e il controllo sul testo non poteva accorgersene.
    """
    comune = min(a[1], b[1]) - max(a[0], b[0])
    return comune > 0.5 * min(a[1] - a[0], b[1] - b[0])
