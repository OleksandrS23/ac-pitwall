# A private server from zero

[Português](servidor-privado.md)

At the end you have a private Assetto Corsa server with racing bots, and Pitwall to run it, on a small computer at home. No programming needed. Count on about an hour, most of it copying files.

Already have [AssettoServer-AI-Race](https://github.com/ProfessorTee/AssettoServer-AI-Race) running in Docker? Then follow [Install](../README.md#install) instead.

## You need

- A computer that stays on, with [ZimaOS](https://www.zimaspace.com/zimaos), [CasaOS](https://casaos.io) or any Linux with Docker. 4 cores, 8 GB of memory and 20 GB of free disk are plenty.
- A PC with Assetto Corsa installed. The server needs some files of the cars and tracks, and those come from your own game.
- [Tailscale](https://tailscale.com) on the server and on your phone or PC. Pitwall opens only there.

The commands of steps 1 and 2 run on the server: over SSH, or in its terminal. `/DATA/AppData` is where ZimaOS and CasaOS keep their apps. On any other Linux it works as it is, or use a folder of yours: then change it everywhere, in the commands and in the file of step 4.

## 1. Create the folders

```
sudo mkdir -p /DATA/AppData/assetto-corsa/server /DATA/AppData/assetto-corsa/data/content /DATA/AppData/assetto-corsa/data/system/data /DATA/AppData/pitwall/state
sudo curl -fsSL https://raw.githubusercontent.com/OleksandrS23/ac-pitwall/main/examples/private-server/start.sh -o /DATA/AppData/assetto-corsa/server/start.sh
sudo chown -R $(id -u):$(id -g) /DATA/AppData/assetto-corsa /DATA/AppData/pitwall
```

[`start.sh`](../examples/private-server/start.sh) gets the source of the server, builds it, and writes the first configuration.

## 2. Write down two things

```
id -u && id -g     # the numbers of your user, for example 1000 and 1000
tailscale ip -4    # the Tailscale address of the server, 100.x.y.z
```

No `tailscale` command, because it runs as an app? The address is also in the Tailscale app and at login.tailscale.com.

## 3. Copy the cars and tracks

On the PC with the game, open the Command Prompt and run this. If the game is in another folder, change the first line.

```
set AC=C:\Program Files (x86)\Steam\steamapps\common\assettocorsa
set OUT=%USERPROFILE%\Desktop\ac-data
robocopy "%AC%\content\cars" "%OUT%\content\cars" data.acd collider.kn5 ui_car.json ui_skin.json preview.jpg /S
robocopy "%AC%\content\tracks" "%OUT%\content\tracks" *.kn5 *.ini *.ai *.json map.png preview.png /S
robocopy "%AC%\system\data" "%OUT%\system\data" surfaces.ini
```

That leaves an `ac-data` folder on the desktop, without the textures and sounds, which the server does not use. The tracks are the big part: delete the ones you do not want.

Copy the **content** and **system** folders in it to `/DATA/AppData/assetto-corsa/data` on the server. In ZimaOS and CasaOS that is the Files app. The server starts on the Nordschleife with GT3 cars, so leave `ks_nordschleife` and the GT3 cars in.

## 4. Start it

Take [`docker-compose.yml`](../examples/private-server/docker-compose.yml) and change the lines marked with `<--`: the user, in two places, the time zone, and the Tailscale address, in two places.

- **ZimaOS or CasaOS:** **+ → Install a customized app**, and paste it as YAML / Docker Compose.
- **Anywhere else:** `docker compose up -d` in the folder where the file is.

The first start builds the server and takes a few minutes. The log of the `assetto-corsa` container says what is going on.

## 5. Open Pitwall

Open `http://<Tailscale address>:8095` within the first hour and create the password of the page. The server should say Nordschleife · GT3. If it is off, press **Start**.

`start.sh` made up two passwords:

- The one your friends need to join. See or change it in **Settings**.
- The admin one, long on purpose. Leave it, or use another long one: it also opens the server's own admin page.

New tracks show up under **Tracks**, to add with one button. Build your groups of cars under **Classes**.

## 6. Let your friends in

Everybody needs [Content Manager](https://assettocorsa.club/content-manager.html), [Custom Shaders Patch](https://acstuff.club/patch/) and the same cars and tracks. There are two ways to reach the server:

- **Tailscale (safer):** share the server with each friend from the Tailscale site. Nothing opens to the internet.
- **Over the internet:** forward these ports on the router to the server: **9600 TCP and UDP**, and **8081 TCP**. Never forward 8095 (Pitwall). Port 8081 also has the server's own admin page, so keep the admin password long.

In Content Manager: **Drive → Online**, add `<address>:8081`, and join with the password.

## When something fails

| What you see | What to do |
|---|---|
| "The cars and tracks are missing" in the log | The folders are not where they should be. There must be a `data/content/cars`, a `data/content/tracks` and a `data/system/data/surfaces.ini`. |
| "Permission denied" in the log | The numbers after `user:` are not the owner of the folders. Check with `ls -ln /DATA/AppData/assetto-corsa` and run the `chown` of step 1 again. |
| Pitwall does not open | Tailscale must be on in the device you are using, and the address in the file must be the server's. |
| A class says cars are missing | Copy those cars from the game, as in step 3. |
| The bots do not move on a track | It has no AI line, or an old one. The **Tracks** page says which. |
| A race by time goes on for minutes after the winner finished, and the winner is not first in the result | A mistake of the game server, corrected by the newest `start.sh`. Get it again with the `curl` line of step 1 and restart the server: it builds itself once more. |
| A friend is thrown out on joining | Their car or track is another version. Everybody needs the same files. |

**Mods:** drop the file of the car or track, as it came from the site, on the **Mods** page. Everybody who plays also installs it in their own game. Many authors ask you not to upload their files again: send your friends the link of the mod.

**A page for your friends**, to watch the race and download the mods from any browser: [how to set it up](friends.md).

**Update:** Pitwall gets the newest image every time the app is updated or saved again. The game server stays on the version Pitwall was tested with.
