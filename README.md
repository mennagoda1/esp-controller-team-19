# ESP Controller – CSEN B403 Team NN

ESP32 that runs its own WPA2 Wi-Fi network (`CN-TeamNN`) and a web server on port 80.
Registered phones open `http://192.168.4.1/`, switch the built-in LED on/off and see a
live counter of touches on GPIO 4.

Team: Member 1 · Member 2 · Member 3

## Repository layout
```
src/main.py      Wi-Fi AP, touch counting, TCP server, HTTP parser, API, access control
src/config.py    team number, SSID, password, MAC allow-list, pins, thresholds
src/index.html   dashboard (HTML/CSS/JS) served by the ESP32
README.md        this design document
```

## Setup steps
1. Flash MicroPython 1.29.0 or newer on the ESP32 (Thonny → Tools → Options → Interpreter →
   "MicroPython (ESP32)" → Install or update MicroPython). Check with `import os; os.uname()`.
2. Plug a jumper wire into GPIO 4 (a piece of aluminium foil on the free end helps).
3. Edit `src/config.py`: team number, password (8+ characters), allowed MAC addresses.
4. Upload `main.py`, `config.py` and `index.html` to the root of the board and press reset.
5. On each phone, turn off the private/random Wi-Fi address for this network, join
   `CN-TeamNN` and open `http://192.168.4.1/`.
6. A new device gets the 403 page with its MAC. Add that MAC to `config.py`, or press
   **Allow** next to it in the dashboard's device list (`POST /api/allow`).

## API
| Request | Reply |
|---|---|
| `GET /api/status` | 200 `{"led": "on"/"off", "touches": n}` |
| `POST /api/led` `{"state":"on"/"off"}` | 200 `{"led": "on"}`; 400 if not JSON or unknown state |
| `GET /api/clients` | 200 `[{"mac", "ip", "allowed"}, ...]` |
| `POST /api/allow` `{"mac":"aa:bb:.."}` | 200 `{"allowed": mac}` (extra endpoint) |
| anything else | 404 |
| any request from a device not on the allow-list | 403 |

## Design decisions, layer by layer

**Wi-Fi and WPA2 (link layer).** The ESP32 runs in access-point mode with WPA2-PSK, so it needs
no router or internet. All traffic between phone and ESP32 is encrypted with a key derived from
the shared password. `max_clients` is set to 6 (2 phones, a laptop, the TA's devices).

**IP and DHCP (network layer).** The ESP32 is the gateway at 192.168.4.1 and its built-in DHCP
server gives each device an address in 192.168.4.x. The AP's station table links each
connected device's MAC to its IP (MicroPython ≥ 1.29), which is how we find who sent a request.

**TCP and the server loop (transport layer).** We open a TCP socket on port 80 with
`socket`, `bind`, `listen(5)` and `accept`. It is an iterative server: one `while True` loop
uses `select.poll()` with a 50 ms timeout, so between connections it keeps sampling the touch
pin. Each connection is read with a 100 ms socket timeout and a 3 s total deadline, answered
and closed (`Connection: close`). Several phones are served "at the same time" because every
request takes only a few milliseconds and waiting connections are queued by `listen(5)`.
If a client disconnects or stops in the middle of a request, `recv` returns empty or the deadline
passes, we drop that connection, and every error is caught in a `try/except` so the loop never stops.

**HTTP and the JSON API (application layer).** We parse the request line (method, path), the
headers (`Content-Length`) and the body ourselves. Replies are HTTP/1.1 with `Content-Type`,
`Content-Length` and the right status code: 200, 400 (body not JSON or unknown state),
403 (not allowed), 404 (any other path or method). The dashboard polls `GET /api/status` every
300 ms, so a change made from one phone (or a touch) shows on all phones within about 0.3–0.5 s.
We chose polling over WebSockets because it is simple and fast enough for the 2 s requirement.

## MAC-based access control
For every request we take the client IP from `accept()`, look it up in the AP station table to get
its MAC, and check it against the allow-list (`config.py` + `allowed.json` for MACs added at run
time). If the MAC is not on the list, or no MAC is found for that IP, the reply is 403: an HTML page
showing the device's MAC for normal pages, JSON for `/api/...`. Each request is logged on the
serial console: `ALLOW/DENY ip mac method path status`.

Limitations:
1. **MAC spoofing:** a MAC address is not secret. Any device can copy an allowed MAC and get in.
2. **MACs are sent in clear:** MAC addresses travel unencrypted in Wi-Fi frame headers, so anyone
   nearby can sniff an allowed one, even without knowing the WPA2 password.
3. **Random/private MAC addresses:** phones change their MAC by default, so a registered phone
   can be locked out until the setting is turned off.
4. **It identifies a device, not a person:** anyone holding an allowed phone is let in; there is no
   password or user login on the HTTP level, and HTTP itself is not encrypted (no HTTPS).
5. **IP-to-MAC trust:** if a device takes another device's IP, the server could mix them up.

## Performance metrics
Each value is the average of 10 measurements.

**Latency – round-trip time of `GET /api/status` from a phone** (dashboard "Measure 10 times"):

| Position | Average RTT |
|---|---|
| 1 m from the ESP32 | __ ms |
| Far end of the room (~__ m) | __ ms |

Comparison: _write 1–2 sentences, e.g. how much slower the far phone was and why (weaker signal,
lower Wi-Fi rate, retransmissions)._

**Touch delay – touch to counter change on a phone** (filmed at __ fps, frames counted):

| Polling interval | Average delay |
|---|---|
| 300 ms | __ ms |

Comparison: _the delay should be about the touch sampling (≤100 ms) + up to one polling interval
(300 ms) + one RTT. Write whether your number matches that._
