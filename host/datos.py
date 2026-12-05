"""Recolectores de datos para el panel del X4 (Mac, red local e internet)."""
import json
import platform
import re
import socket
import subprocess
import threading
import time
import urllib.request
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import psutil

HIST = 60
CARPETA = Path.home() / ".x4monitor"   # datos del usuario, fuera del repo
ESTADO_RED = CARPETA / "dispositivos.json"
PUERTOS = {22: "ssh", 53: "dns", 80: "http", 139: "smb", 443: "https",
           445: "smb", 548: "afp", 631: "ipp", 1883: "mqtt", 3000: "web",
           5000: "web", 8080: "web", 8123: "hass", 8443: "https",
           9000: "web", 32400: "plex", 62078: "iphone"}


def cmd(*args, timeout=5):
    try:
        return subprocess.run(args, capture_output=True, text=True,
                              timeout=timeout).stdout
    except (subprocess.SubprocessError, OSError):
        return ""


def ping(host, espera=1):
    """Devuelve la latencia en ms o None."""
    m = re.search(r"time=([\d.]+)", cmd("ping", "-c", "1", "-t", str(espera),
                                        host, timeout=espera + 1))
    return float(m.group(1)) if m else None


# ----------------------------------------------------------------- Mac
class Mac:
    def __init__(self):
        self.cpu_hist = deque(maxlen=HIST)
        self.ram_hist = deque(maxlen=HIST)
        self.io = psutil.disk_io_counters()
        self.t = time.time()
        psutil.cpu_percent(percpu=True)
        self._procs()
        self.modelo = cmd("sysctl", "-n", "hw.model").strip()
        self.chip = cmd("sysctl", "-n", "machdep.cpu.brand_string").strip()
        self.macos = platform.mac_ver()[0]

    def _procs(self):
        lista = []
        for p in psutil.process_iter(["name", "memory_info"]):
            try:
                lista.append((p.info["name"] or "?", p.cpu_percent(),
                              p.info["memory_info"].rss if p.info["memory_info"] else 0))
            except psutil.Error:
                pass
        return lista

    def leer(self):
        nucleos = psutil.cpu_percent(percpu=True)
        cpu = sum(nucleos) / len(nucleos)
        ram = psutil.virtual_memory()
        self.cpu_hist.append(cpu)
        self.ram_hist.append(ram.percent)
        io, t = psutil.disk_io_counters(), time.time()
        dt = max(t - self.t, 0.1)
        lectura = (io.read_bytes - self.io.read_bytes) / dt
        escritura = (io.write_bytes - self.io.write_bytes) / dt
        self.io, self.t = io, t
        procs = self._procs()
        volumenes = []
        for part in psutil.disk_partitions():
            if part.mountpoint == "/" or part.mountpoint.startswith("/Volumes/"):
                try:
                    volumenes.append((part.mountpoint, psutil.disk_usage(part.mountpoint)))
                except OSError:
                    pass
        termico = cmd("pmset", "-g", "therm")
        limite = re.search(r"CPU_Speed_Limit\s*=\s*(\d+)", termico)
        return {
            "cpu": cpu, "nucleos": nucleos, "carga": psutil.getloadavg(),
            "cpu_hist": self.cpu_hist, "ram": ram, "ram_hist": self.ram_hist,
            "swap": psutil.swap_memory(), "volumenes": volumenes,
            "lectura": lectura, "escritura": escritura,
            "bateria": psutil.sensors_battery(),
            "limite_cpu": int(limite.group(1)) if limite else 100,
            "arranque": psutil.boot_time(), "usuarios": len(psutil.users()),
            "nprocs": len(procs),
            "top_cpu": sorted(procs, key=lambda x: x[1], reverse=True)[:12],
            "top_ram": sorted(procs, key=lambda x: x[2], reverse=True)[:12],
            "modelo": self.modelo, "chip": self.chip, "macos": self.macos,
        }


# ----------------------------------------------------------------- Red
class Red:
    """Mide en hilos propios para no frenar el dibujo."""

    def __init__(self):
        self.lock = threading.Lock()
        self.lat = {n: deque(maxlen=HIST) for n in ("router", "1.1.1.1", "8.8.8.8")}
        self.bajada = deque(maxlen=HIST)
        self.subida = deque(maxlen=HIST)
        self.contadores = psutil.net_io_counters()
        self.t = time.time()
        self.conexion = {}
        self.wifi = {}
        self.ip_publica = "..."
        self.dispositivos = {}
        self.ultimo_escaneo = 0
        self.escaneando = False
        try:
            self.conocidos = json.loads(ESTADO_RED.read_text())
        except (OSError, ValueError):
            self.conocidos = {}
        self._pedido_escaneo = threading.Event()
        for f in (self._bucle_latencia, self._bucle_lento, self._bucle_escaneo):
            threading.Thread(target=f, daemon=True).start()

    # --- conexión
    def _leer_conexion(self):
        ruta = cmd("route", "-n", "get", "default")
        gw = re.search(r"gateway: (\S+)", ruta)
        iface = re.search(r"interface: (\S+)", ruta)
        iface = iface.group(1) if iface else "en0"
        ip = cmd("ipconfig", "getifaddr", iface).strip()
        mascara = cmd("ipconfig", "getoption", iface, "subnet_mask").strip()
        dns = sorted(set(re.findall(r"nameserver\[\d+\] : (\S+)", cmd("scutil", "--dns"))))
        return {"iface": iface, "ip": ip, "mascara": mascara,
                "router": gw.group(1) if gw else "", "dns": dns[:3]}

    def _leer_wifi(self):
        t = cmd("system_profiler", "SPAirPortDataType", timeout=20)
        t = t.split("Other Local Wi-Fi Networks")[0]
        def campo(nombre):
            m = re.search(nombre + r": (.+)", t)
            return m.group(1).strip() if m else ""
        senal = re.search(r"Signal / Noise: (-?\d+) dBm / (-?\d+) dBm", t)
        return {"modo": campo("PHY Mode"), "canal": campo("Channel"),
                "seguridad": campo("Security"), "tasa": campo("Transmit Rate"),
                "senal": int(senal.group(1)) if senal else None,
                "ruido": int(senal.group(2)) if senal else None}

    def _bucle_lento(self):
        while True:
            c = self._leer_conexion()
            w = self._leer_wifi()
            try:
                ip = urllib.request.urlopen("https://api.ipify.org", timeout=5).read().decode()
            except OSError:
                ip = "sin internet"
            with self.lock:
                self.conexion, self.wifi, self.ip_publica = c, w, ip
            time.sleep(60)

    def _bucle_latencia(self):
        while True:
            router = self.conexion.get("router")
            for nombre in self.lat:
                destino = router if nombre == "router" else nombre
                valor = ping(destino) if destino else None
                with self.lock:
                    self.lat[nombre].append(valor)
            time.sleep(4)

    # --- escaneo de la red local
    def escanear_ya(self):
        self._pedido_escaneo.set()

    def _bucle_escaneo(self):
        time.sleep(3)
        while True:
            self._escanear()
            self._pedido_escaneo.wait(300)
            self._pedido_escaneo.clear()

    def _escanear(self):
        c = self.conexion or self._leer_conexion()
        if not c.get("ip"):
            return
        self.escaneando = True
        base = ".".join(c["ip"].split(".")[:3])  # se asume una red /24
        ips = ["%s.%d" % (base, i) for i in range(1, 255)]
        with ThreadPoolExecutor(64) as ex:
            lat = dict(zip(ips, ex.map(ping, ips)))
        tabla = {}
        for ip, mac in re.findall(r"\((\d+\.\d+\.\d+\.\d+)\) at ([0-9a-f:]+)", cmd("arp", "-an")):
            if ip.startswith(base + ".") and mac != "ff:ff:ff:ff:ff:ff" and not ip.endswith((".0", ".255")):
                tabla[ip] = ":".join(x.zfill(2) for x in mac.split(":"))
        vivos = {ip for ip, v in lat.items() if v is not None} | set(tabla)
        vivos.add(c["ip"])

        def nombre(ip):
            try:
                return socket.gethostbyaddr(ip)[0].split(".")[0]
            except OSError:
                return ""

        def puertos(ip):
            abiertos = []
            for puerto in PUERTOS:
                with socket.socket() as s:
                    s.settimeout(0.3)
                    if s.connect_ex((ip, puerto)) == 0:
                        abiertos.append(puerto)
            return abiertos

        lista = sorted(vivos, key=lambda x: int(x.split(".")[-1]))
        with ThreadPoolExecutor(32) as ex:
            nombres = dict(zip(lista, ex.map(nombre, lista)))
            abiertos = dict(zip(lista, ex.map(puertos, lista)))
        ahora = time.time()
        nuevos = {}
        for ip in lista:
            mac = tabla.get(ip, "")
            clave = mac or ip
            primera = self.conocidos.get(clave, {}).get("primera", ahora)
            nombre_ip = nombres[ip] or self.conocidos.get(clave, {}).get("nombre", "")
            if ip == c["ip"]:
                nombre_ip = socket.gethostname().split(".")[0]
            if ip == c.get("router"):
                nombre_ip = nombre_ip or "router"
            self.conocidos[clave] = {"primera": primera, "nombre": nombre_ip,
                                     "ultima": ahora, "ip": ip}
            aleatoria = bool(mac) and int(mac.split(":")[0], 16) & 2
            nuevos[ip] = {"mac": mac, "nombre": nombre_ip, "lat": lat.get(ip),
                          "nuevo": ahora - primera < 3600, "aleatoria": aleatoria,
                          "puertos": abiertos[ip]}
        try:
            CARPETA.mkdir(exist_ok=True)
            ESTADO_RED.write_text(json.dumps(self.conocidos, indent=1))
        except OSError:
            pass
        with self.lock:
            self.dispositivos = nuevos
            self.ultimo_escaneo = ahora
        self.escaneando = False

    def leer(self):
        n, t = psutil.net_io_counters(), time.time()
        dt = max(t - self.t, 0.1)
        bajada = (n.bytes_recv - self.contadores.bytes_recv) / dt
        subida = (n.bytes_sent - self.contadores.bytes_sent) / dt
        self.contadores, self.t = n, t
        self.bajada.append(bajada)
        self.subida.append(subida)
        try:
            conexiones = len(psutil.net_connections("inet"))
        except psutil.Error:
            conexiones = None
        with self.lock:
            return {
                "conexion": dict(self.conexion), "wifi": dict(self.wifi),
                "ip_publica": self.ip_publica,
                "lat": {k: list(v) for k, v in self.lat.items()},
                "bajada": bajada, "subida": subida,
                "bajada_hist": list(self.bajada), "subida_hist": list(self.subida),
                "total_rx": n.bytes_recv, "total_tx": n.bytes_sent,
                "conexiones": conexiones,
                "dispositivos": dict(self.dispositivos),
                "ultimo_escaneo": self.ultimo_escaneo,
                "escaneando": self.escaneando,
                "conocidos": len(self.conocidos),
            }


# ----------------------------------------------------------------- Clima
class Clima:
    """Open-Meteo, sin clave. Solo se activa si config.json trae lat/lon."""

    def __init__(self, config):
        self.config = config.get("clima")
        self.datos = None
        if self.config:
            threading.Thread(target=self._bucle, daemon=True).start()

    def _bucle(self):
        url = ("https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s"
               "&current=temperature_2m,relative_humidity_2m,apparent_temperature,"
               "weather_code,wind_speed_10m&hourly=temperature_2m,precipitation_probability"
               "&daily=temperature_2m_max,temperature_2m_min,weather_code,sunrise,sunset"
               "&timezone=auto&forecast_days=4" % (self.config["lat"], self.config["lon"]))
        while True:
            try:
                self.datos = json.loads(urllib.request.urlopen(url, timeout=10).read())
            except (OSError, ValueError):
                pass
            time.sleep(900)
