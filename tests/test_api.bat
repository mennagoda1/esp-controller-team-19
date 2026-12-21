@echo off
echo ===== TEST 1: GET /api/status (expect 200) =====
curl -i http://192.168.4.1/api/status
echo.
echo ===== TEST 2: LED ON (expect 200) =====
curl -i -X POST -H "Content-Type: application/json" -d "{\"state\":\"on\"}" http://192.168.4.1/api/led
echo.
timeout /t 2 >nul
echo ===== TEST 3: LED OFF (expect 200) =====
curl -i -X POST -H "Content-Type: application/json" -d "{\"state\":\"off\"}" http://192.168.4.1/api/led
echo.
echo ===== TEST 4: bad body (expect 400) =====
curl -i -X POST -H "Content-Type: application/json" -d "hello" http://192.168.4.1/api/led
echo.
echo ===== TEST 5: unknown path (expect 404) =====
curl -i http://192.168.4.1/nothing-here
echo.
echo ===== TEST 6: GET /api/clients (expect 200) =====
curl -i http://192.168.4.1/api/clients
echo.
pause
