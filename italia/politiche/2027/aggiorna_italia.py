import json
import os
from datetime import datetime
from zoneinfo import ZoneInfo
import urllib.request

# ==============================================================================
# INCOLLA QUI GLI URL JSON DA ELIGEND0 (F12 -> Network -> Fetch/XHR)
# Lascia "" (vuoto) per i flussi non ancora attivi (es. scrutinio di domenica)
# ==============================================================================
URL_AFFLUENZA = ""
URL_SCRUTINIO_CAMERA = ""
URL_SCRUTINIO_SENATO = ""
# ==============================================================================

PERCORSO_JSON = "italia/politiche/2027/italia.json"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://elezioni.interno.gov.it/"
}

# Mappa delle sigle/nomi ufficiali Eligendo -> Sigle del tuo widget
MAPPA_PARTITI = {
    "FRATELLI D'ITALIA": "FdI",
    "FDI": "FdI",
    "PARTITO DEMOCRATICO": "PD",
    "PD": "PD",
    "MOVIMENTO 5 STELLE": "M5S",
    "M5S": "M5S",
    "FORZA ITALIA": "FI",
    "FI": "FI",
    "LEGA": "LEGA",
    "LEGA SALVINI PREMIER": "LEGA",
    "ALLEANZA VERDI E SINISTRA": "AVS",
    "AVS": "AVS",
    "AZIONE": "AZ",
    "AZ": "AZ",
    "ITALIA VIVA": "IV",
    "IV": "IV"
}

def scarica_json(url):
    if not url or not url.strip():
        return None
    req = urllib.request.Request(url.strip(), headers=HEADERS)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))

def normalizza_sigla(nome_grezzo):
    if not nome_grezzo:
        return "ALTRI"
    chiave = str(nome_grezzo).strip().upper()
    for k, v in MAPPA_PARTITI.items():
        if k in chiave:
            return v
    return "ALTRI"

def aggiorna_affluenza(dati_attuali, raw_aff):
    if not raw_aff:
        return
    # Eligendo restituisce solitamente un blocco nazionale con le rilevazioni orarie (perc_1, perc_2, perc_3, perc_4)
    enti = raw_aff.get("enti") or raw_aff.get("int") or [raw_aff]
    naz = enti[0] if isinstance(enti, list) and len(enti) > 0 else raw_aff

    rilevazioni = [
        naz.get("perc_1") or naz.get("affluenza_1"),
        naz.get("perc_2") or naz.get("affluenza_2"),
        naz.get("perc_3") or naz.get("affluenza_3"),
        naz.get("perc_4") or naz.get("affluenza_4")
    ]

    for idx, val in enumerate(rilevazioni):
        if idx < len(dati_attuali["affluenza"]) and val not in (None, "", 0, "0,00"):
            num = float(str(val).replace(",", "."))
            if num > 0:
                dati_attuali["affluenza"][idx]["v_attuale"] = round(num, 2)

def aggiorna_ramo(dati_attuali, ramo, raw_scrut):
    if not raw_scrut:
        return
    # Aggiornamento sezioni scrutinate
    sez_scrut = raw_scrut.get("sez_perv") or raw_scrut.get("sezioni_scrutinate")
    sez_tot = raw_scrut.get("sez_tot") or raw_scrut.get("sezioni_totali")
    if sez_scrut is not None:
        dati_attuali["meta"][f"sezioni_scrutinate_{ramo}"] = int(sez_scrut)
    if sez_tot is not None:
        dati_attuali["meta"][f"sezioni_totali_{ramo}"] = int(sez_tot)

    # Aggiornamento voti, percentuali e seggi per lista
    liste = raw_scrut.get("liste") or raw_scrut.get("partiti") or []
    if not liste:
        return

    aggregati = {}
    for item in liste:
        nome = item.get("desc_lis") or item.get("nome") or item.get("sigla")
        sigla = normalizza_sigla(nome)
        voti = int(item.get("voti") or 0)
        perc = float(str(item.get("perc") or 0).replace(",", "."))
        seggi = int(item.get("seggi") or item.get("seggi_tot") or 0)

        if sigla not in aggregati:
            aggregati[sigla] = {"voti": 0, "perc": 0.0, "seggi": 0}
        aggregati[sigla]["voti"] += voti
        aggregati[sigla]["perc"] = round(aggregati[sigla]["perc"] + perc, 2)
        aggregati[sigla]["seggi"] += seggi

    for p in dati_attuali[ramo]["partiti"]:
        s = p["sigla"]
        if s in aggregati:
            p["voti"] = aggregati[s]["voti"]
            p["perc"] = aggregati[s]["perc"]
            p["seggi"] = aggregati[s]["seggi"]

def main():
    if not os.path.exists(PERCORSO_JSON):
        raise FileNotFoundError(f"File non trovato: {PERCORSO_JSON}")

    with open(PERCORSO_JSON, "r", encoding="utf-8") as f:
        dati = json.load(f)

    aggiornato = False

    try:
        raw_aff = scarica_json(URL_AFFLUENZA)
        if raw_aff:
            aggiorna_affluenza(dati, raw_aff)
            aggiornato = True
    except Exception as e:
        print(f"[AVVISO] Errore affluenza: {e}")

    try:
        raw_cam = scarica_json(URL_SCRUTINIO_CAMERA)
        if raw_cam:
            aggiorna_ramo(dati, "camera", raw_cam)
            aggiornato = True
    except Exception as e:
        print(f"[AVVISO] Errore scrutinio Camera: {e}")

    try:
        raw_sen = scarica_json(URL_SCRUTINIO_SENATO)
        if raw_sen:
            aggiorna_ramo(dati, "senato", raw_sen)
            aggiornato = True
    except Exception as e:
        print(f"[AVVISO] Errore scrutinio Senato: {e}")

    ora_roma = datetime.now(ZoneInfo("Europe/Rome")).strftime("%H:%M")
    dati["meta"]["ultimo_aggiornamento"] = ora_roma

    scrut_cam = dati["meta"].get("sezioni_scrutinate_camera", 0)
    tot_cam = dati["meta"].get("sezioni_totali_camera", 61591)
    if scrut_cam >= tot_cam and tot_cam > 0:
        dati["meta"]["stato"] = "DEFINITIVO"
    elif scrut_cam > 0:
        dati["meta"]["stato"] = "SPOGLIO LIVE"
    else:
        dati["meta"]["stato"] = "URNE APERTE"

    with open(PERCORSO_JSON, "w", encoding="utf-8") as f:
        json.dump(dati, f, ensure_ascii=False, indent=2)

    print(f"Completato alle {ora_roma} | Dati remoti scaricati: {aggiornato} | Stato: {dati['meta']['stato']}")

if __name__ == "__main__":
    main()
