#!/usr/bin/env python3
"""X4 Monitor: convierte el Xteink X4 en un panel de monitoreo para tu Mac.

Comandos:
  instalar              Todo en uno: respalda, flashea, configura el Wi-Fi y deja
                        el panel arrancando solo al iniciar sesion.
  instalar --solo-panel Si ya flasheaste desde la pagina web: solo prepara el
                        panel del Mac y su arranque automatico.
  respaldar             Copia completa (16 MB) del firmware actual del X4.
  verificar [archivo]   Revisa que el X4 sea compatible (particiones, espacio).
  flashear              Escribe el firmware de X4 Monitor (pide respaldo antes).
  restaurar [archivo]   Vuelve al firmware original desde un respaldo.
  panel [destino]       Inicia el panel en esta terminal (Wi-Fi o /dev/cu.usbmodem...).
  demo [destino]        Panel en modo demostracion (recorre todas las paginas).
  servicio instalar|quitar|estado
                        Arranque automatico del panel al iniciar sesion.
  clima "Ciudad"        Activa la pagina de clima para esa ciudad.
  diagnostico           Revisa cable, Wi-Fi, servicio y muestra el registro.

Opciones:  --puerto /dev/cu.usbmodemXXX   --si (no preguntar, aceptar todo)
"""
import glob
import hashlib
import json
import os
import socket
import struct
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
FIRMWARE = RAIZ / "firmware" / "x4-monitor.bin"
PANEL = RAIZ / "host" / "panel.py"
DATOS = Path.home() / ".x4monitor"
RESPALDOS = DATOS / "respaldos"
CONFIG = DATOS / "config.json"
ETIQUETA = "com.x4monitor.panel"
PLIST = Path.home() / "Library" / "LaunchAgents" / (ETIQUETA + ".plist")
LOG = Path.home() / "Library" / "Logs" / "x4monitor.log"
HOST = "x4monitor.local"
TAM_FLASH = 16 * 1024 * 1024
DIR_APP0 = 0x10000
MAGIA_WIFI = b"\x31\x4d\x34\x58"  # "X4M1": clave Wi-Fi guardada por el firmware

ARGS = sys.argv[1:]
SI = "--si" in ARGS


# ------------------------------------------------------------------ utilidades
def titulo(texto):
    print("\n\033[1m== %s ==\033[0m" % texto)


def ok(texto):
    print("  \033[32m✓\033[0m " + texto)


def aviso(texto):
    print("  \033[33m!\033[0m " + texto)


def fallo(texto):
    sys.exit("  \033[31m✗\033[0m " + texto)


def preguntar(texto):
    if SI:
        print("  %s [s/n] s (--si)" % texto)
        return True
    return input("  %s [s/n] " % texto).strip().lower() in ("s", "si", "sí", "y", "yes")


def opcion(nombre):
    if nombre in ARGS:
        i = ARGS.index(nombre)
        if i + 1 < len(ARGS):
            return ARGS[i + 1]
    return None


def posicionales():
    salida, saltar = [], False
    for a in ARGS:
        if saltar:
            saltar = False
        elif a == "--puerto":
            saltar = True
        elif not a.startswith("--"):
            salida.append(a)
    return salida


def esptool(*args, puerto, mostrar=True):
    cmd = [sys.executable, "-m", "esptool", "--chip", "esp32c3", "--port", puerto, *args]
    r = subprocess.run(cmd, capture_output=not mostrar, text=True)
    if r.returncode != 0:
        if not mostrar:
            print(r.stdout[-1500:], r.stderr[-1500:])
        fallo("esptool fallo (%s). Revisa el cable y vuelve a intentar." % args[0])
    return r.stdout if not mostrar else ""


def sha256(ruta):
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def detectar_puerto():
    elegido = opcion("--puerto")
    if elegido:
        return elegido
    puertos = sorted(glob.glob("/dev/cu.usbmodem*"))
    if not puertos:
        fallo("No encuentro el X4 por USB. Conectalo con un cable USB-C de datos "
              "(no solo de carga) y vuelve a intentar.")
    if len(puertos) > 1:
        aviso("Hay varios dispositivos: %s. Usando %s (cambia con --puerto)." % (", ".join(puertos), puertos[0]))
    return puertos[0]


def respaldo_mas_reciente():
    lista = sorted(RESPALDOS.glob("x4-respaldo-*.bin"))
    return lista[-1] if lista else None


# ------------------------------------------------------------------ comandos
def respaldar(puerto=None):
    puerto = puerto or detectar_puerto()
    titulo("Respaldo del firmware original")
    RESPALDOS.mkdir(parents=True, exist_ok=True)
    salida = esptool("flash-id", puerto=puerto, mostrar=False)
    if "16MB" not in salida:
        aviso("La flash no se reporta como 16 MB. Este programa solo se probo en el X4 de 16 MB.")
        if not preguntar("¿Continuar de todos modos?"):
            sys.exit(1)
    ruta = RESPALDOS / ("x4-respaldo-%s.bin" % datetime.now().strftime("%Y%m%d-%H%M%S"))
    print("  Leyendo 16 MB (tarda unos 2-3 minutos)...")
    esptool("read-flash", "0x0", hex(TAM_FLASH), str(ruta), puerto=puerto)
    if ruta.stat().st_size != TAM_FLASH:
        fallo("El respaldo quedo incompleto. Vuelve a intentar.")
    suma = sha256(ruta)
    ruta.with_suffix(".sha256").write_text("%s  %s\n" % (suma, ruta.name))
    ok("Respaldo guardado: %s" % ruta)
    ok("SHA-256: %s" % suma)
    aviso("Guarda este archivo. Puede contener datos de tu equipo (p. ej. claves Wi-Fi): no lo compartas.")
    return ruta


def leer_particiones(imagen):
    tabla = []
    for o in range(0x8000, 0x8C00, 32):
        e = imagen[o:o + 32]
        if e[:2] != b"\xaa\x50":
            break
        _, tipo, sub, off, tam, nombre, _ = struct.unpack("<2sBBII16sI", e)
        tabla.append({"nombre": nombre.rstrip(b"\0").decode(errors="replace"),
                      "tipo": tipo, "sub": sub, "dir": off, "tam": tam})
    return tabla


def slot_activo(imagen, otadata):
    if not otadata:
        return 0
    seqs = []
    for o in (otadata["dir"], otadata["dir"] + 0x1000):
        s = struct.unpack_from("<I", imagen, o)[0]
        seqs.append(s if s not in (0, 0xFFFFFFFF) else None)
    validas = [s for s in seqs if s is not None]
    return (max(validas) - 1) % 2 if validas else 0


def verificar(ruta=None):
    """Revisa un respaldo y devuelve si hay que borrar otadata para arrancar en app0."""
    ruta = Path(ruta) if ruta else respaldo_mas_reciente()
    titulo("Verificacion de compatibilidad")
    if not ruta or not ruta.exists():
        fallo("No hay respaldo para revisar. Ejecuta primero:  ./x4monitor.py respaldar")
    imagen = ruta.read_bytes()
    if len(imagen) != TAM_FLASH:
        fallo("El respaldo %s no mide 16 MB." % ruta.name)
    tabla = leer_particiones(imagen)
    if not tabla:
        fallo("No encontre una tabla de particiones valida en 0x8000.")
    for p in tabla:
        print("    %-10s tipo=%d sub=%-3d dir=0x%06x tam=0x%06x" % (p["nombre"], p["tipo"], p["sub"], p["dir"], p["tam"]))
    app0 = next((p for p in tabla if p["tipo"] == 0 and p["sub"] == 16), None)
    app1 = next((p for p in tabla if p["tipo"] == 0 and p["sub"] == 17), None)
    otadata = next((p for p in tabla if p["tipo"] == 1 and p["sub"] == 0), None)
    if not app0 or app0["dir"] != DIR_APP0:
        fallo("La particion app0 no esta en 0x10000. Este X4 tiene un esquema distinto: no flashees.")
    if app0["tam"] < FIRMWARE.stat().st_size:
        fallo("El firmware no cabe en app0.")
    ok("app0 en 0x10000 con espacio suficiente")
    if not app1:
        fallo("No hay particion app1 (se usa para guardar la clave Wi-Fi).")
    bloque = app1["dir"] + app1["tam"] - 4096
    datos_bloque = imagen[bloque:bloque + 4096]
    if datos_bloque == b"\xff" * 4096 or datos_bloque[:4] == MAGIA_WIFI:
        ok("Espacio para la clave Wi-Fi libre (0x%06x)" % bloque)
    else:
        fallo("El final de app1 (0x%06x) tiene datos de otro programa: no es seguro continuar." % bloque)
    activo = slot_activo(imagen, otadata)
    if activo == 0:
        ok("El equipo arranca desde app0")
    else:
        aviso("El equipo arranca desde app1. Para arrancar X4 Monitor se borrara 'otadata' "
              "(se recupera al restaurar el respaldo).")
    return activo != 0


def flashear(puerto=None):
    puerto = puerto or detectar_puerto()
    if not FIRMWARE.exists():
        fallo("Falta %s" % FIRMWARE)
    respaldo = respaldo_mas_reciente()
    if not respaldo:
        aviso("No hay respaldo del firmware original.")
        if not preguntar("¿Hacer el respaldo ahora? (muy recomendado)"):
            fallo("Sin respaldo no flasheo. Ejecuta:  ./x4monitor.py respaldar")
        respaldo = respaldar(puerto)
    borrar_otadata = verificar(respaldo)
    titulo("Flasheo de X4 Monitor")
    print("  Se escribira solo la aplicacion en 0x10000 (no se toca el bootloader).")
    print("  Esto reemplaza al firmware lector mientras uses X4 Monitor.")
    print("  Para volver:  ./x4monitor.py restaurar")
    if not preguntar("¿Flashear ahora?"):
        sys.exit(1)
    esptool("write-flash", hex(DIR_APP0), str(FIRMWARE), puerto=puerto)
    if borrar_otadata:
        esptool("erase-region", "0xe000", "0x2000", puerto=puerto)
    ok("Firmware escrito y verificado")


def restaurar(ruta=None, puerto=None):
    puerto = puerto or detectar_puerto()
    ruta = Path(ruta) if ruta else respaldo_mas_reciente()
    titulo("Restaurar firmware original")
    if not ruta or not ruta.exists():
        fallo("No encontre respaldos en %s" % RESPALDOS)
    if ruta.stat().st_size != TAM_FLASH:
        fallo("%s no mide 16 MB: no es un respaldo completo." % ruta.name)
    suma = ruta.with_suffix(".sha256")
    if suma.exists() and suma.read_text().split()[0] != sha256(ruta):
        fallo("El respaldo no coincide con su SHA-256: puede estar danado.")
    print("  Respaldo: %s" % ruta)
    if not preguntar("¿Sobrescribir TODA la memoria del X4 con este respaldo?"):
        sys.exit(1)
    servicio_quitar(silencioso=True)
    esptool("write-flash", "0x0", str(ruta), puerto=puerto)
    ok("Firmware original restaurado. Reinicia el X4 si no arranca solo.")


def esperar_x4(segundos=300):
    fin = time.time() + segundos
    while time.time() < fin:
        try:
            socket.create_connection((HOST, 4040), timeout=3).close()
            return True
        except OSError:
            time.sleep(3)
    return False


def configurar_wifi():
    titulo("Wi-Fi del X4")
    if esperar_x4(15):
        ok("El X4 ya esta en tu red como %s" % HOST)
        return True
    print("""  En la pantalla del X4 aparecen las instrucciones:
    1. Desde tu telefono, conectate a la red  X4-Monitor
    2. Abre  http://192.168.4.1
    3. Elige tu red de 2,4 GHz, escribe la clave y guarda
  (El X4 no funciona con redes de solo 5 GHz. Un repetidor o router
   de doble banda con el mismo nombre sirve.)
  Esperando a que el X4 aparezca en la red (hasta 5 minutos)...""")
    if esperar_x4():
        ok("El X4 se conecto: %s" % HOST)
        return True
    aviso("El X4 no aparecio. Revisa la clave y que la red sea de 2,4 GHz, y ejecuta:  ./x4monitor.py diagnostico")
    return False


def servicio_instalar():
    titulo("Arranque automatico")
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    PLIST.write_text("""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>{etiqueta}</string>
  <key>ProgramArguments</key>
  <array>
    <string>{python}</string>
    <string>-u</string>
    <string>{panel}</string>
    <string>{host}</string>
  </array>
  <key>WorkingDirectory</key><string>{carpeta}</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>10</integer>
  <key>StandardOutPath</key><string>{log}</string>
  <key>StandardErrorPath</key><string>{log}</string>
</dict>
</plist>
""".format(etiqueta=ETIQUETA, python=sys.executable, panel=PANEL, host=HOST,
           carpeta=PANEL.parent, log=LOG))
    dominio = "gui/%d" % os.getuid()
    subprocess.run(["launchctl", "bootout", dominio + "/" + ETIQUETA], capture_output=True)
    r = subprocess.run(["launchctl", "bootstrap", dominio, str(PLIST)], capture_output=True, text=True)
    if r.returncode != 0:
        fallo("launchctl no pudo cargar el servicio: %s" % r.stderr.strip())
    ok("El panel arranca solo al iniciar sesion (registro: %s)" % LOG)


def servicio_quitar(silencioso=False):
    subprocess.run(["launchctl", "bootout", "gui/%d/%s" % (os.getuid(), ETIQUETA)], capture_output=True)
    if PLIST.exists():
        PLIST.unlink()
    if not silencioso:
        ok("Arranque automatico desactivado")


def servicio_estado():
    r = subprocess.run(["launchctl", "print", "gui/%d/%s" % (os.getuid(), ETIQUETA)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        aviso("El servicio no esta instalado (./x4monitor.py servicio instalar)")
        return
    estado = next((l.strip() for l in r.stdout.splitlines() if l.strip().startswith("state")), "")
    ok("Servicio instalado (%s)" % estado)


def clima(ciudad):
    titulo("Clima")
    url = "https://geocoding-api.open-meteo.com/v1/search?count=1&language=es&name=" + urllib.parse.quote(ciudad)
    try:
        r = json.loads(urllib.request.urlopen(url, timeout=10).read())["results"][0]
    except (OSError, KeyError, IndexError, ValueError):
        fallo("No encontre la ciudad '%s'." % ciudad)
    DATOS.mkdir(exist_ok=True)
    cfg = json.loads(CONFIG.read_text()) if CONFIG.exists() else {}
    cfg["clima"] = {"lat": round(r["latitude"], 2), "lon": round(r["longitude"], 2), "nombre": r["name"]}
    CONFIG.write_text(json.dumps(cfg, indent=2, ensure_ascii=False))
    ok("Clima de %s, %s activado (Open-Meteo, sin cuenta)." % (r["name"], r.get("country", "")))
    if PLIST.exists():
        subprocess.run(["launchctl", "kickstart", "-k", "gui/%d/%s" % (os.getuid(), ETIQUETA)])


def diagnostico():
    titulo("Diagnostico")
    puertos = glob.glob("/dev/cu.usbmodem*")
    ok("X4 por USB: %s" % ", ".join(puertos)) if puertos else aviso("X4 no conectado por USB")
    try:
        ip = socket.gethostbyname(HOST)
        socket.create_connection((HOST, 4040), timeout=3).close()
        ok("X4 en la red: %s (%s), puerto 4040 abierto" % (HOST, ip))
    except OSError:
        aviso("No encuentro %s en la red. ¿Esta encendido? Si es la primera vez, configura el Wi-Fi." % HOST)
    servicio_estado()
    r = respaldo_mas_reciente()
    ok("Ultimo respaldo: %s" % r) if r else aviso("No hay respaldos del firmware original")
    if LOG.exists():
        print("\n  Ultimas lineas del registro (%s):" % LOG)
        for linea in LOG.read_text(errors="replace").splitlines()[-8:]:
            print("    " + linea)


def instalar():
    print(__doc__.split("\n")[0])
    if "--solo-panel" in ARGS:
        titulo("Buscando el X4 en tu red")
        if esperar_x4(20):
            ok("X4 encontrado: %s" % HOST)
        else:
            aviso("Aun no encuentro el X4 en la red. El panel lo buscara solo cuando aparezca.")
            aviso("Si macOS pregunta por acceso a la Red local, acepta.")
    else:
        puerto = detectar_puerto()
        ok("X4 detectado en %s" % puerto)
        flashear(puerto)
        configurar_wifi()
    if preguntar("¿Activar el arranque automatico del panel al iniciar sesion?"):
        servicio_instalar()
    titulo("Listo")
    print("""  Ya puedes desconectar el cable. Botones del X4:
    Arriba:   pausar  ·  subir  ·  bajar  ·  (reset del chip)
    Derecha:  pagina siguiente  ·  pagina anterior  ·  actualizar/escanear  ·  cambiar seccion
  Volver al firmware original:  ./x4monitor.py restaurar""")


def main():
    pos = posicionales()
    if not pos or pos[0] in ("-h", "--help", "ayuda"):
        print(__doc__)
        return
    cmd, resto = pos[0], pos[1:]
    if cmd == "instalar":
        instalar()
    elif cmd == "respaldar":
        respaldar()
    elif cmd == "verificar":
        verificar(resto[0] if resto else None)
    elif cmd == "flashear":
        flashear()
    elif cmd == "restaurar":
        restaurar(resto[0] if resto else None)
    elif cmd in ("panel", "demo"):
        args = [sys.executable, str(PANEL), resto[0] if resto else HOST]
        if cmd == "demo":
            args.append("--demo")
        os.execv(sys.executable, args)
    elif cmd == "servicio":
        accion = resto[0] if resto else "estado"
        {"instalar": servicio_instalar, "quitar": servicio_quitar, "estado": servicio_estado}.get(
            accion, lambda: fallo("Usa: servicio instalar|quitar|estado"))()
    elif cmd == "clima":
        if not resto:
            fallo('Usa:  ./x4monitor.py clima "Nombre de tu ciudad"')
        clima(" ".join(resto))
    elif cmd == "diagnostico":
        diagnostico()
    else:
        fallo("Comando desconocido: %s (usa ./x4monitor.py ayuda)" % cmd)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nCancelado.")
