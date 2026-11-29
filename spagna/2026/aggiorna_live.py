import re
import json
import socket
import datetime
import zoneinfo
import urllib.request

socket.setdefaulttimeout(12)

JSON_PATH = "spagna/2026/spagna29n.json"
TZ_MADRID = zoneinfo.ZoneInfo("Europe/Madrid")

URL_RISULTATI = "https://resultados-elecciones.rtve.es/datos/congreso/2026/11/resultados/2026-resultados.json"
URL_AFFLUENZA = "https://resultados-elecciones.rtve.es/datos/congreso/2026/11/participacion/2026-participacion.json"

ALIAS_PARTITI = {
    "PP": {"PP"},
    "PSOE": {"PSOE", "PSC", "PSOE-PSC", "PSE-EE"},
    "VOX": {"VOX"},
    "SUMAR": {"SUMAR", "MOVIMIENTO SUMAR", "SMR"},
    "ERC": {"ERC", "ESQUERRA"},
    "JUNTS": {"JUNTS", "JXCAT", "JUNTS PER CATALUNYA"},
    "EH BILDU": {"EH BILDU", "BILDU"},
    "PNV": {"PNV", "EAJ-PNV"},
}

def scarica_json(url):
    try:
        req = urllib.request.Request(
            f"{url}?t={int(datetime.datetime.now().timestamp())}",
            headers={"User-Agent": "Mozilla/5.0 (compatible; BrunoRachieleBot/1.0)"}
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read().decode("utf-8", errors="ignore"))
    except Exception as e:
        print(f"Errore download {url}: {e}", flush=True)
        return None

def parse_float(val):
    if val is None:
        return None
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).replace("%", "").replace(",", ".").strip()
    try:
        return float(s)
    except ValueError:
        return None

def parse_int(val):
    if val is None:
        return None
    if isinstance(val, int):
        return val
    if isinstance(val, float):
        return int(round(val))
    s = re.sub(r"[^\d]", "", str(val))
    return int(s) if s else None

def trova_valore_chiave(obj, chiavi_target):
    """Cerca ricorsivamente la prima chiave corrispondente nel JSON RTVE."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k.lower() in chiavi_target and not isinstance(v, (dict, list)):
                num = parse_float(v)
                if num is not None:
                    return num
        for v in obj.values():
            res = trova_valore_chiave(v, chiavi_target)
            if res is not None:
                return res
    elif isinstance(obj, list):
        for item in obj:
            res = trova_valore_chiave(item, chiavi_target)
            if res is not None:
                return res
    return None

def raccogli_partiti_rtve(obj, trovati):
    """Estrae tutte le voci partito (sigla/nome, seggi, percentuale) ovunque siano annidate."""
    if isinstance(obj, dict):
        nome_raw = None
        for k in ("siglas", "sigla", "nombreCorto", "acronimo", "nombre", "name", "partido", "candidatura"):
            if k in obj and isinstance(obj[k], str) and obj[k].strip():
                nome_raw = obj[k].strip().upper()
                break

        seggi_raw = None
        for k in ("escanos", "escaños", "diputados", "seats", "electos", "obtenidos"):
            if k in obj and not isinstance(obj[k], (dict, list)):
                seggi_raw = parse_int(obj[k])
                if seggi_raw is not None:
                    break

        perc_raw = None
        for k in ("porcentaje", "porcentajeVotos", "pct", "porc", "percent", "votosPorcentaje"):
            if k in obj and not isinstance(obj[k], (dict, list)):
                perc_raw = parse_float(obj[k])
                if perc_raw is not None:
                    break

        if nome_raw and (seggi_raw is not None or perc_raw is not None):
            trovati.append({
                "nome": nome_raw,
                "seggi": seggi_raw,
                "perc": perc_raw
            })

        for v in obj.values():
            raccogli_partiti_rtve(v, trovati)

    elif isinstance(obj, list):
        for item in obj:
            raccogli_partiti_rtve(item, trovati)

def aggiorna_affluenza(dati, json_aff):
    if not json_aff:
        return
    testo_flat = json.dumps(json_aff, ensure_ascii=False)

    # Cerca i blocchi orari tipici dei JSON RTVE (14h, 18h, final/total)
    def cerca_fascia(pattern_chiave):
        m = re.search(pattern_chiave + r'[^\}]{0,160}?"(?:porcentaje|porc|dato|actual|v2026|valor)"\s*:\s*"?(\d{1,2}[,\.]\d{1,2})"?', testo_flat, re.IGNORECASE)
        if m:
            return parse_float(m.group(1))
        return None

    v14 = cerca_fascia(r'(?:14|avance1|primerAvance)')
    v18 = cerca_fascia(r'(?:18|avance2|segundoAvance)')
    vfin = cerca_fascia(r'(?:final|total|escrutado|cierre|participacion)')

    for item in dati.get("affluenza", []):
        fascia = item.get("fascia", "").lower()
        if "14" in fascia and v14 and 30.0 <= v14 <= 80.0:
            item["v2026"] = v14
        elif "18" in fascia and v18 and 40.0 <= v18 <= 85.0:
            item["v2026"] = v18
        elif "finale" in fascia and vfin and 50.0 <= vfin <= 90.0:
            # Aggiorna il finale solo se lo spoglio è partito (> 0%)
            if dati.get("meta", {}).get("scrutinio_perc", 0) > 0:
                item["v2026"] = vfin

def main():
    with open(JSON_PATH, "r", encoding="utf-8") as f:
        dati = json.load(f)

    ora_attuale = datetime.datetime.now(TZ_MADRID)
    data_ora_str = ora_attuale.strftime("%d/%m/%Y - %H:%M")

    json_ris = scarica_json(URL_RISULTATI)
    json_aff = scarica_json(URL_AFFLUENZA)

    if json_ris:
        # 1. Scrutinio % (escrutado)
        scrut = trova_valore_chiave(json_ris, {
            "porcentajeescrutado", "escrutado", "porcescrutado", "pctescrutado", "scrutinio"
        })
        if scrut is not None and 0.0 <= scrut <= 100.0:
            dati["meta"]["scrutinio_perc"] = round(scrut, 2)
            if scrut >= 99.0:
                dati["meta"]["stato"] = "RISULTATI DEFINITIVI"
            elif scrut > 0.0:
                dati["meta"]["stato"] = "SPOGLIO IN CORSO"

        # 2. Estrazione partiti (seggi e % voti)
        voci_rtve = []
        raccogli_partiti_rtve(json_ris, voci_rtve)

        seggi_assegnati_noti = 0
        for p in dati.get("partiti", []):
            sigla = p.get("sigla", "").upper()
            if sigla == "ALTRI":
                continue
            alias = ALIAS_PARTITI.get(sigla, {sigla})

            match_trovato = None
            for v in voci_rtve:
                if v["nome"] in alias or any(a == v["nome"] for a in alias):
                    match_trovato = v
                    break

            if match_trovato:
                if match_trovato["seggi"] is not None and 0 <= match_trovato["seggi"] <= 250:
                    p["seggi"] = match_trovato["seggi"]
                if match_trovato["perc"] is not None and 0.0 <= match_trovato["perc"] <= 70.0:
                    p["voti_perc"] = round(match_trovato["perc"], 2)

            seggi_assegnati_noti += p.get("seggi", 0)

        # Calcola automaticamente "ALTRI" se la somma dei seggi arriva a 350 (o vicino)
        tot_rtve = sum(v["seggi"] for v in voci_rtve if v["seggi"] is not None)
        if tot_rtve >= 340:
            altri_seggi = max(0, 350 - seggi_assegnati_noti)
            for p in dati.get("partiti", []):
                if p.get("sigla", "").upper() == "ALTRI":
                    p["seggi"] = altri_seggi

    # 3. Aggiorna affluenza (14:00, 18:00, Finale)
    aggiorna_affluenza(dati, json_aff)

    dati["meta"]["ultimo_aggiornamento"] = data_ora_str

    with open(JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(dati, f, ensure_ascii=False, indent=2)

    print(
        f"OK {data_ora_str} | Scrutinio: {dati['meta']['scrutinio_perc']}% | "
        f"Seggi PP: {dati['partiti'][0]['seggi']} - PSOE: {dati['partiti'][1]['seggi']}",
        flush=True
    )

if __name__ == "__main__":
    main()
