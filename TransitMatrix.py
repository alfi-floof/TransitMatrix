# TransitMatrix.py
# Contact Fluffy_Nardoragon@mail.de or https://github.com/alfi-floof/TransitMatrix/issues
import base64
import ctypes
import functools
import hmac
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
import atexit
import tkinter as tk
import urllib.parse
import urllib.request
import urllib.error
import xml.etree.ElementTree as ET
from pathlib import Path
from ctypes import wintypes
from datetime import datetime, timedelta
from hashlib import sha1

import config
from font import FONT
try:
    import credentials
except ModuleNotFoundError:
    print("=" * 60)
    print("ERROR : credentials.py not found!")
    print("Please rename :")
    print("credentials.py.example to:")
    print("'credentials.py'")
    print("Then enter your API credentials and start TransitMatrix again.")
    print("=" * 60)
    sys.exit('ERROR : credentials.py not found')

try:
    from rgbmatrix import RGBMatrix, RGBMatrixOptions
except ImportError:
    RGBMatrix = None
    RGBMatrixOptions = None

# Flush print output immediately
print = functools.partial(print, flush=True)

def debug_print(*args, **kwargs):
    if config.DEBUG:
        print(*args, **kwargs)


def db_log(message):
    db_diagnostics.append(str(message))
    print(message)


def hvv_log(message):
    hvv_diagnostics.append(str(message))
    print(message)

# ==========================
# Colors
# ==========================

def get_line_color(line_name, destination=""):
    line_name = line_name.upper().strip()
    if "SEV" in f"{line_name} {destination}".upper():
        return config.ColorCode.SEV

    for prefix, color in config.LINE_COLORS.items():
        if line_name.startswith(prefix):
            return color

    return config.ColorCode.DEFAULT


# HEX → RGB for LED Matrix
def hex_to_rgb(hex_color):

    hex_color = hex_color.lstrip("#")

    return tuple(
        int(hex_color[i:i+2],16)
        for i in (0,2,4)
    )

# GLOBAL DATA

bus_data = []

db_train_cache = {}
db_openboards_cache = {}
db_diagnostics = []
hvv_diagnostics = []

db_cache_lock = threading.Lock()

# Announcement line cache
announcement_line_cache = {}
announcement_line_cache_lock = threading.Lock()

station_names = []

show_station_header = False

messages = []
line_announcements = []
data_status = "OK"

scroll_offset = [0,0,0,0,0,0,0]

scroll_wait = [0,0,0,0,0,0,0]

line_scroll_offset = [0,0,0,0,0,0,0]
line_scroll_wait = [0,0,0,0,0,0,0]

time_scroll_offset = [0,0,0,0,0,0,0]

message_scroll_offset = 0
current_message = 0

blink_state = True
time_display_mode = 0
# 0 = planned time | 1 = delay | 2 = estimated departure | 3 = minutes
now_lines = set()

window = None
canvas = None
led_canvas = None
matrix_led = None
has_delay = False
no_departures_blink = True
needs_render = False
current_brightness = None
target_time = None

reload_progress = config.WIDTH
last_update_time = time.time()
last_reload_time = 0
reload_start_time = time.time()
next_reload_pixel_time = time.time()

def get_signature(body):

    key = credentials.HVV_API_PASSWORD.encode("utf-8")

    hashed = hmac.new(
        key,
        body.encode("utf-8"),
        sha1
    )

    return base64.b64encode(
        hashed.digest()
    ).decode("utf-8")

def disable_rounded_corners(tk_window):
    if sys.platform != "win32":
        return

    try:
        # HWND returned by Tk
        tk_hwnd = wintypes.HWND(tk_window.winfo_id())

        # Get the actual top-level window HWND
        GA_ROOT = 2

        user32 = ctypes.windll.user32
        hwnd = user32.GetAncestor(
            tk_hwnd,
            GA_ROOT
        )

        if not hwnd:
            print("Could not get top-level HWND.")
            return

        print(f"Tk HWND:    {hex(tk_hwnd.value)}")
        print(f"Root HWND:  {hex(hwnd)}")

        # Windows 11 DWM settings
        DWMWA_WINDOW_CORNER_PREFERENCE = 33
        DWMWCP_DONOTROUND = 1

        value = wintypes.DWORD(DWMWCP_DONOTROUND)

        dwmapi = ctypes.windll.dwmapi

        dwmapi.DwmSetWindowAttribute.argtypes = [
            wintypes.HWND,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD
        ]

        dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long

        result = dwmapi.DwmSetWindowAttribute(
            wintypes.HWND(hwnd),
            DWMWA_WINDOW_CORNER_PREFERENCE,
            ctypes.byref(value),
            ctypes.sizeof(value)
        )

        if result == 0:
            print("Rounded corners disabled.")
        else:
            print(
                f"DwmSetWindowAttribute failed: "
                f"{result:#010x}"
            )

    except Exception as e:
        print(
            "Could not disable window corners:",
            repr(e)
        )

def cycle_window_title():
    titles = [
        "github.com/alfi-floof/",
        "TransitMatrix",
        "Fluffy_Nardoragon@mail.de",
        "TransitMatrix"
    ]

    current = getattr(window, "_title_index", 0)

    window.title(titles[current])

    window._title_index = (current + 1) % len(titles)

    window.after(2000, cycle_window_title)

def create_window():
    global window
    global canvas
    if config.DISPLAY_MODE != "WINDOW":
        return

    window = tk.Tk()
    try:
        script_dir = os.path.dirname(os.path.abspath(__file__))
    except NameError:
        script_dir = os.path.dirname(os.path.abspath(sys.argv[0])) if sys.argv[0] else os.getcwd()

    icon_path = os.path.join(script_dir, "icon.ico")

    try:
        icon_img = tk.PhotoImage(file=icon_path)
        window.tk.call("wm", "iconphoto", window._w, icon_img)
    except Exception as e:
        try:
            window.iconbitmap(icon_path)
        except Exception:
            pass

    window.title("TransitMatrix")
    window.after(2000, cycle_window_title)
    window.tk.call("tk", "scaling", 1.0)

    canvas = tk.Canvas(
        window,
        width=config.WIDTH * config.SCALE,
        height=config.HEIGHT * config.SCALE,
        bg="black",
        highlightthickness=0,
        bd=0,
    )
    canvas.pack(fill="none", expand=False)
    window.resizable(False, False)
    window.geometry(f"{config.WIDTH * config.SCALE}x{config.HEIGHT * config.SCALE}")

    def start_move(event):
        window._start_x = event.x
        window._start_y = event.y

    def do_move(event):
        deltax = event.x - getattr(window, "_start_x", 0)
        deltay = event.y - getattr(window, "_start_y", 0)
        x = window.winfo_x() + deltax
        y = window.winfo_y() + deltay
        window.geometry(f"+{x}+{y}")

    window.bind("<Button-1>", start_move)
    window.bind("<B1-Motion>", do_move)
    canvas.bind("<Button-1>", start_move)
    canvas.bind("<B1-Motion>", do_move)
    window.update_idletasks()
    disable_rounded_corners(window)
    window.update()

    def start_move(event):
        window._start_x = event.x
        window._start_y = event.y

    def do_move(event):
        deltax = event.x - getattr(window, "_start_x", 0)
        deltay = event.y - getattr(window, "_start_y", 0)

        x = window.winfo_x() + deltax
        y = window.winfo_y() + deltay

        window.geometry(f"+{x}+{y}")

    window.bind("<Button-1>", start_move)
    window.bind("<B1-Motion>", do_move)
    canvas.bind("<Button-1>", start_move)
    canvas.bind("<B1-Motion>", do_move)

    # Make sure the native window exists
    window.update_idletasks()

    # Disable Windows 11 rounded corners (wird unter Linux automatisch übersprungen/ignoriert)
    disable_rounded_corners(window)

    window.update()

# PIXEL MATRIX

def create_matrix():

    return [
        [0 for x in range(config.WIDTH)]
        for y in range(config.HEIGHT)
    ]

def set_pixel(matrix, x, y, color):

    if 0 <= x < config.WIDTH and 0 <= y < config.HEIGHT:
        matrix[y][x] = color

def show_matrix(matrix):

    if config.DISPLAY_MODE == "WINDOW":

        canvas.delete("all")

        for y,row in enumerate(matrix):

            x=0

            while x < config.WIDTH:

                if row[x]:

                    start = x

                    color = config.HEX_COLORS.get(row[x], config.HEX_COLORS[config.ColorCode.DEFAULT])

                    value = row[x]

                    while x < config.WIDTH and row[x] == value:
                        x += 1

                    canvas.create_rectangle(
                        start * config.SCALE,
                        y * config.SCALE,
                        x * config.SCALE,
                        (y + 1) * config.SCALE,
                        fill=color,
                        outline=""
                    )

                else:
                    x += 1

        window.update()


    elif config.DISPLAY_MODE == "LED":

        show_led(matrix)
# TERMINAL OUTPUT

def print_terminal(data):

    subprocess.run("cls" if os.name == "nt" else "clear", shell=True)

    print("=" * 78)

    print(
        f"{'LINIE':<8}"
        f"{'ZIEL':<30}"
        f"{'PLAN':<10}"
        f"{'ZEIT':<12}"
        f"{'DELAY':<8}"
        f"{'SOURCE':<10}"
    )

    print("=" * 78)

    for bus in data:

        print(
            f"{bus.get('linie',''):<8}"
            f"{bus.get('ziel','')[:29]:<30}"
            f"{bus.get('plan',''):<10}"
            f"{bus.get('zeit',''):<12}"
            f"{(
            "+" + str(bus.get('delay',0))
    if bus.get('delay_found')
    else '-'
): <8}"
            f"{bus.get('source', '-' if bus.get('nodata') else 'HVV'):<10}"
        )

    print("=" * 78)
    print("DB OPENBOARDS STATUS")
    if db_diagnostics:
        for message in db_diagnostics:
            print(f"  {message}")
    else:
        print("  No DB status recorded during this update.")

    if hvv_diagnostics:
        print("HVV API ERROR")
        for message in hvv_diagnostics:
            print(f"  {message}")

def remove_duplicates(data):

    result = []
    seen = set()

    for bus in data:

        key = (
            bus.get("linie"),
            bus.get("ziel"),
            bus.get("plan"),
            bus.get("zeit")
        )

        if key not in seen:
            seen.add(key)
            result.append(bus)

    return result

def draw_char(matrix,x,y,char,color=1):

    char=normalize(char)

    if char not in FONT:
        char="?"

    bitmap=FONT[char]

    for yy,row in enumerate(bitmap):
        for xx,pixel in enumerate(row):

            if pixel=="1":

                for sx in range(config.FONT_SCALE):
                    for sy in range(config.FONT_SCALE):

                        set_pixel(
                            matrix,
                            x + xx * config.FONT_SCALE + sx,
                            y + yy * config.FONT_SCALE + sy,
                            color
                        )

def draw_text(matrix, x, y, text, color=1):

    for char in text:

        draw_char(
            matrix,
            x,
            y,
            char,
            color
        )

        if char == "'":
            x += config.CHAR_WIDTH + 1
        else:
            x += config.CHAR_WIDTH


def get_text_width(text):

    width = 0

    for c in text:
        if c == "'":
            width += config.CHAR_WIDTH + 1
        else:
            width += config.CHAR_WIDTH

    return width

def get_scroll_text(text,offset,length):


    text=normalize(text)


    if len(text)<=length:

        return text

    text += "   "


    pos=offset % len(text)


    return (
        text[pos:]
        +
        text[:pos]
    )[:length]


def draw_bus_block(matrix, index, bus):
    global blink_state
    if not bus:
        return

    y_line = index * 16
    y_target = y_line + 8
    line = normalize(bus.get("linie", ""))

    time_reserved = 5 * config.CHAR_WIDTH
    line_pixel_space = config.WIDTH - time_reserved
    max_line_chars = line_pixel_space // config.CHAR_WIDTH

    if get_text_width(line) > line_pixel_space:
        line_display = get_scroll_text(line, line_scroll_offset[index], max_line_chars)
    else:
        line_display = line

    ziel = normalize(bus.get("ziel", ""))
    line_color = get_line_color(line, ziel)
    plan_time_clean = re.sub(r"\s*\+\s*\d+", "", bus.get("plan", "")).strip()
    zeit_raw = bus.get("zeit", "")
    delay = bus.get("delay", 0)
    delay_found = bus.get("delay_found", False)

    is_logo_line = re.match(r"^(S|U|A)(?:\d+)?$", line.strip(), re.IGNORECASE)

    if is_logo_line:
        draw_text(matrix, 0, y_line, line_display[0], line_color)
        draw_text(matrix, config.CHAR_WIDTH, y_line, line_display[1:], config.ColorCode.DEFAULT)
    else:
        draw_text(matrix, 0, y_line, line_display, line_color)

    # =====================
    # MINUTES & "NOW" LOGIC
    # =====================
    display_minutes = ""
    zeit_lower = normalize(zeit_raw).lower()
    is_cancelled = "fällt aus" in zeit_lower
    api_now = ("sofort" in zeit_lower or "jetzt" in zeit_lower or "now" in zeit_lower or re.search(r"\bin\s*0\s*min\b", zeit_lower) is not None)
    now_active = api_now
    target_time_bus = bus.get("target_time")

    if not is_cancelled and not api_now and target_time_bus:
        diff_seconds = (target_time_bus - datetime.now()).total_seconds()
        minutes = math.ceil(diff_seconds / 60)
        if minutes <= 0:
            now_active = True
        elif minutes == 1:
            display_minutes = "1'"
        else:
            display_minutes = str(minutes) + "'"
    elif not is_cancelled and not now_active:
        match = re.search(r"\b(?:in\s*)?(\d+)\s*Min", zeit_raw, re.IGNORECASE)
        if match:
            minutes = int(match.group(1))
            if minutes <= 0:
                now_active = True
            elif minutes == 1:
                display_minutes = "1'"
            else:
                display_minutes = str(minutes) + "'"

    if is_cancelled:
        display_minutes = "AUS"
    elif now_active:
        display_minutes = "NOW"

    # =====================
    # TIME ON THE RIGHT
    # =====================
    if now_active:
        now_text = "NOW" if blink_state else "   "
        time_x = config.WIDTH - get_text_width(now_text) + 1
        draw_text(matrix, time_x, y_line, now_text, config.ColorCode.DEFAULT)
    elif display_minutes == "AUS":
        cancel_text = "FÄLLT" if blink_state else "AUS"
        time_x = config.WIDTH - get_text_width(cancel_text) + 1
        draw_text(matrix, time_x, y_line, cancel_text, config.ColorCode.DELAY)
    elif time_display_mode == 0:
        time_x = config.WIDTH - get_text_width(plan_time_clean)
        draw_text(matrix, time_x, y_line, plan_time_clean, config.ColorCode.DEFAULT)
    else:
        if time_display_mode == 1 and delay_found:
            right_text = "+" + str(delay) + "'"
            color = config.ColorCode.DELAY if delay > 0 else config.ColorCode.OK
        elif time_display_mode == 1:
            right_text = display_minutes
            color = config.ColorCode.DEFAULT
        elif time_display_mode == 2:
            right_text = (
                target_time_bus.strftime("%H:%M")
                if delay_found and isinstance(target_time_bus, datetime)
                else plan_time_clean
            )
            color = (
                config.ColorCode.DELAY if delay > 0
                else config.ColorCode.OK if delay_found and delay < 0
                else config.ColorCode.DEFAULT
            )
        else:
            right_text = display_minutes
            color = config.ColorCode.DEFAULT

        time_width = get_text_width(right_text)
        time_x = (
            config.WIDTH - time_width
            if time_display_mode == 2
            else max(30, config.WIDTH - time_width)
        )
        draw_text(matrix, time_x, y_line, right_text, color)

    # =====================
    # DESTINATION BOTTOM
    # =====================
    show_ring = ziel in ("RING S41", "RING S42")
    max_chars = 8 if show_ring else 10
    target_display = get_scroll_text(ziel, scroll_offset[index], max_chars)
    draw_text(matrix, 0, y_target, target_display, config.ColorCode.DEFAULT)

    if has_line_announcement(bus):
        draw_text(matrix, config.WIDTH - get_text_width("!"), y_target, "!", config.ColorCode.DELAY)

    if show_ring:
        symbol_x = get_text_width(target_display) + 2
        s41_bitmap = ["0011100", "0100010", "1000111", "1000010", "1000000", "0100010", "0011100"]
        s42_bitmap = ["0011100", "0100010", "1110001", "0100001", "0000001", "0100010", "0011100"]
        bitmap = s41_bitmap if ziel == "RING S41" else s42_bitmap
        for yy, row in enumerate(bitmap):
            for xx, pixel in enumerate(row):
                if pixel == "1":
                    px, py = symbol_x + xx, y_target + yy
                    if 0 <= px < config.WIDTH and 0 <= py < config.HEIGHT:
                        set_pixel(matrix, px, py, config.ColorCode.DEFAULT)

def is_platform(text):

    text = text.strip().upper()

    if re.fullmatch(r"\d+", text):
        return True

    if re.fullmatch(r"\d+[A-Z]", text):
        return True

    if re.fullmatch(r"\d+\s*[A-Z](?:-[A-Z])?", text):
        return True

    if re.fullmatch(r"[A-Z]\d+", text):
        return True

    if re.fullmatch(r"[A-Z]", text):
        return True

    if re.fullmatch(
            r"(GLEIS|STEIG|BAHNSTEIG|BSTG\.?)\s*[A-Z0-9+-]+(?:\s*\([A-Z]+\))?",
            text,
            re.IGNORECASE
    ):
        return True

    if re.fullmatch(
            r"(?:BSTG\.?\s*)?\d+\s+[A-ZÄÖÜ]+",
            text,
            re.IGNORECASE):
        return True

    return False

def is_line(text):

    text = text.strip().upper()

    if text in [
        "ABFAHRT",
        "LINIE",
        "ZIEL",
        "RICHTUNG",
        "PLANZEIT"
    ]:
        return False

    if not text:
        return False

    if (
        "MIN" in text
        or "SOFORT" in text
        or "JETZT" in text
    ):
        return False

    if re.fullmatch(
            r"[A-ZÄÖÜ]+(?:/[A-ZÄÖÜ]+)?\s*\d+",
            text
    ):
        return True

    # LINES LIKE E/525, H/123, X/45
    if re.fullmatch(
            r"[A-ZÄÖÜ]+/\d+",
            text
    ):
        return True


    # Normal Lines
    if re.fullmatch(
                r"(MEX|ALX|FLX|FEX|ICE|ECE|IRE|ZUG|AST|KAT|SCH|SEV|RNV|AT|CB|RS|RE|RB|RJ|NJ|EN|GI|IC|IR|LM|EC|EV|FM|SB|TB|HS|S|U|A|C|X|M|N|R|F)(?:[\s-]*([A-Z]*\d+))?",
            text
    ):
        return True

    # normal Buslines (z.B. 782, 501, 12)
    if re.fullmatch(
            r"[A-ZÄÖÜ]*\d+[A-ZÄÖÜ]*",
            text
    ):
        return True

    return False

# ============================================================
# DB OPENBOARDS DEBUG FILE MANAGEMENT
# ============================================================

DB_OPENBOARDS_PATTERN = "db_openboards_debug.json"

def cleanup_openboards_debug_file():
    try:
        # Attempt to use __file__ first (works when run as a standard script)
        script_dir = Path(__file__).resolve().parent
    except NameError:
        # Fallback for environments where __file__ is undefined (e.g., some IDEs or compiled executables)
        script_dir = Path(sys.argv[0]).resolve().parent if sys.argv[0] else Path.cwd()

    for path in script_dir.glob(DB_OPENBOARDS_PATTERN):
        try:
            if path.is_file():
                path.unlink()
                debug_print("Removed DB OpenBoards debug file:", path.name)
        except Exception as e:
            debug_print(f"Could not remove DB OpenBoards debug file {path.name}: {e}")


def _openboards_json(data):
    try:
        if isinstance(data, bytes):
            data = data.decode("utf-8")
        return json.loads(data) if isinstance(data, str) else data
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None


def _openboards_text(value):
    if isinstance(value, dict):
        for key in ("code", "name", "value", "text", "label"):
            if key in value:
                return _openboards_text(value[key])
        return ""
    if isinstance(value, list):
        return " ".join(filter(None, (_openboards_text(item) for item in value)))
    return str(value).strip() if value is not None else ""


def _openboards_direct_value(item, names):
    normalized_names = {name.lower().replace("_", "") for name in names}
    for key, value in item.items():
        if str(key).lower().replace("_", "") in normalized_names:
            return _openboards_text(value)
    return ""


def _openboards_values(data, names):
    normalized_names = {name.lower().replace("_", "") for name in names}
    if isinstance(data, dict):
        for key, value in data.items():
            if str(key).lower().replace("_", "") in normalized_names:
                text = _openboards_text(value)
                if text:
                    yield text
            yield from _openboards_values(value, names)
    elif isinstance(data, list):
        for item in data:
            yield from _openboards_values(item, names)


def _openboards_datetime(value):
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.replace(tzinfo=None)
    except (AttributeError, ValueError):
        try:
            return datetime.strptime(value, "%y%m%d%H%M")
        except ValueError:
            return None


def _openboards_nearest_time(data, names, reference_time):
    normalized_names = {name.lower().replace("_", "") for name in names}
    direct_times = [
        parsed
        for key, value in data.items()
        if str(key).lower().replace("_", "") in normalized_names
        and (parsed := _openboards_datetime(_openboards_text(value))) is not None
    ] if isinstance(data, dict) else []
    if direct_times:
        return min(
            direct_times,
            key=lambda value: abs((value - reference_time).total_seconds())
        )

    times = [
        parsed
        for value in _openboards_values(data, names)
        if (parsed := _openboards_datetime(value)) is not None
    ]
    if not times:
        return None
    return min(times, key=lambda value: abs((value - reference_time).total_seconds()))


def _openboards_stop_place_names(board):
    stop_names = {}
    stop_places = board.get("stopPlaces", [])
    if not isinstance(stop_places, list):
        return stop_names
    for stop_place in stop_places:
        if not isinstance(stop_place, dict):
            continue
        eva_number = str(stop_place.get("evaNumber", "")).strip()
        localized_names = stop_place.get("localizedNames", [])
        if not eva_number or not localized_names:
            continue

        name = ""
        if isinstance(localized_names, list):
            for localized in localized_names:
                if (
                    isinstance(localized, dict)
                    and str(localized.get("language", "")).lower() in {"de", "deu"}
                ):
                    name = _openboards_text(localized.get("name"))
                    break
            if not name:
                name = _openboards_text(localized_names[0])
        else:
            name = _openboards_text(localized_names)

        if name:
            stop_names[eva_number] = name
    return stop_names


def _openboards_line_name(transport, category, train_number):
    line_name = _openboards_direct_value(transport, (
        "line", "lineName", "transportLine", "transportLineName"
    ))
    if line_name:
        return line_name

    long_distance_categories = {
        "ICE", "IC", "EC", "ECE", "RJ", "RJX", "TGV", "FLX", "DPF",
        "D", "NJ", "EN", "IRE", "IR"
    }
    if category in long_distance_categories and train_number:
        return f"{category} {train_number}"
    return category


def _openboards_departures(data, reference_time):
    board = _openboards_json(data)
    if not isinstance(board, dict):
        return []

    planned_time_keys = (
        "timeSchedule", "plannedDepartureTime", "scheduledDepartureTime",
        "plannedTime", "scheduledTime"
    )
    actual_time_keys = (
        "time", "actualDepartureTime", "forecastDepartureTime",
        "forecastTime", "departureTime", "actualTime"
    )
    stop_names = _openboards_stop_place_names(board)
    departures = []
    seen = set()

    board_records = board.get("departures", [])
    if not isinstance(board_records, list):
        return departures

    for record in board_records:
        if not isinstance(record, dict):
            continue

        transport = record.get("transport")
        if not isinstance(transport, dict):
            continue

        category = _openboards_direct_value(transport, (
            "transportCategory", "category", "productClass", "trainCategory"
        )).upper()
        number = _openboards_direct_value(transport, (
            "transportNumber", "trainNumber", "journeyNumber", "tripNumber", "number"
        ))
        if not category or not number or category == "BUS":
            continue

        planned_time = _openboards_nearest_time(record, planned_time_keys, reference_time)
        actual_time = _openboards_nearest_time(record, actual_time_keys, reference_time)
        if planned_time is None:
            planned_time = actual_time
        if planned_time is None:
            continue
        if actual_time is None:
            actual_time = planned_time

        journey_info = record.get("journeyInfo")
        destination_info = (
            journey_info.get("destination")
            if isinstance(journey_info, dict)
            else None
        )
        destination_eva = (
            destination_info.get("evaNumber")
            if isinstance(destination_info, dict)
            else None
        )
        if not destination_eva:
            direction = transport.get("direction")
            direction_stops = (
                direction.get("stopPlaces", [])
                if isinstance(direction, dict)
                else []
            )
            if direction_stops and isinstance(direction_stops[-1], dict):
                destination_eva = direction_stops[-1].get("evaNumber")

        destination = stop_names.get(str(destination_eva), "")
        if not destination and isinstance(destination_info, dict):
            destination = _openboards_text(destination_info.get("name"))

        line_name = _openboards_line_name(transport, category, number)
        line_match = re.fullmatch(
            r"([A-Za-zÄÖÜäöü]+)(?:\s*[- ]?\s*(\d+))?",
            line_name.strip()
        )
        line_category = line_match.group(1).upper() if line_match else category
        line_number = (line_match.group(2) or "").strip() if line_match else ""

        key = (line_name, number, planned_time, destination)
        if key in seen:
            continue
        seen.add(key)
        departures.append({
            "category": category,
            "number": number,
            "line": line_name,
            "line_category": line_category,
            "line_number": line_number,
            "destination": destination,
            "planned_time": planned_time,
            "target_time": actual_time
        })

    return departures


def _openboards_destinations_match(first, second):
    if not first or not second:
        return None

    def destination_variants(destination):
        variants = set()
        for part in re.split(r"\s*/\s*", normalize(destination).strip()):
            part = re.sub(r"[-\s]+", " ", part).strip()
            if not part:
                continue
            if part.startswith("HAMBURG "):
                part = part[len("HAMBURG "):].strip()
            variants.add(part)
        return variants

    first_variants = destination_variants(first)
    second_variants = destination_variants(second)
    if not first_variants or not second_variants:
        return None
    return first_variants == second_variants


def _match_openboards_train(data, category, planned_departure, train_number=None,
                            destination=None, time_tolerance_minutes=15):
    board = _openboards_json(data)
    if not isinstance(board, dict):
        return None

    wanted_category = normalize(category).upper()
    wanted_number = str(train_number).strip() if train_number is not None else None
    long_distance_categories = {
        "ICE", "IC", "EC", "ECE", "RJ", "RJX", "TGV", "FLX", "DPF",
        "D", "NJ", "EN", "IRE", "IR"
    }
    best_match = None
    best_score = None

    for service in _openboards_departures(board, planned_departure):
        service_category = service["category"]
        if wanted_category in long_distance_categories:
            if service_category not in long_distance_categories:
                continue
        elif service_category != wanted_category:
            continue
        if wanted_number and service["line_number"] != wanted_number:
            continue

        departure = service["planned_time"]
        difference = abs((departure - planned_departure).total_seconds())
        tolerance = 60 if wanted_category in long_distance_categories else time_tolerance_minutes
        if difference > tolerance * 60:
            continue

        destination_match = _openboards_destinations_match(
            destination,
            service["destination"]
        )
        if destination_match is False:
            continue
        score = (0 if destination_match else 1, difference)
        if best_score is None or score < best_score:
            best_score = score
            best_match = service["line"]

    return best_match


def _normalize_db_station_evas(value):
    if value is None or value == "":
        return []
    if isinstance(value, (str, int)) and not isinstance(value, bool):
        values = [value]
    elif isinstance(value, (list, tuple)):
        values = value
    else:
        db_log(
            "DB_STATION_EVA must be a station number or a list of station numbers."
        )
        return []

    evas = []
    for item in values:
        eva = str(item).strip()
        if not eva.isdigit():
            db_log(
                f"Invalid DB_STATION_EVA entry {item!r}; EVA numbers must contain digits only."
            )
            return []
        if eva not in evas:
            evas.append(eva)
    return evas


def _configured_db_station_evas():
    return _normalize_db_station_evas(
        getattr(config, "DB_STATION_EVA", None)
    )


def _add_db_only_departures(departures, station_id, station_name):
    evas = _configured_db_station_evas()
    if not evas:
        db_log("DB lookups skipped: configure DB_STATION_EVA with one or more EVA numbers.")
        return

    reference_time = datetime.now()
    hours_to_check = (
        reference_time,
        reference_time + timedelta(hours=1)
    )
    checked = set()
    matched_category_only_departures = set()
    processed_candidates = set()
    added = 0

    for check_time in hours_to_check:
        key = (check_time.strftime("%y%m%d"), check_time.hour)
        if key in checked:
            continue
        checked.add(key)

        board = get_openboards_departures(evas, key[0], key[1])
        if not board:
            db_log(
                f"DB OpenBoards: no response for EVA(s) {', '.join(evas)} "
                f"on {key[0]} {key[1]:02d}:00; see preceding API error."
            )
            continue

        parsed_board = _openboards_json(board)
        if parsed_board is None:
            db_log(
                f"DB OpenBoards: response for EVA(s) {', '.join(evas)} "
                f"on {key[0]} {key[1]:02d}:00 was not valid JSON."
            )
            continue

        board_records = parsed_board.get("departures", [])
        record_count = len(board_records) if isinstance(board_records, list) else 0
        candidates = _openboards_departures(parsed_board, reference_time)
        db_log(
            f"DB OpenBoards EVA(s) {', '.join(evas)} "
            f"[{key[0]} {key[1]:02d}:00]: "
            f"{len(candidates)} departure(s) parsed from "
            f"{record_count} departure record(s)."
        )
        if record_count and not candidates:
            db_log(
                "DB OpenBoards: departure records were found, "
                "but no departure times could be parsed."
            )
        elif not record_count:
            response_keys = (
                ", ".join(str(key) for key in list(parsed_board)[:12])
                if isinstance(parsed_board, dict)
                else type(parsed_board).__name__
            )
            db_log(
                "DB OpenBoards: no categorized service records found. "
                f"Response structure: {response_keys}"
            )

        matched = 0
        hour_added = 0
        for candidate in candidates:
            planned_time = candidate["planned_time"]
            target_time = candidate["target_time"]
            candidate_key = (
                candidate["category"],
                candidate["number"],
                planned_time,
                candidate["destination"]
            )
            if candidate_key in processed_candidates:
                continue
            processed_candidates.add(candidate_key)

            if target_time < reference_time - timedelta(minutes=1):
                continue

            duplicate = False
            candidate_category = candidate["line_category"]
            candidate_number = candidate["line_number"]
            for existing_index, existing in enumerate(departures):
                match = re.fullmatch(
                    r"([A-Za-zÄÖÜäöü]+)(?:\s*[- ]?\s*(\d+))?",
                    str(existing.get("linie", "")).strip()
                )
                if not match or match.group(1).upper() != candidate_category:
                    continue
                existing_number = (match.group(2) or "").strip()
                if not existing_number and existing_index in matched_category_only_departures:
                    continue
                numbers_match = bool(
                    existing_number
                    and candidate_number
                    and existing_number == candidate_number
                )
                if (
                    existing_number
                    and candidate_number
                    and existing_number != candidate_number
                    and not _openboards_destinations_match(
                        existing.get("ziel"),
                        candidate["destination"]
                    )
                ):
                    continue

                destination_match = _openboards_destinations_match(
                    existing.get("ziel"),
                    candidate["destination"]
                )
                if destination_match is False:
                    continue

                existing_time = existing.get("target_time")
                if not isinstance(existing_time, datetime):
                    continue
                existing_delay = existing.get("delay", 0)
                try:
                    existing_planned_time = existing_time - timedelta(
                        minutes=int(existing_delay)
                    )
                except (TypeError, ValueError):
                    existing_planned_time = existing_time

                tolerance = 5 if numbers_match else 2
                comparison_time = target_time if numbers_match else planned_time
                reference = existing_time if numbers_match else existing_planned_time
                if abs((reference - comparison_time).total_seconds()) <= tolerance * 60:
                    if not existing_number:
                        matched_category_only_departures.add(existing_index)
                    if existing.get("source") != "DB":
                        existing["source"] = "HVV+DB"
                    duplicate = True
                    break

            if duplicate:
                matched += 1
                continue

            delay = int((target_time - planned_time).total_seconds() / 60)
            minutes_until_departure = math.ceil(
                (target_time - reference_time).total_seconds() / 60
            )
            departures.append({
                "station": {"id": station_id, "name": station_name},
                "linie": candidate["line"],
                "ziel": candidate["destination"],
                "plan": planned_time.strftime("%H:%M"),
                "zeit": "sofort" if minutes_until_departure <= 0
                else f"in {minutes_until_departure} Min",
                "delay": delay,
                "delay_found": target_time != planned_time,
                "target_time": target_time,
                "source": "DB"
            })
            added += 1
            hour_added += 1

        db_log(
            f"DB OpenBoards [{key[0]} {key[1]:02d}:00]: "
            f"{matched} matched to HVV; {hour_added} DB-only departure(s) added."
        )

    if added:
        db_log(f"DB added {added} rail departure(s) missing from HVV")


def parse_db_train_by_time(data, category, train_number, planned_departure, destination=None,
                           time_tolerance_minutes=15):
    return _match_openboards_train(
        data, category, planned_departure, train_number, destination, time_tolerance_minutes
    )

def find_db_train_by_time(
    data,
    category,
    planned_departure,
    destination=None,
    time_tolerance_minutes=2
):
    return _match_openboards_train(
        data, category, planned_departure, destination=destination,
        time_tolerance_minutes=time_tolerance_minutes
    )


def lookup_db_train_by_time(
    category,
    train_number,
    planned_departure,
    destination=None
):
    """
    Look up a specific DB train.

    Search order:
        1. current OpenBoards departure window
        2. previous hour
        3. next hour

    Result is cached.
    """

    category = normalize(category).upper()
    train_number = str(train_number).strip()
    destination = normalize(destination or "")

    if not train_number:
        return None

    cache_key = (
        "NUMBER",
        category,
        train_number,
        destination.upper(),
        planned_departure.strftime(
            "%y%m%d%H%M"
        )
    )

    with db_cache_lock:

        cached = db_train_cache.get(
            cache_key
        )

        if cached:

            age = (
                time.time()
                - cached["timestamp"]
            )

            if age < config.DB_CACHE_TIME:

                debug_print(
                    f"DB Cache HIT: "
                    f"{category} {train_number}"
                )

                return cached.get("data")

    # ==================================================
    # EVA
    # ==================================================

    evas = _configured_db_station_evas()
    if not evas:
        mapped_eva = get_db_station_eva(config.STATION_NAME)
        evas = _normalize_db_station_evas(mapped_eva)

    if not evas:

        print(
            f"No DB EVA number available for "
            f"'{config.STATION_NAME}'."
        )

        return None

    # ==================================================
    # HOURS TO CHECK
    # ==================================================

    hours_to_check = [
        planned_departure - timedelta(hours=1),
        planned_departure,
        planned_departure + timedelta(hours=1)
    ]

    checked = set()
    result = None

    for check_time in hours_to_check:

        key = (
            check_time.strftime("%y%m%d"),
            check_time.hour
        )

        if key in checked:
            continue

        checked.add(key)

        data = get_openboards_departures(
            evas,
            key[0],
            key[1]
        )

        if not data:
            continue

        result = parse_db_train_by_time(
            data,
            category,
            train_number,
            planned_departure,
            destination=destination
        )

        if result:
            break

    if result is None:

        print(
            f"DB Schedule: no match for "
            f"{category} {train_number} "
            f"at {planned_departure.strftime('%H:%M')}"
        )

    # ==================================================
    # CACHE
    # ==================================================

    with db_cache_lock:

        db_train_cache[cache_key] = {
            "timestamp": time.time(),
            "data": result
        }

    if result:

        print(
            f"DB train found: "
            f"{result} "
            f"(at {planned_departure.strftime('%H:%M')})"
        )

    else:

        print(
            f"DB train not found: "
            f"{category} {train_number} "
            f"um {planned_departure.strftime('%H:%M')}"
        )

    return result

def check_station_defined():
    global data_status

    invalid_placeholders = {"", "YOUR_STATION_ID", "YOUR_STATION_NAME", "NONE", "0"}

    # Safely retrieve values from config
    station_id = getattr(config, "STATION_ID", None)
    station_name = getattr(config, "STATION_NAME", None)

    # Sanitize inputs
    id_str = str(station_id).strip().upper() if station_id is not None else ""
    name_str = str(station_name).strip().upper() if station_name is not None else ""

    # Determine validity
    has_valid_id = bool(id_str) and id_str not in invalid_placeholders
    has_valid_name = bool(name_str) and name_str not in invalid_placeholders

    # Valid if EITHER station_id OR station_name (or both) is configured
    if has_valid_id or has_valid_name:
        return True

    data_status = "NO_STATION"
    return False

def get_hvv_data():
    global data_status

    db_diagnostics.clear()
    hvv_diagnostics.clear()

    if not check_station_defined():
        data_status = "NO_STATION"
        return [{
            "linie": "",
            "ziel": "NO STATION",
            "plan": "",
            "zeit": "",
            "nodata": True
        }]

    url = config.HVV_API_URL.rstrip("/") + "/gti/public/departureList"

    now = datetime.now()

    station_id = str(config.STATION_ID).strip()
    station_name = str(config.STATION_NAME).strip()

    payload = {
        "language": "de",
        "version": 63,
        "station": {
            "id": station_id,
            "name": station_name,
            "type": "STATION"
        },
        "time": {
            "date": now.strftime("%d.%m.%Y"),
            "time": now.strftime("%H:%M")
        },
        "maxList": 10,
        "maxTimeOffset": 1440,
        "useRealtime": True,
        "full": True,
        "showBroadcastRelevant": True
    }

    body = json.dumps(
        payload,
        separators=(",", ":"),
        ensure_ascii=False
    )

    headers = {
        "geofox-auth-user": credentials.HVV_API_USER,
        "geofox-auth-signature": get_signature(body),
        "geofox-auth-type": "HmacSHA1",
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "TransitMatrix"
    }

    request = urllib.request.Request(
        url,
        data=body.encode("utf-8"),
        headers=headers,
        method="POST"
    )

    try:
        with urllib.request.urlopen(
            request,
            timeout=10
        ) as response:

            data = json.loads(
                response.read().decode(
                    "utf-8",
                    errors="replace"
                )
            )

    except urllib.error.HTTPError as e:
        try:
            error_body = e.read().decode("utf-8", errors="replace").strip()
        except OSError as read_error:
            error_body = f"Could not read error response: {read_error}"

        message = f"HVV HTTP {e.code} {e.reason}"
        if error_body:
            message += f": {error_body[:400]}"
        return _hvv_error_departure("API_ERROR", message)

    except urllib.error.URLError as e:
        return _hvv_error_departure(
            "NETWORK_ERROR",
            f"HVV network error: {e.reason!r}"
        )

    except (TimeoutError, OSError) as e:
        return _hvv_error_departure(
            "NETWORK_ERROR",
            f"HVV network error ({type(e).__name__}): {e}"
        )

    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        return _hvv_error_departure(
            "API_ERROR",
            f"HVV response could not be decoded ({type(e).__name__}): {e}"
        )

    result = []

    raw_departures = data.get(
        "departures",
        []
    )

    print(
        f"HVV returned "
        f"{len(raw_departures)} departures"
    )

    for index, dep in enumerate(raw_departures):

        # ==================================================
        # BASIC DEBUG
        # ==================================================

        line = dep.get("line") or {}

        original_line_name = str(
            line.get("name", "")
        ).strip()

        original_direction = str(
            line.get("direction", "")
        ).strip()

        try:
            offset = int(
                dep.get("timeOffset", 0)
            )
        except (TypeError, ValueError):
            offset = 0

        print(
            f"HVV [{index}] "
            f"{original_line_name:<10} "
            f"{original_direction:<30} "
            f"offset={offset}"
        )

        # ==================================================
        # DELAY
        # ==================================================

        delay_seconds = dep.get("delay")

        if delay_seconds is not None:

            try:
                delay = int(
                    int(delay_seconds) / 60
                )
            except (TypeError, ValueError):
                delay = 0

            delay_found = True

        else:

            delay = 0
            delay_found = False

        # ==================================================
        # REMOVE ONLY DEPARTURES THAT ALREADY LEFT
        # ==================================================

        if (
            offset < -1
            and not dep.get("cancelled")
        ):
            print(
                f"SKIP [{index}] "
                f"{original_line_name} "
                f"because it already departed"
            )
            continue

        # ==================================================
        # TIMES
        # ==================================================

        target_time = (
            now +
            timedelta(minutes=offset)
        )

        planned_departure = (
            target_time -
            timedelta(minutes=delay)
        )

        plan_time = planned_departure.strftime(
            "%H:%M"
        )

        if dep.get("cancelled"):

            zeit = "fällt aus"

        elif offset <= 0:

            zeit = "sofort"

        else:

            zeit = f"in {offset} Min"

        # ==================================================
        # KEEP HVV LINE EXACTLY AS PROVIDED
        # ==================================================

        line_name = original_line_name
        line_source = "HVV"

        line_direction = original_direction

        # ==================================================
        # DETERMINE CATEGORY / NUMBER
        # ==================================================

        category = ""
        train_number = ""

        match = re.fullmatch(
            r"([A-Za-zÄÖÜäöü]+)"
            r"(?:\s*[- ]?\s*(\d+))?",
            line_name
        )

        if match:

            category = (
                match.group(1)
                .upper()
                .strip()
            )

            train_number = (
                match.group(2)
                or ""
            ).strip()

        else:

            parts = line_name.split()

            if parts:

                category = (
                    parts[0]
                    .upper()
                    .strip()
                )

            if len(parts) >= 2:

                possible_number = (
                    parts[1]
                    .strip()
                )

                if possible_number.isdigit():

                    train_number = (
                        possible_number
                    )

        # ==================================================
        # DEBUG PARSING
        # ==================================================

        print(
            f"  Parsed: "
            f"line='{line_name}' "
            f"category='{category}' "
            f"number='{train_number}'"
        )

        # ==================================================
        # DB LOOKUP
        #
        # Enrich a category-only line with its DB train number.
        # ==================================================

        db_categories = {
            "ICE",
            "IC",
            "EC",
            "ECE",
            "IRE",
            "FLX",
            "DPF",
            "RJ",
            "RJX",
            "TGV",
            "D",
            "NJ",
            "EN"
        }

        if (
            category in db_categories
            and not train_number
            and not dep.get("cancelled")
        ):

            try:

                print(
                    f"  DB lookup: "
                    f"{category} "
                    f"{planned_departure}"
                )

                db_match = (
                    lookup_db_train_without_number(
                        category=category,
                        planned_departure=planned_departure,
                        destination=line_direction
                    )
                )

                if db_match:

                    print(
                        f"  DB result: "
                        f"{db_match}"
                    )

                    line_name = db_match
                    line_source = "HVV+DB"

                else:

                    print(
                        f"  DB result: "
                        f"nothing found"
                    )

            except Exception as e:

                db_log(
                    f"  DB lookup error "
                    f"for {category}: {e}"
                )

        # ==================================================
        # NEVER DROP THE DEPARTURE
        # ==================================================

        result.append({
            "station": {
                "id": station_id,
                "name": station_name
            },

            "linie": line_name,

            "ziel": line_direction,

            "plan": plan_time,

            "zeit": zeit,

            "delay": delay,

            "delay_found": delay_found,

            "target_time": target_time,

            "source": line_source
        })

    _add_db_only_departures(result, station_id, station_name)

    # ======================================================
    # SORT CHRONOLOGICALLY
    # ======================================================

    result.sort(
        key=lambda x: x.get(
            "target_time",
            datetime.max
        )
    )

    # ======================================================
    # FINAL DEBUG
    # ======================================================

    print(
        "\n=== FINAL HVV DEPARTURES ==="
    )

    for i, dep in enumerate(result):

        print(
            f"[{i}] "
            f"{dep.get('linie', ''):<10} "
            f"{dep.get('ziel', ''):<30} "
            f"{dep.get('plan', ''):<6} "
            f"{dep.get('zeit', '')}"
        )

    print(
        "=== END FINAL HVV DEPARTURES ===\n"
    )

    return result


def _hvv_error_departure(status, message):
    global data_status

    data_status = status
    hvv_log(message)
    return [{
        "linie": "",
        "ziel": "API ERROR",
        "plan": "",
        "zeit": "",
        "nodata": True,
        "error_status": status
    }]

def lookup_db_train_without_number(
    category,
    planned_departure,
    destination
):
    """
    Find a DB train when HVV only provides the category.

    Example:
        HVV -> ICE
        DB  -> ICE 123

    Searches the previous, current, and next hourly OpenBoards windows.
    """

    category = normalize(category).upper()
    destination = normalize(destination or "")

    cache_key = (
        "WITHOUT_NUMBER",
        category,
        destination.upper(),
        planned_departure.strftime(
            "%y%m%d%H%M"
        )
    )

    with db_cache_lock:

        cached = db_train_cache.get(
            cache_key
        )

        if cached:

            age = (
                time.time()
                - cached["timestamp"]
            )

            if age < config.DB_CACHE_TIME:

                debug_print(
                    f"DB Cache HIT: "
                    f"{category} "
                    f"{planned_departure.strftime('%H:%M')}"
                )

                return cached.get("data")

    # ==================================================
    # EVA
    # ==================================================

    evas = _configured_db_station_evas()
    if not evas:
        mapped_eva = get_db_station_eva(config.STATION_NAME)
        evas = _normalize_db_station_evas(mapped_eva)

    if not evas:

        print(
            f"DB: No EVA-Number for "
            f"{config.STATION_NAME}"
        )

        return None

    print(
        f"DB search without train number: "
        f"{category} | "
        f"{planned_departure.strftime('%d.%m.%Y %H:%M')} | "
        f"Ziel: {destination} | "
        f"EVA(s): {', '.join(evas)}"
    )

    result = None

    # ==================================================
    # PLAN
    # ==================================================

    hours_to_check = [
        planned_departure - timedelta(hours=1),
        planned_departure,
        planned_departure + timedelta(hours=1)
    ]

    checked = set()

    for check_time in hours_to_check:

        key = (
            check_time.strftime("%y%m%d"),
            check_time.hour
        )

        if key in checked:
            continue

        checked.add(key)

        data = get_openboards_departures(
            evas,
            key[0],
            key[1]
        )

        if not data:
            continue

        result = find_db_train_by_time(
            data,
            category,
            planned_departure,
            destination
        )

        if result:
            break

    if result is None:

        print(
            f"DB Plan: No {category}-Hit for "
            f"{planned_departure.strftime('%H:%M')}"
        )

    # ==================================================
    # CACHE
    # ==================================================

    with db_cache_lock:

        db_train_cache[cache_key] = {
            "timestamp": time.time(),
            "data": result
        }

    if result:

        print(
            f"DB Mapping without HVV-Number: "
            f"{category} -> {result}"
        )

    else:

        print(
            f"DB Train not found: "
            f"{category} "
            f"um {planned_departure.strftime('%H:%M')}"
        )

    return result

def is_long_distance_train(line):
    line = normalize(line)

    return bool(re.fullmatch(
        r"(ICE|IC|DPF|FLX)\s*\d+",
        line
    ))

def db_api_post(path, payload):
    """
    Perform a JSON POST request against the DB OpenBoards API.

    Returns:
        bytes
        or None on failure
    """

    base_url = config.DB_OPENBOARDS_API_URL.rstrip("/")
    clean_path = "/" + path.lstrip("/")

    url = base_url + clean_path

    client_id = str(
        getattr(credentials, "DB_OPENBOARDS_CLIENT_ID", "")
    ).strip()

    api_key = str(
        getattr(credentials, "DB_OPENBOARDS_API_KEY", "")
    ).strip()

    if not client_id or not api_key:
        db_log(
            "DB API credentials missing. "
            "Check credentials.py."
        )
        return None

    headers = {
        "DB-Client-Id": client_id,
        "DB-Api-Key": api_key,
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "TransitMatrix/1.0"
    }

    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST"
    )

    try:
        with urllib.request.urlopen(
            request,
            timeout=10
        ) as response:

            data = response.read()

            db_log(
                f"DB HTTP {response.status}: "
                f"{response.geturl()}"
            )

            db_log(
                "DB Content-Type: "
                f"{response.headers.get('Content-Type', '')}"
            )

            db_log(
                f"DB Response length: {len(data)} bytes"
            )

            if config.DEBUG:
                try:
                    debug_file = (
                        Path(__file__).resolve().parent
                        / "db_openboards_debug.json"
                    )

                    debug_file.write_bytes(data)

                    debug_print(
                        "DB OpenBoards debug JSON written:",
                        debug_file.name
                    )

                except OSError as e:
                    debug_print(
                        "Could not write DB OpenBoards debug JSON:",
                        repr(e)
                    )

            debug_print(
                "DB Response:",
                data[:500]
            )

            return data

    except urllib.error.HTTPError as e:

        try:
            error_body = e.read().decode(
                "utf-8",
                errors="replace"
            )
        except Exception:
            error_body = ""

        db_log(
            f"DB OpenBoards HTTP Error "
            f"{e.code}: {url}"
        )

        if error_body:
            db_log(
                f"DB error response: {error_body[:250]}"
            )

        return None

    except urllib.error.URLError as e:

        db_log(
            f"DB OpenBoards Network error: {e!r}"
        )

        return None

    except TimeoutError:

        db_log(
            f"DB OpenBoards Timeout: {url}"
        )

        return None

    except Exception as e:

        db_log(
            f"DB OpenBoards Error: {e!r}"
        )

        return None

def get_db_station_eva(station_name):
    """
    Find the DB EVA number for a station.

    Search order:
        1. config.DB_STATION_EVA
        2. config.STATION_EVA_MAP
        3. runtime cache
        4. Manual EVA configuration (OpenBoards does not search by name)

    Returns:
        EVA number as string
        or None
    """

    if not station_name:
        return None

    clean_name = str(station_name).strip()

    if not clean_name:
        return None

    normalized_name = normalize(clean_name).upper()

    # ==================================================
    # 1. DIRECT CONFIG VALUE
    # ==================================================

    configured_eva = getattr(
        config,
        "DB_STATION_EVA",
        None
    )

    if configured_eva:
        configured_evas = _normalize_db_station_evas(configured_eva)
        if configured_evas:
            return configured_evas[0]

    # ==================================================
    # 2. STATION EVA MAP
    # ==================================================

    station_map = getattr(
        config,
        "STATION_EVA_MAP",
        None
    )

    if isinstance(station_map, dict):

        # Exact match
        if clean_name in station_map:

            eva = str(
                station_map[clean_name]
            ).strip()

            if eva.isdigit():
                return eva

        # Normalized match
        for key, value in station_map.items():

            if normalize(
                str(key)
            ).upper() == normalized_name:

                eva = str(value).strip()

                if eva.isdigit():
                    return eva

    # ==================================================
    # 3. RUNTIME CACHE
    # ==================================================

    cache_key = (
        "STATION_EVA",
        normalized_name
    )

    with db_cache_lock:

        cached = db_train_cache.get(
            cache_key
        )

        if cached:

            if cached.get("type") == "station":

                eva = str(
                    cached.get("eva", "")
                ).strip()

                if eva.isdigit():
                    return eva

    print(
        f"No DB EVA number configured for '{clean_name}'. "
        "Set DB_STATION_EVA in config.py; OpenBoards does not search by name."
    )

    return None

def get_openboards_departures(eva_no, date, hour):
    """
    Download and cache one OpenBoards departures window.

    date:
        YYMMDD

    hour:
        HH
    """

    evas = _normalize_db_station_evas(eva_no)
    if not evas:
        return None

    cache_key = (
        tuple(evas),
        date,
        int(hour)
    )

    with db_cache_lock:

        cached = db_openboards_cache.get(cache_key)

        if cached:

            age = time.time() - cached["timestamp"]

            if age < config.DB_CACHE_TIME:
                return cached["data"]

    window_start = datetime.strptime(
        f"{date}{int(hour):02d}",
        "%y%m%d%H"
    ).astimezone()
    window_end = window_start + timedelta(hours=1)

    merged_board = None
    departures = []
    stop_places = {}
    unkeyed_stop_places = []

    for eva in evas:
        payload = {
            "stopPlaceOrStation": {"evaNumbers": [eva]},
            "timeWindow": {
                "timeStart": window_start.isoformat(timespec="seconds"),
                "timeEnd": window_end.isoformat(timespec="seconds")
            },
            "maxViaStops": 3,
            "maxEntriesPerTransportType": 25,
            "languages": ["deu"]
        }
        db_log(
            f"DB OpenBoards: Load departures for EVA {eva} "
            f"{date} {int(hour):02d}:00"
        )

        response = db_api_post("/departures", payload)
        if not response:
            db_log(
                f"DB OpenBoards: no response for EVA {eva} "
                f"{date} {int(hour):02d}:00."
            )
            continue

        board = _openboards_json(response)
        if not isinstance(board, dict):
            db_log(
                f"DB OpenBoards: invalid JSON response for EVA {eva} "
                f"{date} {int(hour):02d}:00."
            )
            continue

        if merged_board is None:
            merged_board = dict(board)

        board_departures = board.get("departures", [])
        if isinstance(board_departures, list):
            departures.extend(board_departures)

        board_stop_places = board.get("stopPlaces", [])
        if isinstance(board_stop_places, list):
            for stop_place in board_stop_places:
                if isinstance(stop_place, dict):
                    stop_eva = str(stop_place.get("evaNumber", "")).strip()
                    if stop_eva:
                        stop_places.setdefault(stop_eva, stop_place)
                        continue
                unkeyed_stop_places.append(stop_place)

    if merged_board is None:
        return None

    merged_board["departures"] = departures
    merged_board["stopPlaces"] = (
        list(stop_places.values()) + unkeyed_stop_places
    )
    data = merged_board

    with db_cache_lock:

        db_openboards_cache[cache_key] = {
            "timestamp": time.time(),
            "data": data
        }

    return data

def lookup_db_train(
    category,
    train_number,
    station_name,
    target_time=None
):
    """
    Legacy-compatible DB train lookup.

    This function is kept because older parts of TransitMatrix
    may still call it.

    It delegates to lookup_db_train_by_time().
    """

    if target_time is None:
        target_time = datetime.now()

    category = normalize(category).upper()
    train_number = str(train_number).strip()

    if not train_number:
        return None

    # Use configured EVA if available.
    # station_name is retained for backwards compatibility.
    old_station_name = config.STATION_NAME

    try:

        if station_name:
            config_station_name = station_name
        else:
            config_station_name = old_station_name

        # We do NOT modify config.
        # We only use it as the fallback station.

        destination = ""

        cache_key = (
            "LEGACY",
            category,
            train_number,
            normalize(config_station_name),
            target_time.strftime(
                "%y%m%d%H%M"
            )
        )

        with db_cache_lock:

            cached = db_train_cache.get(
                cache_key
            )

            if cached:

                age = (
                    time.time()
                    - cached["timestamp"]
                )

                if age < config.DB_CACHE_TIME:

                    return cached.get("data")

        evas = _configured_db_station_evas()
        if not evas:
            mapped_eva = get_db_station_eva(config_station_name)
            evas = _normalize_db_station_evas(mapped_eva)

        if not evas:

            return None

        result = None

        hours_to_check = [
            target_time - timedelta(hours=1),
            target_time,
            target_time + timedelta(hours=1)
        ]

        checked = set()

        for check_time in hours_to_check:

            key = (
                check_time.strftime("%y%m%d"),
                check_time.hour
            )

            if key in checked:
                continue

            checked.add(key)

            data = get_openboards_departures(
                evas,
                key[0],
                key[1]
            )

            if not data:
                continue

            result = parse_db_train_by_time(
                data,
                category,
                train_number,
                target_time
            )

            if result:
                break

        with db_cache_lock:

            db_train_cache[cache_key] = {
                "timestamp": time.time(),
                "data": result
            }

        if result:

            print(
                f"DB Train found: {result}"
            )

        else:

            print(
                f"DB Train not found: "
                f"{category} {train_number}"
            )

        return result

    except Exception as e:

        print(
            "Legacy DB lookup Error:",
            repr(e)
        )

        return None

def get_announcements(departures=None):

    update_announcement_line_cache(departures)

    with announcement_line_cache_lock:
        announcement_lines = set(
            announcement_line_cache.keys()
        )

    print(
        "Monitoring announcement lines:",
        ", ".join(sorted(announcement_lines))
    )

    url = (
        config.HVV_API_URL.rstrip("/")
        + "/gti/public/getAnnouncements"
    )

    payload = {
        "language": "de",
        "version": 63,
        "names": sorted(announcement_lines),
        "full": True,
        "showBroadcastRelevant": True,
    }

    body = json.dumps(
        payload,
        separators=(",", ":"),
        ensure_ascii=False
    )

    headers = {
        "geofox-auth-user": credentials.HVV_API_USER,
        "geofox-auth-signature": get_signature(body),
        "geofox-auth-type": "HmacSHA1",
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "TransitMatrix"
    }

    request = urllib.request.Request(
        url,
        data=body.encode("utf-8"),
        headers=headers,
        method="POST"
    )

    try:
        with urllib.request.urlopen(
            request,
            timeout=10
        ) as response:

            raw = response.read()

            return json.loads(
                raw.decode(
                    "utf-8",
                    errors="replace"
                )
            )

    except urllib.error.HTTPError as e:

        print(
            f"Announcements HTTP Error {e.code}."
        )

        if e.code in (429, 503):

            if e.code == 429:
                detail_text = "TOO MANY REQUESTS"
            else:
                detail_text = "SERVICE UNAVAILABLE"

            return {
                "announcements": [
                    {
                        "id": f"HTTP_{e.code}",
                        "description": (
                            f"HTTP ERROR {e.code} - "
                            f"{detail_text}"
                        ),
                        "locations": []
                    }
                ]
            }

        raise

    except urllib.error.URLError as e:

        print(
            "Announcements Networkerror",
            repr(e)
        )

        raise

    except json.JSONDecodeError as e:

        print(
            "Announcements JSON Error:",
            repr(e)
        )

        raise


def parse_announcements(data):

    result = []

    for announcement in data.get("announcements", []):

        text = announcement.get(
            "description",
            ""
        ).strip()

        locations = []
        seen_locations = set()

        for loc in announcement.get("locations", []):

            line = loc.get("line")

            if not line:
                continue

            location = {
                "line": normalize(line.get("name", "")),
                "direction": normalize(line.get("direction", "")),
                "origin": normalize(line.get("origin", "")),
                "begin": normalize(
                    loc.get("begin", {}).get("name", "")
                    if isinstance(loc.get("begin"), dict)
                    else ""
                ),
                "end": normalize(
                    loc.get("end", {}).get("name", "")
                    if isinstance(loc.get("end"), dict)
                    else ""
                ),
                "bothDirections": loc.get(
                    "bothDirections",
                    True
                )
            }

            # A line/direction combination only needs to occur once.
            location_key = (
                location["line"],
                location["direction"],
                location["bothDirections"]
            )

            if location_key in seen_locations:
                continue

            seen_locations.add(location_key)
            locations.append(location)

        result.append({
            "id": announcement.get("id", ""),
            "lines": locations,
            "text": text,
            "color": "red"
        })

    return result


def has_line_announcement(bus):
    if not line_announcements:
        return False

    bus_line = normalize(bus.get("linie", ""))
    bus_direction = normalize(bus.get("ziel", ""))

    if not bus_line:
        return False

    for announcement in line_announcements:
        for location in announcement.get("lines", []):
            # Check if it's a dictionary (API format) or a string (simple test format)
            if isinstance(location, dict):
                announcement_line = normalize(location.get("line", ""))
                both_directions = location.get("bothDirections", True)
                announcement_direction = normalize(location.get("direction", ""))
            else:
                announcement_line = normalize(str(location))
                both_directions = True
                announcement_direction = ""

            if announcement_line != bus_line:
                continue

            if both_directions:
                return True

            if announcement_direction:
                if announcement_direction == bus_direction:
                    return True
                if announcement_direction in bus_direction or bus_direction in announcement_direction:
                    return True

            if not announcement_direction:
                return True

    return False

def update_announcement_line_cache(departures):
    now = time.time()

    configured_lines = {
        normalize(str(line).strip())
        for line in config.MONITORED_LINES
        if str(line).strip()
    }

    with announcement_line_cache_lock:

        # Always keep configured lines
        for line in configured_lines:
            announcement_line_cache[line] = now

        # Add or refresh lines currently appearing
        # in the departure list.
        for departure in departures or []:
            line = departure.get("linie")

            if line:
                line = normalize(str(line).strip())

                if line:
                    announcement_line_cache[line] = now

        # Remove automatically discovered lines
        # after the configured cache lifetime.
        expired = [
            line
            for line, timestamp
            in announcement_line_cache.items()
            if (
                line not in configured_lines
                and now - timestamp > config.ANNOUNCEMENT_LINE_CACHE_TIME
            )
        ]

        for line in expired:
            del announcement_line_cache[line]

def draw_no_departures(matrix):
    global no_departures_blink
    global data_status

    if not no_departures_blink:
        return

    # Check if any bus data target contains NO STATION
    if data_status == "NO_STATION" or (bus_data and bus_data[0].get("ziel") == "NO STATION"):
        lines = [
            "STATION",
            "NICHT",
            "DEFINIERT",
            "",
            "CONFIG",
            "PRÜFEN"
        ]
    elif data_status == "NETWORK_ERROR":
        lines = [
            "NETZWERK",
            "FEHLER",
            "LOG PRÜFEN"
        ]
    elif data_status == "API_ERROR":
        lines = [
            "API",
            "FEHLER",
            "LOG PRÜFEN"
        ]
    elif data_status == "PROCESSING_ERROR":
        lines = [
            "DATEN",
            "FEHLER",
            "LOG PRÜFEN"
        ]
    else:
        lines = [
            "KEINE",
            "ABFAHRTEN",
            "GEPLANT"
        ]

    total_height = len(lines) * config.CHAR_HEIGHT + (len(lines) - 1) * 4
    start_y = (config.HEIGHT - total_height) // 2

    for i, text in enumerate(lines):
        width = len(text) * config.CHAR_WIDTH
        x = (config.WIDTH - width) // 2
        y = start_y + i * (config.CHAR_HEIGHT + 4)
        draw_text(matrix, x, y, text)

def get_message_text():

    global current_message

    if not messages:
        return ""

    if current_message >= len(messages):
        current_message = 0

    msg = messages[current_message]

    lines = msg.get("lines", [])
    text = msg.get("text", "")

    if lines:
        line_names = get_unique_announcement_lines(msg)

        if line_names:
            prefix = "!" + ",".join(line_names) + "!: "
        else:
            prefix = "!MELDUNG!:"
    else:
        prefix = "!MELDUNG!:"

    return prefix + text + " +++ "

def draw_message(matrix):
    global current_message

    if not messages:
        return

    if current_message >= len(messages):
        current_message = 0

    msg = messages[current_message]
    lines = msg.get("lines", [])

    if lines:
        line_names = get_unique_announcement_lines(msg)

        if line_names:
            header = "!" + ",".join(line_names) + ":"
        else:
            header = "!MELDUNG!:"
    else:
        header = "!MELDUNG!:"
    # ==========================================
    # Counter Logic (z.B. "1/2")
    # ==========================================
    total_msgs = len(messages)
    show_counter = False
    counter_text = ""
    counter_width = 0

    if total_msgs > 1:
        # Display the counter for 2 seconds, then hide it for 3 seconds.
        if int(time.time()) % 5 >= 3:
            show_counter = True
            counter_text = f"{current_message + 1}/{total_msgs}"
            counter_width = get_text_width(counter_text)

    # Calculate how much space remains for the header.
    available_pixels = config.WIDTH
    if show_counter:
        available_pixels -= (counter_width + 2) # Deduct space for the meter + some clearance.

    max_header_chars = available_pixels // config.CHAR_WIDTH

    # ==========================================
    # DRAW HEADER (LINES)
    # ==========================================
    if get_text_width(header) > available_pixels:
        header_display = get_scroll_text(
            header,
            message_scroll_offset,
            max_header_chars
        )
    else:
        header_display = header

    # Header in red (ColorCode.DELAY)
    draw_text(matrix, 0, 48, header_display, config.ColorCode.DELAY)

    # Show Counter
    if show_counter:
        counter_x = config.WIDTH - counter_width
        draw_text(matrix, counter_x, 48, counter_text, config.ColorCode.DEFAULT)

    # ==========================================
    # SCROLL MESSAGE TEXT
    # ==========================================
    text = normalize(msg.get("text", "")) + " +++ "
    text_scroll = get_scroll_text(
        text,
        message_scroll_offset,
        10
    )
    draw_text(matrix, 0, 56, text_scroll, config.ColorCode.DELAY)

# DISPLAY

def draw_reload_bar(matrix):
    global reload_progress
    global data_status

    # Clear bottom row
    for x in range(config.WIDTH):
        set_pixel(matrix, x, config.HEIGHT - 1, 0)

    # Set red for any error status, green for normal operation
    if data_status != "OK":
        bar_color = config.ColorCode.DELAY
    else:
        bar_color = config.ColorCode.OK

    # Draw progress bar
    for x in range(reload_progress):
        set_pixel(matrix, x, config.HEIGHT - 1, bar_color)

def update_display():
    matrix = create_matrix()
    global reload_progress
    global last_update_time
    global reload_start_time

    if show_station_header and station_names:
        draw_text(
            matrix,
            0,
            0,
            normalize(station_names[0])
        )

    # Check if the first bus entry contains an error/no data flag
    if bus_data and bus_data[0].get("nodata"):
        draw_no_departures(matrix)
    else:
        max_departures = 3 if show_station_header else 4

        if messages:
            max_departures = 3

        for i, bus in enumerate(bus_data[:max_departures]):
            draw_bus_block(
                matrix,
                i,
                bus
            )

        if messages:
            draw_message(matrix)

    draw_reload_bar(matrix)
    show_matrix(matrix)

def update_data():
    global bus_data
    global data_status
    global station_names
    global show_station_header
    global reload_start_time
    global reload_progress
    global needs_render
    global next_reload_pixel_time

    while True:
        print("Loading departures...")
        data = []

        try:
            data = get_hvv_data()

            # Check if the returned data indicates an error state
            if data and data[0].get("nodata"):
                if data[0].get("ziel") == "NO STATION":
                    data_status = "NO_STATION"
                else:
                    data_status = data[0].get("error_status", "API_ERROR")
            else:
                data_status = "OK"

        except Exception as e:
            hvv_log(
                f"Departure update failed ({type(e).__name__}): {e}"
            )
            data_status = "PROCESSING_ERROR"
            data = [{
                "linie": "",
                "ziel": "PROCESSING ERROR",
                "plan": "",
                "zeit": "",
                "nodata": True,
                "error_status": data_status
            }]

        station_names = []

        for bus in data:
            name = bus.get("station", {}).get("name", "")
            if name and name not in station_names:
                station_names.append(name)

        show_station_header = len(station_names) > 1

        data = remove_duplicates(data)

        if data:
            bus_data = data
            reload_start_time = time.time()
            reload_progress = config.WIDTH
            next_reload_pixel_time = reload_start_time + (config.DATA_UPDATE / config.WIDTH)
            needs_render = True
            print_terminal(data)

        else:

            reload_start_time = time.time()
            reload_progress = config.WIDTH
            next_reload_pixel_time = reload_start_time + (config.DATA_UPDATE / config.WIDTH)

            bus_data = [

                {

                    "linie": "",

                    "ziel": "KEINE",

                    "plan": "",

                    "zeit": "",

                    "nodata": True

                },

                {

                    "linie": "",

                    "ziel": "ABFAHRTEN",

                    "plan": "",

                    "zeit": "",

                    "nodata": True

                },

                {

                    "linie": "",

                    "ziel": "GEPLANT",

                    "plan": "",

                    "zeit": "",

                    "nodata": True

                }

            ]

        time.sleep(
            config.DATA_UPDATE
        )
def update_messages(departures):
    global messages
    global line_announcements

    try:
        data = get_announcements(departures)

        parsed = parse_announcements(data)

        # All updates for the announcement ticker
        messages = parsed

        # Regardless of the ! at the departures
        line_announcements = parsed

        print(
            "Announcement loaded:",
            len(messages)
        )

        for announcement in line_announcements:
            print(
                "  Announcement:",
                announcement.get("text", "")[:100]
            )

            for location in announcement.get("lines", []):
                print(
                    "    Line:",
                    location.get("line"),
                    "| Direction:",
                    location.get("direction"),
                    "| Both:",
                    location.get("bothDirections")
                )

    except Exception as e:

        print(
            "Announcements could not be loaded:",
            e
        )

        messages = []
        line_announcements = []

def get_unique_announcement_lines(announcement):
    """Return each affected line only once for the announcement ticker."""

    unique_lines = []
    seen = set()

    for location in announcement.get("lines", []):
        line = normalize(location.get("line", ""))

        if not line:
            continue

        if line in seen:
            continue

        seen.add(line)
        unique_lines.append(line)

    return unique_lines

def update_messages_loop():
    while True:
        # Pass the global bus_data directly!
        update_messages(bus_data)
        time.sleep(60)

# CENTRAL ANIMATION & RENDERING CLOCK

def ensure_scroll_arrays():

    while len(scroll_offset) < len(bus_data):
        scroll_offset.append(0)

    while len(scroll_wait) < len(bus_data):
        scroll_wait.append(0)

    while len(time_scroll_offset) < len(bus_data):
        time_scroll_offset.append(0)

    while len(line_scroll_offset) < len(bus_data):
        line_scroll_offset.append(0)

def update_brightness():

    global matrix_led
    global current_brightness

    if matrix_led is None:
        return

    hour = datetime.now().hour

    if hour >= config.NIGHT_START or hour < config.NIGHT_END:
        brightness = config.NIGHT_BRIGHTNESS
    else:
        brightness = config.DAY_BRIGHTNESS

    if current_brightness != brightness:

        matrix_led.brightness = brightness

        current_brightness = brightness

        print(
            f"Brightness set to {brightness}%"
        )


def init_led():

    global matrix_led
    global led_canvas
    global current_brightness

    if RGBMatrixOptions is None:
        print("ERROR: rgbmatrix library missing.")
        exit(1)

    if os.geteuid() != 0:
        print("ERROR: Run LED mode with sudo.")
        exit(1)

    options = RGBMatrixOptions()

    options.rows = 64
    options.cols = 64
    options.chain_length = 1
    options.parallel = 1

    options.hardware_mapping = "regular"
    options.gpio_slowdown = 3

    matrix_led = RGBMatrix(options=options)

    current_brightness = None

    update_brightness()

    led_canvas = matrix_led.CreateFrameCanvas()

def show_led(matrix):

    global matrix_led
    global led_canvas

    if matrix_led is None or led_canvas is None:
        return

    frame = led_canvas

    rgb = {
        config.ColorCode.DEFAULT: hex_to_rgb(config.HEX_COLORS[config.ColorCode.DEFAULT]),
        config.ColorCode.DELAY: hex_to_rgb(config.HEX_COLORS[config.ColorCode.DELAY]),
        config.ColorCode.OK: hex_to_rgb(config.HEX_COLORS[config.ColorCode.OK]),
        config.ColorCode.SBAHN: hex_to_rgb(config.HEX_COLORS[config.ColorCode.SBAHN]),
        config.ColorCode.UBAHN: hex_to_rgb(config.HEX_COLORS[config.ColorCode.UBAHN]),
        config.ColorCode.AKN: hex_to_rgb(config.HEX_COLORS[config.ColorCode.AKN]),
        config.ColorCode.WHITE: hex_to_rgb(config.HEX_COLORS[config.ColorCode.WHITE]),
        config.ColorCode.SEV: hex_to_rgb(config.HEX_COLORS[config.ColorCode.SEV]),
        config.ColorCode.REGIO: hex_to_rgb(config.HEX_COLORS[config.ColorCode.REGIO]),
        config.ColorCode.MESSAGE: hex_to_rgb(config.HEX_COLORS[config.ColorCode.MESSAGE]),
        config.ColorCode.FLX: hex_to_rgb(config.HEX_COLORS[config.ColorCode.FLX]),
    }

    for y in range(config.HEIGHT):

        for x in range(config.WIDTH):

            value = matrix[y][x]

            if value in rgb:
                r, g, b = rgb[value]
            else:
                r, g, b = 0, 0, 0

            frame.SetPixel(
                x,
                y,
                r,
                g,
                b
            )

    led_canvas = matrix_led.SwapOnVSync(frame)
def check_delays():

    limit = 3 if show_station_header else 4

    for bus in bus_data[:limit]:

        if not bus.get("delay_found", False):
            continue

        zeit = normalize(
            bus.get("zeit", "")
        ).lower()

        # Ignore delay if already NOW
        if (
            "sofort" in zeit
            or "jetzt" in zeit
            or "now" in zeit
        ):
            continue

        return True

    return False

def master_render_loop():
    global blink_state
    global time_display_mode
    global no_departures_blink
    global message_scroll_offset
    global current_message
    global last_reload_time
    global reload_progress
    global needs_render
    global next_reload_pixel_time

    if needs_render:
        needs_render = False

    last_scroll_time = 0
    last_message_scroll_time = 0
    last_blink_time = 0
    last_mode_time = 0
    last_no_departures_blink = 0

    scroll_interval = 0.4
    message_scroll_interval = 0.25
    blink_interval = 0.5
    no_data_blink_interval = 1.0
    mode_interval = 2.0

    while True:
        current_time = time.time()
        update_brightness()
        needs_redraw = False

        # RELOAD-BAR
        if current_time >= next_reload_pixel_time:
            reload_progress -= 1
            if reload_progress < 0:
                reload_progress = 0
            next_reload_pixel_time += config.DATA_UPDATE / config.WIDTH
            needs_redraw = True

        # SCROLL DEPARTURES & LINES
        if current_time - last_scroll_time >= scroll_interval:
            last_scroll_time = current_time
            needs_redraw = True

            if bus_data:
                ensure_scroll_arrays()

                max_departures = 3 if show_station_header else 4

                # Limit animated departures when messages exist
                if messages:
                    max_departures = 3

                # Determine space for line display
                line_pixel_space = config.WIDTH - (5 * config.CHAR_WIDTH)

                for i, bus in enumerate(bus_data[:max_departures]):
                    # Line scrolling
                    line = normalize(bus.get("linie", ""))
                    if get_text_width(line) > line_pixel_space:
                        line_scroll_offset[i] += 1
                        if line_scroll_offset[i] >= len(line + "   "):
                            line_scroll_offset[i] = 0

                    # Destination Scrolling
                    if scroll_wait[i] > 0:
                        scroll_wait[i] -= 1
                    else:
                        ziel = normalize(bus.get("ziel", ""))
                        if len(ziel) >= config.WIDTH // config.CHAR_WIDTH:
                            scroll_offset[i] += 1
                            if scroll_offset[i] >= len(ziel + "   "):
                                scroll_offset[i] = 0
                                scroll_wait[i] = 8
                        else:
                            scroll_offset[i] = 0

        # SCROLL FOR INFORMATION MESSAGE
        if current_time - last_message_scroll_time >= message_scroll_interval:
            last_message_scroll_time = current_time

            if len(messages) > 0:
                if current_message >= len(messages):
                    current_message = 0

                msg = messages[current_message]
                message_scroll_offset += 1

                full_scroll_text = normalize(msg.get("text", "")) + " +++ "

                if message_scroll_offset >= len(full_scroll_text) * 2:
                    message_scroll_offset = 0
                    current_message += 1

                    if current_message >= len(messages):
                        current_message = 0

                needs_redraw = True

        # NORMAL FLASHING
        if current_time - last_blink_time >= blink_interval:
            last_blink_time = current_time
            blink_state = not blink_state
            needs_redraw = True

        # FLASHING INDICATE NO TRAIN DEPARTURES
        if bus_data and bus_data[0].get("nodata"):
            if current_time - last_no_departures_blink >= no_data_blink_interval:
                last_no_departures_blink = current_time
                no_departures_blink = not no_departures_blink
                needs_redraw = True

        # TIME / MINUTE CHANGE
        if current_time - last_mode_time >= mode_interval:
            last_mode_time = current_time

            if check_delays():
                time_display_mode = (time_display_mode + 1) % 4
            else:
                time_display_mode = 3 if time_display_mode == 0 else 0

            needs_redraw = True

        # RENDER
        if needs_redraw:
            try:
                if config.DISPLAY_MODE == "WINDOW":
                    window.after(0, update_display)
                else:
                    update_display()
            except Exception as e:
                print("Render Error:", repr(e))
                time.sleep(1)
                continue

        time.sleep(0.05)

# NORMALIZE TEXT

def normalize(text):

    replacements = {
        "ç": "Ç",
        "ó": "Ó",
        "Ó": "Ó",
        "é": "É",
        "É": "É",
        "è": "È",
        "È": "È",

        "ä": "Ä",
        "ö": "Ö",
        "ü": "Ü",
        "ß": "SS",
    }

    for old, new in replacements.items():
        text = text.replace(old, new)

    return (
        text
        .replace("_", " ")
        .replace("#ddb", "")
        .upper()
    )

if __name__ == "__main__":

    # CLEAN OLD DB FILES BEFORE START

    cleanup_openboards_debug_file()

    # CLEAN ON NORMAL PYTHON EXIT

    atexit.register(
        cleanup_openboards_debug_file
    )

    try:

        # ==================================================
        # DISPLAY INITIALIZATION
        # ==================================================

        if config.DISPLAY_MODE == "LED":

            init_led()

        elif config.DISPLAY_MODE == "WINDOW":

            create_window()

        else:

            raise ValueError(
                f"Invalid DISPLAY_MODE: "
                f"{config.DISPLAY_MODE}"
            )

        # ==================================================
        # DATA THREAD
        # ==================================================

        threading.Thread(
            target=update_data,
            name="TransitMatrix-Data",
            daemon=True
        ).start()

        # ==================================================
        # ANNOUNCEMENT THREAD
        # ==================================================

        threading.Thread(
            target=update_messages_loop,
            name="TransitMatrix-Messages",
            daemon=True
        ).start()

        # ==================================================
        # RENDER THREAD
        # ==================================================

        threading.Thread(
            target=master_render_loop,
            name="TransitMatrix-Render",
            daemon=True
        ).start()

        # ==================================================
        # MAIN LOOP
        # ==================================================

        if (
            config.DISPLAY_MODE == "WINDOW"
            and window is not None
        ):

            window.mainloop()

        elif config.DISPLAY_MODE == "LED":

            while True:

                time.sleep(1)

    except KeyboardInterrupt:

        print(
            "\nProgram stopped by user."
        )

    except Exception as e:

        print(
            "\nFatal error:",
            repr(e)
        )

    finally:

        print(
            "Cleaning up DB OpenBoards debug file..."
        )

        cleanup_openboards_debug_file()

        print(
            "DB OpenBoards debug file cleaned up."
        )