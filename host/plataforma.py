"""Todo lo que depende del sistema operativo, en un solo lugar.

El resto del panel no sabe si corre en macOS, Windows o Linux: solo llama a
estas funciones. Si un dato no existe en un sistema se devuelve None o "" y
la pagina correspondiente lo muestra como "-".
"""
import glob
import os
import platform
import re
import socket
import subprocess
import sys
from pathlib import Path

SISTEMA = {"darwin": "mac", "win32": "windows"}.get(sys.platform, "linux")
ES_MAC, ES_WINDOWS, ES_LINUX = SISTEMA == "mac", SISTEMA == "windows", SISTEMA == "linux"

# En Windows, cada subproceso abriria una ventana de consola si el panel corre sin ella.
_SIN_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0) if ES_WINDOWS else 0


def cmd(*args, timeout=5):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout,
                              errors="replace", creationflags=_SIN_VENTANA).stdout
    except (subprocess.SubprocessError, OSError):
        return ""


def leer(ruta):
    try:
        return Path(ruta).read_text(errors="replace").strip()
    except OSError:
        return ""


# ------------------------------------------------------------------ fuentes
_FUENTES = {
    "mac": {"normal": ["/System/Library/Fonts/SFNS.ttf"],
            "redonda": ["/System/Library/Fonts/SFNSRounded.ttf", "/System/Library/Fonts/SFNS.ttf"],
            "mono": ["/System/Library/Fonts/SFNSMono.ttf", "/System/Library/Fonts/Menlo.ttc"]},
    "windows": {"normal": ["segoeui.ttf", "arial.ttf"],
                "redonda": ["segoeui.ttf", "arial.ttf"],
                "mono": ["consola.ttf", "cour.ttf"]},
    "linux": {"normal": ["DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                         "/usr/share/fonts/dejavu/DejaVuSans.ttf", "LiberationSans-Regular.ttf",
                         "/usr/share/fonts/TTF/DejaVuSans.ttf"],
              "redonda": ["DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                          "/usr/share/fonts/dejavu/DejaVuSans.ttf", "/usr/share/fonts/TTF/DejaVuSans.ttf"],
              "mono": ["DejaVuSansMono.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
                       "/usr/share/fonts/dejavu/DejaVuSansMono.ttf", "LiberationMono-Regular.ttf",
                       "/usr/share/fonts/TTF/DejaVuSansMono.ttf"]},
}


def fuente(estilo, tam):
    """Fuente del sistema para Pillow; si no hay ninguna, la incluida en Pillow."""
    from PIL import ImageFont
    for candidata in _FUENTES[SISTEMA][estilo]:
        try:
            return ImageFont.truetype(candidata, tam)
        except OSError:
            pass
    return ImageFont.load_default(tam)


# ------------------------------------------------------------------ equipo
def info_equipo():
    """(modelo, procesador, sistema operativo con version)."""
    if ES_MAC:
        return (cmd("sysctl", "-n", "hw.model").strip(),
                cmd("sysctl", "-n", "machdep.cpu.brand_string").strip(),
                "macOS " + platform.mac_ver()[0])
    if ES_WINDOWS:
        modelo = procesador = ""
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\BIOS") as k:
                modelo = winreg.QueryValueEx(k, "SystemProductName")[0]
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
                procesador = winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
        except OSError:
            procesador = platform.processor()
        build = int((platform.version().split(".") + ["0", "0", "0"])[2] or 0)
        version = "11" if platform.release() == "10" and build >= 22000 else platform.release()
        return modelo, procesador, "Windows %s" % version
    modelo = leer("/sys/devices/virtual/dmi/id/product_name") or leer("/proc/device-tree/model").strip("\x00")
    m = re.search(r"model name\s*:\s*(.+)", leer("/proc/cpuinfo"))
    procesador = m.group(1).strip() if m else platform.machine()
    try:
        so = platform.freedesktop_os_release().get("PRETTY_NAME", "Linux")
    except (OSError, AttributeError):
        so = "Linux " + platform.release()
    return modelo, procesador, so


def limite_termico():
    """% de velocidad permitido a la CPU por temperatura (solo macOS lo informa)."""
    if ES_MAC:
        m = re.search(r"CPU_Speed_Limit\s*=\s*(\d+)", cmd("pmset", "-g", "therm"))
        return int(m.group(1)) if m else 100  # sin limite activo
    return None


def volumen_visible(particion):
    p, punto = particion, particion.mountpoint
    if ES_MAC:
        return punto == "/" or punto.startswith("/Volumes/")
    if ES_WINDOWS:
        return "cdrom" not in p.opts and bool(p.fstype)
    if p.fstype in ("squashfs", "tmpfs", "devtmpfs", "overlay", "vfat") and punto != "/":
        return False
    return punto in ("/", "/home") or punto.startswith(("/media/", "/mnt/", "/run/media/"))


def nombre_volumen(punto):
    if ES_MAC:
        return "Macintosh HD" if punto == "/" else punto.replace("/Volumes/", "")
    if ES_WINDOWS:
        return punto.rstrip("\\")
    return "Sistema" if punto == "/" else os.path.basename(punto.rstrip("/")) or punto


# ------------------------------------------------------------------ red
def ping(host, espera=1):
    """Latencia en ms o None."""
    if ES_WINDOWS:
        args = ("ping", "-n", "1", "-w", str(espera * 1000), host)
    elif ES_MAC:
        args = ("ping", "-c", "1", "-t", str(espera), host)
    else:
        args = ("ping", "-c", "1", "-W", str(espera), host)
    salida = cmd(*args, timeout=espera + 2)
    # "time=12.3 ms" (mac/linux), "tiempo=12ms" o "time<1ms" (windows, en cualquier idioma)
    m = re.search(r"[=<]\s*([\d.,]+)\s*ms", salida)
    if not m or (ES_WINDOWS and "TTL=" not in salida.upper()):
        return None
    return float(m.group(1).replace(",", "."))


def tabla_arp():
    """{ip: mac} con lo que el sistema vio en la red local."""
    tabla = {}
    if ES_LINUX and os.path.exists("/proc/net/arp"):
        for linea in leer("/proc/net/arp").splitlines()[1:]:
            col = linea.split()
            if len(col) >= 4 and col[2] != "0x0":
                tabla[col[0]] = col[3]
    else:
        texto = cmd("arp", "-a") if ES_WINDOWS else cmd("arp", "-an")
        for ip, mac in re.findall(r"(\d+\.\d+\.\d+\.\d+)\)?\s+(?:at\s+)?([0-9a-fA-F]{1,2}(?:[:-][0-9a-fA-F]{1,2}){5})", texto):
            tabla[ip] = mac
    salida = {}
    for ip, mac in tabla.items():
        mac = ":".join(x.zfill(2) for x in re.split("[:-]", mac.lower()))
        if mac not in ("ff:ff:ff:ff:ff:ff", "00:00:00:00:00:00") and not mac.startswith("01:00:5e"):
            salida[ip] = mac
    return salida


def _ip_local():
    """IP con la que el equipo sale a la red (no envia nada)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return ""


def _router():
    if ES_MAC:
        m = re.search(r"gateway: (\S+)", cmd("route", "-n", "get", "default"))
        return m.group(1) if m else ""
    if ES_WINDOWS:
        m = re.search(r"^\s*0\.0\.0\.0\s+0\.0\.0\.0\s+(\d+\.\d+\.\d+\.\d+)", cmd("route", "print", "-4"), re.M)
        return m.group(1) if m else ""
    for linea in leer("/proc/net/route").splitlines()[1:]:
        col = linea.split()
        if len(col) > 2 and col[1] == "00000000":
            return socket.inet_ntoa(bytes.fromhex(col[2])[::-1])
    m = re.search(r"default via (\S+)", cmd("ip", "route", "show", "default"))
    return m.group(1) if m else ""


def _dns():
    if ES_MAC:
        lista = re.findall(r"nameserver\[\d+\] : (\S+)", cmd("scutil", "--dns"))
    elif ES_WINDOWS:
        lista = cmd("powershell", "-NoProfile", "-Command",
                    "(Get-DnsClientServerAddress -AddressFamily IPv4).ServerAddresses",
                    timeout=10).split()
    else:
        lista = re.findall(r"^nameserver\s+(\S+)", leer("/etc/resolv.conf"), re.M)
        if lista == ["127.0.0.53"]:  # systemd-resolved: preguntar los reales
            lista = re.findall(r"(\d+\.\d+\.\d+\.\d+)", cmd("resolvectl", "dns")) or lista
    vistos = []
    for d in lista:
        if re.fullmatch(r"\d+\.\d+\.\d+\.\d+", d) and d not in vistos:
            vistos.append(d)
    return vistos[:3]


def conexion():
    import psutil
    ip = _ip_local()
    iface, mascara = "", ""
    for nombre, direcciones in psutil.net_if_addrs().items():
        for a in direcciones:
            if a.family == socket.AF_INET and a.address == ip:
                iface, mascara = nombre, a.netmask or ""
    return {"iface": iface, "ip": ip, "mascara": mascara, "router": _router(), "dns": _dns()}


def _pct_a_dbm(pct):
    return int(pct / 2 - 100)


def wifi(iface=""):
    """Datos del Wi-Fi: modo, canal, seguridad, tasa, senal y ruido en dBm."""
    vacio = {"modo": "", "canal": "", "seguridad": "", "tasa": "", "senal": None, "ruido": None}
    if ES_MAC:
        t = cmd("system_profiler", "SPAirPortDataType", timeout=20).split("Other Local Wi-Fi Networks")[0]

        def campo(nombre):
            m = re.search(nombre + r": (.+)", t)
            return m.group(1).strip() if m else ""
        senal = re.search(r"Signal / Noise: (-?\d+) dBm / (-?\d+) dBm", t)
        return {"modo": campo("PHY Mode"), "canal": campo("Channel"),
                "seguridad": campo("Security"), "tasa": campo("Transmit Rate"),
                "senal": int(senal.group(1)) if senal else None,
                "ruido": int(senal.group(2)) if senal else None}
    if ES_WINDOWS:
        t = cmd("netsh", "wlan", "show", "interfaces")

        def campo(*nombres):
            for n in nombres:
                m = re.search(r"^\s*%s\s*:\s*(.+)$" % n, t, re.M | re.I)
                if m:
                    return m.group(1).strip()
            return ""
        senal = re.search(r"(\d+)\s*%", campo("Signal", "Se.al"))
        tasa = campo("Transmit rate \\(Mbps\\)", "Velocidad de transmisi.n \\(Mbps\\)")
        return dict(vacio, modo=campo("Radio type", "Tipo de radio"), canal=campo("Channel", "Canal"),
                    seguridad=campo("Authentication", "Autenticaci.n"),
                    tasa=(tasa + " Mbps") if tasa else "",
                    senal=_pct_a_dbm(int(senal.group(1))) if senal else None)
    # Linux: iw da dBm reales; nmcli completa canal y seguridad
    datos = dict(vacio)
    if iface:
        t = cmd("iw", "dev", iface, "link")
        m = re.search(r"signal:\s*(-?\d+)", t)
        datos["senal"] = int(m.group(1)) if m else None
        m = re.search(r"tx bitrate:\s*([\d.]+ \S+)", t)
        datos["tasa"] = m.group(1) if m else ""
    for linea in cmd("nmcli", "-t", "-f", "ACTIVE,CHAN,RATE,SIGNAL,SECURITY", "dev", "wifi").splitlines():
        col = linea.split(":")
        if len(col) >= 5 and col[0] in ("yes", "sí", "si"):
            datos["canal"] = col[1]
            datos["tasa"] = datos["tasa"] or col[2]
            datos["seguridad"] = col[4]
            if datos["senal"] is None and col[3].isdigit():
                datos["senal"] = _pct_a_dbm(int(col[3]))
    return datos


# ------------------------------------------------------------------ puerto USB del X4
def es_puerto_serie(destino):
    return destino.startswith("/dev/") or bool(re.fullmatch(r"COM\d+", destino, re.I))


def puertos_x4():
    """Puertos serie que parecen un ESP32-C3 (USB-Serial/JTAG de Espressif)."""
    try:
        from serial.tools import list_ports
        encontrados = [p.device for p in list_ports.comports() if p.vid == 0x303A]
        if encontrados:
            return sorted(encontrados)
    except ImportError:
        pass
    if ES_MAC:
        return sorted(glob.glob("/dev/cu.usbmodem*"))
    if ES_LINUX:
        return sorted(glob.glob("/dev/ttyACM*"))
    return []


EJEMPLO_PUERTO = {"mac": "/dev/cu.usbmodem101", "windows": "COM3", "linux": "/dev/ttyACM0"}[SISTEMA]
