# A page for your friends

[Português](pagina-dos-amigos.md)

A separate page where your friends watch the race live, on the map and in the times, and download the mods they are missing. They open it in any browser, without Tailscale. Nothing on it can change the server.

It is optional, and off until you turn it on.

![The page for the friends, with the card of a driver open](friends.png)

*Picture of the demo, with invented tracks, cars and drivers.*

## What they can and cannot do

| | |
|---|---|
| See the map, positions, laps, times and weather | Yes, everybody with the address. You can ask for a code here too |
| See everything about a driver | The same |
| Download mods | Only with your code |
| Change anything, or see your settings, the chat or the passwords | No |

It runs in a container of its own (`pitwall-friends`). That container has no password of the game, none of its files and no way to give orders. It only gets, from Pitwall, what the page shows. **Pitwall itself stays private: never put port 8095 on the internet.**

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

  # The page for your friends. It has no password and no file of the game: only the downloads, read only.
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

In Pitwall, open **Friends**:

- **Turned on**, the name of the page and a message, for example when you race.
- **Downloads**, and the code to give to your friends. Leave it empty and Pitwall makes one up.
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

## Everything about a driver

Press a name in the list or a car on the map. The card shows:

- **Right now:** speed, gear, revs, throttle, brake, and how the lap compares with the driver's own best one, at that point of the track.
- **Against the others:** who is ahead and behind, by how many seconds and metres, and who had the better last lap. Press one to go to their card.
- **Lap by lap:** every lap since the session began, with sectors, position and top speed.
- **On this server so far:** races, wins, podiums, distance, safety rating and best lap on each track.

With **This is me**, the card opens by itself whenever you are on track. It is kept in that browser only, and it is no account: it only remembers the name.

Below the race is a list of everybody who raced on the server, which also works while it is off. You can turn those statistics off under **Friends**. Steam accounts are never shown.

*Good to know:* the lap times come from the game and are exact. Sectors and gaps are worked out from the position of the cars, five times a second, so they can be a few hundredths off. The tyre wear of players is not known to the server, only that of the bots. The live data needs `LiveView: true` in `cfg/plugin_web_portal_cfg.yml`, which is the default.

## How the downloads work

- When you install a mod on the **Mods** page, you choose what your friends get: **the file**, **only a link** to the site of the author, or **nothing**. With the file, it shows up on their page by itself.
- They are on a tab of their own, **Mods to download**, with the number of the ones still missing.
- Each mod is a download of its own, so nobody has to get everything again because of a new one. The page marks what each friend has. That is kept in their browser: another browser starts from zero.
- Files you put in the folder yourself (zip, rar, 7z, txt, pdf) appear under **Friends**, hidden, until you show them. That is good for packs you already had.
- Undo a mod that was new, and its download is hidden.
- Downloads can be paused and resumed.

**Respect the authors.** Many do not allow their files to be shared again: use the link for those. Never share cars or tracks from the game or its paid packs.

## Options

| In docker-compose.yml | What it does |
|---|---|
| `FEED_PORT` (pitwall) | Turns on the feed for the friends' page. Without it, the page does not exist |
| `PITWALL_SHARE` (both) | The folder with the downloads inside the container. `/share` by default |
| `FEED_URL` (pitwall-friends) | Where Pitwall hands out the data |
| `MAX_DOWNLOADS` (pitwall-friends) | Downloads at the same time. 6 by default |
| `PORT` (pitwall-friends) | Port of the page inside the container. 8097 by default |

## When something fails

| What you see | What to do |
|---|---|
| **Friends** says it has to be added first | `FEED_PORT` is missing in the `pitwall` service. |
| The page says it cannot reach the server | `pitwall` and `pitwall-friends` need the same network (`friends`), and `FEED_URL` the same port as `FEED_PORT`. |
| A driver's card stays empty | `LiveView` is off in `cfg/plugin_web_portal_cfg.yml`. Turn it on and restart the server. |
| Pitwall cannot write in the folder | Its owner is another one. Run the `chown` of step 1 again. |
| "Too many wrong codes" | After 8 wrong codes, that address waits 15 minutes. |
| The proxy says 502 | The address or the port of step 2 is not the one in the proxy. |

**Limits:** 8 wrong codes for each address and 200 in all, then a wait of 15 minutes. A new code locks out everybody who only has the old one. The page asks search engines not to list it.
