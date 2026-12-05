#!/usr/bin/env python3
"""Genera las capturas para el README con datos ficticios.

Uso:  python tools/capturas.py
Salida: docs/capturas/  (pantallas tal cual, en marco de dispositivo y galeria)
"""
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "host"))
sys.argv = sys.argv[:1]

import ficticio  # noqa: E402
import panel  # noqa: E402

SALIDA = RAIZ / "docs" / "capturas"
BOTONES = {"arriba": {"POWER": 160, "UP": 360, "DOWN": 480, "RESET": 680},
           "derecha": {"RIGHT": 80, "LEFT": 200, "CONFIRM": 280, "BACK": 400}}


def marco(pantalla):
    """Pone la pantalla dentro de un dibujo simple del X4, con sus botones."""
    borde, ancho, alto = 46, 800, 480
    img = Image.new("RGB", (ancho + 2 * borde + 40, alto + 2 * borde + 40), (246, 246, 244))
    d = ImageDraw.Draw(img)
    x0, y0 = 20, 20
    cuerpo = (x0, y0, x0 + ancho + 2 * borde, y0 + alto + 2 * borde)
    d.rounded_rectangle((cuerpo[0] + 4, cuerpo[1] + 6, cuerpo[2] + 4, cuerpo[3] + 6), radius=34, fill=(214, 214, 210))
    d.rounded_rectangle(cuerpo, radius=34, fill=(38, 38, 40))
    for x in BOTONES["arriba"].values():  # botones del borde superior
        d.rounded_rectangle((x0 + borde + x - 18, y0 - 6, x0 + borde + x + 18, y0 + 3), radius=3, fill=(70, 70, 74))
    for y in BOTONES["derecha"].values():  # botones del borde derecho
        d.rounded_rectangle((cuerpo[2] - 3, y0 + borde + y - 22, cuerpo[2] + 6, y0 + borde + y + 22), radius=3, fill=(70, 70, 74))
    papel = pantalla.convert("L").point(lambda v: 232 if v else 40).convert("RGB")
    img.paste(papel, (x0 + borde, y0 + borde))
    return img


def main():
    SALIDA.mkdir(parents=True, exist_ok=True)
    estado = ficticio.estado()
    pantallas = []
    for si, (seccion, paginas) in enumerate(panel.SECCIONES):
        for pi, (titulo, _) in enumerate(paginas):
            img = panel.componer(estado, si, pi, False, botones=BOTONES)
            nombre = "%d%d-%s-%s" % (si, pi, seccion.lower(), titulo.split()[0].lower())
            img.save(SALIDA / (nombre + ".png"))
            marco(img).save(SALIDA / (nombre + "-dispositivo.png"))
            pantallas.append((seccion + " · " + titulo, img))
            print("  " + nombre)
    guia = panel.componer_guia(BOTONES, "RIGHT", None)
    guia.save(SALIDA / "guia-botones.png")
    marco(guia).save(SALIDA / "guia-botones-dispositivo.png")

    # galeria: todas las paginas en una sola imagen
    cols, esc = 3, 0.5
    w, h = int(800 * esc), int(480 * esc)
    filas = (len(pantallas) + cols - 1) // cols
    fuente = ImageFont.truetype("/System/Library/Fonts/SFNS.ttf", 18)
    galeria = Image.new("RGB", (cols * (w + 24) + 24, filas * (h + 54) + 24), (246, 246, 244))
    d = ImageDraw.Draw(galeria)
    for i, (titulo, img) in enumerate(pantallas):
        x, y = 24 + (i % cols) * (w + 24), 24 + (i // cols) * (h + 54)
        d.text((x, y), titulo, font=fuente, fill=(40, 40, 40))
        mini = img.convert("L").resize((w, h), Image.LANCZOS).convert("RGB")
        galeria.paste(mini, (x, y + 26))
        d.rectangle((x - 1, y + 25, x + w, y + 26 + h), outline=(180, 180, 180))
    galeria.save(SALIDA / "galeria.png")
    print("Listo:", SALIDA)


if __name__ == "__main__":
    main()
