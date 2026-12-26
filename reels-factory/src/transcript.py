"""Parsing dei sottotitoli automatici YouTube (formato json3) in parole temporizzate."""

import re
import json
from pathlib import Path


def parse_json3(path: Path) -> list[dict]:
    """Ritorna [{word, start, end}] in secondi, ordinato nel tempo."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)

    words: list[dict] = []
    for event in data.get("events", []):
        t_start = event.get("tStartMs")
        if t_start is None or "segs" not in event:
            continue
        duration = event.get("dDurationMs", 0)
        for seg in event["segs"]:
            text = (seg.get("utf8") or "").strip()
            if not text or text == "\n":
                continue
            start_ms = t_start + seg.get("tOffsetMs", 0)
            words.append({"word": text, "start": start_ms / 1000.0, "end": None,
                          "_event_end": (t_start + duration) / 1000.0})

    words.sort(key=lambda w: w["start"])
    # La fine di ogni parola è l'inizio della successiva (limitata alla fine
    # dell'evento), così l'evidenziazione karaoke resta fluida.
    for i, w in enumerate(words):
        next_start = words[i + 1]["start"] if i + 1 < len(words) else w["_event_end"]
        w["end"] = min(max(next_start, w["start"] + 0.08), w["start"] + 3.0)
        del w["_event_end"]
    return words


def to_timed_text(words: list[dict], marker_every: float = 10.0) -> str:
    """Trascrizione testuale con marcatori [mm:ss] ogni ~10s, per Claude."""
    if not words:
        return ""
    parts: list[str] = []
    next_marker = 0.0
    for w in words:
        if w["start"] >= next_marker:
            m, s = divmod(int(w["start"]), 60)
            parts.append(f"\n[{m:02d}:{s:02d}]")
            next_marker = w["start"] + marker_every
        parts.append(w["word"])
    return " ".join(parts).strip()


def snap_to_words(words: list[dict], start: float, end: float) -> tuple[float, float]:
    """Aggancia i confini della clip ai confini reali delle parole, con un
    piccolo margine, così non si taglia una parola a metà."""
    in_range = [w for w in words if w["start"] >= start - 1.5 and w["end"] <= end + 1.5]
    if not in_range:
        return start, end
    first = min(in_range, key=lambda w: abs(w["start"] - start))
    last = max((w for w in in_range if w["end"] <= end + 1.5), key=lambda w: w["end"])
    snapped_start = max(0.0, first["start"] - 0.25)
    snapped_end = last["end"] + 0.45
    return snapped_start, snapped_end


def words_in_clip(words: list[dict], start: float, end: float) -> list[dict]:
    """Parole della clip, con tempi RELATIVI all'inizio della clip."""
    # Contenimento STRETTO. I confini arrivano gia con un margine (-0.20s in
    # testa, +0.40s in coda) che serve al video per non tranciare l'audio: se
    # qui si allentasse ancora, dentro quel margine entrerebbero le prime
    # parole della frase successiva e i sottotitoli mostrerebbero un pezzo di
    # frase che non c'entra.
    out = []
    for w in words:
        if w["start"] >= start and w["end"] <= end:
            out.append({
                "word": w["word"],
                "start": max(0.0, w["start"] - start),
                "end": max(0.0, w["end"] - start),
            })
    return out


# --------------------------------------------------------------- frasi ---
# Il taglio alla PAROLA più vicina lasciava clip che iniziavano e finivano a
# metà frase (segnalato da Lorenzo il 25/08). Qui la trascrizione viene divisa
# in frasi vere e i confini della clip ci si agganciano sopra.

_TERMINAL = (".", "!", "?", "…")
_PAUSE_SPLIT = 0.75      # silenzio che vale quanto un punto
_MAX_SENTENCE = 20.0     # oltre, Whisper ha semplicemente omesso la punteggiatura


def _closes_sentence(word: str) -> bool:
    """True se la parola chiude una frase. Esclude sigle e numeri ('n.', '3.')
    dove il punto non e un punto fermo."""
    text = word.strip()
    if not text.endswith(_TERMINAL):
        return False
    stem = text.rstrip("".join(_TERMINAL) + "\"'»)")
    return len(stem) > 1 and not stem.isdigit()


def _split_long(group: list[dict]) -> list[list[dict]]:
    """Spezza un blocco troppo lungo nella sua pausa interna piu ampia."""
    span = group[-1]["end"] - group[0]["start"]
    if span <= _MAX_SENTENCE or len(group) < 6:
        return [group]
    best_i, best_gap = None, 0.0
    for i in range(2, len(group) - 2):
        gap = group[i]["start"] - group[i - 1]["end"]
        if gap > best_gap:
            best_i, best_gap = i, gap
    if best_i is None:
        return [group]
    return _split_long(group[:best_i]) + _split_long(group[best_i:])


def sentences(words: list[dict]) -> list[dict]:
    """Raggruppa le parole in frasi: [{start, end, text}].

    Si chiude su punteggiatura forte oppure su una pausa lunga — nel parlato
    Whisper la punteggiatura salta spesso, il silenzio no.
    """
    groups: list[list[dict]] = []
    current: list[dict] = []
    for i, w in enumerate(words):
        current.append(w)
        gap_next = (words[i + 1]["start"] - w["end"]) if i + 1 < len(words) else 99.0
        if _closes_sentence(w["word"]) or gap_next >= _PAUSE_SPLIT:
            groups.append(current)
            current = []
    if current:
        groups.append(current)

    out = []
    for g in groups:
        for piece in _split_long(g):
            out.append({
                "start": piece[0]["start"],
                "end": piece[-1]["end"],
                "text": " ".join(p["word"] for p in piece).strip(),
            })
    return out


def _sentence_at(sents: list[dict], t: float) -> int:
    """Indice della frase che contiene t, o della prima che inizia dopo."""
    for i, s in enumerate(sents):
        if s["end"] >= t:
            return i
    return len(sents) - 1



def _pads(sents: list[dict], i0: int, i1: int,
          head: float = 0.20, tail: float = 0.40) -> tuple[float, float]:
    """Margini da lasciare attorno alla clip, senza invadere le frasi vicine.

    Un margine fisso va bene quando tra una frase e l'altra c'e mezzo secondo
    di respiro, ma nel parlato serrato le frasi si toccano: li un margine di
    0.40s si porta dentro le prime parole della frase successiva. Si prende
    quindi meta della pausa reale, mai piu del massimo voluto.
    """
    gap_before = sents[i0]["start"] - sents[i0 - 1]["end"] if i0 > 0 else 1.0
    gap_after = (sents[i1 + 1]["start"] - sents[i1]["end"]
                 if i1 + 1 < len(sents) else 1.0)
    return (min(head, max(0.0, gap_before * 0.5)),
            min(tail, max(0.05, gap_after * 0.5)))


def snap_to_sentences(words: list[dict], start: float, end: float, *,
                      min_seconds: float, max_seconds: float) -> tuple[float, float]:
    """Porta i confini della clip su frasi intere, rispettando la durata.

    Claude stima i secondi leggendo i marcatori [mm:ss]: sono approssimativi e
    cadono in mezzo alle frasi. Qui si corregge sul timing reale delle parole.
    """
    sents = sentences(words)
    if not sents:
        return snap_to_words(words, start, end)

    i0 = _sentence_at(sents, start)
    s0 = sents[i0]
    # Se il taglio richiesto cade oltre il primo terzo della frase, quella frase
    # e gia iniziata da un pezzo: meglio partire dalla successiva che riproporne
    # una monca
    span = max(0.001, s0["end"] - s0["start"])
    if (start - s0["start"]) / span > 0.35 and i0 + 1 < len(sents):
        i0 += 1

    i1 = i0
    for i in range(i0, len(sents)):
        if sents[i]["end"] <= end + 2.0:
            i1 = i
        else:
            break

    def dur(a: int, b: int) -> float:
        return sents[b]["end"] - sents[a]["start"]

    # Troppo lunga: si tolgono frasi dal fondo. Troppo corta: se ne aggiungono,
    # ma solo finche si resta sotto il massimo
    while i1 > i0 and dur(i0, i1) > max_seconds:
        i1 -= 1
    while i1 + 1 < len(sents) and dur(i0, i1) < min_seconds:
        if dur(i0, i1 + 1) > max_seconds:
            break
        i1 += 1

    head, tail = _pads(sents, i0, i1)
    return max(0.0, sents[i0]["start"] - head), sents[i1]["end"] + tail


def sentence_around(words: list[dict], t: float, *,
                    min_seconds: float = 1.5,
                    max_seconds: float = 6.0) -> tuple[float, float] | None:
    """La frase intera che contiene l'istante t — serve per il cold open.

    Se e troppo corta si allunga con la frase successiva; se e troppo lunga
    non va bene come apertura e si rinuncia.
    """
    sents = sentences(words)
    if not sents:
        return None
    # Claude stima il secondo leggendo i marcatori [mm:ss]: puo sbagliare di
    # un paio di secondi e finire nel silenzio tra due frasi. Si prende quella
    # piu vicina, non la prima che comincia dopo.
    def distance(s: dict) -> float:
        if s["start"] <= t <= s["end"]:
            return 0.0
        return min(abs(t - s["start"]), abs(t - s["end"]))
    i = min(range(len(sents)), key=lambda k: distance(sents[k]))
    a, b = i, i
    while b + 1 < len(sents) and (sents[b]["end"] - sents[a]["start"]) < min_seconds:
        b += 1
    span = sents[b]["end"] - sents[a]["start"]
    if span < min_seconds or span > max_seconds:
        return None
    head, tail = _pads(sents, a, b, head=0.15, tail=0.25)
    return max(0.0, sents[a]["start"] - head), sents[b]["end"] + tail


def words_for_clip(words: list[dict], start: float, end: float,
                   punch: tuple[float, float] | None = None) -> list[dict]:
    """Parole del montato finale, con tempi relativi al primo fotogramma.

    Con il cold open il montato e [frase forte] + [clip]: le parole della
    frase forte vengono prima, quelle della clip slittano in avanti della sua
    durata. Senza cold open si comporta come words_in_clip.
    """
    if punch is None:
        return words_in_clip(words, start, end)
    p_start, p_end = punch
    offset = p_end - p_start
    out = words_in_clip(words, p_start, p_end)
    for w in words_in_clip(words, start, end):
        out.append({"word": w["word"],
                    "start": w["start"] + offset,
                    "end": w["end"] + offset})
    return out


def ultima_parola_entro(words: list[dict], start: float, tetto: float) -> float:
    """La fine dell'ultima parola che sta tutta dentro il tetto.

    Il taglio a secco su `start + max_seconds` cadeva dove capitava, anche in
    mezzo a una parola. Qui si arretra al confine di parola piu vicino: e il
    minimo, non chiude un ragionamento — di quello si occupa chiusura.py.
    """
    dentro = [w["end"] for w in words if w["start"] >= start - 0.5 and w["end"] <= tetto]
    return max(dentro) + 0.25 if dentro else tetto


def inizio_pulito(words: list[dict], t: float, margine: float = 0.15) -> float:
    """Un filo prima della parola da cui parte la clip, mai dentro quella prima.

    Il margine serve a non tranciare la prima sillaba. Ma preso alla cieca si
    porta dentro anche la coda della parola precedente, e chi guarda sente
    mezza parola che non c'entra: nel Reel dell'11/09 la prima cosa che si
    sente e una "a" sospesa.
    """
    prima = [w["end"] for w in words if w["end"] <= t + 0.01]
    return max(0.0, max(prima) if prima else 0.0, t - margine)


# Quanto parlato tenere prima e dopo la finestra chiesta. Serve contesto per
# capire di cosa si parla, non tutto il video.
CONTORNO = 20.0


def finestra(timed: str, da: float, a: float, contorno: float = CONTORNO) -> str:
    """Il pezzo di trascrizione fra `da` e `a`, con un po' di contorno.

    Nasce da un conto: la trascrizione intera viaggiava DUE volte verso il
    modello a ogni lavorazione — una per scegliere le clip e una per
    riscrivere i banner bocciati. Ma per riscrivere il banner di una clip
    servono le parole di QUELLA clip, non i quaranta minuti attorno. Sul
    video dell'11/10 erano ~6.300 token rispediti per niente; su un video da
    40 minuti sono ~19.000.

    Si taglia sui marcatori [mm:ss] che to_timed_text() mette ogni 10s: sono
    gia li e non serve ripassare dalle parole.
    """
    if not timed:
        return ""
    pezzi = re.split(r"\n(\[\d{2}:\d{2}\])", "\n" + timed)
    # pezzi = ['', '[00:00]', ' testo', '[00:10]', ' testo', ...]
    fuori: list[str] = []
    for i in range(1, len(pezzi) - 1, 2):
        marcatore, testo = pezzi[i], pezzi[i + 1]
        m, s = int(marcatore[1:3]), int(marcatore[4:6])
        quando = m * 60 + s
        if da - contorno <= quando <= a + contorno:
            fuori.append(marcatore + testo)
    return "\n".join(fuori).strip()


def cold_open_valido(words: list[dict], punch: tuple[float, float],
                     start: float, end: float,
                     tetto: float) -> tuple[bool, str]:
    """Il cold open passa i controlli che gli altri pezzi passano gia?

    Il cold open e la frase piu tagliente della clip, staccata e rimontata
    in testa. E' una bella idea e non si tocca. Il problema e che viene
    assemblato DOPO i controlli, quindi li scavalca tutti e tre le volte
    che ha fatto danni:

      11/11  una clip e uscita a 51 secondi. Taglio 47,8s dentro il tetto
             di 50, piu 3,2s di cold open appiccicati sopra. Il tetto si
             verificava su end-start, e quei secondi non li contava
             nessuno.
      20/11  la prima cosa che si sentiva era «E' chiaro che e una
             battaglia che fai molta fatica a vincere, perche il tuo
             cervello vede.» — quale battaglia, e vede cosa. La riga
             d'apertura scelta e verificata era un'altra: il cold open le
             stava davanti.
      28/11  «Finisco per odiarmi per aver sprecato tempo che non tornera
             mai. E» — un troncone che si ferma su «E», e la stessa frase
             si risente dentro la clip trenta secondi dopo.
      29/11  due cold open su due aprono con «cioe»: «Cioe, un regalo
             materiale non e niente.» e «cioe un asset che si apprezza nel
             tempo...». Il secondo e il 20/11 ripetuto: quale asset?

    Il commento sopra al cold open in main.py diceva gia «deve stare
    almeno 6s dopo l'inizio, altrimenti si sentirebbe due volte di fila»:
    chi l'ha scritto il problema l'aveva visto. Ma la distanza non basta,
    perche la frase puo ricomparire piu avanti nel parlato, ed e
    esattamente quello che e successo il 28/11.

    Qui non si inventa una regola nuova: si applicano al cold open quelle
    che valgono gia per il resto. Chi non passa non viene usato — la clip
    esce senza cold open, intera e pulita. Non si butta niente: il difetto
    sta nella decorazione, non nel contenuto.

    Ritorna (va bene, motivo). Il motivo serve al log: un controllo che
    scarta senza dire perche e quello che ci ha fatto perdere tre giorni
    su aggancio.py.
    """
    dentro = [w for w in words if punch[0] <= w["start"] <= punch[1]]
    if not dentro:
        return False, "non ci sono parole nel tratto scelto"
    testo = " ".join(w["word"] for w in dentro)

    # 1. I SECONDI SI CONTANO. Il cold open si aggiunge alla clip, quindi
    #    la durata vera e la somma. Il tetto e uno.
    totale = (end - start) + (punch[1] - punch[0])
    if totale > tetto:
        return False, (f"il Reel verrebbe {totale:.0f}s, oltre il tetto di "
                       f"{tetto:.0f} ({end - start:.0f} di clip + "
                       f"{punch[1] - punch[0]:.0f} di cold open)")

    # 2. NON SI CHIUDE A META'. Il caso del 28/11: un punto fermo e poi una
    #    parola orfana appesa dopo («...non tornera mai. E»). Chi guarda
    #    sente una frase intera e poi un moncone.
    if len(dentro) >= 2:
        coda = [w["word"] for w in dentro[-2:]]
        if _closes_sentence(coda[0]) and not _closes_sentence(coda[1]):
            return False, (f"finisce con una parola orfana dopo il punto "
                           f"(«{coda[0]} {coda[1]}»)")

    # 3. NON SI DICE DUE VOLTE. Se quelle parole tornano piu avanti nella
    #    clip, chi guarda le sente due volte e sembra un errore di
    #    montaggio. Il confronto e sulle parole nude, senza punteggiatura,
    #    perche Whisper la mette e la toglie a caso.
    def nude(elenco):
        return [re.sub(r"[^\wàèéìòóùç']", "", w.lower()) for w in elenco]

    chiave = [p for p in nude(w["word"] for w in dentro) if p]
    if len(chiave) >= 4:
        corpo = [p for p in nude(w["word"] for w in words
                                 if start <= w["start"] <= end
                                 and not punch[0] <= w["start"] <= punch[1])
                 if p]
        n = len(chiave)
        for i in range(len(corpo) - n + 1):
            if corpo[i:i + n] == chiave:
                return False, ("quelle parole si risentono dentro la clip: "
                               "uscirebbe due volte")

    # 4. SI APRE SULLE PROPRIE GAMBE. Il 29/11 i due cold open usciti dal
    #    video «I asked a FRIEND how to be more ATTRACTIVE» aprivano
    #    entrambi con «cioe»:
    #
    #      «Cioe, un regalo materiale non e niente.»
    #      «cioe un asset che si apprezza nel tempo, nel senso che i soldi
    #       continuano a crescere, la tua bellezza invece decresce.»
    #
    #    Il secondo e il difetto del 20/11 tale e quale: quale asset? Chi
    #    apre il Reel non ha sentito la frase di prima, e «cioe» gli dice
    #    che ce n'era una. Per il corpo della clip questo controllo esiste
    #    da settembre — la riga d'apertura la si sceglie dentro il parlato e
    #    la si verifica — e il cold open, montato dopo, lo scavalcava come
    #    ha scavalcato gli altri tre.
    #
    #    Lista corta e solo di parole che rimandano indietro per forza. Non
    #    ci sono dentro ne «nel» («Nel 2008 ho perso tutto» apre benissimo)
    #    ne «tipo» o «ecco», che reggono da soli.
    CONTINUA = {
        "cioe", "cioè", "quindi", "perche", "perché", "allora", "infatti",
        "insomma", "appunto", "comunque", "dunque", "pero", "però",
        "invece", "anzi", "oppure", "poi", "inoltre", "ma", "e",
    }
    prima = nude([dentro[0]["word"]])[0]
    if prima in CONTINUA:
        return False, (f"apre con «{dentro[0]['word']}», che rimanda a una "
                       f"frase che chi guarda non ha sentito")

    # E NEMMENO CON UN DITO PUNTATO SU QUALCOSA CHE NON SI E' VISTO. Il
    # 12/12 il cold open era «Quella lì, sono cazzate che ti vendono perche
    # cosi rimani povero»: quella quale? E' il difetto del 20/11 («quale
    # battaglia?») e del 5/12 («quale asset?») per la terza volta, solo che
    # la lista qui sopra guarda le congiunzioni e «quella» non e una
    # congiunzione.
    #
    # Si bocciano solo i dimostrativi che guardano INDIETRO per forza —
    # quel, quello, quella, quelli, quelle — e non «questo», che puo
    # introdurre quello che viene dopo («Questo e il punto:»).
    #
    # Con un'eccezione che viene dallo stesso video: «Quello che accade,
    # pero, e che...» apre benissimo, perche li «quello che» e un pronome
    # relativo e non punta a niente di prima. Quindi la seconda parola
    # decide: se e «che», passa.
    INDIETRO = {"quel", "quello", "quella", "quelli", "quelle", "quegli"}
    if prima in INDIETRO:
        seconda = nude([dentro[1]["word"]])[0] if len(dentro) > 1 else ""
        if seconda != "che":
            return False, (f"apre con «{dentro[0]['word']} "
                           f"{dentro[1]['word'] if len(dentro) > 1 else ''}», "
                           f"che punta a qualcosa che chi guarda non ha visto")

    # 6. E NON SI APRE CON LA PROPRIA FINE. Se il tratto scelto e l'ULTIMA
    #    frase della clip, il Reel apre e chiude sulle stesse parole, con
    #    tutto il resto in mezzo: non e un gancio, e un anello.
    #
    #    Due volte su due, i cold open presi dalla fine erano da buttare:
    #
    #      5/12   «cioe un asset che si apprezza nel tempo, nel senso che i
    #              soldi continuano a crescere, la tua bellezza invece
    #              decresce» — e la chiusura della clip, spostata davanti.
    #      13/12  «Sono quel tipo di azioni queste qua che ti rendono una
    #              persona su cui gli altri possono contare» — idem, e la
    #              clip chiude su «una persona su cui gli altri possono
    #              contare».
    #
    #    Il perche e sempre lo stesso: una conclusione rimanda per
    #    costruzione a cio che l'ha preceduta («queste qua» quali?). Ma qui
    #    non si giudica il senso, si guarda un fatto: le prime parole e le
    #    ultime sarebbero le stesse.
    #
    #    Il cold open preso in mezzo alla clip resta: quello del 29/11 («un
    #    regalo materiale non e niente», detto al secondo 1866 di una clip
    #    1860-1900) funziona, e non lo tocca nessuno.
    CODA = 2.0
    if punch[1] >= end - CODA:
        return False, (f"e la chiusura della clip (finisce a {punch[1]:.0f}s, "
                       f"la clip a {end:.0f}s): il Reel aprirebbe e "
                       f"chiuderebbe sulle stesse parole")

    # 7. UNA RIGA SOLA, NON UN PARAGRAFO.
    #
    #    Prima il fatto che mi era sfuggito: IL COLD OPEN SI RISENTE SEMPRE.
    #    E' un tratto preso dalla clip, e la clip poi va per intero: chi
    #    guarda sente quelle parole all'inizio e poi di nuovo al loro posto.
    #    La regola 3 qui sopra non puo accorgersene — cerca una SECONDA
    #    occorrenza nel parlato ed esclude proprio il tratto scelto — perche
    #    il doppione non sta nella trascrizione, lo crea il montaggio. E' il
    #    formato: si promette la battuta e poi la si lascia arrivare.
    #
    #    Quindi la domanda non e «si ripete?» (si ripete sempre) ma «quanto
    #    e lungo il pezzo che si ripete». Il 25/12 il cold open era:
    #
    #      «Ecco perché dormi male. Perché questo interferisce con quel sonno
    #       profondo che è quello rigenerante, che ti dovrebbe dare più
    #       energia.» — 6,1 secondi, DUE frasi intere
    #
    #    e in un Reel da 32 secondi quelle due frasi tornano al seconde sei.
    #    Una riga sola risentita e un gancio; due frasi intere risentite
    #    sembrano un errore di montaggio.
    #
    #    NON METTO UN TETTO AI SECONDI, e dico perche: i cold open misurati
    #    finora sono quattro — 1,9s, 3,4s, 4,7s, 6,1s — e quattro punti non
    #    sono una distribuzione. Un numero scelto su quattro punti e la
    #    soglia tarata a occhio che ho gia sbagliato due volte. Il conto
    #    delle frasi invece non e una soglia tarata: un gancio e UNA riga,
    #    ed e come Lorenzo l'ha descritto il 4/09 — «bastava iniziare
    #    dicendo "pensare e roba da stupidi" e poi partire».
    #
    #    Chi cade non perde la clip, perde il gancio: la clip si monta lo
    #    stesso, senza cold open (misurato nella stessa corsa 454, dove un
    #    altro cold open e stato scartato e la clip e uscita in coda). Per
    #    questo la regola puo permettersi di sbagliare quando Whisper mette
    #    un punto dove non va: costa un gancio, non una lavorazione.
    if len(dentro) >= 2:
        spezzate = [i for i, w in enumerate(dentro[:-1])
                    if _closes_sentence(w["word"])]
        if spezzate:
            i = spezzate[0]
            return False, (f"sono due frasi («{dentro[i]['word']} "
                           f"{dentro[i + 1]['word']}»): il gancio e una riga "
                           f"sola, e queste si risentirebbero tutte dentro "
                           f"la clip")

    return True, testo
