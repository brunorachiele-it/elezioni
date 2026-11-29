import os
import json
import time
import datetime
import zoneinfo
import urllib.parse
import feedparser
from google import genai
from google.genai import types

JSON_PATH = "spagna/2026/spagna29n.json"
TZ_MADRID = zoneinfo.ZoneInfo("Europe/Madrid")

RSS_SOURCES = [
    "https://api.rtve.es/api/tematicas/849/noticias.rss",
    "https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/section/espana/portada",
    "https://news.google.com/rss/search?q=" + urllib.parse.quote("elecciones generales españa 29n participación escrutinio congreso ministerio interior") + "&hl=es&gl=ES&ceid=ES:es",
    "https://news.google.com/rss/search?q=" + urllib.parse.quote("participación 18:00 elecciones españa 29n") + "&hl=es&gl=ES&ceid=ES:es"
]

def raccogli_notizie():
    notizie = []
    for url in RSS_SOURCES:
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries[:12]:
                titolo = entry.get("title", "").strip()
                desc = entry.get("summary", "").strip()
                if titolo:
                    notizie.append(f"- {titolo}: {desc[:250]}")
        except Exception as e:
            print(f"Errore feed {url}: {e}")
    return "\n".join(notizie[:30])

def chiama_gemini(client, prompt):
    modelli = ["gemini-3.8-flash", "gemini-3.8-pro"]
    for modello in modelli:
        for tentativo in range(1, 4):
            try:
                print(f"Chiamata a {modello} (tentativo {tentativo})...")
                response = client.models.generate_content(
                    model=modello,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        temperature=0.1,
                        response_mime_type="application/json"
                    )
                )
                return response.text
            except Exception as e:
                print(f"Avviso su {modello}: {e}")
                if "429" in str(e) or "503" in str(e) or "UNAVAILABLE" in str(e):
                    time.sleep(10)
                else:
                    break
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

    notizie_rss = raccogli_notizie()
    client = genai.Client(api_key=api_key)

    prompt = f"""
Sei il redattore dati di brunorachiele.it per la diretta delle Elezioni Generali in Spagna del 29 novembre 2026 (29-N).
Ora attuale a Madrid: {data_ora_str}.

Stato attuale del JSON del sito:
{json.dumps(dati, ensure_ascii=False)}

Ultime notizie raccolte in tempo reale dai feed RSS spagnoli (RTVE, El País, Google News España):
{notizie_rss}

COMPITO:
1. Analizza le notizie RSS sopra e verifica se riportano NUOVI dati ufficiali del Ministerio del Interior su:
   - Affluenza alle 18:00 (v2026 in "Ore 18:00") o Finale.
   - Chiusura delle urne (dopo le 20:00 -> stato: "SPOGLIO IN CORSO", a spoglio concluso -> "RISULTATI DEFINITIVI").
   - Avanzamento scrutinio ("scrutinio_perc"), percentuali di voto ("voti_perc") e seggi ("seggi") al Congreso de los Diputados (350 totali) per PP, PSOE, VOX, SUMAR, ERC, JUNTS, EH BILDU, PNV, ALTRI.
2. Non inventare MAI numeri: se un dato non è ancora ufficiale nelle notizie, lascia invariato il valore attuale nel JSON.
3. Se nelle notizie c'è una novità concreta non ancora presente in "live_blog" (nuovo dato affluenza, chiusura urne, exit poll, proiezioni, dichiarazioni dei leader), aggiungi UN SOLO nuovo elemento in cima alla lista "live_blog" con:
   - "ora": "{ora_str}"
   - "tag": etichetta breve maiuscola (es. "AFFLUENZA 18:00", "CHIUSURA URNE", "EXIT POLL", "SPOGLIO LIVE", "DATO UFFICIALE")
   - "titolo": titolo giornalistico conciso in italiano
   - "testo": 2-3 frasi chiare e oggettive in italiano con i numeri esatti.
   Se non ci sono novità rispetto agli ultimi post già presenti in "live_blog", NON aggiungere duplicati.
4. Aggiorna "meta.ultimo_aggiornamento" a "{data_ora_str}".

Restituisci ESCLUSIVAMENTE il JSON completo e valido, senza markdown né testo aggiuntivo.
"""

    testo_risposta = chiama_gemini(client, prompt)
    if not testo_risposta:
        dati["meta"]["ultimo_aggiornamento"] = data_ora_str
        with open(JSON_PATH, "w", encoding="utf-8") as f:
            json.dump(dati, f, ensure_ascii=False, indent=2)
        print(f"API temporaneamente occupata: orario aggiornato comunque alle {data_ora_str}")
        return

    nuovo_json = json.loads(testo_risposta)

    if "meta" in nuovo_json and "partiti" in nuovo_json and "affluenza" in nuovo_json:
        nuovo_json["meta"]["ultimo_aggiornamento"] = data_ora_str
        with open(JSON_PATH, "w", encoding="utf-8") as f:
            json.dump(nuovo_json, f, ensure_ascii=False, indent=2)
        print(f"Aggiornamento completato alle {data_ora_str}")
    else:
        print("Struttura JSON non valida, salto il salvataggio.")

if __name__ == "__main__":
    main()
