#!/usr/bin/env python3
"""Gira sul Pi del ponte: avvisa su Telegram (con foto) di riaccensione, pausa, fine, annullamento ed errore della stampa,
e a stampa finita bene, passato il tempo per premere "Lascia accesa" e con l'ugello freddo, spegne la presa Shelly.
Non dipende da nessun PC.

In telegram.env accanto allo script: TELEGRAM_TOKEN, TELEGRAM_CHAT_ID, PRESA (es. http://shellyplugmg3-xxxx.local).
La chiave API si legge da OctoPrint.
Solo sendPhoto/sendMessage: gli aggiornamenti del bot (pulsanti compresi) li legge il bot di casa.
  --autotest   controlla la logica senza toccare niente
  --prova      manda un messaggio di prova con foto
"""
import os, sys, time

OCTO = "http://127.0.0.1:5000"
SCATTO = "http://127.0.0.1:8080/snapshot"
CONFIG_OCTO = "/srv/dati/octoprint/base/config.yaml"
ENV = os.path.join(os.path.dirname(os.path.abspath(__file__)), "telegram.env")
OGNI = 15             # secondi
TEMP_SICURA = 50.0    # sotto: si puo' togliere corrente
ATTESA_SCELTA = 900   # dopo la fine: tempo per premere "Lascia accesa"
# Lo scrive stampante-cmd.py (comando `lascia`); vale per una sola fine di stampa.
LASCIA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lascia-accesa")
ATTESA_MAX = 3600     # oltre: si rinuncia a spegnere e si avvisa
SPENTA = "⚫ Stampante spenta."   # senza foto: a stampante spenta non dice niente
# Pulsanti dell'avviso di pausa: li riceve il bot di casa (modulo stampante.py), che chiede conferma.
PULSANTI = {"inline_keyboard": [[{"text": "Riprendi", "callback_data": "st:riprendi"},
                                 {"text": "Annulla stampa", "callback_data": "st:annulla"},
                                 {"text": "Foto nuova", "callback_data": "st:foto"}]]}
PULSANTI_FINE = {"inline_keyboard": [[{"text": "Lascia accesa", "callback_data": "st:lascia"},
                                      {"text": "Spegni", "callback_data": "st:spegni_dopo"}]]}
OCCUPATA = ("Printing", "Paus", "Cancel", "Finishing", "Resuming", "Starting")


def occupata(stato):
    return stato.startswith(OCCUPATA)


def evento(prima, ora, completamento):
    """Cosa e' successo passando dallo stato `prima` a `ora`; None se niente da dire."""
    if prima is None or not occupata(prima):
        return None
    if ora.startswith("Paus"):
        return None if prima.startswith("Paus") else "pausa"
    if ora == "Operational":
        return "finita" if (completamento or 0) >= 99.9 else "annullata"
    if ora.startswith(("Offline", "Error", "Closed")):
        return "errore"
    return None


def riaccesa(prima, ora):
    """La presa e' passata da spenta ad accesa (None = non letta)."""
    return prima is False and ora is True


def presa_accesa():
    import requests
    try:
        return requests.get(leggi_env()["PRESA"] + "/rpc/Switch.GetStatus?id=0", timeout=10).json()["output"]
    except (requests.RequestException, ValueError, KeyError):
        return None


def spegnimento(stato, ugello, target_ugello, target_piatto, trascorsi, lascia=False):
    """Dopo una stampa finita: 'spegni', 'aspetta', 'lascia' (la sta usando qualcuno) o 'rinuncia'."""
    if lascia or occupata(stato) or target_ugello or target_piatto:
        return "lascia"
    if trascorsi > ATTESA_MAX:
        return "rinuncia"
    if trascorsi >= ATTESA_SCELTA and stato == "Operational" and ugello is not None and ugello < TEMP_SICURA:
        return "spegni"
    return "aspetta"


def autotest():
    assert evento("Printing", "Paused", 40) == "pausa"
    assert evento("Pausing", "Paused", 40) is None
    assert evento("Printing", "Operational", 100.0) == "finita"
    assert evento("Finishing", "Operational", 100.0) == "finita"
    assert evento("Cancelling", "Operational", 40.0) == "annullata"
    assert evento("Cancelling", "Operational", None) == "annullata"
    assert evento("Printing", "Offline after error", 40) == "errore"
    assert evento("Operational", "Offline", None) is None
    assert evento(None, "Operational", 100) is None
    assert evento("Paused", "Printing", 40) is None
    assert spegnimento("Operational", 120, 0, 0, 60) == "aspetta"
    assert spegnimento("Operational", 45, 0, 0, 600) == "aspetta"
    assert spegnimento("Operational", 45, 0, 0, ATTESA_SCELTA) == "spegni"
    assert spegnimento("Operational", 45, 0, 0, ATTESA_SCELTA, True) == "lascia"
    assert spegnimento("Operational", 45, 215, 0, 600) == "lascia"
    assert spegnimento("Printing", 45, 0, 0, 600) == "lascia"
    assert spegnimento("Operational", None, 0, 0, 600) == "aspetta"
    assert spegnimento("Operational", 80, 0, 0, ATTESA_MAX + 1) == "rinuncia"
    assert riaccesa(False, True) and not riaccesa(None, True) and not riaccesa(True, True)
    assert not riaccesa(False, None)
    print("autotest ok")


def leggi_env():
    return dict(r.strip().split("=", 1) for r in open(ENV) if "=" in r and not r.startswith("#"))


def chiave_api():
    import yaml
    return yaml.safe_load(open(CONFIG_OCTO))["api"]["key"]


def manda(testo):
    """True se consegnato. Gli errori non si stampano interi: l'URL contiene il token."""
    import json
    import requests
    env = leggi_env()
    base = f"https://api.telegram.org/bot{env['TELEGRAM_TOKEN']}/"
    chat = env["TELEGRAM_CHAT_ID"]
    foto = None
    con_foto = testo != SPENTA
    try:
        if con_foto:
            r = requests.get(SCATTO, timeout=15)
            if r.ok and r.headers.get("X-UStreamer-Online") != "false":
                foto = r.content
    except requests.RequestException:
        pass
    tasti = PULSANTI if testo.startswith("⏸") else PULSANTI_FINE if testo.startswith("✅") else None
    extra = {"reply_markup": json.dumps(tasti)} if tasti else {}
    try:
        if foto:
            r = requests.post(base + "sendPhoto", data={"chat_id": chat, "caption": testo, **extra},
                              files={"photo": ("stampante.jpg", foto)}, timeout=60)
        else:
            nota = "\n(foto non disponibile)" if con_foto else ""
            r = requests.post(base + "sendMessage", data={"chat_id": chat, "text": testo + nota, **extra}, timeout=30)
        if not r.ok:
            print("Telegram ha risposto", r.status_code, flush=True)
        return r.ok
    except requests.RequestException as e:
        print("Telegram non raggiungibile:", type(e).__name__, flush=True)
        return False


def spegni(sessione):
    import requests
    sessione.post(OCTO + "/api/connection", json={"command": "disconnect"}, timeout=15)  # evita "Offline after error"
    return requests.get(leggi_env()["PRESA"] + "/rpc/Switch.Set?id=0&on=false", timeout=10).ok


def main():
    import requests
    s = requests.Session()
    s.headers["X-Api-Key"] = chiave_api()
    prima, nome, coda, finita_alle = None, "", [], None
    alimentata = None
    while True:
        ora = presa_accesa()
        if riaccesa(alimentata, ora):
            coda.append("🟢 Stampante riaccesa.")
            print("presa riaccesa", flush=True)
        alimentata = alimentata if ora is None else ora
        try:
            j = s.get(OCTO + "/api/job", timeout=15).json()
            stato = j["state"]
            r = s.get(OCTO + "/api/printer", timeout=15)
            temp = r.json().get("temperature", {}) if r.ok else {}
        except (requests.RequestException, ValueError, KeyError):
            time.sleep(OGNI)
            continue
        nome = ((j.get("job") or {}).get("file") or {}).get("name") or nome
        fatto = (j.get("progress") or {}).get("completion")
        e = evento(prima, stato, fatto)
        if e == "pausa":
            coda.append(f"⏸ Stampa in PAUSA al {fatto or 0:.0f}%: {nome}\nControlla la foto, poi riprendi o annulla.")
        elif e == "finita":
            if os.path.exists(LASCIA):
                coda.append(f"✅ Stampa finita: {nome}\nLa lascio accesa, come hai chiesto.")
            else:
                coda.append(f"✅ Stampa finita: {nome}\nSpengo fra {ATTESA_SCELTA // 60} minuti, a ugello freddo.")
            finita_alle = time.time()
        elif e == "annullata":
            coda.append(f"⛔ Stampa annullata: {nome}\nLa stampante resta accesa.")
        elif e == "errore":
            coda.append(f"🔴 Stampa interrotta per un errore ({stato}): {nome}\nControlla la stampante.")
        if e:
            print("evento:", e, nome, flush=True)
        prima = stato

        if finita_alle:
            ugello = temp.get("tool0", {})
            azione = spegnimento(stato, ugello.get("actual"), ugello.get("target"),
                                 temp.get("bed", {}).get("target"), time.time() - finita_alle, os.path.exists(LASCIA))
            if azione == "spegni":
                try:
                    ok = spegni(s)
                except requests.RequestException:
                    ok = False
                if ok:
                    coda.append(SPENTA)
                    finita_alle = None
                    print("presa spenta", flush=True)
            elif azione == "rinuncia":
                coda.append("🔴 Non sono riuscito a spegnere la stampante dopo la stampa: controllala.")
                finita_alle = None
            elif azione == "lascia":
                finita_alle = None
                if os.path.exists(LASCIA):
                    os.remove(LASCIA)  # consumato
                    print("lasciata accesa", flush=True)

        while coda and manda(coda[0]):
            coda.pop(0)
        del coda[:-5]  # senza rete non si accumula all'infinito
        time.sleep(OGNI)


if __name__ == "__main__":
    if "--autotest" in sys.argv:
        autotest()
    elif "--prova" in sys.argv:
        sys.exit(0 if manda("Prova: da ora gli avvisi della stampante arrivano qui.") else 1)
    else:
        main()
