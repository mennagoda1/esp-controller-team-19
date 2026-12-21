# ESP Controller – CSEN B403 Team 9805

ESP32 that runs its own WPA2 Wi-Fi network (`CN-Team9805`) and a web server on port 80.
Registered phones open `http://192.168.4.1/`, switch the built-in LED on/off and see a
live counter of touches on GPIO 4.

Team: Menna Goda (22002666) · Habiba Elshafie (13001524) · Maya Mohamed (22002502)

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
   `CN-Team9805` and open `http://192.168.4.1/`.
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

| Position | 10 runs (ms) | Average RTT |
|---|---|---|
| About 1 m from the ESP32 | 53, 51, 44, 39, 41, 39, 41, 60, 41, 53 | **46.2 ms** |
| Far end of the room | 52, 37, 39, 40, 43, 38, 29, 41, 41, 47 | **40.7 ms** |

Comparison: both positions give a similar round-trip time of about 40–46 ms; the far phone was
even about 5 ms faster. Inside one room the signal is strong at both spots, so the Wi-Fi rate does
not drop and distance has almost no effect. The difference is within the normal run-to-run
variation (29–60 ms), which comes from the phone's Wi-Fi power saving, browser timing and the
ESP32 handling one request at a time. A larger distance or walls would lower the signal strength
and the data rate and cause retransmissions, which would raise the latency.

**Touch delay – touch to counter change on the dashboard.** We filmed the wire and the dashboard
together (29.3 fps, so one frame ≈ 34 ms), touched the wire 10 times and counted the frames from
the finger touching the wire to the number changing.

| Touch | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
|---|---|---|---|---|---|---|---|---|---|---|
| Frames | 5 | 5 | 6 | 13 | 2 | 6 | 4 | 6 | 8 | 4 |
| Delay (ms) | 171 | 171 | 205 | 444 | 68 | 205 | 137 | 205 | 273 | 137 |

**Average touch delay: about 201 ms** (minimum 68 ms, maximum 444 ms; ±34 ms from the frame rate).

Comparison with the polling interval: the delay is made of three parts:
the touch pin is sampled every 100 ms (0–100 ms wait), the dashboard polls `/api/status` every
300 ms (0–300 ms wait), and one round trip takes about 45 ms. So the expected delay is between
about 45 ms and 445 ms, with an average of about 50 + 150 + 45 ≈ 245 ms. Our measured average
(201 ms) and our range (68–444 ms) fit this well. The delay is mainly set by the 300 ms polling
interval; a shorter interval would reduce it but add more requests to the server. All touches
appeared far below the required 2 seconds.


## Testing
Run tests/test_api.bat on a Windows laptop connected to CN-Team9805
(the laptop must be on the allow-list). It runs the six checks from the
evaluation checklist with curl:

| # | Request | Expected |
|---|---|---|
| 1 | GET /api/status | 200 + LED state and touch count |
| 2 | POST /api/led {"state":"on"} | 200, LED turns on |
| 3 | POST /api/led {"state":"off"} | 200, LED turns off |
| 4 | POST /api/led with body "hello" | 400 Bad Request |
| 5 | GET /nothing-here | 404 Not Found |
| 6 | GET /api/clients | 200 + list of devices |

All six tests passed on our board.


## Demo guide
1. Power the ESP32 (USB). The program starts by itself and the network CN-Team9805 appears after a few seconds. Do not touch the wire for 2 seconds while it calibrates.
2. The TA's phone joins CN-Team9805 and opens http://192.168.4.1/. It gets the 403 page showing its MAC address.
3. On a team phone, the TA's phone appears under "Connected devices" with an Allow button. Press Allow.
4. The TA reloads the page and gets the dashboard.
5. Power ON / Power OFF on one phone switches the LED, and every phone shows the new state.
6. Each touch on the wire adds exactly one to the counter on every phone.
7. The TA's laptop is allowed the same way, then runs the curl commands (see Testing).
