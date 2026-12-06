#!/usr/bin/env python3
"""Prueba de humo multiplataforma (la usa GitHub Actions en macOS, Windows y Linux).

Comprueba que:
  1. cada funcion de plataforma.py responde sin fallar en este sistema,
  2. el recolector de datos real lee el equipo,
  3. todas las paginas del panel se dibujan, con datos reales y ficticios.
No necesita el X4. Deja las imagenes en ./prueba-salida para revisarlas.

Uso:  python tools/prueba.py
"""
import sys
import time
import traceback
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "host"))
sys.argv = sys.argv[:1]

import plataforma as so  # noqa: E402

SALIDA = Path("prueba-salida")
fallos = []


def paso(nombre, funcion):
    try:
        valor = funcion()
        print("  ok   %-22s %s" % (nombre, repr(valor)[:90]))
        return valor
    except Exception:  # la prueba debe seguir para informar todo
        fallos.append(nombre)
        print("  FALLO %s\n%s" % (nombre, traceback.format_exc()))
        return None


print("Sistema:", so.SISTEMA)
paso("info_equipo", so.info_equipo)
paso("limite_termico", so.limite_termico)
paso("ping 127.0.0.1", lambda: so.ping("127.0.0.1"))
paso("tabla_arp", lambda: len(so.tabla_arp()))
conexion = paso("conexion", lambda: {k: bool(v) for k, v in so.conexion().items()}) or {}
paso("wifi", lambda: so.wifi(so.conexion().get("iface", "")))
paso("puertos_x4", so.puertos_x4)
for estilo in ("normal", "redonda", "mono"):
    paso("fuente " + estilo, lambda e=estilo: getattr(so.fuente(e, 20), "path", "predeterminada de Pillow"))

import datos  # noqa: E402
import ficticio  # noqa: E402
import panel  # noqa: E402

equipo = paso("Equipo()", datos.Equipo)
real = None
if equipo:
    time.sleep(1)
    real = paso("Equipo.leer()", lambda: equipo.leer())

SALIDA.mkdir(exist_ok=True)
juegos = [("ficticio", ficticio.estado())]
if real:
    estado_real = ficticio.estado()
    estado_real["mac"] = real   # pagina EQUIPO con datos reales; la red queda ficticia
    juegos.append(("real", estado_real))
for nombre, estado in juegos:
    for si, (seccion, paginas) in enumerate(panel.SECCIONES):
        for pi, (titulo, _) in enumerate(paginas):
            etiqueta = "%s %s/%s" % (nombre, seccion, titulo)
            img = paso("dibujar " + etiqueta[:13],
                       lambda: panel.componer(estado, si, pi, False, botones=panel.BOTONES_X4))
            if img is not None:
                img.save(SALIDA / ("%s-%d%d.png" % (nombre, si, pi)))

print()
if fallos:
    print("FALLARON %d pasos: %s" % (len(fallos), ", ".join(fallos)))
    sys.exit(1)
print("Todo bien en %s." % so.SISTEMA)
