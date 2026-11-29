import json
import socket
import datetime
import zoneinfo
import urllib.request

socket.setdefaulttimeout(12)

JSON_PATH = "spagna/2026/spagna29n.json"
TZ_MADRID = zoneinfo.ZoneInfo("Europe/Madrid")
URL_RISULTATI = "https://resultados-elecciones.rtve.es/datos/congreso/2026/11/resultados/2026-resultados.json"

MAPPA_ID = {
    "PP": {"pp"},
    "PSOE": {"psoe"},
    "VOX": {"vox"},
    "SUMAR": {"fa", "sumar"},
    "F. AMPLIO": {"fa", "sumar"},
    "ERC": {"erc"},
    "JUNTS": {"jxcat"},
    "EH BILDU": {"eh-bildu"},
    "PNV": {"eaj-pnv"},
}

def main():
    with open(JSON_PATH, "r", encoding="utf-8") as f:
        dati = json.load(f)

    ora_attuale = datetime.datetime.now(TZ_MADRID)
    data_ora_str = ora_attuale.strftime("%d/%m/%Y - %H:%M")

    req = urllib.request.Request(
        f"{URL_RISULTATI}?t={int(ora_attuale.timestamp())}",
        headers={"User-Agent": "Mozilla/5.0 (compatible; BrunoRachieleBot/1.0)"}
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        raw = json.loads(resp.read().decode("utf-8", errors="ignore"))

    ris = raw.get("resultados", raw)
    scrut = float(ris.get("escrutado", 0))
    part_finale = ris.get("participacion")
    lista_rtve = ris.get("partidos", [])

    dati["meta"]["scrutinio_perc"] = round(scrut, 2)
    if scrut >= 99.0:
        dati["meta"]["stato"] = "RISULTATI DEFINITIVI"
    elif scrut > 0:
        dati["meta"]["stato"] = "SPOGLIO IN CORSO"

    if part_finale is not None and scrut > 0:
        for item in dati.get("affluenza", []):
            if "finale" in item.get("fascia", "").lower():
                item["v2026"] = round(float(part_finale), 2)

    somma_noti = 0
    for p in dati.get("partiti", []):
        sigla = p.get("sigla", "").upper()
        if sigla == "ALTRI":
            continue
        if sigla == "SUMAR":
            p["sigla"] = "F. AMPLIO"
            p["nome"] = "Frente Amplio (ex Sumar)"

        target_ids = MAPPA_ID.get(sigla, {sigla.lower()})
        trovato = next((x for x in lista_rtve if x.get("id_partido_n") in target_ids), None)
        if trovato:
            p["seggi"] = int(trovato.get("escanos", 0))
            p["voti_perc"] = round(float(trovato.get("porcentaje", 0)), 2)
        somma_noti += p.get("seggi", 0)

    tot_rtve = sum(int(x.get("escanos", 0)) for x in lista_rtve)
    for p in dati.get("partiti", []):
        if p.get("sigla", "").upper() == "ALTRI":
            p["seggi"] = max(0, tot_rtve - somma_noti)

    dati["meta"]["ultimo_aggiornamento"] = data_ora_str

    with open(JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(dati, f, ensure_ascii=False, indent=2)

    print(f"OK {data_ora_str} | Scrutinio: {scrut}% | Affluenza: {part_finale}%", flush=True)

if __name__ == "__main__":
    main()
