"""Un hashtag non ha spazi dentro.

Il 2/12, sulla clip «Lavori per 3 euro l'ora? Scappa», la caption e uscita
cosi:

    #lavoro #stipendi #sudit alia #consapevolezza #coraggio ...

Il modello aveva proposto un tag con uno spazio in mezzo e nessuno glielo
ha tolto: `tag = t.strip().lstrip("#")` ripuliva solo il cancelletto
davanti. Instagram rompe il tag al primo spazio, quindi su quel Reel sono
usciti un hashtag che non esiste (#sudit) e una parola sciolta in mezzo
agli altri — su un profilo personale si vede, e sembra scritto male.

Una riga su 19 di hashtag salvate aveva il difetto. Poche, ma e un
controllo che costa niente e chiude la cosa per sempre: il modello puo
riproporre uno spazio domani.

    python prove/hashtag.py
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
from src import main as M

ok = rotti = 0


def check(nome, cond):
    global ok, rotti
    if cond:
        print(f"  ok   {nome}")
        ok += 1
    else:
        print(f"  ROTTO {nome}")
        rotti += 1


class PickFinto:
    def __init__(self, hashtags):
        self.caption = "Prima riga della caption."
        self.hashtags = hashtags


def tags(elenco, fissi=""):
    cfg = {"instagram": {"default_hashtags": fissi, "caption_footer": ""}}
    testo = M._build_caption(PickFinto(elenco), cfg)
    riga = [r for r in testo.splitlines() if r.startswith("#")]
    return riga[0].split() if riga else []


print("— il caso del 2/12 —")
fuori = tags(["lavoro", "stipendi", "sudit alia", "consapevolezza"])
check(f"lo spazio dentro il tag sparisce ({' '.join(fuori)})",
      "#suditalia" in fuori)
check("e non resta nessuna parola sciolta",
      all(t.startswith("#") for t in fuori))
check("gli altri tag non si toccano",
      fuori[:2] == ["#lavoro", "#stipendi"])

print("\n— e nemmeno gli altri caratteri che Instagram non prende —")
check("il trattino", tags(["crescita-personale"]) == ["#crescitapersonale"])
check("il punto", tags(["social.media"]) == ["#socialmedia"])
check("l'apostrofo", tags(["l'ora"]) == ["#lora"])
check("il cancelletto in mezzo", tags(["ciao#mondo"]) == ["#ciaomondo"])

print("\n— ma gli accenti restano: sono tag veri —")
check("#perché resta #perché", tags(["perché"]) == ["#perché"])
check("#città resta #città", tags(["città"]) == ["#città"])
check("e l'underscore si tiene", tags(["crescita_personale"])
      == ["#crescita_personale"])
check("e i numeri", tags(["2026"]) == ["#2026"])

print("\n— quello che funzionava prima funziona ancora —")
check("il cancelletto davanti non si duplica",
      tags(["#lavoro"]) == ["#lavoro"])
check("i doppioni restano fuori, senza badare alle maiuscole",
      tags(["Lavoro", "lavoro", "LAVORO"]) == ["#Lavoro"])
check("l'ordine e quello di arrivo",
      tags(["uno", "due", "tre"]) == ["#uno", "#due", "#tre"])
check("i fissi di config si aggiungono in coda",
      tags(["uno"], fissi="#due #tre") == ["#uno", "#due", "#tre"])
# Un tag che resta vuoto dopo la pulizia non deve uscire come «#».
check("un tag di sola punteggiatura non diventa un cancelletto nudo",
      tags(["uno", "...", "due"]) == ["#uno", "#due"])
check("e una lista vuota non lascia una riga vuota", tags([]) == [])

print(f"\n{ok} verdi, {rotti} rotti")
sys.exit(1 if rotti else 0)
