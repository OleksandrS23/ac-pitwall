"""The settings the page shows: where each one lives, its label, its category and which values are allowed.

The limits are the ones AssettoServer and its plugins check at the start: a value outside them would keep the server from starting.
"""
import re

from .files import BadRequest

AIDS = [["0", "Not allowed"], ["1", "Only if the car has it"], ["2", "Allowed"]]
ONOFF = [["0", "No"], ["1", "Yes"]]
OPEN = [["0", "Closed"], ["1", "Always open"], ["2", "Until the start"]]
# With WeatherFX the server only looks at "type="; the plain names of the old game all mean the same.
SKY = [["3_clear", "Server default"]] + [[f"3_clear_type={n}", name] for n, name in (
    (15, "Clear sky"), (16, "Few clouds"), (17, "Scattered clouds"), (18, "Very cloudy"), (19, "Overcast"),
    (21, "Mist"), (20, "Fog"), (3, "Light drizzle"), (4, "Drizzle"), (5, "Heavy drizzle"),
    (6, "Light rain"), (7, "Rain"), (8, "Heavy rain"), (0, "Light thunderstorm"), (1, "Thunderstorm"), (2, "Heavy thunderstorm"),
    (9, "Light snow"), (10, "Snow"), (11, "Heavy snow"), (31, "Strong wind"))]
# the same ones, after the first, as the running server calls them
SKY_NAMES = ("Clear FewClouds ScatteredClouds BrokenClouds OvercastClouds Mist Fog LightDrizzle Drizzle HeavyDrizzle LightRain Rain HeavyRain LightThunderstorm Thunderstorm "
             "HeavyThunderstorm LightSnow Snow HeavySnow Windy").split()
LANG = [["en", "English"], ["de", "German"]]


def adv(field):
    """Shown under "Advanced"."""
    return {**field, "adv": True}


# ---------------------------------------------------------------- server_cfg.ini: base, one track or one class

def num(section, key, label, lo, hi, unit="", help="", default=None):
    return dict(section=section, key=key, label=label, type="int", min=lo, max=hi, unit=unit, help=help, default=default)


def pick(section, key, label, options, help="", default=None):
    return dict(section=section, key=key, label=label, type="pick", options=options, help=help, default=default)


# ---------------------------------------------------------------- YAML: one value for everything

EXTRA, TOOLS, PORTAL = "extra_cfg", "plugin_server_tools_cfg", "plugin_web_portal_cfg"


def yes(file, key, label, default, help=""):
    return dict(section=file, key=key, label=label, type="bool", help=help, default=default, file=f"cfg/{file}.yml")


def amount(file, key, label, lo, hi, default, unit="", help="", kind="int"):
    return dict(section=file, key=key, label=label, type=kind, min=lo, max=hi, unit=unit, help=help, default=default, file=f"cfg/{file}.yml")


def words(file, key, label, default="", help=""):
    return dict(section=file, key=key, label=label, type="text", help=help, default=default, file=f"cfg/{file}.yml")


def option(file, key, label, options, default, help=""):
    return dict(section=file, key=key, label=label, type="pick", options=options, help=help, default=default, file=f"cfg/{file}.yml")


SERVER = [
    dict(id="sessions", title="Sessions", fields=[
        num("PRACTICE", "TIME", "Practice", 1, 1440, "min"),
        num("QUALIFY", "TIME", "Qualifying", 1, 1440, "min"),
        num("RACE", "LAPS", "Race laps", 0, 999, "laps", "With 0 laps, the race runs on time."),
        num("RACE", "TIME", "Race time", 0, 1440, "min", "Only counts when the laps are 0."),
        num("RACE", "WAIT_TIME", "Wait before the start", 0, 600, "s"),
        pick("RACE", "IS_OPEN", "Joining the race", OPEN),
        adv(pick("PRACTICE", "IS_OPEN", "Joining practice", OPEN[:2])),
        adv(pick("QUALIFY", "IS_OPEN", "Joining qualifying", OPEN[:2])),
        adv(pick("PRACTICE", "INFINITE", "Endless practice", ONOFF, "Only ends when you change the session.", "0")),
        adv(num("SERVER", "QUALIFY_MAX_WAIT_PERC", "Time to finish the qualifying lap", 100, 500, "%",
                "With 120, it waits for laps up to 20% slower than the best one.", 120)),
        adv(num("SERVER", "RACE_OVER_TIME", "Time to finish after the winner", 0, 3600, "s")),
        adv(num("SERVER", "RESULT_SCREEN_TIME", "Results screen", 1, 600, "s")),
        adv(num("SERVER", "REVERSED_GRID_RACE_POSITIONS", "Second race with a reversed grid", 0, 60, "slots",
                "How many of the top places are reversed. 0 means no second race.")),
        adv(pick("SERVER", "RACE_EXTRA_LAP", "Extra lap in timed races", ONOFF)),
        adv(pick("SERVER", "LOOP_MODE", "Back to practice after the race", ONOFF, default="1")),
    ]),
    dict(id="rules", title="Rules", fields=[
        num("SERVER", "DAMAGE_MULTIPLIER", "Damage", 0, 400, "%"),
        num("SERVER", "FUEL_RATE", "Fuel use", 0, 500, "%"),
        num("SERVER", "TYRE_WEAR_RATE", "Tyre wear", 0, 500, "%"),
        num("SERVER", "ALLOWED_TYRES_OUT", "Wheels allowed off track", -1, 4, "", "-1 gives no penalty."),
        pick("SERVER", "START_RULE", "Jump start", [["0", "Car locked"], ["1", "Back to the pits"], ["2", "Drive-through"]]),
        adv(num("SERVER", "RACE_PIT_WINDOW_START", "Mandatory stop: from", 0, 999, "",
                "In laps, or in minutes in a timed race. 0 and 0 turn it off.")),
        adv(num("SERVER", "RACE_PIT_WINDOW_END", "Mandatory stop: until", 0, 999)),
        adv(pick("SERVER", "RACE_GAS_PENALTY_DISABLED", "Remove the throttle cut penalty", ONOFF, default="0")),
        adv(yes(EXTRA, "EnableGlobalDrs", "DRS everywhere on track", True)),
        adv(yes(EXTRA, "EnableUnlimitedP2P", "Unlimited push-to-pass", True)),
        adv(dict(section="SERVER", key="LEGAL_TYRES", label="Allowed tyres", type="text", default="",
                 help="Short names separated by semicolons, like S;M;H. Empty allows them all.")),
    ]),
    dict(id="aids", title="Driving aids", fields=[
        pick("SERVER", "ABS_ALLOWED", "ABS", AIDS),
        pick("SERVER", "TC_ALLOWED", "Traction control", AIDS),
        pick("SERVER", "STABILITY_ALLOWED", "Stability control", ONOFF),
        pick("SERVER", "AUTOCLUTCH_ALLOWED", "Automatic clutch", ONOFF),
        pick("SERVER", "TYRE_BLANKETS_ALLOWED", "Tyre blankets", ONOFF),
        adv(pick("SERVER", "FORCE_VIRTUAL_MIRROR", "Force virtual mirror", ONOFF)),
        adv(yes(EXTRA, "ForceLights", "Force headlights on", False)),
    ]),
    dict(id="weather", title="Weather and time", fields=[
        pick("WEATHER_0", "GRAPHICS", "Sky", SKY, "Rain only shows, and only matters, with a CSP version that has it."),
        dict(section="SERVER", key="SUN_ANGLE", label="Time of day", type="clock", help=""),
        num("WEATHER_0", "BASE_TEMPERATURE_AMBIENT", "Air temperature", 0, 50, "°C"),
        num("WEATHER_0", "BASE_TEMPERATURE_ROAD", "Tarmac above air", -20, 40, "°C"),
        num("WEATHER_0", "WIND_BASE_SPEED_MAX", "Maximum wind", 0, 60, "km/h"),
        adv(num("WEATHER_0", "WIND_BASE_SPEED_MIN", "Minimum wind", 0, 60, "km/h")),
        adv(num("WEATHER_0", "WIND_BASE_DIRECTION", "Wind direction", 0, 359, "°")),
        adv(num("WEATHER_0", "WIND_VARIATION_DIRECTION", "Wind direction variation", 0, 360, "°")),
        adv(num("WEATHER_0", "VARIATION_AMBIENT", "Air temperature variation", 0, 20, "°C")),
        adv(num("WEATHER_0", "VARIATION_ROAD", "Tarmac temperature variation", 0, 20, "°C")),
        adv(num("SERVER", "TIME_OF_DAY_MULT", "Speed of time", 0, 60, "×", "With 10, an hour in the game takes 6 minutes. 0 stops the clock.")),
        adv(yes(EXTRA, "EnableRealTime", "Use the real time at the track", False, "The time of day chosen above no longer counts.")),
        adv(yes(EXTRA, "LockServerDate", "Keep today's date", True, "So sunrise and sunset do not drift when time runs fast.")),
        adv(yes(TOOLS, "RealWeather", "Use the real weather at the track", False, "Gets the weather from the internet. The chosen sky and temperature no longer count.")),
        adv(amount(TOOLS, "RealWeatherUpdateMinutes", "Update the real weather every", 1, 240, 10, "min")),
        adv(amount(TOOLS, "RealWeatherTransitionSeconds", "Length of a weather change", 0, 1800, 120, "s")),
        adv(yes(EXTRA, "EnableWeatherFx", "CSP weather", True, "Needed for rain and for real weather.")),
        adv(amount(EXTRA, "RainTrackGripReductionPercent", "Extra grip loss in the rain", 0, 0.5, 0, "",
                   "From 0 to 0.5 (half). Only for players without the CSP rain physics.", "float")),
    ]),
    dict(id="grip", title="Grip", fields=[
        num("DYNAMIC_TRACK", "SESSION_START", "Grip at the start", 50, 100, "%"),
        num("DYNAMIC_TRACK", "LAP_GAIN", "Laps to gain 1% grip", 0, 2000, "laps", "0 keeps the grip fixed."),
        adv(num("DYNAMIC_TRACK", "SESSION_TRANSFER", "Grip carried over to the next session", 0, 100, "%")),
        adv(num("DYNAMIC_TRACK", "RANDOMNESS", "Random variation", 0, 10, "± %")),
    ]),
    dict(id="votes", title="Votes", fields=[
        yes(EXTRA, "EnableSessionVote", "Vote to change session", True),
        yes(EXTRA, "EnableKickPlayerVote", "Vote to kick someone", True),
        adv(num("SERVER", "VOTING_QUORUM", "Votes to change session", 0, 100, "%")),
        adv(num("SERVER", "KICK_QUORUM", "Votes to kick", 0, 90, "%", default=80)),
        adv(num("SERVER", "VOTE_DURATION", "Length of a vote", 5, 300, "s")),
        adv(amount(EXTRA, "VoteKickMinimumConnectedPlayers", "Players needed to vote", 3, 60, 3)),
    ]),
    dict(id="server", title="Server", fields=[
        dict(section="SERVER", key="NAME", label="Name", type="text", required=True, help="{track} and {class} are replaced with the track and the class."),
        num("SERVER", "MAX_CLIENTS", "Total slots", 1, 60, "cars", "People and bots. Should not be more than the pit boxes of the track."),
        dict(section="SERVER", key="PASSWORD", label="Password to join", type="secret", help="Changes for everyone at the next start."),
        dict(section="SERVER", key="ADMIN_PASSWORD", label="Admin password", type="secret", help="Whoever has it controls the server."),
        words(EXTRA, "ServerDescription", "Description", "", "Shown in Content Manager."),
        dict(section="welcome", key="TEXT", label="Welcome message", type="long", max=2000, help="Shown to everyone who joins.", default="", file="cfg/welcome.txt"),
        adv(yes(TOOLS, "AnnounceRaceResult", "Post the final results in the chat", True)),
        adv(yes(TOOLS, "PlayerStats", "Keep statistics and best laps", True)),
        adv(option(TOOLS, "ChatLanguage", "Language of the messages", LANG, "en")),
        adv(yes(TOOLS, "ServerNameCounts", "Number of bots and people in the name", True)),
        adv(words(TOOLS, "PublicAddress", "Address for friends to join", "", "Empty uses the public IP.")),
        adv(option(PORTAL, "LandingPage", "Public page of the server", [["Join", "How to join"], ["Live", "Live timing"], ["None", "None"]], "Join")),
        adv(yes(PORTAL, "LiveView", "Live timing without a password", True, "Anyone who reaches the server's address can watch the race, but not change anything.")),
        adv(amount(PORTAL, "LiveViewHz", "Live timing updates per second", 1, 10, 5)),
        adv(yes(PORTAL, "JoinShowLan", "Show the home network address on the join page", False)),
        adv(pick("SERVER", "REGISTER_TO_LOBBY", "Show in the game's public list", ONOFF, "With this on, anyone can see that the server exists.", "0")),
    ]),
    dict(id="network", title="Network and joining", fields=[
        amount(EXTRA, "PlayerLoadingTimeoutMinutes", "Longest time to load the track", 1, 60, 10, "min", "Raise this if a friend with a slow PC gets disconnected."),
        amount(EXTRA, "MinimumCSPVersion", "Minimum CSP version", 2651, 9999, 2651, "", "2651 is 0.2.0."),
        adv(amount(EXTRA, "PlayerChecksumTimeoutSeconds", "Time to check the files", 10, 600, 40, "s")),
        adv(yes(EXTRA, "EnableAlternativeCarChecksums", "Accept several versions of the same car", False)),
        adv(yes(EXTRA, "UseSteamAuth", "Check Steam accounts", False)),
        adv(num("SERVER", "CLIENT_SEND_INTERVAL_HZ", "Updates per second", 10, 60, "Hz", "More is smoother and uses more bandwidth.", 20)),
        adv(amount(EXTRA, "NetworkBubbleDistance", "Distance with full updates", 50, 10000, 500, "m")),
        adv(amount(EXTRA, "OutsideNetworkBubbleRefreshRateHz", "Updates of far away cars", 1, 60, 10, "Hz")),
    ]),
]


# ---------------------------------------------------------------- bots

def real(key, label, lo, hi, step, unit="", help="", live=""):
    return dict(key=key, label=label, type="float", min=lo, max=hi, step=step, unit=unit, help=help, live=live)


def flag(key, label, help="", live=""):
    return dict(key=key, label=label, type="bool", help=help, live=live)


def choice(key, label, options, help="", live=""):
    return dict(key=key, label=label, type="pick", options=options, help=help, live=live)


# live: applied to the running server at once. Without it, from the next start.
BOTS = [
    dict(id="level", title="How many and how fast", fields=[
        real("MaxBots", "Bots on track", -1, 60, 1, "", "-1 uses all the bot slots of the class.", "count"),
        real("AiStrength", "Strength", 50, 110, 1, "%", "100% is the limit of the car on this track.", "strength"),
        real("AiStrengthSpread", "Spread between bots", 0, 30, 1, "± %", "With 88 ± 3, bots go from 85 to 91%.", "spread"),
        real("AiAggression", "Aggression", 0, 100, 5, "%", "How early they attack and how much they defend.", "aggression"),
        real("RubberBanding", "Rubber banding", 0, 100, 5, "%", "Those ahead wait for you and those behind speed up. 0 turns it off.", "rubber"),
        adv(real("AiAggressionVariation", "Aggression variation", 0, 100, 5, "± %")),
        adv(choice("AiStrengthReference", "What 100% means", [["Field", "All cars at the same pace"], ["Car", "Each car at its own pace"]])),
        adv(choice("AiStrengthDistribution", "How the strengths are spread", [["Even", "In even steps"], ["Random", "Random"]])),
        adv(real("RubberBandingAhead", "Rubber band: how much those ahead slow down", 0, 30, 0.5, "%", "At most, with the effect at 100%.")),
        adv(real("RubberBandingBehind", "Rubber band: how much those behind speed up", 0, 30, 0.5, "%", "At most, with the effect at 100%.")),
        adv(real("RubberBandingDistance", "Rubber band: distance for the full effect", 10, 5000, 10, "m")),
        adv(real("RubberBandingTime", "Rubber band: time until the full effect", 1, 600, 5, "s")),
    ]),
    dict(id="grid", title="Grid and sessions", fields=[
        choice("PlayerGridPosition", "Where you start without qualifying", [["Default", "Normal order"], ["First", "At the front"], ["Middle", "In the middle"], ["Last", "At the back"], ["Random", "Random"]]),
        choice("BotGridOrder", "Order of the bots on the grid", [["Qualifying", "By qualifying"], ["SlowestFirst", "Slowest at the front"], ["Random", "Random"]], "", "grid"),
        flag("PlayersCanTakeBotSlots", "A person can take a bot's car"),
        flag("TakeOverDisconnectedPlayers", "A bot finishes the race of whoever drops out", "", "takeover"),
        adv(flag("RandomizeBotGrid", "Shuffle the bots when there is no qualifying")),
        adv(choice("Practice", "In practice", [["Drive", "They drive"], ["Parked", "They stay in the pits"]])),
        adv(choice("Qualifying", "In qualifying", [["Drive", "They drive"], ["Parked", "They stay in the pits"]])),
        adv(choice("SessionStart", "They start practice", [["Pits", "From the pits"], ["Track", "Already on track"]])),
        adv(real("PracticeBotDelaySeconds", "First bot leaves in practice after", 0, 600, 5, "s", "So you have a clear track at the start.")),
        adv(real("QualifyingBotDelaySeconds", "First bot leaves in qualifying after", 0, 600, 5, "s")),
        adv(real("PitReleaseIntervalSeconds", "Time between bots leaving", 1, 120, 1, "s")),
        adv(flag("EstimateLapsAtSessionEnd", "Do not wait for the bots' last lap", "When the time is up, their lap is estimated.")),
        adv(real("CoolDownPace", "Pace after the chequered flag", 0.2, 1, 0.1, "×")),
        adv(dict(key="TakeoverNameSuffix", label="Text in the name when a bot stands in for someone", type="text", help="")),
    ]),
    dict(id="errors", title="Mistakes and contact", fields=[
        flag("HumanErrors", "They make human mistakes", "", "errors"),
        flag("Spins", "They can spin", "", "spins"),
        flag("BotContacts", "They touch when fighting", "", "contacts"),
        flag("BotDamage", "They take damage"),
        flag("RealisticStart", "Realistic starts", "", "realstart"),
        flag("WeightAndTyres", "Weight and tyres", "The weight moves when they brake and accelerate, and slides get a cause: too much throttle in a slow corner, or a light rear under braking. A strong rear-drive car slides more than a GT3. The strength still means the same lap time.", "weight"),
        flag("BodyMotion", "Their cars lean on the springs", "Out of the corners, and nose down when they brake. A road car leans clearly, a GT3 only a little. Lap times stay the same.", "body"),
        adv(real("HumanErrorsBelow", "Make mistakes below strength", 0, 110, 1, "%")),
        adv(real("HumanErrorsFull", "Most mistakes at strength", 0, 110, 1, "%")),
        adv(flag("LineErrors", "They miss their line", "", "lines")),
        adv(flag("GrassMoments", "They put wheels on the grass", "", "grass")),
        adv(flag("PersonalLines", "Each with its own line", "", "personallines")),
        adv(real("BotDamageFactor", "Bot damage", 0, 10, 0.1, "×", "Multiplies the damage in Settings.")),
    ]),
    dict(id="space", title="Room and flags", fields=[
        flag("BlueFlags", "Lapped bots let you by", "", "blueflags"),
        flag("YellowFlags", "They slow down under yellow", "", "yellowflags"),
        real("PlayerSideMargin", "Room they leave you", 0, 3, 0.1, "m"),
        adv(real("SideMargin", "Room between bots", 0, 3, 0.1, "m")),
        adv(real("PlayerOverlap", "When they count you as alongside", 0, 10, 0.5, "m", "More metres means they give you room sooner.")),
        adv(real("EdgeMargin", "Distance to the edge", -1, 3, 0.1, "m")),
        adv(real("SlipstreamStrength", "Slipstream", 0, 2.8, 0.1, "×")),
        adv(real("ImpatienceSeconds", "Time until they lose patience", 0, 600, 5, "s", "Behind a slower car. 0 turns it off.")),
        adv(real("UnstuckSeconds", "Time stopped before they clear a jam", 1, 60, 1, "s")),
        adv(real("GhostAfterSeconds", "When stuck this long, they drive through cars", 0, 300, 5, "s", "0 turns it off. Otherwise, 10 to 300.")),
        adv(flag("UseTrackHints", "Follow the track's speed hints")),
    ]),
    dict(id="pits", title="Pits, tyres and fuel", fields=[
        flag("PitStops", "They make pit stops"),
        flag("Fuel", "They use fuel"),
        flag("TyreWear", "They wear tyres"),
        adv(real("TyreWearFactor", "Bot tyre wear", 0, 10, 0.1, "×")),
        adv(real("TyreChangeGrip", "They change tyres below this grip", 0.5, 1, 0.01, "", "1 is a new tyre. With 0.95, they change after losing 5%.")),
        adv(real("PitSpeedKmh", "Pit lane speed limit", 20, 200, 5, "km/h")),
        adv(real("PracticeFuelLaps", "Fuel in practice", 1, 100, 1, "laps")),
        adv(real("QualifyingFuelLaps", "Fuel in qualifying", 1, 100, 1, "laps")),
    ]),
    dict(id="rain", title="Rain and lights", fields=[
        flag("RainCaution", "They take more care in the rain", "", "raincaution"),
        flag("HighBeams", "They use high beams at night", "", "highbeams"),
        flag("FlashLights", "They flash their lights", "", "flash"),
        adv(real("RainGripLoss", "Grip they lose in the rain", 0, 3, 0.1, "×", "1 is normal. With 0, rain does not slow them down.")),
        adv(real("HighBeamRange", "Clear distance for high beams", 10, 1000, 5, "m")),
        adv(flag("FlashLightsDaytime", "They also flash during the day")),
        adv(real("FlashStartDelaySeconds", "No flashing at the start of the race", 0, 3600, 10, "s")),
        adv(flag("PitLimiterFlash", "They blink their lights in the pit lane")),
        adv(flag("DaytimeLights", "Lights on during the day")),
    ]),
    dict(id="names", title="Names and chat", fields=[
        dict(key="NamePrefix", label="Text before the bots' names", type="text", help=""),
        dict(key="Names", label="Bot names", type="names", max=3000, help="One per line. Empty uses made-up names."),
        flag("AnnounceOvertakes", "Announce overtakes", "", "overtakechat"),
        flag("AnnouncePitStops", "Announce pit stops"),
        flag("YellowFlagChat", "Announce yellow flags", "", "yellowchat"),
        adv(choice("ChatLanguage", "Language of the bots' messages", [["", "Same as the server"]] + LANG)),
    ]),
    dict(id="styles", title="Personalities", fields=[
        flag("UsePersonalities", "Each bot has its own personality", "When off, they are all normal drivers."),
    ]),
    dict(id="debug", title="Diagnostics", fields=[
        flag("LogLaps", "Write the bots' laps to the log"),
        flag("Debug", "Detailed log", "Only for finding problems: it writes many files."),
        real("HeightOffset", "Height of the bots on track", -1, 1, 0.01, "m", "If the cars look buried or seem to float."),
        real("ParkHeightAdjust", "Height of the bots in the pits", -1, 1, 0.01, "m"),
    ]),
]


def trait(key, label, lo, hi, step, help=""):
    return dict(key=key, label=label, type="float", min=lo, max=hi, step=step, help=help)


# What makes up one personality.
TRAITS = [
    trait("Aggression", "More or less aggression", -100, 100, 5),
    trait("Attack", "Urge to overtake", 0, 1, 0.1),
    trait("Defend", "Defending", 0, 1, 0.1),
    trait("BrakeBehavior", "Braking", -1, 1, 0.1, "-1 brakes early and gently, 1 brakes at the limit."),
    trait("InsideLine", "Attacks on the inside", 0, 1, 0.1, "From 0.5 it never tries the outside."),
    trait("CornerPass", "Overtakes in corners", 0, 1, 0.1, "0 means only on the straights."),
    trait("GrassPass", "Overtakes over the grass", 0, 1, 0.1),
    trait("Room", "Extra room it leaves alongside", -1, 1, 0.05, "In metres. Negative squeezes."),
    trait("Patience", "Patience", 0, 1, 0.1),
    trait("Composure", "Calm under pressure", 0, 1, 0.1),
    trait("Weaving", "Weaves behind someone", 0, 1, 0.1),
    trait("Smoothness", "Smoothness", 0, 1, 0.1, "Saves tyres and fuel, and costs some time."),
    trait("ApexStyle", "Cornering line", -1, 1, 0.1, "-1 is round, 1 is a late apex."),
    trait("TrackUse", "Use of the track width", -1, 1, 0.1, "1 uses all the kerbs."),
    trait("ExitGreed", "Early throttle on exit", 0, 1, 0.05),
    trait("Launch", "Launch", -1, 1, 0.1, "-1 careful, 1 aggressive."),
    trait("ShiftRpm", "Shift point", -1, 1, 0.1, "-1 shifts early, 1 goes to the limiter."),
    trait("Mistakes", "Mistakes", 0, 5, 0.1, "1 is normal."),
    trait("LineErrors", "Line errors", 0, 5, 0.1, "1 is normal."),
    trait("TyreWear", "Tyre use", 0.2, 3, 0.05, "1 is normal."),
    trait("TyreChangeAt", "Changes tyres below (%)", 0, 100, 1, "0 uses the general value."),
    trait("FuelUse", "Fuel burned", 0.5, 2, 0.01, "1 is normal."),
]
TRAIT_FIELDS = {t["key"]: t for t in TRAITS}

# What the plugin uses when a key is not in the file (BotDriverConfiguration.cs), so the page never shows a wrong "off".
BOT_DEFAULTS = {
    "MaxBots": -1, "AiStrength": 94, "AiStrengthSpread": 3, "AiAggression": 50, "AiAggressionVariation": 10, "RubberBanding": 0,
    "AiStrengthReference": "Field", "AiStrengthDistribution": "Even",
    "RubberBandingAhead": 3, "RubberBandingBehind": 6, "RubberBandingDistance": 200, "RubberBandingTime": 60,
    "PlayerGridPosition": "Default", "BotGridOrder": "Qualifying", "RandomizeBotGrid": True, "Practice": "Drive", "Qualifying": "Drive", "SessionStart": "Pits",
    "PracticeBotDelaySeconds": 10, "QualifyingBotDelaySeconds": 30, "PitReleaseIntervalSeconds": 6, "EstimateLapsAtSessionEnd": True, "CoolDownPace": 0.6,
    "PlayersCanTakeBotSlots": True, "TakeOverDisconnectedPlayers": True, "TakeoverNameSuffix": " (KI)",
    "HumanErrors": True, "HumanErrorsBelow": 87, "HumanErrorsFull": 75, "LineErrors": True, "Spins": True, "GrassMoments": True,
    "BotContacts": True, "BotDamage": True, "BotDamageFactor": 1, "RealisticStart": True, "WeightAndTyres": True, "BodyMotion": True, "PersonalLines": True,
    "PlayerSideMargin": 0.6, "SideMargin": 0.5, "PlayerOverlap": 3, "EdgeMargin": 0.4, "SlipstreamStrength": 1, "ImpatienceSeconds": 25,
    "BlueFlags": True, "YellowFlags": True, "UnstuckSeconds": 4, "GhostAfterSeconds": 25, "UseTrackHints": True,
    "PitStops": True, "Fuel": True, "TyreWear": True, "TyreWearFactor": 1, "TyreChangeGrip": 0.95, "PitSpeedKmh": 80, "PracticeFuelLaps": 4, "QualifyingFuelLaps": 2,
    "RainCaution": True, "RainGripLoss": 1, "HighBeams": True, "HighBeamRange": 85, "FlashLights": True, "FlashLightsDaytime": True,
    "FlashStartDelaySeconds": 90, "PitLimiterFlash": True, "DaytimeLights": False,
    "NamePrefix": "AI-", "Names": [], "AnnounceOvertakes": False, "AnnouncePitStops": True, "YellowFlagChat": True, "ChatLanguage": "",
    "UsePersonalities": True, "LogLaps": True, "Debug": False, "HeightOffset": 0, "ParkHeightAdjust": 0,
}

SERVER_FIELDS = {f"{f['section']}.{f['key']}": f for g in SERVER for f in g["fields"]}
# The ones a race is made of: shown where a race or a class is put together.
RULE_GROUPS = ("rules", "aids", "sessions", "weather", "grip")
RULES = [f"{f['section']}.{f['key']}" for g in SERVER if g["id"] in RULE_GROUPS for f in g["fields"] if not f.get("adv") and not f.get("file")]
# A server from before one of these does not start with it in its file: only offered when the file or the running server has it.
BOT_NEWER = ("WeightAndTyres", "BodyMotion")
BOT_FIELDS = {f["key"]: f for g in BOTS for f in g["fields"]}


def shown(field, raw):
    """A value from the file as the page edits it: the game keeps the time of day as the angle of the sun (0 = 13:00, 225 s a degree)."""
    if field["type"] != "clock" or raw in (None, ""):
        return raw
    try:
        minutes = round((float(raw) * 225 + 46800) / 60) % 1440
    except ValueError:
        return None
    return f"{minutes // 60:02}:{minutes % 60:02}"


def check(field, value):
    """The value as it goes into the file, or a clear complaint."""
    label, kind = field["label"], field["type"]
    if kind == "bool":
        if not isinstance(value, bool):
            raise BadRequest(f"{label}: choose yes or no.")
        return value
    if kind == "pick":
        if str(value) not in [o[0] for o in field["options"]]:
            raise BadRequest(f"{label}: unknown option.")
        return str(value)
    if kind == "clock":
        m = re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)", str(value))
        if not m:
            raise BadRequest(f"{label}: write the time like 14:30.")
        return f"{(int(m[1]) * 3600 + int(m[2]) * 60 - 46800) / 225:.3f}".rstrip("0").rstrip(".")
    if kind in ("int", "float"):
        try:
            n = float(str(value).replace(",", "."))
        except ValueError:
            raise BadRequest(f"{label}: must be a number.") from None
        if not field["min"] <= n <= field["max"]:  # also refuses NaN
            raise BadRequest(f"{label}: must be between {field['min']} and {field['max']}.")
        if kind == "int" and n != int(n):
            raise BadRequest(f"{label}: must be a whole number.")
        if field["key"] == "GhostAfterSeconds" and 0 < n < 10:
            raise BadRequest(f"{label}: 0, or at least 10.")
        return int(n) if n == int(n) else round(n, 3)
    if kind in ("long", "names"):
        lines = [l.rstrip() for l in (value if isinstance(value, list) else str(value).splitlines())]
        if sum(len(l) + 1 for l in lines) > field["max"]:
            raise BadRequest(f"{label}: the text is too long.")
        if any(re.search(r"[\x00-\x08\x0b-\x1f]", l) for l in lines):
            raise BadRequest(f"{label}: some characters are not allowed.")
        return [l.strip() for l in lines if l.strip()] if kind == "names" else "\n".join(lines).strip("\n") + "\n"
    value = str(value) if field["key"] == "TakeoverNameSuffix" else str(value).strip()
    if any(c in value for c in "\r\n") or len(value) > 200:
        raise BadRequest(f"{label}: one line, up to 200 characters.")
    if field.get("required") and not value:
        raise BadRequest(f"{label}: cannot be empty.")
    if field["key"] == "ADMIN_PASSWORD" and not value:
        raise BadRequest(f"{label}: cannot be empty.")
    return value
