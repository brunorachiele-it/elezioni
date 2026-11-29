import os
import json
import socket
import datetime
import zoneinfo
import urllib.parse
import feedparser
from google import genai
from google.genai import types

socket.setdefaulttimeout(8)

JSON_PATH = "spagna/2026/spagna29n.json"
TZ_MADRID = zoneinfo.ZoneInfo("Europe/Madrid")

RSS_SOURCES = [
    "https://api.rtve.es/api/tematicas/849/noticias.rss",
    "https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/section/espana/portada",
    "https://news.google.com/rss/search?q=" + urllib.parse.quote("elecciones generales españa 29n participación escrutinio congreso") + "&hl=es&gl=ES&ceid=ES:es"
]

def raccogli_notizie():
    notizie = []
    for url in RSS_SOURCES:
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries[:10]:
                titolo = entry.get("title", "").strip()
                desc = entry.get("summary", "").strip()
                if titolo:
                    notizie.append(f"- {titolo}: {desc[:220]}")
        except Exception as e:
            print(f"Feed saltato ({url}): {e}", flush=True)
    return "\n".join(notizie[:25])

def chiama_gemini(client, prompt):
    for modello in ["gemini-2.5-flash", "gemini-2.5-pro"]:
        try:
            print(f"Chiamata con Google Search a {modello}...", flush=True)
            response = client.models.generate_content(
                model=modello,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.1,
                    tools=[{"google_search": {}}],
                    http_options=types.HttpOptions(timeout=30000)
                )
            )
            testo = response.text.strip()
            if testo.startswith("```json"):
                testo = testo[7:]
            if testo.startswith("```"):
                testo = testo[3:]
            if testo.endswith("```"):
                testo = testo[:-3]
            return testo.strip()
        except Exception as e:
            print(f"Errore su {modello}: {e}", flush=True)
    return None

def main():
    api_key = os.environ.get("GEMINI_API_KEY", "").strip("[] ")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY mancante nei Secrets!")

    with open(JSON_PATH, "r", encoding="utf-8") as f:
        dati = json.load(f)

    ora_attuale = datetime.datetime.now(TZ_MADRID)
    ora_str = ora_attuale.strftime("%H:%M")
    data_ora_str = ora_attuale.strftime("%d/%m/%Y - %H:%M")

    print("Raccolta feed RSS...", flush=True)
    notizie_rss = raccogli_notizie()

    client = genai.Client(api_key=api_key)

    prompt = f"""
Sei il redattore dati di brunorachiele.it per la diretta delle Elezioni Generali in Spagna del 29 novembre 2026 (29-N).
Ora attuale a Madrid: {data_ora_str}.

Stato attuale del JSON del sito:
{json.dumps(dati, ensure_ascii=False)}

Ultime notizie raccolte dai feed RSS spagnoli:
{notizie_rss}

COMPITO:
1. Usa Google Search per verificare i dati ufficiali più recenti del Ministerio del Interior e dei principali media spagnoli (RTVE, El País, El Mundo) sulle Elezioni Generali in Spagna di oggi 29 novembre 2026:
   - Affluenza alle 18:00 (aggiorna il valore v2026 di "Ore 18:00", es. 67.71 o il dato consolidato più recente) e Affluenza Finale dopo le 20:00.
   - Chiusura delle urne (dopo le 20:00 -> stato: "SPOGLIO IN CORSO", a spoglio concluso -> "RISULTATI DEFINITIVI").
   - Avanzamento scrutinio ("scrutinio_perc"), percentuali di voto ("voti_perc") e seggi ("seggi") al Congreso de los Diputados (350 totali) per PP, PSOE, VOX, SUMAR, ERC, JUNTS, EH BILDU, PNV, ALTRI.
2. Non inventare MAI numeri: se un dato non è ancora ufficiale, lascia invariato il valore attuale nel JSON.
3. Se c'è una novità concreta non ancora presente in "live_blog" (nuovo dato affluenza delle 18:00, chiusura urne, exit poll, proiezioni, avanzamento spoglio), aggiungi UN SOLO nuovo elemento in cima alla lista "live_blog" con:
   - "ora": "{ora_str}"
   - "tag": etichetta breve maiuscola (es. "AFFLUENZA 18:00", "CHIUSURA URNE", "EXIT POLL", "SPOGLIO LIVE", "DATO UFFICIALE")
   - "titolo": titolo giornalistico conciso in italiano
   - "testo": 2-3 frasi chiare e oggettive in italiano con i numeri esatti.
   Se non ci sono novità rispetto agli ultimi post già presenti in "live_blog", NON aggiungere duplicati.
4. Aggiorna "meta.ultimo_aggiornamento" a "{data_ora_str}".

Restituisci ESCLUSIVAMENTE il JSON completo e valido, senza testo introduttivo né commenti.
"""

    testo_risposta = chiama_gemini(client, prompt)
    if not testo_risposta:
        dati["meta"]["ultimo_aggiornamento"] = data_ora_str
        with open(JSON_PATH, "w", encoding="utf-8") as f:
            json.dump(dati, f, ensure_ascii=False, indent=2)
        print(f"Orario aggiornato comunque alle {data_ora_str}", flush=True)
        return

    try:
        nuovo_json = json.loads(testo_risposta)
    except json.JSONDecodeError as e:
        print(f"Errore parsing JSON: {e}", flush=True)
        return

    if "meta" in nuovo_json and "partiti" in nuovo_json and "affluenza" in nuovo_json:
        nuovo_json["meta"]["ultimo_aggiornamento"] = data_ora_str
        with open(JSON_PATH, "w", encoding="utf-8") as f:
            json.dump(nuovo_json, f, ensure_ascii=False, indent=2)
        print(f"Aggiornamento completato alle {data_ora_str}", flush=True)
    else:
        print("Struttura JSON non valida, salto il salvataggio.", flush=True)

if __name__ == "__main__":
    main()
