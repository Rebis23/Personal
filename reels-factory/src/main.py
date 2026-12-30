"""Orchestratore Reels Factory.

Comandi:
  python -m src.main ingest   → controlla nuovi video, taglia le clip, le mette in coda
  python -m src.main publish  → pubblica su Instagram la prossima clip in coda
  python -m src.main status   → riepilogo dello stato

Eseguito da GitHub Actions (vedi .github/workflows/reels-*.yml), ma funziona
anche in locale se hai ffmpeg, yt-dlp e le variabili d'ambiente configurate.
"""

import hashlib
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import requests
import yaml

from . import aggancio, apify, brain, chiusura, conto, immagini, shorts, scuola, clipcafe, drive, instagram, moviesource, musica, prestazioni, remotion_render, ritmo_giorno, sentinella, state as state_mod, storage, subtitles, transcribe, transcript, tunnel, video, yt

ROOT = Path(__file__).resolve().parent.parent
WORKDIR = ROOT / "work"
FONTS_DIR = ROOT / "assets" / "fonts"
AUDIO_DIR = ROOT / "assets" / "audio"
MAX_VIDEOS_PER_RUN = 1  # limita la durata di ogni esecuzione


def load_config() -> dict:
    with open(ROOT / "config.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def _dry_run() -> bool:
    return os.environ.get("DRY_RUN", "").lower() in ("1", "true", "yes")


# ----------------------------------------------------------------- INGEST ---

def cmd_ingest() -> int:
    cfg = load_config()
    st = state_mod.load_state()
    channel_id = cfg["youtube"]["channel_id"]
    if not channel_id or channel_id.startswith("INSERISCI"):
        print("❌ config.yaml: youtube.channel_id non configurato")
        return 1

    # Il cervello si interroga PRIMA di spendere. Lo scarico costa Apify e
    # la trascrizione costa ElevenLabs: il 25 e il 26/09 sei corse hanno
    # pagato tutte e due per poi morire sul credito Anthropic a zero, sempre
    # allo stesso punto, sette minuti dopo. La domanda che si fa qui costa
    # un token e la risposta arriva in un secondo.
    #
    # Ma non si fa due volte, e soprattutto non si fa da dentro il tunnel.
    # Il 12/10 alle 15:07 la corsa e morta cosi:
    #
    #     Tunnel su, esco da            ← l'IP d'uscita era VUOTO
    #     ❌ Il cervello non risponde: Request timed out
    #
    # Il tunnel WARP serve solo a scaricare da YouTube, e quando parte male
    # si porta dietro anche questa domanda, che con YouTube non c'entra
    # niente: la corsa muore su Anthropic con una chiave perfettamente
    # viva. Adesso il workflow la fa prima di alzare il tunnel e lo dice
    # qui con CERVELLO_PROVATO; chi lancia a mano la fa comunque.
    if os.environ.get("CERVELLO_PROVATO") == "1":
        print("🧠 Cervello gia provato prima del tunnel")
    else:
        vivo, guasto = brain.cervello_pronto(cfg["claude"]["model"])
        if not vivo:
            print(f"❌ Il cervello non risponde: {guasto}")
            print(f"::error::Ingest fermo prima di spendere — {guasto}")
            return 1

    print(f"🔎 Controllo feed del canale {channel_id}...")
    videos = yt.fetch_recent_videos(channel_id)
    print(f"   {len(videos)} video nel feed")

    archive_pick = None
    max_age_h = cfg["youtube"]["max_age_days"] * 24
    # I Reel che carichiamo noi su Shorts finiscono nel feed del canale
    # come video nuovi. Vanno tolti PRIMA di contare i candidati: se
    # restano dentro, la lista non e mai vuota e l'archivio non viene mai
    # interrogato — la fabbrica passa le giornate a scartare se stessa.
    candidates = [
        v for v in videos
        if not state_mod.da_saltare(st, v["video_id"])
        and yt.video_age_hours(v["published"]) <= max_age_h
    ]
    if not candidates:
        v = _archive_candidate(videos, cfg, st)
        if v is None:
            print("✅ Nessun nuovo video da processare")
            return 0
        print(f"📚 Nessun video nuovo: pesco dall'archivio → {v['title']}")
        candidates = [v]
        archive_pick = v["video_id"]

    processed_count = 0
    non_scaricati: list[str] = []
    for v in candidates:
        if processed_count >= MAX_VIDEOS_PER_RUN:
            print("⏭️ Limite video per esecuzione raggiunto, il resto alla prossima")
            break
        ok = _process_video(v, cfg, st)
        if ok:
            processed_count += 1
            # Il video d'archivio si considera speso solo ora: se il download
            # era fallito, alla prossima esecuzione si riprova
            if archive_pick == v["video_id"]:
                st.setdefault("archive_done", []).append(archive_pick)
                st["last_archive_at"] = state_mod.now_iso()
        else:
            non_scaricati.append(v["video_id"])
        state_mod.save_state(st)

    # UNA CORSA CHE NON HA POTUTO SCARICARE NIENTE NON E' UNA CORSA RIUSCITA.
    #
    # Il 30/12 alle 01:13 tutte e tre le vie di scarico erano chiuse insieme:
    # yt-dlp coi cookie («The provided YouTube account cookies are no longer
    # valid»), Apify con 401 su tutti e quattro gli actor, Drive non
    # configurato. Il video c'era, la fabbrica non ha potuto prenderlo, e la
    # corsa e finita VERDE — perche qui si tornava 0 comunque.
    #
    # Una corsa verde che non ha fatto il suo lavoro e lo stesso difetto del
    # messaggio che mente: nell'elenco delle Azioni non si distingue dalla
    # notte in cui non c'era niente da fare, e me ne sono accorto solo perche
    # leggo i log uno per uno ogni mattina. Rossa, invece, GitHub la manda a
    # Lorenzo da sola.
    #
    # Si distingue con cura, perche le tre cose sono diverse:
    #   nessun video da processare        → 0, non c'era niente da fare
    #   video processato (anche 0 clip)   → 0, il lavoro e stato fatto
    #   nessun video scaricabile          → 1, la fabbrica e ferma
    # _process_video() torna False SOLO quando il download fallisce: quando
    # la trascrizione e scarna o nessuna clip passa i controlli torna True,
    # perche li il lavoro e stato fatto e il risultato e zero clip.
    if non_scaricati and processed_count == 0:
        print(f"⛔ Nessuno dei {len(non_scaricati)} video candidati si e "
              f"potuto scaricare: la fabbrica e ferma finche non si sblocca "
              f"una delle vie (cookie YouTube, APIFY_TOKEN, YT_PROXY o la "
              f"cartella Drive)")
        return 1
    return 0


def _batch_force() -> bool:
    """BATCH_FORCE_ARCHIVE=1 ignora l'attesa fra un video d'archivio e l'altro
    e la soglia sulla coda. Serve alle infornate lanciate a mano; le esecuzioni
    programmate non lo impostano mai, quindi la cadenza normale resta intatta."""
    return os.environ.get("BATCH_FORCE_ARCHIVE", "").strip() == "1"


def _archive_candidate(videos: list[dict], cfg: dict, st: dict) -> dict | None:
    """Quando non escono video nuovi, ripesca dai video passati del canale.

    Vincoli: al massimo `max_videos` video d'archivio in tutto, uno solo ogni
    `min_days_between` giorni, e solo se la coda si sta svuotando — così
    l'archivio riempie i buchi senza inondare il profilo.
    """
    arc = cfg.get("archive", {})
    if not arc.get("enabled"):
        return None

    forza = _batch_force()

    if not forza and len(st.get("queue", [])) > arc.get("queue_below", 1):
        return None

    done = len(st.get("archive_done", []))
    if done >= arc.get("max_videos", 5):
        return None

    # L'ATTESA SI CONTA IN GIORNI DI CALENDARIO, NON IN ORE. Contarla in ore
    # faceva slittare il cancello di tutta la durata della lavorazione piu il
    # ritardo con cui GitHub consegna i turni, e il cancello girava intorno
    # all'orologio. Misurato sugli ultimi dodici video:
    #
    #     26/11 16:57 · 28/11 00:31 · 29/11 23:53 · 01/12 07:19 · 02/12 15:02
    #     03/12 18:18 · 05/12 00:14 · 07/12 02:18 · 08/12 07:08 · 10/12 10:44
    #     11/12 23:34 · 13/12 06:32
    #
    # I turni di ingest sono tre (06:00, 16:00, 20:00 UTC). Quando il
    # cancello si apriva alle 07:08, il turno delle 06:00 del giorno dopo
    # arrivava 68 minuti troppo presto e bisognava aspettare quello delle
    # 16:00: il video saltava un giro intero. Succede di continuo — sei
    # volte su dodici il salto fra un video e l'altro e stato di DUE giorni
    # invece di uno, e la cadenza vera e uscita 1,55 giorni per video.
    #
    # A 2,5 clip per video fanno 1,6 clip al giorno contro 2 consumate: la
    # coda non poteva che svuotarsi, ed e il motivo dei giorni a zero del
    # 27/11, 6/12 e 9/12.
    #
    # Confrontando le DATE l'intento resta lo stesso — «minimo di giorni fra
    # una lavorazione e la successiva» — ma il cancello si apre a mezzanotte
    # e il primo turno del mattino lo trova aperto.
    last = st.get("last_archive_at")
    if last and not forza:
        try:
            quando = datetime.fromisoformat(last.replace("Z", "+00:00"))
            passati = (datetime.now(timezone.utc).date() - quando.date()).days
        except ValueError:
            passati = 10 ** 9
        if passati < arc.get("min_days_between", 7):
            manca = arc.get("min_days_between", 7) - passati
            print(f"📚 Archivio: prossimo video fra {manca} "
                  f"giorno{'i' if manca > 1 else ''} "
                  f"(ultimo: {last[:10]})")
            return None

    # Il più recente tra quelli mai processati (i vecchi vengono dopo i nuovi).
    # NON viene segnato qui: si registra solo a lavoro riuscito, altrimenti un
    # download fallito brucerebbe il video e farebbe partire l'attesa di giorni
    done_ids = set(st.get("archive_done", []))

    # IL FEED RSS SI FERMA A QUINDICI. Per i video nuovi va benissimo — uno
    # appena uscito e sempre fra i primi quindici — ma per l'archivio no:
    # il 25/09, facendo i conti a due Reel al giorno, e venuto fuori che la
    # fabbrica si credeva sei video di riserva mentre il canale ne ha molti
    # di piu. Sedici giorni di autonomia invece di mesi, per un limite che
    # nessuno aveva scelto. Qui si chiede l'elenco vero; se non arriva si
    # torna ai quindici del feed, che e comunque meglio di niente.
    catalogo = yt.fetch_intero_catalogo(cfg["youtube"]["channel_id"]) or videos

    minimo = cfg["youtube"].get("min_duration_seconds", 180)
    for v in catalogo:
        if state_mod.da_saltare(st, v["video_id"]) or v["video_id"] in done_ids:
            continue
        # Gli Short del canale non si ritagliano: sono gia corti, e la
        # durata arriva insieme all'elenco quando viene dal catalogo.
        if 0 < v.get("durata", 0) < minimo:
            continue
        return v
    return None


def _mark(st: dict, v: dict, status: str, clips: list | None = None) -> None:
    voce = {
        "video_id": v["video_id"],
        "title": v["title"],
        "status": status,
        "processed_at": state_mod.now_iso(),
        "clips": clips or [],
    }
    # Si sostituisce invece di accodare: un video segnato "da_rifare" viene
    # rilavorato, e senza questo si ritroverebbe due volte nell'elenco con
    # due esiti diversi.
    for i, vecchia in enumerate(st["processed_videos"]):
        if vecchia["video_id"] == v["video_id"]:
            st["processed_videos"][i] = voce
            return
    st["processed_videos"].append(voce)


def _process_video(v: dict, cfg: dict, st: dict) -> bool:
    """Ritorna True se il video è stato processato (in qualsiasi esito definitivo)."""
    # Un video, un conto: i token di questa lavorazione e non di
    # quella prima. Vedi conto.py per il perche.
    conto.azzera()
    vid = v["video_id"]
    print(f"\n🎬 Video: {v['title']} ({vid})")

    # Durata: prima la via gratuita (yt-dlp, funziona se YouTube non blocca),
    # poi Apify come fallback affidabile
    info = yt.get_video_info(vid)
    duration = (info or {}).get("duration") or apify.get_duration(vid) or 0
    # Con durata ignota si prosegue comunque: se c'è un file (es. da Drive)
    # il video è certamente uno vero, non uno Short
    if 0 < duration < cfg["youtube"]["min_duration_seconds"]:
        print(f"   ⏭️ Troppo corto ({duration}s): probabilmente uno Short, salto")
        _mark(st, v, "skipped_short")
        return True

    # I VIDEO MOLTO LUNGHI RISCHIANO IL MURO DEI 150 MINUTI.
    #
    # L'avviso e nato il 28/09 per un altro motivo: con Scribe a pagamento, un
    # video da 79 minuti costava 26.000 crediti, un quinto della quota
    # mensile in un colpo. Quel motivo e scaduto il 28/09 stesso — la
    # trascrizione e tornata in casa con Whisper grande e non costa piu
    # niente in denaro.
    #
    # Il rischio pero non e sparito, ha cambiato valuta: adesso si paga in
    # tempo, e il tempo ha un tetto — timeout-minutes: 150 nel workflow. Una
    # corsa tagliata a meta lascia le clip su R2 e la coda non salvata.
    #
    # IL FATTORE E MISURATO, non sommato a pezzi. La prima versione di questo
    # avviso stimava trascrizione + montaggio e dava ~2x la durata del video:
    # ottimista, perche lasciava fuori lo scarico da Apify (5-7 minuti), le
    # chiamate al modello e la ricerca delle foto. La corsa vera del 28/09 e
    # durata 52 minuti per un video da ~13: QUATTRO volte. Una stima
    # ottimista dentro un avviso e peggio di nessun avviso, perche fa
    # sembrare sicuro cio che non lo e.
    #
    # A 4x, il tetto di 150 minuti si raggiunge intorno ai 37 minuti di
    # video. L'archivio di Lorenzo ne ha parecchi oltre: la piu lunga, «Come
    # trovare LA TUA Passione», dura 79 minuti e stimerebbe cinque ore.
    #
    # Non si salta: si avvisa. Un video lungo puo valere la pena, e il tetto
    # non e una legge di natura — ma se la corsa si interrompe, nel log ci
    # sara scritto che lo sapevamo prima di cominciare, invece di farlo
    # dedurre da un traceback.
    FATTORE = 4.0                       # misurato: 52 min di corsa / 13 di video
    TETTO_CORSA = 150
    lungo = int(cfg["youtube"].get("avvisa_oltre_minuti", 40)) * 60
    if duration > lungo:
        minuti = duration / 60
        stima = minuti * FATTORE
        print(f"   ⏳ Video lungo: {minuti:.0f} minuti. Stima {stima:.0f} min "
              f"di lavorazione (fattore {FATTORE:.0f}x misurato il 28/09); "
              f"il tetto della corsa e {TETTO_CORSA}.")
        if stima > TETTO_CORSA:
            print(f"::warning::Video da {minuti:.0f} minuti: stimati "
                  f"{stima:.0f} min di lavorazione contro un tetto di "
                  f"{TETTO_CORSA}. Se la corsa si interrompe, e per questo.")

    # Download del video, a cascata: yt-dlp gratis → Apify → cartella Google
    # Drive (il file master caricato dal team: la via che funziona sempre)
    vdir = WORKDIR / vid
    drive_file_id = None
    source = yt.download_video(vid, vdir)
    if source is None:
        source = apify.download_video(vid, vdir, quality=cfg["apify"]["video_quality"])
    if source is None and drive.is_configured():
        used = st.get("used_drive_files", [])
        f = drive.find_new_file(used, video_id=vid, titolo=v["title"])
        if f is not None:
            print(f"  📁 Uso il file da Google Drive: {f['name']}")
            source = drive.download_file(f["id"], vdir / f"{vid}.mp4")
            drive_file_id = f["id"]
        else:
            print("  📁 Nessun nuovo file nella cartella Drive")
    if source is None:
        # Il messaggio deve dire la verita su COSA manca. Prima diceva
        # "carica il file nella cartella Drive": ma il 30/08 si e scoperto che
        # GDRIVE_API_KEY e GDRIVE_FOLDER_ID sono vuoti, cioe quella cartella
        # non esiste. Mandare qualcuno a caricare un file in una cartella
        # inesistente e peggio che non dire niente.
        print("   ⛔ Download impossibile: nessuna delle vie e disponibile.")
        print("      · yt-dlp: YouTube blocca l'IP del runner "
              "(\"Sign in to confirm you're not a bot\")"
              + ("" if os.environ.get("YT_COOKIES", "").strip()
                 else " — e YT_COOKIES non e impostato"))
        print("      · Apify: 403 su tutti gli actor"
              + ("" if os.environ.get("APIFY_TOKEN", "").strip()
                 else " — e APIFY_TOKEN non e impostato"))
        if drive.is_configured():
            print("      · Drive: cartella configurata ma nessun file nuovo "
                  "abbinabile a questo video")
        else:
            print("      · Drive: NON configurato (mancano GDRIVE_API_KEY e "
                  "GDRIVE_FOLDER_ID), quindi non c'e nessuna cartella dove "
                  "caricare il file")
        if not os.environ.get("YT_PROXY", "").strip():
            print("      Sblocco piu solido: un proxy residenziale in "
                  "YT_PROXY — vale sia per lo scarico sia per la ricerca.")
        return False
    if drive_file_id:
        st.setdefault("used_drive_files", []).append(drive_file_id)

    # QUI FINISCE IL BISOGNO DEL TUNNEL. Da adesso in poi non si parla piu
    # con YouTube: si trascrive, si monta, si carica su R2, si salva su
    # GitHub. Tenere ancora il traffico dentro Cloudflare non serve a
    # niente e rischia soltanto — e' cosi che il runner e stato isolato
    # quattro volte in due giorni.
    tunnel.abbassa()

    # Trascrizione con Whisper: parola-per-parola, nessuna dipendenza dai
    # sottotitoli automatici di YouTube
    words = transcribe.transcribe_words(
        source,
        model_size=cfg["whisper"]["model"],
        scribe_model=cfg.get("trascrizione", {}).get("modello", "scribe_v2"),
    )
    if len(words) < 50:
        print("   ⏭️ Trascrizione troppo scarna, salto")
        _mark(st, v, "skipped_no_transcript")
        return True

    clip_cfg = dict(cfg["clips"])
    if os.environ.get("BATCH_CLIPS", "").strip().isdigit():
        clip_cfg["per_video"] = int(os.environ["BATCH_CLIPS"])
        print(f"   📦 Infornata: {clip_cfg['per_video']} clip da questo video")
    # Prima di scegliere, aggiorna la scheda dei risultati veri: Claude deve
    # vedere quali hook hanno fatto views su QUESTO profilo e quali sono morti.
    # Senza, sceglie al buio applicando regole generali.
    try:
        righe = prestazioni.raccogli(st["published"])
        prestazioni.scrivi_scheda(righe)
        print(f"   📊 Storico aggiornato: numeri veri di {len(righe)} Reel")
    except Exception as e:                      # noqa: BLE001
        # Instagram irraggiungibile non deve fermare la lavorazione: si
        # sceglie con la scheda di ieri, o senza.
        print(f"   ⚠️ Storico non aggiornato ({e}): uso quello precedente")

    picks = brain.select_clips(
        transcript.to_timed_text(words),
        v["title"],
        model=cfg["claude"]["model"],
        brand_context=cfg["claude"]["brand_context"],
        clips_per_video=clip_cfg["per_video"],
        min_seconds=clip_cfg["min_seconds"],
        max_seconds=clip_cfg["max_seconds"],
    )
    # Soglia dura sul punteggio. Il prompt la chiede, ma chiederla non basta:
    # meglio pubblicare tre clip forti che sei di cui due tiepide. Se un video
    # non ha momenti abbastanza buoni, e giusto che ne esca meno del massimo.
    soglia = int(clip_cfg.get("punteggio_minimo", 7))
    scartate = [p for p in picks if p.punteggi.somma < soglia]
    for p in scartate:
        print(f"   🚫 Scartata ({p.punteggi.somma}/15, sotto {soglia}): «{p.hook}»")
    picks = [p for p in picks if p.punteggi.somma >= soglia]

    if not picks:
        print("   ⚠️ Claude non ha trovato clip valide, salto")
        _mark(st, v, "no_clips_found")
        return True
    print(f"   🧠 Tenute {len(picks)} clip su {len(picks) + len(scartate)} candidate")

    sub_cfg = cfg["subtitles"]
    queued = []
    banner_usati: set[str] = set()          # niente due clip che aprono uguale
    montate: list[tuple[float, float]] = []  # niente due clip sullo stesso spezzone

    # E NIENTE DUE CLIP SULLO STESSO SPEZZONE NEMMENO FRA UNA CORSA E
    # L'ALTRA. Finora `montate` nasceva vuoto a ogni lavorazione: il
    # controllo valeva dentro la corsa e dimenticava tutto appena finita.
    # Serve adesso, il 17/10, perche Lorenzo ha detto di tenere due clip di
    # un video e rifare le altre: senza questo, la corsa nuova ripropone
    # gli stessi due momenti e sul profilo escono due Reel identici a
    # distanza di un giorno.
    #
    # I tempi si prendono da `inizio`/`fine`, che le clip portano con se da
    # oggi. Quelle piu vecchie non li hanno: allora si ritrova il loro
    # testo nel parlato, che e lo stesso mestiere di trova_nel_parlato().
    # Dove non si ritrova non si inventa niente — si dice e basta.
    for vecchia in [c for c in st.get("queue", []) + st.get("published", [])
                    if c.get("video_id") == vid]:
        if "inizio" in vecchia and "fine" in vecchia:
            montate.append((float(vecchia["inizio"]), float(vecchia["fine"])))
            continue
        testo = (vecchia.get("testo") or "").strip()
        if not testo:
            continue
        quando = aggancio.trova_nel_parlato(
            words, " ".join(testo.split()[:8]), 0.0, 1e9)
        if quando is None:
            print(f"      ⚠️ {vecchia['clip_id']} e gia uscita da questo video "
                  f"ma non so da che secondo: potrebbe essere riproposta")
            continue
        montate.append((quando, quando + float(vecchia.get("durata", 60.0))))
    if montate:
        print(f"   ↩️ {len(montate)} spezzoni di questo video sono gia Reel: "
              f"non si rifanno")
    # I NUMERI DELLE CLIP RIPARTONO DA DOVE ERANO ARRIVATI. Il nome e
    # "<video>-<n>", e finora n ripartiva da 1 a ogni lavorazione: finche
    # un video si faceva una volta sola andava bene. Dal 17/10 non e piu
    # vero — Lorenzo ha chiesto di tenere due clip di un video e rifare le
    # altre — e la corsa nuova avrebbe sfornato un "lReO_BD_fS4-2" mentre
    # in coda ce n'era gia uno diverso con lo stesso nome. Due clip con lo
    # stesso nome vuol dire che `published` e `shorts_done` scambiano
    # l'una per l'altra: un Reel che non esce perche "risulta gia uscito".
    visti = [c.get("clip_id", "") for c in
             st.get("queue", []) + st.get("published", [])]
    usati = []
    for cid in visti:
        testa, _, coda = cid.rpartition("-")
        if testa == vid and coda.isdigit():
            usati.append(int(coda))
    scarto = max(usati) if usati else 0
    if scarto:
        print(f"   🔢 Di questo video ci sono gia clip fino alla {scarto}: "
              f"le nuove partono dalla {scarto + 1}")

    for n, pick in enumerate(picks, start=1):
        clip_id = f"{vid}-{scarto + n}"
        # IL TONO, scelto da Claude clip per clip. Lorenzo, 17/10: «alcuni
        # dei video che magari sono quelli un po' più filosofici, un po' più
        # profondi [...] metteci un hook di questo tipo con una scritta
        # seria [...] un filter un pochino gray, una color correction per
        # farlo sembrare cinematic». Le clip 'serio' escono desaturate e
        # fredde, col banner bianco su nero invece della pillola.
        #
        # Sta QUI, in cima al giro, e non piu accanto a render_common: la
        # musica e la fascia di foto lo leggono prima, e la prima corsa
        # vera del 17/10 e morta su UnboundLocalError dopo 35 minuti di
        # lavoro, con le clip gia scelte. Le prove non potevano vederlo:
        # cercavano le righe nel sorgente, e le righe c'erano tutte — solo
        # nell'ordine sbagliato.
        tono = "serio" if getattr(pick, "tono", "") == "serio" else "normale"
        if tono == "serio":
            print("      🎬 Tono serio: fotografia fredda e banner su nero")
        somma = pick.punteggi.somma
        assi = str(pick.punteggi)
        print(f"   ✂️ Clip {n}: [{pick.start_seconds:.0f}s → {pick.end_seconds:.0f}s] «{pick.hook}»")
        print(f"      punteggio {somma}/15 ({assi})"
              + (f" · bersaglio: {pick.bersaglio}" if pick.bersaglio else " · nessun bersaglio"))
        start, end = transcript.snap_to_sentences(
            words, pick.start_seconds, pick.end_seconds,
            min_seconds=clip_cfg["min_seconds"], max_seconds=clip_cfg["max_seconds"],
        )

        # SI APRE SULL'AGGANCIO, NON SULLA PREMESSA. Lorenzo, 4/09: "i primi
        # secondi del video sono sbagliati, perche tu sei partito da
        # «selezionando quale comportamento mi e utile...» quando bastava
        # iniziare dicendo «pensare e roba da stupidi» e poi partire".
        #
        # Il banner si PESCA nel parlato invece di cercarlo dopo. Fino al
        # 5/09 si faceva il contrario: il modello scriveva l'aggancio,
        # accorcia() ne tagliava un pezzo e poi si andava a cercarlo nel
        # sonoro. Ma un pezzo di una frase scritta resta una frase scritta:
        # su cinque clip su cinque il log diceva "non si ritrova nel
        # parlato", ed era garantito, non sfortuna. Adesso le righe fra cui
        # scegliere sono pezzi di parlato veri, ognuno col suo secondo:
        # banner e voce non possono piu divergere, sono la stessa cosa.
        # Si offrono solo le righe dette abbastanza presto: la clip deve
        # partire da li e restare sopra la durata minima. Offrire una riga
        # detta al quarantesimo secondo di una clip da cinquanta significa
        # far scegliere qualcosa che poi non si puo usare.
        # LA RIGA D'APERTURA DEVE STARE DENTRO IL MOMENTO VOTATO.
        # snap_to_sentences puo restituire una finestra molto piu lunga del
        # tetto: quando Whisper non mette un punto per minuti interi, quella
        # che lui chiama "una frase" dura minuti, e `end` finisce centinaia
        # di secondi dopo il momento scelto. Senza questo limite la riga
        # d'apertura si va a pescare li dentro, e la clip parte da un punto
        # del video che con quello votato non c'entra niente.
        #
        # Successo l'11/09 su tre clip su sei: la 2 votata [204-265] e uscita
        # da [265-303] (zero sovrapposizione), la 3 votata [275-316] e uscita
        # da [395-470], e siccome anche la 4 e finita a 396s le due clip sono
        # uscite IDENTICHE — stesso audio, 0.78s di sfasamento, misurato.
        # Il tetto sulla durata piu sotto arrivava troppo tardi: tagliava la
        # coda di una clip che era gia partita dal punto sbagliato.
        # LA FINESTRA IN CUI CERCARE L'INIZIO. Prima si ricavava da `start`
        # e `end` gia passati da snap_to_sentences, e il 17/10 e collassata
        # a un secondo su tutte e tre le clip: «Troppo poco parlato in
        # questo tratto per scegliere un inizio», e le clip sono partite
        # dove le aveva tagliate Claude — cioe il difetto che stavo
        # riparando.
        #
        # La catena: quel video ha 0,5 segni di punteggiatura al minuto,
        # snap_to_sentences non trova frasi su cui appoggiarsi e restituisce
        # una finestra vicina al minimo, e a quel punto spostare l'inizio
        # anche di poco porterebbe la clip sotto i 20 secondi. Il calcolo
        # era giusto; il materiale su cui lo facevo no.
        #
        # Adesso la finestra si prende dal momento VOTATO, che non dipende
        # dalla punteggiatura: da un po' prima — il soggetto spesso sta
        # nella frase precedente, e la correzione n.3 di Lorenzo e
        # esattamente quella — fino a dove la clip resta sopra la durata
        # minima. La fine viene comunque ricalcolata dopo, a partire dal
        # nuovo inizio.
        PRIMA = 20.0
        apertura_da = max(0.0, pick.start_seconds - PRIMA)
        limite = max(apertura_da + 3.0,
                     pick.end_seconds - float(clip_cfg["min_seconds"]))
        # A GIUDIZIO, NON A MISURA. Lorenzo, 17/10: «parlo direttamente tu,
        # senza utilizzare software esterni». Prima qui c'era dal_parlato(),
        # che costruiva le candidate dai silenzi e dalla punteggiatura di
        # Whisper — segnali che su 34 secondi di voce vera valevano 111
        # stacchi a zero su 115 e un solo segno. Adesso si legge il parlato
        # e si sceglie la frase, con le regole e le dieci correzioni di
        # inizio.md davanti.
        detta = aggancio.scegli_inizio(
            words, apertura_da, limite,
            tema=pick.bersaglio or pick.hook,
            model=cfg["claude"]["model"],
            gia_usati=frozenset(banner_usati),
        )
        # SCARTA vuol dire che qui dentro non c'e un Reel, non che non ho
        # trovato l'inizio. Correzione n.4: «Tutto questo reel è inutile,
        # non è autoconclusivo nè sensato da solo» — quella clip non andava
        # montata, non andava spostata. Meglio due Reel buoni che sei pieni.
        if detta and detta.get("scarta"):
            # Il motivo arriva da scegli_inizio e si ripete qui, perche e
            # questa la riga che si legge quando si conta quante clip sono
            # uscite da un video: «4 scartate» senza un perche accanto non
            # dice se il filtro ha ragione.
            perche = detta.get("motivo") or ""
            print(f"   🗑️ Clip {n} scartata: nessun inizio che si regga"
                  + (f" — {perche}" if perche else ""))
            continue
        # LA FRASE DA CUI PARTIRE, NON IL BANNER. Il 5/09 avevo fatto
        # scrivere il banner con questa stessa frase pronunciata, e il 6/09
        # Lorenzo ha visto il risultato: un Reel sulla religione col titolo
        # «Zanzara che depone le uova negli occhi». La zanzara si sente
        # davvero — e l'esempio che porta il discorso — ma l'argomento e
        # Dio, e chi scorre legge il titolo, non il sottotesto.
        #
        # Erano due richieste diverse e le avevo fuse in un meccanismo solo:
        # «la clip deve partire sulla frase forte» e «il banner deve fermare
        # lo scroll». La prima si risolve nel parlato, la seconda si scrive.
        # Qui resta solo la prima: da dove parte la clip.
        if detta:
            print(f"      ▶️ La clip parte da «{detta['testo']}» "
                  f"(detto a {detta['start']:.0f}s)")
            start = transcript.inizio_pulito(words, detta["start"])
            banner_usati.add(" ".join(aggancio.parole(detta["testo"])))
        else:
            # QUI NON SI SA DA DOVE PARTE, e fino al 22/11 si pubblicava
            # lo stesso. Il 21/11 alle 17:37 e uscito su Instagram «La vita
            # e peggiorata», e nel log di quella clip c'erano queste due
            # righe una sotto l'altra:
            #
            #     ⚠️ «nell'ultimo anno, piu o meno, ho smesso, in un» non
            #        si ritrova nell'audio
            #     ▶️ Nessuna riga d'apertura scelta: la clip parte dove
            #        l'ha tagliata Claude
            #
            # Cioe: il controllo sull'inizio si e arreso, e il ramo else si
            # limitava a dirlo e tirare dritto col taglio grezzo. Era la
            # terza volta — 15/11, 20/11, 21/11 — e la prima in cui il Reel
            # e arrivato al profilo, perche il turno di pubblicazione passa
            # prima del controllo del mattino.
            #
            # Sopra, quando scegli_inizio dice SCARTA, la clip si butta: e
            # la regola di Lorenzo del 17/10, «la clip si puo anche
            # BUTTARE», ed e gia scritta in inizio.md. Qui il caso e
            # diverso — non «non c'e un inizio buono» ma «non si e riusciti
            # a trovarlo nell'audio» — e la differenza vera e fra SAPERE che
            # va male e NON SAPERE. Pubblicare un non-so come se fosse un si
            # non e una terza possibilita che qualcuno ha scelto: e solo
            # quello che il codice faceva in mancanza d'altro.
            #
            # Quindi non si monta. Il messaggio resta distinto da quello di
            # SCARTA perche i due motivi non vanno confusi leggendo il log.
            print(f"   🗑️ Clip {n} non montata: la riga d'apertura non si e "
                  f"ritrovata nell'audio, e non si pubblica una clip senza "
                  f"sapere da dove parte")
            continue

        # E DEVE ANCHE FINIRE. Lorenzo, 11/09, sul Reel uscito quella
        # mattina: "ha una conclusione sbagliata, lascia in sospeso, poi si
        # ferma improvvisamente. Dev'essere un discorso completo, finito in
        # se stesso". Quel Reel finiva su «...un dio specifico con un nome,
        # una storia, delle regole» e li si spegneva.
        #
        # Fin qui la fine la sceglieva snap_to_sentences, dove "frase" vuol
        # dire "fino alla prossima pausa di 0.75s". Una pausa e un respiro:
        # la clip finiva dove Lorenzo aveva preso fiato. Adesso il codice
        # elenca i punti in cui si puo chiudere e il modello sceglie quello
        # in cui il ragionamento e chiuso — lo stesso schema dell'apertura.
        # ANCHE LA FINE SI LEGGE. Prima qui c'era scegli_finale(), che offre
        # al modello i punti dove la voce si ferma almeno 0,28s o dove
        # Whisper mette un segno forte. Su questo materiale non esistono ne
        # gli uni ne gli altri — stacchi quasi tutti a zero, 0,6 segni al
        # minuto — e il 17/10 la clip 2 e andata a sbattere contro il tetto
        # dei 75 secondi finendo su «Il locus di controllo È».
        #
        # scegli_finale resta: su un video punteggiato bene offre punti veri
        # e costa meno. Si prova prima a leggere, e se la lettura non da
        # niente si ricade su quello.
        argomento = (getattr(pick, "argomento", "") or pick.bersaglio
                     or pick.hook)
        fine = chiusura.fine_dal_testo(
            words, start,
            argomento=argomento,
            model=cfg["claude"]["model"],
            min_seconds=float(clip_cfg["min_seconds"]),
            max_seconds=float(clip_cfg["max_seconds"]),
        )
        if fine is None:
            fine = chiusura.scegli_finale(
                words, start,
                argomento=argomento,
                model=cfg["claude"]["model"],
                min_seconds=float(clip_cfg["min_seconds"]),
                max_seconds=float(clip_cfg["max_seconds"]),
            )
        if fine is not None:
            end = fine

        # Cold open: la frase piu tagliente estratta e montata in apertura.
        # Deve stare dentro la clip e almeno 6s dopo il suo inizio, altrimenti
        # si sentirebbe due volte di fila.
        punch = None
        if clip_cfg.get("cold_open", True) and pick.punch_at_seconds > 0:
            t = pick.punch_at_seconds
            if start + 6.0 <= t <= end:
                punch = transcript.sentence_around(
                    words, t,
                    max_seconds=float(clip_cfg.get("cold_open_max_seconds", 6)),
                )
                if punch is not None:
                    # I CONTROLLI CHE IL COLD OPEN SCAVALCAVA. Era montato
                    # dopo che tutto era stato verificato, quindi non
                    # passava da nessuna parte: l'11/11 ha portato una clip
                    # a 51s col tetto a 50, il 20/11 ha messo in testa un
                    # troncone («perche il tuo cervello vede»), il 28/11 ha
                    # ripetuto una frase che si risentiva trenta secondi
                    # dopo. Tre difetti, una causa sola.
                    #
                    # Chi non passa non si usa: la clip esce senza cold
                    # open. Non si butta niente — il difetto sta nella
                    # decorazione, non nel contenuto.
                    ok, perche = transcript.cold_open_valido(
                        words, punch, start, end,
                        float(clip_cfg["max_seconds"]))
                    if not ok:
                        print(f"      ⚡ Cold open scartato: {perche}")
                        punch = None
                    else:
                        print(f"      ⚡ Cold open ({punch[1]-punch[0]:.1f}s): "
                              f"«{perche}»")
        # TETTO INVALICABILE SULLA DURATA. Il 6/09 la clip 5 e uscita di
        # 269 secondi — quattro minuti e mezzo di "Reel" — con max_seconds
        # a 75. snap_to_sentences accorcia togliendo frasi dal fondo, ma se
        # UNA frase da sola sfonda il tetto non puo togliere altro e la
        # restituisce intera: basta che Whisper sbagli un tempo e la frase
        # diventa lunga minuti. Il montaggio ci ha poi speso 34 minuti.
        #
        # Non si chiede alla funzione di stare piu attenta: si taglia qui,
        # dove la violazione e impossibile per costruzione.
        tetto = float(clip_cfg["max_seconds"])
        if end - start > tetto:
            print(f"      ✂️ Durata {end - start:.0f}s oltre il tetto di "
                  f"{tetto:.0f}s: tagliata")
            # Non a secco: si torna all'ultima parola che finisce prima del
            # tetto, altrimenti l'ultima parola resta tranciata a meta.
            end = transcript.ultima_parola_entro(words, start, start + tetto)

        # NIENTE DUE CLIP SULLO STESSO SPEZZONE DI VIDEO. Il banner gia si
        # controlla, ma due clip possono portare banner diversi e mostrare
        # lo stesso identico filmato: l'11/09 la 3 e la 4 sono uscite a
        # 0.78 secondi l'una dall'altra, stesso audio, correlazione 0.99.
        # Il testo non bastava a beccarlo perche i due banner erano diversi.
        # Qui si confrontano i tempi, che sono la cosa che conta davvero.
        gemella = next((g for g in montate
                        if aggancio.stesso_spezzone((start, end), g)), None)
        if gemella is not None:
            print(f"      👯 Stesso spezzone della clip che parte a "
                  f"{gemella[0]:.0f}s: saltata")
            continue
        montate.append((start, end))

        clip_words = transcript.words_for_clip(words, start, end, punch)
        total_len = (end - start) + ((punch[1] - punch[0]) if punch else 0.0)

        # Spezzone di film (facoltativo): se Claude l'ha proposto e almeno una
        # sorgente è configurata. Qualsiasi problema qui NON blocca la clip.
        cutaway, cut_at, cut_dur, cut_src = None, 0.0, 0.0, 0.0
        mv_cfg = cfg.get("movies", {})
        if mv_cfg.get("enabled") and pick.movie_query.strip():
            max_s = mv_cfg.get("max_seconds", 5)
            for src_name in mv_cfg.get("sources", ["clipcafe", "youtube"]):
                if src_name == "clipcafe" and clipcafe.is_configured():
                    found = clipcafe.find_clip(pick.movie_query, max_seconds=max_s)
                    if found and clipcafe.download(found, vdir / f"{clip_id}-film.mp4"):
                        cutaway = vdir / f"{clip_id}-film.mp4"
                        cut_dur = min(found["duration"], max_s)
                        break
                elif src_name == "youtube" and moviesource.is_configured():
                    found = moviesource.find_clip(pick.movie_query, vdir,
                                                  max_seconds=max_s)
                    if found:
                        cutaway = found["path"]
                        cut_dur = found["duration"]
                        cut_src = found["src_offset"]
                        break
        if cutaway is not None:
            # Dentro la clip: mai nei primi 2s (l'hook è sacro), mai oltre la fine
            offset = (punch[1] - punch[0]) if punch else 0.0
            rel = pick.movie_insert_at_seconds - start + offset
            cut_at = min(max(rel, offset + 2.0),
                         max(offset + 2.0, total_len - cut_dur - 1.0))

        # Sound design: base musicale (scelta stabile per clip) + whoosh + pop
        # sulle parole enfatizzate da Claude
        audio_cfg = cfg.get("audio", {})
        music = whoosh = pop = None
        if audio_cfg.get("music", True):
            # La base non si tira piu a sorte: Claude dice che carattere ha la
            # clip (tensione, riflessivo, spinta, racconto) e si prende la
            # traccia di quel carattere.
            #
            # Il ripiego cerca "bed-*-*.mp3", con due trattini, e non e un
            # dettaglio: prende solo le basi costruite da musica.py, di cui
            # conosciamo autore e licenza. Le tre vecchie (bed-futuristica,
            # bed-hiphop, bed-piano) hanno un solo trattino e restano fuori,
            # perche di quelle non sappiamo da dove vengano — e roba che
            # finisce su un profilo pubblico.
            mood = (getattr(pick, "mood", "") or "").strip().lower()
            # Il tono serio tira la musica verso il riflessivo, qualunque
            # carattere avesse scelto Claude: una base allegra sotto una
            # fotografia fredda si sente subito, e disfa tutto il resto.
            # Lorenzo, 17/10: «c'è una musica in trend molto seriosa e
            # minimal» — quando mi manda quella, entra qui come
            # bed-riflessivo-4 e non serve toccare il codice.
            if tono == "serio":
                mood = "riflessivo"
            beds = sorted(AUDIO_DIR.glob(f"bed-{mood}-*.mp3")) if mood else []
            if not beds:
                beds = sorted(AUDIO_DIR.glob("bed-*-*.mp3"))
                if mood:
                    print(f"   🎵 Nessuna traccia per '{mood}': uso il fondo generico")
            if beds:
                music = beds[int(hashlib.md5(clip_id.encode()).hexdigest(), 16)
                             % len(beds)]
                print(f"   🎵 Base musicale: {music.name}"
                      + (f" (carattere: {mood})" if mood else ""))
        if audio_cfg.get("whoosh_on_cutaway", True):
            wf = AUDIO_DIR / "sfx-whoosh.wav"
            whoosh = wf if wf.is_file() else None

        emph = {"".join(c for c in w.lower() if c.isalnum())
                for w in pick.emphasis_words}
        pop_times: list[float] = []
        if audio_cfg.get("pop_on_emphasis", True) and emph:
            pf = AUDIO_DIR / "sfx-pop.wav"
            if pf.is_file():
                pop = pf
                pop_times = remotion_render.emphasis_times(clip_words, emph)

        render_common = dict(
            start=start, end=end,
            punch_start=punch[0] if punch else 0.0,
            punch_end=punch[1] if punch else 0.0,
            vertical_mode=cfg["clips"]["vertical_mode"],
            cutaway=cutaway, cutaway_at=cut_at, cutaway_duration=cut_dur,
            cutaway_src_offset=cut_src,
            corner_radius=cfg["clips"].get("corner_radius", 96),
            zoom=cfg["clips"].get("zoom", 0),
            tono=tono,
            music=music,
            music_gain_db=audio_cfg.get("music_gain_db", -20),
            ducking=audio_cfg.get("ducking", True),
            whoosh=whoosh, pop=pop, pop_times=pop_times,
        )

        # La fascia di foto in cima. Le ricerche le ha scritte Claude leggendo
        # la clip; qui si scaricano da Pinterest e si fanno guardare prima di
        # metterle a schermo. Qualunque cosa vada storta, `foto` resta vuota e
        # la clip esce senza fascia: e un ornamento, non deve fermare niente.
        img_cfg = cfg["clips"].get("immagini", {})
        foto: list[Path] = []
        # NIENTE FASCIA DI FOTO SULLE CLIP SERIE. Lo Short che Lorenzo ha
        # mandato come riferimento e nero, con una riga di testo e basta:
        # tre foto di Pinterest in cima sono l'opposto del "premium come
        # una cosa importante da ascoltare". E' una mia scelta su una cosa
        # che lui non ha nominato — si disfa togliendo queste due righe.
        if tono == "serio" and img_cfg.get("attive"):
            print("      🎬 Niente fascia di foto: il tono serio vuole il nero")
        elif img_cfg.get("attive") and getattr(pick, "immagini", None):
            try:
                foto = immagini.per_clip(
                    pick.immagini,
                    quante=int(img_cfg.get("quante", 3)),
                    dove=vdir / f"{clip_id}-foto",
                    tema=pick.hook,
                    model=cfg["claude"]["model"],
                    stile=img_cfg.get("stile", ""),
                    per_ricerca=int(img_cfg.get("per_ricerca", 4)),
                )
                if foto:
                    print(f"      🖼️ Fascia: {len(foto)} foto "
                          f"({', '.join(pick.immagini[:3])})")
            except Exception as e:                      # noqa: BLE001
                print(f"      ⚠️ Fascia saltata: {e}")
                foto = []

        out_mp4 = vdir / f"{clip_id}.mp4"
        rendered = False
        if cfg["clips"].get("renderer", "remotion") == "remotion":
            try:
                base_mp4 = vdir / f"{clip_id}-base.mp4"
                video.render_clip(source, None, base_mp4, **render_common)
                pages = remotion_render.build_pages(
                    clip_words, emph,
                    words_per_screen=sub_cfg["words_per_line"],
                )
                remotion_render.render(
                    base_mp4, out_mp4,
                    pages=pages, duration=total_len,
                    font_size=sub_cfg["font_size"],
                    vertical_position=sub_cfg["vertical_position"],
                    uppercase=sub_cfg.get("uppercase", False),
                    hook_text=pick.hook if cfg["clips"].get("hook_card", True) else "",
                    hook_seconds=float(cfg["clips"].get("hook_card_seconds", 0)),
                    images=foto,
                    tono=tono,
                )
                rendered = True
            except Exception as e:  # noqa: BLE001 — il fallback ASS tiene viva la pipeline
                print(f"   ⚠️ Remotion fallito, uso il renderer classico: {e}")
        if not rendered:
            ass_file = subtitles.build_ass(
                clip_words, vdir / f"{clip_id}.ass",
                font=sub_cfg["font"], font_size=sub_cfg["font_size"],
                highlight_color=sub_cfg["highlight_color"],
                base_color=sub_cfg["base_color"],
                words_per_line=sub_cfg["words_per_line"],
                vertical_position=sub_cfg["vertical_position"],
                style=sub_cfg.get("style", "word"),
                uppercase=sub_cfg.get("uppercase", False),
            )
            video.render_clip(
                source, ass_file, out_mp4,
                fonts_dir=FONTS_DIR if FONTS_DIR.is_dir() else None,
                **render_common,
            )

        r2_key = f"reels/{vid}/{clip_id}.mp4"
        media_url = storage.upload_clip(out_mp4, r2_key)
        print(f"   ☁️ Caricata su R2: {r2_key}")

        caption = _build_caption(pick, cfg, con_musica=music is not None)
        st["queue"].append({
            "clip_id": clip_id,
            "video_id": vid,
            "video_title": v["title"],
            "hook": pick.hook,
            "r2_key": r2_key,
            "media_url": media_url,
            "caption": caption,
            "created_at": state_mod.now_iso(),
            # LA TRASCRIZIONE DELLA CLIP, salvata qui.
            #
            # Lorenzo, 15/10: «facciamo che le prossime volte che prepari un
            # reel mi mandi prima la trascrizione e ti do io un feedback».
            # Il 17/10 ho dovuto riscaricare dieci clip da R2 e rifare
            # Whisper sul montato — con la musica dentro — per avere un
            # testo che era gia stato calcolato tre volte: per i
            # sottotitoli, per le enfasi, per la riga d'apertura. Era
            # sempre stato li, e veniva buttato alla fine del giro.
            #
            # `testo` e esattamente quello che si sente nel montato, nello
            # stesso ordine (col cold open davanti, se c'e). `inizio` e
            # `fine` sono i secondi nel video di partenza: senza, per
            # ritrovare il punto bisogna riascoltare tutto.
            "testo": aggancio.ricuci(
                " ".join(w["word"].strip() for w in clip_words)),
            "inizio": round(start, 1),
            "fine": round(end, 1),
        })
        queued.append(clip_id)
        # QUANTO E' SMINUZZATO IL PARLATO DI QUESTA CLIP. Il 16/12 una clip
        # e uscita coi sottotitoli a singhiozzo, perche Whisper aveva messo
        # un punto fermo dove ci voleva una virgola: «Del tipo.»,
        # «Davvero.», «Quindi ne ho una.» — cinque frasi su ventisette
        # lunghe tre parole o meno.
        #
        # Misurato sulle sette clip di cui avevo il testo, quella era
        # l'unica sopra il 5%: sembra separare bene. MA UNA SOGLIA DECISA SU
        # UN CASO SOLO E' COME RADICI_MINIME ALZATA A OCCHIO — il 5/12 i
        # numeri hanno mostrato che avrebbe bocciato il banner buono e
        # tenuto quello cattivo. Quindi qui non si decide niente: si conta e
        # si stampa, e fra una settimana ci sara una distribuzione su cui
        # scegliere la soglia con dei dati davanti.
        frasi = [f for f in re.split(r"(?<=[.!?])\s+", st["queue"][-1]["testo"])
                 if f.strip()]
        corte = [f for f in frasi if len(f.split()) <= 3]
        if frasi:
            print(f"      ✂️ parlato in {len(frasi)} frasi, di cui "
                  f"{len(corte)} da tre parole o meno "
                  f"({len(corte) / len(frasi):.0%})")

    _mark(st, v, "done", queued)
    print(f"   ✅ {len(queued)} clip in coda di pubblicazione")
    print(conto.scheda_corrente(cfg["claude"]["model"]))
    return True


def _build_caption(pick: brain.ClipPick, cfg: dict, *, con_musica: bool = False) -> str:
    ig = cfg["instagram"]
    parts = [pick.caption.strip()]
    if ig.get("caption_footer"):
        parts.append(ig["caption_footer"].strip())

    # Hashtag di Claude + quelli fissi, senza ripetizioni (Claude propone
    # spesso gli stessi che abbiamo già in coda) e mantenendo l'ordine
    raw = list(pick.hashtags) + (ig.get("default_hashtags") or "").split()
    seen, tags = set(), []
    for t in raw:
        # UN HASHTAG NON HA SPAZI DENTRO. Il 2/12 il modello ha proposto un
        # tag con uno spazio in mezzo e nella caption e uscito
        #
        #     #lavoro #stipendi #sudit alia #consapevolezza ...
        #
        # Instagram rompe il tag al primo spazio: su quel Reel sono usciti
        # un hashtag inesistente (#sudit) e una parola sciolta in mezzo agli
        # altri. Si tolgono i caratteri che un hashtag non puo contenere —
        # spazi, punteggiatura, trattini — e restano lettere, numeri e
        # underscore. Gli accenti \w li tiene: #perche e #perché sono due
        # tag diversi e vanno entrambi bene.
        tag = re.sub(r"\W", "", t.strip().lstrip("#"))
        if tag and tag.lower() not in seen:
            seen.add(tag.lower())
            tags.append(f"#{tag}")
    if tags:
        parts.append(" ".join(tags))
    # La licenza della musica chiede la citazione dell'autore. Va in fondo,
    # dopo gli hashtag, dove non toglie niente al messaggio — e ci va solo se
    # una base c'e davvero.
    if con_musica:
        parts.append(musica.credito())
    return "\n\n".join(p for p in parts if p)[:2150]



def _ora_italiana() -> int:
    """L'ora corrente a Roma. Con zoneinfo l'ora legale è gestita da sola;
    se i dati dei fusi non ci fossero sul runner, si ripiega su UTC+2, che
    d'estate è l'offset giusto e d'inverno sbaglia di un'ora — abbastanza per
    un controllo che serve solo a distinguere il giorno dalla notte."""
    from datetime import timedelta
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("Europe/Rome")).hour
    except Exception:
        return (datetime.now(timezone.utc) + timedelta(hours=2)).hour


# ---------------------------------------------------------------- PUBLISH ---

def cmd_publish() -> int:
    cfg = load_config()
    st = state_mod.load_state()

    if not st["queue"]:
        print("✅ Coda vuota: niente da pubblicare")
        return 0

    # Una sola pubblicazione al giorno, anche se il workflow parte piu volte.
    # Gli orari di riserva servono solo a coprire i ritardi di GitHub (il 27/08
    # l'esecuzione delle 09:30 e arrivata alle 19:55, il 28/08 non e arrivata):
    # non devono trasformarsi in tre Reel nello stesso giorno.
    forzato = os.environ.get("PUBLISH_FORCE", "").strip().lower() in ("1", "true", "yes")
    tetto = int(cfg["instagram"].get("al_giorno", 1))
    distanza = float(cfg["instagram"].get("distanza_minima_ore", 0))
    if st["published"] and not forzato:
        oggi = state_mod.now_iso()[:10]
        usciti = [p.get("published_at", "") for p in st["published"]
                  if p.get("published_at", "").startswith(oggi)]
        if len(usciti) >= tetto:
            print(f"✅ Oggi ne sono gia usciti {len(usciti)} su {tetto}: "
                  f"non ne esce un altro")
            return 0

        # NON DUE ATTACCATI. GitHub consegna le esecuzioni programmate con
        # ritardi anche di otto ore: senza questo controllo, due turni
        # arretrati consegnati insieme farebbero uscire i due Reel del
        # giorno a un minuto di distanza. Si guarda la piu recente in
        # assoluto, non l'ultima della lista: l'ordine dell'elenco non e
        # garantito, e fidarsi della posizione e stato meta del guaio del
        # 31/08.
        if usciti and distanza > 0:
            ultima = max(usciti)
            try:
                quando = datetime.fromisoformat(ultima.replace("Z", "+00:00"))
                ore = (datetime.now(timezone.utc) - quando).total_seconds() / 3600
            except ValueError:
                ore = 1e9
            # La distanza non e un numero fisso: si calcola da quanto tempo
            # resta nella finestra. Il 29/09 il primo turno utile e arrivato
            # alle 20:49 italiane (undici ore di ritardo di GitHub) e i tre
            # dopo sono caduti fuori finestra: con 5 ore fisse il secondo Reel
            # era impossibile, e ne e uscito uno solo. Vedi ritmo_giorno.py.
            fin = (cfg["instagram"].get("ore_pubblicazione") or [0, 24])[1]
            richiesta = ritmo_giorno.distanza_richiesta(
                distanza_piena=distanza, ora_adesso=_ora_italiana(),
                fine_finestra=int(fin), gia_usciti=len(usciti), tetto=tetto)
            if ore < richiesta:
                print(f"⏳ L'ultimo Reel e uscito {ore:.1f} ore fa, adesso "
                      f"serve almeno {richiesta:.1f} (il tetto e "
                      f"{distanza:.0f}, ma restano "
                      f"{max(0, int(fin) - _ora_italiana())}h di finestra per "
                      f"{tetto - len(usciti)} Reel): aspetto il turno dopo")
                return 0

    # Fuori dall'orario buono non si pubblica: meglio saltare un turno che
    # bruciare una clip alle 3 di notte (successo il 29/08, con l'esecuzione
    # delle 19:30 consegnata da GitHub sette ore e mezza dopo).
    finestra = cfg["instagram"].get("ore_pubblicazione")
    if finestra and not forzato:
        ora_it = _ora_italiana()
        if not (finestra[0] <= ora_it < finestra[1]):
            print(f"🌙 Sono le {ora_it}:xx in Italia, fuori dalla finestra "
                  f"{finestra[0]}-{finestra[1]}: non pubblico, ci pensa il turno dopo")
            return 0

    clip = st["queue"][0]
    print(f"📤 Prossima clip in coda: {clip['clip_id']} — «{clip.get('hook', '')}»")

    if _dry_run() or not cfg["instagram"].get("auto_publish", True):
        print("🧪 DRY RUN / auto_publish disattivato — non pubblico. Caption prevista:")
        print(clip["caption"])
        # Verifica del collegamento a Instagram senza pubblicare nulla:
        # serve a sapere in anticipo se l'account risponde
        print(instagram.check_connection())
        return 0

    media_url = storage.refresh_url(clip["r2_key"])
    try:
        result = instagram.publish_reel(media_url, clip["caption"])
    except instagram.InstagramError:
        # Il 26/08 la pubblicazione ha smesso di funzionare restituendo sempre
        # lo stesso errore generico. Da solo non dice niente: stampiamo subito
        # token, permessi e quota, cosi il log dice se e un blocco vero.
        print(instagram.diagnose())
        raise

    registrazione = {
        "clip_id": clip["clip_id"],
        "video_id": clip["video_id"],
        "hook": clip.get("hook", ""),
        "ig_media_id": result["ig_media_id"],
        "permalink": result["permalink"],
        "published_at": state_mod.now_iso(),
        # DA DOVE A DOVE, dentro il video lungo. Due numeri, e servono a
        # misurare una cosa che oggi non si puo misurare.
        #
        # Il 26/12 due clip in coda dallo stesso video si sovrapponevano per
        # 14,2 secondi su 33,8 — la seconda era per il 42% la prima. Volevo
        # sapere quanto spesso succede, e la risposta e stata: non si puo
        # sapere, perche delle 156 clip pubblicate NESSUNA tiene la finestra
        # (il controllo sulle gemelle guarda solo la coda, e la coda si
        # svuota). Un caso solo non e una distribuzione, e su un caso solo
        # non si scrive una regola: le ultime due volte che l'ho fatto —
        # la frazione di frasi corte, RADICI_MINIME — il numero era sbagliato.
        #
        # Quindi oggi non si decide niente: si comincia a tenere il dato, e
        # fra qualche settimana ci sara qualcosa su cui ragionare. Costa due
        # numeri per Reel.
        "inizio": clip.get("inizio"),
        "fine": clip.get("fine"),
    }

    # La ricevuta viene scritta PRIMA dello stato. Il 28/08 il Reel e uscito
    # ma il salvataggio dello stato e stato rifiutato (nel frattempo la
    # lavorazione aveva scritto sul repo): il sistema credeva la clip ancora
    # in coda e l'avrebbe ripubblicata il giorno dopo. Con la ricevuta su
    # disco il passo di commit puo riapplicare la modifica sullo stato
    # aggiornato, quante volte serve.
    RICEVUTA.write_text(json.dumps(registrazione, ensure_ascii=False, indent=2),
                        encoding="utf-8")

    _registra(st, registrazione)
    state_mod.save_state(st)
    print(f"✅ Pubblicato! {result['permalink'] or result['ig_media_id']}")
    return 0


# --------------------------------------------------- REGISTRA PUBBLICAZIONE ---

RICEVUTA = Path(__file__).resolve().parent.parent / "state" / "ultima-pubblicazione.json"


def _registra(st: dict, reg: dict) -> bool:
    """Toglie la clip dalla coda e la mette tra le pubblicate. Idempotente:
    richiamarla due volte sulla STESSA pubblicazione non cambia niente.

    L'identita di una pubblicazione e ig_media_id, non clip_id. Sembra un
    dettaglio ed e costato due Reel in un giorno il 31/08: quando un video
    viene ritagliato da capo le clip riprendono gli stessi identificativi
    (H2Z1w2EMork-1, -2...), quindi la nuova pubblicazione di "-1" veniva
    scambiata per quella vecchia del 29/08 e non registrata. La data restava
    al 29, la guardia del giorno la leggeva e lasciava uscire un secondo Reel.

    Ora l'elenco si limita ad accodare, e a impedire i doppioni guarda
    ig_media_id. Due Reel diversi nati dallo stesso clip_id restano tutti e
    due nella storia, che e la verita: sono entrambi online. A tenere la
    cadenza ci pensa la guardia del giorno, che guarda la data piu recente."""
    media = reg.get("ig_media_id")
    gia = bool(media) and any(p.get("ig_media_id") == media for p in st["published"])
    if not gia:
        st["published"].append(reg)
    prima = len(st["queue"])
    st["queue"] = [c for c in st["queue"] if c["clip_id"] != reg["clip_id"]]
    return not gia or len(st["queue"]) != prima


def cmd_registra() -> int:
    """Riapplica l'ultima ricevuta di pubblicazione sullo stato corrente.
    Serve al passo di commit: se il salvataggio viene rifiutato perche un'altra
    esecuzione ha scritto nel frattempo, si riparte dallo stato aggiornato e si
    riapplica solo questa modifica, invece di perdere il Reel gia pubblicato."""
    if not RICEVUTA.exists():
        print("Nessuna ricevuta da registrare")
        return 0
    reg = json.loads(RICEVUTA.read_text(encoding="utf-8"))
    st = state_mod.load_state()
    if _registra(st, reg):
        state_mod.save_state(st)
        print(f"📝 Registrata la pubblicazione di {reg['clip_id']}")
    else:
        print(f"📝 {reg['clip_id']} era gia registrata")
    return 0


# ---------------------------------------------------------------- NICCHIA ---

def cmd_nicchia() -> int:
    """Va a vedere come sono costruiti i video brevi che sfondano nella
    nicchia, e ne scrive gli schemi. Nessun intervento umano, nessuna chiave
    da procurarsi, nessun servizio a pagamento: solo gli elenchi pubblici di
    YouTube, letti con yt-dlp.

    Perche gli Shorts e non i Reel: stesso formato, stesso pubblico, stesse
    regole di aggancio — ma leggibili senza chiedere niente a nessuno,
    mentre per i Reel ogni strada passa da uno scraper a pagamento."""
    cfg = load_config()
    ric = cfg.get("nicchia", {})
    query = ric.get("ricerche") or []
    if not query:
        print("⚠️ Nessuna ricerca configurata (chiave nicchia.ricerche)")
        return 1

    print(f"🎓 Cerco i video brevi forti su {len(query)} filoni")
    try:
        video = scuola.outlier(
            query,
            model=cfg["claude"]["model"],
            per_ricerca=int(ric.get("per_ricerca", 25)),
            scarto_minimo=float(ric.get("scarto_minimo", 3.0)),
            canali_max=int(ric.get("canali_max", 20)),
            shorts_per_canale=int(ric.get("shorts_per_canale", 30)),
            mediana_minima=int(ric.get("mediana_minima", 500)),
            views_minime=int(ric.get("views_minime", 5000)),
            per_canale_max=int(ric.get("per_canale_max", 4)),
            # Il canale di casa si esclude: la scuola serve a imparare cosa
            # fanno gli ALTRI, non a rispecchiare quello che facciamo gia.
            escludi={cfg["youtube"]["channel_id"]},
        )
    except scuola.ScuolaError as e:
        print(f"⛔ {e}")
        return 1

    # La vendemmia di oggi si somma a quelle passate: la nicchia italiana e
    # piccola e un giro solo non basta a distinguere uno schema da un caso.
    video = scuola.accumula(video, per_canale_max=int(ric.get("per_canale_max", 4)))

    if len(video) < 10:
        print(f"   ⚠️ Solo {len(video)} video nello storico: troppo pochi per "
              "estrarre schemi affidabili. Lascio la scheda precedente.")
        return 0

    for v in video[:8]:
        print(f"      {v['scarto']:>5}x  {v['views']:>9,} views  {v['titolo'][:58]}")

    schemi = scuola.distilla(video, model=cfg["claude"]["model"])
    scuola.scrivi_scheda(video, schemi, query)
    print(f"   🎓 nicchia.md riscritto su {len(video)} video")
    return 0


# ----------------------------------------------------------------- STATUS ---

def cmd_status() -> int:
    st = state_mod.load_state()
    print(f"Video processati: {len(st['processed_videos'])}")
    print(f"Clip in coda:     {len(st['queue'])}")
    print(f"Reels pubblicati: {len(st['published'])}")
    for c in st["queue"]:
        print(f"  ⏳ {c['clip_id']} — {c.get('hook', '')}")
    for p in st["published"][-5:]:
        print(f"  ✅ {p['clip_id']} — {p.get('permalink', '')}")
    return 0


def cmd_revisione() -> int:
    """Scrive il file che Lorenzo legge prima che i Reel escano.

    Lorenzo, 15/10: «facciamo che le prossime volte che prepari un reel mi
    mandi prima la trascrizione e ti do io un feedback di quanto funziona e
    poi ti do delle alternative e vediamo come iterare». Due lamentele
    precise dietro la richiesta: i tagli non cadono nel punto giusto, e gli
    agganci non danno contesto a chi arriva da zero.

    Per questo il file mette in fila, per ogni clip, le tre cose su cui si
    pronuncia: il banner, la PRIMA FRASE che si sente (se quella non regge,
    il taglio e sbagliato a prescindere) e il testo intero. Dove la
    trascrizione non c'e — le clip montate prima del 17/10 — lo dice invece
    di stampare una riga vuota: una tabella con un buco travestito da dato
    e peggio di una tabella con scritto "non ce l'ho".

        python -m src.main revisione [file.md]
    """
    st = state_mod.load_state()
    coda = st.get("queue", [])
    dove = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("revisione.md")
    if not coda:
        print("✅ Coda vuota: niente da far leggere")
        return 0

    righe = [f"# Clip in attesa — {len(coda)}", ""]
    senza = 0
    for n, c in enumerate(coda, start=1):
        hook = c.get("hook", "")
        parole_hook = aggancio.quante(hook)
        avviso = f"  ⚠️ {parole_hook} parole" if parole_hook > aggancio.MAX_PAROLE else ""
        righe += [
            f"## {n}. {hook}{avviso}",
            "",
            f"- clip: `{c.get('clip_id','')}`"
            + (f" · {c['inizio']:.0f}s → {c['fine']:.0f}s nel video"
               if "inizio" in c else "")
            + (f" · in coda dal {c.get('created_at','')[:10]}"
               if c.get("created_at") else ""),
            f"- video: {c.get('video_title','')}",
            f"- montato: {c.get('media_url','')}",
            "",
        ]
        testo = (c.get("testo") or "").strip()
        if not testo:
            senza += 1
            righe += ["> Trascrizione non salvata: questa clip e stata "
                      "montata prima che la fabbrica la tenesse da parte.", ""]
            continue
        prima = testo.split(".")[0].strip()
        # DA DOVE VIENE IL TESTO, quando non e quello della lavorazione.
        # Per le dieci clip del 15/10 l'ho ripescato con Whisper sul
        # montato, cioe con la musica sotto. Lorenzo legge questo file per
        # giudicare anche la QUALITA della trascrizione: dargli un
        # ripescaggio senza dirglielo significa fargli giudicare una cosa
        # al posto di un'altra.
        fonte = c.get("testo_da")
        righe += [f"**Parte da:** «{prima[:120]}»", ""]
        if fonte:
            righe += [f"_Testo ripreso dopo: {fonte}._", ""]
        righe += ["**Trascrizione:**", "", testo, ""]
    dove.write_text("\n".join(righe), encoding="utf-8")
    print(f"📝 {dove} — {len(coda)} clip"
          + (f", {senza} senza trascrizione" if senza else ""))
    return 0


def cmd_musica() -> int:
    """Ricostruisce la libreria musicale in assets/audio.

    Si lancia a mano e di rado: i file finiscono nel repository, quindi ogni
    montaggio se li trova gia li senza scaricare niente. Serve quando si
    vuole cambiare aria — altre basi per gli stessi quattro caratteri."""
    fatti = musica.costruisci()
    if not fatti:
        print("⛔ Nessuna base scaricata")
        return 1
    print(f"   🎵 {fatti} basi pronte in assets/audio")
    return 0


# Due clip dello stesso video che coprono lo stesso momento sono la stessa
# clip. Qui si decide se e un DOPPIONE (due corse in corsa fra loro) o un
# RIFACIMENTO voluto, e la differenza e il tempo.
FINESTRA_GEMELLE = 3.0          # secondi di scarto perche sia "lo stesso momento"
ORE_DOPPIONE = 12.0             # entro queste ore e una gara, non una scelta


def _gemella_in_coda(nostra: dict, coda: list[dict]) -> dict | None:
    """La clip che in coda copre lo stesso momento di `nostra`, se c'e.

    Il 10/12 due corse si sono sovrapposte e hanno lavorato lo stesso video
    (una leggeva uno stato vecchio di un'ora). In coda sono finite:

        xEnsEBJHQew-5  [1630.0s → 1668.2s]  creata 09:37
        xEnsEBJHQew-2  [1630.0s → 1668.2s]  creata 10:44

    Stesso audio al decimo di secondo, due banner diversi, due file su R2.
    La fusione dello stato guardava solo il clip_id, e «-5» e «-2» sono id
    diversi: sono passate entrambe, e i due turni di oggi avrebbero messo
    sul profilo lo stesso Reel due volte a qualche ora di distanza.

    MA UN MOMENTO RIPETUTO NON E' SEMPRE UN ERRORE. Il 17/10 Lorenzo ha
    chiesto «pubblica 6 e 7, poi riedita le altre col nuovo metodo»: un
    rifacimento voluto produce per forza le stesse clip degli stessi
    momenti, e buttarlo in silenzio sarebbe il difetto opposto — gia visto
    il 6/09 con gli id, e per questo qui sopra la regola sugli id guarda la
    data invece di essere secca.

    Quindi si guarda il tempo: due clip dello stesso momento nate entro
    mezza giornata sono due corse che si sono pestate i piedi; a giorni di
    distanza e una decisione di Lorenzo e si tiene.
    """
    vid = nostra.get("video_id")
    try:
        inizio = float(nostra.get("inizio"))
        nata = datetime.fromisoformat(
            str(nostra.get("created_at", "")).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None                     # senza tempi non si accusa nessuno
    for c in coda:
        if c.get("video_id") != vid:
            continue
        try:
            suo_inizio = float(c.get("inizio"))
            sua_nascita = datetime.fromisoformat(
                str(c.get("created_at", "")).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            continue
        if abs(suo_inizio - inizio) > FINESTRA_GEMELLE:
            continue
        if abs((nata - sua_nascita).total_seconds()) / 3600 <= ORE_DOPPIONE:
            return c
    return None


def cmd_fondi() -> int:
    """Rifonde il lavoro di questo run sopra lo stato che c'e ADESSO su GitHub.

    Serve quando il push viene rifiutato perche main e andato avanti. La
    strada ovvia — git pull --rebase — e sbagliata: queue.json e un JSON, e
    git prova a fonderlo riga per riga. Provato il 4/09 in un repo di prova:
    CONFLICT su queue.json, rebase piantato a meta, e il tentativo successivo
    riparte da un repo in stato di rebase. Cioe due ore di lavoro perse per
    un conflitto di parentesi graffe.

    Qui la fusione la fa chi conosce il significato dei campi:
      published        -> comanda GitHub. Lo scrive il publish, e un Reel
                          gia uscito e un fatto: non si discute.
      queue            -> la coda di GitHub, piu le nostre clip nuove che
                          non ci sono gia e che non risultano gia uscite.
      processed_videos -> i suoi piu i nostri; a parita di video vince il
                          nostro, tranne quando il nostro dice "da rifare".
      tutto il resto   -> nostro (archive_done e simili li scrive solo
                          l'ingest), con l'unione dove sono elenchi.

    Uso: python -m src.main fondi <copia-del-nostro-stato.json>
    """
    if len(sys.argv) < 3:
        print("Uso: python -m src.main fondi <nostro-stato.json>")
        return 1
    nostro_file = Path(sys.argv[2])
    if not nostro_file.exists():
        print(f"⛔ Non trovo {nostro_file}")
        return 1

    nostro = json.loads(nostro_file.read_text(encoding="utf-8"))
    base = state_mod.load_state()          # quello appena preso da origin

    fuso = dict(nostro)
    fuso["published"] = base.get("published", [])

    # UN CLIP_ID GIA' PUBBLICATO NON BASTA PER BUTTARE VIA UNA CLIP. Gli id
    # sono "<video>-<numero>", quindi rifare un video produce id identici a
    # quelli gia usciti: il 6/09 in coda c'erano NlnJgTd3tC8-1 e -2 rifatti
    # da zero, mentre i vecchi con lo stesso id erano gia su Instagram. Con
    # la regola secca "e gia uscito, si salta" un rifacimento sarebbe
    # sparito in silenzio proprio quando serviva — cioe dopo averlo rifatto
    # apposta perche il primo era sbagliato.
    #
    # Quello che distingue le due cose e la data: una clip creata DOPO la
    # pubblicazione di quell'id e roba nuova, non un doppione.
    ultima_uscita: dict[str, str] = {}
    for pb in fuso["published"]:
        cid, quando = pb.get("clip_id"), pb.get("published_at", "")
        if cid and quando > ultima_uscita.get(cid, ""):
            ultima_uscita[cid] = quando

    coda = list(base.get("queue", []))
    in_coda = {c.get("clip_id") for c in coda}
    aggiunte = 0
    for c in nostro.get("queue", []):
        cid = c.get("clip_id")
        if cid in in_coda:
            continue
        uscita = ultima_uscita.get(cid)
        if uscita and c.get("created_at", "") <= uscita:
            continue                    # e proprio quella gia pubblicata
        gemella = _gemella_in_coda(c, coda)
        if gemella is not None:
            print(f"   👯 Scartata {cid}: copre lo stesso momento di "
                  f"{gemella.get('clip_id')} "
                  f"([{c.get('inizio')}s → {c.get('fine')}s]), ed e nata "
                  f"nella stessa ora: e un doppione, non un rifacimento")
            continue
        coda.append(c)
        in_coda.add(cid)
        aggiunte += 1
    fuso["queue"] = coda

    video = {v["video_id"]: v for v in base.get("processed_videos", [])}
    ordine = [v["video_id"] for v in base.get("processed_videos", [])]
    for v in nostro.get("processed_videos", []):
        vid = v["video_id"]
        if vid not in video:
            ordine.append(vid)
            video[vid] = v
        elif v.get("status") != state_mod.DA_RIFARE:
            video[vid] = v
    fuso["processed_videos"] = [video[v] for v in ordine]

    for chiave, valore in base.items():
        if chiave in ("published", "queue", "processed_videos"):
            continue
        if isinstance(valore, list) and isinstance(fuso.get(chiave), list):
            unione = list(valore)
            for x in fuso[chiave]:
                if x not in unione:
                    unione.append(x)
            fuso[chiave] = unione
        else:
            fuso.setdefault(chiave, valore)

    state_mod.save_state(fuso)
    print(f"🔀 Rifuso sopra GitHub: {aggiunte} clip nuove in coda, "
          f"coda totale {len(fuso['queue'])}, "
          f"{len(fuso['published'])} pubblicazioni intatte")
    return 0


def cmd_shorts() -> int:
    """Le clip gia montate finiscono anche su YouTube Shorts.

    Lorenzo, 25/09: "puoi postare tutti i vecchi video anche su yt shorts?"

    Non rimonta niente: i file sono gia su R2, si scaricano e si caricano.
    Chi e gia salito resta segnato in `shorts_done`, cosi il comando si puo
    rilanciare quante volte si vuole senza sdoppiare niente — che serve
    davvero, perche la quota di YouTube e giornaliera e un recupero grosso
    puo doversi spezzare in piu giorni.

    Quante caricarne per volta si passa da riga di comando:
        python -m src.main shorts 10
    """
    cfg = load_config()
    st = state_mod.load_state()
    voci = st.setdefault("shorts_done", [])

    # Le voci sono {clip_id, at}. Si accettano anche le stringhe nude, che e
    # la forma che avevano prima del tetto giornaliero: cosi uno stato
    # vecchio non fa saltare niente.
    def _id(v):
        return v if isinstance(v, str) else v.get("clip_id", "")

    def _quando(v):
        return "" if isinstance(v, str) else v.get("at", "")

    fatti = {_id(v) for v in voci}

    tetto = int(cfg.get("shorts", {}).get("al_giorno", 4))
    a_mano = sys.argv[2].strip() if len(sys.argv) > 2 else ""
    if a_mano:
        quante = int(a_mano)
    else:
        oggi = state_mod.now_iso()[:10]
        gia_oggi = sum(1 for v in voci if _quando(v).startswith(oggi))
        quante = max(0, tetto - gia_oggi)
        if quante == 0:
            print(f"✅ Oggi ne sono gia saliti {gia_oggi} su {tetto}: basta cosi")
            return 0
        if gia_oggi:
            print(f"ℹ️ Oggi ne sono gia saliti {gia_oggi}: ne restano {quante}")

    # Le gia pubblicate su Instagram per prime, in ordine di uscita: sono
    # quelle che hanno gia fatto il loro giro e non rischiano di anticipare
    # un Reel che deve ancora uscire.
    candidate = [c for c in st.get("published", []) if c.get("clip_id") not in fatti]
    if not candidate:
        print("✅ Niente da caricare: tutte le clip sono gia su Shorts")
        return 0

    print(f"▶️ {len(candidate)} clip da portare su Shorts, ne faccio {quante}")
    if not shorts.configurato():
        print("⛔ Mancano i segreti di YouTube (YT_CLIENT_ID, "
              "YT_CLIENT_SECRET, YT_REFRESH_TOKEN)")
        return 1

    # SI CONTROLLA IL TOKEN PRIMA DI SCARICARE QUALSIASI COSA, e se e morto
    # si esce con errore. Non e pignoleria: se il progetto su Google Cloud
    # e rimasto in "Testing", il refresh token scade dopo sette giorni. Con
    # un'uscita pulita il workflow resterebbe verde e i caricamenti si
    # fermerebbero senza che nessuno se ne accorga; uscendo in errore
    # GitHub manda una mail, e si sa subito che va rifatta
    # l'autorizzazione.
    if shorts._accesso() is None:
        print("::error::Il token di YouTube non e valido. Se il progetto su "
              "Google Cloud e in stato 'Testing', scade ogni sette giorni: "
              "rilanciare strumenti/autorizza-youtube.py e rimettere "
              "YT_REFRESH_TOKEN nei segreti.")
        return 1

    saliti = 0
    with tempfile.TemporaryDirectory() as tmp:
        for c in candidate:
            if saliti >= quante:
                break
            cid = c["clip_id"]

            # LA RICEVUTA DI INSTAGRAM NON PORTA L'INDIRIZZO DEL FILE.
            # Quando una clip esce, quello che si salva in `published` e la
            # ricevuta — id del Reel, permalink, quando — e non il campo
            # media_url, che vive solo nella voce in coda. Al primo
            # tentativo di caricare su YouTube tutte e 37 le vecchie sono
            # state saltate per questo. La chiave su R2 pero e costruita
            # sempre allo stesso modo, quindi si ricompone.
            url = c.get("media_url") or ""
            if not url:
                chiave = c.get("r2_key") or (
                    f"reels/{c['video_id']}/{cid}.mp4")
                try:
                    url = storage.refresh_url(chiave)
                except Exception as e:  # noqa: BLE001
                    print(f"  ⚠️ {cid}: non ricavo l'indirizzo ({e}), salto")
                    continue
            print(f"\n  📤 {cid} — «{c.get('hook', '')}»")
            file = Path(tmp) / f"{cid}.mp4"
            try:
                r = requests.get(url, timeout=600)
                r.raise_for_status()
                file.write_bytes(r.content)
            except Exception as e:  # noqa: BLE001
                print(f"  ⚠️ Non riesco a scaricare la clip: {e}")
                continue

            vid = shorts.carica(file, hook=c.get("hook", ""),
                                titolo_video=c.get("video_title", ""))
            if vid is None:
                print("  ⛔ Mi fermo qui: lo stato di quelle salite e salvo")
                break
            st["shorts_done"].append({"clip_id": cid,
                                      "at": state_mod.now_iso(),
                                      "youtube_id": vid})
            saliti += 1

    state_mod.save_state(st)
    resto = len(candidate) - saliti
    print(f"\n✅ {saliti} clip su Shorts. Ne restano {resto}.")
    return 0


def cmd_chiavi() -> int:
    """Prova tutte le chiavi e dice quale sta per morire.

    Non scarica, non monta, non pubblica: fa a ogni servizio la sua domanda
    piu economica. Serve perche in sei giorni si sono rotti Anthropic, i
    minuti di GitHub e Apify, e ogni volta l'abbiamo scoperto dal fatto che
    non uscivano Reel. Vedi sentinella.py.
    """
    cfg = load_config()
    testo, codice = sentinella.controlla(cfg["claude"]["model"])
    print(testo)
    return codice


def cmd_cervello() -> int:
    """Solo la domanda al cervello: risponde o no. Esce 1 se no.

    Serve al workflow per farla PRIMA di alzare il tunnel WARP — vedi il
    commento in cmd_ingest. Non scarica, non monta, non pubblica: un token.
    """
    cfg = load_config()
    vivo, guasto = brain.cervello_pronto(cfg["claude"]["model"])
    if vivo:
        print("🧠 Il cervello risponde")
        return 0
    print(f"❌ Il cervello non risponde: {guasto}")
    print(f"::error::Ingest fermo prima di spendere — {guasto}")
    return 1


def cmd_riscontro() -> int:
    """Come stanno andando i Reel usciti. Per Lorenzo, non per il prompt.

    I numeri veri li leggiamo da settimane — ma solo Claude li vedeva, dentro
    la scheda che legge prima di scegliere le clip. Lorenzo no: a lui
    arrivavano il conto della coda e i banner, mai un risultato. Questo
    comando gira una volta a settimana e dice cosa ha girato, cosa e morto e
    da quale video lungo sono nati i Reel migliori.
    """
    st = state_mod.load_state()
    attesi = prestazioni.maturi(st["published"], limite=40)
    righe = prestazioni.raccogli(st["published"], limite=40)

    # Un token scaduto e un profilo senza Reel maturi finirebbero entrambi in
    # una lista vuota, e il riassunto direbbe "troppo pochi Reel": una frase
    # rassicurante al posto di un guasto. Qui si separano, e il job esce rosso
    # solo quando c'e davvero qualcosa da riparare.
    if attesi and not righe:
        print(f"::error::Instagram non ha risposto per nessuno dei "
              f"{len(attesi)} Reel maturi: token scaduto o permesso "
              f"insights revocato. Nessun riscontro da leggere.")
        return 1
    if len(righe) < len(attesi):
        print(f"⚠️ {len(attesi) - len(righe)} Reel su {len(attesi)} non hanno "
              f"dato numeri: il riscontro qui sotto e sul resto.")

    titoli = {v["video_id"]: v.get("title", "")
              for v in st.get("processed_videos") or []}
    print(prestazioni.riassunto(righe, titoli=titoli))
    return 0


def main() -> int:
    commands = {"ingest": cmd_ingest, "publish": cmd_publish,
                "registra": cmd_registra, "nicchia": cmd_nicchia,
                "musica": cmd_musica, "status": cmd_status,
                "fondi": cmd_fondi, "shorts": cmd_shorts,
                "chiavi": cmd_chiavi, "riscontro": cmd_riscontro,
                "cervello": cmd_cervello, "revisione": cmd_revisione}
    if len(sys.argv) < 2 or sys.argv[1] not in commands:
        print(f"Uso: python -m src.main [{'|'.join(commands)}]")
        return 1
    return commands[sys.argv[1]]()


if __name__ == "__main__":
    sys.exit(main())
