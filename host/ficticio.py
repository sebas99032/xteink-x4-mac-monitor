"""Datos inventados para capturas publicas (README, GitHub).

No sale nada del equipo real: nombres, IPs (rangos de documentacion), MACs,
procesos y clima son ficticios.
"""
import math
import random
import time
from types import SimpleNamespace as N

random.seed(4)
GB = 1024 ** 3


def onda(n, base, amp, ruido, periodo=17, minimo=0, maximo=100):
    return [max(minimo, min(maximo, base + amp * math.sin(i / periodo * 6.28)
                            + random.uniform(-ruido, ruido))) for i in range(n)]


def estado():
    cpu_hist = onda(60, 28, 14, 9)
    ram_hist = onda(60, 61, 3, 1.5, periodo=40)
    procesos = [("Safari", 18.2, 1.9 * GB), ("Xcode", 12.7, 3.1 * GB),
                ("WindowServer", 6.4, 0.6 * GB), ("Spotify", 3.1, 0.4 * GB),
                ("Terminal", 2.2, 0.2 * GB), ("Finder", 1.0, 0.3 * GB),
                ("mds_stores", 0.8, 0.1 * GB), ("Mail", 0.5, 0.5 * GB),
                ("Notes", 0.3, 0.2 * GB), ("python3", 0.3, 0.1 * GB)]
    mac = {
        "cpu": cpu_hist[-1], "nucleos": [41, 37, 30, 26, 18, 14, 9, 6],
        "carga": (2.41, 2.18, 1.96), "cpu_hist": cpu_hist,
        "ram": N(percent=ram_hist[-1], total=16 * GB, available=6.1 * GB,
                 active=7.2 * GB, inactive=4.8 * GB, wired=2.1 * GB),
        "ram_hist": ram_hist,
        "swap": N(used=0.4 * GB, total=2 * GB, percent=20),
        "volumenes": [("/", N(free=212 * GB, total=494 * GB, percent=57)),
                      ("/Volumes/Respaldo", N(free=640 * GB, total=1000 * GB, percent=36))],
        "lectura": 3.2 * 1024 ** 2, "escritura": 845 * 1024,
        "bateria": N(percent=78, power_plugged=False, secsleft=5 * 3600 + 40 * 60),
        "limite_cpu": 100, "arranque": time.time() - 3 * 86400 - 5 * 3600,
        "usuarios": 1, "nprocs": 412,
        "top_cpu": procesos, "top_ram": sorted(procesos, key=lambda p: -p[2]),
        "modelo": "Mac14,2", "chip": "Apple M2", "so": "macOS 15.2",
    }
    nombres = [("router", "a4:91:b1:0c:22:01", [53, 80, 443]),
               ("macbook-air", "3c:22:fb:10:aa:02", [22, 445]),
               ("homeassistant", "dc:a6:32:5e:11:03", [22, 8123]),
               ("nas", "00:11:32:aa:bb:04", [22, 139, 445, 5000]),
               ("impresora", "30:05:5c:77:12:05", [80, 631]),
               ("", "7a:1e:44:09:3c:06", []),
               ("plex-server", "b8:27:eb:44:55:07", [22, 32400]),
               ("iphone", "6e:aa:10:31:9d:08", [62078]),
               ("tv-sala", "f4:7b:09:2a:61:09", []),
               ("", "ce:09:72:13:aa:0a", [])]
    dispositivos = {}
    for i, (nombre, mac_dir, puertos) in enumerate(nombres):
        ip = "192.168.1.%d" % ([1, 10, 20, 21, 30, 41, 50, 62, 70, 88][i])
        dispositivos[ip] = {"mac": mac_dir, "nombre": nombre,
                            "lat": round(random.uniform(1.5, 40), 1),
                            "nuevo": i == 9, "aleatoria": int(mac_dir[:2], 16) & 2,
                            "puertos": puertos}
    bajada = [abs(v) for v in onda(60, 900e3, 700e3, 300e3, periodo=9, minimo=0, maximo=5e6)]
    subida = [abs(v) for v in onda(60, 120e3, 80e3, 40e3, periodo=11, minimo=0, maximo=5e6)]
    red = {
        "conexion": {"iface": "en0", "ip": "192.168.1.10", "mascara": "255.255.255.0",
                     "router": "192.168.1.1", "dns": ["1.1.1.1", "8.8.8.8"]},
        "wifi": {"modo": "802.11ax", "canal": "36 (5GHz, 80MHz)",
                 "seguridad": "WPA3 Personal", "tasa": "864", "senal": -54, "ruido": -92},
        "ip_publica": "203.0.113.42",
        "lat": {"router": onda(60, 4, 1.5, 1, minimo=1),
                "1.1.1.1": onda(60, 18, 4, 3, minimo=5),
                "8.8.8.8": onda(60, 24, 5, 4, minimo=5)[:57] + [None] + onda(2, 26, 2, 2)},
        "bajada": bajada[-1], "subida": subida[-1],
        "bajada_hist": bajada, "subida_hist": subida,
        "total_rx": 18.4 * GB, "total_tx": 2.7 * GB, "conexiones": 143,
        "dispositivos": dispositivos, "ultimo_escaneo": time.time() - 140,
        "escaneando": False, "conocidos": 14,
    }
    dias = [time.strftime("%Y-%m-%d", time.localtime(time.time() + d * 86400)) for d in range(4)]
    clima = N(config={"nombre": "Ciudad de ejemplo"}, datos={
        "current": {"temperature_2m": 24, "apparent_temperature": 26,
                    "relative_humidity_2m": 68, "weather_code": 2, "wind_speed_10m": 12},
        "daily": {"time": dias, "sunrise": [d + "T05:58" for d in dias],
                  "sunset": [d + "T17:41" for d in dias],
                  "temperature_2m_max": [29, 30, 27, 28], "temperature_2m_min": [21, 22, 20, 21],
                  "weather_code": [2, 61, 3, 0]},
        "hourly": {"temperature_2m": onda(48, 25, 4, 0.4, periodo=24, minimo=-50),
                   "precipitation_probability": [int(abs(v)) for v in onda(48, 25, 25, 5, periodo=12)]},
    })
    return {"mac": mac, "red": red, "clima": clima, "scroll": 0}
