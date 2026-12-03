# TransitMatrix
## README.md
### If you have Questions or Ideas contact Fluffy_Nardoragon@mail.de or [TransitMatrix/issues](https://github.com/alfi-floof/TransitMatrix/issues)

TransitMatrix is a real-time public transit departure board built for 64x64 RGB LED matrices powered by a Raspberry Pi. It fetches live departure times, service disruptions, and delays from the HVV API displaying them on a 64x64 matrix display or a PC desktop preview window. HVV remains the primary source for its departure details and urban transit; DB OpenBoards supplements rail departures HVV does not return and helps match train numbers. This requires a configured DB station EVA number and DB API credentials.

For delayed departures, the display cycles through the scheduled time, delay amount, delayed departure time in red, and live minutes remaining.

<img width="500" alt="Example" src="https://github.com/user-attachments/assets/75806ce8-7b41-4d71-af4d-e9810af08edb" />

### Required Hardware
- Raspberry Pi (I'm using a Pi 4 4GB)
- A LED Matrix compatible with the RPi (I'm using a [SEENGREAT RGB Matrix P3.0 64x64](https://seengreat.com/wiki/74/rgb-matrix-p3-0-64x64))
  - You can use a Adafruit RGB Matrix Bonnet, i wired the Display straight to the GPIO Pins of my Pi. **Using a different display or connection method will require Config Changes, See Step 5!**
- 5V 3A+ power supply (Check your Panel)

### Required APIs 
- [HVV Geofox-API](https://www.hvv.de/de/fahrplaene/abruf-fahrplaninfos/datenabruf) - (You will need to Contact the HVV API Team at api@hochbahn.de)
- [DB OpenBoards API](https://developers.deutschebahn.com/db-api-marketplace/apis/product/open-boards) - (You will need to Create a DB Customer Account)

## Quick Start & Installation

### 1. Clone the Repository
```Bash
git clone https://github.com/alfi-floof/TransitMatrix.git
cd TransitMatrix
```

### 2. Install Python Dependencies
```Bash
python -m pip install -r requirements.txt
```
### 3. Rename ``credentials.py.example`` to ``credentials.py``
- Linux/Unix: ``mv credentials.py.example credentials.py``
- Windows CMD: ``ren credentials.py.example credentials.py``
- Windows Powershell: ``Rename-Item credentials.py.example credentials.py``


### 4. Add Credentials to ``credentials.py``
```python
# HVV GeoFox API
HVV_API_USER = ""
HVV_API_PASSWORD = ""

# DB OpenBoards API
DB_OPENBOARDS_CLIENT_ID = ""
DB_OPENBOARDS_API_KEY = ""
```

Set `DB_STATION_EVA` in `config.py` to one EVA number as a string, or to a list when the station has multiple EVAs:
```python
DB_STATION_EVA = "8002549"
# DB_STATION_EVA = ["8002549", "8002550"]
```
OpenBoards accepts EVA numbers rather than searching by station name. Configure only EVAs belonging to the same station; when several are configured, TransitMatrix queries each EVA separately and merges the results, avoiding OpenBoards' multi-EVA request restriction.

### 5. Setup the LED Matrix
Depending on your LED Matrix you will need to adjust these Settings (keep in mind the Program is currently adjuseted for 64x64 Matrix Displays, if you use a diffrent res, please adjust the code):
```python
    options.rows = 64
    options.cols = 64
    options.chain_length = 1
    options.parallel = 1

    options.hardware_mapping = "regular"
    options.gpio_slowdown = 3
```

### 6. Launch TransitMatrix
To start the display application, make sure you have adjused the ``config.py`` to your liking, then start it. Keep in mind the LED Mode needs root Access for the GPIO.
``python TransitMatrix.py
/
sudo python TransitMatrix.py``


## Questions, Feedback & Issues
Have a feature idea, feedback, or found a bug?
    Open an Issue: [TransitMatrix/issues](https://github.com/alfi-floof/TransitMatrix/issues)
    or send me an E-Mail: Fluffy_Nardoragon@mail.de
