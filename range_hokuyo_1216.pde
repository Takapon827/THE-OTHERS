import oscP5.*;
import netP5.*;
import java.util.*;

OscP5 oscP5;

final int OSC_IN_PORT = 9000;

final float OUTPUT_W = 1920;
final float OUTPUT_H = 1080;

final int TIMEOUT_MS = 300;
final float SMOOTH = 0.18;

final boolean INVERT_UD = false;

final boolean SEND_TO_MAX = true;
final String MAX_HOST = "127.0.0.1";
final int MAX_PORT = 9010;
NetAddress maxAddr;

final String ADDR_BIAS = "/bias";
final String ADDR_CENTROID = "/centroid";
final String ADDR_TOUCHES = "/touches";

final boolean FORWARD_TOUCHES = true;

class Zone {
  boolean defined = false;
  float x1, y1, x2, y2;

  void set(float ax, float ay, float bx, float by) {
    x1 = ax; y1 = ay; x2 = bx; y2 = by;
    defined = true;
  }

  float left()   { return min(x1, x2); }
  float right()  { return max(x1, x2); }
  float top()    { return min(y1, y2); }
  float bottom() { return max(y1, y2); }

  boolean contains(float x, float y) {
    if (!defined) return false;
    return x >= left() && x <= right() && y >= top() && y <= bottom();
  }
}

Zone[] zones = { new Zone(), new Zone(), new Zone(), new Zone() };
int activeZone = 0;
boolean excludeEnabled = true;

boolean marking = false;
PVector markA = new PVector();
final String ZONE_FILE = "zones.json";

final Object lock = new Object();

ArrayList<PVector> points = new ArrayList<PVector>();
ArrayList<PVector> pointsBack = new ArrayList<PVector>();

PVector centroid = new PVector(OUTPUT_W/2, OUTPUT_H/2);
float biasLR = 0;
float biasUD = 0;
float lastFrame = 0;

volatile int lastSeenMillis = 0;

float gScale = 1;
float gOx = 0;
float gOy = 0;

void setup() {
  size(1100, 760, P2D);
  oscP5 = new OscP5(this, OSC_IN_PORT);
  if (SEND_TO_MAX) maxAddr = new NetAddress(MAX_HOST, MAX_PORT);

  textSize(14);
  lastSeenMillis = millis();
}

void draw() {
  background(15);

  updateViewTransform();

  if (millis() - lastSeenMillis > TIMEOUT_MS) {
    synchronized(lock) {
      points.clear();
      centroid.set(OUTPUT_W/2, OUTPUT_H/2);
      biasLR = lerp(biasLR, 0, SMOOTH);
      biasUD = lerp(biasUD, 0, SMOOTH);
    }
  }

  ArrayList<PVector> snapPts;
  PVector snapCentroid = new PVector();
  float snapLR, snapUD, snapFrame;

  synchronized(lock) {
    snapPts = new ArrayList<PVector>(points);
    snapCentroid.set(centroid);
    snapLR = biasLR;
    snapUD = biasUD;
    snapFrame = lastFrame;
  }

  noFill();
  stroke(80);
  rect(gOx, gOy, OUTPUT_W*gScale, OUTPUT_H*gScale);

  stroke(50);
  line(gOx + (OUTPUT_W*gScale)/2, gOy, gOx + (OUTPUT_W*gScale)/2, gOy + OUTPUT_H*gScale);
  line(gOx, gOy + (OUTPUT_H*gScale)/2, gOx + OUTPUT_W*gScale, gOy + (OUTPUT_H*gScale)/2);

  noFill();
  for (int i = 0; i < 4; i++) {
    if (!zones[i].defined) continue;
    stroke(i == activeZone ? 255 : 120);
    rect(gOx + zones[i].left()*gScale, gOy + zones[i].top()*gScale,
         (zones[i].right()-zones[i].left())*gScale,
         (zones[i].bottom()-zones[i].top())*gScale);
  }

  if (marking) {
    float rx = (mouseX - gOx) / gScale;
    float ry = (mouseY - gOy) / gScale;
    rx = constrain(rx, 0, OUTPUT_W);
    ry = constrain(ry, 0, OUTPUT_H);

    stroke(200);
    rect(gOx + min(markA.x, rx)*gScale, gOy + min(markA.y, ry)*gScale,
         abs(rx - markA.x)*gScale, abs(ry - markA.y)*gScale);
  }

  noStroke();
  fill(230);
  for (PVector p : snapPts) {
    circle(gOx + p.x * gScale, gOy + p.y * gScale, 10);
  }

  fill(255);
  circle(gOx + snapCentroid.x * gScale, gOy + snapCentroid.y * gScale, 14);

  float pad = 30;
  drawBiasHUD(pad, height - 100, width - pad*2, snapLR, snapUD);

  fill(220);
  text(
    "zone=" + (activeZone+1)
    + "  exclude=" + (excludeEnabled ? "ON" : "OFF")
    + "  sendMax=" + (SEND_TO_MAX ? (MAX_HOST + ":" + MAX_PORT) : "OFF")
    + "  points=" + snapPts.size()
    + "  frame=" + nf(snapFrame, 0, 0)
    + "  LR=" + nf(snapLR, 1, 3)
    + "  UD=" + nf(snapUD, 1, 3),
    pad, height - 10
  );
}

void updateViewTransform() {
  float pad = 30;
  float hudH = 110;
  float viewW = width - pad*2;
  float viewH = height - pad*2 - hudH;

  gScale = min(viewW / OUTPUT_W, viewH / OUTPUT_H);
  gOx = pad + (viewW - OUTPUT_W*gScale)/2;
  gOy = pad + (viewH - OUTPUT_H*gScale)/2;
}

void drawBiasHUD(float x, float y, float w, float lr, float ud) {
  float barW = w;

  fill(220);
  text("LR  (-1 left .. +1 right)", x, y + 12);
  stroke(90);
  line(x, y + 30, x + barW, y + 30);
  noStroke();
  fill(255);
  circle(x + (lr*0.5 + 0.5) * barW, y + 30, 12);

  fill(220);
  text("UD  (-1 up .. +1 down)", x, y + 62);
  stroke(90);
  line(x, y + 80, x + barW, y + 80);
  noStroke();
  fill(255);
  circle(x + (ud*0.5 + 0.5) * barW, y + 80, 12);
}

void mousePressed() {
  float rx = (mouseX - gOx) / gScale;
  float ry = (mouseY - gOy) / gScale;

  if (rx < 0 || rx > OUTPUT_W || ry < 0 || ry > OUTPUT_H) return;

  if (!marking) {
    markA.set(rx, ry);
    marking = true;
  } else {
    zones[activeZone].set(markA.x, markA.y, rx, ry);
    marking = false;
  }
}

void keyPressed() {
  if (key >= '1' && key <= '4') {
    activeZone = (int)(key - '1');
  } else if (key == 'e' || key == 'E') {
    excludeEnabled = !excludeEnabled;
  } else if (key == 'c' || key == 'C') {
    zones[activeZone].defined = false;
  } else if (key == 's' || key == 'S') {
    saveZones();
  } else if (key == 'l' || key == 'L') {
    loadZones();
  }
}

void saveZones() {
  JSONObject root = new JSONObject();
  JSONArray arr = new JSONArray();
  for (int i = 0; i < 4; i++) {
    JSONObject z = new JSONObject();
    z.setBoolean("defined", zones[i].defined);
    z.setFloat("x1", zones[i].x1);
    z.setFloat("y1", zones[i].y1);
    z.setFloat("x2", zones[i].x2);
    z.setFloat("y2", zones[i].y2);
    arr.append(z);
  }
  root.setJSONArray("zones", arr);
  saveJSONObject(root, ZONE_FILE);
}

void loadZones() {
  JSONObject root = loadJSONObject(ZONE_FILE);
  if (root == null) return;
  JSONArray arr = root.getJSONArray("zones");
  if (arr == null) return;

  for (int i = 0; i < min(4, arr.size()); i++) {
    JSONObject z = arr.getJSONObject(i);
    zones[i].defined = z.getBoolean("defined");
    zones[i].x1 = z.getFloat("x1");
    zones[i].y1 = z.getFloat("y1");
    zones[i].x2 = z.getFloat("x2");
    zones[i].y2 = z.getFloat("y2");
  }
}

void oscEvent(OscMessage m) {
  if (!m.checkAddrPattern("/touches")) return;

  int n = m.arguments().length;
  if (n < 3) return;

  lastSeenMillis = millis();

  float frame = getAsFloatByTypetag(m, 0);

  pointsBack.clear();
  for (int i = 1; i + 1 < n; i += 2) {
    float x = getAsFloatByTypetag(m, i);
    float y = getAsFloatByTypetag(m, i + 1);
    if (Float.isNaN(x) || Float.isNaN(y)) continue;

    if (excludeEnabled) {
      boolean inside = false;
      for (int zi = 0; zi < 4; zi++) {
        if (zones[zi].contains(x, y)) { inside = true; break; }
      }
      if (inside) continue;
    }

    pointsBack.add(new PVector(x, y));
  }

  float curLR, curUD;
  synchronized(lock) { curLR = biasLR; curUD = biasUD; }

  PVector newCentroid = new PVector(OUTPUT_W/2, OUTPUT_H/2);
  float newLR, newUD;

  if (pointsBack.size() > 0) {
    float sx = 0, sy = 0;
    for (PVector p : pointsBack) { sx += p.x; sy += p.y; }
    newCentroid.set(sx / pointsBack.size(), sy / pointsBack.size());

    float meanX01 = newCentroid.x / OUTPUT_W;
    float meanY01 = newCentroid.y / OUTPUT_H;

    float targetLR = constrain((meanX01 - 0.5) * 2.0, -1, 1);
    float targetUD = constrain((meanY01 - 0.5) * 2.0, -1, 1);

    newLR = lerp(curLR, targetLR, SMOOTH);
    newUD = lerp(curUD, targetUD, SMOOTH);
  } else {
    newLR = lerp(curLR, 0, SMOOTH);
    newUD = lerp(curUD, 0, SMOOTH);
  }

  if (INVERT_UD) newUD *= -1;

  synchronized(lock) {
    points.clear();
    points.addAll(pointsBack);
    centroid.set(newCentroid);
    biasLR = newLR;
    biasUD = newUD;
    lastFrame = frame;
  }

  if (SEND_TO_MAX) {
    OscMessage ob = new OscMessage(ADDR_BIAS);
    ob.add(newLR);
    ob.add(newUD);
    ob.add(pointsBack.size());
    ob.add(frame);
    oscP5.send(ob, maxAddr);

    OscMessage oc = new OscMessage(ADDR_CENTROID);
    oc.add(newCentroid.x);
    oc.add(newCentroid.y);
    oc.add(frame);
    oscP5.send(oc, maxAddr);

    if (FORWARD_TOUCHES) {
      OscMessage ot = new OscMessage(ADDR_TOUCHES);
      ot.add(frame);
      for (PVector p : pointsBack) {
        ot.add(p.x);
        ot.add(p.y);
      }
      oscP5.send(ot, maxAddr);
    }
  }
}

float getAsFloatByTypetag(OscMessage m, int idx) {
  String tt = m.typetag();
  int offset = (tt != null && tt.length() > 0 && tt.charAt(0) == ',') ? 1 : 0;

  char t = 'f';
  if (tt != null && idx + offset < tt.length()) t = tt.charAt(idx + offset);

  try {
    if (t == 'i') return (float)m.get(idx).intValue();
    if (t == 'f') return m.get(idx).floatValue();
    if (t == 's') return float(m.get(idx).stringValue());
    return m.get(idx).floatValue();
  } catch (Exception e) {
    return 0;
  }
}
