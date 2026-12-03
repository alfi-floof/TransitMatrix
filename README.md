# TransitMatrix

### If you have Questions or Ideas contact Fluffy_Nardoragon@mail.de or [TransitMatrix/issues](https://github.com/alfi-floof/TransitMatrix/issues)

TransitMatrix is a real-time public transit departure board built for 64x64 RGB LED matrices powered by a Raspberry Pi. It fetches live departure times, service disruptions, and delays from the HVV GeoFox API and displays them on a 64x64 LED matrix or a PC desktop preview window (Tkinter).

HVV remains the primary source for departure details, urban transit, and service announcements. The DB OpenBoards API enriches long-distance train categories lacking a train number (e.g., `ICE` → `ICE 123`) and supplements rail departures not returned by HVV. This requires a configured DB station EVA number (`DB_STATION_EVA`) and DB API credentials.

<img width="500" alt="Example" src="https://github.com/user-attachments/assets/75806ce8-7b41-4d71-af4d-e9810af08edb" />

## Features

* **Live Departures & Service Disruptions (`getAnnouncements`):**
  * Fetches real-time departures and active HVV announcements for configured (`MONITORED_LINES`) and automatically detected lines.
  * Lines with active disruptions are marked with a red `!` next to the destination.
  * When disruptions are active, the bottom row displays a scrolling red announcement ticker (including a page indicator like `1/2` when multiple announcements are active), adjusting the visible departures from 4 to 3.
* **Dynamic Time, Delay & Status Display:**
  * **On-time departures:** Alternates every 2 seconds between the scheduled departure time (`HH:MM`) and remaining minutes (`X'`).
  * **Delayed departures:** Cycles through the scheduled time (`HH:MM`), delay offset (`+X'` in red or `-X'` in green), estimated departure time in red, and live minutes remaining.
  * **Imminent & Cancelled:** Displays a blinking `NOW` when a vehicle is departing immediately, or alternates between `FÄLLT` and `AUS` in red for cancelled services.
* **Visual Indicators & Animations:**
  * Color-coded transit lines (`S-Bahn`, `U-Bahn`, `AKN`, `Regional`, `SEV`, `FlixTrain`, etc.).
  * Custom pixel-art ring icons for `RING S41` and `RING S42`.
  * Smooth horizontal scrolling for long destination names and line identifiers.
  * Multi-station header support when departures come from more than one station name.
  * Bottom-row reload progress bar indicating time until the next data update (green during normal operation, red on API, network, or configuration errors).
* **Automatic Day/Night Brightness:** Automatically adjusts LED matrix brightness based on `NIGHT_START` and `NIGHT_END` in `config.py`.
* **Dual Display Modes:** Supports both hardware LED output (`LED` mode via `rgbmatrix`) and a borderless desktop preview window (`WINDOW` mode via `tkinter`).

## Required Hardware

* Raspberry Pi (tested on a Pi 4 4GB)
* A 64x64 RGB LED Matrix compatible with the RPi (e.g., [SEENGREAT RGB Matrix P3.0 64x64](https://seengreat.com/wiki/74/rgb-matrix-p3-0-64x64))
  * You can use an Adafruit RGB Matrix Bonnet/HAT or wire the display straight to the GPIO pins of your Pi. **Using a different display or connection method requires adjusting the matrix options in `TransitMatrix.py` (see Step 6).**
* 5V 3A+ power supply (check your panel's specifications)

## Required APIs

* [HVV GeoFox API](https://www.hvv.de/de/fahrplaene/abruf-fahrplaninfos/datenabruf) – Request API access from the HVV API Team at `api@hochbahn.de`.
* [DB OpenBoards API](https://developers.deutschebahn.com/db-api-marketplace/apis/product/open-boards) – Requires a Deutsche Bahn developer account and subscription to OpenBoards.

## Quick Start & Installation

### 1. Clone the Repository
```bash
git clone https://github.com/alfi-floof/TransitMatrix.git
cd TransitMatrix
```

### 2. Install Python Dependencies
```bash
python -m pip install -r requirements.txt
```
*(Note: For `LED` mode on Raspberry Pi, ensure the [`rpi-rgb-led-matrix`](https://github.com/hzeller/rpi-rgb-led-matrix) Python bindings are installed. For `WINDOW` mode, `tkinter` must be available in your Python installation.)*

### 3. Rename `credentials.py.example` to `credentials.py`
* **Linux/macOS:** `mv credentials.py.example credentials.py`
* **Windows CMD:** `ren credentials.py.example credentials.py`
* **Windows PowerShell:** `Rename-Item credentials.py.example credentials.py`

### 4. Add Credentials to `credentials.py`
```python
# HVV GeoFox API
HVV_API_USER = ""
HVV_API_PASSWORD = ""

# DB OpenBoards API
DB_OPENBOARDS_CLIENT_ID = ""
DB_OPENBOARDS_API_KEY = ""
```

### 5. Configure Station & Settings in `config.py`
Adjust `config.py` to match your station, display mode, and preferences:

* **HVV Station:** Set `STATION_ID` and/or `STATION_NAME` for HVV departure queries.
* **Display Mode:** Set `DISPLAY_MODE = "LED"` for the Raspberry Pi matrix or `DISPLAY_MODE = "WINDOW"` for the desktop preview window.
* **DB Station EVA Number(s):** Set `DB_STATION_EVA` in `config.py` to one EVA number as a string, or to a list when the station has multiple EVAs:
  ```python
  DB_STATION_EVA = "8002549"
  # DB_STATION_EVA = ["8002549", "8002550"]
  ```
  *OpenBoards accepts EVA numbers rather than searching by station name. Configure only EVAs belonging to the same station; when several are configured, TransitMatrix queries each EVA separately and merges the results, avoiding OpenBoards' multi-EVA request restriction.*
* **Announcements, Intervals & Brightness:** Configure `MONITORED_LINES`, `DATA_UPDATE`, `DB_CACHE_TIME`, and `DAY_BRIGHTNESS` / `NIGHT_BRIGHTNESS`.

### 6. Setup the LED Matrix
Depending on your LED matrix, you may need to adjust these settings in `TransitMatrix.py` (`init_led()`). Keep in mind the layout is designed for 64x64 matrix displays—if you use a different resolution, adjust `WIDTH` and `HEIGHT` in `config.py` as well as the drawing layout:
```python
options.rows = 64
options.cols = 64
options.chain_length = 1
options.parallel = 1

options.hardware_mapping = "regular"
options.gpio_slowdown = 3
```

### 7. Launch TransitMatrix
Make sure you have adjusted `config.py` to your liking, then start the application. Keep in mind that `LED` mode requires root access (`sudo`) for GPIO access:

* **Desktop Preview (`WINDOW` mode):**
  ```bash
  python TransitMatrix.py
  ```
* **Raspberry Pi LED Matrix (`LED` mode):**
  ```bash
  sudo python TransitMatrix.py
  ```

## Questions, Feedback & Issues
Have a feature idea, feedback, or found a bug?
* Open an Issue: [TransitMatrix/issues](https://github.com/alfi-floof/TransitMatrix/issues)
* Send an E-Mail: Fluffy_Nardoragon@mail.de
