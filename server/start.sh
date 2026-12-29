#!/bin/bash
# Writes a first configuration when there is none, and starts the server. /app holds the program, /data the configuration and the content.
set -eo pipefail
FIRST=/app/first

password() { local s; s="$(head -c 64 /dev/urandom | base64 | tr -dc 'a-zA-Z0-9')"; echo "${s:0:$1}"; }
if [ ! -w /data ]; then
  echo "Permission denied: the user of this container ($(id -u):$(id -g)) has to be the owner of the data folder."
  exit 1
fi
if [ ! -f /data/cfg/server_cfg.ini ]; then
  echo "Writing the first configuration..."
  mkdir -p /data/cfg /data/content/cars /data/content/tracks /data/system/data /data/presets/tracks/{nordschleife,monza}
  cp "$FIRST"/cfg/{entry_list.ini,extra_cfg.yml,plugin_bot_driver_cfg.yml,ks_nordschleife-nordschleife-grid.json} /data/cfg/
  cp -r "$FIRST/classes" /data/presets/
  sed -i -e '/DriverRecorderPlugin/d' -e '/records players who agree/d' -e 's/^ServerDescription:.*/ServerDescription: "Private server"/' /data/cfg/extra_cfg.yml
  printf 'Welcome!\n' > /data/cfg/welcome.txt
  printf 'ChatLanguage: en\nPublicAddress: ""\n' > /data/cfg/plugin_server_tools_cfg.yml
  # Pitwall talks to the server from its own container. The password of the admin page is the ADMIN_PASSWORD made below.
  printf 'DashboardRemoteAccess: true\n' > /data/cfg/plugin_web_portal_cfg.yml
  printf '[SERVER]\nTRACK=ks_nordschleife\nCONFIG_TRACK=nordschleife\n\n[PRESET]\nTRACK_TITLE=Nordschleife\n' > /data/presets/tracks/nordschleife/server_cfg.ini
  printf '[SERVER]\nTRACK=monza\nCONFIG_TRACK=\n\n[PRESET]\nTRACK_TITLE=Monza\n' > /data/presets/tracks/monza/server_cfg.ini
  # the server only follows this list, and only remembers the last track, with two or more tracks in it
  printf 'Enabled: true\nTracks:\n  - nordschleife\n  - monza\nClass: gt3\nRacesPerTrack: 0\nMinutesPerTrack: 0\nChangeWhenEmpty: false\n' > /data/rotation.yml
  printf 'nordschleife+gt3' > /data/current-preset
  # last, so that a start that was cut short begins again
  sed -e 's/^NAME=Nordschleife.*/NAME=Private | {track} | {class}/' -e "s/^PASSWORD=.*/PASSWORD=$(password 8)/" -e "s/^ADMIN_PASSWORD=.*/ADMIN_PASSWORD=$(password 24)/" \
    -e 's/^MAX_CLIENTS=.*/MAX_CLIENTS=24/' "$FIRST/cfg/server_cfg.ini" > /data/cfg/server_cfg.new
  mv /data/cfg/server_cfg.new /data/cfg/server_cfg.ini
fi

if [ ! -f /data/system/data/surfaces.ini ] || [ -z "$(ls -A /data/content/cars)" ] || [ -z "$(ls -A /data/content/tracks)" ]; then
  echo "The cars and tracks are missing. Copy the content and system folders of the game to the data folder and press Start in Pitwall."
  exit 1
fi
cd /data
exec /app/AssettoServer
