# TransitMatrix

<p align="center">
  <img src="https://github.com/user-attachments/assets/75806ce8-7b41-4d71-af4d-e9810af08edb" alt="TransitMatrix Preview" width="500">
</p>

<p align="center">
  <strong>A real-time public transit departure board for 64×64 RGB LED matrices.</strong>
  <br>
  Powered by Raspberry Pi and live transit data from HVV GeoFox API and Deutsche Bahn OpenBoards API.
</p>

<p align="center">
  <a href="https://github.com/alfi-floof/TransitMatrix/issues">Report a Bug</a>
  ·
  <a href="https://github.com/alfi-floof/TransitMatrix/issues">Request a Feature</a>
  ·
  <a href="mailto:Fluffy_Nardoragon@mail.de">Contact</a>
</p>

---

## Overview

**TransitMatrix** is a real-time public transit departure board designed for 64×64 RGB LED matrices powered by a Raspberry Pi.

It retrieves live departure times, delays, and service disruptions and displays them on a physical LED matrix or in a desktop preview window using Tkinter.

### Data Sources

TransitMatrix combines two data sources:

- **HVV GeoFox API** – Primary source for departure information, urban transit, and service announcements.
- **DB OpenBoards API** – Supplements HVV data with additional railway departures and enriches long-distance train categories that lack train numbers (e.g. `ICE` → `ICE 123`).

DB integration is optional and requires a configured DB station EVA number (`DB_STATION_EVA`) and API credentials.

---

## Features

###  Live Departures & Service Disruptions

- Retrieves real-time departures and active HVV announcements for configured (`MONITORED_LINES`) and automatically detected lines.
- Marks affected lines with a red `!` next to their destination.
- Displays active disruption announcements in a scrolling red ticker.
- Supports multiple announcements with page indicators (e.g. `1/2`).
- Automatically adjusts the departure display from four to three visible rows when the announcement ticker is active.

###  Dynamic Time, Delay & Status Display

Departure information dynamically alternates to provide detailed status information:

| Status | Display |
|---|---|
| On time | Alternates between scheduled time (`HH:MM`) and remaining minutes (`X'`). |
| Delayed | Cycles through scheduled time, delay offset, estimated departure time, and remaining minutes. |
| Delay offset | Red `+X'` for delays and green `-X'` for early departures. |
| Imminent | Blinking `NOW` indicator. |
| Cancelled | Alternates between `FÄLLT` and `AUS` in red. |

Additional display optimizations:

- Pixel-accurate right alignment of departure times.
- Adaptive spacing based on the currently displayed time.
- Maximized space for longer transit line names.

### 🎨 Visual Indicators & Animations

- Color-coded transit lines, including S-Bahn, U-Bahn, AKN, Regional, SEV, and FlixTrain.
- Two-color `RS` line identifiers:
  - `R` in U-Bahn blue.
  - `S` in Regional red.
- Custom pixel-art ring icons for `RING S41` and `RING S42`.
- Smooth horizontal scrolling for long destinations and line identifiers.
- Multi-station header support when departures originate from different station names.
- Bottom-row reload progress bar:
  - Green during normal operation.
  - Red when API, network, or configuration errors occur.

###  Automatic Day/Night Brightness

Automatically adjusts LED matrix brightness according to the configured `NIGHT_START` and `NIGHT_END` values in `config.py`.

###  Dual Display Modes

Choose between two display modes:

| Mode | Description |
|---|---|
| `LED` | Physical RGB LED matrix output using `rgbmatrix`. |
| `WINDOW` | Borderless desktop preview window using Tkinter. |

**Windows logging support:**

- Opens a separate console window titled `TransitMatrix - Logs` in `WINDOW` mode.
- Displays debug output and errors without interfering with the departure board.
- Normal debug messages are displayed when `DEBUG` is enabled or the log console is active.
- Actual errors are always printed.
- Logging in LED mode and on non-Windows systems remains unchanged.

---

## Requirements

### Hardware

- Raspberry Pi (tested with Raspberry Pi 4, 4 GB).
- 64×64 RGB LED matrix compatible with Raspberry Pi.

  Example: [SEENGREAT RGB Matrix P3.0 64×64](https://seengreat.com/wiki/74/rgb-matrix-p3-0-64x64)

- 5V 3A+ power supply (check your panel's specifications).
- Adafruit RGB Matrix Bonnet/HAT or direct GPIO connection.

> **Note:** Different displays or connection methods may require adjustments to the matrix configuration in `TransitMatrix.py`. See [Step 6: LED Matrix Configuration](#6-led-matrix-configuration).

### APIs

| API | Purpose | Requirements |
|---|---|---|
| [HVV GeoFox API](https://www.hvv.de/de/fahrplaene/abruf-fahrplaninfos/datenabruf) | Primary departure data and service announcements. | API access from `api@hochbahn.de`. |
| [DB OpenBoards API](https://developers.deutschebahn.com/db-api-marketplace/apis/product/open-boards) | Additional railway departures and train number enrichment. | Deutsche Bahn developer account and OpenBoards subscription. |

---

## Installation

### 1. Clone the Repository

```bash
git clone https://github.com/alfi-floof/TransitMatrix.git
cd TransitMatrix
```

### 2. Install Dependencies

```bash
python -m pip install -r requirements.txt
```

> **Note:** For `LED` mode on Raspberry Pi, make sure the [rpi-rgb-led-matrix](https://github.com/hzeller/rpi-rgb-led-matrix) Python bindings are installed. For `WINDOW` mode, Tkinter must be available in your Python installation.

### 3. Create the Credentials File

Rename `credentials.py.example` to `credentials.py`.

**Linux / macOS**
```bash
mv credentials.py.example credentials.py
```

**Windows CMD**
```cmd
ren credentials.py.example credentials.py
```

**Windows PowerShell**
```powershell
Rename-Item credentials.py.example credentials.py
```

### 4. Configure API Credentials

Open `credentials.py` and enter your API credentials:

```python
# HVV GeoFox API
HVV_API_USER = ""
HVV_API_PASSWORD = ""

# DB OpenBoards API
DB_OPENBOARDS_CLIENT_ID = ""
DB_OPENBOARDS_API_KEY = ""
```

### 5. Configure TransitMatrix

Open `config.py` and adjust the following settings.

**HVV Station**

Configure `STATION_ID` and/or `STATION_NAME` for HVV departure queries.

**Display Mode**

```python
DISPLAY_MODE = "LED"     # Raspberry Pi LED matrix
# DISPLAY_MODE = "WINDOW"  # Desktop preview
```

**DB Station EVA Number(s)**

Configure `DB_STATION_EVA` with one EVA number or a list of EVA numbers:

```python
DB_STATION_EVA = "8002549"

# Multiple EVAs for the same station:
# DB_STATION_EVA = ["8002549", "8002550"]
```

> OpenBoards uses EVA numbers rather than station names. Only configure EVAs belonging to the same station. When multiple EVAs are configured, TransitMatrix queries each one separately and merges the results, avoiding OpenBoards' multi-EVA request restriction.

**Additional Settings**

Adjust the following values according to your preferences:

| Setting | Purpose |
|---|---|
| `MONITORED_LINES` | Lines monitored for service announcements. |
| `DATA_UPDATE` | Departure data update interval. |
| `DB_CACHE_TIME` | DB data cache duration. |
| `DAY_BRIGHTNESS` | LED brightness during the day. |
| `NIGHT_BRIGHTNESS` | LED brightness during the night. |
| `NIGHT_START` / `NIGHT_END` | Night brightness schedule. |
| `DEBUG` | Enables detailed debug logging. |

In Windows `WINDOW` mode, debug output is also displayed in the separate `TransitMatrix - Logs` console window.

### 6. LED Matrix Configuration

Depending on your LED matrix and connection method, you may need to adjust the settings in `TransitMatrix.py`, inside `init_led()`.

Example configuration:

```python
options.rows = 64
options.cols = 64
options.chain_length = 1
options.parallel = 1

options.hardware_mapping = "regular"
options.gpio_slowdown = 3
```

> **Important:** The display layout is designed for 64×64 matrices. Using a different resolution also requires adjusting `WIDTH` and `HEIGHT` in `config.py`, as well as the drawing layout.

### 7. Launch TransitMatrix

Once configuration is complete, start the application.

**Desktop Preview (`WINDOW` mode)**

```bash
python TransitMatrix.py
```

On Windows, a second console window titled `TransitMatrix - Logs` opens for logging and debug output.

**Raspberry Pi LED Matrix (`LED` mode)**

```bash
sudo python TransitMatrix.py
```

> **Note:** LED mode requires root privileges (`sudo`) for GPIO access.

---

## Questions, Feedback & Issues

Have a feature idea, found a bug, or need help setting things up?

- **Issues & Feature Requests:** [GitHub Issues](https://github.com/alfi-floof/TransitMatrix/issues)
- **E-Mail:** [Fluffy_Nardoragon@mail.de](mailto:Fluffy_Nardoragon@mail.de)

Contributions, suggestions, and feedback are welcome!
