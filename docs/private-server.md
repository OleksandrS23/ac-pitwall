# A private server from zero

[Português](servidor-privado.md)

At the end you have a private Assetto Corsa server with racing bots, and Pitwall to run it, on a small computer at home. No programming needed. Count on about an hour, most of it copying files.

Already have [AssettoServer-AI-Race](https://github.com/ProfessorTee/AssettoServer-AI-Race), the [normal AssettoServer](assettoserver.md) or the [original server of the game](acserver.md) running in Docker? Then follow [Install](../README.md#install) instead.

## You need

- A computer that stays on, with [ZimaOS](https://www.zimaspace.com/zimaos), [CasaOS](https://casaos.io) or any Linux with Docker. 4 cores, 8 GB of memory and 20 GB of free disk are plenty.
- A PC with Assetto Corsa installed. The server needs some files of the cars and tracks, and those come from your own game.
- [Tailscale](https://tailscale.com) on the server and on your phone or PC. Pitwall opens only there.

## 1. Run the installer

On the server, over SSH or in its terminal:

```
bash -c "$(curl -fsSL https://raw.githubusercontent.com/OleksandrS23/ac-pitwall/main/install.sh)"
```

It asks where to put things, on which address Pitwall opens, whether you want a [Public Pitwall](friends.md) and where their mods go, and the time zone. It finds most answers by itself: press Enter to take them. At the end it shows what it is going to do, and **changes nothing before you say yes**.

- **ZimaOS or CasaOS:** it makes the folders and writes the file. Then press **+ → Install a customized app** and paste it, so that it shows up with your other apps.
- **Any other Linux:** it starts everything.

Want to look first? Add ` _ --dry-run` to the end of the line to only see the file. You can also [read the installer](../install.sh), or [do it by hand](#by-hand).

## 2. Copy the cars and tracks

On the PC with the game, open the Command Prompt and run this. If the game is in another folder, change the first line.

```
set AC=C:\Program Files (x86)\Steam\steamapps\common\assettocorsa
set OUT=%USERPROFILE%\Desktop\ac-data
robocopy "%AC%\content\cars" "%OUT%\content\cars" data.acd collider.kn5 ui_car.json ui_skin.json preview.jpg /S
robocopy "%AC%\content\tracks" "%OUT%\content\tracks" *.kn5 *.ini *.ai *.json map.png preview.png /S
robocopy "%AC%\system\data" "%OUT%\system\data" surfaces.ini
```

That leaves an `ac-data` folder on the desktop, without the textures and sounds, which the server does not use. The tracks are the big part: delete the ones you do not want.

Copy the **content** and **system** folders in it to the `assetto-corsa/data` folder that the installer showed, for example `/DATA/AppData/assetto-corsa/data`. In ZimaOS and CasaOS that is the Files app. The server starts on the Nordschleife with GT3 cars, so leave `ks_nordschleife` and the GT3 cars in.

## 3. Open Pitwall

Open `http://<Tailscale address>:8095` within the first hour and create the password of the page. It should say Nordschleife · GT3. Press **Start**.

The server made up two passwords:

- The one your friends need to join. See or change it in **Settings**.
- The admin one, long on purpose. Leave it, or use another long one: it also opens the server's own admin page.

New tracks show up under **Tracks**, to add with one button. Build your groups of cars under **Classes**.

## 4. Let your friends in

Everybody needs [Content Manager](https://assettocorsa.club/content-manager.html), [Custom Shaders Patch](https://acstuff.club/patch/) and the same cars and tracks. There are two ways to reach the server:

- **Tailscale (safer):** share the server with each friend from the Tailscale site. Nothing opens to the internet.
- **Over the internet:** forward these ports on the router to the server: **9600 TCP and UDP**, and **8081 TCP**. Never forward 8095 (Pitwall). Port 8081 also has the server's own admin page, so keep the admin password long.

In Content Manager: **Drive → Online**, add `<address>:8081`, and join with the password.

## When something fails

| What you see | What to do |
|---|---|
| "The cars and tracks are missing" in the log | The folders are not where they should be. There must be a `data/content/cars`, a `data/content/tracks` and a `data/system/data/surfaces.ini`. |
| "Permission denied" in the log | The numbers after `user:` are not the owner of the folders. Check with `ls -ln` in the `assetto-corsa` folder, and give it to them with `sudo chown -R <numbers> <folder>`. |
| Pitwall does not open | Tailscale must be on in the device you are using, and the address in the file must be the server's. |
| A class says cars are missing | Copy those cars from the game, as in step 2. |
| The bots do not move on a track | It has no AI line, or an old one. The **Tracks** page says which. |
| A friend is thrown out on joining | Their car or track is another version. Everybody needs the same files. |

**Mods:** drop the file of the car or track, as it came from the site, on the **Mods** page. Everybody who plays also installs it in their own game. Many authors ask you not to upload their files again: send your friends the link of the mod.

**A Public Pitwall**, a page to watch the race and download the mods from any browser: [how to set it up](friends.md).

**Update:** Pitwall and the game server get the newest image every time the app is updated or saved again, or with `docker compose up -d` in the folder with the file.

## By hand

Without the installer, on ZimaOS, CasaOS or any Linux:

1. Create the folders. `/DATA/AppData` is where ZimaOS and CasaOS keep their apps: with another folder, change it here and in the file.
   ```
   sudo mkdir -p /DATA/AppData/assetto-corsa/data/content /DATA/AppData/assetto-corsa/data/system/data /DATA/AppData/pitwall/state
   sudo chown -R $(id -u):$(id -g) /DATA/AppData/assetto-corsa /DATA/AppData/pitwall
   ```
2. Take [`docker-compose.yml`](../examples/private-server/docker-compose.yml) and change the lines marked with `<--`: the user, in two places (`id -u && id -g` shows the numbers), the time zone, and the Tailscale address, in two places (`tailscale ip -4`, or in the Tailscale app).
3. Start it: **+ → Install a customized app** in ZimaOS and CasaOS, `docker compose up -d` anywhere else. Go on with step 2 above.

**What is in the server's image:** [AssettoServer-AI-Race](https://github.com/ProfessorTee/AssettoServer-AI-Race), under the AGPL, with some changes. Two corrections were also sent to its author: the end of the races by time, and a crash on very narrow roads. Since 1.23.0 the bots also run into each other less, and the server tells Pitwall who touched whom. Since 1.24.0 their cars also lean on the springs, and their weight and tyres decide when they slide. Since 1.24.1 they also respect players in the pits and at the pit exit, in practice and qualifying, and a bot that runs wide goes on over the grass instead of stopping as if there were a wall. Since 1.25.0 a lap past the pit exit no longer counts as a lap through the pits. Since 1.26.1 a bot beside a player looks ahead for both of them: it leaves the room he will need, falls back in time where two don't fit, and brakes for somebody coming back onto the road. The source is [here](https://github.com/OleksandrS23/AssettoServer-AI-Race/tree/pitwall), and [this](../server) is how the image is made. **Did you install before 1.17.0?** Your server still builds itself with `start.sh` and works as before. To change to the image, do step 2 of this list with the same folders: your settings, cars and tracks stay.
