# nowplaying-display

A Raspberry Pi drives a 64x64 RGB LED panel that shows the cover art of whatever is playing
on a Spotify account. Two looks: the square cover, still, or a round disc that spins while
music plays and coasts to a stop on pause. A progress line, led by a small trotting
dachshund, fills as the track plays. When nothing is playing, the panel shows a clock over
the recently played covers. Beside the clock, cards take turns: the weather outside, the
date, an NBA team's live or last score, its next game, and, if you set one up, a savings
goal drawn as a dachshund that stretches as the savings grow.

The code runs on the Pi. It is edited on another computer and copied over with `deploy.sh`.

## Parts to buy
- Raspberry Pi with the header pins soldered on. Either works:
  [Raspberry Pi Zero WH](https://www.adafruit.com/product/3708)
  ([about the Zero W](https://www.raspberrypi.com/products/raspberry-pi-zero-w/)) or the
  faster [Raspberry Pi Zero 2 W](https://www.raspberrypi.com/products/raspberry-pi-zero-2-w/).
- [Adafruit 64x64 RGB LED matrix, 2.5mm pitch (product 3649)](https://www.adafruit.com/product/3649).
- [Adafruit Triple LED Matrix Bonnet (product 6358)](https://www.adafruit.com/product/6358),
  with the panel on Port 1.
- A microSD card for the Pi, and a 5 V power supply large enough for the panel. The panel's
  product page says how much current it needs.

## Built with
- [rpi-rgb-led-matrix](https://github.com/hzeller/rpi-rgb-led-matrix) by Henner Zeller
  (hzeller): the driver that lights the panel. Used with `hardware_mapping = "regular"` and
  installed in a Python venv at `~/env` on the Pi. Its README covers wiring, flicker and
  every panel option.
- [Spotify Web API](https://developer.spotify.com/documentation/web-api/reference/get-the-users-currently-playing-track):
  the "currently playing" call. You need your own free app from the
  [Spotify developer dashboard](https://developer.spotify.com/dashboard) for a Client ID
  and secret.
- [Open-Meteo](https://open-meteo.com/): the weather, with no account or key.
- [ESPN's public scoreboard](https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard)
  and team schedule feeds: NBA scores and fixtures, with no account or key. They are unofficial.
- [ipinfo.io](https://ipinfo.io/): the rough location for the weather, from the Pi's
  internet address.
- [Pillow](https://pillow.readthedocs.io/) for the pictures and
  [Requests](https://requests.readthedocs.io/) for the network calls.
- [Raspberry Pi Imager](https://www.raspberrypi.com/software/) to put Raspberry Pi OS Lite
  on the card.

## Build your own
These steps take a new Pi to a working display. You need a second computer on the same
Wi-Fi with `ssh`, `scp` and `bash` (macOS and Linux have them; on Windows use WSL).
Replace `your-user` and `your-pi` with the username and hostname you choose in step 1.

### 1. Put the system on the card
In [Raspberry Pi Imager](https://www.raspberrypi.com/software/) choose your Pi model,
**Raspberry Pi OS Lite (32-bit)** and your card. In its settings, set a hostname, a
username and password, your Wi-Fi, and turn on SSH. Write the card and put it in the Pi.

### 2. Put the hardware together
Press the bonnet onto the Pi's header pins, plug the panel's ribbon cable into Port 1, and
connect power as the bonnet's product page describes. Power it on and wait a few minutes
for the first boot.

### 3. Install the panel driver (on the Pi)
Connect with `ssh your-user@your-pi.local`, then:
```bash
sudo apt update
sudo apt install -y git cmake build-essential python3-dev python3-venv cython3 python3-pil python3-requests
python3 -m venv --system-site-packages ~/env
~/env/bin/pip install git+https://github.com/hzeller/rpi-rgb-led-matrix   # slow on a Zero
# The driver needs the Pi's on-board sound switched off.
sudo sed -i 's/^dtparam=audio=on/dtparam=audio=off/' /boot/firmware/config.txt
echo "blacklist snd_bcm2835" | sudo tee /etc/modprobe.d/blacklist-rgb-matrix.conf
mkdir ~/nowplaying
sudo reboot
```
On a Zero 2 W the `pip` line can use up the Pi's memory and freeze it, dropping your
connection. If that happens, wait for the Pi to answer again, then add temporary swap and
build one piece at a time:
```bash
sudo fallocate -l 1G /swap-temp && sudo chmod 600 /swap-temp && sudo mkswap /swap-temp && sudo swapon /swap-temp
MAKEFLAGS=-j1 CMAKE_BUILD_PARALLEL_LEVEL=1 ~/env/bin/pip install git+https://github.com/hzeller/rpi-rgb-led-matrix
sudo swapoff /swap-temp && sudo rm /swap-temp
```
If the driver install still fails, follow the
[driver's own README](https://github.com/hzeller/rpi-rgb-led-matrix), which is kept up to
date.

### 4. Copy the program over (on your computer)
```bash
git clone <this repo's address>
cd nowplaying-display
cp pi.conf.example pi.conf        # then edit it: PI=your-user@your-pi.local
source pi.conf
scp nowplaying.py spotify_auth.py test_panel.py fund_dog.json nowplaying.service "$PI:nowplaying/"
```

### 5. Test the panel (on the Pi)
```bash
sudo ~/env/bin/python3 ~/nowplaying/test_panel.py
```
You should see red, green, blue, then four colored quarters. A scrambled picture on a
faster Pi usually means `gpio_slowdown` needs raising (see Settings).

### 6. Log in to Spotify (on the Pi)
In the [Spotify developer dashboard](https://developer.spotify.com/dashboard) create an
app, choose the Web API, and add the redirect address `http://127.0.0.1:8888/callback`.
Then run:
```bash
cd ~/nowplaying && python3 spotify_auth.py
```
It asks for the app's Client ID and secret, prints a link to open in a browser, and asks
you to paste back the address the browser lands on. It writes `config.json`, which holds
your Spotify login: never share it or put it in git.

### 7. Start it for good (on the Pi)
```bash
sed "s/YOUR_USER/$USER/g" ~/nowplaying/nowplaying.service | sudo tee /etc/systemd/system/nowplaying.service
sudo systemctl daemon-reload
sudo systemctl enable --now nowplaying
```
Play something on Spotify and the cover should appear. On its first start the program
writes `settings.json` next to itself with every setting at its default (see Settings).
From now on, change the code on your computer and run `./deploy.sh`.

### Turning it off
Never just pull the plug: that can damage the card. Shut down first, and unplug only once
the Pi's green light has stopped blinking:
```bash
ssh your-user@your-pi.local
sudo shutdown now
```

### A warning from experience
On a single-core Pi Zero, do not set `refresh_limit_hz` to 0 together with
`pwm_dither_bits` above 0. The driver can then take the whole processor, the Pi drops off
the network, and you can no longer log in to undo it.

## Layout
- `nowplaying.py`: the program, run on the Pi by the `nowplaying` systemd service.
- `spotify_auth.py`: one-time Spotify login, run by hand on the Pi. Writes `config.json`.
- `test_panel.py`: panel check, run by hand on the Pi with the service stopped.
- `nowplaying.service`: the systemd unit file, with `YOUR_USER` where the Pi's username goes.
  Install it on the Pi with
  `sed "s/YOUR_USER/$USER/g" nowplaying.service | sudo tee /etc/systemd/system/nowplaying.service`.
- `settings.example.json`: an example of the Pi's `settings.json`, for reference.
- `fund_dog.json`: the savings fund's dachshund (pixels, colors, how it stretches). Kept as its
  own file so another screen, such as a website, can draw the very same dog.
- `check_pictures.py`: checks the drawing code without a panel (`python3 check_pictures.py`);
  add `preview` to also write `preview.png` to look at. Needs Pillow.
- `deploy.sh`, `logs.sh`: deploy to the Pi and read its log.
- `pi.conf.example`: copy to `pi.conf` and put your Pi's login in it.

Some files are never in git. On the Pi, in the `nowplaying` folder in the user's home:
`config.json` (Spotify secret and refresh token), `settings.json` (live settings) and
`history.png` (the small recent covers behind the idle clock). On the editing computer:
`pi.conf` (the Pi's username and hostname).

## Deploy
```bash
cp pi.conf.example pi.conf   # once, then edit it: PI=your-user@your-pi.local
./deploy.sh   # copy the program files to the Pi, restart the service, show the last 20 log lines
./logs.sh     # follow the log; Ctrl+C stops watching
```
`deploy.sh` copies only `nowplaying.py`, `spotify_auth.py`, `test_panel.py` and `fund_dog.json`. It never
copies or overwrites `config.json` or `settings.json`. It does not install the unit file.

Without an SSH key on the Pi, each script asks for the Pi password once per connection
(twice for `deploy.sh`).

## Weather
The idle clock shows the weather outside: a picture and the temperature in Fahrenheit, top
left (or a small tag in the middle at 10, 11 and 12 o'clock). It needs no account. The Pi
asks ipinfo.io roughly where its internet address is, once per start, then asks
open-meteo.com for the weather there every 10 minutes while idle. The place is the right
town or one nearby, not the exact house.

## Scores
The clock also follows one NBA team, taking turns with the weather and the date (and the
savings fund, if set) every 8 seconds in the same spot:

- While a game is on: the weather, the date, then the live score with the quarter and clock
  (updated every 10 seconds).
- Otherwise: the weather, the date, the last game's score with the date it was played, then
  the next game: who plays at whom, `HOME` or `AWAY`, the day (`TODAY`, a weekday within a
  week, or a date) and the tip-off time.

The date card is a small calendar page: the weekday, a big day number, the month. Turn it
off with `idle_date`.

The data is ESPN's public feeds, which need no account but are unofficial and could change.
The season schedule is read every three hours, and the live scoreboard only from 20 minutes
before a tip-off until the game ends.

The team is the `team` setting in `settings.json`, as three letters in quotes. The default
is `"NYK"`. The card uses that team's colors. The choices are:

`ATL` `BOS` `BKN` `CHA` `CHI` `CLE` `DAL` `DEN` `DET` `GSW` `HOU` `IND` `LAC` `LAL` `MEM`
`MIA` `MIL` `MIN` `NOP` `NYK` `OKC` `ORL` `PHI` `PHX` `POR` `SAC` `SAS` `TOR` `UTA` `WAS`

## Savings fund
The clock can also show how much you have saved toward a goal, as a third card after the
weather and the score: a dachshund that stretches toward the goal, curled into a ring or
straight where there is less room. It is off until you set it up:

1. Put the amounts somewhere on the web that answers with plain JSON in whole dollars, like
   `{"saved": 450, "goal": 3000}`. Any https address works. Two easy choices:
   - A [Firebase Realtime Database](https://firebase.google.com/docs/database) (free tier):
     store `saved` and `goal` under a path such as `fund`, allow reading it in the
     database rules, and use `https://your-project-default-rtdb.firebaseio.com/fund.json`.
     Change the numbers in the Firebase console, or from your own website.
   - A secret [GitHub gist](https://gist.github.com/) holding a file `fund.json`: use the
     file's **Raw** address with the part after `/raw/` cut down to just the file name, so
     it always serves the latest version. Edit the gist to change the numbers.
   To also show your latest deposit, add `"last_amount": 50` and `"last_date": "2026-12-02"`.
   The card then takes two turns: first the amount saved and the percentage, then the text
   slides up to the deposit, like `+$50` and `DEC 2`. Leave them out for the first turn only.
2. Check it in a browser: the address should show only that JSON.
3. On the Pi, `nano ~/nowplaying/settings.json` and set `"fund_url": "https://..."`, in quotes.

The Pi asks for the amounts once a minute, so a change shows up within a minute or two
(a gist can take a few minutes more). Anyone with the address can read the amounts, so
treat it as private: it stays in `settings.json` on the Pi, and the program never writes it
to the log. Amounts go up to 99999.

## Settings
All settings are in `settings.json` on the Pi. Edit it while the program runs
(`nano ~/nowplaying/settings.json`); changes apply within a second or two. The settings
marked RESTARTS make the program restart itself, and the panel goes dark for a few seconds.

| Key | Default | Meaning |
|---|---|---|
| `brightness` | 40 | 1 to 100. Overall light output. |
| `saturation` | 115 | 0 to 300. 100 = unchanged, higher = more vivid colors. |
| `contrast` | 100 | 0 to 300. 100 = unchanged, higher = darker darks and brighter brights. |
| `midtones` | 100 | 25 to 400. 100 = unchanged, higher lifts dark covers. |
| `sharpness` | 100 | 0 to 400. 100 = unchanged, higher = crisper edges. |
| `spinning_disc` | 0 | 0 = still square cover, 1 = round disc that spins while playing. |
| `spin_rpm` | 10 | 1 to 45. Turns per minute at full speed. A real record is 33. |
| `spin_fps` | 15 | 2 to 30. Animation frames per second. Lower is easier on the Pi. |
| `spin_start_seconds` | 2 | 0 to 20. How long the disc takes to reach full speed. |
| `spin_stop_seconds` | 4 | 0 to 30. How long the disc coasts before it stops on pause. |
| `progress_line` | 1 | 0 = off, 1 = a line that fills as the track plays. |
| `progress_dog` | 1 | 0 = off, 1 = a golden dachshund leads the progress line. |
| `progress_rainbow` | 0 | 0 = white progress line, 1 = rainbow. |
| `playing_clock` | 0 | 0 = off, 1 = the same clock as when idle (time, weather, score) over the cover while music plays, with the progress bar along the bottom. |
| `playing_clock_seconds` | 3 | 0 and up. Seconds of uninterrupted playing before that clock appears. Play, pause, skip or seek starts the count again. |
| `idle_clock` | 1 | 0 = dark panel when idle, 1 = clock over the recently shown covers. |
| `idle_dog` | 1 | 0 = off, 1 = the dachshund digs out of an edge of the idle clock, trots along it and digs back in. |
| `idle_weather` | 1 | 0 = off, 1 = the weather outside and the temperature in Fahrenheit on the idle clock. |
| `idle_date` | 1 | 0 = off, 1 = today's date on the idle clock, after the weather. |
| `idle_scores` | 1 | 0 = off, 1 = your team's live game, or else its last game and then its next one (when, and home or away), on the clock, taking turns with the weather. |
| `team` | "NYK" | The NBA team to follow, as three letters in quotes, like "NYK", "BOS" or "LAL". See Scores above. |
| `fund_url` | "" | Private web address, in quotes, of a savings fund to show on the clock, taking turns with the weather and score. "" = off. Never shown in the log. |
| `poll_seconds` | 5 | 1 to 60. How often to ask Spotify what is playing. |
| `idle_blank_seconds` | 300 | 10 and up. Idle (clock or dark panel) after this long with nothing playing. |
| `pwm_bits` | 8 | 1 to 11. Color depth. Higher = smoother shading, slower redraw. RESTARTS. |
| `refresh_limit_hz` | 65 | 0 = no lock. Fixed redraws per second for steady brightness. RESTARTS. |
| `pwm_dither_bits` | 0 | 0, 1 or 2. Draws faint shades less often to gain speed. RESTARTS. |
| `gpio_slowdown` | 0 | 0 to 4. 0 suits a Pi Zero, 1 a Zero 2. Raise if the image is scrambled. RESTARTS. |
| `show_refresh_rate` | 0 | 0 = off, 1 = print the live redraw rate (Hz). RESTARTS. |

The meanings come from the `GUIDE` dictionary in `nowplaying.py`, which the program also
writes into settings.json as `_guide`. Defaults are from `DEFAULT_SETTINGS`.
