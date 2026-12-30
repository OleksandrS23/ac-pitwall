# Pitwall

[![Tests](https://github.com/OleksandrS23/ac-pitwall/actions/workflows/build.yml/badge.svg)](https://github.com/OleksandrS23/ac-pitwall/actions/workflows/build.yml) [![Release](https://img.shields.io/github/v/release/OleksandrS23/ac-pitwall?label=release)](https://github.com/OleksandrS23/ac-pitwall/releases/latest) [![Licence: free, not for sale](https://img.shields.io/badge/licence-free%2C%20not%20for%20sale-blue)](LICENSE)

Run your private Assetto Corsa server from a phone or a computer, with no more editing files by hand. It is two pages: **Admin Pitwall**, to run the server, and **Public Pitwall**, for everyone who races there, to watch the race, vote on the next one, collect points and see where they lose time.

It was first made for AssettoServer-AI-Race, and now works with all three servers of Assetto Corsa, in Docker on Linux:

| Server | What you get |
|---|---|
| **[AssettoServer-AI-Race](https://github.com/ProfessorTee/AssettoServer-AI-Race)** | Everything, with racing bots and safety car. |
| **[AssettoServer](docs/assettoserver.md)**, the normal one | Everything but the race bots and what comes with them. *Tested only in simulation.* |
| **[acServer](docs/acserver.md)**, the original one of the game | The same, and time and weather only change at the next start. *Tested only against an imitation.* |

The [installer](#install) finds the one you have. No server yet? It sets up a new one, with bots.

![Six pictures, one after the other. Admin Pitwall: the live map and the settings. Public Pitwall: the vote, the dashboard of a driver, two laps compared and a past race](docs/pitwall.gif)

*All pictures are of the demo, with invented tracks, cars and drivers.*

**[Install](#install)** · **[A server from zero](docs/private-server.md)** · **[Public Pitwall](docs/friends.md)** · **Em português: [servidor de raiz](docs/servidor-privado.md), [Pitwall pública](docs/pagina-dos-amigos.md)**

## Admin Pitwall

Only for you, behind a password.

![The live page: track map with every car, times and quick controls](docs/live.png)

### Put a race together

Pick a track and a class, and change the cars, the slots and the rules right there: tyre wear, fuel, damage, driving aids, sessions, weather and grip. **Change without saving** keeps it to that race. Or save it in the class, or in a new one.

![The Race page, with the cars and the rules of a class](docs/race.png)

### And the rest of the server

| | |
|---|---|
| **Live** | The track with every car at up to 60 fps, times, session, weather and chat. With AssettoServer-AI-Race, also the safety car and the level of each bot. |
| **Settings** | Up to 85, in categories, with the basics first. Set them for everything, for one track or for one class. The page says which value really applies, and why. |
| **Bots** | Only with AssettoServer-AI-Race. How many, how fast, how aggressive, mistakes, pit stops, personalities. With the server that Pitwall installs, their cars also have suspension, weight and tyres, and they respect you in the pits. *The bots were only tested in simulated races.* Much of it changes without a restart. |
| **Classes** | Groups of cars with rules of their own, general rules for all the others, and the livery of each slot picked from its picture. |
| **Saved races** | Track and class, ready to start, sorted into F1, GT3, drift, karts, rally and so on. |
| **Past races** | How each race ended, lap by lap, with a replay on the map, and its Practice and Qualifying. Kept for as long as you choose, in as much space as you give it. A restart in the middle loses only the lap under way. |
| **Mods** | Drop the zip, rar or 7z of a car or a track on the page, from a phone too. Pitwall looks inside, counts the pit boxes, checks the line for the map and the bots and says what is missing. A car whose data comes in an open folder is packed for you. It installs only when you say so, and the last 5 can be undone. |
| **Blocked players** | Block somebody for good, from the map or from the list of who drove here, and undo it just as easily. |
| **Undo** | Every change of the settings keeps a copy of the files from before. |

![Settings in categories](docs/settings.png)

| Admin Pitwall on a phone | Public Pitwall on a phone |
|:---:|:---:|
| <img src="docs/phone.png" alt="The live page on a phone" width="320"> | <img src="docs/phone-vote.png" alt="The vote on a phone" width="320"> |

## Public Pitwall

An optional page for the drivers, which opens in any browser. It cannot change your settings, and every part of it is off until you turn it on. [How to set it up](docs/friends.md).

### Vote on the next race

Suggestions with a picture of each track, or any track from the whole list. Or stay on the same one. The server only changes when the race is over.

![The vote, with a picture of each track](docs/vote.png)

### Everything about a driver

A dashboard that fills a second monitor: gaps, lap by lap, sectors with AssettoServer-AI-Race, and optionally tyres, brakes, fuel and damage, sent by the driver's own game.

![The dashboard of a driver](docs/friends.png)

### A page for each driver

Races, recent form and best laps of everybody who ever raced on the server, with the race still running at the side. Compare two drivers, or send a link to one.

![The page of a driver, with the race at the side](docs/driver.png)

### Where the time goes

Your best lap against the one of another driver, on the map and corner by corner: where the time is lost, and whether it is the braking, the speed in the middle or the way out. While somebody drives, the map on their dashboard shows it live, lap after lap.

Every lap by people in Practice, Qualifying and Race is kept, and marked as clean, cut, through the pits or unconfirmed. **Compare** any of them with the fastest of the session, your own best or the record of the track. [How it works](docs/friends.md#where-the-time-goes).

![Two laps of the same track, with the places where time is lost](docs/laps.png)

### See who is getting better

Any page with numbers can show only today, the last 7 or 30 days, 6 months or a year, next to the same time before. [How it works](docs/friends.md#getting-better-or-worse).

### Points by month and by year

A table for each kind of race, with your own list of points, and the record of each track.

![The leaderboard](docs/leaderboard.png)

### Watch a race again

The result, the places lap by lap, and every car on the map again, at up to 16 times the speed. Practice and Qualifying are next to it. [How it works](docs/friends.md#past-races).

![A race that is over, with the replay on the map](docs/replay.png)

They can also **join with one button**, **start the server** with the password of the game, and **download the mods** they are missing. When nobody is left, the server can stop by itself.

**In English and Portuguese**, both pages.

## What you need

- One of the three servers, running in Docker: [AssettoServer-AI-Race](https://github.com/ProfessorTee/AssettoServer-AI-Race), the [normal AssettoServer](docs/assettoserver.md) ([em português](docs/assettoserver-pt.md)) or the [original server of the game](docs/acserver.md) ([em português](docs/acserver-pt.md)). No server yet? [Start from zero](docs/private-server.md).
- Docker, ZimaOS or CasaOS on the same machine.
- A private network such as [Tailscale](https://tailscale.com).

> **The normal AssettoServer was only tested in simulation:** real servers, versions 0.0.54 and 0.0.55-pre50, but pretend drivers instead of the game. **The original server was only tested against an imitation of it**, never the real one. If you find a bug, [open an issue](https://github.com/OleksandrS23/ac-pitwall/issues) or send a pull request with the fix.

## Install

On the machine of the server, with Linux and Docker:

```
bash -c "$(curl -fsSL https://raw.githubusercontent.com/OleksandrS23/ac-pitwall/main/install.sh)"
```

It asks a few questions, in English or Portuguese, and suggests the answers. It finds the server you have, whichever of the three it is, and sets up Pitwall next to it. Or it sets up **a new server with bots and Pitwall together**. Nothing changes before you say yes. For a new server, [this guide](docs/private-server.md) has the rest: the cars and tracks of your game ([em português](docs/servidor-privado.md)).

<details>
<summary><b>By hand, with AssettoServer-AI-Race already running in Docker</b></summary>

1. In the server's files, set `DashboardRemoteAccess: true` in `cfg/plugin_web_portal_cfg.yml` and an `ADMIN_PASSWORD` in `cfg/server_cfg.ini`. Restart the server.
2. Create the folder `/DATA/AppData/pitwall/state`, owned by the user that owns the server's files:
   ```
   sudo mkdir -p /DATA/AppData/pitwall/state
   sudo chown 999:1000 /DATA/AppData/pitwall/state
   ```
   `ls -ln` in the server's `cfg` folder shows the two numbers of that user. Put the same ones here and in the next step.
3. Copy [`docker-compose.yml`](docker-compose.yml) and change the lines marked with `<--`. `/DATA/AppData` is where ZimaOS and CasaOS keep their apps: on any other Linux, use the folders you have.
4. Start it.
   - **ZimaOS or CasaOS:** **+ → Install a customized app**, and paste it as YAML / Docker Compose.
   - **Anywhere else:** `docker compose up -d`
5. Open `http://<Tailscale address>:8095` within the first hour and create the password.

</details>

By hand with the other two: the [normal AssettoServer](docs/assettoserver.md#by-hand) and the [original server of the game](docs/acserver.md#by-hand).

**Update:** update the app in ZimaOS or CasaOS, or `docker compose up -d`. If the app shows no update, open its settings and save them again: that gets the newest image. The installed version is under the name, at the top of the page.

**Forgot the password?** Delete `auth.json` in the state folder and restart the app.

## Where things are kept

| What | Where |
|---|---|
| Races, wins, laps and best laps of each driver | `stats/players.json`, in the data folder of the server. Pitwall writes it, or AssettoServer-AI-Race does when it is the server |
| The races that count for the leaderboard | `results.json`, in the state folder of Pitwall |
| The past races, with their replays | the folder you give as `/archive`, or `races` in the state folder. How long they stay is in `archive.json` |
| The settings and the downloads of Public Pitwall | `friends.json`, in the state folder |
| What each driver did on each day | the folder `diary`, in the one you give as `/archive` or else in the state folder, and `diary.json` in the state folder for the day that goes on |
| The best and the last lap of each driver, point by point | the folder `laps`, in the one you give as `/archive` or else in the state folder, and `laps.json` in the state folder for those of today |
| Every lap by people, session by session | the folder `sessions`, in the one you give as `/archive` or else in the state folder |
| The laps of the bots, only for tuning them, 200 MB at most | the folder `bot-laps`, next to the past races |
| The laps of the session that goes on, until it is over | `session.jsonl.gz`, in the state folder |
| Your password | `auth.json`, in the state folder |

**To start the statistics or the leaderboard again:** rename `players.json` or `results.json`. For the numbers by day, stop Pitwall and rename `diary.json` and the folder `diary`. With AssettoServer-AI-Race, stop the server before and start it after, since it writes its statistics once more when it stops. To take out a single race, use **Public Pitwall → Last races**.

## Safety

- It is meant for a private network. **Do not publish its port on the internet.** Only [Public Pitwall](docs/friends.md) is made for that: it runs in a container of its own that knows no password and cannot change your settings.
- The page has **no access to Docker**. A second container (`pitwall-guard`) does, without any port, and it only knows how to look at, start, stop and restart one container.
- Only configuration files can be opened, never anything outside the server's data folder.
- From a mod, only the data files the server needs are copied. Programs that come with it are never copied nor run.
- One password (scrypt), limited tries, strict cookies, and no foreign host names.

## Develop

Python's standard library and plain JavaScript, nothing to install or build.

```
python3 tests/demo.py                    # both pages with a pretend server
python3 -m unittest discover -s tests    # the tests
```

**Languages:** the texts in the code are English. `web/pt.js` and `web/friends-pt.js` have the Portuguese ones, with the English text as key. For another language, copy those files, import them in `web/app.js` and `web/friends.js` and add it to `LANGS`. A test checks that no text is missing.

**The game server, releases and what goes where:** [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence and credits

Pitwall is free to use, and not for sale. The [licence](LICENSE) is its own, and in short it says:

- **Use it freely** for yourself, your friends or your club, and change it as you like.
- **Never sell it**, with or without changes. That includes charging for access to it, and putting it in a paid product or in paid server hosting.
- **Changes stay public.** If you change it, the source of your version has to be in a public repository, under the same licence, even if only you use it. Using it unchanged obliges you to nothing. Settings, passwords and data never have to be published.

The text of the licence is what counts, not this summary. Versions up to 1.23.0 were published under the MIT License and stay under it.

These parts have their own licences: the Barlow typeface in `web/fonts` (`OFL.txt`), and the files that make the server's image in [`server`](server) (MIT). The server inside that image is under the AGPL.

Pitwall is an independent project. It is not part of [AssettoServer](https://github.com/compujuckel/AssettoServer), AssettoServer-AI-Race or Kunos Simulazioni, and brings no cars, tracks, `acServer` or other game files.
