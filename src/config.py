# config.py - team settings. Edit this file before uploading to the board.

TEAM = "9805"                      # <-- your team number, e.g. "07"
SSID = "CN-Team" + TEAM          # Wi-Fi name required by the project
PASSWORD = "acceleration-is9.805"       # WPA2 password: at least 8 characters

# MAC addresses allowed to use the dashboard and the API (lower case, with colons).
# Get each phone's MAC from the 403 page or from the DENY line on the serial console.
ALLOWED_MACS = [
     "a4:f9:21:ea:3c:83",   # Mennas phone
    # "aa:bb:cc:dd:ee:02",   # member 2 phone
    # "aa:bb:cc:dd:ee:03",   # member 3 phone / laptop
]

LED_PIN = 2                # built-in LED
TOUCH_PIN = 4              # jumper wire = touch pad
TOUCH_THRESHOLD = 0.30     # count a touch when the reading moves > 30 % from the baseline
TOUCH_PERIOD_MS = 100      # sample the touch pin about 10 times a second
CLIENT_TIMEOUT_MS = 3000   # drop a client that does not finish its request in 3 s 
