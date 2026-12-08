#!/usr/bin/env python3
"""Show the cover art of whatever is playing on Spotify on a 64x64 RGB matrix.

Hardware: Raspberry Pi Zero WH + Adafruit Triple LED Matrix Bonnet (Port 1)
+ Adafruit 64x64 panel. Run with sudo, using the Python inside the "env"
folder where the matrix driver was installed:

    sudo ~/env/bin/python3 nowplaying.py

Requires config.json next to this file (create it with spotify_auth.py).

Two looks, switched with "spinning_disc" in settings.json:
  0 = the square cover, still.
  1 = the cover as a round disc that spins while music plays, coasts to a
      stop when you pause, and spins back up when you resume.

Extras, each with its own switch in settings.json: a progress line that fills
as the track plays, and when idle a clock over the recently shown covers, with
the weather outside, the date, a basketball team's score and next game, and a
savings fund taking turns.
"""

import calendar
import collections
import functools
import io
import json
import math
import os
import random
import signal
import sys
import threading
import time

import requests
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter
from rgbmatrix import RGBMatrix, RGBMatrixOptions

# ----- Settings -------------------------------------------------------------
# Every adjustable value lives in settings.json, next to this file. The program
# creates that file the first time it runs. Edit it while the program is
# running (nano ~/nowplaying/settings.json) and changes apply within a second
# or two. The values below are only the starting defaults.
DEFAULT_SETTINGS = {
    # Picture: applied instantly.
    "brightness": 40,
    "saturation": 115,
    "contrast": 100,
    "midtones": 100,
    "sharpness": 100,
    # Spinning disc: applied instantly.
    "spinning_disc": 0,
    "spin_rpm": 10,
    "spin_fps": 15,
    "spin_start_seconds": 2,
    "spin_stop_seconds": 4,
    # Extras: applied instantly.
    "progress_line": 1,
    "progress_dog": 1,
    "progress_rainbow": 0,
    "playing_clock": 0,
    "playing_clock_seconds": 3,
    "idle_clock": 1,
    "idle_dog": 1,
    "idle_weather": 1,
    "idle_date": 1,
    "idle_scores": 1,
    "team": "NYK",
    "fund_url": "",
    # Timing: applied instantly.
    "poll_seconds": 5,
    "idle_blank_seconds": 300,
    # Panel driver: the program restarts itself (a few seconds of dark panel).
    "pwm_bits": 8,
    "refresh_limit_hz": 65,
    "pwm_dither_bits": 0,
    "gpio_slowdown": 0,
    "show_refresh_rate": 0,
}
LIMITS = {
    "brightness": (1, 100),
    "saturation": (0, 300),
    "contrast": (0, 300),
    "midtones": (25, 400),
    "sharpness": (0, 400),
    "spinning_disc": (0, 1),
    "spin_rpm": (1, 45),
    "spin_fps": (2, 30),
    "spin_start_seconds": (0, 20),
    "spin_stop_seconds": (0, 30),
    "progress_line": (0, 1),
    "progress_dog": (0, 1),
    "progress_rainbow": (0, 1),
    "playing_clock": (0, 1),
    "playing_clock_seconds": (0, 3600),
    "idle_clock": (0, 1),
    "idle_dog": (0, 1),
    "idle_weather": (0, 1),
    "idle_date": (0, 1),
    "idle_scores": (0, 1),
    "poll_seconds": (1, 60),
    "idle_blank_seconds": (10, 86400),
    "pwm_bits": (1, 11),
    "refresh_limit_hz": (0, 1000),
    "pwm_dither_bits": (0, 2),
    "gpio_slowdown": (0, 4),
    "show_refresh_rate": (0, 1),
}
GUIDE = {
    "brightness": "1 to 100. Overall light output.",
    "saturation": "0 to 300. 100 = unchanged, higher = more vivid colors.",
    "contrast": "0 to 300. 100 = unchanged, higher = darker darks and brighter brights.",
    "midtones": "25 to 400. 100 = unchanged, higher lifts dark covers.",
    "sharpness": "0 to 400. 100 = unchanged, higher = crisper edges.",
    "spinning_disc": "0 = still square cover, 1 = round disc that spins while playing.",
    "spin_rpm": "1 to 45. Turns per minute at full speed. A real record is 33.",
    "spin_fps": "2 to 30. Animation frames per second. Lower is easier on the Pi.",
    "spin_start_seconds": "0 to 20. How long the disc takes to reach full speed.",
    "spin_stop_seconds": "0 to 30. How long the disc coasts before it stops on pause.",
    "progress_line": "0 = off, 1 = a line that fills as the track plays.",
    "progress_dog": "0 = off, 1 = a golden dachshund leads the progress line.",
    "progress_rainbow": "0 = white progress line, 1 = rainbow.",
    "playing_clock": "0 = off, 1 = the same clock as when idle (time, weather, score) over the cover while music plays, with the progress bar along the bottom.",
    "playing_clock_seconds": "0 and up. Seconds of uninterrupted playing before that clock appears. Play, pause, skip or seek starts the count again.",
    "idle_clock": "0 = dark panel when idle, 1 = clock over the recently shown covers.",
    "idle_dog": "0 = off, 1 = the dachshund digs out of an edge of the idle clock, trots along it and digs back in.",
    "idle_weather": "0 = off, 1 = the weather outside and the temperature in Fahrenheit on the idle clock.",
    "idle_date": "0 = off, 1 = today's date on the idle clock, after the weather.",
    "idle_scores": "0 = off, 1 = your team's live game, or else its last game and then its next one (when, and home or away), on the clock, taking turns with the weather.",
    "team": "The NBA team to follow, as three letters in quotes, like \"NYK\", \"BOS\" or \"LAL\". The README lists them all.",
    "fund_url": "Private web address, in quotes, of a savings fund to show on the clock, taking turns with the weather and score. \"\" = off. Never shown in the log.",
    "poll_seconds": "1 to 60. How often to ask Spotify what is playing.",
    "idle_blank_seconds": "10 and up. Idle (clock or dark panel) after this long with nothing playing.",
    "pwm_bits": "1 to 11. Color depth. Higher = smoother shading, slower redraw. RESTARTS.",
    "refresh_limit_hz": "0 = no lock. Fixed redraws per second for steady brightness. RESTARTS.",
    "pwm_dither_bits": "0, 1 or 2. Draws faint shades less often to gain speed. RESTARTS.",
    "gpio_slowdown": "0 to 4. 0 suits a Pi Zero, 1 a Zero 2. Raise if the image is scrambled. RESTARTS.",
    "show_refresh_rate": "0 = off, 1 = print the live redraw rate (Hz). RESTARTS.",
    "RESTARTS": "The program restarts itself to apply these. The panel goes dark for a few seconds.",
}
# The NBA teams the "team" setting can name. For each: the short name ESPN's
# scoreboard uses, then two team colors (roughly; tuned to show up on LEDs)
# for its name and for the line under the score.
TEAMS = {
    "ATL": ("ATL", (225, 68, 52), (196, 214, 0)), "BOS": ("BOS", (0, 150, 60), (186, 150, 83)),
    "BKN": ("BKN", (255, 255, 255), (120, 120, 120)), "CHA": ("CHA", (0, 140, 160), (90, 60, 180)),
    "CHI": ("CHI", (206, 17, 65), (255, 255, 255)), "CLE": ("CLE", (170, 20, 70), (253, 187, 48)),
    "DAL": ("DAL", (0, 100, 220), (187, 196, 202)), "DEN": ("DEN", (254, 197, 36), (40, 80, 160)),
    "DET": ("DET", (200, 16, 46), (29, 66, 138)), "GSW": ("GS", (255, 199, 44), (29, 66, 138)),
    "HOU": ("HOU", (206, 17, 65), (196, 206, 211)), "IND": ("IND", (253, 187, 48), (30, 70, 150)),
    "LAC": ("LAC", (200, 16, 46), (29, 66, 148)), "LAL": ("LAL", (253, 185, 39), (120, 60, 180)),
    "MEM": ("MEM", (93, 118, 169), (253, 187, 48)), "MIA": ("MIA", (200, 20, 60), (249, 160, 27)),
    "MIL": ("MIL", (0, 130, 60), (240, 235, 210)), "MIN": ("MIN", (50, 120, 190), (120, 190, 32)),
    "NOP": ("NO", (180, 151, 90), (227, 24, 55)), "NYK": ("NY", (245, 132, 38), (0, 107, 182)),
    "OKC": ("OKC", (0, 125, 195), (239, 59, 36)), "ORL": ("ORL", (0, 125, 197), (196, 206, 211)),
    "PHI": ("PHI", (0, 107, 182), (237, 23, 76)), "PHX": ("PHX", (229, 95, 32), (90, 50, 140)),
    "POR": ("POR", (224, 58, 62), (255, 255, 255)), "SAC": ("SAC", (120, 70, 180), (140, 150, 160)),
    "SAS": ("SA", (196, 206, 211), (255, 255, 255)), "TOR": ("TOR", (206, 17, 65), (160, 160, 165)),
    "UTA": ("UTAH", (255, 200, 40), (120, 60, 180)), "WAS": ("WSH", (227, 24, 55), (0, 60, 150)),
}
TEAM_CODES = {espn: code for code, (espn, _, _) in TEAMS.items()}     # ESPN's name to ours.
RESTART_KEYS = {
    "pwm_bits", "refresh_limit_hz", "pwm_dither_bits", "gpio_slowdown", "show_refresh_rate",
}
# ----------------------------------------------------------------------------

SIZE = 64
DISC_SOURCE = 128        # The disc is rotated at this size, then shrunk, for smooth edges.
DISC_STEP = 2            # Degrees between stored disc positions (180 per turn).
HERE = os.path.dirname(os.path.abspath(__file__))
BAR = 2                  # Height of the progress bar under the still cover, in pixels.
RING_WIDTH = 1.5         # Width of the progress ring around the disc, in pixels.
RING_GAP = 1.5           # Dark gap between the disc and its ring.
GRID = 4                 # The idle clock sits on GRID x GRID recent covers.
TILE = SIZE // GRID
CLOCK_DIM = 0.3          # Brightness of the covers behind the clock, so the digits stand out.
PLAYING_DIM = 0.5        # Brightness of the cover behind the clock while music plays.
SEEK_SECONDS = 5         # A jump in the track bigger than this counts as a seek.
CONFIG_PATH = os.path.join(HERE, "config.json")
HISTORY_PATH = os.path.join(HERE, "history.png")
SETTINGS_PATH = os.path.join(HERE, "settings.json")
# The weather needs no account. The place is guessed from the internet address,
# so it is the right town or one nearby, not the exact house.
PLACE_URL = "https://ipinfo.io/json"
WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
WEATHER_SECONDS = 600    # How often to look the weather up while idle.
WEATHER_STALE = 7200     # Weather older than this is not shown.
# Scores come from ESPN's public scoreboard: free, no account, but unofficial,
# so it may change without notice. The team to follow is the "team" setting.
SCORES_URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"
SEASON_URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams/{}/schedule"
SEASON_SECONDS = 3 * 3600        # How often to read the season schedule again.
NET_TIMEOUT = 60         # Seconds to wait on the weather and scores. A busy Pi Zero can take
                         # a long time just to open a secure connection.
RIVAL_COLOR = (175, 185, 205)
LIVE_COLOR = (255, 60, 50)
SCORES_STALE = 12 * 3600 # Last and next game older than this are not shown.
TURN_SECONDS = 8         # How long the weather, the date, each game and the fund stay up.
DATE_COLOR = (255, 90, 80)       # The weekday, red like the top of a calendar page.
FUND_SECONDS = 60        # How often to ask for the savings fund.
FUND_MAX = 99999         # The most dollars the fund card has room for.
FUND_COLOR = (255, 185, 60)
PAN_SECONDS = 1.0        # How long the fund's text takes to slide to the last deposit.
TOKEN_URL = "https://accounts.spotify.com/api/token"
NOW_PLAYING_URL = (
    "https://api.spotify.com/v1/me/player/currently-playing?additional_types=episode"
)


class LoginRejected(Exception):
    """Spotify refused the saved login."""


def log(message):
    print(time.strftime("%H:%M:%S"), message, flush=True)


def load_config():
    try:
        with open(CONFIG_PATH) as f:
            return json.load(f)
    except FileNotFoundError:
        sys.exit("config.json not found. Run: python3 spotify_auth.py")


def save_config(config):
    with open(CONFIG_PATH, "w") as f:
        json.dump(config, f, indent=2)


class Settings:
    """All settings, kept in settings.json and re-read when the file changes."""

    def __init__(self):
        self.values = dict(DEFAULT_SETTINGS)
        self.mtime = None
        loaded = self._read()
        if loaded is None:
            self._write()                 # No file yet, or unreadable: start fresh.
        else:
            self.values = self._clean(loaded)
            if any(key not in loaded for key in DEFAULT_SETTINGS) or loaded.get("_guide") != GUIDE:
                self._write()             # Older file: add the newer settings to it.
        self._remember_mtime()

    def _read(self):
        try:
            with open(SETTINGS_PATH) as f:
                loaded = json.load(f)
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as err:
            log(f"settings.json has a typo, keeping the previous values: {err}")
            return None
        return loaded if isinstance(loaded, dict) else None

    def _clean(self, loaded):
        values = dict(self.values)
        for key, (low, high) in LIMITS.items():
            if key not in loaded:
                continue
            try:
                values[key] = int(min(high, max(low, round(float(loaded[key])))))
            except (TypeError, ValueError):
                log(f"settings.json: {key} must be a number, keeping {values[key]}")
        if "team" in loaded:
            team = str(loaded["team"]).strip().upper()
            if team in TEAMS:
                values["team"] = team
            else:
                log(f"settings.json: team must be one of {' '.join(sorted(TEAMS))}, "
                    f"keeping {values['team']}")
        if "fund_url" in loaded:
            url = loaded["fund_url"]
            # The address is private, so it is never part of a log line.
            if isinstance(url, str) and (not url.strip() or url.strip().startswith("https://")):
                values["fund_url"] = url.strip()
            else:
                log("settings.json: fund_url must be an https address in quotes, keeping the old one")
        return values

    def _write(self):
        try:
            content = dict(self.values)
            content["_guide"] = GUIDE
            with open(SETTINGS_PATH, "w") as f:
                json.dump(content, f, indent=2)
                f.write("\n")
            # The program runs as root. Hand the file to the folder's owner
            # so it can be edited without sudo.
            owner = os.stat(HERE)
            os.chown(SETTINGS_PATH, owner.st_uid, owner.st_gid)
        except OSError as err:
            log(f"Could not write settings.json, using values in memory: {err}")

    def _remember_mtime(self):
        try:
            self.mtime = os.stat(SETTINGS_PATH).st_mtime
        except OSError:
            self.mtime = None

    def changed(self):
        """Reload if the file changed. Returns the set of settings that differ."""
        try:
            mtime = os.stat(SETTINGS_PATH).st_mtime
        except OSError:
            return set()
        if mtime == self.mtime:
            return set()
        self.mtime = mtime
        loaded = self._read()
        if loaded is None:
            return set()
        values = self._clean(loaded)
        differ = {key for key in values if values[key] != self.values[key]}
        self.values = values
        return differ


# ----- Picture --------------------------------------------------------------

def style(image, values, size=SIZE):
    """Scale a cover to a square of the given size and apply the picture settings."""
    image = image.resize((size, size), Image.LANCZOS)
    if values["sharpness"] != 100:
        image = ImageEnhance.Sharpness(image).enhance(values["sharpness"] / 100)
    if values["contrast"] != 100:
        image = ImageEnhance.Contrast(image).enhance(values["contrast"] / 100)
    if values["saturation"] != 100:
        image = ImageEnhance.Color(image).enhance(values["saturation"] / 100)
    if values["midtones"] != 100:
        power = 100 / values["midtones"]
        table = [round(255 * (i / 255) ** power) for i in range(256)]
        image = image.point(table * 3)
    return image


def make_disc_mask(inset=0.0):
    """White where the disc shows, black outside it and at the center hole.
    inset shrinks the disc by that many panel pixels, to make room for the ring."""
    big = SIZE * 4
    mask = Image.new("L", (big, big), 0)
    draw = ImageDraw.Draw(mask)
    edge = inset * 4
    draw.ellipse((edge, edge, big - 1 - edge, big - 1 - edge), fill=255)
    hole = big * 0.035                       # About 2 pixels wide on the panel.
    middle = (big - 1) / 2
    draw.ellipse((middle - hole, middle - hole, middle + hole, middle + hole), fill=0)
    return mask.resize((SIZE, SIZE), Image.LANCZOS)


def make_ring():
    """White on a thin band at the very edge of the panel's circle."""
    big = SIZE * 4
    mask = Image.new("L", (big, big), 0)
    draw = ImageDraw.Draw(mask)
    draw.ellipse((0, 0, big - 1, big - 1), fill=255)
    edge = RING_WIDTH * 4
    draw.ellipse((edge, edge, big - 1 - edge, big - 1 - edge), fill=0)
    return mask.resize((SIZE, SIZE), Image.LANCZOS)


def make_angles():
    """Each pixel's place around the clock face: 0 at 12 o'clock, 255 just before it."""
    middle = (SIZE - 1) / 2
    return Image.frombytes("L", (SIZE, SIZE), bytes(
        int(math.atan2(x - middle, middle - y) % math.tau / math.tau * 256)
        for y in range(SIZE) for x in range(SIZE)
    ))


DISC_MASK = make_disc_mask()
DISC_MASK_RINGED = make_disc_mask(RING_WIDTH + RING_GAP)
RING = make_ring()
ANGLES = make_angles()
BLACK = Image.new("RGB", (SIZE, SIZE))
WHITE = Image.new("RGB", (SIZE, SIZE), (255, 255, 255))
FULL = Image.new("L", (SIZE, SIZE), 255)
# The rainbow, once running round the clock face for the ring and once running
# left to right for the bar.
RAINBOW_ROUND = Image.merge("HSV", (ANGLES, FULL, FULL)).convert("RGB")
RAINBOW_ACROSS = Image.merge("HSV", (
    Image.frombytes("L", (SIZE, 1), bytes(x * 256 // SIZE for x in range(SIZE))).resize((SIZE, SIZE)),
    FULL, FULL)).convert("RGB")


@functools.lru_cache(maxsize=2)
def ring_mask(lit):
    """The ring, bright for the first lit/256 of the way round and faint after."""
    return ImageChops.multiply(RING, ANGLES.point([255] * lit + [40] * (256 - lit)))


# The dachshund, facing right: a cream long-haired miniature with feathered
# ears and a plumed tail. C cream coat, E golden ear, W pale fluff on the tail,
# chest, belly and paws, R collar, K eye, N nose, . nothing.
DOG_ROWS = [
    ".WC.........CCC..",
    "WCC........ECKCC.",
    ".CC........EECCCN",
    "..CCCCCCCCREECCC.",
    "..CCCCCCCCREEWW..",
    "..CCCCCCCCCEWWW..",
    "..WCWWWWWWCWW....",
    "..CC.....CC......",
]
# The paws, in the two steps of its trot: stretched out, then gathered in.
DOG_PAWS = [
    ".WW.......WW.....",
    "...WW...WW.......",
]
DOG_PACE = 5             # Steps of the trot per second.
DOG_COLORS = {
    "C": (245, 205, 130), "E": (205, 140, 60), "W": (255, 238, 200),
    "R": (170, 25, 40), "K": (0, 0, 0), "N": (45, 20, 10),
}


def pixels(rows, colors):
    """A small see-through picture from rows of letters, one letter per pixel."""
    picture = Image.new("RGBA", (len(rows[0]), len(rows)), (0, 0, 0, 0))
    for y, row in enumerate(rows):
        for x, char in enumerate(row):
            if char != ".":
                picture.putpixel((x, y), colors[char] + (255,))
    return picture


def outlined(picture):
    """The picture with a dark outline one pixel wide, so it shows up on anything."""
    roomy = Image.new("RGBA", (picture.width + 2, picture.height + 2), (0, 0, 0, 0))
    roomy.paste(picture, (1, 1))
    edged = Image.new("RGBA", roomy.size, (0, 0, 0, 0))
    edged.putalpha(roomy.getchannel("A").filter(ImageFilter.MaxFilter(3)))
    edged.alpha_composite(roomy)
    return edged


def make_dog(paws):
    return outlined(pixels(DOG_ROWS + [paws], DOG_COLORS))


DOGS = [make_dog(paws) for paws in DOG_PAWS]         # One picture per step of the trot.
DOG = DOGS[0]
DOG_ORBIT = (SIZE - DOG.height) / 2      # How far from the middle the dog's body is.
# Half the dog's length, counted in the 256 steps of the ring.
DOG_LEAD = round(DOG.width / 2 / DOG_ORBIT / math.tau * 256)


DOGS_LEFT = [dog.transpose(Image.FLIP_LEFT_RIGHT) for dog in DOGS]
DIG_SECONDS = 2.2        # How long the dog takes to dig its way out of an edge, or back in.
TROT_SPEED = 6           # Pixels per second it trots along an edge of the idle clock.
EDGE_TURNS = [None, Image.ROTATE_90, Image.ROTATE_180, Image.ROTATE_270]
DIRT = [(150, 95, 45), (195, 135, 70), (110, 70, 35)]
# The dog facing right, by (step of its trot, tilt): tilt 1 is nose up, the way
# it climbs out of a hole, and -1 is nose down, the way it digs and dives in.
TILTED = {(step, tilt): DOGS[step].rotate(30 * tilt, resample=Image.NEAREST, expand=True)
          for step in (0, 1) for tilt in (-1, 0, 1)}
TILTED = {key: dog.crop(dog.getbbox()) for key, dog in TILTED.items()}    # No empty margins.
TILTED_LEFT = {key: dog.transpose(Image.FLIP_LEFT_RIGHT) for key, dog in TILTED.items()}


def random_act():
    """The dog's next visit to the idle clock: (edge, facing left, start, distance).
    It digs out of that edge at start, trots distance pixels along it, and
    digs back in. start is where its middle is. Edges are 0 bottom, 1 right,
    2 top, 3 left."""
    low, high = DOG.width // 2 + 1, SIZE - DOG.width // 2 - 1
    start = random.randint(low, high)
    left = random.random() < 0.5
    if (start - low if left else high - start) < 12:    # Too near the corner: turn round.
        left = not left
    return random.randrange(4), left, start, random.randint(12, start - low if left else high - start)


def idle_pose(act, age):
    """What the dog is doing this many seconds into its visit. None when the
    visit is over. Otherwise (edge, facing left, step, tilt, x, sunk, hole,
    mound, dirt, burst): x is its middle, sunk how far of the way into the
    ground it is (0 to 1), hole where the digging is, mound the height of the
    dirt pile, dirt a counter that moves the flying dirt (-1 for none) and
    burst whether dirt flies both ways."""
    edge, left, start, distance = act
    trot = distance / TROT_SPEED
    ahead = -1 if left else 1
    step = int(age * DOG_PACE) % 2
    if age < DIG_SECONDS:
        # Out: dirt bursts up and piles, the dog climbs out nose first, then
        # stands level and shakes itself off.
        part = age / DIG_SECONDS
        sunk = 1 - min(1.0, max(0.0, (part - 0.25) / 0.45))
        shake = int(age * 12) % 2 if 0.7 <= part < 0.95 else 0
        return (edge, left, step, 1 if part < 0.7 else 0, start - ahead * round(sunk * 5) + shake,
                sunk, start, round(3 * min(1.0, part / 0.25, (1 - part) / 0.3)),
                int(age * 12) if part < 0.6 else -1, True)
    if age < DIG_SECONDS + trot:
        x = start + ahead * round((age - DIG_SECONDS) * TROT_SPEED)
        return edge, left, step, 0, x, 0.0, x, 0, -1, False
    if age < 2 * DIG_SECONDS + trot:
        # In: head down and paws going, dirt kicked out behind into a pile,
        # then it dives forward and down, nose first.
        part = (age - DIG_SECONDS - trot) / DIG_SECONDS
        end = start + ahead * distance
        sunk = min(1.0, max(0.0, (part - 0.45) / 0.5))
        return (edge, left, int(age * DOG_PACE * 2) % 2, -1, end + ahead * round(sunk * 5),
                sunk, end + ahead * 5, round(3 * min(1.0, part / 0.3, (1 - part) / 0.1)),
                int(age * 12) if part < 0.8 else -1, False)
    return None


@functools.lru_cache(maxsize=2)
def dog_sheet(pose):
    """A see-through sheet the size of the panel with the dog in that pose,
    its dirt pile and the dirt in the air."""
    edge, left, step, tilt, x, sunk, hole, mound, dirt, burst = pose
    dog = (TILTED_LEFT if left else TILTED)[step, tilt]
    sheet = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    if sunk < 1:
        sheet.paste(dog, (x - dog.width // 2, SIZE - dog.height + round(sunk * dog.height)))
    draw = ImageDraw.Draw(sheet)
    for row in range(mound):                # The pile hides where the dog meets the ground.
        draw.line((hole - 4 + row, SIZE - 1 - row, hole + 4 - row, SIZE - 1 - row),
                  fill=DIRT[row == mound - 1])
    if dirt >= 0:
        behind = 1 if left else -1
        for i in range(6):                  # Six bits of dirt, each on its own little arc.
            flight = (dirt / 6 + i / 6) % 1
            way = behind if not burst or i % 2 else -behind
            far = (5 + 2 * (i % 3)) * flight
            up = (9 + 3 * (i % 2)) * (flight - flight * flight)
            at = (round(hole + way * (2 + far)), round(SIZE - 2 - up))
            if 0 <= at[0] < SIZE:
                sheet.putpixel(at, DIRT[i % 3] + (255,))
    # Drawn on the bottom edge, then turned so its paws are on the right edge.
    return sheet.transpose(EDGE_TURNS[edge]) if edge else sheet


@functools.lru_cache(maxsize=128)
def curved_dog_quarter(place, step):
    """The dog bent to the curve of the ring, paws on the ring and nose leading
    clockwise, as a see-through sheet the size of the panel. place is where its
    middle is, in 256ths of a turn from 12 o'clock, and only the first quarter
    turn (under 64) is made here. Slow, so each one is made once and kept."""
    sheet = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    turn = place / 256 * math.tau
    middle = (SIZE - 1) / 2
    dog = DOGS[step].load()
    near_x = round(middle + DOG_ORBIT * math.sin(turn))
    near_y = round(middle - DOG_ORBIT * math.cos(turn))
    for y in range(max(0, near_y - 14), min(SIZE, near_y + 15)):
        for x in range(max(0, near_x - 14), min(SIZE, near_x + 15)):
            # Where this panel pixel falls on the flat dog: its row by distance
            # from the rim, its column by distance round the ring.
            out = math.hypot(x - middle, y - middle)
            if out > SIZE / 2:
                continue
            row = DOG.height - 1 - int(SIZE / 2 - out)
            ahead = (math.atan2(x - middle, middle - y) - turn + math.pi) % math.tau - math.pi
            column = math.floor(DOG.width / 2 + ahead * DOG_ORBIT)
            if 0 <= row < DOG.height and 0 <= column < DOG.width and dog[column, row][3]:
                sheet.putpixel((x, y), dog[column, row])
    return sheet


@functools.lru_cache(maxsize=4)
def curved_dog(place, step):
    """The bent dog for any point on the ring: a quarter-turn one, turned."""
    sheet = curved_dog_quarter(place % 64, step)
    for _ in range(place // 64 % 4):
        sheet = sheet.transpose(Image.ROTATE_270)      # A quarter turn clockwise.
    return sheet


def with_ring(picture, lit, dog=None, rainbow=False):
    """The disc picture with its progress ring, lit/256 of the way round.
    dog is None for no dog, or the step of its trot (0 or 1). With the dog, it
    runs ahead and the bright part trails from its tail, so the track is over
    when its nose gets back to 12 o'clock."""
    color = RAINBOW_ROUND if rainbow else WHITE
    if dog is None:
        return Image.composite(color, picture, ring_mask(lit))
    place = DOG_LEAD + lit * (256 - 2 * DOG_LEAD) // 256
    picture = Image.composite(color, picture, ring_mask(place - DOG_LEAD + 1))
    sheet = curved_dog(place, dog)
    picture.paste(sheet, (0, 0), sheet)
    return picture


def with_bar(picture, lit, dog=None, rainbow=False):
    """A copy of the picture with a progress bar, lit pixels long. dog is None
    for no dog, or the step of its trot (0 or 1). Without the dog the bar runs
    along the bottom. With it, the dog walks the whole width along the bottom
    and the bar streams out behind it at the height of its body, so the trail
    visibly comes from the dog."""
    picture = picture.copy()
    draw = ImageDraw.Draw(picture)
    color = RAINBOW_ACROSS if rainbow else WHITE

    def fill(box):
        picture.paste(color.crop(box), box)

    if dog is None:
        # One extra dark row keeps the bar apart from a pale cover.
        draw.rectangle((0, SIZE - BAR - 1, SIZE - 1, SIZE - 1), fill=(0, 0, 0))
        if lit:
            fill((0, SIZE - BAR, lit, SIZE))
        return picture
    walked = lit * (SIZE - DOG.width) // SIZE
    top = SIZE - DOG.height + 5             # The middle of the dog's body.
    if walked:
        # Dark edges above and below, like the dog's outline. The end tucks in
        # behind the dog, which is drawn over it.
        draw.rectangle((0, top - 1, walked + 2, top + BAR), fill=(0, 0, 0))
        fill((0, top, walked + 3, top + BAR))
    picture.paste(DOGS[dog], (walked, SIZE - DOG.height), DOGS[dog])
    return picture


# Which bars of a seven-bar digit are lit: top, upper left, upper right,
# middle, lower left, lower right, bottom.
DIGITS = {
    "0": "1110111", "1": "0010010", "2": "1011101", "3": "1011011", "4": "0111010",
    "5": "1101011", "6": "1101111", "7": "1010010", "8": "1111111", "9": "1111011",
    "-": "0001000", "°": "1111000",
}
DIGIT_W, DIGIT_H, DIGIT_BAR = 18, 26, 4


def draw_digit(draw, char, x, y, grow, fill, w=DIGIT_W, h=DIGIT_H, t=DIGIT_BAR):
    """One digit with its top left corner at x, y: w wide, h high, with bars t
    thick. grow fattens every bar, which is how the dark outline is made."""
    half = (h - t) // 2
    bars = [
        (x, y, x + w - 1, y + t - 1),
        (x, y, x + t - 1, y + half + t - 1),
        (x + w - t, y, x + w - 1, y + half + t - 1),
        (x, y + half, x + w - 1, y + half + t - 1),
        (x, y + half, x + t - 1, y + h - 1),
        (x + w - t, y + half, x + w - 1, y + h - 1),
        (x, y + h - t, x + w - 1, y + h - 1),
    ]
    for (left, top, right, bottom), lit in zip(bars, DIGITS.get(char, "0000000")):
        if lit == "1":
            draw.rectangle((left - grow, top - grow, right + grow, bottom + grow), fill=fill)


# Weather pictures. Y sun and lightning, M moon, W cloud, G cloud shadow,
# B rain, S snow, F fog.
SKY_COLORS = {
    "Y": (255, 205, 40), "M": (235, 235, 190), "W": (235, 238, 245), "G": (165, 172, 190),
    "B": (70, 150, 255), "S": (200, 230, 255), "F": (175, 180, 190),
}
SKY_PARTS = {
    "sun": [
        ".....Y.....",
        ".Y...Y...Y.",
        "..Y.....Y..",
        "....YYY....",
        "...YYYYY...",
        "YY.YYYYY.YY",
        "...YYYYY...",
        "....YYY....",
        "..Y.....Y..",
        ".Y...Y...Y.",
        ".....Y.....",
    ],
    "moon": [
        "...MMMM..",
        ".MMMM....",
        ".MMM.....",
        "MMMM.....",
        "MMMM.....",
        "MMMMM....",
        "MMMMM...M",
        ".MMMMMMMM",
        ".MMMMMMM.",
        "...MMMM..",
    ],
    "cloud": [
        "....WWWW......",
        "...WWWWWW.WW..",
        "..WWWWWWWWWWW.",
        ".WWWWWWWWWWWWW",
        "WWWWWWWWWWWWWW",
        "WWWWWWWWWWWWWW",
        ".GGGGGGGGGGGG.",
    ],
    "rain": [
        "...B...B...B..",
        "..B...B...B...",
        ".B...B...B....",
    ],
    "snow": [
        "..S...S...S...",
        "..............",
        "....S...S...S.",
    ],
    "bolt": [
        ".....YY.......",
        "....YY........",
        "...YYYY.......",
        ".....YY.......",
        "....Y.........",
    ],
    "fog": [
        "..FFFFFFFFFF..",
        "..............",
        "FFFFFFFFFF....",
        "..............",
        "...FFFFFFFFFFF",
        "..............",
        ".FFFFFFFFFF...",
    ],
}
# Each kind of weather as the parts it is built from and where they go.
SKY_BUILD = {
    "sun": [("sun", 2, 1)],
    "moon": [("moon", 3, 2)],
    "partly": [("sun", 0, 0), ("cloud", 2, 6)],
    "cloud": [("cloud", 1, 3)],
    "rain": [("cloud", 1, 1), ("rain", 1, 9)],
    "snow": [("cloud", 1, 1), ("snow", 1, 9)],
    "thunder": [("cloud", 1, 1), ("bolt", 1, 8)],
    "fog": [("fog", 1, 3)],
}
# The same kinds drawn tiny, for when the clock needs all four corners.
SKY_SMALL = {
    "sun": ["Y.Y.Y", ".YYY.", "YYYYY", ".YYY.", "Y.Y.Y"],
    "moon": [".MMM.", "MM...", "MM...", "MM...", ".MMM."],
    "partly": ["YY...", "YWW..", ".WWW.", "WWWWW", "WWWWW"],
    "cloud": [".....", ".WW..", "WWWW.", "WWWWW", "WWWWW"],
    "rain": [".WWW.", "WWWWW", "WWWWW", "B.B.B", ".B.B."],
    "snow": [".WWW.", "WWWWW", "WWWWW", "S...S", "..S.."],
    "thunder": [".WWW.", "WWWWW", "WWYWW", ".YY..", ".Y..."],
    "fog": ["FFFF.", ".....", ".FFFF", ".....", "FFFF."],
}


def make_sky(kind):
    """The big weather picture for one kind of weather, outlined."""
    sheet = Image.new("RGBA", (16, 14), (0, 0, 0, 0))
    for part, x, y in SKY_BUILD[kind]:
        sheet.alpha_composite(pixels(SKY_PARTS[part], SKY_COLORS), (x, y))
    return outlined(sheet.crop(sheet.getbbox()))


SKIES = {kind: make_sky(kind) for kind in SKY_BUILD}
SKIES_SMALL = {kind: outlined(pixels(rows, SKY_COLORS)) for kind, rows in SKY_SMALL.items()}


def weather_kind(code, is_day):
    """Which picture fits a weather code (the WMO numbers weather services use)."""
    if code <= 1:
        return "sun" if is_day else "moon"
    if code == 2:
        return "partly" if is_day else "cloud"
    if code == 3:
        return "cloud"
    if code in (45, 48):
        return "fog"
    if code in (71, 73, 75, 77, 85, 86):
        return "snow"
    if code >= 95:
        return "thunder"
    return "rain"                 # Drizzle, rain, freezing rain and showers.


def draw_degrees(draw, degrees, x, y, w, h, t, gap, grow, fill):
    """A temperature like 72° in small digits, starting at x, y."""
    for char in str(degrees):
        draw_digit(draw, char, x, y, grow, fill, w, h, t)
        x += w + gap
    draw_digit(draw, "°", x, y, grow, fill, min(w, 4), min(h, 7), 1)


def draw_weather(picture, weather, small, line=None, tight=False):
    """Put the weather on the idle clock: (degrees, kind). Normally it fills the
    top left quarter. small is for 10, 11 and 12 o'clock, when the hour needs
    that quarter: then it is one small line, in the very middle unless line
    gives another row for it. tight squeezes the big version into fewer rows,
    for when the clock is shortened to leave the bottom of the panel clear."""
    degrees, kind = weather
    draw = ImageDraw.Draw(picture)
    count = len(str(degrees))
    half = SIZE // 2
    if small:
        # As small as it can be read: a 5 pixel picture and bare digits, no
        # degree sign, in the gap between the four big digits.
        wide = 5 + 1 + count * 4 - 1
        left, top = (SIZE - wide) // 2, half - 2 if line is None else line
        # No box behind it: just a thin dark outline hugging each shape.
        picture.paste(SKIES_SMALL[kind], (left - 1, top - 1), SKIES_SMALL[kind])
        for grow, fill in ((1, (0, 0, 0)), (0, (255, 255, 255))):
            for i, char in enumerate(str(degrees)):
                draw_digit(draw, char, left + 6 + i * 4, top, grow, fill, 3, 5, 1)
        return
    sky = SKIES[kind]
    if tight:
        picture.paste(sky, ((half - sky.width) // 2, (15 - sky.height) // 2), sky)
        left = (half - (count * 7 + 4)) // 2
        for grow, fill in ((1, (0, 0, 0)), (0, (255, 255, 255))):
            draw_degrees(draw, degrees, left, 16, 5, 7, 1, 2, grow, fill)
        return
    picture.paste(sky, ((half - sky.width) // 2, 1 + (16 - sky.height) // 2), sky)
    left = (half - (count * 8 + 4)) // 2
    for grow, fill in ((1, (0, 0, 0)), (0, (255, 255, 255))):
        draw_degrees(draw, degrees, left, 20, 6, 10, 2, 2, grow, fill)


# Small letters, 3 pixels wide and 5 tall, for team names and game status.
# Each digit is one row, top to bottom: 4 lights the left pixel, 2 the middle,
# 1 the right.
LETTERS = {
    "A": "25755", "B": "65656", "C": "34443", "D": "65556", "E": "74647", "F": "74644",
    "G": "34553", "H": "55755", "I": "72227", "J": "11152", "K": "55655", "L": "44447",
    "M": "57755", "N": "65555", "O": "25552", "P": "65644", "Q": "25573", "R": "65655",
    "S": "34216", "T": "72222", "U": "55557", "V": "55552", "W": "55775", "X": "55255",
    "Y": "55222", "Z": "71247", "0": "75557", "1": "26227", "2": "61247", "3": "61216",
    "4": "55711", "5": "74616", "6": "34652", "7": "71222", "8": "25252", "9": "25316",
    "$": "76372", "%": "51245", " ": "00000", ".": "00002", ":": "02020", "/": "11244", "-": "00700", "+": "02720",
}


# The at sign needs more room than a letter: 5 pixels wide.
AT_SIGN = [".###.", "#..##", "#.#.#", "#.##.", ".####"]


def text_width(text):
    return sum(6 if char == "@" else 4 for char in text) - 1


def draw_text(draw, text, x, y, fill):
    """Small outlined capital letters with their top left corner at x, y."""
    dots = []
    for char in text.upper():
        if char == "@":
            dots += [(x + column, y + row) for row, bits in enumerate(AT_SIGN)
                     for column, bit in enumerate(bits) if bit == "#"]
            x += 6
        else:
            dots += [(x + column, y + row)
                     for row, bits in enumerate(LETTERS.get(char, LETTERS["-"]))
                     for column in range(3) if int(bits) & (4 >> column)]
            x += 4
    for dot_x, dot_y in dots:
        draw.rectangle((dot_x - 1, dot_y - 1, dot_x + 1, dot_y + 1), fill=(0, 0, 0))
    draw.point(dots, fill=fill)


def draw_parts(draw, parts, y, left=0, right=SIZE, gap=2):
    """Pieces of small text in their own colors, as [(text, color), ...], on
    one row, gap pixels apart, centered between left and right."""
    wide = sum(text_width(text) + gap for text, _ in parts) - gap
    x = max(left, left + (right - left - wide) // 2)
    for text, color in parts:
        draw_text(draw, text, x, y, color)
        x += text_width(text) + gap


def draw_date(picture, date, small, line=None, tight=False):
    """Put the date, (weekday counted from 0 for Monday, month, day), where the
    weather goes, like a page of a tear-off calendar: the weekday, a big day
    number, the month. When small it is two lines with the names in full,
    WEDNESDAY over SEPTEMBER 30, whose first row is line."""
    weekday, month, day = date
    draw = ImageDraw.Draw(picture)
    half = SIZE // 2
    white = (255, 255, 255)
    if small:
        top = half - 6 if line is None else line
        draw_parts(draw, [(calendar.day_name[weekday], DATE_COLOR)], top)
        draw_parts(draw, [(f"{calendar.month_name[month]} {day}", white)], top + 7)
        return
    first, number, w, h, last = (1, 8, 6, 8, 18) if tight else (2, 10, 7, 12, 25)
    draw_parts(draw, [(calendar.day_abbr[weekday], DATE_COLOR)], first, 0, half)
    # A 1 is drawn as a single bar, so 13 sits in the middle like 23 does.
    widths = [2 if char == "1" else w for char in str(day)]
    left = (half - sum(widths) - 2 * (len(widths) - 1)) // 2
    for grow, fill in ((1, (0, 0, 0)), (0, white)):
        x = left
        for char, wide in zip(str(day), widths):
            draw_digit(draw, char, x, number, grow, fill, wide, h, 2)
            x += wide + 2
    draw_parts(draw, [(calendar.month_abbr[month], white)], last, 0, half)


# One game for the clock. state is "pre", "in" or "post". The scores are None
# before the game. detail is the tip-off time, the quarter and clock, or how it
# ended. day says when: TODAY, or a date. away is whether our team is visiting.
Game = collections.namedtuple("Game", "state ours theirs rival detail team day away",
                              defaults=("", False))


def read_game(event, team, now=None):
    """One event from either of ESPN's feeds as (Game, tip), or None if the
    team is not in it. tip is when it starts, in seconds since 1970."""
    match = event["competitions"][0]
    ours = [side for side in match["competitors"] if side["team"]["abbreviation"] == TEAMS[team][0]]
    if not ours:
        return None
    theirs = [side for side in match["competitors"] if side is not ours[0]][0]
    rival = TEAM_CODES.get(theirs["team"]["abbreviation"], theirs["team"]["abbreviation"][:3])
    away = ours[0].get("homeAway") == "away"
    status = event.get("status") or match["status"]
    state = status["type"]["state"]
    period = status.get("period") or 0
    tip = calendar.timegm(time.strptime(event["date"], "%Y-%m-%dT%H:%MZ"))
    local, today = time.localtime(tip), time.localtime(now)
    is_today = local[:3] == today[:3]
    date = time.strftime("%b", local).upper() + f" {local.tm_mday}"
    if state == "pre":
        # Within a week the weekday says it best: FRI. Further off, DEC 25.
        soon = 0 < tip - time.mktime(today[:3] + (0, 0, 0, 0, 0, -1)) < 7 * 86400
        day = "TODAY" if is_today else time.strftime("%a", local).upper() if soon else date
        clock = f"{local.tm_hour % 12 or 12}:{local.tm_min:02d} {'AM' if local.tm_hour < 12 else 'PM'}"
        return Game("pre", None, None, rival, clock, team, day, away), tip

    def points(side):       # One feed gives "101", the other {"value": 101.0}.
        score = side.get("score", 0)    # The schedule lists a game under way without one.
        return int(float(score["value"] if isinstance(score, dict) else score))

    if state == "in":
        if "half" in status["type"].get("shortDetail", "").lower():
            detail = "HALF"
        else:
            quarter = f"Q{period}" if period <= 4 else "OT" + (str(period - 4) if period > 5 else "")
            detail = f"{quarter} {status.get('displayClock', '')}".strip()
        return Game("in", points(ours[0]), points(theirs), rival, detail, team, "TODAY", away), tip
    day = "TODAY" if is_today else date
    detail = ("FINAL" if period <= 4 else "F/OT") if is_today else day
    return Game("post", points(ours[0]), points(theirs), rival, detail, team, day, away), tip


def todays_game(data, team):
    """The team's game on ESPN's scoreboard for today, as (Game, tip), or
    (None, None) if it does not play today."""
    for event in data.get("events", []):
        found = read_game(event, team)
        if found:
            return found
    return None, None


def season_games(data, team, now=None):
    """From ESPN's season schedule for the team: (last, coming, tip). last is
    the most recent finished game, coming the next one not finished, and tip
    when that one starts. Any of them is None if there is no such game."""
    now = time.time() if now is None else now
    last = coming = tip = None
    for event in sorted(data.get("events", []), key=lambda event: event["date"]):
        found = read_game(event, team, now)
        if not found:
            continue
        if found[0].state == "post":
            last = found[0]
        elif coming is None:
            coming, tip = found
    return last, coming, tip


def matchup(game):
    """Who played whom, the visitors first, as colored pieces of text:
    ATL 132 @ NYK 108. The side in front has the brighter score."""
    game = Game(*game)
    white, dim = (255, 255, 255), (150, 150, 150)
    us = (game.team, TEAMS[game.team][1], game.ours, game.theirs)
    them = (game.rival, RIVAL_COLOR, game.theirs, game.ours)
    parts = []
    for name, color, points, other in ((us, them) if game.away else (them, us)):
        parts += [(name, color), (str(points), white if points >= other else dim), ("@", dim)]
    return parts[:-1]


def draw_score(picture, game, small, line=None, tight=False):
    """Put a game on the clock, where the weather goes: the top left quarter,
    or when small, two short lines whose first row is line (the middle of the
    panel if it is None). tight squeezes the big version into fewer rows. Both
    teams are always named. Only for a game under way or over: it has a score."""
    state, ours, theirs, rival, detail, team, day, away = Game(*game)
    _, team_color, team_line = TEAMS[team]
    draw = ImageDraw.Draw(picture)
    half = SIZE // 2
    white, dim = (255, 255, 255), (150, 150, 150)
    if small:
        # Two lines: who played whom with the score, visitors first, then
        # how far along it is or when it was.
        top = half - 6 if line is None else line
        draw_parts(draw, matchup(game), top)
        draw_parts(draw, [(detail, LIVE_COLOR if state == "in" else dim)], top + 7)
        return
    first, apart, rule, last = (1, 8, 17, 19) if tight else (2, 9, 20, 23)
    # Two rows, name on the left and score on the right, ours first. The side
    # in front has the brighter score. Under a thin line, how far along it is.
    rows = [(team, ours, theirs, team_color), (rival, theirs, ours, RIVAL_COLOR)]
    for i, (name, points, other, color) in enumerate(rows):
        y = first + i * apart
        draw_text(draw, name, 1, y + 1, color)
        # A 1 is drawn as a single bar, so 101 does not read as 10 1.
        widths = [1 if char == "1" else 5 for char in str(points)]
        left = half - 1 - (sum(widths) + 2 * (len(widths) - 1))
        for grow, fill in ((1, (0, 0, 0)), (0, white if points >= other else dim)):
            x = left
            for char, wide in zip(str(points), widths):
                draw_digit(draw, char, x, y, grow, fill, wide, 7, 1)
                x += wide + 2
    draw.line((1, rule, half - 2, rule), fill=team_line)
    color = white if state == "in" else dim
    dot = state == "in" and text_width(detail) + 4 <= half - 2
    if state == "in" and not dot:
        color = LIVE_COLOR                  # No room for the dot: red letters instead.
    x = max(0, (half - text_width(detail) - (4 if dot else 0)) // 2)
    if dot:                                 # A red dot says the game is on now.
        draw.rectangle((x - 1, last, x + 2, last + 4), fill=(0, 0, 0))
        draw.rectangle((x, last + 1, x + 1, last + 3), fill=LIVE_COLOR)
        x += 4
    draw_text(draw, detail, x, last, color)


def draw_next(picture, game, small, line=None, tight=False):
    """Put the next game on the clock, where the last one goes: who plays at
    whom, visitors first, then HOME or AWAY, and under a thin line the day and
    the tip-off time. When small it is two short lines whose first row is
    line. tight leaves HOME or AWAY out: the at sign says it."""
    game = Game(*game)
    _, team_color, team_line = TEAMS[game.team]
    draw = ImageDraw.Draw(picture)
    half = SIZE // 2
    white, dim = (255, 255, 255), (150, 150, 150)
    us, them = (game.team, team_color), (game.rival, RIVAL_COLOR)
    teams = [us, ("@", dim), them] if game.away else [them, ("@", dim), us]
    where = ("AWAY", RIVAL_COLOR) if game.away else ("HOME", team_color)
    if small:
        top = half - 6 if line is None else line
        draw_parts(draw, teams + [(" " + where[0], where[1])], top)      # Set a little apart.
        draw_parts(draw, [(game.day, white), (game.detail, dim)], top + 7, gap=4)
        return
    first, rule, day, clock = (1, 8, 11, 18) if tight else (1, 15, 18, 25)
    draw_parts(draw, teams, first, 0, half, 1)
    if not tight:
        draw_parts(draw, [where], first + 7, 0, half)
    draw.line((1, rule, half - 2, rule), fill=team_line)
    draw_parts(draw, [(game.day, white)], day, 0, half)
    draw_parts(draw, [(game.detail.replace(" ", ""), dim)], clock, 0, half)   # 10:30PM just fits.


def read_fund(data):
    """The fund's answer, {"saved": 450, "goal": 3000}, as whole dollars (saved,
    goal, last). last is the latest deposit as (dollars, "DEC 2"), from the
    optional "last_amount" and "last_date": "2026-12-02", or None."""
    saved = max(0, min(FUND_MAX, round(float(data["saved"]))))
    goal = max(1, min(FUND_MAX, round(float(data["goal"]))))
    try:
        amount = round(float(data["last_amount"]))
        day = time.strptime(data["last_date"], "%Y-%m-%d")
        last = (amount, time.strftime("%b", day).upper() + f" {day.tm_mday}") if 0 < amount <= FUND_MAX else None
    except (KeyError, ValueError, TypeError, OverflowError):
        last = None     # No deposit yet, or a bad one: only the first slide.
    return saved, goal, last


# The fund's dachshund: tail end, one column of body, head end, from
# fund_dog.json. The website draws its own larger dog to match this one.
with open(os.path.join(HERE, "fund_dog.json")) as f:
    FUND_DOG = json.load(f)
LONG_TAIL, LONG_BODY, LONG_HEAD = FUND_DOG["tail"], FUND_DOG["body"], FUND_DOG["head"]
LONG_COLORS = {key: tuple(bytes.fromhex(value[1:])) for key, value in FUND_DOG["colors"].items()}
LONG_MIN = len(LONG_TAIL[0]) + len(LONG_HEAD[0])     # Its length with nothing saved.
LONG_ORBIT = 13.5        # How far from the middle of the ring its body is.


def long_dog(part, room):
    """The dachshund facing right, stretched to fill part (0 to 1) of room pixels."""
    body = round(part * (room - LONG_MIN))
    return pixels([tail + back * body + head for tail, back, head
                   in zip(LONG_TAIL, LONG_BODY, LONG_HEAD)], LONG_COLORS)


@functools.lru_cache(maxsize=2)
def round_dog(part):
    """The stretched dachshund bent clockwise round the top left quarter's ring
    from 12 o'clock, paws on the rim, as a see-through sheet."""
    half = SIZE // 2
    middle = (half - 1) / 2
    strip = long_dog(part, int(math.tau * LONG_ORBIT))
    sheet = Image.new("RGBA", (half, half), (0, 0, 0, 0))
    for y in range(half):
        for x in range(half):
            row = strip.height - 1 - math.floor(half / 2 - math.hypot(x - middle, y - middle))
            column = int(math.atan2(x - middle, middle - y) % math.tau * LONG_ORBIT)
            if 0 <= row < strip.height and column < strip.width:
                sheet.putpixel((x, y), strip.getpixel((column, row)))
    return sheet


def slide_text(picture, first, second, top, bottom, pan, left=0, right=SIZE):
    """Lines of small text, [(row, parts), ...], that scroll up from first to
    second as pan goes from 0 to 1, seen only in the rows top to bottom.
    Each line is centered between left and right."""
    high = bottom - top + 1
    sheet = Image.new("RGBA", (SIZE, 2 * high))
    draw = ImageDraw.Draw(sheet)
    for shift, lines in ((-top, first), (high - top, second)):
        for row, parts in lines:
            draw_parts(draw, parts, row + shift, left, right)
    window = sheet.crop((0, round(pan * high), SIZE, round(pan * high) + high))
    picture.paste(window, (0, top), window)


def draw_fund(picture, fund, small, line=None, tight=False):
    """Put the savings fund, (saved, goal, last, pan), where the weather goes: a
    dachshund that stretches toward the goal. It curls round a ring in the top
    left quarter, or is straight under the amounts there when tight. When
    small it is straight across the middle, under amounts whose row is line.
    With a last deposit, (dollars, "DEC 2"), the amounts slide up to it as pan
    goes from 0 to 1. last and pan may be left out."""
    saved, goal, last, pan = (tuple(fund) + (None, 0.0))[:4]
    part = min(1.0, saved / goal)
    draw = ImageDraw.Draw(picture)
    half = SIZE // 2
    white, dim, unlit = (255, 255, 255), (150, 150, 150), (70, 60, 40)

    def straight(left, top, room):          # The dog, and a faint track to the goal.
        draw.rectangle((left, top + 1, left + room, top + 4), fill=(0, 0, 0))
        draw.rectangle((left, top + 2, left + room - 1, top + 3), fill=unlit)
        dog = outlined(long_dog(part, room))
        picture.paste(dog, (left - 1, top - 1), dog)

    # The second slide: the latest deposit and its day, in the same rows.
    plus = [(f"+${last[0]}", FUND_COLOR)] if last else []
    when = [(last[1], white)] if last else []
    if small:
        top = half - 6 if line is None else line
        slide_text(picture, [(top, [(f"${saved}", FUND_COLOR), ("/", dim), (f"${goal}", white)])],
                   [(top, plus + when)], top - 1, top + 5, pan)
        straight(8, top + 7, SIZE - 16)
    elif tight:
        slide_text(picture, [(2, [(f"${saved}", FUND_COLOR)]), (9, [(f"/${goal}", dim)])],
                   [(2, plus), (9, when)], 1, 15, pan, 0, half)
        straight(2, 17, half - 4)
    else:
        draw.ellipse((0, 0, half - 1, half - 1), fill=(0, 0, 0))
        draw.ellipse((1, 1, half - 2, half - 2), outline=unlit, width=2)
        picture.paste(round_dog(part), (0, 0), round_dog(part))
        slide_text(picture, [(10, [(f"${saved}", FUND_COLOR)]), (17, [(f"{int(part * 100)}%", white)])],
                   [(10, plus), (17, when)], 9, 23, pan, 0, half)


def clock_picture(history, now, weather=None, game=None, fund=None, date=None):
    """The idle clock: the time on the recent covers, with a game, the weather,
    the savings fund or the date beside it, whichever is given."""
    picture = Image.new("RGB", (SIZE, SIZE))
    if history:
        for i in range(GRID * GRID):      # Fewer covers than tiles: repeat them.
            picture.paste(history[i % len(history)], (i % GRID * TILE, i // GRID * TILE))
        picture = ImageEnhance.Brightness(picture).enhance(CLOCK_DIM)
    draw_clock(picture, now.tm_hour, now.tm_min, weather, game, fund, date=date)
    return picture


def draw_clock(picture, hour, minute, weather=None, game=None, fund=None, floor=SIZE, date=None):
    """The clock face: four big outlined digits, one per quarter of the panel,
    hours over minutes, like 9 over 38. The game, weather, fund or date goes in
    the top left quarter. A game not yet played is drawn as the next game. At 10, 11 and 12 o'clock the hour needs that quarter, so the
    digits are shorter and it goes in the band between the two rows instead.
    floor is the first row to leave clear at the bottom: the whole face is
    squeezed to fit above it."""
    small = bool(weather or game or fund or date) and (hour % 12 or 12) >= 10
    half = SIZE // 2
    line = None
    if small:
        # The band holds two lines of small text, 14 rows with their outlines.
        # The digits get the rest, with an even height so their bars line up.
        high = min(DIGIT_H - 4, (floor - 18) // 2 // 2 * 2)
        rows = (1, floor - 1 - high)
        line = high + 2 + (floor - 2 * high - 4 - 14) // 2 + 1
    elif floor == SIZE:
        high = DIGIT_H
        rows = ((half - high) // 2 - 1, half + (half - high) // 2 + 1)
    else:
        high = min(DIGIT_H, (floor - 5) // 2 // 2 * 2)
        rows = (1, floor - 1 - high)
    draw = ImageDraw.Draw(picture)
    text = f"{hour % 12 or 12:2d}{minute:02d}"                # 12-hour, like 9:05.
    for grow, fill in ((1, (0, 0, 0)), (0, (255, 255, 255))):
        for i, char in enumerate(text):
            draw_digit(draw, char, i % 2 * half + (half - DIGIT_W) // 2, rows[i // 2],
                       grow, fill, DIGIT_W, high)
    tight = high < DIGIT_H - 2
    if game:
        (draw_next if game[0] == "pre" else draw_score)(picture, game, small, line, tight)
    elif weather:
        # The weather is one line, so it sits in the middle of the band.
        draw_weather(picture, weather, small, None if line is None else line + 3, tight)
    elif fund:
        draw_fund(picture, fund, small, line, tight)
    elif date:
        draw_date(picture, date, small, line, tight)


@functools.lru_cache(maxsize=2)
def playing_sheet(hour, minute, weather, game, fund, floor, date=None):
    """A see-through dark sheet to lay over the cover while music plays, with
    the same clock face as the idle clock on it, kept above the row floor."""
    sheet = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, round(255 * (1 - PLAYING_DIM))))
    draw_clock(sheet, hour, minute, weather, game, fund, floor, date)
    return sheet


def with_sheet(picture, sheet):
    """A copy of the picture with a see-through sheet laid over it."""
    picture = picture.copy()
    picture.paste(sheet, (0, 0), sheet)
    return picture


def load_history():
    """The covers saved by save_history, newest first. Empty if there are none."""
    try:
        with Image.open(HISTORY_PATH) as strip:
            strip = strip.convert("RGB")
    except (OSError, ValueError):
        return []
    if strip.height != TILE:
        return []
    return [strip.crop((x, 0, x + TILE, TILE)) for x in range(0, strip.width, TILE)][:GRID * GRID]


def save_history(history):
    """Keep the small covers in one picture file, so a restart does not lose them."""
    strip = Image.new("RGB", (TILE * len(history), TILE))
    for i, thumb in enumerate(history):
        strip.paste(thumb, (i * TILE, 0))
    try:
        strip.save(HISTORY_PATH)
    except OSError as err:
        log(f"Could not save the cover history: {err}")


def disc_frame(source, degrees, mask=DISC_MASK):
    """One picture of the disc turned clockwise by the given angle."""
    # Cheap filters on purpose: this runs in the display loop on one slow core,
    # and halving the size afterwards smooths the edges anyway.
    turned = source.rotate(-degrees, resample=Image.BILINEAR)
    small = turned.reduce(DISC_SOURCE // SIZE)
    return Image.composite(small, BLACK, mask)


def step_speed(speed, target, full, start_seconds, stop_seconds, dt):
    """Move the spin speed toward its target: a gentle spin-up, a coasting stop."""
    if speed < target:
        if start_seconds <= 0:
            return target
        return min(target, speed + full / start_seconds * dt)
    if speed > target:
        if stop_seconds <= 0:
            return target
        return max(target, speed - full / stop_seconds * dt)
    return speed


# ----- Spotify --------------------------------------------------------------

class Spotify:
    def __init__(self, config):
        self.config = config
        self.access_token = None
        self.expires_at = 0
        self.session = requests.Session()

    def _refresh(self):
        response = self.session.post(
            TOKEN_URL,
            data={
                "grant_type": "refresh_token",
                "refresh_token": self.config["refresh_token"],
            },
            auth=(self.config["client_id"], self.config["client_secret"]),
            timeout=10,
        )
        if response.status_code == 400:
            raise LoginRejected("Spotify rejected the saved login. Run spotify_auth.py again.")
        response.raise_for_status()
        tokens = response.json()
        self.access_token = tokens["access_token"]
        self.expires_at = time.time() + tokens.get("expires_in", 3600) - 60
        # Spotify sometimes rotates the refresh token. Keep the newest one.
        new_refresh = tokens.get("refresh_token")
        if new_refresh and new_refresh != self.config["refresh_token"]:
            self.config["refresh_token"] = new_refresh
            save_config(self.config)

    def now_playing(self):
        """Return (is_playing, art_url, label, progress). art_url is None if
        nothing is on. progress is (seconds played, length in seconds) or None."""
        if time.time() >= self.expires_at:
            self._refresh()
        response = self.session.get(
            NOW_PLAYING_URL,
            headers={"Authorization": "Bearer " + self.access_token},
            timeout=10,
        )
        if response.status_code == 204:      # Nothing playing anywhere.
            return False, None, None, None
        if response.status_code == 401:      # Token expired early. Retry next loop.
            log("Spotify asked for a fresh login token, retrying")
            self.expires_at = 0
            return False, None, None, None
        if response.status_code == 429:      # Rate limited. Wait as told.
            wait = int(response.headers.get("Retry-After", "10"))
            log(f"Rate limited by Spotify, waiting {wait}s")
            time.sleep(wait)
            return False, None, None, None
        response.raise_for_status()

        data = response.json()
        item = data.get("item") or {}
        # Tracks keep art under item.album.images, podcast episodes under item.images.
        images = (item.get("album") or {}).get("images") or item.get("images") or []
        is_playing = bool(data.get("is_playing"))
        progress = None
        if item.get("duration_ms") and data.get("progress_ms") is not None:
            progress = (data["progress_ms"] / 1000, item["duration_ms"] / 1000)
        art_url = pick_image(images) if images else None
        return is_playing, art_url, item.get("name"), progress

    def fetch_art(self, url):
        """Download a cover and return it unscaled; style() does the rest."""
        response = self.session.get(url, timeout=15)
        response.raise_for_status()
        image = Image.open(io.BytesIO(response.content))
        # Lets the JPEG decoder shrink while decoding, which is much less work.
        image.draft("RGB", (DISC_SOURCE, DISC_SOURCE))
        return image.convert("RGB")


def pick_image(images):
    """Prefer the smallest image that is at least 300px wide."""
    big_enough = [i for i in images if (i.get("width") or 0) >= 300]
    if big_enough:
        return min(big_enough, key=lambda i: i["width"])["url"]
    return images[0]["url"]


class Weather:
    """The weather outside, looked up now and then while the panel is idle."""

    def __init__(self):
        self.net = requests.Session()      # Keeps connections open between lookups.
        self.place = None       # (latitude, longitude), once known.
        self.tried_at = None    # When the weather was last asked for.
        self.found = None       # (degrees Fahrenheit, kind of weather).
        self.found_at = 0.0

    def now(self):
        """(degrees, kind), or None if it is not known or is too old to trust."""
        if self.found and time.monotonic() - self.found_at < WEATHER_STALE:
            return self.found
        return None

    def refresh(self):
        """Look the weather up if it has not been tried lately. A failure is
        logged and tried again later; it never stops the program."""
        if self.tried_at is not None and time.monotonic() - self.tried_at < WEATHER_SECONDS:
            return
        self.tried_at = time.monotonic()
        try:
            if self.place is None:
                answer = self.net.get(PLACE_URL, timeout=NET_TIMEOUT)
                answer.raise_for_status()
                latitude, longitude = answer.json()["loc"].split(",")
                self.place = (float(latitude), float(longitude))
            answer = self.net.get(WEATHER_URL, timeout=NET_TIMEOUT, params={
                "latitude": self.place[0], "longitude": self.place[1],
                "current": "temperature_2m,weather_code,is_day",
                "temperature_unit": "fahrenheit",
            })
            answer.raise_for_status()
            current = answer.json()["current"]
            found = (round(current["temperature_2m"]),
                     weather_kind(current["weather_code"], current["is_day"]))
        except (requests.RequestException, KeyError, ValueError, TypeError) as err:
            log(f"Weather not available, will try again later: {err!r}")
            return
        if found != self.found:
            log(f"Weather: {found[0]}F, {found[1]}")
        self.found, self.found_at = found, time.monotonic()


class Scores:
    """The chosen team's games: the last one, the next one, and the one being
    played now. The season schedule is read every few hours. The live
    scoreboard is only read around a game, and then often."""

    def __init__(self):
        self.net = requests.Session()      # Keeps connections open between lookups.
        self.team = None        # The team all of this was looked up for.
        self.season_at = None   # When the schedule was last asked for,
        self.season_ok = None   # and when it last answered.
        self.last = None        # The most recent finished game.
        self.coming = None      # The next game,
        self.tip = None         # and when it starts, in seconds since 1970.
        self.board_at = None    # When the live scoreboard was last asked for.
        self.live = None        # The game under way,
        self.live_at = 0.0      # and when that was last heard.

    def now(self):
        """The game to show: the one under way, or else the last one played.
        None if nothing is known or the news is too old."""
        if self.live and time.monotonic() - self.live_at < 300:
            return self.live
        if self.season_ok is None or time.monotonic() - self.season_ok > SCORES_STALE:
            return None
        return self.last

    def upcoming(self):
        """The next game, until it tips off. None if there is none, a game is
        under way or the news is too old."""
        coming, tip = self.coming, self.tip
        fresh = self.season_ok is not None and time.monotonic() - self.season_ok <= SCORES_STALE
        if fresh and not self.live and coming and coming.state == "pre" and time.time() < tip:
            return coming
        return None

    def fetch(self, url):
        answer = self.net.get(url, timeout=NET_TIMEOUT)
        answer.raise_for_status()
        return answer.json()

    def refresh(self, team):
        """Look things up if it is time to. A failure is logged and tried
        again later; it never stops the program."""
        if team != self.team:               # The setting changed: start over.
            self.__init__()
            self.team = team
        now = time.monotonic()
        try:
            if self.season_at is None or now - self.season_at > SEASON_SECONDS:
                self.season_at = now
                last, coming, self.tip = season_games(
                    self.fetch(SEASON_URL.format(TEAMS[team][0].lower())), team)
                if (last, coming) != (self.last, self.coming):
                    for title, game in (("Last game", last), ("Next game", coming)):
                        if game:
                            log(f"{title}: {team} {'at' if game.away else 'vs'} {game.rival}, "
                                + (f"{game.ours}-{game.theirs}, " if game.state == "post" else "")
                                + f"{game.day} {game.detail if game.state == 'pre' else ''}".strip())
                self.last, self.coming, self.season_ok = last, coming, now
            # From 20 minutes before the tip-off until the game is over, follow
            # the live scoreboard.
            near = self.tip is not None and time.time() > self.tip - 1200
            wait = 10 if self.live else 30   # ESPN refreshes its scoreboard every 10 s.
            if (near or self.live) and (self.board_at is None or now - self.board_at > wait):
                self.board_at = now
                game, _ = todays_game(self.fetch(SCORES_URL), team)
                if game and game.state == "in":
                    if game != self.live:
                        log(f"Game: {team} {game.ours} {game.rival} {game.theirs} {game.detail}")
                    self.live, self.live_at = game, now
                elif self.live or (game and game.state == "post"):
                    # It just ended: read the schedule again for the final
                    # score and the game after this one.
                    self.live, self.season_at = None, None
        except (requests.RequestException, KeyError, ValueError, TypeError, IndexError) as err:
            log(f"Scores not available, will try again later: {err!r}")


class Fund:
    """The savings fund, read now and then from the private fund_url."""

    def __init__(self):
        self.net = requests.Session()      # Keeps connections open between lookups.
        self.url = None         # The address this was looked up at.
        self.tried_at = None    # When it was last asked for.
        self.found = None       # (saved, goal) in dollars. The last answer stays good.

    def refresh(self, url):
        """Look it up if it is time to. A failure is logged and tried again
        later. Errors can hold the private address, so only their kind is logged."""
        if url != self.url:                 # The setting changed: start over.
            self.__init__()
            self.url = url
        now = time.monotonic()
        if not url or (self.tried_at is not None and now - self.tried_at < FUND_SECONDS):
            return
        self.tried_at = now
        try:
            answer = self.net.get(url, timeout=NET_TIMEOUT)
            answer.raise_for_status()
            self.found = read_fund(answer.json())
        except (requests.RequestException, KeyError, ValueError, TypeError, OverflowError) as err:
            log(f"Fund not available, will try again later: {type(err).__name__}")


class Poller(threading.Thread):
    """Asks Spotify what is playing, in the background, so the picture on the
    panel never has to wait for the network."""

    def __init__(self, spotify, settings):
        super().__init__(daemon=True)
        self.spotify = spotify
        self.settings = settings
        self.lock = threading.Lock()
        self.is_playing = False
        self.last_active = time.time()
        self.art_url = None
        self.cover = None       # The unscaled cover of the current item.
        self.version = 0        # Goes up each time a new cover arrives.
        self.fatal = None       # Set when the program cannot continue.
        self.arrived = threading.Event()   # Wakes the display loop for a new cover.
        self.progress = None    # (seconds played, length, when that was true), or None.
        self.history = load_history()      # Small recent covers, newest first.
        self.track = None       # (title, cover address) of the item now playing.
        self.changed_at = time.monotonic()   # The last play, pause, skip or seek.
        self.weather = Weather()
        self.scores = Scores()
        self.fund = Fund()

    def fraction(self):
        """How far through the current item playback is, 0 to 1. None if unknown."""
        with self.lock:
            if self.progress is None:
                return None
            played, length, at = self.progress
            if self.is_playing:
                played += time.monotonic() - at
        return min(1.0, max(0.0, played / length))

    def snapshot(self):
        with self.lock:
            return self.is_playing, self.last_active, self.cover, self.version

    def forget(self):
        """Drop the current cover so it is fetched again when playback resumes."""
        with self.lock:
            self.art_url = None
            self.cover = None

    def lookups(self):
        """The weather, the scores and the fund, in a thread of their own. They can be
        very slow on a busy Pi, and must never hold up asking Spotify what is
        playing. They are only wanted while a clock can be on the panel."""
        while True:
            try:
                values = self.settings.values
                if not self.is_playing or values["playing_clock"]:
                    if values["idle_weather"]:
                        self.weather.refresh()
                    if values["idle_scores"]:
                        self.scores.refresh(values["team"])
                    self.fund.refresh(values["fund_url"])
            except Exception as err:    # Keep going whatever happens.
                log(f"Unexpected problem with the weather, scores or fund: {type(err).__name__}")
            time.sleep(2)

    def run(self):
        threading.Thread(target=self.lookups, daemon=True).start()
        last_state = None
        while True:
            remaining = None
            try:
                started = time.monotonic()
                is_playing, art_url, label, progress = self.spotify.now_playing()
                answered = time.monotonic()
                if is_playing and progress:
                    remaining = max(0.0, progress[1] - progress[0])

                if is_playing:
                    state = "playing" + ("" if art_url else " (this item has no cover art)")
                elif label:
                    state = "paused"
                else:
                    state = "nothing playing on this account"
                if state != last_state:
                    log("Spotify says: " + state)
                    last_state = state

                # A new cover is only picked up while playing. When paused,
                # the last cover stays up until the idle timeout.
                cover = None
                if is_playing and art_url and art_url != self.art_url:
                    cover = self.spotify.fetch_art(art_url)

                # Anything that interrupts steady playing: a new item, play or
                # pause, or a jump within the item.
                track = (label, art_url)
                new_track = is_playing and bool(label) and track != self.track
                jumped = False
                if not new_track and progress and self.progress:
                    played, _, at = self.progress
                    if self.is_playing:
                        played += answered - at
                    jumped = abs(progress[0] - played) > SEEK_SECONDS

                with self.lock:
                    if new_track or jumped or is_playing != self.is_playing:
                        self.changed_at = time.monotonic()
                    if new_track:
                        self.track = track
                    self.is_playing = is_playing
                    self.progress = progress and progress + (answered,)
                    if is_playing:
                        self.last_active = time.time()
                    if cover is not None:
                        self.art_url = art_url
                        self.cover = cover
                        self.version += 1
                if cover is not None:
                    self.arrived.set()
                    thumb = cover.resize((TILE, TILE), Image.LANCZOS)
                    same = thumb.tobytes()
                    self.history = ([thumb] + [t for t in self.history
                                               if t.tobytes() != same])[:GRID * GRID]
                    save_history(self.history)
                    log(f"Showing: {label} (Spotify answered in {answered - started:.2f}s, "
                        f"cover downloaded in {time.monotonic() - answered:.2f}s)")

            except LoginRejected as err:
                self.fatal = str(err)
                return
            except requests.RequestException as err:
                log(f"Network problem, will retry: {err}")
                time.sleep(10)
            except Exception as err:    # Keep going whatever happens.
                log(f"Unexpected problem, will retry: {err!r}")
                time.sleep(10)

            wait = self.settings.values["poll_seconds"]
            if remaining is not None:
                # Ask again just after the item ends, to catch the next cover at once.
                wait = min(wait, remaining + 0.3)
            time.sleep(wait)


# ----- Panel ----------------------------------------------------------------

def make_matrix(values):
    options = RGBMatrixOptions()
    options.rows = SIZE
    options.cols = SIZE
    options.hardware_mapping = "regular"   # Triple LED Matrix Bonnet, Port 1.
    options.brightness = values["brightness"]
    options.gpio_slowdown = values["gpio_slowdown"]
    options.pwm_bits = values["pwm_bits"]
    options.pwm_dither_bits = values["pwm_dither_bits"]
    if values["refresh_limit_hz"]:
        options.limit_refresh_rate_hz = values["refresh_limit_hz"]
    options.show_refresh_rate = bool(values["show_refresh_rate"])
    options.drop_privileges = False        # Keep access to config.json.
    return RGBMatrix(options=options)


def describe(values, keys=None):
    # fund_url is private, and the log is not.
    return ", ".join(f"{k}={'(hidden)' if k == 'fund_url' and values[k] else values[k]}"
                     for k in values if keys is None or k in keys)


def main():
    config = load_config()
    settings = Settings()
    matrix = make_matrix(settings.values)

    def shutdown(signum, frame):
        matrix.Clear()
        sys.exit(0)

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)

    poller = Poller(Spotify(config), settings)
    poller.start()
    log("Running. Play something on Spotify.")
    log("Settings: " + describe(settings.values))

    cover = None            # The unscaled cover now on the panel, or None if dark.
    cover_version = 0
    disc_source = None      # The styled cover the disc pictures are turned from.
    disc_frames = {}        # Disc pictures already made, by (position, has the ring).
    still = None            # The styled square cover, before the progress bar.
    idle_base = None        # The idle clock without the dog: (what it shows, picture).
    dog_act = None          # What the dog is doing on the idle clock, if anything.
    dog_since = 0.0         # When that began.
    next_dog = 0.0          # When it may next show up.
    last_drawn = None       # What is on the panel now, so nothing is drawn twice.
    angle = 0.0             # Where the disc is, in degrees.
    speed = 0.0             # How fast it is turning, in degrees per second.
    last_tick = time.monotonic()
    next_settings_check = 0.0

    # Each picture is drawn on a hidden canvas, then swapped onto the panel
    # between redraws, so a half-drawn picture is never visible.
    canvas = matrix.CreateFrameCanvas()

    def show(picture):
        nonlocal canvas
        matrix.brightness = values["brightness"]
        canvas.SetImage(picture)
        canvas = matrix.SwapOnVSync(canvas)

    def extras():
        """What goes beside the clock right now, as (weather, game, fund, date):
        at most one is not None. Those that are known take turns: the weather,
        the date, the last or live game, the next game, the fund. The fund
        takes two turns when it has a last deposit: its amounts, then the
        deposit, sliding in over the first PAN_SECONDS of that turn."""
        today = time.localtime()
        scores = poller.scores if values["idle_scores"] else None
        fund = poller.fund.found if values["fund_url"] else None
        turns = [(0, poller.weather.now() if values["idle_weather"] else None),
                 (3, (today.tm_wday, today.tm_mon, today.tm_mday) if values["idle_date"] else None),
                 (1, scores and scores.now()),
                 (1, scores and scores.upcoming()),
                 (2, fund and fund + (0.0,)),
                 (2, fund and fund[2] and "deposit")]
        turns = [turn for turn in turns if turn[1]]
        if not turns:
            return None, None, None, None
        slot, card = turns[int(now / TURN_SECONDS) % len(turns)]
        if card == "deposit":
            # Eased, in tenths, so only a few new pictures are drawn.
            t = min(1.0, now % TURN_SECONDS / PAN_SECONDS)
            card = fund + (round(5 - 5 * math.cos(math.pi * t)) / 10,)
        return tuple(card if i == slot else None for i in range(4))

    def forget_pictures():
        nonlocal disc_source, last_drawn, still, idle_base
        disc_source = None
        still = None
        idle_base = None
        disc_frames.clear()
        last_drawn = None

    while True:
        now = time.monotonic()
        dt = min(now - last_tick, 0.25)   # A stall must not make the disc jump.
        last_tick = now
        values = settings.values

        # Settings file: looked at once a second so edits show up quickly.
        if now >= next_settings_check:
            next_settings_check = now + 1.0
            differ = settings.changed()
            if differ:
                values = settings.values
                log("Settings changed: " + describe(values, differ))
                if differ & RESTART_KEYS:
                    # These are fixed when the panel driver starts, so start over.
                    log("Restarting to apply panel driver settings")
                    matrix.Clear()
                    sys.stdout.flush()
                    os.execv(sys.executable, [sys.executable] + sys.argv)
                forget_pictures()

        if poller.fatal:
            matrix.Clear()
            sys.exit(poller.fatal)

        poller.arrived.clear()   # Cleared before the snapshot, so no cover is missed.
        is_playing, last_active, new_cover, version = poller.snapshot()
        if version != cover_version and new_cover is not None:
            cover = new_cover
            cover_version = version
            forget_pictures()

        if cover is not None and not is_playing:
            if time.time() - last_active > values["idle_blank_seconds"]:
                cover = None
                speed = 0.0
                poller.forget()
                forget_pictures()
                log("Idle")

        if cover is None:
            if not values["idle_clock"]:
                if last_drawn != ("dark",):
                    matrix.Clear()
                    last_drawn = ("dark",)
                poller.arrived.wait(0.2)
                continue
            # Now and then the dog digs out of an edge, trots along it and digs
            # back in. Between visits the clock is only redrawn each minute.
            pose = None
            if values["idle_dog"]:
                if dog_act is None and now >= next_dog:
                    dog_act, dog_since = random_act(), now
                if dog_act is not None:
                    pose = idle_pose(dog_act, now - dog_since)
                    if pose is None:
                        dog_act = None
                        next_dog = now + random.uniform(15, 45)
            else:
                dog_act = None
            clock = time.localtime()
            beside = extras()
            face = (clock.tm_hour, clock.tm_min) + beside
            key = ("clock", face, pose)
            if key != last_drawn:
                if idle_base is None or idle_base[0] != face:
                    idle_base = (face, clock_picture(poller.history, clock, *beside))
                picture = idle_base[1]
                if pose is not None:
                    picture = picture.copy()
                    picture.paste(dog_sheet(pose), (0, 0), dog_sheet(pose))
                show(picture)
                last_drawn = key
            sliding = beside[2] is not None and 0 < beside[2][3] < 1
            poller.arrived.wait(0.1 if pose is not None or sliding else 0.2)
            continue

        fraction = poller.fraction() if values["progress_line"] else None

        # The dog trots while the music plays and stands still on pause.
        step = None
        if values["progress_dog"] and fraction is not None:
            step = int(now * DOG_PACE) % 2 if is_playing else 0

        # With playing_clock on, once the music has played without interruption
        # for a while, the clock lies over the cover (with the weather, game
        # or fund) and the progress is a bar along the bottom in both looks.
        face = None
        steady = is_playing and now - poller.changed_at >= values["playing_clock_seconds"]
        if values["playing_clock"] and steady:
            # The clock stops short of whatever is along the bottom: the dog
            # with its trail, the bare bar, or nothing.
            if fraction is None:
                floor = SIZE
            elif step is None:
                floor = SIZE - BAR - 2
            else:
                floor = SIZE - DOG.height - 1
            local = time.localtime()
            beside = extras()
            face = (local.tm_hour, local.tm_min) + beside[:3] + (floor,) + beside[3:]

        if values["spinning_disc"]:
            full = values["spin_rpm"] * 6.0            # Turns per minute to degrees per second.
            target = full if is_playing else 0.0
            speed = step_speed(speed, target, full, values["spin_start_seconds"],
                               values["spin_stop_seconds"], dt)
            angle = (angle + speed * dt) % 360.0
            position = int(angle / DISC_STEP) % (360 // DISC_STEP)
            lit = None if fraction is None else int(fraction * (256 if face is None else SIZE))
            key = ("disc", position, lit, step, face)
            if key != last_drawn:
                # The disc is a little smaller when it has the ring round it.
                ringed = bool(values["progress_line"]) and face is None
                picture = disc_frames.get((position, ringed))
                if picture is None:
                    if disc_source is None:
                        disc_source = style(cover, values, DISC_SOURCE)
                    mask = DISC_MASK_RINGED if ringed else DISC_MASK
                    picture = disc_frame(disc_source, position * DISC_STEP, mask)
                    disc_frames[position, ringed] = picture
                if face is not None:
                    # The disc keeps turning behind the clock, with a bar, not a ring.
                    picture = with_sheet(picture, playing_sheet(*face))
                    if lit is not None:
                        picture = with_bar(picture, lit, step, values["progress_rainbow"])
                elif lit is not None:
                    picture = with_ring(picture, lit, step, values["progress_rainbow"])
                show(picture)
                last_drawn = key
            moving = speed > 0 or target > 0
            pause = 1.0 / values["spin_fps"] if moving else 0.2
            time.sleep(max(0.0, pause - (time.monotonic() - now)))
        else:
            speed = 0.0
            lit = None if fraction is None else int(fraction * SIZE)
            key = ("still", lit, step, face)
            if key != last_drawn:
                if still is None:
                    still = style(cover, values)
                picture = still if face is None else with_sheet(still, playing_sheet(*face))
                if lit is not None:
                    picture = with_bar(picture, lit, step, values["progress_rainbow"])
                show(picture)
                last_drawn = key
            # A trotting dog needs more pictures per second than a still cover.
            poller.arrived.wait(1 / 15 if step is not None and is_playing else 0.2)


if __name__ == "__main__":
    main()
