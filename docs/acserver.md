# With the original server of the game

[Em português](acserver-pt.md)

Pitwall also works with `acServer`, the server that comes with Assetto Corsa, running in Docker on Linux.

> **Only tested in simulation:** against an imitation that speaks the same protocol, never with the real `acServer` nor with the game. If you find a bug, [open an issue](https://github.com/OleksandrS23/ac-pitwall/issues) or send a pull request with the fix.

If you can choose, take the [normal AssettoServer](assettoserver.md): it does more, and it was tested further.

## What is different

| | |
|---|---|
| **Works the same** | Live map, times and laps, sessions, chat, kick and block, tracks, classes, saved races, rules for one race, mods, undo, past races with their replay, and the friends' page with the vote, the leaderboard and the dashboard of a driver. |
| **Kept by Pitwall** | Statistics of the drivers, as with the [normal AssettoServer](assettoserver.md#good-to-know). |
| **Only from the next start** | Time of day, sky and grip. This server cannot change them while it runs. |
| **Not there** | Rain, race bots, safety car, sectors, pit stops, ping, and the settings that only AssettoServer has. |
| **With a restart** | Every change of track or class restarts the server, so everybody has to join again. |

## Set it up

The program belongs to Kunos Simulazioni, so Pitwall cannot bring it. You download it with your own Steam account (app 302550), and it has to run in a Docker container of its own, started from the folder that has `cfg` and `content` in it.

Then run [the installer](../README.md#install) on the machine of the server. It finds the server by its program, `acServer`, puts it and Pitwall in the same Docker network, and says what is left to do. If it cannot tell which server it is, it asks. It changes no file of the server.

Open Pitwall and press **Restart**. From then on it shows the cars.

### By hand

1. Give the server an `ADMIN_PASSWORD` in `cfg/server_cfg.ini`.
2. Follow [the steps by hand](../README.md#install) from step 2 on. The data folder is the one with `cfg` and `content` in it, and it has to belong to the user you put in `user:`.
3. Both containers have to be in **the same Docker network**, because the server sends the positions of the cars straight to Pitwall:
   ```
   docker network create pitwall-game
   docker network connect pitwall-game acserver
   ```
   Then add the network to the `docker-compose.yml` of Pitwall, say which server it is, and use the name of its container as the address:
   ```yaml
   services:
     pitwall:
       environment:
         AC_SERVER: acserver
         AC_URL: http://acserver:8081  # the HTTP_PORT of its server_cfg.ini
       networks: [web, guard, game]
     pitwall-guard:
       environment:
         AC_CONTAINER: acserver

   networks:
     game:
       name: pitwall-game
       external: true
   ```
   And [keep the network](assettoserver.md#keep-the-network).
4. Open Pitwall and press **Restart**. From then on it shows the cars.

## What happens to your files

- The first time, Pitwall copies your `cfg/server_cfg.ini` to `cfg/pitwall_base.ini`. That is now the base of every race. The track in it becomes the first track, and your `cfg/entry_list.ini` the first class, called Main.
- **At every start from Pitwall, `cfg/server_cfg.ini` and `cfg/entry_list.ini` are written again**, from the base, the track and the class. Change things in Pitwall, or in `cfg/pitwall_base.ini`.
- The welcome message is kept in `cfg/welcome.txt`, and the options for Custom Shaders Patch in `cfg/csp_extra_options.ini`. If your message had such options at the end, they are moved there. At every start Pitwall puts both together in `cfg/pitwall_welcome.txt`, which is the one the server reads.
- To go back, stop the server and copy `cfg/pitwall_base.ini` over `cfg/server_cfg.ini`, and `presets/classes/main/entry_list.ini` over `cfg/entry_list.ini`.

## Good to know

- The server only sends its data to one program. Another one that uses `UDP_PLUGIN_ADDRESS`, such as stracker, no longer gets it.
- Do not publish the ports 11000 and 12000. Only the two containers use them.
- Commands in **Advanced** are the server's own, like `ballast 0 30`. It does not answer them, so Pitwall cannot tell whether they worked.
- Until somebody finishes a lap, the grip shown is the one of the start.
- The page for the friends can show the data of a car (tyres, fuel, damage) only for drivers with Custom Shaders Patch.
- The map comes from `ai/fast_lane.ai` in the folder of the track. Without it, there is no map.

## When something fails

- **"The server does not tell Pitwall where the cars are":** the server was started without Pitwall. Restart it from there. If the notice stays, the two are not in the same Docker network, or `AC_URL` does not have the name of the container.
- **Pitwall takes it for AssettoServer:** `AC_SERVER: acserver` is missing.
- **The server does not start:** the reason is in **Advanced → Show Docker log**.
