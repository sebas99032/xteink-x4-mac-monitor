# X4 Mac Monitor

Convierte el lector de tinta electrónica **Xteink X4** en un panel inalámbrico de monitoreo para tu Mac: recursos del sistema, red local, dispositivos conectados, latencia de internet, reloj y clima. Se maneja con los botones del propio X4.

![Todas las páginas](docs/capturas/galeria.png)

> Cada imagen es el cuadro exacto que recibe la pantalla del X4 (800×480, 1 bit), generado con **datos ficticios** (`tools/capturas.py`). Hay una versión por página en [`docs/capturas/`](docs/capturas/).

---

## Contenido

- [Qué muestra](#qué-muestra)
- [Requisitos](#requisitos)
- [Instalación rápida](#instalación-rápida)
- [Botones](#botones)
- [Comandos](#comandos)
- [Permisos de macOS](#permisos-de-macos)
- [Privacidad](#privacidad)
- [Seguridad del flasheo y cómo volver atrás](#seguridad-del-flasheo-y-cómo-volver-atrás)
- [Solución de problemas](#solución-de-problemas)
- [Cómo funciona](#cómo-funciona)
- [Compilar el firmware](#compilar-el-firmware-opcional)
- [Créditos y licencia](#créditos-y-licencia)

---

## Qué muestra

| Sección | Página | Contenido |
|---|---|---|
| **MAC** | Resumen | CPU, RAM, disco y batería en anillos + gráfica de actividad |
| | CPU | Historial, uso por núcleo, carga 1/5/15 min, límite térmico |
| | Memoria | RAM activa / inactiva / fija, swap, historial |
| | Almacenamiento | Volúmenes conectados, lectura y escritura por segundo |
| | Energía y equipo | Batería, tiempo restante, modelo, chip, macOS, tiempo encendido |
| | Procesos | Los que más CPU y más memoria usan (desplazable) |
| **RED** | Conexión | IP, router, DNS, señal Wi-Fi, IP pública, estado de internet |
| | Latencia | Router, Cloudflare y Google: ping, promedio, máximo y pérdida |
| | Tráfico | Bajada y subida en vivo, totales, conexiones abiertas |
| | Dispositivos | Todos los equipos de tu red local: nombre, MAC, ping, nuevos ⭐ |
| | Servicios | Puertos abiertos por equipo (ssh, web, smb, Plex, Home Assistant…) |
| **EXTRAS** | Reloj | Hora grande, fecha, semana, calendario del mes |
| | Clima | Actual, próximos días y próximas 24 h (opcional) |

## Requisitos

- **Xteink X4** (ESP32-C3, flash de 16 MB). El instalador verifica que sea compatible antes de tocar nada.
- **Mac con macOS** (probado en un MacBook Air M2 con macOS 26).
- **Python 3.9 o superior** (`python3 --version`). Si no lo tienes: `xcode-select --install`.
- **Cable USB-C de datos** (solo para la instalación; uno de solo carga no sirve).
- **Wi-Fi de 2,4 GHz.** El ESP32-C3 no usa 5 GHz. Un router o repetidor de doble banda con el mismo nombre funciona aunque tu Mac esté en 5 GHz.

No hace falta PlatformIO ni compilar nada: el firmware viene listo en `firmware/x4-monitor.bin`.

## Instalación rápida

### 1. El X4, desde el navegador

Abre el instalador web en **Chrome o Edge**, conecta el X4 por USB-C y sigue los pasos:

**→ `https://sebas99032.github.io/xteink-x4-mac-monitor/`**

| Paso | Qué hace | ¿Escribe en el X4? |
|---|---|---|
| Conexión | Identifica el chip (debe ser ESP32-C3) y la memoria | No |
| Respaldo | Descarga una copia completa (16 MB) del firmware actual | No |
| Verificación | Revisa la tabla de particiones y el espacio | No |
| Instalación | Escribe X4 Monitor solo en la partición de la aplicación | Sí |
| Wi-Fi | Envía tu red y clave al X4 por el cable | Sí |

No se instala nada en el computador para esta parte. Usa [Web Serial](https://developer.mozilla.org/docs/Web/API/Web_Serial_API) y [esptool-js](https://github.com/espressif/esptool-js) de Espressif. La clave del Wi-Fi viaja solo por el cable hasta el X4.

### 2. El panel, en el Mac

El último paso del instalador web te da este comando para la Terminal:

```bash
git clone https://github.com/sebas99032/xteink-x4-mac-monitor.git ~/xteink-x4-mac-monitor \
  && ~/xteink-x4-mac-monitor/instalar.sh --solo-panel
```

Prepara su propio entorno de Python, instala las dependencias y deja el panel arrancando solo al iniciar sesión. Después puedes desconectar el cable: todo funciona por Wi-Fi.

### Alternativa: todo desde la Terminal

Sin navegador, `./instalar.sh` (sin opciones) hace los cinco pasos por USB con `esptool` y luego instala el panel. Para el Wi-Fi te pide conectarte desde el teléfono a la red **`X4-Monitor`** y abrir **`http://192.168.4.1`**.

### Publicar el instalador web (para quien mantiene el repo)

En GitHub: **Settings → Pages → Deploy from a branch → `main` / `(root)`**. La página queda en `https://<usuario>.github.io/<repo>/` y descarga el firmware de `firmware/x4-monitor.bin` del mismo repo. El comando del Mac se arma solo con la URL del repo. Para probar en local: `python3 -m http.server` en la raíz y abre `http://localhost:8000/web/` (Web Serial funciona en `localhost`).

## Botones

Los íconos de los bordes de la pantalla quedan justo al lado de cada botón físico.

```
            ⏸          ▲          ▼          ⏻
   ┌──────[POWER]────[ARRIBA]──[ABAJO]────[reset]──┐
   │                                               [»]  DERECHA    página siguiente
   │                                               [«]  IZQUIERDA  página anterior
   │              pantalla 800 × 480               [↻]  OK         actualizar / escanear red
   │                                               [≡]  ATRÁS      cambiar de sección
   └───────────────────────────────────────────────┘
```

| Botón | Acción |
|---|---|
| **POWER** | Pausar / reanudar las actualizaciones |
| **ARRIBA / ABAJO** | Desplazar listas (procesos, dispositivos, servicios) |
| **DERECHA / IZQUIERDA** | Página siguiente / anterior dentro de la sección |
| **OK** | Actualizar ahora. En *Dispositivos* y *Servicios*: escanear la red |
| **ATRÁS** | Siguiente sección (MAC → RED → EXTRAS) |
| **ATRÁS al encender (2 s)** | Olvidar el Wi-Fi y volver a la configuración |
| **reset** | Es el reinicio del chip: reinicia el X4 |

## Comandos

Desde la carpeta del proyecto (usa el Python del entorno: `.venv/bin/python x4monitor.py ...`, o `./x4monitor.py` si activas `.venv`):

| Comando | Qué hace |
|---|---|
| `./instalar.sh` | Instalación guiada completa |
| `x4monitor.py respaldar` | Respaldo completo del firmware actual |
| `x4monitor.py verificar [archivo]` | Revisa compatibilidad del X4 a partir de un respaldo |
| `x4monitor.py flashear` | Escribe X4 Monitor (exige respaldo antes) |
| `x4monitor.py restaurar [archivo]` | Vuelve al firmware original |
| `x4monitor.py panel [destino]` | Panel en la terminal. Destino: `x4monitor.local`, una IP o `/dev/cu.usbmodem…` (cable) |
| `x4monitor.py demo` | Recorre todas las páginas y muestra la guía de botones |
| `x4monitor.py servicio instalar\|quitar\|estado` | Arranque automático al iniciar sesión |
| `x4monitor.py clima "Ciudad"` | Activa la página de clima |
| `x4monitor.py diagnostico` | Revisa cable, Wi-Fi, servicio y muestra el registro |

Opciones: `--puerto /dev/cu.usbmodemXXX` para elegir el puerto, `--si` para aceptar todo sin preguntar.

## Permisos de macOS

| Permiso | ¿Se necesita? | Para qué |
|---|---|---|
| **Red local** (*Ajustes → Privacidad y seguridad → Red local*) | **Sí** | Encontrar el X4 y escanear la red. macOS pide permiso la primera vez para la Terminal (o la app desde la que ejecutas el instalador). Si lo niegas, el panel no encuentra `x4monitor.local`. |
| Administrador / `sudo` | No | Todo corre con tu usuario. |
| Grabación de pantalla | No | No se captura la pantalla del Mac. |
| Acceso al disco | No | Solo se escribe en la carpeta del proyecto, `~/.x4monitor/` y `~/Library/LaunchAgents/`. |
| Firewall | No | El Mac se conecta al X4, no al revés. |

Archivos que crea en tu Mac:

- `~/.x4monitor/respaldos/` — respaldos del firmware original (**no los borres ni los compartas**).
- `~/.x4monitor/config.json` — ajustes (clima).
- `~/.x4monitor/dispositivos.json` — equipos vistos en tu red (para marcar los nuevos).
- `~/Library/LaunchAgents/com.x4monitor.panel.plist` — arranque automático.
- `~/Library/Logs/x4monitor.log` — registro del panel.

## Privacidad

- Todo se calcula en tu Mac y viaja solo por tu red local hasta el X4.
- **Escaneo de red:** el panel hace ping a las direcciones de tu red local (/24) y revisa algunos puertos comunes cada 5 minutos. Úsalo solo en redes que administras.
- **Servicios externos:**
  - `api.ipify.org`: para mostrar tu IP pública, cada 60 s.
  - `1.1.1.1` y `8.8.8.8`: ping para medir la latencia.
  - **Open-Meteo**: solo si activas el clima. Envía las coordenadas de la ciudad que elijas.
- **Clave Wi-Fi:** se escribe en la página del propio X4 y queda guardada solo en el X4. Nunca pasa por el Mac.
- **Respaldos:** pueden contener datos del firmware anterior (por ejemplo, claves Wi-Fi). El `.gitignore` evita subirlos por error.

## Seguridad del flasheo y cómo volver atrás

> ⚠️ Flashear siempre tiene algo de riesgo. El instalador no continúa sin un respaldo completo y sin verificar el equipo.

**Qué se modifica en el X4:**

| Zona | Cambio |
|---|---|
| `app0` (0x10000) | Se reemplaza la aplicación lectora por X4 Monitor |
| Final de `app1` (últimos 4 KB) | Se guarda la clave Wi-Fi (se verifica que esté libre) |
| `otadata` | Solo si el equipo arrancaba desde `app1`: se borra para arrancar desde `app0` |
| `nvs` | El núcleo Arduino reinicializa esta partición al arrancar: **los ajustes guardados por el firmware lector pueden perderse**. Restaurar el respaldo los recupera. |
| Bootloader y tabla de particiones | **No se tocan** |

**Volver al firmware original:**

```bash
.venv/bin/python x4monitor.py restaurar
```

Escribe el respaldo completo (verifica antes su SHA-256) y desactiva el arranque automático.

**Si el X4 queda en un bucle de reinicio o no arranca:** conéctalo por USB y ejecuta `restaurar`. En nuestras pruebas, el X4 siguió aceptando el flasheo por USB incluso en bucle de reinicio.

> No uses `pio run -t upload` con este proyecto: sobrescribe el bootloader y la tabla de particiones, y en el X4 eso produce un bucle de reinicio.

## Solución de problemas

| Síntoma | Solución |
|---|---|
| `No encuentro el X4 por USB` | Usa un cable de datos, prueba otro puerto USB-C, revisa que el X4 esté encendido. |
| El X4 vuelve siempre a *Configura el Wi-Fi* | La clave no es correcta o la red es de solo 5 GHz. Elige la red de 2,4 GHz. |
| `No encuentro x4monitor.local en la red` | Revisa el permiso de **Red local** de la Terminal. Prueba con la IP: `x4monitor.py panel 192.168.x.y` (aparece en el registro serie del X4). |
| El panel no arranca al iniciar sesión | `x4monitor.py servicio estado`, revisa `~/Library/Logs/x4monitor.log` y vuelve a ejecutar `servicio instalar`. |
| La pantalla deja "fantasmas" | Es normal en tinta electrónica: cada 20 cuadros se hace una limpieza completa. |
| La batería dura poco | Con Wi-Fi siempre activo y refresco cada segundo, el consumo es alto. Úsalo conectado a un cargador para uso continuo. |
| Quiero cambiar de red Wi-Fi | Mantén **ATRÁS** 2 segundos al encender el X4 y configura de nuevo. |

## Cómo funciona

```
┌──────────── Mac ────────────┐            ┌────────── Xteink X4 ──────────┐
│ panel.py                    │   Wi-Fi    │ firmware (ESP32-C3)           │
│  · mide (psutil, ping, arp) │  TCP 4040  │  · recibe el cuadro y refresca│
│  · dibuja 800×480 en 1 bit  │ ─────────► │  · envía "BTN <nombre>"       │
│  · reacciona a los botones  │ ◄───────── │  · mDNS: x4monitor.local      │
└─────────────────────────────┘            └───────────────────────────────┘
```

- **Wi-Fi por USB:** el instalador web envía `X4WF\n<red>\n<clave>\n`. El X4 responde `WFOK` (o `WFERR`), se reinicia e informa `WIFI <ip>`.
- **Protocolo** (igual por USB y por TCP): el Mac envía `X4IM`, el X4 responde `GO`, el Mac manda 48 000 bytes (800×480 a 1 bit, 1 = blanco), el X4 refresca y responde `OK`. Por USB, el X4 además confirma cada bloque de 1 KB con `K`. Cada pulsación llega como `BTN BACK|CONFIRM|LEFT|RIGHT|UP|DOWN|POWER`.
- **Refresco:** rápido en cada cuadro, con una limpieza completa cada 20 cuadros. Respuesta a un botón: unos 0,7 s.
- **Botones:** escalera de resistencias leída por ADC (GPIO1 y GPIO2) y POWER digital (GPIO3).

Estructura del repositorio:

```
index.html             redirige al instalador web
web/                   instalador web (index.html, estilo.css, app.js)
instalar.sh            instalación por Terminal (o --solo-panel)
x4monitor.py           herramienta de línea de comandos
requirements.txt       dependencias de Python
firmware/
  x4-monitor.bin       firmware precompilado (aplicación, va en 0x10000)
  src/main.cpp         código del firmware
  src/pantallas.h      pantallas fijas (generadas con tools/pantallas_fijas.py)
  lib/EInkDisplay/     driver de la pantalla (OpenX4 community SDK, MIT)
  platformio.ini
host/
  panel.py             interfaz, páginas y comunicación con el X4
  datos.py             recolectores (Mac, red, clima)
  ficticio.py          datos inventados para las capturas
tools/
  capturas.py          genera docs/capturas/
  pantallas_fijas.py   genera firmware/src/pantallas.h
docs/capturas/         imágenes del README
```

## Compilar el firmware (opcional)

Solo si modificas `firmware/src/`:

```bash
pip install platformio
cd firmware
pio run                                   # compilar (NO usar -t upload)
cp .pio/build/x4/firmware.bin x4-monitor.bin
cd .. && .venv/bin/python x4monitor.py flashear
```

Para cambiar las pantallas fijas (configuración Wi-Fi, "esperando al Mac"), edita `tools/pantallas_fijas.py` y ejecútalo antes de compilar.

## Créditos y licencia

- Driver de pantalla y mapa de botones: [OpenX4 community SDK](https://github.com/open-x4-epaper/community-sdk) (MIT).
- Clima: [Open-Meteo](https://open-meteo.com/) (gratis, sin cuenta).
- Proyecto independiente, sin relación con el fabricante del Xteink X4.

Licencia [MIT](LICENSE). Úsalo bajo tu propio riesgo: flashear firmware de terceros puede anular la garantía.
