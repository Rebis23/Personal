"""La lettura del feed ha un tetto sull'orologio, non solo sul socket.

Il 18/12 due corse sono finite «cancelled» dopo nove-dieci minuti, e nel
log si leggeva questo:

    20:22:33  📥 Stato riletto da origin/main
    20:30:55  ⚠️ Feed del canale non raggiungibile (tentativo 1/4):
              <urlopen error timed out>
    20:31:50  ##[error]The operation was canceled.

Otto minuti e ventidue secondi per il PRIMO tentativo, con `timeout=30`
scritto sopra. Non e un bug di urllib: quel numero vale per OGNI
operazione sul socket — la connessione, e poi ogni singola lettura — non
per il totale. Un server che sgocciola bytes tiene la riga aperta quanto
vuole senza mai superare i 30 secondi fra un pezzo e l'altro.

E dietro quel tentativo ce n'erano altri tre, con attese di 20, 60 e 120
secondi: nel caso peggiore un quarto d'ora di runner fermo su un feed RSS.

Il tetto misura il TOTALE: scaduto, si smette di riprovare e si va avanti.
Il chiamante sa gia cosa fare con un feed vuoto, e per i video d'archivio
c'e comunque il catalogo letto da yt-dlp.

    python prove/feed.py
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
from src import yt                                             # noqa: E402

ok = rotti = 0


def check(nome, cond, dettaglio=""):
    global ok, rotti
    if cond:
        print(f"  ok   {nome}")
        ok += 1
    else:
        print(f"  ROTTO {nome}  {dettaglio}")
        rotti += 1


def prova_feed(durata_tentativo: float, quanti_falliscono: int = 99):
    """Lancia fetch_recent_videos con un orologio finto e una rete finta.

    Torna (tentativi fatti, secondi finti consumati). Niente rete e niente
    attese vere: si manipola il tempo, cosi la prova dura un istante e
    misura quello che in produzione misura l'orologio del runner.
    """
    stato = {"chiamate": 0}
    orologio = [0.0]
    vero_urlopen, vero_time = yt.urlopen, yt.time

    def finto_urlopen(req, timeout=None):
        stato["chiamate"] += 1
        orologio[0] += durata_tentativo
        if stato["chiamate"] <= quanti_falliscono:
            raise TimeoutError("timed out")
        raise RuntimeError("non dovrebbe arrivare qui in questa prova")

    yt.urlopen = finto_urlopen
    yt.time = types.SimpleNamespace(
        monotonic=lambda: orologio[0],
        sleep=lambda s: orologio.__setitem__(0, orologio[0] + s))
    try:
        esito = yt.fetch_recent_videos("UCtest")
    finally:
        yt.urlopen, yt.time = vero_urlopen, vero_time
    return esito, stato["chiamate"], orologio[0]


print("— il caso del 18/12: un tentativo che dura otto minuti —")
esito, tentativi, speso = prova_feed(durata_tentativo=502.0)
check(f"si ferma dopo UN tentativo (ne ha fatti {tentativi})", tentativi == 1)
check("e torna una lista vuota, che il chiamante sa gestire", esito == [])
# Prima: 4 tentativi e 200 secondi di attese sopra agli otto minuti.
check(f"senza aspettare altro ({speso:.0f}s finti in tutto)", speso < 600)

print("\n— ma un intoppo breve si riprova come prima —")
esito, tentativi, speso = prova_feed(durata_tentativo=2.0)
check(f"quattro tentativi, come da sempre (ne ha fatti {tentativi})",
      tentativi == 4)
check("e le attese ci sono state", speso > 20)
check(f"restando dentro il tetto di {yt.TETTO_FEED:.0f}s "
      f"({speso:.0f}s finti)", speso <= yt.TETTO_FEED + 2.0)

print("\n— il tetto e un numero solo, scritto in un posto solo —")
sorgente = (RADICE / "src" / "yt.py").read_text(encoding="utf-8")
check("si chiama TETTO_FEED e sta in cima alla funzione",
      "TETTO_FEED = " in sorgente)
check("il messaggio dice quanto resta, se no non si capisce perche smette",
      "restano {max(0, resta):.0f}s del tetto" in sorgente)
check("e l'attesa non puo sforare il tetto",
      "min(attese[attempt - 1], max(0.0, resta))" in sorgente)

print("\n— e il messaggio non fa credere piu di quello che il tetto fa —")
# Il 20/12 la riga «Tetto di 90s sul feed esaurito» e comparsa alle 23:18:38
# per una lettura cominciata alle 23:10:38: otto minuti. Il tetto governa i
# TENTATIVI, non la lettura gia partita — `timeout=30` vale per ogni
# operazione sul socket, non per il totale — e finche e cosi il log deve
# dirlo, se no quella riga e un indizio falso come tutti gli altri.
check("il tentativo si cronometra e si stampa",
      "il tentativo e durato {durata:.0f}s" in sorgente
      and "partito = time.monotonic()" in sorgente)
check("e la riga dice che il tetto e sui tentativi",
      "sui TENTATIVI" in sorgente
      and "interrompe una lettura gia partita" in sorgente)
check("e sta scritto che per interromperla davvero servirebbe altro",
      "abbandonare la lettura da fuori" in sorgente)

print(f"\n{ok} verdi, {rotti} rotti")
sys.exit(1 if rotti else 0)
