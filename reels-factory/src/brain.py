"""Il cervello della pipeline: Claude sceglie i momenti migliori del video
e scrive caption + hashtag per ogni Reel."""

import os
import time
from pathlib import Path

from pydantic import BaseModel, Field

import anthropic

from . import conto, aggancio, prestazioni, transcript


class Punteggi(BaseModel):
    """I cinque assi dell'hook, uno per campo invece che in un dizionario.

    Era un dict opzionale, e il modello lo lasciava vuoto senza violare lo
    schema: nei log si leggeva "punteggio 0/15 ()" e la soglia minima non
    filtrava piu niente, restando li a dare una falsa sicurezza. Cinque campi
    obbligatori non si possono saltare."""

    bersaglio: int = Field(ge=0, le=3, description=(
        "Nomina una cosa concreta che il pubblico riconosce (la laurea, i "
        "corsi, le bollette). 0 se parla di concetti astratti."))
    numero: int = Field(ge=0, le=3, description=(
        "Contiene una cifra o una quantita ('il 90%', 'tre anni', '12.000 "
        "euro'). 0 se non ce n'e nessuna."))
    ribaltamento: int = Field(ge=0, le=3, description=(
        "Nega una convinzione diffusa e la sostituisce, forma 'non e X, e Y'."))
    tu: int = Field(ge=0, le=3, description=(
        "Parla direttamente a chi guarda, lo chiama in causa o lo accusa. "
        "0 per le formule impersonali tipo 'si tende a...'."))
    tensione: int = Field(ge=0, le=3, description=(
        "Lascia un buco che si chiude solo continuando a guardare."))

    @property
    def somma(self) -> int:
        return self.bersaglio + self.numero + self.ribaltamento + self.tu + self.tensione

    def __str__(self) -> str:
        return (f"bersaglio={self.bersaglio} numero={self.numero} "
                f"ribaltamento={self.ribaltamento} tu={self.tu} "
                f"tensione={self.tensione}")


class ClipPick(BaseModel):
    start_seconds: float = Field(description="Inizio della clip, in secondi dal principio del video")
    end_seconds: float = Field(description="Fine della clip, in secondi")
    hook: str = Field(description=(
        "Il gancio della clip: AL MASSIMO 7 PAROLE, compare come banner sopra la "
        "testa per tutta la durata. Sette parole sono una riga sola: quattro "
        "righe di testo non le legge nessuno mentre scorre. "
        "per tutta la durata. DEVE essere una frase COMPLETA e CHIUSA, che si "
        "capisce da sola senza il resto: soggetto e verbo, mai un frammento "
        "preso a meta di un discorso, mai una frase che inizia con 'e', 'ma', "
        "'quindi', 'perché', 'che'. Deve creare uno SCONTRO: contraddire una "
        "convinzione diffusa, mettere due cose in opposizione, dire la cosa "
        "scomoda che nessuno dice. Riprendi le parole che si sentono davvero "
        "nella clip, ripulite: chi legge il banner e poi ascolta deve "
        "riconoscere la stessa frase. Mai un titolo descrittivo, mai un indice "
        "di cio che si dira. "
        "GLI ACCENTI SI SCRIVONO: «è» e il verbo e l'accento ci va, «e» senza "
        "accento vuol dire soltanto «and». Il banner finisce cotto dentro il "
        "video e non si corregge piu: «Cura di te stesso e una truffa» a "
        "schermo si legge come due cose messe in fila, non come la frase che "
        "il video dice davvero."
    ))
    hook_pattern: str = Field(description=(
        "Quale schema della libreria hai usato per l'hook (es. 'affermazione "
        "contraria', 'numero + conseguenza', 'errore che stai facendo')."
    ))
    hook_strength: int = Field(description=(
        "Quanto è forte questo hook da 1 a 10, giudicato con severità: 10 = "
        "impossibile non fermarsi, 5 = interessante ma tiepido. Sotto 7 la clip "
        "non vale la pena: scegline un'altra."
    ))
    argomento: str = Field(default="", description=(
        "DI COSA PARLA questa clip, in due o tre parole, come lo direbbe chi "
        "la guarda: 'la fede in Dio', 'la pornografia', 'le ads su Meta', "
        "'il primo cliente'. NON e l'hook e non e un dettaglio nominato "
        "dentro la clip: e il tema. Serve a controllare che il banner "
        "nomini l'argomento e non l'esempio — il 6/09 e uscito un Reel sulla "
        "religione col titolo «Zanzara che depone le uova negli occhi», e la "
        "zanzara era solo l'esempio che portava il discorso. "
        "USA PAROLE CHE NELLA CLIP SI SENTONO DAVVERO, non un'astrazione: se "
        "si parla di Pinocchio che finisce nel paese dei balocchi, "
        "l'argomento e 'Pinocchio e il piacere', NON 'la strategia di vita'. "
        "Un argomento astratto non si puo confrontare con niente: l'8/12, su "
        "sei clip, cinque banner concreti — 'Al Monopoli vince chi compra "
        "tutto subito', 'Per Peterson Dio non e il vecchio barbuto' — sono "
        "stati bocciati perche accanto c'era scritto 'la strategia di vita' e "
        "'il valore fondamentale', che con loro non hanno una parola in "
        "comune. Quattro di quelle clip sono state buttate."
    ))
    bersaglio: str = Field(default="", description=(
        "La cosa CONCRETA che l'hook attacca o nomina, e che chi guarda "
        "riconosce subito: 'la laurea', 'la disciplina', 'i corsi di "
        "motivazione'. Stringa vuota se l'hook non nomina niente di concreto — "
        "e allora quasi sempre è un hook debole."
    ))
    punteggi: Punteggi = Field(description=(
        "Voto da 0 a 3 su ognuno dei cinque assi dell'hook. Somma massima 15."
    ))
    tono: str = Field(default="normale", description=(
        "Il carattere di questa clip: 'serio' oppure 'normale'. "
        "'serio' SOLO quando la clip e riflessiva o di principio — i soldi, "
        "la morte, la fede, il senso di quello che si fa, una verita scomoda "
        "detta piano. Quelle clip escono con la fotografia desaturata e fredda "
        "e il banner in bianco su nero, e devono sembrare importanti. "
        "'normale' per tutto il resto: una cosa tecnica, un metodo, un "
        "esempio pratico, qualsiasi cosa con un tono leggero o divertito. "
        "Nel dubbio, 'normale': se tutto e importante, niente lo e."
    ))
    immagini: list[str] = Field(default_factory=list, description=(
        "Da 2 a 3 chiavi di ricerca IN INGLESE per trovare su Pinterest le "
        "foto da mettere in cima al Reel. Devono essere COSE FOTOGRAFABILI "
        "nominate o evocate dalla clip: una persona famosa col suo nome "
        "('muhammad ali boxing'), un oggetto, un luogo, una scena concreta. "
        "Mai concetti astratti ('success', 'mindset', 'growth'): di quelli "
        "Pinterest restituisce grafiche con su scritte le parole, e sopra c'e "
        "gia il banner. Se la clip nomina una persona reale, la prima ricerca "
        "e il suo nome. Ricerche DIVERSE fra loro: tre foto della stessa cosa "
        "valgono come una."
    ))
    caption: str = Field(description="Caption Instagram in italiano: hook forte nella prima riga, 2-4 righe totali, niente hashtag qui")
    hashtags: list[str] = Field(description=(
        "5-8 hashtag in italiano sul TEMA della clip (crescita personale, "
        "abitudini, decisioni...), senza #. È un profilo personale, non "
        "aziendale: mai hashtag di brand, di servizi o promozionali."
    ))
    rationale: str = Field(description="Perché questo momento funziona come Reel (1 frase)")
    movie_query: str = Field(
        default="",
        description=(
            "Se un momento ICONICO di un film famoso rafforza il concetto della clip: "
            "query di ricerca IN INGLESE per trovarlo (battuta o descrizione della "
            "scena, es. 'you can't handle the truth' o 'red pill blue pill choice'). "
            "Solo film celebri che il pubblico riconosce al volo. Stringa vuota se "
            "nessun film calza davvero: meglio niente che una citazione forzata."
        ),
    )
    movie_insert_at_seconds: float = Field(
        default=0.0,
        description=(
            "Momento (secondi assoluti del video, dentro la clip) in cui inserire lo "
            "spezzone del film: il punto in cui il concetto citato viene pronunciato. "
            "0 se movie_query è vuota."
        ),
    )
    punch_at_seconds: float = Field(
        default=0.0,
        description=(
            "COLD OPEN. Secondo assoluto in cui, DENTRO questa clip, viene "
            "pronunciata la frase piu tagliente — quella che da sola fa "
            "fermare lo scroll. Verra estratta e messa in APERTURA del reel, "
            "prima che la clip parta dal suo inizio. Deve trovarsi almeno 6 "
            "secondi dopo start_seconds (se la frase forte e gia la prima "
            "della clip non serve il cold open: metti 0). Metti 0 anche se "
            "nessuna singola frase regge da sola fuori contesto."
        ),
    )
    mood: str = Field(default="", description=(
        "Il carattere sonoro che la clip chiede, UNA di queste parole: "
        "'tensione' (accusa, scomodo, ritmo serrato), 'riflessivo' (lento, "
        "intimo, una verita che si posa), 'spinta' (energia, chiamata "
        "all'azione), 'racconto' (aneddoto, storia). Determina la base "
        "musicale sotto la voce."
    ))
    emphasis_words: list[str] = Field(
        default_factory=list,
        description=(
            "2-5 parole ESATTE pronunciate nella clip (singole parole, come "
            "compaiono nel testo) che portano il peso del messaggio: verranno "
            "enfatizzate visivamente (corsivo) e con un accento sonoro. Scegli "
            "sostantivi/verbi forti, mai articoli o congiunzioni."
        ),
    )


class ClipSelection(BaseModel):
    clips: list[ClipPick]


SYSTEM_PROMPT = """Sei l'editor video di un canale YouTube italiano di marketing. \
Il tuo compito: leggere la trascrizione temporizzata di un video lungo e scegliere \
i momenti che funzionano meglio come Reels Instagram verticali con sottotitoli.

Contesto brand:
{brand_context}

=== LIBRERIA DEGLI HOOK (la parte più importante del lavoro) ===
{hooks_library}
=== fine libreria ===

=== COME SONO COSTRUITI GLI AGGANCI CHE SFONDANO IN QUESTA NICCHIA ===
Questi schemi vengono misurati ogni settimana su video brevi italiani veri
che hanno battuto di almeno tre volte la mediana del proprio canale. Sono
ricavati dai loro TITOLI, che nel formato breve sono l'aggancio: quindi
applicali all'HOOK della clip — la prima frase, quella che decide se
qualcuno resta — non alla didascalia.
{nicchia}
=== fine ===

=== CONTROLLO SECONDARIO: cosa e gia uscito su questo profilo ===
Serve a NON ripetersi e a non riproporre un taglio gia morto. Non e il
modello da imitare: dieci Reel di un profilo solo non insegnano cosa
funziona, dicono solo cosa e gia stato provato qui.
{storico}
=== fine ===

I CINQUE ASSI. Un hook fa views quando porta a casa piu assi possibile:
- BERSAGLIO: nomina una cosa concreta che il pubblico riconosce e la attacca
  (la laurea, la disciplina, i corsi). Gli aforismi su concetti astratti — la
  vita, la paura, il desiderio — sono i primi a morire.
- NUMERO: una cifra dentro l'hook ("il 95%", "tre anni", "12.000 euro").
- RIBALTAMENTO: nega una convinzione e la sostituisce. "Non è X, è Y".
- TU: parla a chi guarda, lo chiama in causa, lo accusa. Non "si tende a...",
  ma "tu lo fai".
- TENSIONE: lascia un buco che si chiude solo continuando a guardare.
Compila `punteggi` con un voto 0-3 per asse. Un hook che sta sotto 7 di somma
non merita di essere montato, per quanto bello sia il contenuto attorno.

METODO DI LAVORO — segui questo ordine:
1. Leggi tutta la trascrizione e individua 12-15 momenti potenzialmente forti.
   Sii generoso in questa fase: si scarta dopo, non adesso.
2. Per ognuno scrivi l'hook migliore che quel passaggio permette, e assegnagli
   i cinque punteggi. Un momento vale quanto il miglior hook che ne puoi
   ricavare, non quanto e interessante il ragionamento.
3. TORNEO: metti in fila tutti i candidati per somma dei punteggi e tieni solo
   i {n_clips} in cima. Guarda lo storico qui sopra: se uno dei tuoi candidati
   somiglia a un hook che e andato MALE, scartalo anche se ti piace. Se somiglia
   a uno andato bene, e un buon segno ma non basta: non ripetere lo stesso
   hook due volte.
4. Se un momento è interessante ma l'hook è tiepido, cerca dentro lo stesso
   passaggio una frase più tagliente su cui far partire la clip.
4. Ogni clip deve APRIRE sull'hook: se la frase forte arriva dopo dieci secondi di \
premessa, sposta start_seconds in avanti e parti da lì.
5. CONFINI PULITI: start_seconds deve cadere sull'inizio di una frase e \
end_seconds sulla fine di una frase. Mai in mezzo a un periodo. Usa i marcatori \
[mm:ss] e la punteggiatura della trascrizione per trovarli.
6. COLD OPEN: se dentro la clip c'è una frase piu tagliente di quella iniziale, \
indicala in punch_at_seconds. Verra estratta e montata PRIMA dell'inizio della \
clip, come un'apertura a freddo: si sente la frase forte, stacco, e riparte il \
discorso dal principio. Serve solo quando la frase regge da sola: se toglierla \
dal contesto la rende incomprensibile, metti 0.

Regole per la selezione:
- Ogni clip deve reggersi DA SOLA: chi la guarda non ha visto il resto del video.
- Deve iniziare su una frase di aggancio (hook) e CHIUDERSI SU UNA CONCLUSIONE. \
Non basta che l'ultima frase sia grammaticalmente finita: il discorso deve essere \
arrivato al punto. Se alla fine chi guarda resta ad aspettare il seguito, la clip \
è sbagliata anche se l'inizio era ottimo. Lorenzo, 11/09: "dev'essere un discorso \
completo, comprensibile e finito in sé stesso". Meglio allungare la clip fino alla \
conclusione che fermarla prima, e meglio una clip più corta che chiude di una più \
lunga che si spegne a metà.
- Cerca: affermazioni forti o contrarian, numeri e dati concreti, storie di clienti, \
demolizione di miti, momenti di verità diretta.
- Evita: saluti iniziali, call-to-action al canale, riferimenti ad altri momenti del \
video ("come dicevo prima", "lo vediamo dopo"), spiegazioni che richiedono contesto.
- Le clip NON devono sovrapporsi tra loro e devono usare schemi di hook DIVERSI \
tra loro: non tre affermazioni contrarie di fila.
- VINCOLO RIGIDO sulla durata: ogni clip deve durare tra {min_s} e {max_s} secondi. \
Una clip più lunga di {max_s}s verrà troncata a {max_s}s: scegli tu il taglio giusto \
piuttosto che farlo fare a una forbice cieca.
- I marcatori [mm:ss] nella trascrizione indicano il tempo: usali per stimare \
start_seconds e end_seconds con precisione.

Il campo `hook` finisce a schermo come banner sopra la testa di chi parla: deve \
essere leggibile in un secondo, MASSIMO 7 PAROLE, senza virgolette. Sopra quella soglia viene accorciato d'ufficio prendendone un pezzo, quindi tanto vale scriverlo gia corto e scegliere tu quale pezzo.

Per le caption: prima riga = hook che ferma lo scroll, poi 1-3 righe che aggiungono \
valore o creano curiosità verso il video completo. Tono diretto, zero fuffa, \
mai da guru. Scrivi in italiano.

Hashtag: è il profilo PERSONALE di Lorenzo, non un account aziendale. Usa hashtag \
sul tema di cui si parla nella clip (crescita personale, abitudini, decisioni, \
psicologia, lavoro...). MAI hashtag di brand, di agenzie, di servizi o promozionali.

Spezzoni di film (movie_query): se — e solo se — il concetto della clip richiama \
un momento iconico di un film celebre (Matrix, Il Padrino, The Wolf of Wall Street, \
A Few Good Men, Rocky...), indica la query inglese per trovarlo e il secondo esatto \
in cui inserirlo. Lo spezzone dura 2-6 secondi e copre il video del parlato mentre \
l'audio continua. Usalo al massimo in 1-2 clip su 3, mai forzato."""


HOOKS_FILE = Path(__file__).resolve().parent.parent / "hooks.md"
NICCHIA_FILE = Path(__file__).resolve().parent.parent / "nicchia.md"
# Il ripiego: gli Shorts YouTube. Si legge solo se la scuola sui Reel manca.
NICCHIA_RIPIEGO = Path(__file__).resolve().parent.parent / "nicchia-shorts.md"


def load_hooks_library() -> str:
    """La libreria degli hook (hooks.md): modificabile senza toccare il codice."""
    try:
        return HOOKS_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return "(libreria non disponibile: giudica gli hook con il tuo criterio)"


def load_nicchia() -> str:
    """Gli schemi degli agganci che sfondano nella nicchia.

    Prima si cerca nicchia.md, che dal 03/09 e ricavato dai REEL veri e
    quindi dal primo secondo vero: inquadratura, testo a schermo, audio.
    Se manca si ripiega su nicchia-shorts.md, dedotto dai soli titoli degli
    Shorts YouTube — meno buono ma gratuito e sempre aggiornato."""
    for f in (NICCHIA_FILE, NICCHIA_RIPIEGO):
        try:
            testo = f.read_text(encoding="utf-8").strip()
            break
        except OSError:
            continue
    else:
        return ""
    # Finche il file e solo la struttura vuota, non vale la pena occupare
    # spazio nel prompt con dei titoli senza contenuto.
    return "" if "STATO: DA COMPILARE" in testo else testo


# Sotto questo voto un hook non ferma lo scroll.
FORZA_MINIMA = 7


def piu_forti(usable: list, quante: int, *, soglia: int = FORZA_MINIMA) -> list:
    """Le clip da tenere: quelle sopra soglia se bastano, altrimenti le piu forti.

    Sta qui fuori, e non dentro select_clips, per una ragione sola: dentro
    non si poteva provare. La versione precedente — una riga sola — quando le
    clip sopra soglia non bastavano a riempire la quota prendeva le prime n
    della lista, che e in ordine di tempo nel video. Quindi la forza non
    contava piu niente, e nessuna prova lo diceva. Vedi prove/forza.py.
    """
    sopra = [c for c in usable if c.hook_strength >= soglia]
    if len(sopra) >= quante:
        return sopra[:quante]
    return sorted(usable, key=lambda c: c.hook_strength, reverse=True)[:quante]


# Quanto il modello puo produrre scegliendo le clip: il ragionamento PIU' la
# risposta, perche il tetto li conta insieme. Alzato da 16.000 il 20/12,
# quando stop_reason l'ha finalmente detto — il perche sta in
# _scelta_con_rete, con i numeri.
BUDGET_SCELTA = 24000

# E il tetto piu alto va difeso dall'orologio dell'SDK, che di suo aspetta
# 600 secondi una risposta non in streaming (misurato:
# anthropic._constants.DEFAULT_TIMEOUT = Timeout(connect=5.0, read=600, ...)).
# Ventiquattromila token ci mettono una volta e mezza i sedicimila di prima:
# alzare il tetto e lasciare la sveglia dov'era vorrebbe dire scambiare un
# guasto da JSON troncato con un guasto da timeout, cioe ripararla a caso.
ATTESA_SCELTA = 900.0


class NonParsabile(RuntimeError):
    """La chiamata e andata a buon fine, ma lo schema non ha prodotto niente.

    Sta qui e non dentro select_clips perche deve passare per la rete dei
    tentativi come tutti gli altri guasti di quella chiamata. Il 9/12 era
    select_clips ad alzare un RuntimeError suo, fuori dalla rete: nessun
    secondo tentativo, nessuna diagnosi, e cinquantanove minuti di
    trascrizione nel cestino.
    """


def _scelta_con_rete(client, *, model: str, system: str, user: str,
                     tentativi: int = 3, attesa: float = 4.0):
    """La scelta delle clip, con una rete sotto la risposta troncata.

    Il 12 e il 17/11 due corse sono morte qui, dopo 52 e 41 minuti di lavoro
    gia fatto — video scaricato, Whisper finito — su questo:

        pydantic_core.ValidationError: 1 validation error for ClipSelection
          Invalid JSON: EOF while parsing a string at line 1 column 5420
          input_value='{"clips":[{"start_second...movie_query":"","movie_'

    e la seconda volta tagliata ancora prima, alla colonna 3052, su
    «"emphasis». Il JSON arriva mozzato a meta parola.

    Due cose, e la seconda e peggio della prima.

    La prima: client.messages.parse() valida il JSON PRIMA di restituire la
    risposta. Quando il JSON e rotto solleva, e il codice che sta sotto —
    quello che controlla stop_reason, che e l'unico numero che direbbe
    PERCHE' la risposta si e fermata — non viene mai raggiunto. Negli altri
    punti del progetto stop_reason si legge (chiusura.py, aggancio.py); qui
    no, perche qui si usa lo schema. Due guasti in cinque giorni e nessuno
    dei due ha lasciato quel numero: si ripara a tentoni, ed e esattamente
    quello che Lorenzo ha chiesto di non fare.

    La seconda: non essendo gestita, l'eccezione si porta via l'intera
    lavorazione. Una risposta rotta costa 45 minuti di runner e un giorno di
    pubblicazioni, quando basterebbe richiedere.

    Quindi: si cattura, si STAMPA quello che serve a capire (stop_reason,
    quanto era lungo il testo, quanti token sono usciti), e si riprova. Se
    tutti i tentativi cadono si rilancia l'ultimo errore, perche una corsa
    che fallisce in silenzio e peggio di una che fallisce.

    PER CINQUE SETTIMANE QUI C'ERA SCRITTO DI NON ALZARE IL TETTO. Il motivo
    era giusto: nelle corse riuscite la scelta clip produce 9.776-13.149
    token su 16.000, e il taglio del 17/11 e arrivato a 3.052 CARATTERI, un
    decimo del tetto. Alzare un limite mai raggiunto e ripararla a caso, ed e
    la cosa che Lorenzo ha chiesto di non fare. La condizione scritta qui
    sotto era: «se stop_reason dira max_tokens, allora quel numero avra un
    senso e si alzera».

    L'HA DETTO. Corsa 436, 19/12, tre tentativi su tre, il JSON tagliato alle
    colonne 5048, 5663, 5696, e la diagnosi:

        stop_reason=max_tokens · 0 caratteri di testo · 16000 token in uscita
        su 16000 · blocchi [thinking:0c]

    Un blocco solo, di tipo `thinking`, e zero caratteri di risposta. Il tetto
    se lo mangia il ragionamento, che su questo modello e sempre acceso e si
    regola da solo: quando gira lungo non resta niente per la risposta e il
    JSON si tronca a meta parola. E' la seconda misura della stessa cosa — il
    1/12 diceva 291 caratteri per 16.000 token — e insieme spiegano tutti e
    cinque i guasti di questo tipo.

    I conti del tetto nuovo, 24.000: nelle code il ragionamento arriva almeno
    a ~14.500 token (16.000 meno i ~1.500 di JSON uscito prima del taglio),
    la risposta intera vale ~2.500-3.000 token (il JSON pieno, non quello
    mozzato). 14.500 + 3.000 sta in 17.500, e 24.000 lascia 6.500 di margine
    anche a una coda peggiore di quelle misurate. Non si tocca l'effort: il
    ragionamento e proprio il lavoro che fa scegliere bene le clip, e tagliarlo
    per far stare la risposta sarebbe pagare la qualita per risolvere un
    problema di spazio.
    """
    ultimo = None
    diagnosticato = False
    for n in range(1, tentativi + 1):
        try:
            r = client.messages.parse(
                model=model,
                max_tokens=BUDGET_SCELTA,
                system=system,
                messages=[{"role": "user", "content": user}],
                output_format=ClipSelection,
                timeout=ATTESA_SCELTA,
            )
            # LA SECONDA PORTA, ED ERA APERTA. Il 9/12 la chiamata e tornata
            # SENZA eccezione e con parsed_output a None: la rete qui sotto
            # non e scattata, e tre righe dopo select_clips ha alzato
            # «Risposta di Claude non parsabile secondo lo schema» — un
            # RuntimeError nostro, senza tentativo e senza diagnosi. Cinquanta-
            # nove minuti di trascrizione buttati e un giorno a zero Reel,
            # proprio nella corsa lanciata a mano per non restare a zero.
            #
            # Avevo costruito la rete per il lancio dell'eccezione. Lo stesso
            # guasto puo anche NON lanciare: la chiamata riesce e il risultato
            # e vuoto. Una rete che copre una porta sola non e una rete.
            if getattr(r, "parsed_output", None) is None:
                # I token di questo giro sono stati pagati: vanno sul conto
                # anche se la risposta si butta, altrimenti il costo che
                # riferisco e piu basso di quello vero.
                if getattr(r, "usage", None) is not None:
                    conto.segna('scelta clip (scartata)', r.usage)
                raise NonParsabile(
                    f"la chiamata e riuscita ma lo schema non ha prodotto "
                    f"niente (stop_reason={r.stop_reason})")
            return r
        except Exception as e:                            # noqa: BLE001
            ultimo = e
            print(f"  ⚠️ Scelta clip, tentativo {n}/{tentativi}: "
                  f"{type(e).__name__}: {str(e)[:160]}")
            # La diagnosi costa una chiamata intera (misurata: $0,51 il
            # 1/12, piu della chiamata vera). Il primo guasto dice tutto
            # quello che c'e da sapere; rifarla al secondo e al terzo giro
            # non aggiunge niente e triplica il conto.
            if not diagnosticato:
                print(f"     {_perche_si_e_fermata(client, model, system, user)}")
                diagnosticato = True
            if n < tentativi:
                time.sleep(attesa * n)
    raise ultimo


def _perche_si_e_fermata(client, model: str, system: str, user: str) -> str:
    """Rifa' la stessa domanda SENZA schema, solo per leggere stop_reason.

    Senza output_format l'SDK non valida niente e restituisce il testo cosi
    com'e: si legge stop_reason, quanto e lungo davvero il testo e quanti
    token sono usciti. E' una chiamata in piu e si paga, ma costa meno di 45
    minuti buttati senza sapere perche — e lo paghiamo solo quando qualcosa
    e gia andato storto.

    IL 1/12 QUESTO MESSAGGIO SI E' CONTRADDETTO DA SOLO:

        stop_reason=max_tokens · 291 caratteri · 16000 token in uscita su 16000

    Sedicimila token non stanno in 291 caratteri: a quattro caratteri per
    token sarebbero sessantaquattromila. Quindi ~15.900 di quei token NON
    erano nei blocchi di testo che questa riga misura, e il tetto se l'e
    mangiato qualcosa che il messaggio non nominava. Nella stessa run la
    chiamata vera, quella con lo schema, si era troncata a 4056 caratteri di
    JSON — un decimo del budget, esattamente il rapporto che avevo misurato
    il 12/11 e spiegato male.
    """
    try:
        r = client.messages.create(
            model=model,
            max_tokens=BUDGET_SCELTA,
            system=system,
            messages=[{"role": "user", "content": user}],
            timeout=ATTESA_SCELTA,
        )
        conto.segna('scelta clip (diagnosi)', r.usage)
        testo = "".join(getattr(b, "text", "") for b in r.content)
        # Cosa c'e davvero dentro la risposta, blocco per blocco, col suo
        # tipo: se il budget finisce in un blocco che non e la risposta, qui
        # si legge il suo nome invece di dover indovinare. Stessa lezione di
        # frase[:46] in aggancio.py: un messaggio che nasconde la cosa su
        # cui si indaga non e un messaggio, e un indizio falso.
        def _quanto(b) -> int:
            for campo in ("text", "thinking", "data", "content"):
                v = getattr(b, campo, None)
                if isinstance(v, str):
                    return len(v)
            return 0

        blocchi = ", ".join(f"{getattr(b, 'type', '?')}:{_quanto(b)}c"
                            for b in r.content) or "nessuno"
        try:
            uso = {k: v for k, v in r.usage.model_dump().items()
                   if v not in (None, 0)}
        except Exception:                                 # noqa: BLE001
            uso = {"output_tokens": getattr(r.usage, "output_tokens", "?")}
        return (f"stop_reason={r.stop_reason} · "
                f"{len(testo)} caratteri di testo · "
                f"{getattr(r.usage, 'output_tokens', '?')} token in uscita "
                f"su {BUDGET_SCELTA} · blocchi [{blocchi}] · usage {uso}")
    except Exception as e:                                # noqa: BLE001
        return f"(non si e potuto leggere stop_reason: {type(e).__name__})"


def _banner_scollegato(banner: str, clip, timed_transcript: str, *,
                       tema: bool = True) -> str | None:
    """Perche questo banner non si regge su questa clip, o None se si regge.

    Sono gli stessi tre controlli che il giro dentro select_clips fa sul
    banner del modello — nomina l'argomento, radicato nel parlato, numeri non
    inventati — rifatti sul banner USCITO dall'accorciatore, che e un banner
    diverso e quindi va guardato di nuovo.

    I controlli stanno in aggancio.py e sono gli stessi oggetti, non una copia:
    se domani se ne aggiunge un quarto la' dentro, va aggiunto anche qui, e
    prove/pavimento.py lo verifica contando che le due liste nominino le stesse
    funzioni.

    `tema=False` TOGLIE IL CONFRONTO CON L'ETICHETTA, e il 29/12 ho misurato
    perche serve. Il 27/12 ho messo questo controllo anche sulle riscritture;
    alla prima lavorazione piena, corsa 465, ha tolto TRE clip:

        🔙 «Fai l'università per i tuoi genitori?» — non nomina piu
           l'argomento («studiare per le aspettative altrui»)
        🔙 «Perché dopo la laurea non sei felice?» — non nomina piu
           l'argomento («il traguardo che non arriva mai»)
        🔙 «Se niente conta, perché fare qualcosa?» — non nomina piu
           l'argomento («il nichilismo e il senso»)

    Tutt'e tre quei banner sono BUONI: dicono esattamente di cosa parla la
    clip. A bocciarli e stato il confronto con l'etichetta, che chiede una
    parola piena in comune — «università/genitori» contro «studiare/
    aspettative/altrui» non ne hanno nessuna, pur dicendo la stessa cosa.

    E si capisce perche solo sulle riscritture: l'etichetta e il banner di
    PRIMA li scrive il modello nello stesso respiro, quindi qualche parola in
    comune ce l'hanno quasi sempre. Una riscrittura invece nasce apposta per
    dirlo con altre parole — il prompt le chiede di nominare l'argomento in
    modo concreto — e il vocabolario cambia. Confrontare la riga nuova con
    l'etichetta vecchia misura solo quanto il modello si e ripetuto.

    Sul banner accorciato il confronto invece serve e resta: li il testo e un
    RITAGLIO di una frase gia approvata, e perdere la parola che nomina
    l'argomento e proprio il difetto («Su YouTube non vince chi è più
    intelligente» tagliato a «Non vince chi è più intelligente», «Fai ciò che
    ami: la bugia più grande» tagliato a «La bugia più grande»).

    Quello che tiene in piedi il controllo sulle riscritture resta: il
    parlato. «Conosci la storia dell'elefante e del palo?» — il caso che il
    27/12 mi ha fatto scrivere tutto questo — cade lo stesso, con 0 parole
    piene su 4 ritrovate nella clip.
    """
    if tema and not aggancio.nomina_argomento(banner,
                                              getattr(clip, "argomento", "")):
        return (f"non nomina piu l'argomento della clip "
                f"(«{getattr(clip, 'argomento', '')}»)")
    finestra = transcript.finestra(timed_transcript, clip.start_seconds,
                                   clip.end_seconds, contorno=0.0)
    if not finestra:
        return None               # senza parlato non si sa, e non si accusa
    va, dentro, piene = aggancio.radicato(banner, finestra)
    if not va:
        return (f"delle {piene} parole piene ne restano {dentro} che si "
                f"sentono nella clip")
    inventati = aggancio.numeri_non_detti(banner, finestra)
    if inventati:
        return ("promette " + ", ".join(f"«{x}»" for x in inventati)
                + ", che in questa clip non si sente")
    return None


def select_clips(
    timed_transcript: str,
    video_title: str,
    *,
    model: str,
    brand_context: str,
    clips_per_video: int,
    min_seconds: int,
    max_seconds: int,
) -> list[ClipPick]:
    # .strip(): i segreti incollati nei GitHub Secrets possono contenere
    # un a-capo finale, che renderebbe illegale l'header HTTP
    client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"].strip())

    system = SYSTEM_PROMPT.format(
        brand_context=brand_context.strip(),
        hooks_library=load_hooks_library(),
        nicchia=load_nicchia() or '(scuola non ancora compilata: usa i criteri generali)',
        storico=prestazioni.leggi_scheda(),
        n_clips=clips_per_video,
        min_s=min_seconds,
        max_s=max_seconds,
    )
    user = (
        f"Titolo del video: {video_title}\n\n"
        f"Trascrizione temporizzata:\n{timed_transcript}\n\n"
        f"Seleziona le {clips_per_video} clip migliori secondo le regole. "
        f"Ricorda: prima individuane 8-10, poi tieni solo quelle con l'hook più forte."
    )

    response = _scelta_con_rete(client, model=model, system=system, user=user)
    conto.segna('scelta clip', response.usage)

    if response.stop_reason == "refusal":
        raise RuntimeError("Claude ha rifiutato la richiesta (stop_reason=refusal)")

    selection = response.parsed_output
    if selection is None:
        raise RuntimeError("Risposta di Claude non parsabile secondo lo schema")

    # Durate fuori dai limiti: le clip troppo lunghe si ACCORCIANO alla
    # durata massima (mai buttate — è successo che Claude proponesse tagli
    # lunghi e la coda restasse vuota); solo le inutilizzabili si scartano
    usable = []
    for c in sorted(selection.clips, key=lambda c: c.start_seconds):
        dur = c.end_seconds - c.start_seconds
        if dur < max(8, min_seconds - 5):
            continue
        if dur > max_seconds:
            c.end_seconds = c.start_seconds + max_seconds
        usable.append(c)

    # LA PROVA A FREDDO. Prima del torneo, ogni hook viene letto da chi non ha
    # visto il video. E qui che cadono gli aforismi: "Il vantaggio iniziale e
    # sempre dello stupido" per chi ha letto la trascrizione e una conclusione
    # brillante, per chi scorre Instagram e una frase che non vuol dire niente.
    # Lorenzo l'ha detto con parole sue il 29/08: l'hook e fuori contesto.
    esiti = prova_a_freddo([c.hook for c in usable], model=model)

    # IL CONTROLLO CHE MANCAVA, e che non ha bisogno del modello: il banner
    # nomina l'argomento della clip? Il 6/09 un Reel sulla religione e uscito
    # con «Zanzara che depone le uova negli occhi» — la zanzara e l'esempio,
    # l'argomento e Dio, e chi scorre legge il titolo. La prova a freddo non
    # poteva accorgersene: quella frase, letta da sola, e concreta e incuriosisce
    # davvero. Manca solo che dica di cosa si parla.
    fuori_tema = {}
    for i, c in enumerate(usable):
        # DUE PAROLE NON SONO UN BANNER. Il 19/12: «Sono solo», su una clip
        # che dice che la fede non rende la vita piu facile. Non promette
        # niente e, letto da solo, promette la cosa sbagliata. Il pavimento
        # vero sta all'uscita di aggancio.accorcia() — da li veniva quel
        # banner — ma anche il modello puo scriverne uno corto di suo, e
        # questo giro e l'unico posto dove un banner suo viene guardato.
        corto, quante_p = aggancio.troppo_corto(c.hook)
        if corto:
            fuori_tema[i] = (f"il banner e di {quante_p} parole: troppo poco "
                             f"per dire di cosa si parla, e chi scorre legge "
                             f"solo quello")
            print(f"   🎯 hook di {quante_p} parole «{c.hook}» — troppo corto")
            continue
        if not aggancio.nomina_argomento(c.hook, getattr(c, "argomento", "")):
            fuori_tema[i] = (f"non nomina l'argomento della clip "
                             f"(«{c.argomento}»): chi scorre non capisce di "
                             f"cosa si parla")
            print(f"   🎯 hook fuori tema «{c.hook[:46]}» — la clip parla di "
                  f"«{c.argomento}»")
            continue
        # E LO STESSO CONTROLLO, MA CON UN TESTIMONE CHE NON SIA IL MODELLO.
        # Qui sopra si confronta il banner con `argomento`, che il modello
        # scrive nello stesso respiro del banner: se si e convinto che la
        # clip parli dei reel, scrive «i reel» di qua e «Perdere 4 ore sui
        # reel» di la, e i due si danno ragione a vicenda.
        #
        # Misurato il 17/10 sulle dieci clip in coda: quella col banner
        # «Perdere 4 ore sui reel» parlava di archetipi e personalita — zero
        # parole in comune col parlato — e questo controllo l'aveva lasciata
        # passare. Altre due nominavano cose dette PRIMA dell'inizio della
        # clip, nel video lungo.
        #
        # Il parlato della clip il modello non l'ha scritto, quindi puo fare
        # da testimone. Senza finestra non si inventa un verdetto.
        finestra = transcript.finestra(timed_transcript, c.start_seconds,
                                       c.end_seconds, contorno=0.0)
        if not finestra:
            continue
        va, dentro, piene = aggancio.radicato(c.hook, finestra)
        if not va:
            fuori_tema[i] = (f"delle {piene} parole piene del banner solo "
                             f"{dentro} si sentono in questa clip: parla di "
                             f"una cosa che qui non si dice")
            print(f"   🎯 hook non radicato «{c.hook[:46]}» — {dentro}/{piene} "
                  f"parole piene si sentono nella clip")
            continue
        # LA SPIA DEL MINIMO, e il 31/12 ha una misura dietro. Due banner
        # sono passati con UNA parola su quattro e UNA su cinque:
        #
        #   «Ero perfezionista per colpa di mio padre»  → 1/4, e nella clip
        #      «padre» e «colpa» non si sentono mai (il padre sta nella clip
        #      DOPO). A reggere il confronto era «ero».
        #   «5 video a settimana battono la perfezione» → 1/5, e nella clip
        #      non c'e ne «5», ne «video», ne «settimana», ne «battono»: il
        #      numero e inventato di sana pianta. A reggere era «perfezione».
        #
        # In tutt'e due la parola che ha salvato il banner e quella generica,
        # e quella specifica — che e tutto il contenuto della promessa —
        # mancava. ALZARE RADICI_MINIME PERO' NON E' LA RISPOSTA: il 5/12 ho
        # misurato che a 2 cadrebbe «Il sonno polifasico funziona davvero?
        # Zero studi», che e un banner buono e ne prende 2 su 6 perche
        # parafrasa. Stessa storia di sempre: una soglia tarata sui casi di
        # oggi boccia i buoni di domani.
        #
        # Quindi si accende una spia e basta. Finora un banner al minimo non
        # lasciava NESSUNA traccia nel log — il messaggio si stampa solo
        # quando il controllo boccia — e questi due li ho trovati solo perche
        # ogni mattina leggo il parlato di ogni clip a mano. Una spia non
        # boccia niente e costa una riga: domani mattina si leggono per primi
        # questi, e fra qualche settimana ci sara una distribuzione su cui
        # decidere davvero.
        if dentro <= aggancio.RADICI_MINIME and piene >= 3:
            print(f"   🪵 hook radicato al minimo «{c.hook[:46]}» — "
                  f"{dentro}/{piene} parole piene: da leggere a mano, puo "
                  f"essere che a combaciare sia solo la parola generica")
        # E I NUMERI NON SI INVENTANO. Il 5/12: «Sonno polifasico recuperi
        # 20 anni di vita» su una clip che parla di 20 MINUTI ogni 4 ore e
        # non dice «anni» una volta sola. Il numero era vero, l'unita no —
        # ed e cosi che nasce la promessa da guru che il brand combatte,
        # cotta nel banner di un profilo personale.
        inventati = aggancio.numeri_non_detti(c.hook, finestra)
        if inventati:
            quali = ", ".join(f"«{x}»" for x in inventati)
            fuori_tema[i] = (f"il banner promette {quali}, ma in questa clip "
                             f"quell'unita di misura non si sente mai: e un "
                             f"numero che Lorenzo non ha detto")
            print(f"   🎯 numero inventato «{c.hook[:46]}» — {quali} non si "
                  f"sente nella clip")

    if esiti or fuori_tema:
        bocciati = [(i, c.hook,
                     fuori_tema.get(i) or esiti[i][1],
                     c.start_seconds, c.end_seconds)
                    for i, c in enumerate(usable)
                    if i in fuori_tema or (i in esiti and not esiti[i][0])]
        # UNA LISTA SOLA DI BOCCIATI, ed e il punto di tutta questa parte.
        # Fino al 15/10 il filtro in fondo riguardava solo la prova a freddo:
        # «i in salvati or i not in esiti or esiti[i][0]». Una clip bocciata
        # soltanto dal controllo sul tema non compare in `esiti`, quindi
        # «i not in esiti» era vero e la clip restava — con l'hook di prima,
        # o peggio con la riscrittura appena giudicata insufficiente.
        # Successo davvero: «Essere competitivi è davvero una cosa brutta?»
        # ha fatto cadere la riscrittura, il log ha scritto «❄️ anche la
        # riscrittura cade», e il Reel e in coda con quel banner.
        # Due controlli che parlano e un filtro che ne ascolta uno solo.
        respinti = {i for i, *_ in bocciati}
        for _, hook, motivo, _, _ in bocciati:
            print(f"   ❄️ hook bocciato «{hook[:52]}» — {motivo}")

        # Il momento puo essere ottimo e l'hook no: si riscrive solo la frase
        # di apertura, la clip resta dov'e.
        prima = {i: usable[i].hook for i in respinti}
        nuovi = riscrivi_hooks(bocciati, timed_transcript, model=model)
        # UNA RISCRITTURA PER UNA CLIP CHE NESSUNO HA BOCCIATO NON SI APPLICA.
        # riscrivi_hooks() torna i numeri che ha letto nella risposta del
        # modello, e un numero fuori posto cambierebbe il banner di una clip
        # che andava bene — o, come e successo provandolo, farebbe saltare
        # tutta la lavorazione su un KeyError a riga 462. Il filtro sotto si
        # fida di `nuovi ⊆ respinti`: meglio renderlo vero qui che sperarlo.
        estranei = [i for i in nuovi if i not in respinti]
        for i in estranei:
            print(f"   ⚠️ riscrittura per la clip {i}, che nessuno aveva "
                  f"bocciato: ignorata")
            nuovi.pop(i, None)
        for i, hook in nuovi.items():
            print(f"   ✍️ riscritto → «{hook[:60]}»")
            usable[i].hook = hook

        # E IL RIFACIMENTO RIPASSA ANCHE I CONTROLLI SUL PARLATO, non solo la
        # prova a freddo. QUARTA VOLTA CHE INCONTRO LA STESSA FORMA.
        #
        # Il 26/12, corsa 457:
        #
        #   🎯 hook fuori tema «Se hai una vita di merda è colpa tua» — la
        #      clip parla di «la responsabilità delle scelte»
        #   ✍️ riscritto → «Conosci la storia dell'elefante e del palo?»
        #
        # Di elefanti e di pali, in quella clip, non si parla MAI: parla di
        # viaggi per trovare se stessi e di scelte. Misurato dopo:
        # radicato(«Conosci la storia dell'elefante e del palo?», parlato)
        # torna (False, 0, 4) — zero parole piene su quattro. Il controllo
        # l'avrebbe bocciato, ma era gia passato, cento righe prima, sulla
        # frase che la riscrittura ha sostituito.
        #
        # La prova a freddo qui sotto non poteva vederlo: chiede se la riga
        # regge da sola, e «Conosci la storia dell'elefante e del palo?»
        # regge benissimo. Quello che non regge e il legame con QUESTA clip.
        #
        # Le altre tre volte: il cold open montato per ultimo (sei regole
        # scavalcate), il banner da due parole uscito dall'accorciatore, il
        # banner accorciato che perdeva l'argomento. Il 22/12 ho scritto che
        # mezza lezione non e una lezione e ho chiuso la porta
        # dell'accorciatore; questa era l'altra porta, e il prompt di
        # riscrittura che dice «resta fedele a cio che viene detto davvero
        # nella clip» non e un controllo, e un augurio.
        #
        # Va prima della prova a freddo anche per un motivo pratico: questo
        # non costa niente, quella e una chiamata. Si scarta gratis, e si
        # paga solo per quello che e rimasto in piedi.
        #
        # CORRETTO IL 29/12, UN GIORNO DOPO AVERLO MESSO: `tema=False`. Alla
        # prima lavorazione piena questo controllo ha tolto tre clip con
        # banner buoni, perche confrontava la riga NUOVA con l'etichetta
        # VECCHIA e chiedeva una parola in comune. Il perche sta per esteso
        # in _banner_scollegato(). Qui resta il giudice che conta, il
        # parlato: e quello che boccia l'elefante.
        for i in list(nuovi):
            perche = _banner_scollegato(usable[i].hook, usable[i],
                                        timed_transcript, tema=False)
            if perche:
                print(f"   🔙 anche la riscrittura e scollegata: "
                      f"«{usable[i].hook}» — {perche}")
                usable[i].hook = prima[i]
                nuovi.pop(i, None)

        # Il rifacimento va ricontrollato con lo stesso metro, altrimenti la
        # seconda stesura passa solo perche e la seconda.
        if nuovi:
            ricontrollo = prova_a_freddo([usable[i].hook for i in sorted(nuovi)],
                                         model=model)
            for pos, i in enumerate(sorted(nuovi)):
                passa, perche = ricontrollo.get(pos, (True, "")) if ricontrollo \
                    else (True, "")
                if not passa:
                    nuovi.pop(i, None)
                    # IL MOTIVO C'ERA GIA'. prova_a_freddo torna (passa,
                    # perche) e il primo giro lo stampa — «❄️ hook bocciato
                    # ... — Massima generica, vera per tutti». Qui si leggeva
                    # solo [0] e si buttava [1].
                    #
                    # Conta perche questo e il punto dove si perde piu roba.
                    # Sul video del 26/11 il conto e stato: 6 candidate, 4
                    # tolte proprio qui, 1 scartata sull'inizio, 1 Reel. Con
                    # «cade» e nient'altro non si puo dire se il filtro abbia
                    # ragione o sia troppo severo: fra quelle cadute c'era
                    # «Perche l'overthinking non ti dara mai risposte», che a
                    # occhio nomina l'argomento e regge da sola.
                    print(f"   ❄️ anche la riscrittura cade: "
                          f"«{usable[i].hook}»"
                          + (f" — {perche}" if perche else ""))
                    # La clip esce comunque, ma l'hook caduto non deve
                    # restare appeso all'oggetto: se un domani qualcuno
                    # rimette in gioco queste clip, deve trovare la frase
                    # di partenza, non quella appena bocciata due volte.
                    usable[i].hook = prima[i]

        salvati = set(nuovi)
        tolte = sorted(respinti - salvati)
        usable = [c for i, c in enumerate(usable) if i not in respinti or i in salvati]
        if tolte:
            print(f"   🚫 {len(tolte)} clip tolte: banner bocciato e riscrittura "
                  f"non riuscita o caduta a sua volta")

    # A parità di clip disponibili si preferiscono gli hook più forti.
    #
    # Prima qui c'era:
    #
    #     picked = (strong if len(strong) >= clips_per_video else usable)[:n]
    #
    # e quando le clip forti non bastavano a riempire la quota la soglia non
    # si abbassava: si spegneva. `usable` e in ordine di tempo nel video,
    # quindi il ramo di scorta prendeva le prime n — con dieci spezzoni di
    # forza [4, 5, 9, 8, 3, …] teneva il 4 e il 5 e buttava il 9 e l'8, solo
    # perche venivano prima. Lorenzo, 13/10: «non prendi gli spezzoni
    # migliori del video, li prendi un pochino a caso». Il criterio diventava
    # davvero "dove capita", e il commento in config.yaml — «se un video non
    # ne ha 6 sopra soglia, ne escono meno» — descriveva un codice che non
    # c'era: ne uscivano sempre 6.
    #
    # Adesso la forza ordina sempre. Quante ne escono resta una scelta di
    # Lorenzo (quota piena con qualche hook debole, oppure meno Reel ma tutti
    # sopra soglia): finche non la fa, la quota si riempie coi piu forti.
    strong = [c for c in usable if c.hook_strength >= FORZA_MINIMA]
    picked = piu_forti(usable, clips_per_video)
    if usable and len(strong) < clips_per_video:
        print(f"      ⚖️ Solo {len(strong)} hook sopra {FORZA_MINIMA}/10 su "
              f"{len(usable)}: la quota si riempie coi piu forti "
              f"({', '.join(str(c.hook_strength) for c in picked)})")

    # UNA RIGA SOLA. Lorenzo, guardando il Reel del 3/09: "l'hook scritto e
    # lunghissimo e non attrae, perche quando ti trovi una sbrodolata di testo
    # del genere e chiaro che non ti fermerai a guardare". Il prompt diceva
    # gia "max 12 parole" e ne sono usciti da 27: qui si taglia per davvero, e
    # si taglia soltanto — ogni parola del banner resta una parola che nel
    # video si sente.
    # E IL BANNER ACCORCIATO RIPASSA I CONTROLLI, perche e un banner nuovo.
    #
    # Il 22/12 il modello aveva scritto «Fai ciò che ami: la bugia più grande»
    # — otto parole, l'argomento nominato, radicato nel parlato («se tu ami il
    # lavoro che fai»). L'accorciatore ha tagliato sui due punti e ha tenuto la
    # meta sbagliata: «La bugia più grande». Quale bugia? Chi scorre legge solo
    # quello. E radicato(«La bugia più grande», parlato) torna (False, 0, 2):
    # il controllo l'avrebbe bocciato — ma era gia passato, dieci righe prima,
    # su un'altra frase.
    #
    # E' la terza volta che incontro la stessa cosa: il cold open sfuggito a
    # sei regole perche montato per ultimo, il banner da due parole uscito
    # dall'accorciatore, e adesso questo. Sabato ho scritto che un vincolo
    # controllato prima che qualcosa venga rifatto non e un vincolo, e ho
    # messo all'uscita di accorcia() SOLO il pavimento delle tre parole. Gli
    # altri due controlli — l'argomento e le radici nel parlato — sono rimasti
    # dove stavano. Mezza lezione imparata non e una lezione.
    #
    # Chi non regge non lascia un banner scollegato: lascia quello lungo, che
    # va a capo ma dice di cosa si parla. Stessa scelta del pavimento.
    corti = aggancio.accorcia({i: c.hook for i, c in enumerate(picked)}, model=model)
    for i, breve in corti.items():
        lungo = picked[i].hook
        perche = _banner_scollegato(breve, picked[i], timed_transcript)
        if perche:
            print(f"   🔙 aggancio accorciato «{breve}» scartato: {perche} — "
                  f"tengo quello lungo «{lungo}»")
            continue
        print(f"   ✂️ aggancio accorciato ({aggancio.quante(lungo)} → "
              f"{aggancio.quante(breve)} parole) → «{breve}»")
        picked[i].hook = breve

    # LA SPIA DELL'ACCENTO, e qui perche questo e il banner definitivo: dopo
    # accorcia() non lo tocca piu nessuno, e da qui va a cuocere dentro il
    # video. Avvisa e basta: su 172 banner, dieci «e» isolate su dodici erano
    # congiunzioni giuste (Gandalf e Yoda, Van Gogh e Steve Jobs, Blackout e
    # io ero felice), quindi una regola che le bocciasse farebbe piu danni del
    # difetto. Il perche completo sta in aggancio.e_isolata().
    for c in picked:
        if aggancio.e_isolata(c.hook):
            print(f"   🔤 banner con una «e» isolata «{c.hook}» — se e un «è» "
                  f"a cui e caduto l'accento, a schermo diventa un elenco: "
                  f"da guardare a mano")

    for c in picked:
        print(f"      hook {c.hook_strength}/10 [{c.hook_pattern}] «{c.hook}»")
    if len(strong) < len(usable):
        print(f"      ({len(usable) - len(strong)} clip con hook debole scartate o retrocesse)")
    return sorted(picked, key=lambda c: c.start_seconds)


# --------------------------------------------------------- LA PROVA A FREDDO ---

LETTORE_FREDDO = """Sei una persona che sta scorrendo Instagram. Non sai niente \
del video da cui viene questa frase, non conosci chi parla, non hai visto \
nient'altro. Ti arriva questa frase come primissima cosa, sopra il video.

Per ognuna rispondi con una riga sola, in questo formato esatto:
<numero>|<REGGE o CADE>|<motivo in massimo otto parole>

CADE se vale anche una sola di queste:
- Non si capisce senza sapere cosa e stato detto prima. Nomina un "questo", un \
"lo", un confronto o una conclusione di cui manca il termine di paragone.
- E un aforisma su un concetto astratto — la vita, l'ansia, il desiderio, \
l'intelligenza, il tempo — del tipo che si legge sotto una foto di un tramonto. \
Suona saggio e non attacca niente di concreto.
- E un proverbio o una massima: vera per tutti, quindi per nessuno.
- Non ti fa venire voglia di sapere come va a finire.

REGGE se nomina una cosa concreta che riconosci, o ti chiama in causa, o \
contraddice qualcosa che dai per scontato, e si capisce da sola.

Sii severo: se esiti, e CADE. Nessun preambolo, solo le righe."""


def prova_a_freddo(hooks: list[str], *, model: str) -> dict[int, tuple[bool, str]]:
    """Fa leggere gli hook a qualcuno che non ha visto il video.

    Serve perche l'autovalutazione non basta. Il modello che sceglie la clip
    ha appena letto tutta la trascrizione: per lui "Il vantaggio iniziale e
    sempre dello stupido" ha un senso pieno, e si da tre punti su tre. Chi
    scorre Instagram quella premessa non ce l'ha, e legge un non sequitur.

    L'unico modo onesto di misurare "regge da solo" e chiederlo a qualcuno
    che davvero non sa niente: stessa domanda, contesto azzerato."""
    if not hooks:
        return {}
    elenco = "\n".join(f"{i}. {h}" for i, h in enumerate(hooks))
    try:
        client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"].strip())
        r = client.messages.create(
            model=model, max_tokens=4000, system=LETTORE_FREDDO,
            messages=[{"role": "user", "content": elenco}],
        )
        conto.segna('lettore a freddo', r.usage)
        testo = "".join(b.text for b in r.content
                        if getattr(b, "type", "") == "text")
    except Exception as e:                      # noqa: BLE001
        print(f"   ⚠️ prova a freddo non riuscita ({e}): tengo tutti gli hook")
        return {}
    esiti: dict[int, tuple[bool, str]] = {}
    for riga in testo.splitlines():
        pezzi = [p.strip() for p in riga.split("|")]
        if len(pezzi) < 2 or not pezzi[0].rstrip(".").isdigit():
            continue
        esiti[int(pezzi[0].rstrip("."))] = (
            pezzi[1].upper().startswith("REGGE"),
            pezzi[2] if len(pezzi) > 2 else "",
        )
    return esiti


RISCRITTURA = """Sei l'editor video. Alcune clip hanno un momento buono ma un \
hook che non regge: chi scorre Instagram non ha visto il video, e quella frase \
gli arriva come un aforisma o come una conclusione senza premessa.

Per ognuna ti do: il minuto della clip, l'hook bocciato, il motivo, e la \
trascrizione del video. Riscrivi SOLO l'hook, pescando dentro quel pezzo di \
trascrizione.

Il nuovo hook deve:
- NOMINARE L'ARGOMENTO della clip. E' l'errore piu costoso: un Reel sulla \
religione uscito col titolo «Zanzara che depone le uova negli occhi» non lo \
guarda nessuno, perche la zanzara e solo l'esempio che porta il discorso. \
Al suo posto: «Perché Dio permette il male sugli animali?». Su 45 video \
italiani che hanno sfondato, il soggetto e nominato in TUTTI;
- reggersi da solo, senza sapere niente di cio che viene prima;
- nominare una cosa concreta e riconoscibile (una laurea, un preventivo, un \
cliente, delle bollette, un numero) invece di un concetto astratto;
- parlare a chi guarda — "tu", "hai", "stai" — o contraddire una cosa che da \
per scontata;
- restare fedele a cio che viene detto davvero nella clip. Non promettere \
qualcosa che il video non mantiene: se il passaggio non permette un hook \
concreto, scrivi SALTA e basta;
- avere gli accenti al loro posto. «è» e il verbo e l'accento ci va, «e» \
senza accento vuol dire soltanto «and»: «Attacca i guru e peggio dei guru» a \
schermo si legge come un elenco invece che come una frase, e il banner finisce \
cotto nel video, dove non si corregge piu.

Le forme misurate su 24 Reel e TikTok italiani che hanno sfondato — il \
numero e quante volte hanno battuto la media del loro creatore:
1. LA DOMANDA, spesso quella che farebbe l'intervistatore. E' la forma che \
vince piu spesso: «PERCHÉ ABBIAMO INVENTATO DIO» (×27), «SAI COSA BISOGNA \
FARE QUANDO UN PARENTE PARLA MALE DI TE?» (×212), «Ma davvero la gente non \
sa la DIFFERENZA tra intelligenza e cultura?» (×38)
2. IL FRAMMENTO SOSPESO. Su Instagram la voce parte insieme al testo, quindi \
la frase puo restare a meta: «NOI NON DICEVAMO CHE LA MAFIA ERA...» (×93), \
«Ci vogliono 5 secondi» (×86)
3. LA PROVOCAZIONE BINARIA: «O SEI SINNER O SEI UN FALLITO» (×113), «Genio o \
setta?» (×156)
4. IL NOME RICONOSCIBILE, se la clip ne nomina uno: «CARD. PIZZABALLA: DICO \
COSE CHE FANNO ARRABBIARE» (×38)
5. LA CONFESSIONE in prima persona: «Ho postato una foto seminuda» (×27)

MASSIMO 7 PAROLE, e piu corto e meglio: i Reel che sfondano hanno banner \
molto piu corti di un titolo YouTube. Niente liste numerate: una clip non e \
una lista, e promettere sette cose e mostrarne una fa chiudere il Reel.

Una riga per clip, formato esatto:
<numero>|<nuovo hook oppure SALTA>

Niente virgolette, niente spiegazioni."""


def riscrivi_hooks(falliti: list[tuple[int, str, str, float, float]],
                   timed_transcript: str, *, model: str) -> dict[int, str]:
    """Seconda possibilita per le clip il cui momento e buono e l'hook no.

    Lorenzo, il 29/08: «il reel che hai fatto spacca ma l'hook e sbagliato e
    fuori contesto». Sono due cose separate, e finora venivano buttate
    insieme: bastava che l'hook cadesse e spariva anche il momento. Qui il
    taglio resta dov'e ed è solo la frase di apertura a essere rifatta."""
    if not falliti:
        return {}
    righe = [f"{i}| minuto {inizio:.0f}-{fine:.0f}s | bocciato: «{hook}» | perche: {motivo}"
             for i, hook, motivo, inizio, fine in falliti]

    # Solo il parlato delle clip bocciate, non tutto il video. Per riscrivere
    # il banner di una clip servono le parole di QUELLA clip: la trascrizione
    # intera qui viaggiava una seconda volta per niente — ~6.300 token sul
    # video dell'11/10, ~19.000 su uno da 40 minuti. Vedi transcript.finestra.
    finestre = []
    for i, _hook, _motivo, inizio, fine in falliti:
        testo = transcript.finestra(timed_transcript, inizio, fine)
        if testo:
            finestre.append(f"--- clip {i} ({inizio:.0f}-{fine:.0f}s) ---\n{testo}")
    parlato = "\n\n".join(finestre) or timed_transcript
    try:
        client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"].strip())
        r = client.messages.create(
            model=model, max_tokens=4000, system=RISCRITTURA,
            messages=[{"role": "user", "content":
                       "CLIP DA RISCRIVERE:\n" + "\n".join(righe)
                       + f"\n\nPARLATO DELLE CLIP:\n{parlato}"}],
        )
        conto.segna('riscrittura banner', r.usage)
        testo = "".join(b.text for b in r.content
                        if getattr(b, "type", "") == "text")
    except Exception as e:                      # noqa: BLE001
        print(f"   ⚠️ riscrittura non riuscita ({e})")
        return {}
    nuovi: dict[int, str] = {}
    for riga in testo.splitlines():
        pezzi = [x.strip() for x in riga.split("|")]
        if len(pezzi) < 2 or not pezzi[0].rstrip(".").isdigit():
            continue
        hook = pezzi[1].strip('"«»')
        if hook and hook.upper() != "SALTA":
            nuovi[int(pezzi[0].rstrip("."))] = hook
    return nuovi


CREDITO_ESAURITO = "credit balance is too low"


def leggi_guasto(errore: Exception) -> str:
    """Traduce il rifiuto dell'API in una frase che dice cosa fare.

    Serve perche i tre guasti possibili si somigliano in un traceback e
    non si somigliano per niente in cio che va fatto: uno si risolve
    pagando, uno cambiando una chiave, uno aspettando.
    """
    testo = str(errore)
    if CREDITO_ESAURITO in testo:
        return ("credito Anthropic esaurito — serve una ricarica su "
                "Plans & Billing, non c'e niente da riparare nel codice")
    if "authentication" in testo.lower() or "invalid x-api-key" in testo:
        return "chiave ANTHROPIC_API_KEY rifiutata: va rigenerata"
    if "rate_limit" in testo or "429" in testo:
        return "limite di frequenza: si riprova alla corsa dopo"
    return testo[:300]


# Guasti che passano da soli: la domanda non e arrivata, non e che la
# risposta sia "no". Si distinguono da quelli veri — credito finito, chiave
# rifiutata — perche quelli non cambiano aspettando.
PASSEGGERI = ("timed out", "timeout", "connection", "overloaded",
              "502", "503", "504", "internal server error")


def passeggero(guasto: str) -> bool:
    """Questo guasto ha senso riprovarlo?"""
    basso = guasto.lower()
    if CREDITO_ESAURITO.lower() in basso or "authentication" in basso:
        return False
    return any(s in basso for s in PASSEGGERI)


def cervello_pronto(model: str, *, tentativi: int = 3,
                    attesa: float = 4.0) -> tuple[bool, str]:
    """Il cervello risponde? Da chiedere PRIMA di spendere per lo scarico.

    Il 25 e il 26/09 sei corse di ingest hanno fatto tutte la stessa cosa:
    scaricare il video via Apify (cinque minuti, duecento mega), trascriverlo
    con Scribe, e morire dopo, sempre nello stesso punto, perche il credito
    Anthropic era a zero. Sette minuti e due servizi a pagamento per
    scoprire una cosa che si sapeva prima di cominciare — tre volte al
    giorno.

    Una domanda da un token costa una frazione di centesimo e risponde
    esattamente a quello che conta: l'API accetta le nostre richieste?

    E SI RIPROVA, se il guasto e di quelli che passano. Il 18 e il 19/10
    due corse sono morte qui su «Request timed out», con la chiave viva e
    il credito pieno: un controllo nato per non sprecare una lavorazione
    ne stava buttando una al giorno da solo. Un timeout non vuol dire che
    il cervello e spento, vuol dire che la domanda non e arrivata — e si
    richiede. Credito finito e chiave rifiutata invece non cambiano
    aspettando, e li si esce al primo colpo come prima.
    """
    guasto = ""
    for giro in range(1, tentativi + 1):
        try:
            # Su UNA riga: prove/chiavi.py controlla che la chiave sia
            # sempre .strip()ata, e lo fa per riga. Spezzarla qui lo
            # faceva suonare a vuoto su un codice giusto — ma la regola
            # che difende (un a-capo nel segreto rende illegale l'header)
            # vale, quindi mi adeguo invece di allentare il controllo.
            client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"].strip())
            client.messages.create(
                model=model,
                max_tokens=1,  # risposta-non-usata: serve solo l'ok dell'API
                messages=[{"role": "user", "content": "ok"}])
            if giro > 1:
                print(f"🧠 Cervello vivo al tentativo {giro}")
            return True, ""
        except KeyError:
            return False, "manca ANTHROPIC_API_KEY nell'ambiente"
        except Exception as e:                   # noqa: BLE001
            guasto = leggi_guasto(e)
            if not passeggero(guasto):
                return False, guasto
            if giro < tentativi:
                print(f"🧠 Cervello, tentativo {giro}/{tentativi}: {guasto[:70]}")
                time.sleep(attesa * giro)
    return False, f"{guasto} (dopo {tentativi} tentativi)"
