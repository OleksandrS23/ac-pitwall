# Pitwall

Run your private Assetto Corsa server from a phone or a computer: live track map, race, settings, bots, car classes and tracks. No more editing files by hand.

![The live page: track map with every car, times and quick controls](docs/live.png)

| Settings, with the basics first | On the phone |
|---|---|
| ![Settings in categories](docs/settings.png) | <img src="docs/phone.png" alt="The live page on a phone" width="260"> |

*Pictures of the demo, with invented tracks, cars and drivers.*

## What you need

- **[AssettoServer-AI-Race](https://github.com/ProfessorTee/AssettoServer-AI-Race)**, the AssettoServer version with racing bots, running in Docker. Pitwall uses its `BotDriverPlugin`, `WebPortalPlugin` and `ServerToolsPlugin`, and its `cfg/`, `presets/tracks/` and `presets/classes/` folders.
- Docker, ZimaOS or CasaOS on the same machine.
- A private network such as [Tailscale](https://tailscale.com).

The [normal AssettoServer](https://github.com/compujuckel/AssettoServer) and the original server of the game do not work yet. The normal AssettoServer is next.

## What it does

- **Live:** the track with every car at up to 60 fps, times, session, weather, chat, safety car, and each bot's level.
- **Race:** pick a track and a class and change now, or keep the pair for later. The cars of the class are right there, to take some out, add others or change the slots for people and bots. So are the rules: tyre wear, fuel, damage, aids, sessions, weather and grip, with switches. Change without saving to have them for that race only (until the next change of race, or until the server stops), save them in the class, or make a new class out of them. Saved races are sorted into groups (F1, GT3, Drift, Karts, Rally and so on) by the name of the class, and you can choose another group for a class.
- **Settings:** about 85, in categories, with the basics first and the rest under *Advanced*. Set them for everything, for one track or for one class. The page says which value really applies and why.
- **Bots:** how many, how fast, how aggressive, mistakes, pit stops, personalities. Much of it changes without a restart.
- **Liveries:** pick the livery of each slot from its picture. The pictures come from the game; the page says how to copy them to the server.
- **Classes and tracks:** build groups of cars with rules of their own, set the general rules for all the others, and add the tracks it finds in the server's folder.
- **Mods:** drop the zip, rar or 7z of a car or a track on the page, from a phone too. Pitwall looks inside, counts the pit boxes, checks the line the bots follow and says what is missing. It installs only when you say so, asks in which classes a new car should race, and the last 5 can be undone.
- **Friends' page (optional):** a separate page, for any browser, where your friends watch the race, see everything about each driver on a full screen dashboard (gaps, sectors, lap by lap, and optionally tyres, brakes, fuel and damage), join with one button, start the server, vote on the next race and collect points by month and year and download the mods they are missing. They cannot change your settings. [How to set it up](docs/friends.md) ([em português](docs/pagina-dos-amigos.md)).
- **Undo:** every change keeps a copy of the files from before.
- **English and Portuguese.**

## Install

**No server yet?** [A private server from zero](docs/private-server.md) sets up the game server with bots and Pitwall together ([em português](docs/servidor-privado.md)).

With AssettoServer-AI-Race already running in Docker:

1. In the server's files, set `DashboardRemoteAccess: true` in `cfg/plugin_web_portal_cfg.yml` and an `ADMIN_PASSWORD` in `cfg/server_cfg.ini`. Restart the server.
2. Create the folder `/DATA/AppData/pitwall/state`, owned by the user that owns the server's files:
   ```
   sudo mkdir -p /DATA/AppData/pitwall/state
   sudo chown 999:1000 /DATA/AppData/pitwall/state
   ```
3. Copy [`docker-compose.yml`](docker-compose.yml) and change the lines marked with `<--`.
4. Start it.
   - **ZimaOS or CasaOS:** **+ → Install a customized app**, and paste it as YAML / Docker Compose.
   - **Anywhere else:** `docker compose up -d`
5. Open `http://<Tailscale address>:8095` within the first hour and create the password.

**Update:** update the app in ZimaOS or CasaOS, or `docker compose up -d`. If the app shows no update, open its settings and save them again: that gets the newest image. The installed version is under the name, at the top of the page.

**Forgot the password?** Delete `auth.json` in the state folder and restart the app.

## Safety

- It is meant for a private network. **Do not publish its port on the internet.** Only the [friends' page](docs/friends.md) is made for that: it runs in a container of its own that knows no password and cannot change your settings.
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

## Licence and credits

MIT. The Barlow typeface in `web/fonts` has its own licence (`OFL.txt`).

Pitwall is an independent project. It is not part of [AssettoServer](https://github.com/compujuckel/AssettoServer), AssettoServer-AI-Race or Kunos Simulazioni, and brings no cars, tracks or other game files.
