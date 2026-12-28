"""DosArchievements, la aplicación de los jugadores: cuenta, juegos y botón Jugar."""
import os
import sys
import threading
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox

from PIL import ImageTk

import avis
import llancador
import logros_dos as nucli
from logros_dos import (CARPETA_JOCS, FITXER_COMPTE, FITXER_PROGRES, ErrorClau,
                        ErrorLogros, Joc, Seguidor, afegeix, baixa_logros, carrega_compte,
                        carrega_fitxa, carrega_progres, crida, desa_json, pendents, servidor, treu)
from tiempo import Tiempo, ventana_activa

nucli.IDIOMA = "es"

AZUL, AZUL2, GRIS, NEGRO = "#0000aa", "#000066", "#aaaaaa", "#000000"
BLANCO, AMARILLO, CIAN, ROJO = "#ffffff", "#ffff55", "#55ffff", "#aa0000"
LETRA = "Consolas" if sys.platform == "win32" else "DejaVu Sans Mono"

ESTADOS = {"Esperant": "Pendiente", "En pausa": "En pausa", "Falta una adreça": "No disponible",
           "Ja ho tenies: baixa i torna-hi": "Ya lo tenías: baja y vuelve a llegar",
           "Fora de la partida": "Pendiente", "Començant la partida": "Pendiente"}


OPCIONES = {
    "pantalla": ("Pantalla", {"finestra": "En una ventana", "completa": "Completa"}),
    "mida": ("Tamaño de la ventana", {"petita": "Pequeña", "mitjana": "Mediana", "gran": "Grande"}),
    "imatge": ("Imagen", {"monitor": "Como un monitor de la época", "nitida": "Píxeles nítidos",
                          "suau": "Suavizada"}),
    "proporcio": ("Proporción", {"original": "La original del juego (recomendada)",
                                 "estirada": "Estirada hasta llenar la pantalla"}),
}


def estado(texto):
    return ESTADOS.get(texto, texto)


def miles(n):
    return f"{n:,}".replace(",", ".")


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("DosArchievements")
        self.geometry("940x640")
        self.minsize(760, 520)
        self.configure(bg=AZUL)

        self.progreso = carrega_progres()
        self.cuenta = carrega_compte()
        self.ajustes = llancador.carrega()
        self.tiempo = Tiempo()
        self.juegos, self.juego = [], None
        self.proceso = self.memoria = self.seguidor = None
        self.avisos, self.enviando, self.fotos = [], False, {}
        self.estados = {}

        self.cabecera()
        self.cuerpo()
        self.pie = self.etiqueta(self, "", fg=NEGRO, bg=GRIS, anchor="w", padx=14, pady=4)
        self.pie.pack(side="bottom", fill="x")
        self.marco.pack(fill="both", expand=True, padx=16, pady=14)

        self.pinta_cuenta()
        self.carga_juegos()
        self.protocol("WM_DELETE_WINDOW", self.cierra)
        self.segundo_plano(baixa_logros, self.actualizado, lambda e: self.di(str(e)))
        self.after(500, self.sincroniza, True)
        self.after(60_000, self.cada_minuto)

    # ------------------------------------------------------------ piezas
    def etiqueta(self, padre, texto, tam=11, negrita=False, **k):
        k = {"fg": BLANCO, "bg": AZUL, **k}
        return tk.Label(padre, text=texto, font=(LETRA, tam, "bold" if negrita else "normal"), **k)

    def boton(self, padre, texto, accion, tam=11, bg=GRIS, **k):
        def seguro():
            try:
                accion()
            except ErrorLogros as e:
                messagebox.showwarning("DosArchievements", str(e), parent=self)
        return tk.Button(padre, text=texto, command=seguro, font=(LETRA, tam), bg=bg, fg=NEGRO,
                         activebackground=AMARILLO, activeforeground=NEGRO, relief="flat",
                         disabledforeground="#666666", cursor="hand2", padx=12, pady=3, **k)

    def cabecera(self):
        c = tk.Frame(self, bg=GRIS)
        c.pack(fill="x")
        self.etiqueta(c, "DosArchievements", 13, True, fg=NEGRO, bg=GRIS).pack(
            side="left", padx=14, pady=6)
        self.b_cuenta = self.boton(c, "", self.boton_cuenta, bg=NEGRO)
        self.b_cuenta.config(fg=AMARILLO)
        self.b_cuenta.pack(side="right", padx=8, pady=5)
        self.t_cuenta = self.etiqueta(c, "", fg=NEGRO, bg=GRIS)
        self.t_cuenta.pack(side="right", padx=6)

    def cuerpo(self):
        self.marco = m = tk.Frame(self, bg=AZUL)
        izq = tk.Frame(m, bg=AZUL)
        izq.pack(side="left", fill="y", padx=(0, 16))
        self.etiqueta(izq, "Juegos", 12, fg=AMARILLO).pack(anchor="w", pady=(0, 4))
        self.lista = tk.Listbox(izq, width=34, font=(LETRA, 11), bg=AZUL2, fg=CIAN,
                                selectbackground=GRIS, selectforeground=NEGRO, relief="flat",
                                highlightthickness=1, highlightbackground=BLANCO,
                                highlightcolor=AMARILLO, activestyle="none", exportselection=False)
        self.lista.pack(fill="y", expand=True)
        self.lista.bind("<<ListboxSelect>>", self.elige)

        der = tk.Frame(m, bg=AZUL)
        der.pack(side="left", fill="both", expand=True)
        abajo = tk.Frame(der, bg=AZUL)
        abajo.pack(side="bottom", fill="x", pady=(12, 0))
        self.b_jugar = self.boton(abajo, "JUGAR", self.juega, 15, bg=AMARILLO)
        self.b_jugar.pack(side="right")
        self.b_carpeta = self.boton(abajo, "Elegir carpeta", self.elige_carpeta)
        self.b_carpeta.pack(side="left")
        self.b_opciones = self.boton(abajo, "Opciones", self.pide_opciones)
        self.b_opciones.pack(side="left", padx=(8, 0))
        self.t_carpeta = self.etiqueta(abajo, "", 9, fg=CIAN, anchor="w", justify="left")
        self.t_carpeta.pack(side="left", padx=10, fill="x", expand=True)

        self.t_juego = self.etiqueta(der, "", 15, True, fg=AMARILLO, anchor="w")
        self.t_juego.pack(fill="x")
        self.t_datos = self.etiqueta(der, "", 10, fg=CIAN, anchor="w", justify="left")
        self.t_datos.pack(fill="x", pady=(2, 8))
        self.t_datos.bind("<Configure>", lambda e: self.t_datos.config(wraplength=e.width - 10))

        caja = tk.Frame(der, bg=AZUL2, highlightthickness=1, highlightbackground=BLANCO)
        caja.pack(fill="both", expand=True)
        self.lienzo = tk.Canvas(caja, bg=AZUL2, highlightthickness=0)
        barra = tk.Scrollbar(caja, command=self.lienzo.yview)
        self.lienzo.config(yscrollcommand=barra.set)
        barra.pack(side="right", fill="y")
        self.lienzo.pack(side="left", fill="both", expand=True)
        self.filas = tk.Frame(self.lienzo, bg=AZUL2)
        ventana = self.lienzo.create_window(0, 0, window=self.filas, anchor="nw")
        self.filas.bind("<Configure>", lambda e: self.lienzo.config(
            scrollregion=(0, 0, e.width, e.height)))
        self.lienzo.bind("<Configure>", lambda e: self.lienzo.itemconfig(ventana, width=e.width))
        self.bind_all("<MouseWheel>", self.rueda)

    def rueda(self, e):
        if self.filas.winfo_height() > self.lienzo.winfo_height():
            self.lienzo.yview_scroll(-1 if e.delta > 0 else 1, "units")

    def di(self, texto):
        self.pie.config(text=texto)

    def segundo_plano(self, tarea, bien, mal):
        r = {}

        def corre():
            try:
                r["ok"] = tarea()
            except Exception as e:
                r["error"] = e

        def mira():
            if "ok" in r:
                bien(r["ok"])
            elif "error" in r:
                mal(r["error"])
            else:
                self.after(100, mira)
        threading.Thread(target=corre, daemon=True).start()
        mira()

    # ------------------------------------------------------------ juegos
    def carga_juegos(self):
        os.makedirs(CARPETA_JOCS, exist_ok=True)
        antes = self.juego["id"] if self.juego else None
        self.juegos = []
        for nombre in sorted(os.listdir(CARPETA_JOCS)):
            if nombre.endswith(".json"):
                try:
                    self.juegos.append(carrega_fitxa(os.path.join(CARPETA_JOCS, nombre)))
                except ErrorLogros as e:
                    self.di(str(e))
        self.juegos.sort(key=lambda j: j["joc"].lower())
        self.lista.delete(0, "end")
        for j in self.juegos:
            self.lista.insert("end", " " + j["joc"])
        self.juego = next((j for j in self.juegos if j["id"] == antes),
                          self.juegos[0] if self.juegos else None)
        if self.juego:
            self.lista.selection_set(self.juegos.index(self.juego))
        self.pinta_juego()

    def actualizado(self, res):
        cambiados, nueva = res
        if cambiados and not self.proceso:
            self.carga_juegos()
        elif not self.proceso:
            self.pinta_juego()  # pueden haber llegado imágenes
        self.di("Hay una versión nueva del programa en la web." if nueva
                else "Todo listo." if self.juegos else "Todavía no hay juegos.")

    def elige(self, _):
        sel = self.lista.curselection()
        if not sel:
            return
        if self.proceso:  # el juego abierto sigue siendo el elegido
            self.lista.selection_clear(0, "end")
            self.lista.selection_set(self.juegos.index(self.juego))
            return
        self.juego = self.juegos[sel[0]]
        self.pinta_juego()

    def carpeta(self):
        return self.ajustes["jocs"].get(self.juego["id"], "")

    def pinta_juego(self):
        for w in self.filas.winfo_children():
            w.destroy()
        self.estados = {}
        j = self.juego
        listo = bool(j and "llanca" in j)
        for b in (self.b_jugar, self.b_carpeta):
            b.config(state="normal" if listo and not self.proceso else "disabled")
        self.b_opciones.config(
            state="normal" if listo and not self.proceso and self.carpeta() else "disabled")
        if not j:
            self.t_juego.config(text="Sin juegos")
            self.t_datos.config(text="Conéctate a internet para descargar la lista.")
            self.t_carpeta.config(text="")
            return
        hechos = self.progreso.get(j["id"], [])
        ganados = [x for x in j["logros"] if x["id"] in hechos]
        self.t_juego.config(text=j["joc"])
        self.t_datos.config(text=(
            f"{len(ganados)} de {len(j['logros'])} logros, "
            f"{miles(sum(x['punts'] for x in ganados))} puntos\nVersión: {j.get('versio', '')}"))
        c = self.carpeta()
        self.t_carpeta.config(text=c if c else "Elige la carpeta donde tienes el juego."
                              if listo else "Este juego todavía no se puede abrir desde aquí.")
        self.b_carpeta.config(text="Cambiar carpeta" if c else "Elegir carpeta")
        self.fotos = {}
        for x in j["logros"]:
            hecho = x["id"] in hechos
            f = tk.Frame(self.filas, bg=AZUL2)
            f.pack(fill="x", padx=10, pady=7)
            im = avis.imatge(x, 52)
            if not hecho:
                im = im.convert("L").point(lambda v: v // 2)
            self.fotos[x["id"]] = ImageTk.PhotoImage(im)
            tk.Label(f, image=self.fotos[x["id"]], bg=AZUL2, bd=0).pack(side="left", padx=(0, 12))
            t = tk.Frame(f, bg=AZUL2)
            t.pack(side="left", fill="x", expand=True)
            alto = tk.Frame(t, bg=AZUL2)
            alto.pack(fill="x")
            self.etiqueta(alto, f"{x['punts']} puntos", 10, bg=AZUL2).pack(side="right")
            self.etiqueta(alto, x["titol"], 12, True, bg=AZUL2, anchor="w",
                          fg=AMARILLO if hecho else BLANCO).pack(side="left")
            d = self.etiqueta(t, x["descripcio"], 10, bg=AZUL2, anchor="w", justify="left")
            d.pack(fill="x")
            d.bind("<Configure>", lambda e, d=d: d.config(wraplength=e.width - 6))
            s = self.etiqueta(t, "Desbloqueado" if hecho else "Pendiente", 9, bg=AZUL2,
                              fg=AMARILLO if hecho else CIAN, anchor="w")
            s.pack(fill="x")
            if not hecho:
                self.estados[x["id"]] = s

    # ------------------------------------------------------------- jugar
    def elige_carpeta(self):
        c = filedialog.askdirectory(
            parent=self, title=f"Elige la carpeta de {self.juego['joc']} "
                               f"(donde está {self.juego['llanca']['programa']})")
        if c:
            llancador.versio_correcta(self.juego, c)  # da un error si no está el juego
            self.ajustes["jocs"][self.juego["id"]] = c
            llancador.desa(self.ajustes)
            self.pinta_juego()
        return bool(c)

    def pide_opciones(self, primera=False):
        """Pantalla, imagen y sonido del juego. Devuelve True si se guardan."""
        guardadas = self.ajustes["opcions"]
        # En un juego nuevo se proponen las del último que se configuró
        ultimas = list(guardadas.values())[-1:] or [{}]
        actuales = llancador.opcions(
            {"opcions": {"": guardadas.get(self.juego["id"], ultimas[0])}}, "")
        v = self.v_opciones = tk.Toplevel(self, bg=AZUL)
        v.title("Opciones")
        v.transient(self)
        v.resizable(False, False)
        m = tk.Frame(v, bg=AZUL)
        m.pack(padx=24, pady=18)
        self.etiqueta(m, self.juego["joc"], 14, True, fg=AMARILLO, anchor="w").pack(fill="x")
        elegidas = self.elegidas = {}
        for clave, (titulo, textos) in OPCIONES.items():
            self.etiqueta(m, titulo, 11, fg=CIAN, anchor="w").pack(fill="x", pady=(12, 0))
            elegidas[clave] = tk.StringVar(v, actuales[clave])
            for valor, texto in textos.items():
                tk.Radiobutton(m, text=texto, value=valor, variable=elegidas[clave],
                               font=(LETRA, 11), bg=AZUL, fg=BLANCO, selectcolor=AZUL2,
                               activebackground=AZUL, activeforeground=AMARILLO, anchor="w",
                               highlightthickness=0, cursor="hand2").pack(fill="x", padx=(10, 0))
        self.etiqueta(m, "Durante el juego, Alt + Intro cambia entre ventana y pantalla completa.",
                      9, anchor="w").pack(fill="x", pady=(12, 0))
        hecho = []

        def guarda():
            # Se borra antes para que quede la última y sirva de modelo al siguiente juego
            guardadas.pop(self.juego["id"], None)
            guardadas[self.juego["id"]] = {k: x.get() for k, x in elegidas.items()}
            llancador.desa(self.ajustes)
            hecho.append(True)
            v.destroy()

        def sonido():
            guarda()
            hecho.clear()  # primero se configura el sonido; el juego se abre después
            self.configura_sonido()
        b = tk.Frame(m, bg=AZUL)
        b.pack(fill="x", pady=(14, 0))
        if llancador.te_so(self.juego, self.carpeta()):
            self.b_sonido = self.boton(b, "Configurar el sonido", sonido)
            self.b_sonido.pack(side="left", padx=(0, 30))
        self.b_guardar = self.boton(b, "Guardar y jugar" if primera else "Guardar", guarda, bg=AMARILLO)
        self.b_guardar.pack(side="right")
        v.geometry(f"+{self.winfo_rootx() + 60}+{self.winfo_rooty() + 20}")
        v.grab_set()
        self.wait_window(v)
        return bool(hecho)

    def configura_sonido(self):
        """Abre el programa de configuración del propio juego, como se hacía en MS-DOS."""
        # Los trucos siguen bloqueados: algunos configuradores también abren el juego
        self.proceso = llancador.obre(self.juego, self.carpeta(), llancador.EMULADOR, True,
                                      llancador.opcions(self.ajustes, self.juego["id"]), so=True)
        self.pinta_juego()
        a = self.juego["llanca"].get("ajustos", {})
        self.di("Elige la tarjeta, guarda y sal. Si dudas: Sound Blaster, puerto "
                f"{a.get('sbbase', '220')}, IRQ {a.get('irq', '7')}, DMA {a.get('dma', '1')}.")
        self.after(1000, self.vigila, False)

    def juega(self):
        if not os.path.isdir(self.carpeta()) and not self.elige_carpeta():
            return
        if self.juego["id"] not in self.ajustes["opcions"] and not self.pide_opciones(primera=True):
            return
        con_logros = llancador.versio_correcta(self.juego, self.carpeta())
        if not con_logros and not messagebox.askyesno(
                "DosArchievements", "Tu versión del juego no es la que usan estos logros:\n\n"
                f"{self.juego.get('versio', '')}\n\nPuedes jugar, pero sin logros. ¿Quieres jugar?",
                parent=self):
            return
        self.avisos = []
        self.proceso = llancador.obre(self.juego, self.carpeta(), llancador.EMULADOR, con_logros,
                                      llancador.opcions(self.ajustes, self.juego["id"]))
        self.b_jugar.config(state="disabled", text="JUGANDO")
        self.b_carpeta.config(state="disabled")
        self.b_opciones.config(state="disabled")
        self.di("Abriendo el juego..." if con_logros else "Jugando sin logros.")
        self.after(1000, self.vigila, con_logros)

    def vigila(self, con_logros):
        """Sigue el juego diez veces por segundo hasta que se cierra."""
        if self.proceso.poll() is not None:
            self.termina()
            return
        espera = 100
        try:
            if con_logros and not self.memoria:
                try:
                    self.memoria = Joc(self.proceso.pid, "emulador")
                    self.seguidor = Seguidor(self.juego, self.progreso.get(self.juego["id"], []))
                    self.tiempo.empieza(self.juego["id"])
                    self.di("Los logros están activados.")
                except ErrorLogros:
                    espera = 1000  # el emulador todavía está arrancando
            elif self.memoria:
                self.tiempo.pasa(ventana_activa(self.proceso.pid))
                self.lee()
        finally:
            self.after(espera, self.vigila, con_logros)

    def lee(self):
        valores = {n: self.memoria.valor(int(v["adreca"], 16), v["tipus"]) if v.get("adreca") else None
                   for n, v in self.juego["variables"].items()}
        if llancador.hi_ha_truc() and avis.AVIS_TRUC not in self.avisos:
            self.avisos.append(avis.AVIS_TRUC)
        nuevos = self.seguidor.pas(valores)
        if nuevos:
            self.progreso[self.juego["id"]] = sorted(self.seguidor.fets)
            desa_json(FITXER_PROGRES, self.progreso)
            self.avisos += nuevos
            self.pinta_juego()
            self.sincroniza()
        for i, s in self.estados.items():
            texto = estado(self.seguidor.estats.get(i, "Esperant"))
            if s["text"] != texto:
                s.config(text=texto)
        # El emulador borra el archivo al mostrarlo: entonces cabe el siguiente
        if self.avisos and not os.path.exists(llancador.AVIS):
            avis.escriu(self.avisos.pop(0), llancador.AVIS)

    def termina(self):
        if self.memoria:
            self.memoria.tanca()
        self.proceso = self.memoria = self.seguidor = None
        self.tiempo.termina()
        self.sincroniza()
        self.b_jugar.config(text="JUGAR")
        self.di("Pulsa JUGAR cuando quieras.")
        self.pinta_juego()

    def cierra(self):
        if self.proceso and not messagebox.askyesno(
                "DosArchievements", "Si cierras esta ventana, el juego seguirá abierto pero sin "
                "logros. ¿Quieres cerrarla?", parent=self):
            return
        self.tiempo.guarda()
        self.destroy()

    # ------------------------------------------------------------ cuenta
    def pinta_cuenta(self):
        self.t_cuenta.config(text=self.cuenta["nombre"] if self.cuenta else "Sin cuenta")
        self.b_cuenta.config(text="Salir" if self.cuenta else "Entrar")

    def boton_cuenta(self):
        if self.cuenta:
            self.sale()
        else:
            self.entra()

    def entra(self):
        v = self.v_entrar = tk.Toplevel(self, bg=AZUL)
        v.title("Entrar en tu cuenta")
        v.transient(self)
        v.resizable(False, False)
        m = tk.Frame(v, bg=AZUL)
        m.pack(padx=24, pady=20)
        for texto in ("1. Abre la web, entra en tu cuenta y pulsa «Pedir un código».",
                      "2. Escríbelo aquí."):
            self.etiqueta(m, texto, anchor="w").pack(fill="x", pady=2)
        self.boton(m, "Abrir la web", self.abre_web).pack(anchor="w", pady=(6, 12))
        f = tk.Frame(m, bg=AZUL)
        f.pack(fill="x")
        self.codigo = tk.Entry(f, font=(LETRA, 18), width=11, bg=NEGRO, fg=AMARILLO,
                               insertbackground=AMARILLO, relief="flat")
        self.codigo.pack(side="left", ipady=3)
        self.b_codigo = self.boton(f, "Entrar", self.vincula, bg=AMARILLO)
        self.b_codigo.pack(side="left", padx=12)
        self.t_codigo = self.etiqueta(m, "", 10, fg=AMARILLO, anchor="w", justify="left", wraplength=460)
        self.t_codigo.pack(fill="x", pady=(10, 0))
        self.codigo.bind("<Return>", lambda e: self.b_codigo.invoke())
        self.codigo.focus_set()

    def abre_web(self):
        if servidor():
            webbrowser.open(servidor() + "/#/cuenta")

    def vincula(self):
        codigo = self.codigo.get().strip()
        if not codigo or self.enviando:
            return
        self.b_codigo.config(state="disabled")
        self.t_codigo.config(text="Conectando...")

        def bien(r):
            self.cuenta = {"llave": r["llave"], "nombre": r["nombre"], "enviats": []}
            desa_json(FITXER_COMPTE, self.cuenta)
            if self.v_entrar.winfo_exists():
                self.v_entrar.destroy()
            self.pinta_cuenta()
            self.di(f"Hola, {r['nombre']}.")
            self.sincroniza(True)

        def mal(e):
            if self.v_entrar.winfo_exists():
                self.b_codigo.config(state="normal")
                self.t_codigo.config(text=str(e))
        self.segundo_plano(lambda: crida("vincular", {"codigo": codigo}), bien, mal)

    def olvida(self, texto):
        # Los logros de la cuenta están en la web: aquí no se quedan para otra persona
        treu(self.progreso, self.cuenta["enviats"])
        desa_json(FITXER_PROGRES, self.progreso)
        self.cuenta = None
        if os.path.exists(FITXER_COMPTE):
            os.remove(FITXER_COMPTE)
        self.pinta_cuenta()
        self.pinta_juego()
        self.di(texto)

    def sale(self):
        if self.proceso:
            raise ErrorLogros("Cierra el juego antes de salir de la cuenta.")
        if self.enviando or not messagebox.askyesno(
                "DosArchievements", "¿Quieres salir de tu cuenta en este ordenador?\n\n"
                "Tus logros seguirán en la web.", parent=self):
            return
        self.enviando = True

        def fin(e=None):
            self.enviando = False
            if e is None or isinstance(e, ErrorClau):
                self.olvida("Has salido de tu cuenta.")
            else:
                self.di(str(e))
        self.segundo_plano(lambda: crida("desvincular", {"llave": self.cuenta["llave"]}),
                           lambda r: fin(), fin)

    def sincroniza(self, siempre=False):
        """Envía los logros nuevos y el tiempo jugado, y recibe los logros que ya tiene la cuenta."""
        if not self.cuenta or self.enviando:
            return
        nuevos, partidas = pendents(self.progreso, self.cuenta), self.tiempo.pendientes()
        if not nuevos and not partidas and not siempre:
            return
        self.enviando = True

        def bien(r):
            self.enviando = False
            self.tiempo.recibidas(partidas, r.get("partidas", []))
            todos = r.get("todos", [])
            antes = {j: list(v) for j, v in self.progreso.items()}
            afegeix(self.progreso, todos)
            self.cuenta["enviats"] = sorted(set(self.cuenta["enviats"]) | set(r["aceptados"]) | set(todos))
            desa_json(FITXER_PROGRES, self.progreso)
            desa_json(FITXER_COMPTE, self.cuenta)
            if self.progreso != antes:
                if self.seguidor:
                    self.seguidor.fets |= set(self.progreso.get(self.juego["id"], []))
                self.pinta_juego()

        def mal(e):
            self.enviando = False
            if not isinstance(e, ErrorClau):
                self.di(f"{e} Se volverá a intentar.")
            elif not self.proceso:
                self.olvida("La web ha desconectado este ordenador. Vuelve a entrar.")
        self.segundo_plano(lambda: crida("enviar", {"llave": self.cuenta["llave"],
                                                    "logros": nuevos[:1000], "partidas": partidas}), bien, mal)

    def cada_minuto(self):
        self.tiempo.guarda()
        self.sincroniza()
        self.after(60_000, self.cada_minuto)


if __name__ == "__main__":
    App().mainloop()
