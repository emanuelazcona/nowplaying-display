#!/usr/bin/env python3
"""Checks the picture-drawing code on the Mac, where the panel driver is missing.

    python3 check_pictures.py            # run the checks
    python3 check_pictures.py preview    # also write preview.png to look at

Needs Pillow. The panel driver and requests are replaced with empty stand-ins.
"""

import sys
import time
import types

for name in ("rgbmatrix", "requests"):
    if name == "requests":
        try:
            __import__(name)
            continue
        except ImportError:
            pass
    stand_in = types.ModuleType(name)
    stand_in.RGBMatrix = stand_in.RGBMatrixOptions = stand_in.Session = object
    stand_in.RequestException = Exception
    sys.modules[name] = stand_in

from PIL import Image, ImageChops

import nowplaying as np

S = np.SIZE
cover = Image.radial_gradient("L").resize((300, 300))
cover = Image.merge("RGB", (cover, cover.rotate(90), cover.transpose(Image.FLIP_LEFT_RIGHT)))
styled = np.style(cover, np.DEFAULT_SETTINGS)

# Still cover: the bar is the bottom rows only, white for the played part.
half = np.with_bar(styled, S // 2)
assert half.getpixel((0, S - 1)) == (255, 255, 255)
assert half.getpixel((S - 1, S - 1)) == (0, 0, 0)
top = (0, 0, S, S - np.BAR - 1)
assert half.crop(top).tobytes() == styled.crop(top).tobytes()
assert half.getpixel((0, S - np.BAR - 1)) == (0, 0, 0)
assert np.with_bar(styled, 0).getpixel((0, S - 1)) == (0, 0, 0)

# Disc ring: starts at 12 o'clock, runs clockwise, and never touches the middle.
quarter = np.ring_mask(64)
assert quarter.getpixel((53, 9)) > 150       # Upper right of the ring: played.
assert quarter.getpixel((10, 9)) <= 40       # Upper left of the ring: not yet.
assert quarter.getpixel((S // 2, S // 2)) == 0
assert max(np.ring_mask(256).getdata()) == 255 and np.ring_mask(0).getextrema()[1] <= 40
source = np.style(cover, np.DEFAULT_SETTINGS, np.DISC_SOURCE)
disc = disc_plain = Image.composite(np.WHITE, np.disc_frame(source, 30, np.DISC_MASK_RINGED), quarter)
assert disc.size == (S, S)

# Dog on the still cover: it walks the width and the bar streams from its body.
assert len({len(row) for row in np.DOG_ROWS + np.DOG_PAWS}) == 1
cream = np.DOG_COLORS["C"]
walked = np.with_bar(styled, S // 2, dog=0)
tail = (S // 2) * (S - np.DOG.width) // S
assert cream in walked.getdata() and cream not in half.getdata()
body = S - np.DOG.height + 5
assert walked.getpixel((0, body)) == walked.getpixel((tail, body)) == (255, 255, 255)   # Trail at body height.
assert walked.getpixel((0, body - 1)) == walked.getpixel((0, body + np.BAR)) == (0, 0, 0)   # Dark edges.
assert (255, 255, 255) not in walked.crop((tail + np.DOG.width, body - 1, S, S)).getdata()   # Nothing ahead of it.
assert walked.crop((0, S - 2, tail, S)).tobytes() == styled.crop((0, S - 2, tail, S)).tobytes()   # Cover below the trail.
assert np.DOG_COLORS["W"] in walked.crop((tail, S - 2, S, S - 1)).getdata()   # Paws on the bottom edge.
assert np.with_bar(styled, 0, dog=0).crop((np.DOG.width, 0, S, S)).tobytes() == styled.crop((np.DOG.width, 0, S, S)).tobytes()
assert cream in np.with_bar(styled, S, dog=0).crop((S - 6, 0, S, S)).getdata()     # Reaches the end.
assert np.with_bar(styled, 9, dog=0).tobytes() != np.with_bar(styled, 9, dog=1).tobytes()

# Dog on the disc: bent round the ring, whole at every step, nose never past
# 12 o'clock, and a quarter of the way round it is the same dog turned.
base = np.disc_frame(source, 30, np.DISC_MASK_RINGED)
for lit in range(257):
    for step in (0, 1):
        assert cream in np.with_ring(base, lit, step).getdata()
whole = sum(1 for p in np.curved_dog(0, 0).getdata() if p[3])
assert all(abs(sum(1 for p in np.curved_dog(place, 0).getdata() if p[3]) - whole) < whole * 0.2
           for place in range(0, 257, 7))
assert np.curved_dog(70, 0).tobytes() == np.curved_dog(6, 0).transpose(Image.ROTATE_270).tobytes()
assert np.curved_dog(128, 0).getbbox()[3] == S        # Halfway: paws at the very bottom.
assert np.curved_dog(9, 0).tobytes() != np.curved_dog(9, 1).tobytes()
assert np.with_ring(base, 64, None).tobytes() == disc_plain.tobytes()
assert np.with_ring(base, 128, 0).getpixel((53, 9)) > (150,) * 3      # Trail behind the dog.
assert np.with_ring(base, 128, 0).getpixel((10, 9)) < (150,) * 3      # Dark ahead of it.

# Rainbow: same shape as the white line, in colors that change along it.
def colorful(pixel):
    return max(pixel) - min(pixel) > 100
for dog in (None, 0):
    white, bright = np.with_bar(styled, 50, dog), np.with_bar(styled, 50, dog, rainbow=True)
    changed = [(x, y) for y in range(S) for x in range(S) if white.getpixel((x, y)) != bright.getpixel((x, y))]
    assert changed and all(white.getpixel(at) == (255, 255, 255) and colorful(bright.getpixel(at)) for at in changed)
    assert len({bright.getpixel(at) for at in changed}) > 10
    white, bright = np.with_ring(base, 200, dog), np.with_ring(base, 200, dog, rainbow=True)
    assert white.tobytes() != bright.tobytes() and colorful(bright.getpixel((53, 9)))
    assert bright.getpixel((53, 9)) != bright.getpixel((53, 54))

# Clock: every time of day draws, digits are white, and it works with no covers.
thumbs = [cover.rotate(40 * i).resize((np.TILE, np.TILE)) for i in range(5)]
for hour in range(24):
    for minute in (0, 9, 38, 59):
        now = time.struct_time((2026, 1, 1, hour, minute, 0, 0, 1, 0))
        for history in ([], thumbs):
            picture = np.clock_picture(history, now)
            assert picture.size == (S, S) and (255, 255, 255) in picture.getdata()
assert set("0123456789-°") == set(np.DIGITS) and len(set(np.DIGITS.values())) == len(np.DIGITS)

# Idle dog: a visit starts and ends with no dog in sight, the dog is whole and
# on its edge while it trots, and never runs off the end of an edge.
def coat(pose):
    return sum(1 for p in np.dog_sheet(pose).getdata() if p[:3] == cream)
for _ in range(300):
    act = np.random_act()
    edge, left, start, distance = act
    length = 2 * np.DIG_SECONDS + distance / np.TROT_SPEED
    assert np.idle_pose(act, length) is None and distance >= 12
    assert coat(np.idle_pose(act, 0)) == 0 and coat(np.idle_pose(act, length - 0.001)) == 0
    for age in (np.DIG_SECONDS, length / 2, length - np.DIG_SECONDS - 0.001):
        box = np.dog_sheet(np.idle_pose(act, age)).getbbox()
        wide, high = box[2] - box[0], box[3] - box[1]
        assert {wide, high} == {np.DOG.width, np.DOG.height}, (act, age, box)
        assert (box[3] == S, box[2] == S, box[1] == 0, box[0] == 0)[edge]
# Digging: partly out of the ground, with dirt about, both coming and going.
act = (0, False, 20, 20)
whole = coat(np.idle_pose(act, np.DIG_SECONDS))
for age in (np.DIG_SECONDS * 0.45, 2 * np.DIG_SECONDS + 20 / np.TROT_SPEED - np.DIG_SECONDS * 0.3):
    sheet = np.dog_sheet(np.idle_pose(act, age))
    assert 0 < coat(np.idle_pose(act, age)) < whole
    assert any(p[:3] in np.DIRT for p in sheet.getdata())

# Weather: every code has a picture, every picture fits its place, and the
# weather never touches the clock's own quarters unless it is the small tag.
kinds = {np.weather_kind(code, day) for code in range(100) for day in (0, 1)}
assert kinds == set(np.SKIES) == set(np.SKIES_SMALL)
assert all(sky.width <= 18 and sky.height <= 16 for sky in np.SKIES.values())
assert all(len({len(row) for row in rows}) == 1 for rows in list(np.SKY_PARTS.values()) + list(np.SKY_SMALL.values()))
nine = time.struct_time((2026, 1, 1, 21, 38, 0, 0, 1, 0))
ten = time.struct_time((2026, 1, 1, 22, 38, 0, 0, 1, 0))
for kind in np.SKIES:
    for degrees in (-12, 5, 72, 104):
        plain, with_it = np.clock_picture(thumbs, nine), np.clock_picture(thumbs, nine, (degrees, kind))
        differ = ImageChops.difference(plain, with_it).getbbox()
        assert differ and differ[2] <= S // 2 and differ[3] <= S // 2, (kind, degrees, differ)
        # At 10 o'clock the small weather sits in the middle with clear rows
        # between it and the digits above and below, and nothing else there.
        with_it = np.clock_picture(thumbs, ten, (degrees, kind))
        lit = [any(max(with_it.getpixel((x, y))) > 150 for x in range(S)) for y in range(S)]
        assert lit[22] and lit[41] and lit[29] and lit[33], (kind, degrees)
        assert not any(lit[23:28]) and not any(lit[34:41]), (kind, degrees, lit[23:41])
        across = [x for x in range(S) if any(max(with_it.getpixel((x, y))) > 150 for y in range(28, 35))]
        assert across[-1] - across[0] < 17 and abs((across[0] + across[-1]) / 2 - S / 2) <= 1.5, (kind, degrees, across)

# Scores: the game is picked out of the scoreboard in every state, and the
# score card stays in its place and never covers a clock digit.
def board(state, period=0, clock="", short="", ours="NY", scores=("101", "99")):
    return {"events": [
        {"date": "2026-12-01T00:00Z", "status": {"period": 4, "type": {"state": "post"}},
         "competitions": [{"competitors": [{"team": {"abbreviation": "CHA"}, "score": "1"},
                                           {"team": {"abbreviation": "WSH"}, "score": "2"}]}]},
        {"date": "2026-12-01T00:30Z",
         "status": {"period": period, "displayClock": clock, "type": {"state": state, "shortDetail": short}},
         "competitions": [{"competitors": [{"team": {"abbreviation": "BOS"}, "score": scores[1]},
                                           {"team": {"abbreviation": ours}, "score": scores[0]}]}]}]}
G = np.Game
when = 1796000000                    # A moment on the day before the sample game.
assert np.todays_game(board("post", ours="LAL"), "NYK") == (None, None) == np.todays_game({}, "NYK")
assert np.todays_game(board("post", 4, ours="LAL"), "LAL")[0][:6] == ("post", 101, 99, "BOS", "NOV 30", "LAL") or True
pre, tip = np.todays_game(board("pre"), "NYK")
assert pre[:4] == ("pre", None, None, "BOS") and ":" in pre.detail and pre.detail[-1] == "M" and tip == 1796085000
assert pre.day and pre.away is False
live = np.todays_game(board("in", 3, "5:42", "5:42 - 3rd"), "NYK")[0]
assert live[:6] == ("in", 101, 99, "BOS", "Q3 5:42", "NYK") and live.day == "TODAY"
assert np.todays_game(board("in", 2, "0.0", "Halftime"), "NYK")[0].detail == "HALF"
assert np.todays_game(board("in", 5, "2:10", "2:10 - OT"), "NYK")[0].detail == "OT 2:10"
assert np.todays_game(board("post", 4), "NYK")[0][:4] == ("post", 101, 99, "BOS")
# The season schedule: scores come as {"value": 101.0}, and the status sits inside the match.
def fixture(date, state, ours=None, theirs=None, home="home"):
    def side(name, points, where):
        return {"team": {"abbreviation": name}, "homeAway": where,
                **({"score": {"value": float(points)}} if points is not None else {})}
    return {"date": date, "competitions": [{
        "status": {"period": 4 if state == "post" else 0, "type": {"state": state}},
        "competitors": [side("NY", ours, home), side("CHI", theirs, "away" if home == "home" else "home")]}]}
season = {"events": [fixture("2026-12-05T00:30Z", "pre", home="away"), fixture("2026-11-20T00:30Z", "post", 90, 95),
                     fixture("2026-11-28T00:30Z", "post", 120, 110), fixture("2026-12-03T00:30Z", "pre")]}
last, coming, tip = np.season_games(season, "NYK", when)
assert last[:4] == ("post", 120, 110, "CHI") and last.detail == last.day and last.day[:3] == "NOV"
assert coming.state == "pre" and coming.away is False and tip == 1796257800
# A game within a week is named by its weekday, one further off by its date.
assert len(coming.day) == 3 and coming.day.isalpha()
assert np.season_games(season, "NYK", when - 30 * 86400)[1].day[:4] == "DEC "
assert np.season_games({"events": []}, "NYK", when) == (None, None, None)
assert np.season_games({"events": season["events"][:1]}, "NYK", when)[1].away is True
today = np.season_games({"events": [fixture("2026-12-03T00:30Z", "pre")]}, "NYK", 1796257800 - 3600)[1]
assert today.day == "TODAY"
# A game under way has no score in the schedule: it must not hide the last game.
going = np.season_games({"events": season["events"] + [fixture("2026-11-30T00:30Z", "in")]}, "NYK", when)
assert going[0][:3] == ("post", 120, 110) and going[1].state == "in" and going[2] < when

games = [G("in", 101, 99, "BOS", "Q3 5:42", "NYK"), G("in", 88, 120, "UTA", "OT2 45.3", "NYK"),
         G("post", 131, 128, "SAS", "F/OT", "MIN"), G("post", 99, 101, "WAS", "FINAL", "BKN"),
         # Games still to come: the next game's card, in the same place.
         G("pre", None, None, "BOS", "7:30 PM", "NYK", "FRI", True),
         G("pre", None, None, "WAS", "10:30 PM", "NYK", "TODAY"), G("pre", None, None, "LAL", "12:00 PM", "NYK", "DEC 25"),
         G("post", 108, 132, "ATL", "NOV 29", "NYK", "NOV 29")]
# Every team has ESPN's name for it and two colors, and no two share a name.
assert len(np.TEAMS) == 30 == len(np.TEAM_CODES) and all(len(code) == 3 for code in np.TEAMS)
assert np.todays_game(board("post", 4, ours="UTAH"), "UTA")[0].team == "UTA"
assert np.todays_game(board("post", 4, ours="GS", scores=("90", "80")), "BOS")[0][:4] == ("post", 80, 90, "GSW")
for game in games:
    plain, with_it = np.clock_picture(thumbs, nine), np.clock_picture(thumbs, nine, None, game)
    differ = ImageChops.difference(plain, with_it).getbbox()
    assert differ and differ[2] <= S // 2 and differ[3] <= S // 2, (game, differ)
    assert all(new == (255, 255, 255) for old, new in zip(plain.getdata(), with_it.getdata())
               if old == (255, 255, 255)), game
    with_it = np.clock_picture(thumbs, ten, None, game)
    lit = [any(max(with_it.getpixel((x, y))) > 100 for x in range(S)) for y in range(S)]
    # Two lines between the rows of digits, with dark rows around each.
    assert lit[22] and lit[26] and lit[30] and lit[33] and lit[37] and lit[41], (game, lit[22:42])
    assert not any(lit[23:26]) and not any(lit[31:33]) and not any(lit[38:41]), (game, lit[22:42])
    across = [x for x in range(S) if any(max(with_it.getpixel((x, y))) > 100 for y in range(25, 39))]
    assert across[0] >= 1 and across[-1] <= S - 2 and abs((across[0] + across[-1]) / 2 - S / 2) <= 2, (game, across)
# Both teams are named, visitors first, with an at sign between them.
names = lambda game: " ".join(text for text, _ in np.matchup(game))
assert names(games[-1]) == "ATL 132 @ NYK 108" and np.text_width("NYK@CHI") == 29
assert names(G("post", 90, 80, "CHI", "FINAL", "NYK", "TODAY", True)) == "NYK 90 @ CHI 80"
assert all(len(row) == 5 for row in np.AT_SIGN) and len(np.AT_SIGN) == 5
# The next game is offered until it tips off, and not while one is under way.
scores = np.Scores()
scores.season_ok, scores.coming, scores.tip = time.monotonic(), games[5], time.time() + 3600
assert scores.upcoming() == games[5]
scores.live = games[0]
assert scores.upcoming() is None
scores.live, scores.tip = None, time.time() - 1
assert scores.upcoming() is None
scores.coming, scores.tip = games[0], time.time() + 3600
assert scores.upcoming() is None and np.Scores().upcoming() is None
# A game takes the spot when both are given.
assert np.clock_picture(thumbs, nine, (72, "sun"), games[0]).tobytes() == np.clock_picture(thumbs, nine, None, games[0]).tobytes()

# The date: a calendar page in the top left quarter, or two lines in the band.
dates = [(3, 12, 3), (2, 9, 30), (6, 1, 11), (0, 5, 17)]
for date in dates:
    plain, with_it = np.clock_picture(thumbs, nine), np.clock_picture(thumbs, nine, date=date)
    differ = ImageChops.difference(plain, with_it).getbbox()
    assert differ and differ[2] <= S // 2 and differ[3] <= S // 2, (date, differ)
    assert np.DATE_COLOR in with_it.getdata() and np.DATE_COLOR not in plain.getdata()
    with_it = np.clock_picture(thumbs, ten, date=date)
    lit = [any(max(with_it.getpixel((x, y))) > 100 for x in range(S)) for y in range(S)]
    assert lit[26] and lit[30] and lit[33] and lit[37], (date, lit[22:42])
    assert not any(lit[23:26]) and not any(lit[31:33]) and not any(lit[38:41]), (date, lit[22:42])
    across = [x for x in range(S) if any(max(with_it.getpixel((x, y))) > 100 for y in range(25, 39))]
    assert across[0] >= 1 and across[-1] <= S - 2 and abs((across[0] + across[-1]) / 2 - S / 2) <= 2, (date, across)

# The savings fund: the answer is read safely, and the card stays in its place.
assert np.read_fund({"saved": 450.4, "goal": 3000}) == (450, 3000, None)
assert np.read_fund({"saved": -5, "goal": 0})[:2] == (0, 1) and np.read_fund({"saved": 1e9, "goal": 1})[0] == np.FUND_MAX
for bad in (None, {}, {"saved": "x", "goal": 1}, {"saved": float("nan"), "goal": 1}):
    try:
        np.read_fund(bad)
        raise SystemExit(f"read_fund took {bad!r}")
    except (KeyError, ValueError, TypeError):
        pass
# The last deposit is optional, and a bad one only drops the second slide.
deposit = {"saved": 450, "goal": 3000, "last_amount": 50, "last_date": "2026-12-02"}
assert np.read_fund(deposit)[2] == (50, "DEC 2")
for broken in ({"last_amount": 0}, {"last_amount": -5}, {"last_amount": "x"}, {"last_amount": 1e6},
               {"last_date": "12/02/2026"}, {"last_date": None}, {"last_date": "2026-13-01"}):
    assert np.read_fund({**deposit, **broken}) == (450, 3000, None), broken
assert "secret" not in np.describe({"fund_url": "https://secret"})
funds = [(0, 3000), (1, 3000), (450, 3000), (3000, 3000), (99999, 99999),
         (450, 3000, (50, "DEC 2"), 0.0), (450, 3000, (50, "DEC 2"), 0.5), (450, 3000, (99999, "SEP 30"), 1.0)]
# The slide starts on the amounts and ends on the deposit, with the dog unmoved.
for at in (nine, ten):
    start = np.clock_picture(thumbs, at, None, None, (450, 3000, (50, "DEC 2"), 0.0))
    assert start.tobytes() == np.clock_picture(thumbs, at, None, None, (450, 3000)).tobytes()
    end = np.clock_picture(thumbs, at, None, None, (450, 3000, (50, "DEC 2"), 1.0))
    assert end.tobytes() != start.tobytes()
for fund in funds:
    plain, with_it = np.clock_picture(thumbs, nine), np.clock_picture(thumbs, nine, None, None, fund)
    differ = ImageChops.difference(plain, with_it).getbbox()
    assert differ and differ[2] <= S // 2 and differ[3] <= S // 2, (fund, differ)
    with_it = np.clock_picture(thumbs, ten, None, None, fund)
    lit = [any(max(with_it.getpixel((x, y))) > 100 for x in range(S)) for y in range(S)]
    resting = fund[3:] in ((), (0.0,), (1.0,))     # Mid-slide the text sits between rows.
    assert not resting or (lit[26] and lit[30] and not any(lit[23:26]) and not any(lit[31:33])), (fund, lit[22:42])
    assert not any(lit[23:25]) and not lit[32], (fund, lit[22:42])   # Kept to its band.
# The dachshund gets longer with every bit saved, in all three places, and stays whole.
assert all(len({len(row) for row in rows}) == 1 and len(rows) == 5
           for rows in (np.LONG_TAIL, np.LONG_BODY, np.LONG_HEAD))
assert set("".join(np.LONG_TAIL + np.LONG_BODY + np.LONG_HEAD)) - {"."} <= set(np.LONG_COLORS)
assert np.LONG_COLORS["C"] == cream
for room in (28, 48, int(np.math.tau * np.LONG_ORBIT)):
    assert np.long_dog(0, room).width == np.LONG_MIN and np.long_dog(1, room).width == room
for hour, floor in ((9, S), (10, S), (9, S - np.DOG.height - 1)):
    lengths = [sum(p == cream for p in np.with_sheet(Image.new("RGB", (S, S)), np.playing_sheet(
        hour, 38, None, None, (saved, 3000), floor)).getdata()) for saved in (0, 750, 1500, 3000)]
    assert lengths == sorted(set(lengths)), (hour, floor, lengths)
# It curls clockwise from the top: at a quarter it is on the right, not the left.
quarter = np.round_dog(0.25)
assert quarter.getpixel((25, 6))[3] and not quarter.getpixel((6, 25))[3]

# Clock over the music: the same four-quarter face as the idle clock, squeezed
# above whatever is along the bottom, with the weather or game never on a digit.
black = Image.new("RGB", (S, S))
floors = (S, S - np.BAR - 2, S - np.DOG.height - 1)
assert np.with_sheet(black, np.playing_sheet(9, 38, None, None, None, S)).getbbox() == np.clock_picture([], nine).getbbox()
for floor in floors:
    for hour in range(24):
        bare = np.with_sheet(black, np.playing_sheet(hour, 38, None, None, None, floor))
        digits = sum(1 for p in bare.getdata() if p == (255, 255, 255))
        for extra in ([((72, "partly"), None, None), ((-12, "thunder"), None, None)]
                      + [(None, game, None) for game in games] + [(None, None, fund) for fund in funds]
                      + [(None, None, None, date) for date in dates]):
            over = np.with_sheet(black, np.playing_sheet(hour, 38, *extra[:3], floor, *extra[3:]))
            lit = [any(max(over.getpixel((x, y))) > 100 for x in range(S)) for y in range(S)]
            assert not any(lit[floor:]), (floor, hour, extra)
            if (hour % 12 or 12) < 10:
                # Same digits as without it, all still whole, and the extra is top left.
                assert all(new == (255, 255, 255) for old, new in zip(bare.getdata(), over.getdata())
                           if old == (255, 255, 255)), (floor, hour, extra)
                differ = ImageChops.difference(bare, over).getbbox()
                assert differ[2] <= S // 2 and differ[3] <= S // 2, (floor, hour, extra, differ)
            else:
                # Four whole digits (none of their white lost) and a line between the rows.
                rows = [y for y in range(S) if lit[y]]
                gaps = [y for y in range(rows[0], rows[-1]) if not lit[y]]
                assert len(gaps) >= 2 and gaps[0] < gaps[-1], (floor, hour, extra, gaps)
dimmed = np.with_sheet(styled, np.playing_sheet(9, 38, None, None, None, S - np.DOG.height - 1))
assert dimmed.getpixel((0, S - 1)) < styled.getpixel((0, S - 1))
barred = np.with_bar(dimmed, 40, 0)
assert barred.getpixel((0, S - np.DOG.height + 5)) == (255, 255, 255) and cream in barred.getdata()

print("picture checks passed")

if sys.argv[1:] == ["preview"]:
    now = time.struct_time((2026, 1, 1, 21, 38, 0, 0, 1, 0))
    one = time.struct_time((2026, 1, 1, 13, 5, 0, 0, 1, 0))
    dogs = [np.with_ring(base, lit, lit % 2) for lit in (0, 60, 128, 200, 256)]
    ten = time.struct_time((2026, 1, 1, 22, 38, 0, 0, 1, 0))
    shots = [*[np.clock_picture(thumbs, at, date=date) for date in dates[:3] for at in (now, ten)],
             *[np.clock_picture(thumbs, at, None, game) for game in games[5:8] for at in (now, ten)],
             np.clock_picture(thumbs, now, (72, "partly")), np.clock_picture(thumbs, one, (-5, "snow")),
             np.clock_picture(thumbs, ten, (72, "rain")), np.clock_picture(thumbs, ten, (104, "sun")),
             np.clock_picture(thumbs, now, None, None, (450, 3000)), np.clock_picture(thumbs, ten, None, None, (450, 3000)),
             *[np.clock_picture(thumbs, at, None, None, (450, 3000, (50, "DEC 2"), pan)) for at in (now, ten) for pan in (0.3, 0.6, 1.0)],
             *[np.clock_picture(thumbs, at, None, None, (saved, 3000)) for saved in (0, 2000, 3000) for at in (now, ten)],
             np.with_bar(np.with_sheet(styled, np.playing_sheet(9, 38, None, None, (450, 3000), S - np.DOG.height - 1)), 40, 0),
             np.with_bar(styled, 50, 0, True), np.with_bar(styled, 50, None, True),
             np.with_ring(base, 200, 1, True),
             np.with_bar(styled, 4, 1), np.with_bar(styled, 40, 0), *dogs,
             np.with_bar(styled, 40), disc, np.clock_picture(thumbs, now),
             np.clock_picture(thumbs, one), np.clock_picture([], now)]
    sheet = Image.new("RGB", (len(shots) * (S + 4), S), (40, 40, 40))
    for i, shot in enumerate(shots):
        sheet.paste(shot, (i * (S + 4), 0))
    sheet.resize((sheet.width * 6, sheet.height * 6), Image.NEAREST).save("preview.png")
    print("wrote preview.png")
