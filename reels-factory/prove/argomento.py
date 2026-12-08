"""Il banner deve nominare l'argomento — ma senza bocciare chi lo nomina.

La regola e nata il 6/09, dallo screenshot di Lorenzo: un Reel sulla
religione uscito col titolo «Zanzara che depone le uova negli occhi». La
zanzara nel video c'e davvero, ma chi scorre legge il titolo e non capisce
di cosa si parla.

Il 17/09 la stessa regola ha bocciato SEI banner su sei, e almeno due
ingiustamente:

    «Niente ti farebbe cambiare idea? E ego»  — la clip parlava di «l'ego
    nei dibattiti». La stessa identica parola, respinta da un apostrofo.

    «Vannacci o corteo LGBT? Sei un tifoso»   — la clip parlava di «pensare
    per tifoserie». Stessa radice, respinta perche «tifoso» ha sei lettere e
    restava intera mentre «tifoserie» ne ha nove e veniva tagliata a
    «tifose».

Una guardia che boccia chi e in regola costringe a riscrivere banner che
andavano bene, e ogni riscrittura e un'altra occasione di perdere la clip.
Quel giorno il video ne ha rese tre invece di sei.

Questa prova tiene insieme le due cose: i banner fuori tema restano fuori,
quelli in tema passano.

    python prove/argomento.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.aggancio import nomina_argomento, _radice          # noqa: E402

verdi = rotti = 0


def prova(nome, condizione, dettaglio=""):
    global verdi, rotti
    if condizione:
        verdi += 1
        print(f"  OK     {nome}")
    else:
        rotti += 1
        print(f"  ROTTO  {nome}  {dettaglio}")


# --- Devono PASSARE: il banner nomina davvero l'argomento --------------
IN_TEMA = [
    # I due casi veri del 17/09, bocciati per un apostrofo e per un taglio.
    ("Niente ti farebbe cambiare idea? È ego", "l'ego nei dibattiti"),
    ("Vannacci o corteo LGBT? Sei un tifoso", "pensare per tifoserie"),
    # Parenti vere, che devono combaciare.
    ("Il porno ti rimpicciolisce il cervello", "la pornografia"),
    ("Cervello si sviluppa fino a 25 anni", "lo sviluppo del cervello"),
    ("Giudichi le persone da quello che dicono?", "giudicare le persone"),
    ("La Bibbia prova che Dio esiste?", "la Bibbia"),
    ("La preghiera funziona anche senza Dio", "la preghiera"),
    # L'articolo elidato non deve contare, da nessuna delle due parti.
    ("Quanto conta l'allenamento?", "allenamento"),
    ("Parliamo di ego", "dell'ego"),
]
for hook, arg in IN_TEMA:
    prova(f"passa «{hook[:44]}»", nomina_argomento(hook, arg),
          f"argomento «{arg}»")

print()
# --- Devono essere BOCCIATI: il banner parla d'altro --------------------
FUORI_TEMA = [
    # Quello da cui e nata la regola.
    ("Zanzara che depone le uova negli occhi", "Dio e il male sugli animali"),
    ("Il 99% delle persone ha torto", "seguire la massa"),
    ("Se ti amasse, ti tratterebbe meglio", "giudicare le persone"),
    ("La fatica non cambia mai. Cambi tu", "fare cose difficili"),
    # INPS e l'ente della pensione, ma il codice non puo saperlo: e un
    # limite dichiarato, non un guasto. Se un giorno passasse, vorrebbe
    # dire che le radici sono diventate troppo corte.
    ("L'INPS è uno schema Ponzi", "tasse e pensione"),
]
for hook, arg in FUORI_TEMA:
    prova(f"boccia «{hook[:44]}»", not nomina_argomento(hook, arg),
          f"argomento «{arg}»")

print()
# --- Il taglio dev'essere simmetrico -----------------------------------
prova("due parenti danno la stessa radice, comunque siano lunghe",
      _radice("tifoso") == _radice("tifoserie") == _radice("tifoseria"),
      f"{_radice('tifoso')} / {_radice('tifoserie')} / {_radice('tifoseria')}")
prova("l'articolo elidato sparisce", _radice("l'ego") == _radice("ego") == "ego",
      f"{_radice(chr(108)+chr(39)+'ego')!r}")
prova("ma un apostrofo che non e un articolo non taglia la parola",
      _radice("po'") == "po", repr(_radice("po'")))
prova("parole diverse restano diverse",
      _radice("pensione") != _radice("pensare"),
      f"{_radice('pensione')} / {_radice('pensare')}")
prova("un argomento vuoto non boccia niente",
      nomina_argomento("Qualunque cosa", ""))

print("\n— L'ARGOMENTO ASTRATTO BOCCIA TUTTI: il caso dell'8/12 —")
# Sei clip dal video «E se il tuo Obiettivo non Fosse quello Giusto?», e
# cinque banner bocciati di fila. Non per colpa dei banner: per colpa di
# cosa c'era scritto accanto. Il modello aveva riassunto quelle clip con
# astrazioni, e fra un'astrazione e un banner concreto non c'e mai una
# parola in comune.
#
# Quattro di quelle clip sono state buttate (banner bocciato + riscrittura
# caduta). Resa del video: 1 clip su 6, la piu bassa misurata.
#
# Il 17/09 era successo lo stesso con tre clip su sei, e allora la causa
# era un'altra: _radice tagliava male. Qui nessuna radice puo aiutare —
# «monopoli» e «strategia» sono parole diverse e basta. Si ripara dove
# nasce: chiedendo un argomento fatto di parole che nella clip si sentono.
ASTRATTI = [
    ("Al Monopoli vince chi compra tutto subito", "la strategia di vita"),
    ("Per Peterson Dio non è il vecchio barbuto", "il valore fondamentale"),
    ("Buddha e gli stoici dicevano la stessa cosa", "seguire il proprio genio"),
]
for hook, astratto in ASTRATTI:
    prova(f"con «{astratto}» il banner cade",
          not nomina_argomento(hook, astratto),
          "e questo e il guasto, non il comportamento voluto")
# Lo stesso banner, con un argomento fatto di parole che nella clip si
# sentono, passa: la differenza non e il banner, e il riassunto.
CONCRETI = [
    ("Al Monopoli vince chi compra tutto subito", "il Monopoli come metafora"),
    ("Per Peterson Dio non è il vecchio barbuto", "Dio secondo Peterson"),
    ("Buddha e gli stoici dicevano la stessa cosa", "Buddha e gli stoici"),
]
for hook, concreto in CONCRETI:
    prova(f"con «{concreto}» lo stesso banner passa",
          nomina_argomento(hook, concreto))

print("\n— ma la regola della zanzara NON si tocca —")
# Il motivo per cui questo controllo esiste. Un argomento concreto non deve
# diventare un passaporto per il banner che nomina l'esempio invece del
# tema: fra «zanzara» e «Dio» non c'e parola in comune, e non ci deve
# essere. Per questo il guasto si ripara nel prompt dell'argomento e non
# allentando il confronto.
prova("«Zanzara che depone le uova negli occhi» resta fuori",
      not nomina_argomento("Zanzara che depone le uova negli occhi",
                           "la fede in Dio"))
prova("e l'aggancio che Lorenzo voleva passa",
      nomina_argomento("Perché Dio permette il male sugli animali?",
                       "la fede in Dio"))

print("\n— e la richiesta sta scritta nel campo che il modello legge —")
CERVELLO = (Path(__file__).resolve().parent.parent / "src" / "brain.py").read_text(encoding="utf-8")
prova("il campo argomento chiede parole che si sentono nella clip",
      "USA PAROLE CHE NELLA CLIP SI SENTONO DAVVERO" in CERVELLO)
prova("con l'esempio sbagliato accanto, cosi si riconosce",
      "NON 'la strategia di vita'" in CERVELLO)

print(f"\n  {verdi} verdi, {rotti} rotti")
sys.exit(1 if rotti else 0)
