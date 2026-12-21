# main.py - ESP Controller (CSEN B403 Introduction to Communication Networks)
#
# ESP32 = Wi-Fi access point (WPA2 + DHCP) + our own TCP/HTTP server on port 80.
# Phones open http://192.168.4.1/ and get a dashboard that switches the LED and
# shows the touch counter. Only MAC addresses on the allow-list are let in.

import network
import socket
import select
import json
import time
from machine import Pin, TouchPad
import config

# ------------------------------------------------------------------ hardware
led = Pin(config.LED_PIN, Pin.OUT)
led.value(0)
touch = TouchPad(Pin(config.TOUCH_PIN))

touches = 0            # number of touches since boot
_touch_base = 1        # reading with nobody touching (measured at boot)
_is_touched = False    # True while the finger is on the wire
_last_sample = 0


def calibrate_touch():
    """Measure the untouched reading: average of 20 samples."""
    global _touch_base
    total = 0
    for _ in range(20):
        total += touch.read()
        time.sleep_ms(20)
    _touch_base = max(1, total // 20)
    print("Touch baseline:", _touch_base)


def check_touch():
    """Sample the pin at most every TOUCH_PERIOD_MS. Count one touch per press
    (rising edge), so holding the wire does not keep adding."""
    global touches, _is_touched, _last_sample
    now = time.ticks_ms()
    if time.ticks_diff(now, _last_sample) < config.TOUCH_PERIOD_MS:
        return
    _last_sample = now
    try:
        value = touch.read()
    except ValueError:
        return
    change = abs(value - _touch_base) / _touch_base
    if not _is_touched and change > config.TOUCH_THRESHOLD:
        _is_touched = True
        touches += 1
        print("Touch", touches, "(reading %d)" % value)
    elif _is_touched and change < config.TOUCH_THRESHOLD / 2:   # hysteresis
        _is_touched = False


# ------------------------------------------------------------------ allow-list
ALLOW_FILE = "allowed.json"     # MACs added at run time (e.g. the TA's phone)


def load_allowed():
    macs = set(m.lower() for m in config.ALLOWED_MACS)
    try:
        with open(ALLOW_FILE) as f:
            macs.update(json.load(f))
    except (OSError, ValueError):
        pass
    return macs


def save_allowed():
    with open(ALLOW_FILE, "w") as f:
        json.dump(list(allowed), f)


allowed = load_allowed()


def valid_mac(mac):
    parts = mac.split(":")
    if len(parts) != 6:
        return False
    for p in parts:
        if len(p) != 2:
            return False
        try:
            int(p, 16)
        except ValueError:
            return False
    return True


# ------------------------------------------------------------------ Wi-Fi AP
ap = network.WLAN(getattr(network.WLAN, "IF_AP", getattr(network, "AP_IF", 1)))


def start_ap():
    ap.active(True)
    wpa2 = getattr(network, "AUTH_WPA2_PSK", 3)
    try:
        ap.config(ssid=config.SSID, key=config.PASSWORD, security=wpa2, max_clients=6)
    except (TypeError, ValueError, OSError):          # older keyword names
        ap.config(essid=config.SSID, password=config.PASSWORD, authmode=wpa2, max_clients=6)
    while not ap.active():
        time.sleep_ms(100)
    print("Access point", config.SSID, "running at", ap.ifconfig()[0])


def fmt_mac(b):
    return ":".join("%02x" % x for x in b)


def stations():
    """List of (mac, ip) for every connected device, built from the AP's
    station table. MicroPython >= 1.29 gives the IP next to the MAC; the exact
    entry format differs between versions, so we look at every field."""
    result = []
    try:
        table = ap.status("stations")
    except Exception:
        return result
    for entry in table:
        fields = entry if isinstance(entry, (tuple, list)) else (entry,)
        mac = ip = None
        for x in fields:
            if isinstance(x, (bytes, bytearray)) and len(x) == 6:
                mac = fmt_mac(x)
            elif isinstance(x, (bytes, bytearray)) and len(x) == 4:
                ip = ".".join(str(b) for b in x)
            elif isinstance(x, str) and x.count(".") == 3:
                ip = x
        result.append((mac, ip))
    return result


def mac_for_ip(ip):
    for mac, sip in stations():
        if sip == ip:
            return mac
    return None          # unknown -> the request is refused


# ------------------------------------------------------------------ HTTP helpers
REASONS = {200: "OK", 400: "Bad Request", 403: "Forbidden", 404: "Not Found"}


def send_response(conn, status, body, ctype="application/json"):
    if isinstance(body, str):
        body = body.encode()
    head = ("HTTP/1.1 %d %s\r\n"
            "Content-Type: %s\r\n"
            "Content-Length: %d\r\n"
            "Cache-Control: no-store\r\n"
            "Connection: close\r\n\r\n") % (status, REASONS[status], ctype, len(body))
    conn.sendall(head.encode())
    conn.sendall(body)


def recv_chunk(conn, deadline):
    """Wait for data until the deadline, sampling the touch pin meanwhile.
    Returns bytes, b"" if the client closed, or None on timeout/error."""
    while time.ticks_diff(deadline, time.ticks_ms()) > 0:
        try:
            chunk = conn.recv(512)
            return chunk
        except OSError as e:
            if e.args[0] in (11, 110):      # EAGAIN / ETIMEDOUT: nothing yet
                check_touch()
                continue
            return None                     # connection reset etc.
    return None


def read_request(conn):
    """Read one HTTP request. Returns (method, path, body) or None if the
    client disconnected or was too slow."""
    conn.settimeout(0.1)
    deadline = time.ticks_add(time.ticks_ms(), config.CLIENT_TIMEOUT_MS)
    data = b""
    while b"\r\n\r\n" not in data:
        if len(data) > 4096:
            return None
        chunk = recv_chunk(conn, deadline)
        if not chunk:
            return None
        data += chunk
    head, _, body = data.partition(b"\r\n\r\n")
    lines = head.decode().split("\r\n")
    parts = lines[0].split(" ")
    if len(parts) < 2:
        return None
    method, path = parts[0], parts[1].split("?")[0]
    length = 0
    for line in lines[1:]:
        if line.lower().startswith("content-length:"):
            try:
                length = int(line.split(":", 1)[1].strip())
            except ValueError:
                length = 0
    while len(body) < length:
        chunk = recv_chunk(conn, deadline)
        if not chunk:
            return None
        body += chunk
    return method, path, body[:length]


# ------------------------------------------------------------------ routes
def page_403(mac, ip):
    return ("<!DOCTYPE html><html><head><meta name='viewport' content='width=device-width,"
            "initial-scale=1'><title>403 Forbidden</title></head>"
            "<body style='font-family:sans-serif;padding:24px'>"
            "<h1>403 Forbidden</h1><p>This device is not on the allow-list.</p>"
            "<p>Your MAC address: <b>%s</b><br>Your IP address: %s</p>"
            "<p>Ask the team to register this MAC address.</p></body></html>") % (mac or "unknown", ip)


def clients_json():
    return json.dumps([{"mac": m or "unknown", "ip": ip or "unknown",
                        "allowed": m is not None and m in allowed}
                       for m, ip in stations()])


def route(method, path, body):
    """Returns (status, body, content type) for an allowed client."""
    if method == "GET" and path in ("/", "/index.html"):
        with open("index.html") as f:
            return 200, f.read(), "text/html"

    if method == "GET" and path == "/api/status":
        return 200, json.dumps({"led": "on" if led.value() else "off",
                                "touches": touches}), "application/json"

    if method == "POST" and path == "/api/led":
        try:
            state = json.loads(body.decode())["state"]
        except Exception:                       # not JSON / no "state" key
            return 400, '{"error": "body must be JSON like {\\"state\\": \\"on\\"}"}', "application/json"
        if state not in ("on", "off"):
            return 400, '{"error": "state must be on or off"}', "application/json"
        led.value(1 if state == "on" else 0)
        return 200, json.dumps({"led": state}), "application/json"

    if method == "GET" and path == "/api/clients":
        return 200, clients_json(), "application/json"

    # extra endpoint: register a MAC at run time (used for the TA's phone)
    if method == "POST" and path == "/api/allow":
        try:
            mac = json.loads(body.decode())["mac"].lower()
        except Exception:
            return 400, '{"error": "body must be JSON like {\\"mac\\": \\"aa:bb:..\\"}"}', "application/json"
        if not valid_mac(mac):
            return 400, '{"error": "invalid MAC address"}', "application/json"
        allowed.add(mac)
        save_allowed()
        return 200, json.dumps({"allowed": mac}), "application/json"

    return 404, '{"error": "not found"}', "application/json"


def handle(conn, ip):
    req = read_request(conn)
    if req is None:                 # client left or was too slow: just close
        print("DROP", ip, "incomplete request")
        return
    method, path, body = req
    mac = mac_for_ip(ip)
    ok = mac is not None and mac in allowed
    if ok:
        status, out, ctype = route(method, path, body)
    else:
        status = 403
        if mac is None:
            print("  no MAC found for", ip, "- station table:", ap.status("stations"))
        if path.startswith("/api/"):
            out, ctype = json.dumps({"error": "forbidden", "mac": mac or "unknown"}), "application/json"
        else:
            out, ctype = page_403(mac, ip), "text/html"
    send_response(conn, status, out, ctype)
    print("%s %s %s %s %s %d" % ("ALLOW" if ok else "DENY", ip, mac or "unknown",
                                 method, path, status))


# ------------------------------------------------------------------ server loop
def main():
    calibrate_touch()
    start_ap()

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", 80))
    srv.listen(5)                       # queue up to 5 waiting connections
    poller = select.poll()
    poller.register(srv, select.POLLIN)
    print("HTTP server listening on port 80")

    while True:
        check_touch()                   # keep sampling even when idle
        if not poller.poll(50):         # wait max 50 ms for a new connection
            continue
        try:
            conn, addr = srv.accept()
        except OSError:
            continue
        try:
            handle(conn, addr[0])
        except Exception as e:          # one bad client never stops the server
            print("Client error:", addr[0], e)
        finally:
            conn.close()


main()
