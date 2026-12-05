#!/usr/bin/env python3
"""Panel de monitores para el Xteink X4, controlado con sus botones.

Uso:  python panel.py                 (por Wi-Fi, busca x4monitor.local)
      python panel.py x4monitor.local     (Wi-Fi, o una IP)
      python panel.py /dev/cu.usbmodem101 (por cable)
      python panel.py /dev/cu.usbmodem101 --demo      (recorrido automatico)
      python panel.py --png        (guarda una imagen por pagina en vistas/)

Botones:  IZQ/DER  pagina      ATRAS    siguiente seccion
          ARR/ABA  desplazar   OK       actualizar ya (en Dispositivos: escanear)
          POWER    pausar / reanudar
"""
import calendar
import json
import queue
import socket
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import serial
from PIL import Image, ImageDraw, ImageFont

from datos import PUERTOS, Clima, Mac, Red

W, H = 800, 480
TOP, BOTTOM = 58, 446          # zona de contenido
M = 16                         # margen
INTERVALO = 1                  # segundos entre actualizaciones automaticas
CONFIG = Path.home() / ".x4monitor" / "config.json"


# ================================================================ dibujo
def _f(nombre, tam):
    try:
        return ImageFont.truetype("/System/Library/Fonts/" + nombre, tam)
    except OSError:
        return ImageFont.load_default(tam)


F = {"t": _f("SFNS.ttf", 22), "h": _f("SFNS.ttf", 17), "n": _f("SFNS.ttf", 19),
     "s": _f("SFNS.ttf", 15), "xl": _f("SFNSRounded.ttf", 64),
     "l": _f("SFNSRounded.ttf", 40), "m": _f("SFNSRounded.ttf", 28),
     "mono": _f("SFNSMono.ttf", 17), "monos": _f("SFNSMono.ttf", 15),
     "reloj": _f("SFNSRounded.ttf", 128)}


def humano(n, sufijo=""):
    if n is None:
        return "-"
    for u in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024:
            return ("%.0f %s" if u == "B" else "%.1f %s") % (n, u) + sufijo
        n /= 1024
    return "%.1f PB%s" % (n, sufijo)


def duracion(seg):
    seg = int(seg)
    d, h, m = seg // 86400, seg % 86400 // 3600, seg % 3600 // 60
    return "%dd %dh" % (d, h) if d else "%dh %02dm" % (h, m)


class Lienzo:
    def __init__(self):
        self.img = Image.new("1", (W, H), 1)
        self.d = ImageDraw.Draw(self.img)

    def texto(self, xy, s, f="n", anchor="la", blanco=False):
        self.d.text(xy, str(s), font=F[f], fill=1 if blanco else 0, anchor=anchor)

    def tarjeta(self, x, y, w, h, titulo=None, derecha=None):
        self.d.rounded_rectangle((x, y, x + w, y + h), radius=10, outline=0, width=2)
        if titulo:
            self.texto((x + 12, y + 8), titulo.upper(), "s")
            if derecha:
                self.texto((x + w - 12, y + 8), derecha, "s", anchor="ra")
        return x + 12, y + (32 if titulo else 12), w - 24

    def barra(self, x, y, w, pct, alto=14):
        self.d.rounded_rectangle((x, y, x + w, y + alto), radius=alto // 2, outline=0, width=2)
        lleno = int((w - 4) * max(0, min(pct, 100)) / 100)
        if lleno >= alto - 4:
            self.d.rounded_rectangle((x + 2, y + 2, x + 2 + lleno, y + alto - 2),
                                     radius=(alto - 4) // 2, fill=0)

    def grafica(self, x, y, w, h, series, maximo=None, rellenar=True):
        """series: lista de listas (None = hueco). La primera se rellena."""
        self.d.rectangle((x, y, x + w, y + h), outline=0, width=1)
        for i in range(1, 4):  # guias punteadas
            gy = y + h * i // 4
            for gx in range(x + 2, x + w, 8):
                self.d.point((gx, gy), 0)
        valores = [v for s in series for v in s if v is not None]
        if not valores:
            self.texto((x + w // 2, y + h // 2), "esperando datos", "s", "mm")
            return 0
        top = maximo or max(max(valores) * 1.15, 1e-9)
        paso = (w - 4) / (60 - 1)
        for n, serie in enumerate(series):
            base = 60 - len(serie)
            pts = [(x + 2 + (base + i) * paso, y + h - 2 - min(v, top) * (h - 4) / top)
                   if v is not None else None for i, v in enumerate(serie)]
            tramo = []
            for p in pts + [None]:
                if p:
                    tramo.append(p)
                    continue
                if len(tramo) > 1:
                    if n == 0 and rellenar:
                        poly = tramo + [(tramo[-1][0], y + h - 1), (tramo[0][0], y + h - 1)]
                        self._trama(poly)
                    self.d.line(tramo, fill=0, width=3 if n == 0 else 2)
                elif len(tramo) == 1:
                    self.d.ellipse((tramo[0][0] - 2, tramo[0][1] - 2,
                                    tramo[0][0] + 2, tramo[0][1] + 2), fill=0)
                tramo = []
        return top

    def _trama(self, poly):
        """Relleno gris simulado (puntos alternos) dentro del poligono."""
        mascara = Image.new("1", (W, H), 0)
        ImageDraw.Draw(mascara).polygon(poly, fill=1)
        x0, y0 = int(min(p[0] for p in poly)), int(min(p[1] for p in poly))
        x1, y1 = int(max(p[0] for p in poly)), int(max(p[1] for p in poly))
        for yy in range(y0, y1 + 1, 2):
            for xx in range(x0 + (yy // 2) % 2 * 2, x1 + 1, 4):
                if mascara.getpixel((xx, yy)):
                    self.d.point((xx, yy), 0)

    def anillo(self, cx, cy, r, pct, centro, sub=None):
        self.d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=0, width=3)
        self.d.arc((cx - r + 5, cy - r + 5, cx + r - 5, cy + r - 5), -90,
                   -90 + 360 * max(0, min(pct, 100)) / 100, fill=0, width=12)
        self.texto((cx, cy - (8 if sub else 0)), centro, "m", "mm")
        if sub:
            self.texto((cx, cy + 20), sub, "s", "mm")

    def dato(self, x, y, etiqueta, valor, f="n"):
        self.texto((x, y), etiqueta, "s")
        self.texto((x, y + 18), valor, f)

    def lista(self, x, y, w, filas, cols, scroll, alto=26, cabecera=None):
        """cols: [(ancho_relativo, alineacion)]. Devuelve filas visibles."""
        visibles = max(1, (BOTTOM - 8 - y - (alto if cabecera else 0)) // alto)
        inicio = max(0, min(scroll, len(filas) - visibles))
        total = sum(c[0] for c in cols)
        def fila(valores, yy, f):
            cx = x
            for (ancho, al), v in zip(cols, valores):
                aw = w * ancho / total
                self.texto((cx + aw - 4 if al == "r" else cx, yy), v, f,
                           anchor="ra" if al == "r" else "la")
                cx += aw
        if cabecera:
            fila(cabecera, y, "s")
            self.d.line((x, y + alto - 6, x + w, y + alto - 6), fill=0, width=1)
            y += alto
        for i, valores in enumerate(filas[inicio:inicio + visibles]):
            fila(valores, y + i * alto, "mono")
        if len(filas) > visibles:  # barra de desplazamiento
            bx, by, bh = x + w + 6, y, visibles * alto
            self.d.line((bx, by, bx, by + bh), fill=0, width=1)
            t = max(12, bh * visibles // len(filas))
            p = by + (bh - t) * inicio // max(1, len(filas) - visibles)
            self.d.rectangle((bx - 2, p, bx + 2, p + t), fill=0)
        return inicio, visibles


# ================================================================ paginas
def p_mac_resumen(c, s):
    m = s["mac"]
    ram = m["ram"]
    disco = m["volumenes"][0][1] if m["volumenes"] else None
    b = m["bateria"]
    anillos = [("CPU", m["cpu"], "%.0f%%" % m["cpu"], "%d nucleos" % len(m["nucleos"])),
               ("RAM", ram.percent, "%.0f%%" % ram.percent, humano(ram.total - ram.available)),
               ("DISCO", disco.percent if disco else 0,
                "%.0f%%" % disco.percent if disco else "-", humano(disco.free) + " libres" if disco else ""),
               ("BATERIA", b.percent if b else 0, "%.0f%%" % b.percent if b else "-",
                ("cargando" if b.power_plugged else "bateria") if b else "")]
    ancho = (W - 2 * M - 3 * 12) // 4
    for i, (nombre, pct, centro, sub) in enumerate(anillos):
        x = M + i * (ancho + 12)
        c.tarjeta(x, TOP, ancho, 196, nombre)
        c.anillo(x + ancho // 2, TOP + 112, 66, pct, centro, sub)
    x, y, w = c.tarjeta(M, TOP + 208, W - 2 * M, 172, "Actividad", "CPU  y  RAM (fina)")
    c.grafica(x, y + 4, w, 124, [list(m["cpu_hist"]), list(m["ram_hist"])], 100)


def p_mac_cpu(c, s):
    m = s["mac"]
    x, y, w = c.tarjeta(M, TOP, 470, 250, "Uso total", "%.1f%%" % m["cpu"])
    c.grafica(x, y + 4, w, 196, [list(m["cpu_hist"])], 100)
    x, y, w = c.tarjeta(M + 482, TOP, W - 2 * M - 482, 250, "Por nucleo")
    alto = min(26, 206 // max(1, len(m["nucleos"])))
    for i, v in enumerate(m["nucleos"]):
        c.texto((x, y + i * alto), "%d" % (i + 1), "s")
        c.barra(x + 22, y + i * alto + 2, w - 72, v, 12)
        c.texto((x + w, y + i * alto), "%.0f%%" % v, "s", "ra")
    x, y, w = c.tarjeta(M, TOP + 262, W - 2 * M, 126, "Sistema")
    l1, l5, l15 = m["carga"]
    col = w // 4
    c.dato(x, y, "Carga 1 / 5 / 15 min", "%.2f  %.2f  %.2f" % (l1, l5, l15))
    c.dato(x + col * 1.4, y, "Procesos", m["nprocs"])
    c.dato(x + col * 2.1, y, "Limite termico", "%d%%" % m["limite_cpu"])
    c.dato(x + col * 3, y, "Encendido", duracion(time.time() - m["arranque"]))
    c.dato(x, y + 46, "Procesador", m["chip"] or m["modelo"], "s")


def p_mac_memoria(c, s):
    m = s["mac"]
    r, sw = m["ram"], m["swap"]
    c.tarjeta(M, TOP, 250, 250, "RAM")
    c.anillo(M + 125, TOP + 140, 88, r.percent, "%.0f%%" % r.percent,
             "%s / %s" % (humano(r.total - r.available), humano(r.total)))
    x, y, w = c.tarjeta(M + 262, TOP, W - 2 * M - 262, 250, "Historial RAM", "100%")
    c.grafica(x, y + 4, w, 196, [list(m["ram_hist"])], 100)
    x, y, w = c.tarjeta(M, TOP + 262, W - 2 * M, 126, "Detalle")
    col = w / 5
    for i, (et, v) in enumerate([("Activa", getattr(r, "active", None)),
                                 ("Inactiva", getattr(r, "inactive", None)),
                                 ("Fija", getattr(r, "wired", None)),
                                 ("Disponible", r.available),
                                 ("Swap", sw.used)]):
        c.dato(x + i * col, y, et, humano(v))
    c.texto((x, y + 50), "Swap %s de %s" % (humano(sw.used), humano(sw.total)), "s")
    c.barra(x, y + 72, w, sw.percent, 12)


def p_mac_disco(c, s):
    m = s["mac"]
    x, y, w = c.tarjeta(M, TOP, W - 2 * M, 200, "Volumenes")
    for i, (punto, u) in enumerate(m["volumenes"][:4]):
        yy = y + i * 40
        nombre = "Macintosh HD" if punto == "/" else punto.replace("/Volumes/", "")
        c.texto((x, yy), nombre[:28], "n")
        c.texto((x + w, yy), "%s libres de %s" % (humano(u.free), humano(u.total)), "s", "ra")
        c.barra(x, yy + 24, w, u.percent, 10)
    x, y, w = c.tarjeta(M, TOP + 212, W - 2 * M, 176, "Actividad de disco")
    c.dato(x, y, "Lectura", humano(m["lectura"], "/s"), "l")
    c.dato(x + w // 2, y, "Escritura", humano(m["escritura"], "/s"), "l")


def p_mac_energia(c, s):
    m = s["mac"]
    b = m["bateria"]
    c.tarjeta(M, TOP, 300, 330, "Bateria")
    if b:
        cx, cy = M + 150, TOP + 160
        c.d.rounded_rectangle((cx - 90, cy - 45, cx + 80, cy + 45), radius=12, outline=0, width=4)
        c.d.rectangle((cx + 80, cy - 16, cx + 92, cy + 16), fill=0)
        lleno = int(162 * b.percent / 100)
        c.d.rounded_rectangle((cx - 86, cy - 41, cx - 86 + lleno, cy + 41), radius=8, fill=0)
        c.texto((cx, cy + 90), "%.0f%%" % b.percent, "l", "mm")
        if b.power_plugged:
            estado = "Conectado" + (" - carga completa" if b.percent >= 99 else " - cargando")
        elif b.secsleft and b.secsleft > 0:
            estado = "Quedan " + duracion(b.secsleft)
        else:
            estado = "Con bateria"
        c.texto((cx, cy + 130), estado, "s", "mm")
    else:
        c.texto((M + 150, TOP + 160), "Sin bateria", "n", "mm")
    x, y, w = c.tarjeta(M + 312, TOP, W - 2 * M - 312, 330, "Equipo")
    filas = [("Modelo", m["modelo"]), ("Procesador", m["chip"]),
             ("macOS", m["macos"]), ("Encendido hace", duracion(time.time() - m["arranque"])),
             ("Desde", datetime.fromtimestamp(m["arranque"]).strftime("%d/%m %H:%M")),
             ("Usuarios con sesion", m["usuarios"]),
             ("Limite termico CPU", "%d%%" % m["limite_cpu"])]
    for i, (et, v) in enumerate(filas):
        c.dato(x, y + i * 40, et, v or "-", "h")


def p_mac_procesos(c, s):
    m = s["mac"]
    filas = [(n[:24], "%.1f%%" % cpu, humano(rss)) for n, cpu, rss in m["top_cpu"]]
    filas += [("", "", "")] + [(n[:24], "%.1f%%" % cpu, humano(rss)) for n, cpu, rss in m["top_ram"]]
    x, y, w = c.tarjeta(M, TOP, W - 2 * M - 10, BOTTOM - TOP - 4, "Procesos",
                        "arriba: mas CPU   abajo: mas RAM")
    c.lista(x, y, w - 10, filas, [(6, "l"), (2, "r"), (2, "r")], s["scroll"],
            cabecera=("Nombre", "CPU", "Memoria"))


def ms(v):
    return "-" if v is None else ("%.0f ms" % v if v >= 10 else "%.1f ms" % v)


def p_red_conexion(c, s):
    r = s["red"]
    cx, wf = r["conexion"], r["wifi"]
    x, y, w = c.tarjeta(M, TOP, 380, 200, "Red local")
    c.dato(x, y, "IP del Mac", cx.get("ip", "-"), "m")
    c.dato(x, y + 56, "Router", cx.get("router", "-"), "h")
    c.dato(x + 180, y + 56, "Mascara", cx.get("mascara", "-"), "h")
    c.dato(x, y + 104, "DNS", "  ".join(cx.get("dns", [])) or "-", "h")
    x, y, w = c.tarjeta(M + 392, TOP, W - 2 * M - 392, 200, "Wi-Fi", cx.get("iface", ""))
    sen = wf.get("senal")
    if sen is not None:
        calidad = max(0, min(100, 2 * (sen + 100)))
        for i in range(5):  # barras de senal
            hb = 14 + i * 12
            bx = x + i * 18
            caja = (bx, y + 74 - hb, bx + 12, y + 74)
            c.d.rectangle(caja, fill=0) if calidad > i * 20 else c.d.rectangle(caja, outline=0, width=2)
        c.texto((x + 104, y + 10), "%d dBm" % sen, "m")
        c.texto((x + 104, y + 46), "ruido %s dBm  SNR %s" % (wf.get("ruido"), sen - (wf.get("ruido") or 0)), "s")
    c.dato(x, y + 84, "Canal", wf.get("canal") or "-", "h")
    c.dato(x, y + 122, "Modo / velocidad", "%s  %s Mbps" % (wf.get("modo", "-"), wf.get("tasa", "-")), "h")
    x, y, w = c.tarjeta(M, TOP + 212, W - 2 * M, 176, "Internet")
    lat = r["lat"]["1.1.1.1"]
    ult = next((v for v in reversed(lat) if v is not None), None)
    perdida = 100 * sum(v is None for v in lat) / len(lat) if lat else 0
    estado = "EN LINEA" if ult is not None else "SIN CONEXION"
    c.d.rounded_rectangle((x, y + 4, x + 200, y + 50), radius=23, fill=0)
    c.texto((x + 100, y + 27), estado, "h", "mm", blanco=True)
    c.dato(x + 230, y, "IP publica", r["ip_publica"], "h")
    c.dato(x + 450, y, "Latencia", ms(ult), "h")
    c.dato(x + 600, y, "Perdida", "%.0f%%" % perdida, "h")
    c.dato(x, y + 70, "Dispositivos en la red", "%d ahora   %d vistos en total" % (
        len(r["dispositivos"]), r["conocidos"]), "h")


def p_red_latencia(c, s):
    r = s["red"]
    nombres = [("router", "Router"), ("1.1.1.1", "Cloudflare"), ("8.8.8.8", "Google")]
    for i, (k, et) in enumerate(nombres):
        serie = r["lat"][k]
        vals = [v for v in serie if v is not None]
        y0 = TOP + i * 130
        x, y, w = c.tarjeta(M, y0, W - 2 * M, 120, et,
                            "prom %s  max %s  perdida %.0f%%" % (
                                ms(sum(vals) / len(vals)) if vals else "-",
                                ms(max(vals)) if vals else "-",
                                100 * (len(serie) - len(vals)) / len(serie) if serie else 0))
        ult = next((v for v in reversed(serie) if v is not None), None)
        c.texto((x, y + 18), ms(ult), "l")
        c.grafica(x + 170, y, w - 170, 74, [serie])


def p_red_trafico(c, s):
    r = s["red"]
    x, y, w = c.tarjeta(M, TOP, W - 2 * M, 250, "Trafico del Mac", "bajada (relleno) y subida")
    top = c.grafica(x, y + 4, w, 200, [r["bajada_hist"], r["subida_hist"]])
    c.texto((x + w - 4, y + 8), humano(top, "/s"), "s", "ra")
    x, y, w = c.tarjeta(M, TOP + 262, W - 2 * M, 126, "Ahora")
    col = w / 4
    c.dato(x, y, "Bajada", humano(r["bajada"], "/s"), "m")
    c.dato(x + col, y, "Subida", humano(r["subida"], "/s"), "m")
    c.dato(x + col * 2, y, "Total recibido", humano(r["total_rx"]), "m")
    c.dato(x + col * 3, y, "Total enviado", humano(r["total_tx"]), "m")
    if r["conexiones"] is not None:
        c.texto((x, y + 62), "%d conexiones abiertas" % r["conexiones"], "s")


def p_red_dispositivos(c, s):
    r = s["red"]
    disp = r["dispositivos"]
    if r["escaneando"]:
        derecha = "escaneando..."
    elif r["ultimo_escaneo"]:
        derecha = "%d equipos  -  hace %s" % (len(disp), duracion(time.time() - r["ultimo_escaneo"]))
    else:
        derecha = "primer escaneo en curso"
    x, y, w = c.tarjeta(M, TOP, W - 2 * M - 10, BOTTOM - TOP - 4, "Dispositivos en la red", derecha)
    filas = []
    for ip, d in disp.items():
        marca = "*" if d["nuevo"] else " "
        nombre = d["nombre"] or ("(MAC privada)" if d["aleatoria"] else "?")
        filas.append((marca + ip.split(".")[-1].rjust(3), nombre[:18], d["mac"][-8:] or "-", ms(d["lat"])))
    c.lista(x, y, w - 10, filas, [(1.2, "l"), (4, "l"), (2.2, "l"), (1.6, "r")], s["scroll"],
            cabecera=(".IP", "Nombre", "MAC", "Ping"))
    c.texto((x + w - 10, BOTTOM - 26), "* = nuevo en la ultima hora", "s", "ra")


def p_red_servicios(c, s):
    r = s["red"]
    filas = []
    for ip, d in r["dispositivos"].items():
        if d["puertos"]:
            nombres = sorted({PUERTOS[p] for p in d["puertos"]})
            filas.append((ip.split(".")[-1].rjust(3), (d["nombre"] or "?")[:16], " ".join(nombres)[:30]))
    x, y, w = c.tarjeta(M, TOP, W - 2 * M - 10, BOTTOM - TOP - 4, "Servicios abiertos",
                        "%d equipos con servicios" % len(filas))
    if not filas:
        c.texto((x + w // 2, y + 140), "Aun no hay resultados del escaneo", "n", "mm")
        return
    c.lista(x, y, w - 10, filas, [(1, "l"), (3.4, "l"), (5.6, "l")], s["scroll"],
            cabecera=(".IP", "Equipo", "Servicios"))


def p_reloj(c, s):
    ahora = datetime.now()
    c.texto(((W - 250) // 2, TOP + 120), ahora.strftime("%H:%M"), "reloj", "mm")
    dias = ["lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo"]
    meses = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
             "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
    c.texto(((W - 250) // 2, TOP + 230), "%s %d de %s" % (dias[ahora.weekday()].capitalize(),
                                                        ahora.day, meses[ahora.month - 1]), "m", "mm")
    semana = ahora.isocalendar()[1]
    dia_ano = ahora.timetuple().tm_yday
    c.texto(((W - 250) // 2, TOP + 270), "semana %d  -  dia %d del ano" % (semana, dia_ano), "s", "mm")
    c.barra(M + 20, TOP + 300, W - 300, 100 * dia_ano / (366 if calendar.isleap(ahora.year) else 365), 12)
    x, y, w = c.tarjeta(W - M - 240, TOP, 240, 330, meses[ahora.month - 1].capitalize() + " " + str(ahora.year))
    cw = w / 7
    for i, d in enumerate("LMMJVSD"):
        c.texto((x + i * cw + cw / 2, y + 6), d, "s", "ma")
    for fila, sem in enumerate(calendar.monthcalendar(ahora.year, ahora.month)):
        for col, dia in enumerate(sem):
            if not dia:
                continue
            cx, cy = x + col * cw + cw / 2, y + 44 + fila * 38
            hoy = dia == ahora.day
            if hoy:
                c.d.ellipse((cx - 15, cy - 15, cx + 15, cy + 15), fill=0)
            c.texto((cx, cy), dia, "h", "mm", blanco=hoy)


CODIGOS = {0: "Despejado", 1: "Casi despejado", 2: "Parcial nublado", 3: "Nublado",
           45: "Niebla", 48: "Niebla", 51: "Llovizna", 53: "Llovizna", 55: "Llovizna",
           61: "Lluvia debil", 63: "Lluvia", 65: "Lluvia fuerte", 80: "Chubascos",
           81: "Chubascos", 82: "Chubascos fuertes", 95: "Tormenta", 96: "Tormenta", 99: "Tormenta"}


def p_clima(c, s):
    clima = s["clima"]
    if not clima.config:
        x, y, w = c.tarjeta(M, TOP, W - 2 * M, 200, "Clima")
        c.texto((x, y + 10), "Desactivado. Activalo con:  ./x4monitor.py clima", "n")
        c.texto((x, y + 50), "(guarda tu ciudad en ~/.x4monitor/config.json)", "s")
        c.texto((x, y + 90), "Usa Open-Meteo (gratis, sin cuenta).", "s")
        return
    dat = clima.datos
    if not dat:
        c.texto((W // 2, H // 2), "Cargando clima...", "m", "mm")
        return
    cur, dia = dat["current"], dat["daily"]
    x, y, w = c.tarjeta(M, TOP, 360, 200, clima.config.get("nombre", "Clima"))
    c.texto((x, y + 4), "%.0f°" % cur["temperature_2m"], "xl")
    c.texto((x + 150, y + 14), CODIGOS.get(cur["weather_code"], "-"), "h")
    c.texto((x + 150, y + 42), "sensacion %.0f°" % cur["apparent_temperature"], "s")
    c.texto((x + 150, y + 64), "humedad %d%%" % cur["relative_humidity_2m"], "s")
    c.texto((x + 150, y + 86), "viento %.0f km/h" % cur["wind_speed_10m"], "s")
    c.texto((x, y + 124), "Sol  %s  -  %s" % (dia["sunrise"][0][-5:], dia["sunset"][0][-5:]), "s")
    x, y, w = c.tarjeta(M + 372, TOP, W - 2 * M - 372, 200, "Proximos dias")
    for i in range(1, 4):
        yy = y + (i - 1) * 50
        fecha = datetime.fromisoformat(dia["time"][i])
        c.texto((x, yy), ["Lun", "Mar", "Mie", "Jue", "Vie", "Sab", "Dom"][fecha.weekday()], "h")
        c.texto((x + 60, yy), CODIGOS.get(dia["weather_code"][i], "-"), "s")
        c.texto((x + w, yy), "%.0f° / %.0f°" % (dia["temperature_2m_max"][i], dia["temperature_2m_min"][i]), "h", "ra")
    x, y, w = c.tarjeta(M, TOP + 212, W - 2 * M, 176, "Proximas 24 h", "temperatura y lluvia %")
    hora = datetime.now().hour
    temps = dat["hourly"]["temperature_2m"][hora:hora + 24]
    lluvia = dat["hourly"]["precipitation_probability"][hora:hora + 24]
    c.grafica(x, y + 4, w, 120, [temps])
    for i in range(0, 24, 6):
        c.texto((x + 4 + i * (w - 8) / 23, y + 130), "%02dh %d%%" % ((hora + i) % 24, lluvia[i] or 0), "s")


SECCIONES = [
    ("MAC", [("Resumen", p_mac_resumen), ("CPU", p_mac_cpu), ("Memoria", p_mac_memoria),
             ("Almacenamiento", p_mac_disco), ("Energia y equipo", p_mac_energia),
             ("Procesos", p_mac_procesos)]),
    ("RED", [("Conexion", p_red_conexion), ("Latencia", p_red_latencia),
             ("Trafico", p_red_trafico), ("Dispositivos", p_red_dispositivos),
             ("Servicios", p_red_servicios)]),
    ("EXTRAS", [("Reloj", p_reloj), ("Clima", p_clima)]),
]


FRANJA_SUP = 22   # alto de la franja de botones superiores
FRANJA_DER = 30   # ancho de la franja de botones laterales


def icono(d, nombre, cx, cy, color=1, s=7):
    """Iconos minimos dibujados a mano (s = medio tamano)."""
    if nombre == "pausar":
        d.rectangle((cx - s + 1, cy - s, cx - 2, cy + s), fill=color)
        d.rectangle((cx + 2, cy - s, cx + s - 1, cy + s), fill=color)
    elif nombre == "seguir":
        d.polygon([(cx - s + 2, cy - s), (cx + s, cy), (cx - s + 2, cy + s)], fill=color)
    elif nombre == "subir":
        d.polygon([(cx, cy - s), (cx + s, cy + s - 2), (cx - s, cy + s - 2)], fill=color)
    elif nombre == "bajar":
        d.polygon([(cx - s, cy - s + 2), (cx + s, cy - s + 2), (cx, cy + s)], fill=color)
    elif nombre in ("sig", "ant"):
        k = 1 if nombre == "sig" else -1
        for dx in (-4, 3):
            d.line([(cx + k * (dx - 3), cy - s + 1), (cx + k * (dx + 3), cy),
                    (cx + k * (dx - 3), cy + s - 1)], fill=color, width=3)
    elif nombre == "actualizar":
        d.arc((cx - s, cy - s, cx + s, cy + s), 40, 330, fill=color, width=2)
        d.polygon([(cx + s + 3, cy - 3), (cx + s - 5, cy - 3), (cx + s - 1, cy + 3)], fill=color)
    elif nombre == "guia":
        d.ellipse((cx - s - 1, cy - s - 1, cx + s + 1, cy + s + 1), outline=color, width=2)
        d.rectangle((cx - 1, cy - 1, cx + 1, cy + 4), fill=color)
        d.rectangle((cx - 1, cy - 5, cx + 1, cy - 3), fill=color)
    elif nombre == "escanear":
        for r in (3, 7, 11):
            d.arc((cx - r, cy - r + 4, cx + r, cy + r + 4), 220, 320, fill=color, width=2)
        d.ellipse((cx - 2, cy + 2, cx + 2, cy + 6), fill=color)
    elif nombre == "seccion":
        for i, dy in enumerate((-5, 0, 5)):
            d.rectangle((cx - s, cy + dy - 1, cx + s, cy + dy + 1), fill=color)
            if i == 1:
                d.rectangle((cx - s, cy + dy - 1, cx - s + 3, cy + dy + 1), fill=1 - color)
    elif nombre == "reset":
        d.arc((cx - s, cy - s, cx + s, cy + s), 300, 240, fill=color, width=2)
        d.line((cx, cy - s - 1, cx, cy - 1), fill=color, width=2)


ICONO = {"POWER": "pausar", "UP": "subir", "DOWN": "bajar", "RESET": "reset",
         "RIGHT": "sig", "LEFT": "ant", "CONFIRM": "actualizar", "BACK": "seccion"}


def marcas_botones(c, botones, pausado=False, ok="guia", resaltado=None):
    """Un icono pequeno en la posicion fisica de cada boton."""
    c.d.rectangle((0, 0, W, FRANJA_SUP), fill=0)
    c.d.rectangle((W - FRANJA_DER, 0, W, H), fill=0)
    for b, x in botones.get("arriba", {}).items():
        nombre = "seguir" if (b == "POWER" and pausado) else ICONO[b]
        if b != "RESET":
            c.d.rounded_rectangle((x - 17, 2, x + 17, FRANJA_SUP - 3), radius=8,
                                  fill=1 if b == resaltado else None, outline=1, width=1)
        icono(c.d, nombre, x, FRANJA_SUP // 2, 0 if b == resaltado else 1,
              s=5 if b == "RESET" else 6)
    for b, y in botones.get("derecha", {}).items():
        nombre = ok if b == "CONFIRM" else ICONO[b]
        cx = W - FRANJA_DER // 2
        c.d.rounded_rectangle((cx - 12, y - 18, cx + 12, y + 18), radius=8,
                              fill=1 if b == resaltado else None, outline=1, width=1)
        icono(c.d, nombre, cx, y, 0 if b == resaltado else 1)


def componer(estado, seccion, pagina, pausado, pie=None, botones=None):
    global W, H, TOP, BOTTOM
    total = Lienzo()
    # la pagina se dibuja en el espacio libre entre las franjas
    guardado = W, H, TOP, BOTTOM
    W, H = guardado[0] - FRANJA_DER, guardado[1] - FRANJA_SUP
    TOP, BOTTOM = 40, H - 22
    try:
        c = Lienzo()
        x = M
        for i, (nombre, _) in enumerate(SECCIONES):
            ancho = c.d.textlength(nombre, font=F["s"]) + 22
            if i == seccion:
                c.d.rounded_rectangle((x, 6, x + ancho, 30), radius=12, fill=0)
                c.texto((x + ancho / 2, 18), nombre, "s", "mm", blanco=True)
            else:
                c.texto((x + ancho / 2, 18), nombre, "s", "mm")
            x += ancho + 4
        titulo, funcion = SECCIONES[seccion][1][pagina]
        c.texto((W - M, 18), titulo + "   " + datetime.now().strftime("%H:%M"), "h", "rm")
        try:
            funcion(c, estado)
        except Exception as e:  # una pagina rota no debe tumbar el panel
            c.texto((W // 2, H // 2), "Error en la pagina: %s" % e, "s", "mm")
        paginas = len(SECCIONES[seccion][1])
        for i in range(paginas):
            px = M + 6 + i * 18
            caja = (px - 5, H - 16, px + 5, H - 6)
            c.d.ellipse(caja, fill=0) if i == pagina else c.d.ellipse(caja, outline=0, width=2)
        if pausado:
            pie = "PAUSADO"
        if pie:
            c.texto((W - M, H - 11), pie, "s", "rm")
        contenido = c.img
    finally:
        W, H, TOP, BOTTOM = guardado
    total.img.paste(contenido, (0, FRANJA_SUP))
    ok = "escanear" if titulo in ("Dispositivos", "Servicios") else "actualizar"
    marcas_botones(total, botones or {}, pausado, ok)
    return total.img


# ================================================================ guia
FUNCION = {"LEFT": ("IZQUIERDA", "Pagina anterior"),
           "RIGHT": ("DERECHA", "Pagina siguiente"),
           "BACK": ("ATRAS", "Cambiar de seccion"),
           "CONFIRM": ("OK", "Actualizar / escanear red"),
           "UP": ("ARRIBA", "Subir en listas"),
           "DOWN": ("ABAJO", "Bajar en listas"),
           "POWER": ("POWER", "Pausar / reanudar")}


# Posicion fisica de cada boton del Xteink X4 (pixeles de la pantalla 800x480)
BOTONES_X4 = {"arriba": {"POWER": 160, "UP": 360, "DOWN": 480, "RESET": 680},
              "derecha": {"RIGHT": 80, "LEFT": 200, "CONFIRM": 280, "BACK": 400}}


def cargar_config():
    try:
        return json.loads(CONFIG.read_text())
    except (OSError, ValueError):
        return {}


def guardar_config(cambios):
    cfg = cargar_config()
    cfg.update(cambios)
    CONFIG.parent.mkdir(exist_ok=True)
    CONFIG.write_text(json.dumps(cfg, indent=2, ensure_ascii=False))


def _caja_etiqueta(c, boton):
    nombre, funcion = FUNCION[boton]
    w = max(c.d.textlength(nombre, font=F["h"]), c.d.textlength(funcion, font=F["s"])) + 20
    return w, 50


def _dibujar_etiqueta(c, caja, boton, resaltado):
    nombre, funcion = FUNCION[boton]
    x0, y0, x1, y1 = caja
    if resaltado:
        c.d.rounded_rectangle(caja, radius=10, fill=0)
    else:
        c.d.rounded_rectangle(caja, radius=10, outline=0, width=2)
    c.texto(((x0 + x1) / 2, y0 + 15), nombre, "h", "mm", blanco=resaltado)
    c.texto(((x0 + x1) / 2, y0 + 36), funcion, "s", "mm", blanco=resaltado)


def _choca(a, b, sep=6):
    return not (a[2] + sep <= b[0] or b[2] + sep <= a[0] or a[3] + sep <= b[1] or b[3] + sep <= a[1])


def componer_guia(botones, resaltado=None, aviso=None):
    """Cada etiqueta queda junto a su boton fisico (posiciones de config.json)."""
    c = Lienzo()
    arriba = sorted(botones.get("arriba", {}).items(), key=lambda kv: kv[1])
    derecha = sorted(botones.get("derecha", {}).items(), key=lambda kv: kv[1])
    ocupadas = []
    # botones del borde derecho: flecha horizontal hasta el borde
    for b, y in derecha:
        w, h = _caja_etiqueta(c, b)
        caja = [W - 34 - w, y - h / 2, W - 34, y + h / 2]
        ocupadas.append(caja)
        c.d.polygon([(W - 2, y), (W - 18, y - 10), (W - 18, y + 10)], fill=0)
        c.d.line((W - 34, y, W - 18, y), fill=0, width=3)
        _dibujar_etiqueta(c, caja, b, b == resaltado)
    # botones del borde superior: flecha vertical, etiqueta en la primera fila libre
    for b, x in arriba:
        if b == "RESET":
            w, h = c.d.textlength("RESET: reinicia el X4", font=F["s"]) + 20, 28
        else:
            w, h = _caja_etiqueta(c, b)
        y = 30
        if b == "RESET":  # etiqueta chica pegada al borde, junto a la flecha
            caja = [x - w - 16, 2, x - 16, 2 + h]
            ocupadas.append(caja)
            c.d.polygon([(x, 2), (x - 10, 18), (x + 10, 18)], fill=0)
            c.d.rounded_rectangle(caja, radius=8, outline=0, width=2)
            c.texto(((caja[0] + caja[2]) / 2, caja[1] + h / 2), "RESET: reinicia el X4", "s", "mm")
            continue
        while True:
            caja = [x - w / 2, y, x + w / 2, y + h]
            # si choca con el borde derecho, correrla a la izquierda
            if caja[2] > W - 8:
                caja[0], caja[2] = W - 8 - w, W - 8
            if not any(_choca(caja, o) for o in ocupadas):
                break
            # probar corriendola a la izquierda antes de bajar
            izq = [x - w - 4, y, x - 4, y + h]
            if not any(_choca(izq, o) for o in ocupadas):
                caja = izq
                break
            y += 8
        ocupadas.append(caja)
        c.d.polygon([(x, 2), (x - 10, 18), (x + 10, 18)], fill=0)
        if caja[0] <= x <= caja[2]:
            c.d.line((x, 18, x, caja[1]), fill=0, width=3)
        else:  # codo hasta la etiqueta corrida
            c.d.line((x, 18, x, caja[1] + h / 2), fill=0, width=3)
            c.d.line((x, caja[1] + h / 2, caja[2], caja[1] + h / 2), fill=0, width=3)
        if b == "RESET":
            c.d.rounded_rectangle(caja, radius=8, outline=0, width=2)
            for k in range(0, int(caja[2] - caja[0]), 6):  # borde de advertencia
                c.d.point((caja[0] + k, caja[3] + 3), 0)
            c.texto(((caja[0] + caja[2]) / 2, caja[1] + h / 2), "RESET: reinicia el X4", "s", "mm")
        else:
            _dibujar_etiqueta(c, caja, b, b == resaltado)
    # centro: explicacion
    abajo = max([o[3] for o in ocupadas if o[0] < W - 260] + [60])
    cx = (W - 230) // 2
    cy = (abajo + H) // 2
    if resaltado:
        nombre, funcion = FUNCION[resaltado]
        c.texto((cx, cy - 50), nombre, "l", "mm")
        c.texto((cx, cy), funcion, "m", "mm")
        c.texto((cx, cy + 44), "Presiona otro boton para conocerlo", "s", "mm")
    else:
        c.texto((cx, cy - 40), aviso or "Guia de botones", "l", "mm")
        c.texto((cx, cy + 6), "Presiona cualquier boton para resaltarlo", "n", "mm")
        c.texto((cx, cy + 38), "Se cierra sola tras 10 s sin tocar nada", "s", "mm")
    return c.img


def pantalla_texto(lineas, grande=None):
    c = Lienzo()
    y = 120
    if grande:
        c.texto((W // 2, 80), grande, "l", "mm")
        y = 150
    for linea in lineas:
        c.texto((W // 2, y), linea, "n", "mm")
        y += 36
    return c.img


def calibrar(x4):
    pasos = [("derecha", "Presiona, UNO POR UNO, los botones del borde DERECHO",
              "de ARRIBA hacia ABAJO."),
             ("arriba", "Ahora presiona, uno por uno, los del borde SUPERIOR",
              "de IZQUIERDA a DERECHA.")]
    resultado = {}
    usados = set()
    for clave, l1, l2 in pasos:
        orden = []
        x4.enviar(pantalla_texto([l1, l2, "", "Cuando termines espera 6 segundos.",
                                  "(Si no hay botones en ese borde, solo espera.)"],
                                 "Calibracion"))
        while not x4.botones.empty():
            x4.botones.get_nowait()
        limite = time.time() + 20
        while time.time() < limite:
            try:
                b = x4.botones.get(timeout=0.2)
            except queue.Empty:
                continue
            if b in FUNCION and b not in usados:
                orden.append(b)
                usados.add(b)
                print("  %s: %s" % (clave, b), flush=True)
                x4.enviar(pantalla_texto(["Registrados: " + ", ".join(FUNCION[o][0] for o in orden),
                                          "Sigue, o espera 6 segundos para continuar."], "Calibracion"))
            limite = time.time() + 6 if orden else limite
        resultado[clave] = orden
    guardar_config({"botones": resultado})
    print("Botones guardados en config.json:", resultado, flush=True)
    return resultado


# ================================================================ X4
class PuertoTCP:
    """Imita lo que usamos de serial.Serial, pero sobre Wi-Fi."""

    def __init__(self, destino):
        host, _, puerto = destino.partition(":")
        self.s = socket.create_connection((host, int(puerto or 4040)), timeout=5)
        self.s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.s.settimeout(0.2)
        self.resto = b""

    def write(self, datos):
        self.s.settimeout(5)
        try:
            self.s.sendall(datos)
        finally:
            self.s.settimeout(0.2)

    def flush(self):
        pass

    def readline(self):
        while b"\n" not in self.resto:
            try:
                trozo = self.s.recv(512)
            except socket.timeout:
                return b""
            if not trozo:
                raise OSError("el X4 cerro la conexion")
            self.resto += trozo
        linea, self.resto = self.resto.split(b"\n", 1)
        return linea + b"\n"

    def close(self):
        self.s.close()


class X4:
    """Habla con el firmware: envia cuadros y recibe pulsaciones."""

    def __init__(self, puerto):
        self.puerto = puerto
        self.p = None
        self.cerrojo = threading.Lock()
        self.abierto_en = 0
        self._abrir()
        self.botones = queue.Queue()
        self.respuestas = queue.Queue()
        threading.Thread(target=self._leer, daemon=True).start()

    def _abrir(self):
        """Abre el puerto, esperando a que el X4 reaparezca si se desconecto."""
        with self.cerrojo:
            if self.p and time.time() - self.abierto_en < 3:
                return  # el otro hilo acaba de reconectar
            self._abrir_ya()

    def _abrir_ya(self):
        while True:
            try:
                if self.p:
                    self.p.close()
                if self.puerto.startswith("/dev/"):
                    self.p = serial.Serial(self.puerto, 115200, timeout=0.2, write_timeout=5)
                else:
                    self.p = PuertoTCP(self.puerto)
                print(time.strftime("%H:%M:%S"), "conectado a", self.puerto, flush=True)
                self.abierto_en = time.time()
                return
            except (serial.SerialException, OSError):
                print(time.strftime("%H:%M:%S"), "esperando al X4...", flush=True)
                time.sleep(2)

    def _leer(self):
        while True:
            try:
                linea = self.p.readline().strip().decode(errors="replace")
            except (serial.SerialException, OSError, TypeError, AttributeError):
                time.sleep(1)
                if not self.puerto.startswith("/dev/"):
                    self._abrir()
                continue
            if linea.startswith("BTN "):
                self.botones.put(linea[4:])
            elif linea:
                self.respuestas.put(linea)

    def _esperar(self, texto, seg):
        fin = time.time() + seg
        while time.time() < fin:
            try:
                r = self.respuestas.get(timeout=max(0.01, fin - time.time()))
            except queue.Empty:
                return False
            if r == texto:
                return True
            if r.startswith("ERR"):
                return False
        return False

    def enviar(self, img):
        try:
            return self._enviar(img)
        except (serial.SerialException, OSError):
            print(time.strftime("%H:%M:%S"), "X4 desconectado, reconectando", flush=True)
            time.sleep(1)
            self._abrir()
            return False

    def _enviar(self, img):
        datos = img.tobytes()
        while not self.respuestas.empty():
            self.respuestas.get_nowait()
        self.p.write(b"X4IM")
        if not self._esperar("GO", 2):
            return False
        if isinstance(self.p, PuertoTCP):  # Wi-Fi: una sola rafaga, TCP confirma
            self.p.write(datos)
        else:
            for i in range(0, len(datos), 1024):
                self.p.write(datos[i:i + 1024])
                self.p.flush()
                if not self._esperar("K", 3):
                    return False
        return self._esperar("OK", 15)


class Recolector:
    """Mide en segundo plano para que dibujar tras un boton sea inmediato."""

    def __init__(self, mac, red, clima):
        self.mac, self.red, self.clima = mac, red, clima
        self.ultimo = {"mac": mac.leer(), "red": red.leer()}
        threading.Thread(target=self._bucle, daemon=True).start()

    def _bucle(self):
        while True:
            time.sleep(1)
            try:
                self.ultimo = {"mac": self.mac.leer(), "red": self.red.leer()}
            except Exception as e:
                print("error midiendo:", e, flush=True)

    def estado(self, scroll):
        return dict(self.ultimo, clima=self.clima, scroll=scroll)


def recolectar(mac, red, clima, scroll):
    return {"mac": mac.leer(), "red": red.leer(), "clima": clima, "scroll": scroll}


def main():
    if len(sys.argv) < 2 or sys.argv[1].startswith("--demo"):
        sys.argv.insert(1, "x4monitor.local")
    try:
        config = json.loads(CONFIG.read_text())
    except (OSError, ValueError):
        config = {}
    mac, red, clima = Mac(), Red(), Clima(config)

    if sys.argv[1] == "--png":
        print("Midiendo (incluye un escaneo de la red, ~30 s)...")
        time.sleep(2)
        while not red.ultimo_escaneo:
            time.sleep(1)
        time.sleep(3)
        carpeta = Path("vistas")
        carpeta.mkdir(exist_ok=True)
        estado = recolectar(mac, red, clima, 0)
        for si, (sec, paginas) in enumerate(SECCIONES):
            for pi, (nombre, _) in enumerate(paginas):
                ruta = carpeta / ("%d%d_%s_%s.png" % (si, pi, sec, nombre.split()[0]))
                componer(estado, si, pi, False, botones=cargar_config().get('botones', {})).save(ruta)
                print("  ", ruta)
        return

    x4 = X4(sys.argv[1])
    datos = Recolector(mac, red, clima)
    seccion = pagina = scroll = 0
    pausado = False
    proximo = 0
    print(__doc__)
    botones = cargar_config().get("botones") or BOTONES_X4
    demo = "--demo" in sys.argv
    guia_hasta = 0
    paginas = [(si, pi) for si, (_, ps) in enumerate(SECCIONES) for pi in range(len(ps))]
    paso_demo, demo_cambio = -1, 0

    if demo:
        print("Modo demo: cualquier boton lo termina.", flush=True)
    while True:
        cambio = False
        try:
            boton = x4.botones.get(timeout=0.2)
        except queue.Empty:
            boton = None
        if boton and demo:
            demo = False
            boton = None
            guia_hasta = 0
            cambio = True
        if boton and time.time() < guia_hasta:
            # en la guia cada boton solo se resalta
            guia_hasta = time.time() + 10
            x4.enviar(componer_guia(botones, boton))
            continue
        if guia_hasta and time.time() >= guia_hasta:
            guia_hasta, cambio = 0, True
        if demo and time.time() >= demo_cambio:
            paso_demo = (paso_demo + 1) % (len(paginas) + 1)
            demo_cambio = time.time() + (14 if paso_demo == 0 else 7)
            if paso_demo == 0:
                x4.enviar(componer_guia(botones, aviso="Modo demostracion"))
                continue
            seccion, pagina = paginas[paso_demo - 1]
            titulo = SECCIONES[seccion][1][pagina][0]
            como = "DERECHA siguiente pagina" if pagina else "ATRAS cambia a esta seccion"
            img = componer(datos.estado(0), seccion, pagina, False,
                           pie="DEMO %d/%d" % (paso_demo, len(paginas)), botones=botones)
            x4.enviar(img)
            continue
        if demo:
            continue
        if boton:
            cambio = True
            n = len(SECCIONES[seccion][1])
            if boton == "RIGHT":
                pagina, scroll = (pagina + 1) % n, 0
            elif boton == "LEFT":
                pagina, scroll = (pagina - 1) % n, 0
            elif boton == "BACK":
                seccion, pagina, scroll = (seccion + 1) % len(SECCIONES), 0, 0
            elif boton == "DOWN":
                scroll += 5
            elif boton == "UP":
                scroll = max(0, scroll - 5)
            elif boton == "CONFIRM" and SECCIONES[seccion][1][pagina][0] in ("Dispositivos", "Servicios"):
                red.escanear_ya()
            elif boton == "CONFIRM":
                pass  # actualizar ahora: el cuadro se redibuja abajo con datos frescos
            elif boton == "POWER":
                pausado = not pausado
            # juntar pulsaciones seguidas antes de dibujar
            time.sleep(0.15)
            if not x4.botones.empty():
                continue
        if cambio or (not pausado and time.time() >= proximo):
            img = componer(datos.estado(scroll), seccion, pagina, pausado, botones=botones)
            inicio = time.time()
            if x4.enviar(img):
                if boton:
                    print(time.strftime("%H:%M:%S"), "boton %s: %.2f s" % (boton, time.time() - inicio), flush=True)
                proximo = time.time() + INTERVALO
            else:
                print(time.strftime("%H:%M:%S"), "fallo el envio, reintentando", flush=True)
                proximo = time.time() + 2


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nListo.")
