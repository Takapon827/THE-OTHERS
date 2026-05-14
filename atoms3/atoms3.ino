#include <WiFi.h>
#include <WiFiUdp.h>
#include <HardwareSerial.h>
#include <math.h>

const char* ssid     = "JCOM_VNIA";
const char* password = "670919360715";
const int   LISTEN_PORT = 9003;

#define CNC_RX_PIN  5
#define CNC_TX_PIN  6
#define CNC_BAUD    115200
HardwareSerial CNC(1);
WiFiUDP udp;

const float X_MIN_MM = 0.0f;
const float X_MAX_MM = 200.0f;
const float Y_MIN_MM = 0.0f;
const float Y_MAX_MM = 200.0f;

const int   FEED_NEAR   = 3000;
const int   FEED_FAR    = 800;
const float DIST_NEAR   = 10.0f;
const float DIST_FAR    = 100.0f;

const float   EPS_MM = 0.20f;
const uint32_t QUERY_INTERVAL_MS = 80;

const bool USE_GRBL_INIT = true;

float last_sent_x = NAN, last_sent_y = NAN;
bool  waiting_ok   = false;
uint32_t last_query_ms = 0;
char  recvBuf[256];

static inline bool is_valid_float(float v){
  return isfinite(v) && !isnan(v);
}

bool parse_xy(char* buf, float& x, float& y) {
  for (int i=0; buf[i]; ++i) {
    if (buf[i] == ',') buf[i] = '.';
    unsigned char c = (unsigned char)buf[i];
    if ((c < 32 || c > 126) && buf[i] != '\n' && buf[i] != '\r' && buf[i] != ' ')
      buf[i] = ' ';
  }
  const char* p = buf;
  while (*p && !((*p >= '0' && *p <= '9') || *p=='-' || *p=='+')) p++;
  if (sscanf(p, "%f %f", &x, &y) == 2) return true;
  if (sscanf(p, "%f,%f", &x, &y) == 2) return true;
  return false;
}

int computeFeedrate(float dist_mm) {
  if (isnan(dist_mm)) return FEED_FAR;
  if (dist_mm <= DIST_NEAR) return FEED_NEAR;
  if (dist_mm >= DIST_FAR)  return FEED_FAR;
  float t = (dist_mm - DIST_NEAR) / (DIST_FAR - DIST_NEAR);
  float f = FEED_NEAR + t * (FEED_FAR - FEED_NEAR);
  if (f < 50) f = 50;
  return (int)f;
}

bool readGrblLine(String &out) {
  static String acc;
  while (CNC.available()) {
    char c = CNC.read();
    if (c == '\n') { out = acc; acc = ""; return true; }
    if (c != '\r') acc += c;
  }
  return false;
}

bool isIdleNow() {
  uint32_t now = millis();
  if (now - last_query_ms < QUERY_INTERVAL_MS) return true;
  last_query_ms = now;

  CNC.print("?\r\n");
  uint32_t t0 = millis();
  while (millis() - t0 < 20) {
    String ln;
    if (readGrblLine(ln)) {
      if (ln.startsWith("<Idle")) return true;
      break;
    }
  }
  return false;
}

void sendGcodeWithAck(const char* g) {
  Serial.print("[TX->GRBL] "); Serial.println(g);
  CNC.print(g); CNC.print("\r\n");
  waiting_ok = true;
}

void pumpGrblRx() {
  String ln;
  while (readGrblLine(ln)) {
    Serial.print("[GRBL] "); Serial.println(ln);
    if (ln == "ok" || ln.startsWith("error:")) {
      waiting_ok = false;
    }
  }
}

void grbl_init() {
  Serial.println("[GRBL] init: set work origin & wake with tiny G0");

  CNC.println("$X");        delay(150);

  CNC.println("G21");       delay(80);
  CNC.println("G90");       delay(80);

  CNC.println("G10 L20 P1 X0 Y0");  delay(120);

  CNC.println("G0 X0.5 Y0.5");      delay(120);
  CNC.println("G0 X0 Y0");          delay(120);

  uint32_t t0 = millis();
  while (millis()-t0 < 400) pumpGrblRx();
}

void setup() {
  Serial.begin(115200);
  delay(300);
  Serial.println("\n=== Atom S3 Lite: UDP(0..1) -> GRBL(G90/G1) [Y inverted] FINAL ===");

  Serial.print("[WiFi] Connecting to "); Serial.println(ssid);
  WiFi.mode(WIFI_STA);
  WiFi.begin(ssid, password);
  int retry=0;
  while (WiFi.status()!=WL_CONNECTED) {
    delay(400); Serial.print(".");
    if (++retry>60){ Serial.println("\n[WiFi] Timeout"); break; }
  }
  if (WiFi.status()==WL_CONNECTED) {
    Serial.print("\n[WiFi] IP: "); Serial.println(WiFi.localIP());
  }

  udp.begin(LISTEN_PORT);
  Serial.print("[UDP] Listen "); Serial.println(LISTEN_PORT);

  CNC.begin(CNC_BAUD, SERIAL_8N1, CNC_RX_PIN, CNC_TX_PIN);
  Serial.println("[UART] GRBL Serial started (G5=RX, G6=TX)");

  unsigned long t0 = millis();
  while (millis()-t0 < 1500) {
    while (CNC.available()) Serial.write(CNC.read());
  }

  if (USE_GRBL_INIT) grbl_init();
}

void loop() {
  int packetSize = udp.parsePacket();
  if (packetSize > 0) {
    int len = udp.read(recvBuf, sizeof(recvBuf)-1);
    if (len > 0) {
      recvBuf[len]='\0';
      Serial.print("\n[UDP] "); Serial.println(recvBuf);

      float xn=0.f, yn=0.f;
      if (!parse_xy(recvBuf, xn, yn)) {
        Serial.println("[DROP] not parsable (expect \"x y\")");
      } else {
        if (xn<0.f) xn=0.f; if (xn>1.f) xn=1.f;
        if (yn<0.f) yn=0.f; if (yn>1.f) yn=1.f;

        float x_mm = X_MIN_MM +      xn  * (X_MAX_MM - X_MIN_MM);
        float y_mm = Y_MIN_MM + (1.f-yn) * (Y_MAX_MM - Y_MIN_MM);

        if (!is_valid_float(x_mm) || !is_valid_float(y_mm)) {
          Serial.println("[ABORT] NaN/Inf detected");
        } else {
          if (is_valid_float(last_sent_x) && is_valid_float(last_sent_y)) {
            if (fabsf(x_mm - last_sent_x) < EPS_MM &&
                fabsf(y_mm - last_sent_y) < EPS_MM) {
              Serial.println("[SKIP] same target within EPS");
              goto AFTER_SEND;
            }
          }

          if (waiting_ok) {
            Serial.println("[SKIP] waiting ok");
            goto AFTER_SEND;
          }
          if (!isIdleNow()) {
            Serial.println("[SKIP] not Idle");
            goto AFTER_SEND;
          }

          float dist = NAN;
          if (is_valid_float(last_sent_x) && is_valid_float(last_sent_y)) {
            float dx = x_mm - last_sent_x;
            float dy = y_mm - last_sent_y;
            dist = sqrtf(dx*dx + dy*dy);
          }
          int feed = computeFeedrate(dist);

          char gcode[80];
          snprintf(gcode, sizeof(gcode), "G90 G1 X%.3f Y%.3f F%d", x_mm, y_mm, feed);

          float _x,_y; int _f;
          if (sscanf(gcode, "G90 G1 X%f Y%f F%d", &_x, &_y, &_f) == 3) {
            sendGcodeWithAck(gcode);
            last_sent_x = x_mm; last_sent_y = y_mm;
          } else {
            Serial.print("[ABORT] malformed gcode: "); Serial.println(gcode);
          }
        }
      }
    }
  }

AFTER_SEND:
  pumpGrblRx();
}