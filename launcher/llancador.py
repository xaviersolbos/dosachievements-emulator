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

from logros_dos import CARPETA, ErrorLogros, desa_json, t

FITXER = os.path.join(CARPETA, "llancador.json")  # rutes d'aquest ordinador
TEMP = os.path.join(CARPETA, "dosbox-config")

CONF = """[sdl]
fullscreen=false
fullresolution=0x0
windowresolution=1280x960
output=openglnb
priority=higher,higher
[dosbox]
machine=svga_s3
memsize={memoria}
[render]
aspect=true
scaler=normal2x
[cpu]
core=auto
cputype=auto
cycles={cicles}
[mixer]
rate=49716
[midi]
mididevice=default
[sblaster]
oplmode=opl3
oplemu=nuked
oplrate=49716
[ipx]
ipx=true
[autoexec]
{autoexec}
"""


# Per a l'emulador propi, que es basa en DOSBox Staging
CONF_PROPI = """[sdl]
fullscreen = false
[dosbox]
machine = svga_s3
memsize = {memoria}
startup_verbosity = quiet
[cpu]
{cicles}[autoexec]
{autoexec}
"""
EMULADOR = os.path.join(CARPETA, "emulador",
                        "dosbox.exe" if sys.platform == "win32" else "dosbox")


def carrega():
    try:
        with open(FITXER, encoding="utf-8") as f:
            d = json.load(f)
        return {"dosbox": str(d.get("dosbox", "")), "jocs": dict(d.get("jocs", {}))}
    except (OSError, ValueError, AttributeError, TypeError):
        return {"dosbox": "", "jocs": {}}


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
    cami = troba(carpeta, ll["programa"])
    if not cami:
        raise ErrorLogros(t(
            f"En aquesta carpeta no hi ha {ll['programa']}. Tria la carpeta on hi ha el joc instal·lat.",
            f"En esta carpeta no está {ll['programa']}. Elige la carpeta donde está instalado el juego."))
    return empremta(cami) == ll["sha256"]


def dosbox_probable(carpeta_joc):
    """El que hi hagi al costat del programa o, si el joc es d'eXoDOS, el seu."""
    exo = os.path.dirname(os.path.dirname(os.path.abspath(carpeta_joc)))
    for c in (os.path.join(CARPETA, "dosbox", "DOSBox.exe"),
              os.path.join(exo, "emulators", "dosbox", "ece4230", "DOSBox.exe")):
        if os.path.isfile(c):
            return c
    return ""


def configuracio(fitxa, carpeta, propi=False):
    ll, carpeta = fitxa["llanca"], os.path.abspath(carpeta)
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
    linies += ["cls", ll["programa"], "exit"]
    if propi:
        c = ll["cicles"]
        return CONF_PROPI.format(
            memoria=ll["memoria"], autoexec="\n".join(linies),
            cicles="" if c == "auto" else f"cpu_cycles = {c}\ncpu_cycles_protected = {c}\n")
    return CONF.format(memoria=ll["memoria"], cicles=ll["cicles"], autoexec="\n".join(linies))


def obre(fitxa, carpeta, dosbox, avis=None):
    """Obre el joc i torna el proces de DOSBox.

    «avis» es el fitxer on l'emulador propi mira si hi ha un logro per mostrar.
    """
    propi = avis is not None
    if not os.path.isfile(dosbox):
        raise ErrorLogros(t("No trobo DOSBox. Torna a indicar on es.",
                            "No se encuentra el emulador. Vuelve a descomprimir el programa entero."))
    os.makedirs(TEMP, exist_ok=True)
    cami = os.path.join(TEMP, f"{fitxa['id']}.conf")
    try:
        # DOSBox llegeix la configuracio en la codificacio de Windows
        with open(cami, "w", encoding="mbcs" if sys.platform == "win32" else "utf-8",
                  errors="strict") as f:
            f.write(configuracio(fitxa, carpeta, propi))
    except UnicodeEncodeError:
        raise ErrorLogros(t(
            "La ruta del joc té lletres que DOSBox no entén. Mou-lo a una carpeta senzilla, com C:\\Jocs.",
            "La ruta del juego tiene letras que DOSBox no entiende. Muévelo a una carpeta como C:\\Juegos."))
    try:
        ordre = ([dosbox, "--noprimaryconf", "--conf", cami] if propi
                 else [dosbox, "-conf", cami, "-noconsole"])
        entorn = {**os.environ, "DOSARCHIEVEMENTS_NOTIFY": avis} if propi else None
        return subprocess.Popen(ordre, cwd=TEMP, env=entorn,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
    except OSError as e:
        raise ErrorLogros(t(f"No s'ha pogut obrir DOSBox: {e}", f"No se ha podido abrir el emulador: {e}"))
