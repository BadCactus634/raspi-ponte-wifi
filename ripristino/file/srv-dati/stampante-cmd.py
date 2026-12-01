#!/usr/bin/env python3
"""Comandi della stampante 3D per il bot Telegram di casa. Gira sul Pi del ponte.

Lo chiama una chiave SSH che puo' eseguire SOLO questo programma (authorized_keys: restrict,command="..."): il comando
richiesto arriva in SSH_ORIGINAL_COMMAND. Ogni azione ricontrolla lo stato qui, non dove si preme il pulsante.

  stato | foto | file | pausa | riprendi | annulla | accendi | spegni | lascia | spegni_dopo | stampa <nome file>
  --autotest   controlla la logica senza toccare niente

Uscita 0 = fatto (testo, JSON per `file`, immagine per `foto`); 1 = rifiutato o fallito, col motivo.
"""
import json
import os
import sys
import time

OCTO = "http://127.0.0.1:5000"
SCATTO = "http://127.0.0.1:8080/snapshot"
CONFIG_OCTO = "/srv/dati/octoprint/base/config.yaml"
ENV = os.path.join(os.path.dirname(os.path.abspath(__file__)), "telegram.env")   # PRESA=http://...
TEMP_SICURA = 50.0       # sopra: la ventola dell'hotend deve restare accesa
WATT_ALIMENTATA = 2.0
WATT_SCALDA = 40.0
LASCIA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lascia-accesa")   # lo legge stampante-guardia.py
OCCUPATA = ("Printing", "Paus", "Cancel", "Finishing", "Resuming", "Starting", "Transfer")


class Rifiuto(Exception):
    pass


def occupata(stato):
    return stato.startswith(OCCUPATA)


def blocco(azione, stato, temp=None, watt=0.0):
    """Perche' l'azione NON si puo' fare adesso; None se si puo'. `stato` None = OctoPrint non risponde."""
    if azione == "spegni":
        if stato is None:
            return "OctoPrint non risponde: non so se sta stampando."
        if occupata(stato):
            return f"La stampante e' occupata ({stato})."
        if temp is not None and temp > TEMP_SICURA:
            return f"Ugello a {temp:.0f} gradi: aspetta che scenda sotto {TEMP_SICURA:.0f}."
        if temp is None and watt > WATT_SCALDA:
            return f"Non leggo la temperatura e la presa assorbe {watt:.0f} W."
        return None
    if stato is None:
        return "OctoPrint non risponde."
    serve = {"pausa": ("Printing",), "riprendi": ("Paused",), "annulla": ("Printing", "Paused"),
             "stampa": ("Operational",)}[azione]
    if stato not in serve:
        return f"Ora non si puo': la stampante e' in stato «{stato}»."
    return None


def durata(secondi):
    if secondi is None:
        return "?"
    ore, resto = divmod(int(secondi), 3600)
    return f"{ore} h {resto // 60} min" if ore else f"{resto // 60} min"


def sessione():
    import requests
    import yaml
    s = requests.Session()
    s.headers["X-Api-Key"] = yaml.safe_load(open(CONFIG_OCTO))["api"]["key"]
    return s


def presa(percorso):
    import requests
    base = dict(r.strip().split("=", 1) for r in open(ENV) if "=" in r and not r.startswith("#"))["PRESA"]
    r = requests.get(f"{base}/rpc/{percorso}", timeout=10)
    r.raise_for_status()
    return r.json()


def leggi(s):
    """(stato o None, temperature, job)."""
    import requests
    try:
        c = s.get(OCTO + "/api/connection", timeout=15).json()["current"]["state"]
        r = s.get(OCTO + "/api/printer", timeout=15)
        temp = r.json().get("temperature", {}) if r.ok else {}
        job = s.get(OCTO + "/api/job", timeout=15).json()
    except (requests.RequestException, ValueError, KeyError):
        return None, {}, {}
    return c, temp, job


def elenco(s):
    """Gli ultimi file caricati, dal piu' recente."""
    files = s.get(OCTO + "/api/files/local?recursive=true", timeout=30).json()["files"]
    gcode = [f for f in files if f.get("type") == "machinecode"]
    gcode.sort(key=lambda f: f.get("date") or 0, reverse=True)
    return [{"nome": f["path"], "durata": durata((f.get("gcodeAnalysis") or {}).get("estimatedPrintTime"))}
            for f in gcode[:8]]


def ordina(s, percorso, dati):
    r = s.post(OCTO + percorso, json=dati, timeout=30)
    if r.status_code >= 300:
        raise Rifiuto(f"OctoPrint ha risposto {r.status_code}.")


def pallino(stato):
    """Colore a colpo d'occhio."""
    if stato is None or stato.startswith(("Offline", "Closed")):
        return "⚫"
    if stato.startswith("Error"):
        return "🔴"
    if stato.startswith("Paus"):
        return "🟡"
    return "🔵" if occupata(stato) else "🟢"


def testo_stato(s):
    stato, temp, job = leggi(s)
    righe = []
    try:
        p = presa("Switch.GetStatus?id=0")
        righe.append(f"Presa: {'accesa' if p['output'] else 'spenta'} ({p.get('apower', 0):.0f} W)")
    except Exception:
        righe.append("Presa: non raggiungibile")
    righe.append(f"{pallino(stato)} Stampante: {stato or 'OctoPrint non risponde'}")
    if temp:
        righe.append(f"Ugello {temp.get('tool0', {}).get('actual', 0):.0f} / piatto "
                     f"{temp.get('bed', {}).get('actual', 0):.0f} gradi")
    righe.append("A fine stampa: " + ("resta accesa" if os.path.exists(LASCIA) else "si spegne"))
    if stato and occupata(stato):
        prog = job.get("progress") or {}
        righe.append(f"File: {job['job']['file']['name']}")
        righe.append(f"Fatto {prog.get('completion') or 0:.0f}%, mancano {durata(prog.get('printTimeLeft'))}")
    return "\n".join(righe)


def accendi(s):
    p = presa("Switch.GetStatus?id=0")
    appena = not p["output"] or p.get("apower", 0) < WATT_ALIMENTATA
    if not p["output"]:
        presa("Switch.Set?id=0&on=true")
    if appena:
        time.sleep(10)  # avvio della stampante
    stato = leggi(s)[0]
    if stato is None:
        raise Rifiuto("Presa accesa, ma OctoPrint non risponde.")
    # Collegarsi resetta la stampante: dopo un errore lo si fa solo se e' appena stata alimentata.
    if stato.startswith(("Closed", "Offline", "Error")):
        if stato != "Closed" and not appena:
            raise Rifiuto(f"OctoPrint «{stato}» a stampante gia' alimentata: controllala di persona o dal PC.")
        ordina(s, "/api/connection", {"command": "connect", "port": "/dev/ttyACM0", "baudrate": 115200})
        for _ in range(15):
            time.sleep(3)
            stato = leggi(s)[0]
            if stato == "Operational":
                break
    if stato != "Operational" and not occupata(stato or ""):
        raise Rifiuto(f"Presa accesa, stampante «{stato}».")
    return f"🟢 Stampante accesa ({stato})."


def spegni(s):
    p = presa("Switch.GetStatus?id=0")
    if not p["output"]:
        return "⚫ La presa era gia' spenta."
    stato, temp, _ = leggi(s)
    motivo = blocco("spegni", stato, temp.get("tool0", {}).get("actual"), p.get("apower", 0.0))
    if motivo:
        raise Rifiuto("Non spengo. " + motivo)
    ordina(s, "/api/connection", {"command": "disconnect"})  # evita "Offline after error"
    presa("Switch.Set?id=0&on=false")
    return "⚫ Stampante spenta."


def spegni_dopo(s):
    """Annulla "lascia accesa"; a stampante ferma spegne subito (coi controlli di spegni)."""
    if os.path.exists(LASCIA):
        os.remove(LASCIA)
    stato = leggi(s)[0]
    if stato and occupata(stato):
        return "⚫ Alla fine della stampa la spengo."
    return spegni(s)


def esegui(comando, s):
    nome, _, arg = comando.strip().partition(" ")
    if nome == "stato":
        return testo_stato(s)
    if nome == "file":
        return json.dumps(elenco(s))
    if nome == "accendi":
        return accendi(s)
    if nome == "spegni":
        return spegni(s)
    if nome == "lascia":
        open(LASCIA, "w").close()
        return "🟢 Alla fine della stampa la lascio accesa."
    if nome == "spegni_dopo":
        return spegni_dopo(s)
    if nome not in ("pausa", "riprendi", "annulla", "stampa"):
        raise Rifiuto("Comando sconosciuto.")
    motivo = blocco(nome, leggi(s)[0])
    if motivo:
        raise Rifiuto(motivo)
    if nome == "stampa":
        if arg not in [f["nome"] for f in elenco(s)]:
            raise Rifiuto("File non trovato fra gli ultimi caricati.")
        from urllib.parse import quote
        ordina(s, "/api/files/local/" + quote(arg), {"command": "select", "print": True})
        return f"🔵 Stampa avviata: {arg}"
    if nome == "annulla":
        ordina(s, "/api/job", {"command": "cancel"})
        return "⛔ Stampa annullata."
    ordina(s, "/api/job", {"command": "pause", "action": "pause" if nome == "pausa" else "resume"})
    return "🟡 Stampa in pausa." if nome == "pausa" else "🔵 Stampa ripresa (prima riscalda l'ugello)."


def autotest():
    assert blocco("pausa", "Printing") is None and blocco("pausa", "Paused")
    assert blocco("riprendi", "Paused") is None and blocco("riprendi", "Printing") and blocco("riprendi", "Operational")
    assert blocco("annulla", "Printing") is None and blocco("annulla", "Paused") is None
    assert blocco("annulla", "Operational") and blocco("annulla", None)
    assert blocco("stampa", "Operational") is None and blocco("stampa", "Printing") and blocco("stampa", "Paused")
    assert blocco("spegni", "Operational", 30) is None
    for stato in ("Printing", "Paused", "Pausing", "Cancelling", "Finishing"):
        assert blocco("spegni", stato, 30), stato
    assert blocco("spegni", "Operational", 90) and blocco("spegni", None)
    assert blocco("spegni", "Closed", None, 80) and blocco("spegni", "Closed", None, 5) is None
    assert durata(4380) == "1 h 13 min" and durata(1500) == "25 min" and durata(None) == "?"

    class Finta:
        def post(self, *a, **k):
            raise AssertionError("un comando sconosciuto non deve scrivere")
    for cattivo in ("", "rm -rf /", "stato; reboot"):
        try:
            esegui(cattivo, Finta())
        except Rifiuto:
            continue
        raise AssertionError(cattivo)
    assert [pallino(x) for x in (None, "Error", "Paused", "Printing", "Operational")] == list("⚫🔴🟡🔵🟢")
    print("autotest ok")


def main():
    if "--autotest" in sys.argv:
        return autotest()
    comando = os.environ.get("SSH_ORIGINAL_COMMAND") or " ".join(sys.argv[1:])
    try:
        if comando.strip() == "foto":
            import requests
            r = requests.get(SCATTO, timeout=15)
            if not r.ok or r.headers.get("X-UStreamer-Online") == "false":
                raise Rifiuto("Webcam senza segnale.")
            sys.stdout.buffer.write(r.content)
        else:
            print(esegui(comando, sessione()))
    except Rifiuto as e:
        print(e)
        sys.exit(1)
    except Exception as e:  # il messaggio intero puo' contenere indirizzi
        print(f"Errore: {type(e).__name__}")
        sys.exit(1)


if __name__ == "__main__":
    main()
