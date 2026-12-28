"""Obre els jocs amb DOSBox, amb la configuracio amb que es van buscar les adreces.

Les dades de cada joc venen de la web. Per aixo no porten mai ordres lliures: nomes
el nom d'un programa que ja es a la carpeta del joc i uns pocs valors comprovats.
"""
import hashlib
import json
import os
import re
import subprocess
import sys

from logros_dos import AJUSTOS, CARPETA, ErrorLogros, desa_json, t

FITXER = os.path.join(CARPETA, "llancador.json")  # rutes d'aquest ordinador
TEMP = os.path.join(CARPETA, "dosbox-config")

RELATIU = os.path.join("emulador", "dosbox.exe" if sys.platform == "win32" else "dosbox")
EMULADOR = os.path.join(CARPETA, RELATIU)
AVIS = os.path.join(CARPETA, "aviso.bin")  # per aqui l'emulador rep els avisos
TRUC = os.path.join(CARPETA, "truco.bin")  # i per aqui diu que s'ha escrit un truc


def carrega():
    try:
        with open(FITXER, encoding="utf-8") as f:
            d = json.load(f)
        return {"emulador": str(d.get("emulador", "")), "jocs": dict(d.get("jocs", {}))}
    except (OSError, ValueError, AttributeError, TypeError):
        return {"emulador": "", "jocs": {}}


def emulador(d):
    """El nostre emulador: el del costat o el que s'ha indicat. "" si no hi es."""
    return next((c for c in (EMULADOR, d["emulador"]) if os.path.isfile(c)), "")


def desa(d):
    desa_json(FITXER, d)


def troba(carpeta, relatiu):
    """Cami real d'un fitxer sense distingir majuscules, o None."""
    cami = carpeta
    for part in relatiu.split("/"):
        try:
            nom = next(n for n in os.listdir(cami) if n.lower() == part.lower())
        except (OSError, StopIteration):
            return None
        cami = os.path.join(cami, nom)
    return cami


def empremta(cami):
    h = hashlib.sha256()
    with open(cami, "rb") as f:
        while tros := f.read(1 << 20):
            h.update(tros)
    return h.hexdigest()


def versio_correcta(fitxa, carpeta):
    ll = fitxa["llanca"]
    programa = troba(carpeta, "/".join(x for x in (ll.get("subcarpeta"), ll["programa"]) if x))
    cami = troba(carpeta, ll["comprova"]) if "comprova" in ll else programa
    if not programa or not cami:
        raise ErrorLogros(t(
            f"En aquesta carpeta no hi ha {ll['programa']}. Tria la carpeta on hi ha el joc instal·lat.",
            f"En esta carpeta no está {ll['programa']}. Elige la carpeta donde está instalado el juego."))
    return empremta(cami) == ll["sha256"]


def configuracio(fitxa, carpeta):
    ll, carpeta = fitxa["llanca"], os.path.abspath(carpeta)
    ajustos = {"dosbox": [f"memsize = {ll['memoria']}", "startup_verbosity = quiet"],
               "sdl": ["fullscreen = false"]}
    if ll["cicles"] != "auto":
        ajustos["cpu"] = [f"cpu_cycles = {ll['cicles']}", f"cpu_cycles_protected = {ll['cicles']}"]
    for clau, valor in {"machine": "svga_s3", **ll.get("ajustos", {})}.items():
        ajustos.setdefault(AJUSTOS[clau][0], []).append(f"{clau} = {valor}")

    pare, nom = os.path.split(carpeta)
    linies = ["@echo off"]
    # Amb un nom valid a DOS es munta la carpeta de sobre, igual que fa eXoDOS
    if nom and re.fullmatch(r"[A-Za-z0-9_-]{1,8}", nom):
        linies += [f'mount c "{pare}"', "c:", f"cd {nom}"]
    else:
        linies += [f'mount c "{carpeta}"', "c:"]
    cds = [c for c in (troba(carpeta, x) for x in ll.get("cds", [])) if c]
    if cds:
        linies.insert(2, "imgmount d " + " ".join(f'"{c}"' for c in cds) + " -t cdrom")
    if ll.get("subcarpeta"):
        linies.append("cd " + ll["subcarpeta"].replace("/", "\\"))
    linies += ["cls", ("call " if ll["programa"].lower().endswith(".bat") else "") + ll["programa"],
               "exit"]
    return "\n".join([x for seccio, valors in ajustos.items() for x in (f"[{seccio}]", *valors)]
                     + ["[autoexec]", *linies, ""])


def hi_ha_truc():
    """True una sola vegada per cada truc que s'escriu al joc."""
    try:
        os.remove(TRUC)
        return True
    except OSError:
        return False


def obre(fitxa, carpeta, dosbox, avis):
    """Obre el joc i torna el proces de l'emulador.

    «avis» es el fitxer on l'emulador mira si hi ha un logro per mostrar.
    """
    for vell in (avis, avis + ".tmp", TRUC):
        if os.path.exists(vell):
            os.remove(vell)
    if not os.path.isfile(dosbox):
        raise ErrorLogros(t("No trobo DOSBox. Torna a indicar on es.",
                            "No se encuentra el emulador. Vuelve a descomprimir el programa entero."))
    os.makedirs(TEMP, exist_ok=True)
    cami = os.path.join(TEMP, f"{fitxa['id']}.conf")
    try:
        # DOSBox llegeix la configuracio en la codificacio de Windows
        with open(cami, "w", encoding="mbcs" if sys.platform == "win32" else "utf-8",
                  errors="strict") as f:
            f.write(configuracio(fitxa, carpeta))
    except UnicodeEncodeError:
        raise ErrorLogros(t(
            "La ruta del joc té lletres que DOSBox no entén. Mou-lo a una carpeta senzilla, com C:\\Jocs.",
            "La ruta del juego tiene letras que DOSBox no entiende. Muévelo a una carpeta como C:\\Juegos."))
    try:
        return subprocess.Popen([dosbox, "--noprimaryconf", "--conf", cami], cwd=TEMP,
                                env={**os.environ, "DOSARCHIEVEMENTS_NOTIFY": avis,
                                     "DOSARCHIEVEMENTS_CHEATS": ";".join(fitxa.get("trucs", [])),
                                     "DOSARCHIEVEMENTS_CHEAT_FILE": TRUC},
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
    except OSError as e:
        raise ErrorLogros(t(f"No s'ha pogut obrir DOSBox: {e}", f"No se ha podido abrir el emulador: {e}"))
