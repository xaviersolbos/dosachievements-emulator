"""Logros DOS, aplicacio del jugador: segueix el joc, desbloqueja els logros i els
envia a la web. Per crear logros hi ha creador.py, que no es publica.

Nomes LLEGEIX la memoria de DOSBox; no hi escriu mai.
Necessita Python 3.9 o superior, sense cap paquet extra.
"""
import ctypes
import hashlib
import json
import os
import re
import struct
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request

# Empaquetat com a .exe, les dades van al costat de l'executable
CARPETA = os.path.dirname(os.path.abspath(
    sys.executable if getattr(sys, "frozen", False) else __file__))
CARPETA_JOCS = os.path.join(CARPETA, "jocs")
CARPETA_IMATGES = os.path.join(CARPETA_JOCS, "img")
MAX_IMATGE = 300_000  # bytes
FITXER_PROGRES = os.path.join(CARPETA, "progres.json")
FITXER_COMPTE = os.path.join(CARPETA, "compte.json")  # privat: conte la clau
FITXER_SERVIDOR = os.path.join(CARPETA, "servidor.txt")

# Cal pujar-la quan canvia el programa, perque els jugadors en rebin l'avis
VERSIO = 14

TIPUS = {"u8": "<B", "u16": "<H", "u32": "<I"}
# Els mateixos, pero amb una adreca virtual: alguns jocs mouen les seves pagines de memoria
VIRTUALS = {"v8": "u8", "v16": "u16", "v32": "u32"}
MAX_RAM = 64 * 1024 * 1024
MB = 1024 * 1024


IDIOMA = "ca"  # el creador es en catala; l'aplicacio dels jugadors el canvia a "es" o "en"


def t(ca, es, en):
    return {"es": es, "en": en}.get(IDIOMA, ca)


def localitza(fitxa):
    """La fitxa amb els textos en angles, si l'idioma es aquest i n'hi ha."""
    if IDIOMA != "en":
        return fitxa
    return {**fitxa, **fitxa.get("en", {}),
            "logros": [{**l, **l.get("en", {})} for l in fitxa["logros"]]}


class ErrorLogros(Exception):
    """Error amb un missatge pensat per a l'usuari."""


# --------------------------------------------------------------- processos

class ProcesWindows:
    def __init__(self, pid):
        from ctypes import wintypes as w
        self.k = k = ctypes.WinDLL("kernel32", use_last_error=True)

        class MBI(ctypes.Structure):
            _fields_ = [("BaseAddress", ctypes.c_void_p),
                        ("AllocationBase", ctypes.c_void_p),
                        ("AllocationProtect", w.DWORD),
                        ("PartitionId", w.WORD),
                        ("RegionSize", ctypes.c_size_t),
                        ("State", w.DWORD),
                        ("Protect", w.DWORD),
                        ("Type", w.DWORD)]
        self.MBI = MBI
        k.OpenProcess.restype = w.HANDLE
        k.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
        k.CloseHandle.argtypes = [w.HANDLE]
        k.VirtualQueryEx.restype = ctypes.c_size_t
        k.VirtualQueryEx.argtypes = [w.HANDLE, ctypes.c_void_p,
                                     ctypes.POINTER(MBI), ctypes.c_size_t]
        k.ReadProcessMemory.restype = w.BOOL
        k.ReadProcessMemory.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
                                        ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
        # PROCESS_QUERY_INFORMATION | PROCESS_VM_READ: nomes lectura
        self.h = k.OpenProcess(0x0400 | 0x0010, False, pid)
        if not self.h:
            raise ErrorLogros("Windows no deixa llegir DOSBox. Si el joc s'ha obert "
                              "com a administrador, obre aquest programa igual.")

    def regions(self):
        adr, mbi = 0, self.MBI()
        while self.k.VirtualQueryEx(self.h, adr, ctypes.byref(mbi), ctypes.sizeof(mbi)):
            base = mbi.BaseAddress or 0
            # MEM_COMMIT, llegible i escrivible, sense PAGE_GUARD
            if (mbi.State == 0x1000 and mbi.Protect & (0x04 | 0x08 | 0x40 | 0x80)
                    and not mbi.Protect & 0x100):
                yield base, mbi.RegionSize
            adr = base + mbi.RegionSize
            if adr >= 1 << 63:
                break

    def llegeix(self, adr, mida):
        buf = ctypes.create_string_buffer(mida)
        n = ctypes.c_size_t(0)
        ok = self.k.ReadProcessMemory(self.h, adr, buf, mida, ctypes.byref(n))
        return buf.raw if ok and n.value == mida else None

    def tanca(self):
        if self.h:
            self.k.CloseHandle(self.h)
            self.h = None

    @staticmethod
    def llista():
        from ctypes import wintypes as w
        k = ctypes.WinDLL("kernel32", use_last_error=True)

        class PE(ctypes.Structure):
            _fields_ = [("dwSize", w.DWORD), ("cntUsage", w.DWORD),
                        ("th32ProcessID", w.DWORD),
                        ("th32DefaultHeapID", ctypes.c_size_t),
                        ("th32ModuleID", w.DWORD), ("cntThreads", w.DWORD),
                        ("th32ParentProcessID", w.DWORD),
                        ("pcPriClassBase", w.LONG), ("dwFlags", w.DWORD),
                        ("szExeFile", w.WCHAR * 260)]
        k.CreateToolhelp32Snapshot.restype = w.HANDLE
        k.CreateToolhelp32Snapshot.argtypes = [w.DWORD, w.DWORD]
        k.Process32FirstW.argtypes = [w.HANDLE, ctypes.POINTER(PE)]
        k.Process32NextW.argtypes = [w.HANDLE, ctypes.POINTER(PE)]
        k.CloseHandle.argtypes = [w.HANDLE]
        snap = k.CreateToolhelp32Snapshot(2, 0)
        pe = PE()
        pe.dwSize = ctypes.sizeof(PE)
        res = []
        ok = k.Process32FirstW(snap, ctypes.byref(pe))
        while ok:
            res.append((pe.th32ProcessID, pe.szExeFile))
            ok = k.Process32NextW(snap, ctypes.byref(pe))
        k.CloseHandle(snap)
        return res


class ProcesLinux:
    def __init__(self, pid):
        self.pid = pid
        try:
            self.f = open(f"/proc/{pid}/mem", "rb", 0)
        except OSError as e:
            raise ErrorLogros(f"No es pot llegir DOSBox: {e}")

    def regions(self):
        with open(f"/proc/{self.pid}/maps") as f:
            for linia in f:
                p = linia.split()
                if p[1].startswith("rw"):
                    a, b = (int(x, 16) for x in p[0].split("-"))
                    yield a, b - a

    def llegeix(self, adr, mida):
        try:
            self.f.seek(adr)
            d = self.f.read(mida)
            return d if len(d) == mida else None
        except (OSError, ValueError, OverflowError):
            return None

    def tanca(self):
        self.f.close()

    @staticmethod
    def llista():
        res = []
        for p in os.listdir("/proc"):
            if p.isdigit():
                try:
                    with open(f"/proc/{p}/comm") as f:
                        res.append((int(p), f.read().strip()))
                except OSError:
                    pass
        return res


Proces = ProcesWindows if sys.platform == "win32" else ProcesLinux

# A l'adreca FFFF0 de tot PC hi ha el salt d'arrencada i la data de la BIOS.
# Trobar-lo ens diu on comenca la memoria del PC emulat, i aixi les adreces
# son relatives al joc i no canvien cada cop que s'obre DOSBox.
SIGNATURA = re.compile(rb"\xea..\x00\xf0\d\d/\d\d/\d\d", re.S)


class Joc:
    """Memoria del PC emulat per un DOSBox obert."""

    def __init__(self, pid, nom):
        self.pid, self.nom = pid, nom
        self.p = Proces(pid)
        self.base, self.mida = self._troba_ram()

    @classmethod
    def connecta(cls):
        trobats = [(pid, n) for pid, n in Proces.llista() if "dosbox" in n.lower()]
        if not trobats:
            raise ErrorLogros("No trobo cap DOSBox obert. Obre primer el joc.")
        ultim = None
        for pid, nom in trobats:
            try:
                return cls(pid, nom)
            except ErrorLogros as e:
                ultim = e
        raise ultim

    def _troba_ram(self):
        # Ajunta regions contigues
        blocs = []
        for a, m in self.p.regions():
            if blocs and blocs[-1][0] + blocs[-1][1] == a:
                blocs[-1][1] += m
            else:
                blocs.append([a, m])
        millor = None
        for a, m in blocs:
            if m < MB:
                continue
            pos = 0
            while pos < m:
                tros = self.p.llegeix(a + pos, min(4 * MB + 32, m - pos))
                if tros:
                    for hit in SIGNATURA.finditer(tros):
                        base = a + pos + hit.start() - 0xFFFF0
                        if base >= a:
                            mida = min(a + m - base, MAX_RAM)
                            if millor is None or mida > millor[1]:
                                millor = (base, mida)
                pos += 4 * MB
        if not millor:
            self.p.tanca()
            raise ErrorLogros("He trobat DOSBox pero no la memoria del joc. Espera que "
                              "el joc hagi arrencat i torna-ho a provar.")
        return millor

    def valor(self, adr, tipus):
        fmt = TIPUS[tipus]
        d = self.p.llegeix(self.base + adr, struct.calcsize(fmt))
        return struct.unpack(fmt, d)[0] if d else None

    def valors(self, fitxa):
        """Valor actual de cada variable del joc; None si no es pot saber."""
        ara = {}
        # Primer les que no depenen de cap altra
        for nom, v in sorted(fitxa["variables"].items(), key=lambda x: "index" in x[1]):
            ara[nom] = None
            if not v.get("adreca"):
                continue
            adr, tipus = int(v["adreca"], 16), v["tipus"]
            if "index" in v:  # una taula amb un valor per jugador
                i = ara[v["index"]]
                if i is None or i > 15:
                    continue
                adr += i * struct.calcsize(TIPUS[VIRTUALS.get(tipus, tipus)])
            if tipus in VIRTUALS:
                # La taula de pagines del joc diu on es ara cada tros de 4 KB
                p = self.valor(int(fitxa["pagines"], 16) + (adr >> 12) * 4, "u32")
                if not p or not p & 1:
                    continue
                adr, tipus = (p & ~0xFFF) | (adr & 0xFFF), VIRTUALS[tipus]
            ara[nom] = self.valor(adr, tipus)
        return ara

    def viu(self):
        return bool(SIGNATURA.match(self.p.llegeix(self.base + 0xFFFF0, 13) or b""))

    def tanca(self):
        self.p.tanca()


# ------------------------------------------------------------------ logros

OPS = {
    "==": lambda a, b: a == b, "!=": lambda a, b: a != b,
    ">": lambda a, b: a > b, ">=": lambda a, b: a >= b,
    "<": lambda a, b: a < b, "<=": lambda a, b: a <= b,
}


# Quantes lectures (10 per segon) abasta una pujada o baixada "de cop".
# Alguns jocs mouen el comptador a poc a poc en lloc de canviar-lo de cop.
FINESTRA = 20
# Lectures que s'espera en entrar a una partida, mentre el joc carrega els valors
MARGE = 30


def compleix(cond, ara, abans, historia):
    """True/False, o None si encara falten dades."""
    v = ara.get(cond["variable"])
    if v is None:
        return None
    op, ref = cond["op"], cond["valor"]
    if op in ("puja", "baixa"):
        h = historia.get(cond["variable"])
        if not h:
            return None
        return v - min(h) >= ref if op == "puja" else max(h) - v >= ref
    if ref == "anterior":
        ref = abans.get(cond["variable"])
        if ref is None:
            return None
    return OPS[op](v, ref)


class Seguidor:
    """Comprova les condicions a cada lectura.

    Un logro nomes salta si abans l'hem vist SENSE complir: aixi no es
    desbloqueja sol perque la condicio ja era certa en comencar a seguir.
    """

    def __init__(self, fitxa, fets):
        self.fitxa, self.fets = fitxa, set(fets)
        self.espera = 0
        self.reinicia()

    def reinicia(self):
        self.abans, self.armat, self.compte = {}, set(), {}
        self.historia, self.baixada, self.estats = {}, {}, {}

    def pas(self, ara):
        p = self.fitxa.get("partida")
        if p:
            # Fora de la partida la memoria conserva valors vells: no compten
            dins = ara.get(p["variable"]) == p["valor"]
            if not dins:
                self.espera = MARGE
            if not dins or self.espera:
                self.espera -= dins
                self.reinicia()
                self.estats = {l["id"]: "Començant la partida" if dins else "Fora de la partida"
                               for l in self.fitxa["logros"]}
                return []
        nous = []
        for l in self.fitxa["logros"]:
            i = l["id"]
            if i in self.fets:
                continue
            res = [compleix(c, ara, self.abans, self.historia) for c in l["condicions"]]
            if not res or None in res:
                falta = any(ara.get(c["variable"]) is None for c in l["condicions"])
                self.estats[i] = "Falta una adreça" if falta else "Esperant"
                continue
            n = l.get("vegades", 1)
            self.estats[i] = "Esperant" if n == 1 else f"{self.compte.get(i, 0)} de {n}"
            if any(compleix(c, ara, self.abans, self.historia) for c in l.get("pausa_si", [])):
                self.estats[i] = "En pausa"
                continue
            if any(compleix(c, ara, self.abans, self.historia) for c in l.get("reinicia_si", [])):
                self.compte[i] = 0
                continue
            if not all(res):
                self.armat.add(i)
            elif i in self.armat:
                self.compte[i] = self.compte.get(i, 0) + 1
                self.armat.discard(i)  # cal deixar de complir per tornar a comptar
                if self.compte[i] >= l.get("vegades", 1):
                    self.fets.add(i)
                    nous.append(l)
            elif not self.compte.get(i):
                self.estats[i] = "Ja ho tenies: baixa i torna-hi"
        for nom, v in ara.items():
            if v is None:
                self.historia.pop(nom, None)
                continue
            h = self.historia.setdefault(nom, [])
            if h:
                self.baixada[nom] = max(self.baixada.get(nom, 0), max(h) - v)
            h.append(v)
            del h[:-FINESTRA]
        self.abans = dict(ara)
        return nous


# Ajustos de l'emulador que pot portar un joc: seccio i valors que s'accepten
AJUSTOS = {
    "machine": ("dosbox", {"hercules", "cga_mono", "cga", "pcjr", "tandy", "ega", "svga_s3",
                           "svga_et3000", "svga_et4000", "svga_paradise", "vesa_nolfb", "vesa_oldvbe"}),
    "core": ("cpu", {"auto", "normal", "simple", "dynamic"}),
    "cputype": ("cpu", {"auto", "386", "386_fast", "386_prefetch", "486", "pentium", "pentium_mmx"}),
    "sbtype": ("sblaster", {"gb", "sb1", "sb2", "sbpro1", "sbpro2", "sb16", "ess", "none"}),
    "sbbase": ("sblaster", {"220", "240", "260", "280", "2a0", "2c0", "2e0", "300"}),
    "irq": ("sblaster", {"3", "5", "7", "9", "10", "11", "12"}),
    "dma": ("sblaster", {"0", "1", "3", "5", "6", "7"}),
    "hdma": ("sblaster", {"0", "1", "3", "5", "6", "7"}),
    "oplmode": ("sblaster", {"auto", "opl2", "dualopl2", "opl3", "opl3gold", "esfm", "none"}),
    "gus": ("gus", {"on", "off"}),
    "gusbase": ("gus", {"210", "220", "230", "240", "250", "260"}),
    "gusirq": ("gus", {"2", "3", "5", "7", "11", "12", "15"}),
    "gusdma": ("gus", {"1", "3", "5", "6", "7"}),
    "tandy": ("speaker", {"auto", "on", "psg", "off"}),
    "lpt_dac": ("speaker", {"none", "disney", "covox", "ston1"}),
    "ps1audio": ("speaker", {"on", "off"}),
    "joysticktype": ("joystick", {"auto", "2axis", "4axis", "4axis_2", "fcs", "ch", "hidden", "disabled"}),
    "timed": ("joystick", {"on", "off"}),
    "xms": ("dos", {"on", "off"}),
    "ems": ("dos", {"on", "off", "emsboard", "emm386"}),
    "umb": ("dos", {"on", "off"}),
}


def valida_llanca(ll, nom):
    """Les dades per obrir el joc no poden portar ordres ni sortir de la seva carpeta."""
    def es(v, patro):
        return isinstance(v, str) and re.fullmatch(patro, v)
    part, curt = r"[A-Za-z0-9_-][A-Za-z0-9_. -]*", r"[A-Za-z0-9_-]{1,8}"
    cds, ajustos = ll.get("cds", []), ll.get("ajustos", {})
    if not (es(ll["programa"], rf"{curt}\.(?i:exe|com|bat)")
            and es(ll.get("so", "A.EXE"), rf"{curt}\.(?i:exe|com|bat)")
            and es(ll.get("subcarpeta", ""), rf"({curt}(/{curt})*)?")
            and es(ll.get("comprova", "A.EXE"), rf"({part}/)*{part}")
            and es(ll["sha256"], r"[0-9a-f]{64}")
            and type(ll["memoria"]) is int and 1 <= ll["memoria"] <= 64
            and es(ll["cicles"], r"auto|max|\d{2,6}")
            and isinstance(cds, list)
            and all(es(c, rf"({part}/)*{part}\.(?i:cue|iso)") for c in cds)
            and isinstance(ajustos, dict)
            and all(k in AJUSTOS and isinstance(v, str) and v in AJUSTOS[k][1]
                    for k, v in ajustos.items())):
        raise ErrorLogros(f"{nom}: les dades per obrir el joc son incorrectes.")


def textos_be(d, camps):
    """Els textos en angles nomes poden canviar aquests camps."""
    en = d.get("en", {})
    return isinstance(en, dict) and all(k in camps and isinstance(v, str) and v for k, v in en.items())


def valida(fitxa, nom):
    """Comprova una fitxa abans de fer-la servir; pot venir de la web."""
    try:
        ids = set()
        for camp in (fitxa["id"], fitxa["joc"]):
            if not isinstance(camp, str) or not camp:
                raise ErrorLogros(f"{nom}: falta l'id o el nom del joc.")
        for v in fitxa["variables"].values():
            if v["tipus"] not in TIPUS and v["tipus"] not in VIRTUALS:
                raise ErrorLogros(f"{nom}: tipus desconegut: {v['tipus']}")
            if v.get("adreca") and not re.fullmatch(r"0x[0-9A-Fa-f]{1,8}", v["adreca"]):
                raise ErrorLogros(f"{nom}: adreca incorrecta: {v['adreca']}")
            if v["tipus"] in VIRTUALS and "pagines" not in fitxa:
                raise ErrorLogros(f"{nom}: falta l'adreca de la taula de pagines.")
            if "index" in v and "index" in fitxa["variables"][v["index"]]:
                raise ErrorLogros(f"{nom}: l'index '{v['index']}' no es pot fer servir.")
        if not re.fullmatch(r"0x[0-9A-Fa-f]{1,8}", fitxa.get("pagines", "0x0")):
            raise ErrorLogros(f"{nom}: adreca de la taula de pagines incorrecta.")
        p = fitxa.get("partida")
        if p is not None and (p["variable"] not in fitxa["variables"]
                              or not isinstance(p["valor"], int)):
            raise ErrorLogros(f"{nom}: les dades de «en partida» son incorrectes.")
        if not textos_be(fitxa, ("joc",)):
            raise ErrorLogros(f"{nom}: el nom en angles es incorrecte.")
        if "portada" in fitxa and not (isinstance(fitxa["portada"], str)
                                       and re.fullmatch(r"[0-9a-f]{64}", fitxa["portada"])):
            raise ErrorLogros(f"{nom}: portada incorrecta.")
        # Imatges de perfil: {id del logro, o "*" per a tots els del joc: imatge}
        if not all(isinstance(x, str) and re.fullmatch(r"[0-9a-f]{64}", x)
                   for x in fitxa.get("avatars", {}).values()):
            raise ErrorLogros(f"{nom}: imatge de perfil incorrecta.")
        trucs = fitxa.get("trucs", [])
        if not (isinstance(trucs, list) and len(trucs) <= 100
                and all(isinstance(x, str) and re.fullmatch(r"[a-z0-9][a-z0-9 ]{2,38}", x)
                        for x in trucs)):
            raise ErrorLogros(f"{nom}: els trucs nomes poden tenir lletres sense accents, "
                              "numeros i espais, i com a minim 3 caracters.")
        if "llanca" in fitxa:
            valida_llanca(fitxa["llanca"], nom)
        for l in fitxa["logros"]:
            if not all(isinstance(l[c], str) for c in ("id", "titol", "descripcio")):
                raise ErrorLogros(f"{nom}: hi ha un logro amb textos incorrectes.")
            if not textos_be(l, ("titol", "descripcio")):
                raise ErrorLogros(f"{nom}: hi ha un logro amb textos en angles incorrectes.")
            if "imatge" in l and not (isinstance(l["imatge"], str)
                                      and re.fullmatch(r"[0-9a-f]{64}", l["imatge"])):
                raise ErrorLogros(f"{nom}: imatge incorrecta a '{l['titol']}'.")
            if l["id"] in ids:
                raise ErrorLogros(f"{nom}: l'id '{l['id']}' esta repetit.")
            ids.add(l["id"])
            if not isinstance(l["punts"], int) or not isinstance(l.get("vegades", 1), int):
                raise ErrorLogros(f"{nom}: punts o vegades incorrectes a '{l['titol']}'.")
            for c in (l["condicions"] + l.get("pausa_si", []) + l.get("reinicia_si", [])):
                if c["variable"] not in fitxa["variables"]:
                    raise ErrorLogros(f"{nom}: '{l['titol']}' fa servir una variable que "
                                      f"no existeix: {c['variable']}")
                canvi = c["op"] in ("puja", "baixa")
                if c["op"] not in OPS and not canvi:
                    raise ErrorLogros(f"{nom}: operador desconegut: {c['op']}")
                if not isinstance(c["valor"], int) and (canvi or c["valor"] != "anterior"):
                    raise ErrorLogros(f"{nom}: valor incorrecte a '{l['titol']}'.")
        return fitxa
    except (KeyError, TypeError, AttributeError) as e:
        raise ErrorLogros(f"El fitxer {nom} te un error: {e!r}")


def carrega_fitxa(cami):
    nom = os.path.basename(cami)
    try:
        with open(cami, encoding="utf-8") as f:
            fitxa = json.load(f)
    except (OSError, ValueError) as e:
        raise ErrorLogros(f"El fitxer {nom} te un error: {e!r}")
    return valida(fitxa, nom)


def desa_json(cami, dades):
    tmp = cami + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dades, f, ensure_ascii=False, indent=2)
    os.replace(tmp, cami)


def carrega_progres():
    try:
        with open(FITXER_PROGRES, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


# ------------------------------------------------------------------ compte

class ErrorClau(ErrorLogros):
    """La web ja no reconeix aquest programa."""


def servidor():
    """Adreca de la web, o "" si no esta configurada."""
    try:
        with open(FITXER_SERVIDOR, encoding="utf-8-sig") as f:
            url = f.read().strip().rstrip("/")
    except OSError:
        return ""
    # La clau no ha de viatjar mai sense xifrar
    if url.startswith("https://") or re.match(r"http://(localhost|127\.0\.0\.1)(:\d+)?(/|$)", url):
        return url
    return ""


class Redireccio(urllib.request.HTTPRedirectHandler):
    """Repeteix la peticio sencera si la web redirigeix entre amb i sense www.

    Python la convertiria en una de lectura i es perdrien les dades. A un altre
    domini no s'hi envia res, perque la peticio porta la clau.
    """

    def redirect_request(self, req, fp, codi, msg, capcaleres, nova):
        def domini(u):
            return (u.hostname or "").removeprefix("www.")
        a, b = urllib.parse.urlsplit(req.full_url), urllib.parse.urlsplit(nova)
        if domini(a) != domini(b) or (a.scheme == "https" and b.scheme != "https"):
            raise ErrorLogros(t(f"La web redirigeix a {b.scheme}://{b.netloc}. Revisa servidor.txt.",
                                f"La web redirige a {b.scheme}://{b.netloc}. Revisa servidor.txt.",
                                f"The website redirects to {b.scheme}://{b.netloc}. Check servidor.txt."))
        return urllib.request.Request(nova, data=req.data, headers=dict(req.headers))


WEB = urllib.request.build_opener(Redireccio)


def crida(accio, dades):
    url = servidor()
    if not url:
        raise ErrorLogros(t("Falta l'adreca de la web a servidor.txt. Ha de comencar per https://",
                            "Falta la dirección de la web en servidor.txt. Debe empezar por https://",
                            "The website address is missing in servidor.txt. It must start with https://"))
    req = urllib.request.Request(
        f"{url}/api.php?a={accio}", data=json.dumps(dades).encode(),
        headers={"Content-Type": "application/json", "X-DosArch": "1",
                 "Accept": "application/json", "Accept-Language": "ca,es;q=0.8", "X-Idioma": IDIOMA,
                 "User-Agent": "DosAchievements/1"})
    try:
        with WEB.open(req, timeout=15) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        nostre = True
        try:
            msg = json.loads(e.read())["error"]
        except (ValueError, KeyError, TypeError):
            nostre = False
            msg = t(f"La web ha respost amb l'error {e.code}.", f"La web ha respondido con el error {e.code}.",
                    f"The website answered with error {e.code}.")
            if e.code in (403, 406):
                msg += t(" Segurament l'ha bloquejat el tallafoc del servidor.",
                         " Seguramente lo ha bloqueado el cortafuegos del servidor.",
                         " It was probably blocked by the server's firewall.")
        raise (ErrorClau if e.code == 401 and nostre else ErrorLogros)(msg)
    except (OSError, ValueError):
        raise ErrorLogros(t("No s'ha pogut connectar amb la web.", "No se ha podido conectar con la web.",
                            "Couldn't connect to the website."))


def cami_imatge(logro):
    """Fitxer de la imatge del logro si ja es en aquest ordinador, o None."""
    cami = os.path.join(CARPETA_IMATGES, f"{logro.get('imatge')}.png")
    return cami if os.path.isfile(cami) else None


def baixa_imatges(url):
    """Baixa les que falten. El nom es la seva empremta, i aixi es comprova el contingut."""
    for nom in os.listdir(CARPETA_JOCS):
        if not nom.endswith(".json"):
            continue
        try:
            logros = carrega_fitxa(os.path.join(CARPETA_JOCS, nom))["logros"]
        except ErrorLogros:
            continue
        for l in logros:
            if "imatge" not in l or cami_imatge(l):
                continue
            try:
                req = urllib.request.Request(f"{url}/img/{l['imatge']}.png", headers={
                    "Accept": "image/png", "User-Agent": "DosAchievements/1"})
                with WEB.open(req, timeout=15) as r:
                    dades = r.read(MAX_IMATGE + 1)
            except (OSError, ValueError, ErrorLogros):
                continue  # es mostra la imatge generica i es torna a provar un altre dia
            if len(dades) <= MAX_IMATGE and hashlib.sha256(dades).hexdigest() == l["imatge"]:
                os.makedirs(CARPETA_IMATGES, exist_ok=True)
                with open(os.path.join(CARPETA_IMATGES, f"{l['imatge']}.png"), "wb") as f:
                    f.write(dades)


def baixa_logros():
    """Baixa els logros publicats a la web. Torna (fitxers canviats, versio nova?).

    Nomes son dades: es validen abans de desar-les i no s'executa res.
    """
    url = servidor()
    if not url:
        return [], False
    req = urllib.request.Request(f"{url}/logros.json", headers={
        "Accept": "application/json", "Cache-Control": "no-cache",
        "User-Agent": "DosAchievements/1"})
    try:
        with WEB.open(req, timeout=15) as r:
            dades = json.loads(r.read(20 * MB))
        jocs, versio = dades["jocs"].items(), int(dades["versio"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise ErrorLogros(t("No s'han pogut actualitzar els logros. Es fan servir els que ja hi ha.",
                            "No se han podido actualizar los logros. Se usan los que ya hay.",
                            "Couldn't update the achievements. Using the ones already here."))
    canviats = []
    for nom, fitxa in jocs:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,60}\.json", nom):
            continue
        try:
            valida(fitxa, nom)
        except ErrorLogros:
            continue  # pot necessitar una versio mes nova del programa
        cami = os.path.join(CARPETA_JOCS, nom)
        try:
            with open(cami, encoding="utf-8") as f:
                igual = json.load(f) == fitxa
        except (OSError, ValueError):
            igual = False
        if not igual:
            desa_json(cami, fitxa)
            canviats.append(nom)
    baixa_imatges(url)
    return canviats, versio > VERSIO


def carrega_compte():
    try:
        with open(FITXER_COMPTE, encoding="utf-8") as f:
            c = json.load(f)
        return c if c.get("llave") else None
    except (OSError, ValueError, AttributeError):
        return None


def pendents(progres, compte):
    tots = {f"{joc}/{l}" for joc, ls in progres.items() for l in ls}
    return sorted(tots - set(compte["enviats"]))


def afegeix(progres, claus):
    """Afegeix al progres els logros «joc/logro» que vénen de la web."""
    for clau in claus:
        joc, _, l = clau.partition("/")
        if l and l not in progres.setdefault(joc, []):
            progres[joc] = sorted(progres[joc] + [l])


def treu(progres, claus):
    for clau in claus:
        joc, _, l = clau.partition("/")
        if l in progres.get(joc, []):
            progres[joc].remove(l)


# ---------------------------------------------------------------- finestra

def finestra(amplia=None):
    """Obre la finestra. «amplia» rep la classe App i en torna una amb mes funcions."""
    if sys.platform == "win32" and sys.maxsize < 1 << 32:
        raise SystemExit("Cal la versio de 64 bits de Python.")
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    class App(tk.Tk):
        def __init__(self):
            super().__init__()
            self.title("Logros DOS")
            self.geometry("800x560")
            self.joc = self.seguidor = None
            self.progres = carrega_progres()
            self.avisos = []
            self.compte = carrega_compte()
            self.feina = None  # peticio a la web en marxa

            dalt = ttk.Frame(self, padding=10)
            dalt.pack(fill="x")
            self.jugar = ttk.Button(dalt, text="Jugar", command=self.prova(self.juga))
            self.jugar.pack(side="left", padx=(0, 6))
            self.obert = None  # DOSBox que hem obert nosaltres
            ttk.Button(dalt, text="Connecta amb el joc",
                       command=self.prova(self.connecta)).pack(side="left")
            self.estat = ttk.Label(dalt, text="Obre el joc i prem Connecta.")
            self.estat.pack(side="left", padx=10)

            fila = ttk.Frame(self, padding=(10, 0))
            fila.pack(fill="x")
            ttk.Label(fila, text="Joc:").pack(side="left")
            self.fitxers = sorted(f for f in os.listdir(CARPETA_JOCS) if f.endswith(".json"))
            self.tria = ttk.Combobox(fila, values=self.fitxers, state="readonly", width=35)
            self.tria.pack(side="left", padx=6)
            self.tria.bind("<<ComboboxSelected>>", lambda e: self.prova(self.obre_fitxa)())

            self.info = ttk.Label(fila, text="")
            self.info.pack(side="left", padx=10)

            self.carpeta = ttk.Button(fila, text="Canvia la carpeta del joc",
                                      command=self.prova(self.canvia_carpeta))
            self.carpeta.pack(side="right")

            self.versio = ttk.Label(self, padding=(10, 6, 10, 0))
            self.versio.pack(anchor="w")

            pest = ttk.Notebook(self)
            pest.pack(fill="both", expand=True, padx=10, pady=10)
            self.fes_pestanyes(pest)

            if self.fitxers:
                self.tria.current(0)
                self.prova(self.obre_fitxa)()
            self.after(100, self.batec)
            self.after(500, lambda: self.batec_web(sempre=True))
            # A la carpeta del creador els fitxers bons son els locals
            if not os.path.exists(os.path.join(CARPETA, "creador.py")):
                self.segon_pla(baixa_logros, self.en_baixar, lambda e: self.info.config(text=str(e)))

        def en_baixar(self, res):
            canviats, nova = res
            if canviats:
                self.fitxers = sorted(f for f in os.listdir(CARPETA_JOCS) if f.endswith(".json"))
                self.tria.config(values=self.fitxers)
                if self.seguidor:
                    self.info.config(text="Logros nous: torna a obrir el programa.")
                else:
                    if not self.tria.get():
                        self.tria.current(0)
                    self.prova(self.obre_fitxa)()
                    self.info.config(text="Logros actualitzats.")
            if nova:
                self.info.config(text="Hi ha una versió nova del programa a la web.")

        def segon_pla(self, feina, be, malament):
            """Fa una feina lenta sense aturar la finestra."""
            f = {}

            def corre():
                try:
                    f["res"] = feina()
                except Exception as e:
                    f["err"] = e

            def mira():
                if "res" in f:
                    be(f["res"])
                elif "err" in f:
                    malament(f["err"])
                else:
                    self.after(100, mira)
            threading.Thread(target=corre, daemon=True).start()
            mira()

        # Punts on l'aplicacio del creador afegeix coses
        def fes_pestanyes(self, pest):
            self.fes_logros(pest)
            self.fes_compte(pest)

        def en_desconnectar(self):
            pass

        def en_obrir_fitxa(self):
            pass

        def text_seguint(self):
            return "Seguint els logros. Ja pots jugar."

        def prova(self, f):
            def g(*_):
                try:
                    f()
                except ErrorLogros as e:
                    messagebox.showwarning("Logros DOS", str(e), parent=self)
            return g

        # -- pestanya de logros
        def fes_logros(self, pest):
            m = ttk.Frame(pest, padding=10)
            pest.add(m, text="Logros")
            a = ttk.Frame(m)
            a.pack(fill="x")
            self.boto = ttk.Button(a, text="Comença a seguir",
                                   command=self.prova(self.alterna))
            self.boto.pack(side="left")
            ttk.Button(a, text="Prova l'avís", command=lambda: self.avisa(
                {"titol": "Avís de prova", "descripcio": "Així es veuran els logros",
                 "punts": 0})).pack(side="left", padx=6)
            ttk.Button(a, text="Esborra el progrés",
                       command=self.prova(self.esborra)).pack(side="right")
            self.vars = ttk.Label(m, text="", justify="left")
            self.vars.pack(anchor="w", pady=(8, 0))
            self.diag = ttk.Label(m, text="Aturat: no s'està seguint cap logro.")
            self.diag.pack(anchor="w", pady=(2, 8))
            self.llista = ttk.Treeview(m, columns=("ok", "t", "d", "p", "e"), show="headings")
            for c, t, w in (("ok", "", 34), ("t", "Logro", 150),
                            ("d", "Descripció", 230), ("p", "Punts", 50),
                            ("e", "Estat", 270)):
                self.llista.heading(c, text=t)
                self.llista.column(c, width=w, stretch=(c == "d"))
            self.llista.pack(fill="both", expand=True)

        # -- pestanya del compte
        def fes_compte(self, pest):
            m = ttk.Frame(pest, padding=10)
            pest.add(m, text="Compte")
            self.usuari = ttk.Label(m, justify="left")
            self.usuari.pack(anchor="w", pady=(0, 10))
            self.marc_codi = ttk.Frame(m)
            ttk.Label(self.marc_codi, text="Codi de la web:").pack(side="left")
            self.codi = ttk.Entry(self.marc_codi, width=12)
            self.codi.pack(side="left", padx=6)
            self.codi.bind("<Return>", self.prova(self.vincula))
            ttk.Button(self.marc_codi, text="Connecta el compte",
                       command=self.prova(self.vincula)).pack(side="left")
            self.marc_fora = ttk.Frame(m)
            ttk.Button(self.marc_fora, text="Desconnecta el compte",
                       command=self.desvincula).pack(side="left")
            self.estat_web = ttk.Label(m, text="")
            self.pinta_compte()

        def pinta_compte(self, msg=""):
            for w in (self.marc_codi, self.marc_fora, self.estat_web):
                w.pack_forget()
            if self.compte:
                self.usuari.config(text=f"Connectat com a {self.compte['nombre']}.\n"
                                        "Els logros s'envien sols a la web.")
                self.marc_fora.pack(anchor="w")
            else:
                self.usuari.config(text="Entra al teu compte a la web, demana un codi "
                                        "i escriu-lo aquí.")
                self.marc_codi.pack(anchor="w")
            self.estat_web.config(text=msg)
            self.estat_web.pack(anchor="w", pady=10)

        def web(self, accio, dades, be, malament):
            """Crida la web en segon pla, perque la finestra no es quedi parada."""
            self.feina = True

            def acaba(seguent):
                def g(r):
                    self.feina = None
                    seguent(r)
                return g
            self.segon_pla(lambda: crida(accio, dades), acaba(be), acaba(malament))

        def vincula(self):
            codi = self.codi.get().strip()
            if not codi:
                raise ErrorLogros("Escriu el codi que et dona la web.")
            if self.feina is not None:
                return

            def be(r):
                self.compte = {"llave": r["llave"], "nombre": r["nombre"], "enviats": []}
                desa_json(FITXER_COMPTE, self.compte)
                self.codi.delete(0, "end")
                self.pinta_compte()
                self.envia(sempre=True)
            self.estat_web.config(text="Connectant...")
            self.web("vincular", {"codigo": codi}, be,
                     lambda e: self.estat_web.config(text=str(e)))

        def oblida(self, msg):
            # Els logros del compte son a la web i tornen en connectar-lo. Aqui no
            # s'hi queden, perque no s'enviin a un altre compte.
            self.atura()
            treu(self.progres, self.compte["enviats"])
            desa_json(FITXER_PROGRES, self.progres)
            self.compte = None
            if getattr(self, "fitxa", None):
                self.pinta()
                self.segueix()
            if os.path.exists(FITXER_COMPTE):
                os.remove(FITXER_COMPTE)
            self.pinta_compte(msg)

        def desvincula(self):
            if self.compte and self.feina is None:
                self.web("desvincular", {"llave": self.compte["llave"]},
                         lambda r: self.oblida("Compte desconnectat. Els teus logros segueixen a la web."),
                         lambda e: self.oblida("Compte desconnectat.") if isinstance(e, ErrorClau)
                         else self.estat_web.config(text=str(e)))

        def envia(self, sempre=False):
            """Envia els logros nous i rep els que el compte ja te a la web."""
            if not self.compte or self.feina is not None:
                return
            p = pendents(self.progres, self.compte)
            if not p and not sempre:
                return

            def be(r):
                todos = r.get("todos", [])
                afegeix(self.progres, todos)
                desa_json(FITXER_PROGRES, self.progres)
                self.compte["enviats"] = sorted(set(self.compte["enviats"]) | set(r["aceptados"]) | set(todos))
                desa_json(FITXER_COMPTE, self.compte)
                if getattr(self, "fitxa", None):
                    if self.seguidor:
                        self.seguidor.fets |= set(self.progres.get(self.fitxa["id"], []))
                    self.pinta()
                queden = len(pendents(self.progres, self.compte))
                self.estat_web.config(text="Tots els logros són a la web." if not queden else
                                      f"La web encara no coneix {queden} logro(s). "
                                      "Cal actualitzar-la.")

            def malament(e):
                if isinstance(e, ErrorClau):
                    self.oblida("La web ha desconnectat aquest programa. Demana un codi nou.")
                else:
                    self.estat_web.config(text=f"{e} Ho tornaré a provar.")
            self.web("enviar", {"llave": self.compte["llave"], "logros": p[:1000]}, be, malament)

        def batec_web(self, sempre=False):
            try:
                self.envia(sempre)
            finally:
                self.after(60_000, self.batec_web)

        # -- accions
        def cal_joc(self):
            if not self.joc:
                raise ErrorLogros("Primer obre el joc amb el botó Jugar.")

        def tria_carpeta(self):
            """Demana on es el joc i comprova que hi sigui. Torna "" si es cancel·la."""
            import llancador as ll
            c = filedialog.askdirectory(
                parent=self, title=f"On tens {self.fitxa['joc']}? Tria la carpeta amb "
                                   f"{self.fitxa['llanca']['programa']}")
            if c:
                ll.versio_correcta(self.fitxa, c)  # dona un error si no hi es
                d = ll.carrega()
                d["jocs"][self.fitxa["id"]] = c
                ll.desa(d)
            return c

        def canvia_carpeta(self):
            if getattr(self, "fitxa", None) and "llanca" in self.fitxa:
                self.tria_carpeta()

        def juga(self):
            import llancador as ll
            if not getattr(self, "fitxa", None) or "llanca" not in self.fitxa:
                raise ErrorLogros("Aquest joc encara no es pot obrir des d'aquí.")
            if self.obert and self.obert.poll() is None:
                raise ErrorLogros("El joc ja està obert.")
            d = ll.carrega()
            carpeta = d["jocs"].get(self.fitxa["id"], "")
            if not os.path.isdir(carpeta):
                carpeta = self.tria_carpeta()
                if not carpeta:
                    return
                d = ll.carrega()
            amb_logros = ll.versio_correcta(self.fitxa, carpeta)
            if not amb_logros and not messagebox.askyesno(
                    "Logros DOS", "La teva versió del joc no és la que fan servir aquests logros:\n\n"
                    f"{self.fitxa.get('versio', '')}\n\nPots jugar, però sense logros. Vols jugar?",
                    parent=self):
                return
            emulador = ll.emulador(d)
            if not emulador:
                programa = filedialog.askopenfilename(
                    parent=self, title="On és DosAchievements.exe? Hi ha l'emulador que fem servir",
                    filetypes=[("DosAchievements", "*.exe" if sys.platform == "win32" else "*")])
                if not programa:
                    return
                d["emulador"] = os.path.join(os.path.dirname(programa), ll.RELATIU)
                emulador = ll.emulador(d)
                if not emulador:
                    raise ErrorLogros("En aquesta carpeta no hi ha l'emulador. Tria el "
                                      "DosAchievements.exe que vas baixar de GitHub.")
                ll.desa(d)
            self.desconnecta()
            self.obert = ll.obre(self.fitxa, carpeta, emulador, self.amb_trucs_blocats() and amb_logros)
            if amb_logros:
                self.estat.config(text="Obrint el joc...")
                self.after(2000, lambda p=self.obert: self.espera_joc(p, 60))
            else:
                self.estat.config(text="Jugant sense logros: la versió no coincideix.")

        def amb_trucs_blocats(self):
            return True

        def espera_joc(self, proces, intents):
            if proces is not self.obert or self.joc:
                return
            if proces.poll() is not None:
                self.estat.config(text="El joc s'ha tancat.")
                return
            try:
                self.joc = Joc(proces.pid, "DOSBox")
            except ErrorLogros as e:
                if intents:
                    self.after(1000, lambda: self.espera_joc(proces, intents - 1))
                else:
                    self.estat.config(text=str(e))
                return
            self.estat.config(text="Joc obert. Els logros estan activats.")
            self.segueix()

        def connecta(self):
            self.desconnecta()
            self.config(cursor="watch")
            self.update_idletasks()
            try:
                self.joc = Joc.connecta()
            finally:
                self.config(cursor="")
            self.estat.config(text=f"Connectat a {self.joc.nom} "
                                   f"({self.joc.mida // MB} MB de memòria)")
            self.segueix()

        def desconnecta(self):
            self.atura()
            if self.joc:
                self.joc.tanca()
            self.joc = None
            self.en_desconnectar()
            self.estat.config(text="Desconnectat.")

        def obre_fitxa(self):
            self.atura()
            self.cami = os.path.join(CARPETA_JOCS, self.tria.get())
            self.fitxa = None
            self.fitxa = carrega_fitxa(self.cami)
            self.en_obrir_fitxa()
            self.pinta()
            self.segueix()

        def cal_fitxa(self):
            if not getattr(self, "fitxa", None):
                raise ErrorLogros("Tria primer un joc de la llista.")

        def segueix(self):
            """Comença a seguir si es pot; si no, no diu res."""
            if (self.joc and not self.seguidor and getattr(self, "fitxa", None)
                    and any(v.get("adreca") for v in self.fitxa["variables"].values())):
                self.seguidor = Seguidor(self.fitxa, self.progres.get(self.fitxa["id"], []))
                self.boto.config(text="Atura")

        def alterna(self):
            if self.seguidor:
                self.atura()
                return
            self.cal_joc()
            self.cal_fitxa()
            if not any(v.get("adreca") for v in self.fitxa["variables"].values()):
                raise ErrorLogros("Aquest joc encara no té les adreces, i no es pot seguir.")
            self.segueix()

        def atura(self):
            self.seguidor = None
            self.boto.config(text="Comença a seguir")
            self.diag.config(text="Aturat: no s'està seguint cap logro.")

        def esborra(self):
            self.cal_fitxa()
            if messagebox.askyesno("Logros DOS", "Vols esborrar els logros desbloquejats "
                                   f"de {self.fitxa['joc']}?", parent=self):
                self.atura()
                self.progres.pop(self.fitxa["id"], None)
                desa_json(FITXER_PROGRES, self.progres)
                self.pinta()
                self.segueix()

        def pinta(self):
            es_pot = "llanca" in self.fitxa
            self.jugar.config(state="normal" if es_pot else "disabled")
            self.carpeta.config(state="normal" if es_pot else "disabled")
            v = self.fitxa.get("versio")
            self.versio.config(text=f"Aquests logros són per a la versió: {v}" if v else "")
            fets = self.progres.get(self.fitxa["id"], [])
            self.llista.delete(*self.llista.get_children())
            for l in self.fitxa["logros"]:
                self.llista.insert("", "end", iid=l["id"], values=(
                    "✔" if l["id"] in fets else "", l["titol"], l["descripcio"], l["punts"], ""))
            self.pinta_estats()

        def pinta_estats(self):
            fets = self.progres.get(self.fitxa["id"], [])
            for i in self.llista.get_children():
                e = ("Desbloquejat" if i in fets else self.seguidor.estats.get(i, "")
                     if self.seguidor else "Aturat")
                if self.llista.set(i, "e") != e:
                    self.llista.set(i, "e", e)

        def llegeix(self):
            return self.joc.valors(self.fitxa)

        def batec(self):
            try:
                if self.joc and not self.joc.viu():
                    self.desconnecta()
                    self.estat.config(text="El joc s'ha tancat.")
                if self.joc and getattr(self, "fitxa", None):
                    ara = self.llegeix()
                    self.vars.config(text="   ".join(
                        f"{n}: {'sense adreça' if v is None else v}" for n, v in ara.items()))
                    if self.seguidor:
                        nous = self.seguidor.pas(ara)
                        self.diag.config(text=self.text_seguint())
                        if nous:
                            self.progres[self.fitxa["id"]] = sorted(self.seguidor.fets)
                            desa_json(FITXER_PROGRES, self.progres)
                            self.pinta()
                            self.envia()
                            for l in nous:
                                self.avisa(l)
                    self.pinta_estats()
            finally:
                self.after(100, self.batec)

        def avisa(self, l):
            t = tk.Toplevel(self)
            t.overrideredirect(True)
            t.attributes("-topmost", True)
            f = tk.Frame(t, bg="#1d2b22", padx=18, pady=12)
            f.pack()
            tk.Label(f, text=f"Logro desbloquejat · {l['punts']} punts", bg="#1d2b22",
                     fg="#9fd8a8", font=("Segoe UI", 10)).pack(anchor="w")
            tk.Label(f, text=l["titol"], bg="#1d2b22", fg="white",
                     font=("Segoe UI", 15, "bold")).pack(anchor="w")
            tk.Label(f, text=l["descripcio"], bg="#1d2b22", fg="#dddddd",
                     font=("Segoe UI", 10)).pack(anchor="w")
            t.update_idletasks()
            self.avisos = [x for x in self.avisos if x.winfo_exists()]
            y = 30 + sum(x.winfo_height() + 10 for x in self.avisos)
            t.geometry(f"+{t.winfo_screenwidth() - t.winfo_reqwidth() - 30}+{y}")
            self.avisos.append(t)
            t.after(5000, t.destroy)
            if sys.platform == "win32":
                import winsound
                winsound.MessageBeep(winsound.MB_ICONASTERISK)

    return (amplia(App) if amplia else App)()


if __name__ == "__main__":
    finestra().mainloop()
