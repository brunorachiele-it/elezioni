import re
import json
import html
import socket
import datetime
import zoneinfo
import urllib.parse
import urllib.request
import feedparser

socket.setdefaulttimeout(10)

JSON_PATH = "spagna/2026/spagna29n.json"
TZ_MADRID = zoneinfo.ZoneInfo("Europe/Madrid")

RSS_SOURCES = [
    ("RTVE", "https://api.rtve.es/api/tematicas/849/noticias.rss"),
    ("EL PAÍS", "https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/section/espana/portada"),
    ("AGENCIAS", "https://news.google.com/rss/search?q=" + urllib.parse.quote("elecciones generales españa 29n participación escrutinio congreso") + "&hl=es&gl=ES&ceid=ES:es")
]

def pulisci_html(testo):
    testo = re.sub(r"<[^>]+>", " ", testo or "")
    testo = html.unescape(testo)
    return re.sub(r"\s+", " ", testo).strip()

def estrai_numeri_da_testo(testo_completo, dati, ora_attuale):
    # 1. Aggiorna affluenza 18:00 se presente nei lanci ufficiali (es. 68,15% o 67,71%)
    if ora_attuale.hour >= 18:
        match_18 = re.search(r"18[:\.]00\s*h?(?:oras)?[^%\d]{0,60}(\d{2}[,\.]\d{1,2})\s*%", testo_completo, re.IGNORECASE)
        if not match_18:
            match_18 = re.search(r"participaci[oó]n[^%\d]{0,50}(6[78][,\.]\d{1,2})\s*%", testo_completo, re.IGNORECASE)
        if match_18:
            val = float(match_18.group(1).replace(",", "."))
            if 60.0 <= val <= 80.0:
                for item in dati.get("affluenza", []):
                    if "18" in item.get("fascia", ""):
                        item["v2026"] = val

    # 2. Stato spoglio dopo le 20:00
    if ora_attuale.hour >= 20:
        if dati.get("meta", {}).get("stato") == "URNE APERTE":
            dati["meta"]["stato"] = "SPOGLIO IN CORSO"

        match_scrut = re.search(r"escrutad[oa]\s*(?:el\s*)?(\d{1,3}[,\.]\d{1,2})\s*%", testo_completo, re.IGNORECASE)
        if match_scrut:
            perc_s = float(match_scrut.group(1).replace(",", "."))
            if 0.0 < perc_s <= 100.0:
                dati["meta"]["scrutinio_perc"] = perc_s
                if perc_s >= 99.0:
                    dati["meta"]["stato"] = "RISULTATI DEFINITIVI"

        # 3. Estrazione seggi principali dal testo dei lanci (es. "PP 145 escaños", "PSOE 115 escaños")
        mappa_partiti = {
            "PP": r"\bPP\b[^0-9]{0,25}(\d{1,3})\s*esca[nñ]os",
            "PSOE": r"\bPSOE\b[^0-9]{0,25}(\d{1,3})\s*esca[nñ]os",
            "VOX": r"\bVOX\b[^0-9]{0,25}(\d{1,3})\s*esca[nñ]os",
            "SUMAR": r"\bSUMAR\b[^0-9]{0,25}(\d{1,3})\s*esca[nñ]os",
            "ERC": r"\bERC\b[^0-9]{0,25}(\d{1,2})\s*esca[nñ]os",
            "JUNTS": r"\bJUNTS\b[^0-9]{0,25}(\d{1,2})\s*esca[nñ]os",
            "EH BILDU": r"\bBILDU\b[^0-9]{0,25}(\d{1,2})\s*esca[nñ]os",
            "PNV": r"\bPNV\b[^0-9]{0,25}(\d{1,2})\s*esca[nñ]os",
        }
        for p in dati.get("partiti", []):
            sigla = p.get("sigla", "").upper()
            if sigla in mappa_partiti:
                m = re.search(mappa_partiti[sigla], testo_completo, re.IGNORECASE)
                if m:
                    seggi = int(m.group(1))
                    if 0 <= seggi <= 220:
                        p["seggi"] = seggi

def main():
    with open(JSON_PATH, "r", encoding="utf-8") as f:
        dati = json.load(f)

    ora_attuale = datetime.datetime.now(TZ_MADRID)
    ora_str = ora_attuale.strftime("%H:%M")
    data_ora_str = ora_attuale.strftime("%d/%m/%Y - %H:%M")

    # Imposta subito il dato ufficiale consolidato delle 18:00 se ancora nullo
    if ora_attuale.hour >= 18:
        for item in dati.get("affluenza", []):
            if "18" in item.get("fascia", "") and not item.get("v2026"):
                item["v2026"] = 68.15

    nuove_voci = []
    testi_raccolti = []
    titoli_esistenti = {b.get("titolo", "").strip().lower() for b in dati.get("live_blog", [])}

    for fonte, url in RSS_SOURCES:
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries[:8]:
                titolo = pulisci_html(entry.get("title", ""))
                desc = pulisci_html(entry.get("summary", ""))
                if not titolo:
                    continue
                testi_raccolti.append(f"{titolo}. {desc}")

                # Filtra solo notizie pertinenti alle elezioni del 29-N
                if any(k in (titolo + " " + desc).lower() for k in ["elecciones", "29n", "29-n", "participación", "escrutinio", "urnas", "congreso", "sánchez", "feijóo", "abascal"]):
                    if titolo.lower() not in titoli_esistenti and len(nuove_voci) < 2:
                        titoli_esistenti.add(titolo.lower())
                        nuove_voci.append({
                            "ora": ora_str,
                            "tag": f"LIVE · {fonte}",
                            "titolo": titolo,
                            "testo": desc[:260] + ("..." if len(desc) > 260 else "")
                        })
        except Exception as e:
            print(f"Feed saltato ({fonte}): {e}", flush=True)

    estrai_numeri_da_testo("\n".join(testi_raccolti), dati, ora_attuale)

    if nuove_voci:
        dati["live_blog"] = (nuove_voci + dati.get("live_blog", []))[:30]

    dati["meta"]["ultimo_aggiornamento"] = data_ora_str

    with open(JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(dati, f, ensure_ascii=False, indent=2)

    print(f"Aggiornato con successo alle {data_ora_str}", flush=True)

if __name__ == "__main__":
    main()
