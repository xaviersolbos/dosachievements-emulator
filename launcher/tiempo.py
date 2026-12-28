"""Cuenta el tiempo jugado. Cada vez que se abre un juego es una partida con su propio id:
así, aunque un envío se repita, la web nunca suma dos veces el mismo rato."""
import ctypes
import json
import os
import sys
import time
import uuid

from logros_dos import CARPETA, desa_json

FITXER = os.path.join(CARPETA, "partidas.json")  # las que aún no están enteras en la web
MAX_SALTO = 5  # segundos entre dos lecturas; más es que el ordenador ha estado suspendido


def ventana_activa(pid):
    """True si la ventana que se está usando es la del juego."""
    if sys.platform != "win32":
        return True
    try:
        u, p = ctypes.WinDLL("user32"), ctypes.c_ulong()
        u.GetForegroundWindow.restype = ctypes.c_void_p
        u.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
        u.GetWindowThreadProcessId(u.GetForegroundWindow(), ctypes.byref(p))
        return p.value == pid
    except (OSError, AttributeError):
        return True


class Tiempo:
    def __init__(self):
        try:
            with open(FITXER, encoding="utf-8") as f:
                self.partidas = [{"id": str(p["id"]), "juego": str(p["juego"]), "inicio": int(p["inicio"]),
                                  "segundos": float(p["segundos"]), "enviado": int(p["enviado"])}
                                 for p in json.load(f)]
        except (OSError, ValueError, KeyError, TypeError):
            self.partidas = []
        self.actual = None

    def empieza(self, juego):
        self.actual = {"id": uuid.uuid4().hex, "juego": juego, "inicio": int(time.time()),
                       "segundos": 0.0, "enviado": 0}
        self.partidas.append(self.actual)
        self.visto = time.monotonic()

    def pasa(self, activo):
        """Suma el rato desde la última vez, si el juego estaba delante."""
        ahora = time.monotonic()
        if activo and self.actual and ahora - self.visto <= MAX_SALTO:
            self.actual["segundos"] += ahora - self.visto
        self.visto = ahora

    def termina(self):
        self.actual = None
        self.guarda()

    def guarda(self):
        # Fuera las que ya están enteras en la web y las que no llegan a un segundo
        self.partidas = [p for p in self.partidas
                         if p is self.actual or int(p["segundos"]) > p["enviado"]][-1000:]
        desa_json(FITXER, self.partidas)

    def pendientes(self):
        return [{"id": p["id"], "juego": p["juego"], "inicio": p["inicio"], "segundos": int(p["segundos"])}
                for p in self.partidas if int(p["segundos"]) > p["enviado"]][:200]

    def recibidas(self, enviadas, ids):
        """Apunta lo que la web ha guardado de lo que se le envió."""
        segundos = {p["id"]: p["segundos"] for p in enviadas if p["id"] in ids}
        for p in self.partidas:
            p["enviado"] = max(p["enviado"], segundos.get(p["id"], 0))
        self.guarda()
