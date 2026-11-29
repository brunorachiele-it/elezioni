import re
import json
import html
import socket
import datetime
import zoneinfo
import urllib.request
import urllib.parse
import feedparser

socket.setdefaulttimeout(12)

JSON_PATH = "spagna/2026/spagna29n.json"
TZ_MADRID = zoneinfo.ZoneInfo("Europe/Madrid")

URL_RTVE_LIVE = "https://resultados-elecciones.rtve.es/generales/2026/congreso"

RSS_SPAGNA = [
    "https://api.rtve.es/api/tematicas/849/noticias.rss",
    "https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/section/espana/portada",
    "https://news.google.com/rss/search?q=" + urllib.parse.quote("elecciones generales 29n sondeo sigma dos rtve escrutinio escaños") + "&hl=es&gl=ES&ceid=ES:es"
]

MAPPA_PARTITI = {
    "PP": r"\bPP\b",
    "PSOE": r"\bPSOE\b",
    "VOX": r"\bVOX\b",
    "SUMAR": r"\b(?:SUMAR|FRENTE\s+AMPLIO)\b",
    "ERC": r"\bERC\b",
    "JUNTS": r"\bJUNTS\b",
    "EH BILDU": r"\b(?:EH\s*)?BILDU\b",
    "PNV": r"\bPNV\b",
}

def pulisci_html(testo):
    testo = re.sub(r"<[^>]+>", " ", testo or "")
    testo = html.unescape(testo)
    return re.sub(r"\s+", " ", testo).strip()

def scarica_pagina(url):
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0 (compatible; BrunoRachieleBot/1.0)"}
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.read().decode("utf-8", errors="ignore")
    except Exception as e:
        print(f"Errore download {url}: {e}", flush=True)
        return ""

def estrai_seggi_da_testo(testo, dati, usa_media_forchetta=False):
    aggiornato = False
    for p in dati.get("partiti", []):
        sigla = p.get("sigla", "").upper()
        if sigla not in MAPPA_PARTITI:
            continue
        pat = MAPPA_PARTITI[sigla]

        # Se exit poll, cerca prima forchette tipo "PP (145-150)" o "PP 145-150"
        if usa_media_forchetta:
            m_range = re.search(pat + r"[^0-9]{0,25}(\d{1,3})\s*[-–]\s*(\d{1,3})", testo, re.IGNORECASE)
            if m_range:
                s1, s2 = int(m_range.group(1)), int(m_range.group(2))
                if 0 <= s1 <= 220 and 0 <= s2 <= 220:
                    p["seggi"] = round((s1 + s2) / 2)
                    aggiornato = True
                    continue

        # Dato singolo (es. "PP 145 escaños" o tabella scrutinio)
        m_sing = re.search(pat + r"[^0-9]{0,25}(\d{1,3})(?!\s*[\.,]\d)", testo, re.IGNORECASE)
        if m_sing:
            val = int(m_sing.group(1))
            if 0 <= val <= 220:
                p["seggi"] = val
                aggiornato = True
    return aggiornato

def main():
    with open(JSON_PATH, "r", encoding="utf-8") as f:
        dati = json.load(f)

    ora_attuale = datetime.datetime.now(TZ_MADRID)
    data_ora_str = ora_attuale.strftime("%d/%m/%Y - %H:%M")

    html_rtve = scarica_pagina(URL_RTVE_LIVE)
    testo_rtve = pulisci_html(html_rtve)

    testi_rss = []
    for url in RSS_SPAGNA:
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries[:12]:
                t = pulisci_html(entry.get("title", ""))
                d = pulisci_html(entry.get("summary", ""))
                if t:
                    testi_rss.append(f"{t}. {d}")
        except Exception as e:
            print(f"Feed saltato: {e}", flush=True)

    testo_rss_unico = "\n".join(testi_rss)
    fonte_totale = f"{testo_rtve}\n{testo_rss_unico}"

    # 1. Controlla percentuale di scrutinio reale su RTVE
    scrutinio_reale = 0.0
    m_scrut = re.search(r"escrutad[oa]\s*(?:el\s*)?(\d{1,3}[,\.]\d{1,2})\s*%", testo_rtve, re.IGNORECASE)
    if not m_scrut:
        m_scrut = re.search(r"(\d{1,3}[,\.]\d{1,2})\s*%\s*escrutad[oa]", testo_rtve, re.IGNORECASE)
    if m_scrut:
        scrutinio_reale = float(m_scrut.group(1).replace(",", "."))

    # 2. FASE A: Exit Poll / Proiezioni se scrutinio reale è ancora 0%
    if scrutinio_reale == 0.0 and ora_attuale.hour >= 20:
        dati["meta"]["scrutinio_perc"] = 0.0
        # Filtra solo frasi che parlano di sondeo / encuesta / Sigma Dos / GAD3
        frasi_exit = [
            riga for riga in testo_rss_unico.split("\n")
            if re.search(r"sondeo|encuesta|sigma\s*dos|gad3|pie\s*de\s*urna", riga, re.IGNORECASE)
        ]
        if frasi_exit:
            if estrai_seggi_da_testo("\n".join(frasi_exit), dati, usa_media_forchetta=True):
                dati["meta"]["stato"] = "PROIEZIONI / EXIT POLL"

    # 3. FASE B: Scrutinio Reale appena escrutado > 0% (sovrascrive gli exit poll)
    elif scrutinio_reale > 0.0:
        dati["meta"]["scrutinio_perc"] = scrutinio_reale
        dati["meta"]["stato"] = "RISULTATI DEFINITIVI" if scrutinio_reale >= 99.0 else "SPOGLIO IN CORSO"

        # Estrae seggi e % voti reali solo dalla pagina RTVE (ignorando i vecchi exit poll RSS)
        estrai_seggi_da_testo(testo_rtve, dati, usa_media_forchetta=False)

        for p in dati.get("partiti", []):
            sigla = p.get("sigla", "").upper()
            if sigla in MAPPA_PARTITI:
                m_voti = re.search(MAPPA_PARTITI[sigla] + r"[^%\d]{0,35}(\d{1,2}[,\.]\d{1,2})\s*%", testo_rtve, re.IGNORECASE)
                if m_voti:
                    v = float(m_voti.group(1).replace(",", "."))
                    if 0.1 <= v <= 60.0:
                        p["voti_perc"] = v

        # Affluenza Finale durante lo spoglio
        m_fin = re.search(r"participaci[oó]n[^%\d]{0,40}(\d{2}[,\.]\d{1,2})\s*%", testo_rtve, re.IGNORECASE)
        if m_fin:
            val_fin = float(m_fin.group(1).replace(",", "."))
            if 55.0 <= val_fin <= 85.0:
                for item in dati.get("affluenza", []):
                    if "finale" in item.get("fascia", "").lower():
                        item["v2026"] = val_fin

    # 4. Affluenza Ore 18:00
    m_18 = re.search(r"18[:\.]00\s*h?(?:oras)?[^%\d]{0,60}(\d{2}[,\.]\d{1,2})\s*%", fonte_totale, re.IGNORECASE)
    if m_18:
        val_18 = float(m_18.group(1).replace(",", "."))
        if 60.0 <= val_18 <= 80.0:
            for item in dati.get("affluenza", []):
                if "18" in item.get("fascia", ""):
                    item["v2026"] = val_18

    dati["meta"]["ultimo_aggiornamento"] = data_ora_str

    with open(JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(dati, f, ensure_ascii=False, indent=2)

    print(f"OK {data_ora_str} | Stato: {dati['meta']['stato']} | Scrutinio: {dati['meta']['scrutinio_perc']}%", flush=True)

if __name__ == "__main__":
    main()
