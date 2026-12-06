"""Genera src/pantallas.h con las pantallas que el X4 muestra sin el computador."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

RAIZ = Path(__file__).resolve().parent.parent

F = lambda n, s: ImageFont.truetype("/System/Library/Fonts/" + n, s)
T, N, S = F("SFNSRounded.ttf", 44), F("SFNS.ttf", 26), F("SFNS.ttf", 20)


def wifi_icono(d, cx, cy):
    for r in (20, 40, 60):
        d.arc((cx - r, cy - r, cx + r, cy + r), 225, 315, fill=0, width=9)
    d.ellipse((cx - 8, cy - 8, cx + 8, cy + 8), fill=0)


def base(titulo):
    img = Image.new("1", (800, 480), 1)
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, 799, 479), outline=0, width=4)
    wifi_icono(d, 400, 130)
    d.text((400, 170), titulo, font=T, fill=0, anchor="ma")
    return img, d


def configurar():
    img, d = base("Configura el Wi-Fi")
    pasos = ["1.  Desde tu teléfono, conéctate a la red  X4-Monitor",
             "2.  Abre en el navegador:  http://192.168.4.1",
             "3.  Elige tu red, escribe la clave y guarda"]
    for i, p in enumerate(pasos):
        d.text((90, 260 + i * 44), p, font=N, fill=0)
    d.text((400, 430), "Para volver a configurar: mantén ATRÁS al encender", font=S, fill=0, anchor="ma")
    return img


def esperando():
    img, d = base("Wi-Fi conectado")
    d.text((400, 260), "Esperando al computador en  x4monitor.local", font=N, fill=0, anchor="ma")
    d.text((400, 310), "El panel del computador se conecta solo.", font=S, fill=0, anchor="ma")
    d.text((400, 340), "Si no, en el computador:  x4monitor.py diagnostico", font=F("SFNSMono.ttf", 20), fill=0, anchor="ma")
    d.text((400, 430), "Para volver a configurar: mantén ATRÁS al encender", font=S, fill=0, anchor="ma")
    return img


def conectando():
    img, d = base("Conectando al Wi-Fi...")
    return img


with open(RAIZ / "firmware" / "src" / "pantallas.h", "w") as f:
    f.write("// Generado por tools/pantallas_fijas.py. No editar a mano.\n#pragma once\n#include <stdint.h>\n")
    for nombre, img in (("PANTALLA_CONFIGURAR", configurar()), ("PANTALLA_ESPERANDO", esperando()),
                        ("PANTALLA_CONECTANDO", conectando())):
        datos = img.tobytes()
        f.write("const uint8_t %s[%d] = {\n" % (nombre, len(datos)))
        for i in range(0, len(datos), 24):
            f.write("  " + ",".join("0x%02x" % b for b in datos[i:i + 24]) + ",\n")
        f.write("};\n")
print("ok")
