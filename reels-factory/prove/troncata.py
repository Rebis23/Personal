"""Una risposta troncata non deve portarsi via la lavorazione.

Il 12 e il 17/11, a cinque giorni di distanza, due corse sono morte nello
stesso punto — la scelta delle clip — dopo 52 e 41 minuti di lavoro gia
fatto. Stesso errore tutte e due le volte:

    pydantic_core.ValidationError: 1 validation error for ClipSelection
      Invalid JSON: EOF while parsing a string at line 1 column 5420
      input_value='{"clips":[{"start_second...movie_query":"","movie_'

e la seconda volta tagliata prima, alla colonna 3052, su «"emphasis».

Il 12 avevo riferito che era un colpo singolo. Era vero di quello che si
sapeva allora e falso cinque giorni dopo: due volte non e un caso, e una
prova che lo dice vale piu di una frase in un rapporto.

Il difetto peggiore non e il JSON rotto: e che l'eccezione non era gestita,
quindi una risposta sbagliata costava 45 minuti di runner e un giorno di
pubblicazioni. E che client.messages.parse() valida PRIMA di restituire,
quindi il codice che legge stop_reason — l'unico numero che dice perche la
risposta si e fermata — non veniva mai raggiunto. Due guasti, zero numeri.

    python prove/troncata.py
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
from src import brain as B

ok = rotti = 0


def check(nome, cond):
    global ok, rotti
    if cond:
        print(f"  ok   {nome}")
        ok += 1
    else:
        print(f"  ROTTO {nome}")
        rotti += 1


class RispostaFinta:
    def __init__(self):
        self.stop_reason = "end_turn"
        self.usage = types.SimpleNamespace(input_tokens=10, output_tokens=20)
        self.parsed_output = object()
        self.content = [types.SimpleNamespace(text='{"clips":[]}')]


class ClienteFinto:
    """Un client che cade un numero dato di volte e poi risponde."""

    def __init__(self, cadute, errore=None):
        self.cadute = cadute
        self.errore = errore or ValueError(
            "Invalid JSON: EOF while parsing a string at line 1 column 3052")
        self.chiamate = 0
        self.diagnosi = 0
        self.messages = self

    def parse(self, **_kw):
        self.chiamate += 1
        if self.chiamate <= self.cadute:
            raise self.errore
        return RispostaFinta()

    def create(self, **_kw):
        self.diagnosi += 1
        return RispostaFinta()


print("— la rete regge —")
c = ClienteFinto(cadute=1)
r = B._scelta_con_rete(c, model="m", system="s", user="u", attesa=0)
check("una caduta e la seconda volta passa", r is not None and c.chiamate == 2)

c = ClienteFinto(cadute=2)
r = B._scelta_con_rete(c, model="m", system="s", user="u", attesa=0)
check("due cadute e la terza passa", r is not None and c.chiamate == 3)

print("\n— ma non nasconde un guasto vero —")
c = ClienteFinto(cadute=99)
caduto = False
try:
    B._scelta_con_rete(c, model="m", system="s", user="u", attesa=0)
except ValueError:
    caduto = True
check("se cadono tutti i tentativi, rilancia", caduto)
check(f"e i tentativi sono stati 3, non infiniti ({c.chiamate})",
      c.chiamate == 3)
# Una corsa che fallisce in silenzio sembra una corsa riuscita a vuoto, e
# il controllo del mattino la riferirebbe come «nessun video nuovo».
check("non ritorna None di nascosto",
      "raise ultimo" in inspect.getsource(B._scelta_con_rete))

print("\n— e ogni caduta lascia il numero che spiega perche —")
c = ClienteFinto(cadute=1)
B._scelta_con_rete(c, model="m", system="s", user="u", attesa=0)
check("a ogni caduta si chiede stop_reason senza schema",
      c.diagnosi == 1)
diag = inspect.getsource(B._perche_si_e_fermata)
check("la diagnosi stampa stop_reason", "stop_reason=" in diag)
check("e quanto era lungo il testo davvero", "caratteri" in diag)
check("e quanti token sono usciti, col tetto accanto",
      "output_tokens" in diag and "BUDGET_SCELTA" in diag)
check("usa create(), non parse(): senza schema non c'e niente da validare",
      ".create(" in diag and ".parse(" not in diag)
check("la diagnosi non puo far cadere la rete: e dentro un try",
      "except Exception" in diag)
check("e quello che spende lo segna sul conto",
      "conto.segna('scelta clip (diagnosi)'" in diag)

print("\n— e dice DOVE e finito il budget, non solo che e finito —")


class RispostaGonfia:
    """Il caso del 1/12: tetto esaurito, testo corto, il resto altrove.

    Il messaggio diceva «stop_reason=max_tokens · 291 caratteri · 16000
    token in uscita su 16000» e si contraddiceva da solo: 16000 token non
    stanno in 291 caratteri. Il budget era finito in un blocco che la riga
    non nominava, quindi la riga non serviva a niente.
    """

    def __init__(self):
        self.stop_reason = "max_tokens"
        self.usage = types.SimpleNamespace(
            input_tokens=22463, output_tokens=16000,
            model_dump=lambda: {"input_tokens": 22463,
                                "output_tokens": 16000,
                                "token_di_ragionamento": 15709,
                                "cache_read_input_tokens": 0})
        self.content = [
            types.SimpleNamespace(type="thinking", thinking="x" * 48000),
            types.SimpleNamespace(type="text", text="y" * 291),
        ]


class ClienteGonfio:
    def __init__(self):
        self.messages = self

    def create(self, **_kw):
        return RispostaGonfia()


msg = B._perche_si_e_fermata(ClienteGonfio(), model="m", system="s", user="u")
check("nomina il tipo di ogni blocco con la sua misura",
      "thinking:48000c" in msg and "text:291c" in msg)
check("riporta i conteggi di usage, anche quelli che non conoscevo",
      "15709" in msg)
check("e il testo e misurato come testo, non come tutta la risposta",
      "291 caratteri di testo" in msg)
check("stop_reason resta la prima cosa che si legge",
      msg.startswith("stop_reason=max_tokens"))
# I valori a zero non si stampano: una riga piena di zeri si smette di
# leggere, ed e lo stesso modo di nascondere le cose.
check("e gli zeri non riempiono la riga", "cache_read_input_tokens" not in msg)
# Se usage non ha model_dump, si ricade sul numero che c'e sempre.
msg2 = B._perche_si_e_fermata(ClienteFinto(cadute=0), model="m",
                              system="s", user="u")
check("senza model_dump non esplode", "stop_reason=end_turn" in msg2)

print("\n— LA SECONDA PORTA: riesce la chiamata, e vuoto il risultato —")
# Il 9/12. La risposta e tornata senza eccezione e con parsed_output a
# None: la rete non e scattata (non c'era niente da catturare) e tre righe
# dopo select_clips ha alzato un RuntimeError suo. Zero tentativi, zero
# diagnosi, 59 minuti di trascrizione buttati — nella corsa che avevo
# lanciato a mano proprio per non restare a zero Reel.
#
# Una rete che copre una porta sola non e una rete.


class RispostaVuota(RispostaFinta):
    def __init__(self):
        super().__init__()
        self.parsed_output = None
        self.stop_reason = "end_turn"


class ClienteVuoto(ClienteFinto):
    """Torna N risposte vuote (senza eccezione) e poi una buona."""

    def __init__(self, vuote):
        super().__init__(cadute=0)
        self.vuote = vuote

    def parse(self, **_kw):
        self.chiamate += 1
        return RispostaVuota() if self.chiamate <= self.vuote else RispostaFinta()


c = ClienteVuoto(vuote=1)
r = B._scelta_con_rete(c, model="m", system="s", user="u", attesa=0)
check("una risposta vuota si riprova come un'eccezione",
      r is not None and r.parsed_output is not None and c.chiamate == 2)

c = ClienteVuoto(vuote=99)
alzato = None
try:
    B._scelta_con_rete(c, model="m", system="s", user="u", attesa=0)
except Exception as e:                                    # noqa: BLE001
    alzato = e
check(f"se sono vuote tutte, rilancia ({type(alzato).__name__})",
      isinstance(alzato, B.NonParsabile))
check("e NonParsabile resta un RuntimeError, come prima",
      isinstance(alzato, RuntimeError))
check("il messaggio porta stop_reason, che e l'unico numero che c'era",
      "stop_reason=" in str(alzato))
check(f"e i tentativi sono 3, non infiniti ({c.chiamate})", c.chiamate == 3)
# I token di un giro buttato sono token pagati.
check("il giro scartato finisce sul conto",
      "conto.segna('scelta clip (scartata)'"
      in inspect.getsource(B._scelta_con_rete))

print("\n— e la diagnosi si paga UNA volta sola —")
# Misurata il 1/12: $0,51, piu della chiamata vera. Il primo guasto dice
# tutto; rifarla al secondo e al terzo giro triplica il conto e non
# aggiunge niente.
c = ClienteFinto(cadute=2)
B._scelta_con_rete(c, model="m", system="s", user="u", attesa=0)
check(f"due cadute, una diagnosi sola ({c.diagnosi})", c.diagnosi == 1)
c = ClienteFinto(cadute=99)
try:
    B._scelta_con_rete(c, model="m", system="s", user="u", attesa=0)
except Exception:                                         # noqa: BLE001
    pass
check(f"tre cadute, una diagnosi sola ({c.diagnosi})", c.diagnosi == 1)

print("\n— il tetto e stato alzato, e solo perche la misura l'ha chiesto —")
# QUESTA SEZIONE SI CHIAMAVA «il tetto NON e stato alzato» e pretendeva
# 16000. La condizione che aveva scritto da sola era: «se stop_reason dira
# max_tokens, allora quel numero avra un senso e si alzera». Il 19/12 l'ha
# detto, sulla corsa 436:
#
#     stop_reason=max_tokens · 0 caratteri di testo · 16000 token in uscita
#     su 16000 · blocchi [thinking:0c]
#
# Un blocco solo, di tipo thinking, e zero caratteri di risposta. Quindi non
# si alza a caso: si alza perche il tetto e stato raggiunto, e da chi.
check(f"alzato a 24000 ({B.BUDGET_SCELTA})", B.BUDGET_SCELTA == 24000)
rete = inspect.getsource(B._scelta_con_rete)
check("e i numeri delle corse riuscite restano scritti",
      "9.776-13.149" in rete and "3.052" in rete)
check("e c'e scritto cosa l'ha mangiato, non solo che era pieno",
      "thinking:0c" in rete and "max_tokens" in rete)
check("e resta scritto che alzare un limite mai raggiunto e ripararla a caso",
      "ripararla a caso" in rete)
# Il tetto piu alto senza sveglia piu lunga non e una riparazione: a 600
# secondi (il valore di fabbrica dell'SDK) 24.000 token rischiano di non
# starci, e il guasto da JSON troncato diventerebbe un guasto da timeout.
check(f"e la sveglia e piu lunga dei 600s di fabbrica ({B.ATTESA_SCELTA})",
      B.ATTESA_SCELTA > 600)
check("e arriva davvero alla chiamata con lo schema",
      "timeout=ATTESA_SCELTA" in rete)
check("e anche alla diagnosi",
      "timeout=ATTESA_SCELTA" in inspect.getsource(B._perche_si_e_fermata))

print("\n— la rete e davvero sulla strada principale —")
sorgente = inspect.getsource(B.select_clips)
check("select_clips passa dalla rete", "_scelta_con_rete(" in sorgente)
check("e non chiama piu parse() per conto suo",
      "client.messages.parse(" not in sorgente)
check("il controllo su refusal resta dopo", 'stop_reason == "refusal"' in sorgente)
check("e il conto si segna ancora", "conto.segna('scelta clip'" in sorgente)

print(f"\n{ok} verdi, {rotti} rotti")
sys.exit(1 if rotti else 0)
