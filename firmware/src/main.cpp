// Panel del Xteink X4: recibe imagenes (800x480, 1 bit) por USB o por Wi-Fi
// y avisa de cada boton presionado.
//
// Protocolo (igual en USB y en TCP puerto 4040):
//   PC -> "X4IM"; X4 -> "GO"; PC -> 48000 bytes en bloques de 1024,
//   X4 -> "K" por bloque (solo USB); X4 -> "OK" al terminar de refrescar.
//   X4 -> "BTN <nombre>" en cada pulsacion.
//
// Wi-Fi: la clave se guarda en la particion coredump. Sin clave, o si se
// mantiene ATRAS al encender, el X4 crea la red "X4-Monitor" con una pagina
// de configuracion en http://192.168.4.1
#include <Arduino.h>
#include <EInkDisplay.h>
#include <ESPmDNS.h>
#include <esp_partition.h>
#include <WebServer.h>
#include <WiFi.h>

#include "pantallas.h"

EInkDisplay display(8, 10, 21, 4, 5, 6);  // SCLK, MOSI, CS, DC, RST, BUSY

constexpr int SD_CS = 12;  // la SD comparte el bus SPI
constexpr uint16_t PUERTO = 4040;
const char* NOMBRE_RED = "x4monitor";

WiFiServer servidor(PUERTO);
WiFiClient cliente;
WebServer web(80);

// La clave se guarda en los ultimos 4 KB de la particion app1 (ranura OTA
// sin uso mientras corremos desde app0). NVS y coredump se limpian al arrancar.
struct Credenciales {
  uint32_t magia;
  char ssid[33];
  char pass[65];
};
constexpr uint32_t MAGIA = 0x58344D31;  // "X4M1"

const esp_partition_t* particion() {
  return esp_partition_find_first(ESP_PARTITION_TYPE_APP, ESP_PARTITION_SUBTYPE_APP_OTA_1, nullptr);
}
uint32_t desplazamiento(const esp_partition_t* p) { return p->size - 4096; }

bool leerCredenciales(Credenciales& c) {
  const esp_partition_t* p = particion();
  if (!p) return false;
  // lectura mapeada en memoria (la lectura directa devuelve 0xFF en este equipo)
  const void* ptr = nullptr;
  spi_flash_mmap_handle_t h;
  const uint32_t base = p->size - 0x10000;  // el mapeo va en bloques de 64 KB
  const esp_err_t e = esp_partition_mmap(p, base, 0x10000, SPI_FLASH_MMAP_DATA, &ptr, &h);
  if (e != ESP_OK) {
    Serial.printf("WIFI error leyendo la flash (%d)\n", (int)e);
    return false;
  }
  memcpy(&c, (const uint8_t*)ptr + 0x10000 - 4096, sizeof(c));
  spi_flash_munmap(h);
  c.ssid[32] = c.pass[64] = 0;
  return c.magia == MAGIA && c.ssid[0];
}

bool guardarCredenciales(const String& ssid, const String& pass) {
  const esp_partition_t* p = particion();
  if (!p) return false;
  Credenciales c = {};
  c.magia = MAGIA;
  strncpy(c.ssid, ssid.c_str(), 32);
  strncpy(c.pass, pass.c_str(), 64);
  if (esp_partition_erase_range(p, desplazamiento(p), 4096) != ESP_OK ||
      esp_partition_write(p, desplazamiento(p), &c, sizeof(c)) != ESP_OK)
    return false;
  return true;
}

void borrarCredenciales() {
  const esp_partition_t* p = particion();
  if (p) esp_partition_erase_range(p, desplazamiento(p), 4096);
}
bool modoConfig = false;

// ------------------------------------------------------------------ botones
constexpr int BTN_ADC1 = 1, BTN_ADC2 = 2, BTN_POWER = 3;
const char* const NOMBRES[] = {"BACK", "CONFIRM", "LEFT", "RIGHT", "UP", "DOWN", "POWER"};

uint8_t leerBotones() {
  uint8_t s = 0;
  const int a = analogRead(BTN_ADC1);
  if (a <= 3900) s |= a > 3100 ? 1 : a > 2090 ? 2 : a > 750 ? 4 : 8;
  const int b = analogRead(BTN_ADC2);
  if (b <= 3900) s |= b > 1120 ? 16 : 32;
  if (digitalRead(BTN_POWER) == LOW) s |= 64;
  return s;
}

void avisar(const char* linea) {
  Serial.println(linea);
  if (cliente && cliente.connected()) cliente.println(linea);
}

void revisarBotones() {
  static uint8_t ultimo = 0, estable = 0;
  static uint32_t cambio = 0;
  const uint8_t s = leerBotones();
  if (s != ultimo) {
    ultimo = s;
    cambio = millis();
  } else if (s != estable && millis() - cambio > 30) {
    const uint8_t nuevos = s & ~estable;
    estable = s;
    char linea[24];
    for (int i = 0; i < 7; i++)
      if (nuevos & (1 << i)) {
        snprintf(linea, sizeof(linea), "BTN %s", NOMBRES[i]);
        avisar(linea);
      }
  }
}

// ------------------------------------------------------------------ pantalla
void mostrarFija(const uint8_t* img) {
  memcpy(display.getFrameBuffer(), img, EInkDisplay::BUFFER_SIZE);
  display.displayBuffer(EInkDisplay::HALF_REFRESH);
}

// Recibe una imagen por el canal dado (USB o TCP), ya leido "X4IM".
void recibirImagen(Stream& s, bool confirmar) {
  s.println("GO");
  uint8_t* fb = display.getFrameBuffer();
  const size_t total = EInkDisplay::BUFFER_SIZE;
  size_t got = 0, confirmado = 0;
  uint32_t last = millis();
  while (got < total && millis() - last < 3000) {
    const int n = s.available();
    if (n > 0) {
      got += s.readBytes(fb + got, min((size_t)n, total - got));
      last = millis();
      if (confirmar && (got - confirmado >= 1024 || got == total)) {
        confirmado = got;
        s.println("K");
      }
    } else {
      delay(1);
    }
  }
  if (got != total) {
    s.printf("ERR %u\n", (unsigned)got);
    return;
  }
  // refresco rapido, con una limpieza cada 20 cuadros contra el ghosting
  static uint8_t cuadros = 0;
  display.displayBuffer(cuadros == 0 ? EInkDisplay::HALF_REFRESH : EInkDisplay::FAST_REFRESH);
  cuadros = (cuadros + 1) % 20;
  s.println("OK");
}

bool guardarCredenciales(const String& ssid, const String& pass);

String leerLinea(Stream& s, uint32_t espera) {
  String r;
  const uint32_t fin = millis() + espera;
  while (millis() < fin) {
    if (!s.available()) {
      delay(1);
      continue;
    }
    const char c = s.read();
    if (c == '\n') return r;
    if (c != '\r') r += c;
  }
  return r;
}

// "X4WF\n<red>\n<clave>\n" (solo USB): guarda el Wi-Fi enviado por la pagina web.
void recibirWifi(Stream& s) {
  leerLinea(s, 500);  // resto de la linea del comando
  const String ssid = leerLinea(s, 5000);
  const String pass = leerLinea(s, 5000);
  if (ssid.isEmpty() || ssid.length() > 32 || pass.length() > 64) {
    s.println("WFERR");
    return;
  }
  if (!guardarCredenciales(ssid, pass)) {
    s.println("WFERR");
    return;
  }
  s.println("WFOK");
  s.flush();
  delay(300);
  ESP.restart();
}

// Busca "X4IM" (imagen) o "X4WF" (Wi-Fi) en el canal.
void atender(Stream& s, uint32_t& ventana, bool usb) {
  while (s.available()) {
    ventana = (ventana << 8) | (uint8_t)s.read();
    if (ventana == 0x5834494D) {  // "X4IM"
      ventana = 0;
      recibirImagen(s, usb);
      return;
    }
    if (usb && ventana == 0x58345746) {  // "X4WF"
      ventana = 0;
      recibirWifi(s);
      return;
    }
  }
}

// ------------------------------------------------------------------ Wi-Fi
String escapar(const String& t) {
  String r;
  for (char c : t) {
    if (c == '<') r += "&lt;";
    else if (c == '>') r += "&gt;";
    else if (c == '&') r += "&amp;";
    else if (c == '"') r += "&quot;";
    else r += c;
  }
  return r;
}

void paginaConfig() {
  const int n = WiFi.scanNetworks();
  String html =
      "<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
      "<title>X4 Monitor</title><style>body{font-family:system-ui;max-width:420px;margin:2em auto;"
      "padding:0 1em}select,input,button{width:100%;font-size:1.1em;padding:.6em;margin:.4em 0;"
      "box-sizing:border-box}button{background:#000;color:#fff;border:0;border-radius:8px}</style>"
      "<h2>Wi-Fi del X4</h2><form method=post action=/guardar><label>Red</label><select name=s>";
  for (int i = 0; i < n; i++) {
    const String ssid = escapar(WiFi.SSID(i));
    html += "<option value=\"" + ssid + "\">" + ssid + " (" + String(WiFi.RSSI(i)) + " dBm)</option>";
  }
  html += "</select><label>O escribe el nombre</label><input name=o placeholder='opcional'>"
          "<label>Clave</label><input name=p type=password><button>Guardar y conectar</button></form>";
  web.send(200, "text/html", html);
}

void guardarConfig() {
  String ssid = web.arg("o");
  if (ssid.isEmpty()) ssid = web.arg("s");
  const bool ok = guardarCredenciales(ssid, web.arg("p"));
  Serial.printf("GUARDAR ssid=%s ok=%d\n", ssid.c_str(), ok);
  if (!ok) {
    web.send(500, "text/html",
             "<meta charset=utf-8><h2>No se pudo guardar</h2><p>Fallo la escritura en el X4. "
             "Avisa en el computador.</p>");
    return;
  }
  web.send(200, "text/html",
           "<meta charset=utf-8><h2>Guardado.</h2><p>El X4 se reinicia y se conecta a "
           + escapar(ssid) + ".</p>");
  delay(1500);
  ESP.restart();
}

void iniciarConfig() {
  modoConfig = true;
  WiFi.mode(WIFI_AP_STA);
  WiFi.softAP("X4-Monitor");
  web.on("/", paginaConfig);
  web.on("/guardar", HTTP_POST, guardarConfig);
  web.onNotFound(paginaConfig);
  web.begin();
  mostrarFija(PANTALLA_CONFIGURAR);
}

bool conectarWifi() {
  Credenciales cred;
  if (!leerCredenciales(cred)) {
    Serial.println("WIFI sin credenciales guardadas");
    return false;
  }
  const String ssid = cred.ssid;
  mostrarFija(PANTALLA_CONECTANDO);
  WiFi.mode(WIFI_STA);
  WiFi.setHostname(NOMBRE_RED);
  WiFi.begin(cred.ssid, cred.pass);
  const uint32_t inicio = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - inicio < 20000) {
    delay(200);

    revisarBotones();
  }
  if (WiFi.status() != WL_CONNECTED) {
    Serial.printf("WIFI FALLO estado=%d red=%s\n", (int)WiFi.status(), ssid.c_str());
    const int n = WiFi.scanNetworks();
    for (int i = 0; i < n; i++)
      Serial.printf("RED %s canal=%d rssi=%d\n", WiFi.SSID(i).c_str(), WiFi.channel(i), WiFi.RSSI(i));
    return false;
  }
  WiFi.setSleep(false);  // respuesta rapida a botones (gasta mas bateria)
  MDNS.begin(NOMBRE_RED);
  MDNS.addService("x4monitor", "tcp", PUERTO);
  servidor.begin();
  servidor.setNoDelay(true);
  Serial.printf("WIFI %s\n", WiFi.localIP().toString().c_str());
  mostrarFija(PANTALLA_ESPERANDO);
  return true;
}

// ------------------------------------------------------------------ main
void setup() {
  pinMode(SD_CS, OUTPUT);
  digitalWrite(SD_CS, HIGH);
  Serial.setRxBufferSize(4096);
  Serial.begin(115200);
  display.begin();
  pinMode(BTN_ADC1, INPUT);
  pinMode(BTN_ADC2, INPUT);
  pinMode(BTN_POWER, INPUT_PULLUP);
  analogSetAttenuation(ADC_11db);

  // mantener ATRAS 2 s al encender: olvidar el Wi-Fi
  delay(50);
  uint32_t inicio = millis();
  bool atras = true;
  while (millis() - inicio < 2000) {
    if (leerBotones() != 1) {
      atras = false;
      break;
    }
    delay(20);
  }
  if (atras) {
    Serial.println("WIFI olvidado (ATRAS al encender)");
    borrarCredenciales();
  }
  if (!conectarWifi()) iniciarConfig();
}

void loop() {
  static uint32_t avanceUsb = 0, avanceTcp = 0;
  revisarBotones();
  if (modoConfig) web.handleClient();

  if (servidor) {
    WiFiClient nuevo = servidor.available();
    if (nuevo) {  // un solo computador a la vez: el nuevo reemplaza al anterior
      if (cliente) cliente.stop();
      cliente = nuevo;
      cliente.setNoDelay(true);
      avanceTcp = 0;
    }
  }
  atender(Serial, avanceUsb, true);  // USB: confirmar cada bloque
  if (cliente && cliente.connected()) atender(cliente, avanceTcp, false);  // TCP ya confirma
  delay(2);
}
