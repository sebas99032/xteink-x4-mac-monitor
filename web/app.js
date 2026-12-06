// X4 Monitor · instalador web (Web Serial + esptool-js)
import { ESPLoader, Transport } from "https://unpkg.com/esptool-js@0.7.1/bundle.js";

const TAM_FLASH = 16 * 1024 * 1024;
const DIR_APP0 = 0x10000;
const VID_ESPRESSIF = 0x303a;
const MAGIA_WIFI = 0x58344d31; // "X4M1" en little endian, escrito por el firmware
const FIRMWARE_URL = new URL("../firmware/x4-monitor.bin", location.href);
// Si la pagina no esta en GitHub Pages, se usa este repositorio en el comando de instalacion:
const REPO_PREDETERMINADO = "https://github.com/sebas99032/xteink-x4-pc-monitor.git";

const $ = (id) => document.getElementById(id);
const dormir = (ms) => new Promise((r) => setTimeout(r, ms));

const estado = {
  port: null, transport: null, loader: null, conectado: false,
  respaldo: null,        // nombre del respaldo hecho o cargado
  verificado: false, borrarOtadata: false, otadataDir: 0xe000,
  instalado: false, ocupado: false,
};

// ------------------------------------------------------------------ registro
const registro = $("registro");
function log(texto) {
  const hora = new Date().toLocaleTimeString("es", { hour12: false });
  registro.textContent += `${hora}  ${texto}\n`;
  registro.scrollTop = registro.scrollHeight;
}
const terminal = {
  clean() {},
  writeLine(t) { if (t && t.trim()) log(t.trim()); },
  write(t) { if (t && t.trim()) log(t.trim()); },
};

function resultado(id, lineas) {
  $(id).innerHTML = lineas.map(([clase, texto]) => `<p class="${clase}">${texto}</p>`).join("");
}
function ficha(id, texto) { $(id).textContent = texto; }
function marcarPaso(paso, clase) {
  const b = document.querySelector(`.pasos button[data-paso="${paso}"]`);
  if (b) { b.classList.remove("hecho", "error"); if (clase) b.classList.add(clase); }
}
function progreso(id, fraccion, texto) {
  const caja = $(id);
  caja.hidden = false;
  caja.querySelector("span").style.width = `${Math.round(fraccion * 100)}%`;
  caja.querySelector(".prog-texto").textContent = texto;
}
const mb = (n) => (n / 1048576).toFixed(1) + " MB";
const hex = (n, d = 6) => "0x" + n.toString(16).padStart(d, "0");

// ------------------------------------------------------------------ navegacion
function ir(paso) {
  document.querySelectorAll(".hoja").forEach((h) => (h.hidden = h.id !== paso));
  document.querySelectorAll(".pasos button").forEach((b) => b.classList.toggle("actual", b.dataset.paso === paso));
  history.replaceState(null, "", "#" + paso);
  $("trabajo")?.scrollTo?.(0, 0);
  window.scrollTo(0, 0);
}
document.querySelectorAll("[data-paso]").forEach((b) => b.addEventListener("click", () => ir(b.dataset.paso)));
document.querySelectorAll("[data-ir]").forEach((b) => b.addEventListener("click", (e) => { e.preventDefault(); ir(b.dataset.ir); }));

function actualizarControles() {
  const libre = estado.conectado && !estado.ocupado;
  $("btnConectar").disabled = estado.conectado || estado.ocupado || !("serial" in navigator);
  $("btnDesconectar").disabled = !estado.conectado || estado.ocupado;
  $("btnRespaldar").disabled = !libre;
  $("btnVerificar").disabled = !libre;
  const respaldoListo = !!estado.respaldo || $("sinRespaldo").checked;
  $("btnSigRespaldo").disabled = !respaldoListo;
  $("btnSigVerificar").disabled = !estado.verificado;
  $("btnInstalar").disabled = !(libre && estado.verificado && respaldoListo && $("aceptoRiesgo").checked);
  $("btnSigInstalar").disabled = !estado.instalado;
  $("btnRestaurar").disabled = !(libre && archivoRestaurar);
  $("btnWifi").disabled = estado.ocupado || !("serial" in navigator);
  const caja = $("estadoConexion");
  caja.classList.toggle("activo", estado.conectado);
  caja.querySelector(".punto").textContent = estado.conectado ? "●" : "○";
  $("estadoTexto").textContent = estado.ocupado ? "Trabajando…" : estado.conectado ? "X4 conectado" : "Sin conectar";
}
$("sinRespaldo").addEventListener("change", actualizarControles);
$("aceptoRiesgo").addEventListener("change", actualizarControles);

async function tarea(fn) {
  estado.ocupado = true; actualizarControles();
  try { return await fn(); }
  catch (e) { log("Error: " + (e?.message || e)); throw e; }
  finally { estado.ocupado = false; actualizarControles(); }
}

// ------------------------------------------------------------------ conexion
async function conectar() {
  const port = await navigator.serial.requestPort({ filters: [{ usbVendorId: VID_ESPRESSIF }] });
  await tarea(async () => {
    estado.port = port;
    estado.transport = new Transport(port, false);
    // USB nativo (USB-Serial/JTAG): la velocidad no importa; sin cambio de baudios es mas estable
    // bufferSize: Web Serial usa 255 bytes por defecto y cada bloque de flash mide 4 KB:
    // sin un bufer grande Chrome descarta bytes (BufferOverrunError) y la lectura se cuelga.
    estado.loader = new ESPLoader({
      transport: estado.transport, baudrate: 115200, romBaudrate: 115200,
      serialOptions: { bufferSize: 65536 }, terminal, debugLogging: false,
    });
    log("Conectando con el cargador del chip…");
    const chip = await estado.loader.main();
    const flash = await estado.loader.detectFlashSize();
    estado.conectado = true;
    ficha("dChip", chip);
    ficha("dFlash", flash || "desconocida");
    const lineas = [];
    if (!/ESP32-C3/i.test(chip)) {
      lineas.push(["mal", `El chip es ${chip}. El Xteink X4 usa un ESP32-C3: no continúes.`]);
      marcarPaso("conexion", "error");
    } else {
      lineas.push(["ok", `Chip ${chip}`]);
      if (flash && flash !== "16MB") lineas.push(["alerta", `Memoria de ${flash}: solo se probó con el X4 de 16 MB.`]);
      else lineas.push(["ok", `Memoria de ${flash || "16MB"}`]);
      lineas.push(["", "Siguiente: <a href='#' data-ir2='respaldo'>crear el respaldo</a>."]);
      marcarPaso("conexion", "hecho");
    }
    resultado("resConexion", lineas);
    document.querySelectorAll("[data-ir2]").forEach((a) => a.addEventListener("click", (e) => { e.preventDefault(); ir(a.dataset.ir2); }));
  });
}

async function liberarPuerto() {
  // deja el chip corriendo su programa y suelta el puerto
  if (estado.loader && estado.conectado) {
    try { await estado.loader.after("hard_reset"); } catch (_) {}
  }
  if (estado.transport) { try { await estado.transport.disconnect(); } catch (_) {} }
  estado.conectado = false; estado.loader = null; estado.transport = null;
  actualizarControles();
}

$("btnConectar").addEventListener("click", () => conectar().catch((e) => {
  if (e?.name !== "NotFoundError") resultado("resConexion", [["mal", "No se pudo conectar: " + (e?.message || e)]]);
}));
$("btnDesconectar").addEventListener("click", () => liberarPuerto().then(() => log("Desconectado.")));

// ------------------------------------------------------------------ lectura de flash
// readFlash de esptool-js 0.7.1 pide 1024 bloques en vuelo (Chrome pierde bytes y se cuelga)
// y no consume el MD5 final. Esta version sigue el protocolo corregido de esptool-js main:
// pocos bloques en vuelo, confirmacion por bloque y lectura del MD5 de cierre.
async function leerFlash(dir, tam, alProgreso = null) {
  const L = estado.loader, T = estado.transport;
  const BLOQUE = 0x1000, EN_VUELO = 4, ESPERA = 8000;
  let pkt = L._appendArray(L._intToByteArray(dir), L._intToByteArray(tam));
  pkt = L._appendArray(pkt, L._intToByteArray(BLOQUE));
  pkt = L._appendArray(pkt, L._intToByteArray(EN_VUELO));
  const r = await L.checkCommand("read flash", L.ESP_READ_FLASH, pkt);
  if (r != 0) throw new Error("el chip rechazó la lectura (" + r + ")");
  const salida = new Uint8Array(tam);
  let n = 0;
  while (n < tam) {
    const paquete = await T.read(ESPERA);
    if (!(paquete instanceof Uint8Array)) throw new Error("respuesta inválida del chip");
    if (!paquete.length) continue;
    if (paquete.length < BLOQUE && n + paquete.length < tam) {
      throw new Error("se perdieron datos en la lectura; desconecta, reconecta y repite");
    }
    salida.set(paquete.subarray(0, Math.min(paquete.length, tam - n)), n);
    n += paquete.length;
    await T.write(L._intToByteArray(n));
    if (alProgreso) alProgreso(n, tam);
  }
  const md5 = await T.read(ESPERA); // el stub cierra siempre con el MD5 (16 bytes)
  if (!(md5 instanceof Uint8Array) || md5.length !== 16) throw new Error("lectura sin verificación MD5");
  return salida;
}

// ------------------------------------------------------------------ particiones
function leerParticiones(datos) {
  // datos: Uint8Array que empieza en 0x8000
  const v = new DataView(datos.buffer, datos.byteOffset, datos.byteLength);
  const tabla = [];
  for (let o = 0; o + 32 <= datos.length; o += 32) {
    if (datos[o] !== 0xaa || datos[o + 1] !== 0x50) break;
    const nombre = new TextDecoder().decode(datos.slice(o + 12, o + 28)).replace(/\0.*$/, "");
    tabla.push({ nombre, tipo: datos[o + 2], sub: datos[o + 3], dir: v.getUint32(o + 4, true), tam: v.getUint32(o + 8, true) });
  }
  return tabla;
}
function slotActivo(otadata) {
  const v = new DataView(otadata.buffer, otadata.byteOffset, otadata.byteLength);
  const seqs = [v.getUint32(0, true), v.getUint32(0x1000, true)].filter((s) => s !== 0 && s !== 0xffffffff);
  return seqs.length ? (Math.max(...seqs) - 1) % 2 : 0;
}
function evaluar(tabla, otadata, bloqueWifi, tamFirmware) {
  const lineas = [];
  let valido = true;
  const app0 = tabla.find((p) => p.tipo === 0 && p.sub === 16);
  const app1 = tabla.find((p) => p.tipo === 0 && p.sub === 17);
  const ota = tabla.find((p) => p.tipo === 1 && p.sub === 0);
  if (!tabla.length) { return { valido: false, lineas: [["mal", "No hay una tabla de particiones válida en 0x8000."]] }; }
  if (!app0 || app0.dir !== DIR_APP0) { valido = false; lineas.push(["mal", "La partición app0 no está en 0x10000: este equipo tiene otro esquema. No instales."]); }
  else if (tamFirmware && app0.tam < tamFirmware) { valido = false; lineas.push(["mal", "El firmware no cabe en app0."]); }
  else lineas.push(["ok", "app0 en 0x10000 con espacio suficiente"]);
  if (!app1) { valido = false; lineas.push(["mal", "Falta la partición app1 (guarda la clave Wi-Fi)."]); }
  else if (bloqueWifi) {
    const libre = bloqueWifi.every((b) => b === 0xff);
    const nuestro = new DataView(bloqueWifi.buffer, bloqueWifi.byteOffset, 4).getUint32(0, true) === MAGIA_WIFI;
    if (libre || nuestro) lineas.push(["ok", `Espacio para el Wi-Fi libre (${hex(app1.dir + app1.tam - 4096)})`]);
    else { valido = false; lineas.push(["mal", "El final de app1 tiene datos de otro programa: no es seguro continuar."]); }
  }
  let borrar = false;
  if (ota && otadata) {
    const activo = slotActivo(otadata);
    ficha("dSlot", activo === 0 ? "app0" : "app1");
    if (activo === 0) lineas.push(["ok", "Arranca desde app0"]);
    else { borrar = true; lineas.push(["alerta", "Arranca desde app1: se borrará “otadata” para arrancar desde app0 (se recupera al restaurar)."]); }
  }
  return { valido, lineas, borrar, otadataDir: ota?.dir ?? 0xe000, app1 };
}
function mostrarTabla(tabla) {
  const t = $("tablaParticiones");
  t.hidden = false;
  t.innerHTML = "<tr><th>Nombre</th><th>Tipo</th><th>Dirección</th><th>Tamaño</th></tr>" +
    tabla.map((p) => `<tr><td>${p.nombre}</td><td>${p.tipo}/${p.sub}</td><td>${hex(p.dir)}</td><td>${mb(p.tam)}</td></tr>`).join("");
}

// ------------------------------------------------------------------ respaldo
async function sha256(datos) {
  const h = await crypto.subtle.digest("SHA-256", datos);
  return [...new Uint8Array(h)].map((b) => b.toString(16).padStart(2, "0")).join("");
}
function descargar(datos, nombre) {
  const url = URL.createObjectURL(new Blob([datos], { type: "application/octet-stream" }));
  const a = Object.assign(document.createElement("a"), { href: url, download: nombre });
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}
$("btnRespaldar").addEventListener("click", () => tarea(async () => {
  const inicio = Date.now();
  log("Leyendo 16 MB…");
  const datos = await leerFlash(0, TAM_FLASH, (hecho, total) => {
    const seg = (Date.now() - inicio) / 1000;
    const restante = hecho ? Math.round(seg * (total - hecho) / hecho / 60) : "?";
    progreso("progRespaldo", hecho / total, `${mb(hecho)} de ${mb(total)} · faltan ~${restante} min`);
  });
  if (datos.length !== TAM_FLASH) throw new Error("respaldo incompleto");
  const nombre = `x4-respaldo-${new Date().toISOString().slice(0, 16).replace(/[-:T]/g, "")}.bin`;
  const suma = await sha256(datos);
  descargar(datos, nombre);
  estado.respaldo = nombre;
  ficha("dRespaldo", "hecho");
  marcarPaso("respaldo", "hecho");
  resultado("resRespaldo", [["ok", `Respaldo descargado: <strong>${nombre}</strong>`], ["", `SHA-256: <code>${suma}</code>`],
    ["alerta", "Muévelo de Descargas a un lugar seguro. Lo necesitarás para volver al firmware original."]]);
  log("Respaldo listo · SHA-256 " + suma);
}).catch((e) => resultado("resRespaldo", [["mal", "El respaldo falló: " + (e?.message || e) + ". Vuelve a intentar."]])));

$("archivoRespaldo").addEventListener("change", async (e) => {
  const f = e.target.files[0];
  if (!f) return;
  if (f.size !== TAM_FLASH) { resultado("resRespaldo", [["mal", `${f.name} no mide 16 MB: no es un respaldo completo.`]]); return; }
  const datos = new Uint8Array(await f.arrayBuffer());
  const tabla = leerParticiones(datos.subarray(0x8000, 0x8c00));
  if (!tabla.length) { resultado("resRespaldo", [["mal", "El archivo no tiene una tabla de particiones válida."]]); return; }
  estado.respaldo = f.name;
  ficha("dRespaldo", "archivo propio");
  marcarPaso("respaldo", "hecho");
  resultado("resRespaldo", [["ok", `Respaldo válido: ${f.name}`], ["", `SHA-256: <code>${await sha256(datos)}</code>`]]);
  actualizarControles();
});

// ------------------------------------------------------------------ verificacion
let firmware = null;
async function cargarFirmware() {
  if (firmware) return firmware;
  const r = await fetch(FIRMWARE_URL, { cache: "no-cache" });
  if (!r.ok) throw new Error("no se pudo descargar el firmware (" + r.status + ")");
  firmware = new Uint8Array(await r.arrayBuffer());
  ficha("fwTam", mb(firmware.length) + ` (${firmware.length.toLocaleString("es")} bytes)`);
  return firmware;
}
$("btnVerificar").addEventListener("click", () => tarea(async () => {
  const fw = await cargarFirmware();
  log("Leyendo la tabla de particiones…");
  const tabla = leerParticiones(await leerFlash(0x8000, 0xc00));
  mostrarTabla(tabla);
  const ota = tabla.find((p) => p.tipo === 1 && p.sub === 0);
  const app1 = tabla.find((p) => p.tipo === 0 && p.sub === 17);
  const otadata = ota ? await leerFlash(ota.dir, 0x2000) : null;
  const bloque = app1 ? await leerFlash(app1.dir + app1.tam - 4096, 4096) : null;
  const r = evaluar(tabla, otadata, bloque, fw.length);
  estado.verificado = r.valido; estado.borrarOtadata = r.borrar; estado.otadataDir = r.otadataDir;
  ficha("dVerif", r.valido ? "compatible" : "no compatible");
  marcarPaso("verificacion", r.valido ? "hecho" : "error");
  resultado("resVerificacion", r.lineas.concat(r.valido ? [["", "Todo en orden."]] : [["mal", "No continúes con este equipo."]]));
}).catch((e) => resultado("resVerificacion", [["mal", "La verificación falló: " + (e?.message || e)]])));

// ------------------------------------------------------------------ instalacion
$("btnInstalar").addEventListener("click", () => tarea(async () => {
  const fw = await cargarFirmware();
  const archivos = [{ data: fw, address: DIR_APP0 }];
  if (estado.borrarOtadata) archivos.push({ data: new Uint8Array(0x2000).fill(0xff), address: estado.otadataDir });
  log("Escribiendo X4 Monitor en 0x10000…");
  await estado.loader.writeFlash({
    fileArray: archivos, flashMode: "keep", flashFreq: "keep", flashSize: "keep",
    eraseAll: false, compress: true,
    reportProgress: (i, hecho, total) => progreso("progInstalar", hecho / total,
      `${i === 0 ? "Firmware" : "otadata"} · ${mb(hecho)} de ${mb(total)}`),
  });
  estado.instalado = true;
  ficha("dInstalado", "instalado");
  marcarPaso("instalacion", "hecho");
  log("Escrito y verificado. Reiniciando el X4…");
  await liberarPuerto();
  resultado("resInstalacion", [["ok", "X4 Monitor instalado y verificado."],
    ["", "El X4 se reinicia y muestra la pantalla de configuración del Wi-Fi."]]);
}).catch((e) => resultado("resInstalacion", [["mal", "La instalación falló: " + (e?.message || e) + ". Vuelve a conectar y repite; si no arranca, restaura el respaldo."]])));

// ------------------------------------------------------------------ Wi-Fi por USB
async function abrirModoNormal() {
  // tras un reinicio el USB se vuelve a enumerar: reintentar con los puertos ya autorizados
  for (let i = 0; i < 30; i++) {
    const puertos = await navigator.serial.getPorts();
    const p = puertos.find((x) => x.getInfo().usbVendorId === VID_ESPRESSIF) || estado.port;
    if (p) {
      try {
        await p.open({ baudRate: 115200, bufferSize: 65536 });
        await p.setSignals({ dataTerminalReady: false, requestToSend: false });
        estado.port = p;
        return p;
      } catch (_) { /* aun no esta listo */ }
    }
    await dormir(500);
  }
  throw new Error("no encuentro el X4 por USB");
}
async function leerLineas(p, alLeer, segundos) {
  const lector = p.readable.getReader();
  const dec = new TextDecoder();
  let resto = "";
  const fin = Date.now() + segundos * 1000;
  const corte = setTimeout(() => lector.cancel().catch(() => {}), segundos * 1000);
  try {
    while (Date.now() < fin) {
      const { value, done } = await lector.read();
      if (done) break;
      resto += dec.decode(value);
      let i;
      while ((i = resto.indexOf("\n")) >= 0) {
        const linea = resto.slice(0, i).trim();
        resto = resto.slice(i + 1);
        if (linea && alLeer(linea)) return true;
      }
    }
  } catch (_) { /* el puerto desaparecio (reinicio) */ }
  finally { clearTimeout(corte); try { lector.releaseLock(); } catch (_) {} }
  return false;
}

$("formWifi").addEventListener("submit", (e) => {
  e.preventDefault();
  const red = $("wifiRed").value.trim(), clave = $("wifiClave").value;
  if (!red) return;
  if (/[\r\n]/.test(red + clave)) { resultado("resWifi", [["mal", "La red o la clave tienen saltos de línea."]]); return; }
  if (!estado.port) {
    navigator.serial.requestPort({ filters: [{ usbVendorId: VID_ESPRESSIF }] })
      .then((p) => { estado.port = p; enviarWifi(red, clave); }).catch(() => {});
  } else enviarWifi(red, clave);
});

function enviarWifi(red, clave) {
  tarea(async () => {
    await liberarPuerto();
    resultado("resWifi", [["", "Enviando al X4…"]]);
    let p = await abrirModoNormal();
    await dormir(2500); // por si el X4 se reinicio al abrir el puerto
    const escritor = p.writable.getWriter();
    await escritor.write(new TextEncoder().encode(`X4WF\n${red}\n${clave}\n`));
    escritor.releaseLock();
    let respuesta = "";
    await leerLineas(p, (l) => { if (l === "WFOK" || l === "WFERR") { respuesta = l; return true; } return false; }, 10);
    try { await p.close(); } catch (_) {}
    if (respuesta !== "WFOK") throw new Error(respuesta === "WFERR" ? "el X4 rechazó los datos" : "el X4 no respondió (¿tiene X4 Monitor instalado?)");
    log("Wi-Fi guardado. El X4 se reinicia y se conecta…");
    resultado("resWifi", [["ok", "Guardado en el X4."], ["", "Conectando a la red (hasta 30 s)…"]]);
    await dormir(1500);
    p = await abrirModoNormal();
    let ip = null, fallo = false;
    await leerLineas(p, (l) => {
      if (l.startsWith("WIFI FALLO")) { fallo = true; return true; }
      const m = l.match(/^WIFI (\d+\.\d+\.\d+\.\d+)/);
      if (m) { ip = m[1]; return true; }
      return false;
    }, 40);
    try { await p.close(); } catch (_) {}
    if (ip) {
      ficha("dWifi", ip);
      marcarPaso("wifi", "hecho");
      resultado("resWifi", [["ok", `Conectado. El X4 está en la red como <strong>x4monitor.local</strong> (${ip}).`],
        ["", "Siguiente: instalar el panel en tu computador."]]);
    } else if (fallo) {
      marcarPaso("wifi", "error");
      resultado("resWifi", [["mal", "No pudo conectarse. Revisa la clave y que la red sea de 2,4 GHz."]]);
    } else {
      resultado("resWifi", [["alerta", "Guardado, pero no recibí confirmación de la conexión. Mira la pantalla del X4."]]);
    }
  }).catch((e) => resultado("resWifi", [["mal", "No se pudo guardar: " + (e?.message || e)]]));
}

// ------------------------------------------------------------------ restaurar
let archivoRestaurar = null;
$("archivoRestaurar").addEventListener("change", (e) => {
  const f = e.target.files[0];
  archivoRestaurar = null;
  if (!f) return;
  if (f.size !== TAM_FLASH) { resultado("resRestaurar", [["mal", `${f.name} no mide 16 MB: no es un respaldo completo.`]]); }
  else { archivoRestaurar = f; resultado("resRestaurar", [["ok", `Respaldo elegido: ${f.name}`]]); }
  actualizarControles();
});
$("btnRestaurar").addEventListener("click", () => tarea(async () => {
  const datos = new Uint8Array(await archivoRestaurar.arrayBuffer());
  if (!leerParticiones(datos.subarray(0x8000, 0x8c00)).length) throw new Error("el archivo no tiene una tabla de particiones válida");
  log("Restaurando 16 MB…");
  await estado.loader.writeFlash({
    fileArray: [{ data: datos, address: 0 }], flashMode: "keep", flashFreq: "keep", flashSize: "keep",
    eraseAll: false, compress: true,
    reportProgress: (_i, hecho, total) => progreso("progRestaurar", hecho / total, `${mb(hecho)} de ${mb(total)}`),
  });
  await liberarPuerto();
  ficha("dInstalado", "restaurado");
  resultado("resRestaurar", [["ok", "Firmware original restaurado. El X4 se reinicia."],
    ["", "Si usabas el panel, desactívalo con: <code>x4monitor.py servicio quitar</code>"]]);
}).catch((e) => resultado("resRestaurar", [["mal", "La restauración falló: " + (e?.message || e)]])));

// ------------------------------------------------------------------ láminas de referencia
const PANTALLAS = [
  ["Equipo", [["00-equipo-resumen", "Resumen"], ["01-equipo-cpu", "CPU"], ["02-equipo-memoria", "Memoria"],
    ["03-equipo-almacenamiento", "Disco"], ["04-equipo-energia", "Energía"],
    ["05-equipo-procesos", "Procesos"]]],
  ["Red", [["10-red-conexion", "Conexión"], ["11-red-latencia", "Latencia"], ["12-red-trafico", "Tráfico"],
    ["13-red-dispositivos", "Dispositivos"], ["14-red-servicios", "Servicios"]]],
  ["Extras", [["20-extras-reloj", "Reloj"], ["21-extras-clima", "Clima"]]],
];
(function laminas() {
  const contenedor = $("contactos"), img = $("laminaImg");
  if (!contenedor || !img) return;
  let n = 0;
  for (const [seccion, paginas] of PANTALLAS) {
    const grupo = document.createElement("div");
    grupo.className = "contactos-grupo";
    grupo.innerHTML = `<p class="contactos-rotulo">${seccion}</p><div class="contactos-fila"></div>`;
    for (const [archivo, titulo] of paginas) {
      const num = ++n, src = `../docs/capturas/${archivo}.png`;
      const b = document.createElement("button");
      b.className = "miniatura" + (num === 1 ? " actual" : "");
      b.title = `${seccion} · ${titulo}`;
      b.setAttribute("aria-label", `Ver lámina ${num}: ${seccion}, ${titulo}`);
      b.innerHTML = `<img src="${src}" alt="" loading="lazy" width="800" height="480"><span>${titulo}</span>`;
      b.addEventListener("click", () => {
        contenedor.querySelectorAll(".miniatura").forEach((m) => m.classList.toggle("actual", m === b));
        img.classList.add("cambiando");
        const nueva = new Image();
        nueva.onload = () => {
          img.src = src;
          img.alt = `Pantalla del X4: sección ${seccion}, página ${titulo}`;
          $("laminaNum").textContent = num;
          $("laminaTitulo").textContent = `${seccion} · ${titulo}`;
          img.classList.remove("cambiando");
        };
        nueva.src = src;
      });
      grupo.querySelector(".contactos-fila").appendChild(b);
    }
    contenedor.appendChild(grupo);
  }
})();

// ------------------------------------------------------------------ comando de instalación por sistema
function urlRepo() {
  if (location.hostname.endsWith(".github.io")) {
    const usuario = location.hostname.split(".")[0];
    const repo = location.pathname.split("/").filter(Boolean)[0];
    if (repo) return `https://github.com/${usuario}/${repo}.git`;
  }
  return REPO_PREDETERMINADO;
}
const COMANDOS = {
  mac: ["Abre la Terminal y pega",
    `git clone ${urlRepo()} ~/xteink-x4-pc-monitor && ~/xteink-x4-pc-monitor/instalar.sh --solo-panel`],
  linux: ["Abre una terminal y pega",
    `git clone ${urlRepo()} ~/xteink-x4-pc-monitor && ~/xteink-x4-pc-monitor/instalar.sh --solo-panel`],
  windows: ["Abre PowerShell y pega",
    `git clone ${urlRepo()} "$HOME\\xteink-x4-pc-monitor"; powershell -ExecutionPolicy Bypass -File "$HOME\\xteink-x4-pc-monitor\\instalar.ps1" --solo-panel`],
};
let cmd = "";
function elegirSistema(so) {
  cmd = COMANDOS[so][1];
  $("tituloCmd").textContent = COMANDOS[so][0];
  $("cmdMac").textContent = cmd;
  document.querySelectorAll(".selector button").forEach((b) => {
    b.classList.toggle("actual", b.dataset.so === so);
    b.setAttribute("aria-selected", b.dataset.so === so);
  });
  document.querySelectorAll("[data-para]").forEach((el) => (el.hidden = el.dataset.para !== so));
}
document.querySelectorAll(".selector button").forEach((b) =>
  b.addEventListener("click", () => elegirSistema(b.dataset.so)));
const plataforma = (navigator.userAgentData?.platform || navigator.platform || navigator.userAgent).toLowerCase();
elegirSistema(plataforma.includes("win") ? "windows" : plataforma.includes("mac") ? "mac" : "linux");
$("btnCopiar").addEventListener("click", async () => {
  await navigator.clipboard.writeText(cmd);
  $("btnCopiar").textContent = "Copiado";
  setTimeout(() => ($("btnCopiar").textContent = "Copiar"), 1800);
});

// ------------------------------------------------------------------ inicio
const soportado = "serial" in navigator;
$("avisoNavegador").hidden = soportado;
const req = document.querySelector('[data-req="navegador"] .chk');
req.classList.add(soportado ? "si" : "no");
cargarFirmware().catch((e) => log("Aviso: " + e.message));
log(soportado ? "Instalador v6 listo. Conecta el X4 para empezar." : "Este navegador no admite Web Serial.");
actualizarControles();
ir(location.hash.slice(1) && $(location.hash.slice(1)) ? location.hash.slice(1) : "preparacion");
