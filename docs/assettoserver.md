# With the normal AssettoServer

[Em português](assettoserver-pt.md)

Pitwall also works with the [normal AssettoServer](https://github.com/compujuckel/AssettoServer), running in Docker on Linux. Tested only in simulation: the real 0.0.54 and 0.0.55-pre50, with pretend drivers instead of the game. If you find a bug, [open an issue](https://github.com/OleksandrS23/ac-pitwall/issues) or send a pull request with the fix.

## What is different

| | |
|---|---|
| **Works the same** | Live map, times and laps, session, weather and time, chat, kick and block, tracks, classes, settings, saved races, rules for one race, mods, undo, past races with their replay, and the Public Pitwall with the vote, the leaderboard and the dashboard of a driver. |
| **Kept by Pitwall** | Statistics of the drivers: races, wins, podiums, laps, best laps, distance and touches. |
| **Not there** | Race bots, safety car, sectors, pit stops and ping. They come from the plugins of [AssettoServer-AI-Race](https://github.com/ProfessorTee/AssettoServer-AI-Race). |
| **With a restart** | Every change of track or class restarts the server, so everybody has to join again. |

## Set it up

Run [the installer](../README.md#install) on the machine of the server. It finds the server, puts it and Pitwall in the same Docker network, and says what is left to do. It changes no file of the server.

Then open Pitwall and press **Restart**. From then on it shows the cars.

### By hand

1. Give the server an `ADMIN_PASSWORD` in `cfg/server_cfg.ini`, with 8 characters or more and no accents.
2. Follow [the steps by hand](../README.md#install) from step 2 on. The data folder is the one with `cfg` and `content` in it, and it has to belong to the user you put in `user:`.
3. Both containers have to be in **the same Docker network**, because the server sends the positions of the cars straight to Pitwall. For example, make one:
   ```
   docker network create pitwall-game
   docker network connect pitwall-game assetto-corsa
   ```
   and add it to the `docker-compose.yml` of Pitwall, with the name of the server's container as its address:
   ```yaml
   services:
     pitwall:
       environment:
         AC_URL: http://assetto-corsa:8081  # the HTTP_PORT of its server_cfg.ini
       networks: [web, guard, game]

   networks:
     game:
       name: pitwall-game
       external: true
   ```
   And [keep the network](#keep-the-network).
4. Open Pitwall and press **Restart**. From then on it shows the cars.

### Keep the network

A network added with `docker network connect` is lost when the container is made again, for example in an update. So put it in the compose file of the server too:

```yaml
services:
  assetto-corsa:
    networks: [default, game]  # and any other it already has

networks:
  game:
    name: pitwall-game
    external: true
```

## What happens to your files

- The first time, Pitwall copies your `cfg/server_cfg.ini` to `cfg/pitwall_base.ini`. That is now the base of every race. The track in it becomes the first track, and your `cfg/entry_list.ini` the first class, called Main.
- **At every start from Pitwall, `cfg/server_cfg.ini` and `cfg/entry_list.ini` are written again**, from the base, the track and the class. Change things in Pitwall, or in `cfg/pitwall_base.ini`.
- In `cfg/extra_cfg.yml` it turns on `EnableLegacyPluginInterface`, and gives `RconPort` a number (9700) when it has none. It also turns on `MissingTrackParams`, under `IgnoreConfigurationErrors`: without it the server does not start on a track it has no time zone for. With a sky chosen in Pitwall it turns on `EnableWeatherFx`.
- Do not publish the ports 9700 (RCON), 11000 and 12000. Only the two containers use them. A server with `network_mode: host` has them open on the machine, so do not forward them in the router.
- To go back, stop the server and copy `cfg/pitwall_base.ini` over `cfg/server_cfg.ini`, and `presets/classes/main/entry_list.ini` over `cfg/entry_list.ini`.

## Good to know

- The server only sends its data to one program. Another one that uses `UDP_PLUGIN_ADDRESS`, such as stracker, no longer gets it.
- Version 0.0.54 never leaves a race by itself. Pitwall moves on to the next session after the time for the results.
- The map comes from `ai/fast_lane.ai` in the folder of the track. Without it, there is no map.
- The statistics count from the first start with Pitwall, and only while Pitwall runs. They are in `stats/players.json`, in the data folder, and you turn them off under **Public Pitwall**. To start again, rename that file: here the server does not have to stop. A race counts when somebody finished it, for whoever drove at least a lap. With only one driver there is no win.
- Slots with traffic (`AI=auto` or `AI=fixed`) stay as they are, but Pitwall does not show that traffic.

## Options

In the environment of the `pitwall` container. Normally none is needed.

| | |
|---|---|
| `AC_SERVER` | `assettoserver`, `ai-race` or [`acserver`](acserver.md). Without it, Pitwall sees from the files which server it is. Needed when you change from one to the other with the same folder. |
| `PLUGIN_ADDRESS` | Address and port where the server reaches Pitwall, like `172.20.0.5:12000`. It has to be an IP address. |
| `PLUGIN_PORT` | The port where Pitwall listens, 12000. |

## When something fails

- **"The server does not tell Pitwall where the cars are":** the server was started without Pitwall. Restart it from there. If the notice stays, the two are not in the same Docker network, or `AC_URL` has the address of the machine instead of the name of the container.
- **The server does not start:** the reason is in **Advanced → Show Docker log**.
- **"The server refused the admin password":** it was changed in a file. Restart the server from Pitwall.
