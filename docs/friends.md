# The Public Pitwall

[Português](pagina-dos-amigos.md)

The page of your server for everybody else. The one where you change things is the Admin Pitwall, and it stays yours. On the public one people watch the race live, on the map and in the times, and download the mods they are missing. They open it in any browser, without Tailscale. If you allow it, they can also start the server, vote on the next race and collect points. They cannot change your settings.

It is optional, and off until you turn it on.

![The Public Pitwall, with the dashboard of a driver open](friends.png)

*Picture of the demo, with invented tracks, cars and drivers.*

## What they can and cannot do

| | |
|---|---|
| See the map, positions, laps, times and weather | Yes, everybody with the address. You can ask for a code here too |
| See everything about a driver | The same |
| Download mods | Only with your code |
| Start the server | Only if you turn it on, and with the password of the game |
| Vote on the next race | Only if you turn it on, with your code |
| See past races | Only if you turn it on |
| Change your settings, or see them, the chat or the passwords | No |

It runs in a container of its own (`pitwall-friends`). That container has no password of the game, and none of its files. From Pitwall it gets what the page shows. It can pass on two things, a vote and a wish to start the server, and Pitwall decides. **The Admin Pitwall stays private: never put port 8095 on the internet.**

## 1. The folder for the downloads

Pick any disk with space. The owner has to be the `user:` in your `docker-compose.yml`.

```
sudo mkdir -p /DATA/mods-for-friends
sudo chown 999:1000 /DATA/mods-for-friends
```

No downloads, or only links? Skip this step, and leave out the two lines with `/share` in the next one.

## 2. Add it to docker-compose.yml

Add these lines to the file you already have, next to what is there. Change the lines marked with `<--`.

```yaml
services:
  pitwall:
    environment:
      FEED_PORT: "8098"                  # Pitwall hands out the live data here, only to the container below
    volumes:
      - /DATA/mods-for-friends:/share    # new mods are kept here
    networks: [web, guard, friends]      # friends is new

  # The Public Pitwall. It has no password and no file of the game: only the downloads, read only.
  pitwall-friends:
    image: ghcr.io/oleksandrs23/ac-pitwall:latest
    pull_policy: always
    container_name: pitwall-friends
    command: ["python", "-m", "pitwall.friends"]
    user: "999:1000"  # <-- the same user as pitwall
    restart: unless-stopped
    init: true
    environment:
      TZ: Europe/Lisbon
      FEED_URL: http://pitwall:8098
      MAX_DOWNLOADS: "6"  # how many files can go out at the same time
    ports:
      - "192.168.1.10:8097:8097"  # <-- the address of this machine on your home network
    volumes:
      - /DATA/mods-for-friends:/share:ro
    networks: [friends]
    depends_on: [pitwall]
    read_only: true
    tmpfs: [/tmp]
    cap_drop: [ALL]
    security_opt: ["no-new-privileges:true"]
    mem_limit: 128m

networks:
  friends: {}
```

Save the app again (ZimaOS, CasaOS), or run `docker compose up -d`.

## 3. Turn it on

In Pitwall, open **Public Pitwall**:

- **Turned on**, the name of the page and a message, for example when you race. It opens in a corner. Whoever presses **Do not show again** only sees it again when you change the text, or with the **i** at the top.
- **Downloads**, and the code to give to whoever may download. Leave it empty and Pitwall makes one up.
- **Ask for the code to see the race too**, if not everybody with the address should see it.

Try it at home first: `http://<address of the machine>:8097`.

## 4. Give it an address

You need a name that points to your home, for example a free one from [DuckDNS](https://www.duckdns.org), and a reverse proxy that adds HTTPS. In [Nginx Proxy Manager](https://nginxproxymanager.com): **Hosts → Proxy Hosts → Add Proxy Host**.

| Field | Value |
|---|---|
| Domain Names | `races.your-name.duckdns.org` |
| Scheme | `http` |
| Forward Hostname / IP | the address of the machine on your home network |
| Forward Port | `8097` |
| Block Common Exploits | on |
| SSL | Request a new certificate, Force SSL |

The proxy uses the ports 80 and 443. If it already works for other sites, there is nothing to open on the router. **Do not forward 8097**: without the proxy there is no HTTPS.

## What is on the page

The first page only has the race. The rest is on tabs, and a tab only shows up when there is something for it:

| Tab | What it has |
|---|---|
| **Live** | The map and the times. Below the map, one quiet line with the next tracks and the race that is winning the vote |
| **Drivers** | Everybody who ever raced here, each with a [page of their own](#the-page-of-a-driver) |
| **Leaderboard** | The [points](#leaderboard), with the first three on a podium, and the record of each track |
| **Past races** | [Every race](#past-races), with its replay |
| **Vote** | [The next race](#vote-for-the-next-race) |
| **Mods to download** | [The downloads](#how-the-downloads-work) |

While a race is on, the map stays at the side of the drivers and keeps moving.

- **This is me**, on the page of a driver, gives that person a tab, and a colour of their own on the map, in the times, the tables and the results. It is kept in that browser only, and it is no account: it only remembers the name.
- **Colour:** next to the language there are seven to choose from. On this page each browser keeps its own. In Pitwall it is kept on the server, the same on every device.
- **The next tracks** only show up with AssettoServer-AI-Race, and only when it changes the track by itself (`RacesPerTrack` or `MinutesPerTrack` in `rotation.yml`). With a random order the page says so instead.

## A button to join the race

Under **Public Pitwall → Address of the game**, write the name that points to your home, for example `your-name.duckdns.org`. While the server is on, the page shows **Join the race**. It opens Content Manager on your server, and asks for the password there. Pitwall does not give the password to anybody.

The game does not go through the reverse proxy. On your router, forward these ports to the machine with the server:

| Port | For |
|---|---|
| 9600 TCP and UDP | The game itself |
| The `HTTP_PORT` of your server, for example 8081 TCP | Content Manager asks here for the cars, the track and the port of the game |

The second one also leads to the admin page of the server, so keep the admin password long. If the port has another number on your router, or your server takes both on one port, write it too: `your-name.duckdns.org:9600`. If people come in through Tailscale, write the Tailscale address instead and forward nothing.

## Start and stop the server

Both are off until you turn them on under **Public Pitwall**, and each works without the other.

- **Visitors can start the server:** while it is off, there is a button at the top of the page. It asks for the password of the server and starts it. It is the same password they need to join, so there is no second one to share. Pitwall checks it; the public page never knows it. It starts with the track and class shown at the top.
- **Stop the server when it is empty:** after 5, 10, 15, 30 or 60 minutes with only bots, or nobody. Whoever is still loading the track counts as being there. It also applies when you started the server yourself. In the last minutes both pages show how long is left. When somebody joins, the time starts again.

The server needs a password for this. Without one, anybody could start it.

## Vote for the next race

Turn it on under **Public Pitwall → Vote for the next race**. The page gets a tab, **Vote**, which is open whenever the server is on.

![The vote, with a picture of each track](vote.png)

1. The page suggests races, with a picture of each track: up to six for each **kind of race** (F1, GT3, karts and so on), picked at random among the ones that fit. The last ones raced stay out while there are others.
2. **Choose from every track** shows them all, with a search. After the track comes the class.
3. **The server changes when the race is over, never before.** Practice, qualifying and the race are driven to the end first. The kind with the most votes wins, and then the track with the most votes in it. Everybody has to join again, as with any change of track.

- **How often:** how many races are driven on a track before the votes count: 1, 2, 3, 5 or 10.
- **Stay on this one** is a choice like any other. When it wins, the same track and class go on and a new vote starts.
- **If nobody votes, everything stays as it is.** **Surprise me** and a draw are left to chance.
- **A vote can be changed** until the race is over. The chat of the game reminds everybody during the last race.
- **You go first.** When you change the track or the class in Pitwall, a new vote starts. You can also clear the votes, at the top of Pitwall.
- **Kinds of race** and **Tracks:** take the tick off what should never come up. Kart classes only go to tracks with *kart* or *gpk* in their name. Classes with bots only go to tracks with an AI line. When a class has two or more saved races, only their tracks are suggested. In the list with every track all of them can be picked.
- **Pictures:** the photo that came with the track, when it is on the server (`content/tracks/<track>/ui/preview.png`, or in the folder of its layout). The shape is drawn from the AI line, so every track with bots has one.
- **One vote for each internet address.** Another browser does not give another vote. Two people in the same house share one, and somebody with mobile data can vote once more. The code keeps strangers out. Pitwall keeps no addresses.

## Leaderboard

Turn it on under **Public Pitwall → Leaderboard**. The page gets a tab with the points of the last days, of every **month**, of every **year** and of **all time**, and the first three on a podium. An arrow says how many places somebody won or lost since [the period before](#getting-better-or-worse). When visitors cannot see the past races, the last ones are below.

![The leaderboard](leaderboard.png)

**Every kind of race has a table of its own:** F1, GT3, karts and so on, with the groups of your classes. Points of one never count in another. If you prefer a table for every single class, change it at **One table for each**.

- **When points are given:** at the end of every race with people in it, by the final classification of the server. Races count from when you turn this on.
- **Points:** a list with the winner first. It starts with 25, 18, 15, 12, 10, 8, 6, 4, 2, 1. Make it longer and more places score.
- **Places count against:** everybody, with the bots, or only people. With only people, a race needs at least two of them to give points.
- **One more point for the fastest lap**, if you like.
- Whoever did less than half the laps of the winner gets nothing.
- **You can change your mind.** Pitwall keeps how every race ended and works out the points when somebody looks, so another list of points also counts for the races so far.
- **Take a race out** under **Last races** in Pitwall, for example a test.

**Track records:** the fastest lap on each track, with who did it, the car and the day, and by how much. One from the last 7 days is marked as new. They come from the statistics of the drivers, so those have to be on too.

The results are in `results.json`, in the state folder of Pitwall. The page only shows names, never accounts. [How to start again](../README.md#where-things-are-kept).

## Past races

Pitwall writes down every race with people in it. You see them under **Past races**. Turn on **Show them on the Public Pitwall** there, and it gets the same tab.

![A race that is over, with the replay on the map](replay.png)

- **The replay:** where every car was, twice a second, on the same map as the live page. It is not the replay of the game: that one is recorded on the PC of each player, and the server never has it. Races longer than 4 hours keep all the laps, but the replay ends there.
- **The rest:** the final result, best lap, usual pace (the middle one of the laps, without the first), places won, and the places and times lap by lap. Press a name to follow that driver. Practice and qualifying sessions before the race appear as tabs with every lap of the people who drove them, marked as clean, cut, pits or unconfirmed.
- **Touches:** who touched whom and when, with a button to watch the moment. With AssettoServer-AI-Race you need the server from Pitwall's image, version 1.23.0 or newer: the one of its author does not tell Pitwall when they happen.
- **How long:** 7 days to a year, or for ever. 30 days unless you change it. All of them together (with their sessions) take at most 10 GB unless you change it (1 GB to 50 GB, or no limit), and then the oldest go first. Half an hour with 24 cars is about 0.25 MB for the replay, and about 7 KB per traced lap.
- **What is missing:** a race that was stopped before the end, one with only bots, and one that was going on while Pitwall was started again. A track without a map has no replay.
- Every race has a link of its own that you can send to anybody. Names are shown, never accounts.

### On another disk

The races go to the state folder of Pitwall, unless you give it a folder on another disk. The disk may sleep: it only wakes up when a race ends, when somebody opens one, and once when Pitwall starts.

1. Make the folder, with the `user:` of your `docker-compose.yml` as its owner:
   ```
   sudo mkdir -p /media/your-disk/pitwall-races
   sudo chown 999:1000 /media/your-disk/pitwall-races
   ```
2. Add it to the `pitwall` service, under `volumes`, and save the app again:
   ```yaml
      - /media/your-disk/pitwall-races:/archive
   ```

The races you already had move there by themselves.

## The page of a driver

![The page of a driver, with the race at the side](driver.png)

Press a name under **Drivers**, on the leaderboard or in a past race.

- **Totals, recent form, best lap on each track,** every race, and practice or qualifying sessions that did not end in a race (shown only to drivers who completed at least one lap in them, never under **Past races**). Press a race to see all of it.
- **The period:** today, 7 days, 30 days, 6 months, a year, or all time. See below.
- **Compare with:** type a name, or pick one. It puts two drivers next to each other: totals, best laps, and who finished ahead in the races they did together.
- **Share** copies a link. Drivers, comparisons and races all have one.

The races come from the leaderboard and from the past races, when those are on. The statistics themselves can be turned off under **Public Pitwall**, and then there are no driver pages. Steam accounts are never shown.

### Where the time goes

Two laps of the same track next to each other: yours and the one of somebody else, or your last lap and your best one. Open it with the **Compare** button in a past race (on any lap of a person), on the page of a driver, in a comparison, or in the best laps next to the map. When comparing a lap from a session, you can jump straight to the fastest lap of that session, your own best or the track record.

![Two laps of the same track, with the places where time is lost](laps.png)

- **On the map:** red and thick is where this lap loses time, green and thin is where it wins.
- **Corner by corner:** how much, and why: braking earlier or later, slower in the middle, later on the throttle. Press a corner to see both lines from close by.
- **Along the lap:** the gap, the speed and the pedals. Move over the lines, and the map shows the place.
- **Live too:** on the dashboard of a driver, the lap under way is painted on the map while they drive, against their own best lap or the fastest one of the others. The rest of the track keeps the colours of the lap before, darker. After each lap one line says how it went and where most was lost. Choose **nothing** to have the plain map.
- **Which laps:** for each driver and car, the best one and the last one without cuts, plus every lap by a person in Practice, Qualifying and Race sessions (marked clean, cut, pits or unconfirmed). The laps of bots are not shown. They are kept from the first start of this version on, while the Public Pitwall and the statistics are on. With AssettoServer-AI-Race, laps with cuts in Practice and Qualifying are not sent by the server; in Race, when clean and cut laps are mixed together, the mark stays unconfirmed. Laps from before cannot be shown like this: only their times were kept.
- **What the server tells:** AssettoServer-AI-Race tells how far the throttle is pressed, and only whether the brake is. The normal AssettoServer and the original server tell no pedals, so braking is worked out from the speed. Nobody installs anything.
- **How exact:** the lap time is the one of the game. In between, positions come a few times a second, so a few metres or hundredths can be off.
- **Where it is:** best and last laps go to the folder `laps` of [the other disk](#on-another-disk) (or the state folder), written once a day from `laps.json`. Session laps go to the folder `sessions` (one small file per session, written when the session ends or the server stops), and share the retention limit of the past races. While a session goes on, each lap is written to `session.jsonl.gz` in the state folder as soon as it is done, so restarting or updating Pitwall in the middle loses only the lap under way and what is driven while it is off.
- **Bots, for tuning them:** while there are people on the track, the laps of the bots are written down too, in the folder `bot-laps` beside the past races, at most 200 MB. They are there to see where bots drive in a way no person does, and nobody sees them on the Public Pitwall. People have no names in those files. They stop when the past races are turned off.

### Getting better or worse

Pick a period on the pages of the drivers, when you compare two of them, on the leaderboard or in the track records. Everything on the page is then only from those days, and the browser remembers your choice. Old results no longer hide what somebody has learned.

- **Compared with the period before:** 7 days with the 7 days before them, 30 with 30, and so on. Both always have the same number of days, so a week that has just begun is not at a disadvantage.
- **On the page of a driver:** pace, laps without cuts, hits per 100 km, safety and the usual place, each one better or worse than before. The pace only compares best laps on the same track with the same car.
- **Best laps here:** while a track is on, its fastest laps are next to the map, with a period of their own.
- **From when on:** laps and distance are counted by day from the first start of this version. Of the time before, Pitwall takes along the best laps that have a date and the races of the leaderboard. AssettoServer-AI-Race has the best lap of each of the last 8 weeks. Until two whole periods are there, the page says so and leaves the totals before out.
- **Where it is:** one small file for each month, in the folder `diary` of [the other disk](#on-another-disk), or else in the state folder. It is kept for good. That disk is only written to once a day; the day that goes on is in `diary.json`, in the state folder.

## Everything about a car on track

Press a name in the times or a car on the map. A dashboard opens and fills the window. On a computer everything fits without scrolling, so it can stay open on a second monitor: press **Full screen**. The screen stays awake. **Esc** closes it.

- **Right now:** speed, gear, revs, pedals, and how the lap compares with the driver's own best one, at that point of the track.
- **The car:** tyres, brakes, fuel, engine, gearbox, damage and forces. See below.
- **Against the others:** who is ahead and behind, by how many seconds and metres, and who had the better last lap. Press any name to go to that driver.
- **Lap by lap:** the laps since the session began, with sectors, position and top speed.
- **On this server so far:** races, wins, podiums, distance, safety rating and best lap on each track.

With **This is me**, the dashboard opens by itself whenever you are on track.

### Tyres, brakes, fuel and damage

The server does not know these. Only the game of each driver does, so each game has to send them. To turn it on, open **Public Pitwall** in Pitwall:

1. **Address of the page:** the one people open, for example `https://races.your-name.duckdns.org`.
2. **Data of the cars:** on. Save, and start the server again.

The drivers install nothing. When they join, [Custom Shaders Patch](https://acstuff.club/patch/) gets a small script from your page and runs it while they are on the server. Whoever plays without the patch has no such data on the dashboard. Everything else works.

- **What is sent:** the state of the own car, four times a second. No account, no file, nothing about the computer. You can read [the whole script](../web/telemetry.lua).
- **Who sees it:** the same people who see the race. It is not stored: it is gone a few seconds after the car leaves.
- **Say so to the drivers.** A short message shows up in the game when they join.
- **Colours:** blue is cold, green is right, orange and red are too hot, always next to the number. Each tyre has three strips: outside, middle and inside.
- **A dash at the brakes** means that this car has no temperature for them in the game.
- **Bots** only have the tyre wear.

Pitwall keeps this as `[SCRIPT_90-PITWALL]` in `cfg/csp_extra_options.ini`, and leaves the rest of that file alone. Turning it off takes it out.

*Good to know:* the lap times come from the game and are exact. Sectors and gaps are worked out from the position of the cars, five times a second, so they can be a few hundredths off. With AssettoServer-AI-Race, the live data needs `LiveView: true` in `cfg/plugin_web_portal_cfg.yml`, which is the default.

## How the downloads work

- When you install a mod on the **Mods** page, you choose what people get: **the file**, **only a link** to the site of the author, or **nothing**. With the file, it shows up on the page by itself.
- Some cars come with their data in an open folder, and the game server refuses those. Pitwall packs it (`data.acd`) and leaves a new zip here, with `(Pitwall)` in the name. **Everybody has to use that one, you too:** with the file of the author nobody can join with that car.
- They are on a tab of their own, **Mods to download**, with the number of the ones still missing.
- Each mod is a download of its own, so nobody has to get everything again because of a new one. The page marks what each person has. That is kept in their browser: another browser starts from zero.
- Files you put in the folder yourself (zip, rar, 7z, txt, pdf) appear under **Public Pitwall**, hidden, until you show them. That is good for packs you already had.
- Undo a mod that was new, and its download is hidden.
- Downloads can be paused and resumed.

**Respect the authors.** Many do not allow their files to be shared again: use the link for those. Never share cars or tracks from the game or its paid packs.

## Options

| In docker-compose.yml | What it does |
|---|---|
| `FEED_PORT` (pitwall) | Turns on the feed for the Public Pitwall. Without it, the page does not exist |
| `PITWALL_SHARE` (both) | The folder with the downloads inside the container. `/share` by default |
| `FEED_URL` (pitwall-friends) | Where Pitwall hands out the data |
| `MAX_DOWNLOADS` (pitwall-friends) | Downloads at the same time. 6 by default |
| `PORT` (pitwall-friends) | Port of the page inside the container. 8097 by default |

## When something fails

| What you see | What to do |
|---|---|
| **Public Pitwall** says it has to be added first | `FEED_PORT` is missing in the `pitwall` service. |
| The page says it cannot reach the server | `pitwall` and `pitwall-friends` need the same network (`friends`), and `FEED_URL` the same port as `FEED_PORT`. |
| **Join the race** opens Content Manager, but it finds no server | The ports of the game are not forwarded to the server, or the address needs another port. Try from outside your home: some routers do not let you use your own address from inside. |
| The dashboard waits for the data of the car | The server was not started again since you turned it on, the driver has no Custom Shaders Patch, or the address of the page is wrong. |
| A driver's dashboard stays empty | With AssettoServer-AI-Race: `LiveView` is off in `cfg/plugin_web_portal_cfg.yml`. Turn it on and restart the server. |
| Pitwall cannot write in the folder | Its owner is another one. Run the `chown` of step 1 again. |
| "Too many wrong codes" | After 8 wrong codes, that address waits 15 minutes. |
| The proxy says 502 | The address or the port of step 2 is not the one in the proxy. |

**Limits:** 8 wrong codes for each address and 200 in all, then a wait of 15 minutes. A new code locks out everybody who only has the old one. The page asks search engines not to list it.
