#!/bin/bash
# Builds AssettoServer-AI-Race from its source the first time, writes a first configuration, and starts the server.
# Runs inside the .NET SDK container of docker-compose.yml: /server holds the program, /data the configuration and the content.
set -eo pipefail
COMMIT="${AC_COMMIT:-92e4b90e6103f8d801a3f515d0791b37ab38f6b5}"  # the version Pitwall was tested with
SRC="/server/src-$COMMIT"
case "$(uname -m)" in aarch64|arm64) RID=linux-arm64 ;; *) RID=linux-x64 ;; esac
OUT="$SRC/out-$RID"

if [ ! -f "$OUT/.ok-2" ]; then  # the number goes up when the build changes, so that it is made again
  echo "Building the server. This happens once and takes a few minutes..."
  rm -rf "$SRC"; mkdir -p "$SRC"
  curl -fsSL "https://github.com/ProfessorTee/AssettoServer-AI-Race/archive/$COMMIT.tar.gz" -o /tmp/src.tar.gz
  tar -xzf /tmp/src.tar.gz -C "$SRC" --strip-components=1
  cd "$SRC"
  # Races by time: once the winner has finished, everybody else finishes with the lap they are on. Without this
  # they drive one more lap and pass the winner in the result.
  F=AssettoServer/Server/SessionManager.cs
  if grep -q '^            if (CurrentSession\.SessionOverFlag)$' "$F"; then
    sed -i '/^            if (CurrentSession\.SessionOverFlag)$/i\
            if (CurrentSession is { Configuration: { Type: SessionType.Race, IsTimedRace: true }, LeaderHasCompletedLastLap: true })\
            {\
                entryCarResult.HasCompletedLastLap = true;\
            }' "$F"
    echo "Races by time corrected."
  else
    echo "This version of the server is another one: the correction of the races by time was left out."
  fi
  for p in AssettoServer BotDriverPlugin WebPortalPlugin ServerToolsPlugin; do
    dotnet publish "$p/$p.csproj" -c Release -r "$RID" --no-self-contained -nologo -v q -p:MinVerVersionOverride=0.0.55-bots
  done
  touch "$OUT/.ok-2"
  echo "Built."
fi

password() { local s; s="$(head -c 64 /dev/urandom | base64 | tr -dc 'a-zA-Z0-9')"; echo "${s:0:$1}"; }
if [ ! -f /data/cfg/server_cfg.ini ]; then
  echo "Writing the first configuration..."
  mkdir -p /data/cfg /data/content/cars /data/content/tracks /data/system/data /data/presets/tracks/{nordschleife,monza}
  cp "$SRC"/examples/nordschleife-gt3/cfg/{entry_list.ini,extra_cfg.yml,plugin_bot_driver_cfg.yml,ks_nordschleife-nordschleife-grid.json} /data/cfg/
  cp -r "$SRC/ServerToolsPlugin/presets/classes" /data/presets/
  sed -e 's/^NAME=Nordschleife.*/NAME=Private | {track} | {class}/' -e "s/^PASSWORD=.*/PASSWORD=$(password 8)/" -e "s/^ADMIN_PASSWORD=.*/ADMIN_PASSWORD=$(password 24)/" \
    -e 's/^MAX_CLIENTS=.*/MAX_CLIENTS=24/' "$SRC/examples/nordschleife-gt3/cfg/server_cfg.ini" > /data/cfg/server_cfg.ini
  sed -i -e '/DriverRecorderPlugin/d' -e '/records players who agree/d' -e 's/^ServerDescription:.*/ServerDescription: "Private server"/' /data/cfg/extra_cfg.yml
  printf 'Welcome!\n' > /data/cfg/welcome.txt
  printf 'ChatLanguage: en\nPublicAddress: ""\n' > /data/cfg/plugin_server_tools_cfg.yml
  # Pitwall talks to the server from its own container. The password of the admin page is the ADMIN_PASSWORD made above.
  printf 'DashboardRemoteAccess: true\n' > /data/cfg/plugin_web_portal_cfg.yml
  printf '[SERVER]\nTRACK=ks_nordschleife\nCONFIG_TRACK=nordschleife\n\n[PRESET]\nTRACK_TITLE=Nordschleife\n' > /data/presets/tracks/nordschleife/server_cfg.ini
  printf '[SERVER]\nTRACK=monza\nCONFIG_TRACK=\n\n[PRESET]\nTRACK_TITLE=Monza\n' > /data/presets/tracks/monza/server_cfg.ini
  # the server only follows this list, and only remembers the last track, with two or more tracks in it
  printf 'Enabled: true\nTracks:\n  - nordschleife\n  - monza\nClass: gt3\nRacesPerTrack: 0\nMinutesPerTrack: 0\nChangeWhenEmpty: false\n' > /data/rotation.yml
  printf 'nordschleife+gt3' > /data/current-preset
fi

if [ ! -f /data/system/data/surfaces.ini ] || [ -z "$(ls -A /data/content/cars)" ] || [ -z "$(ls -A /data/content/tracks)" ]; then
  echo "The cars and tracks are missing. Copy the content and system folders of the game to the data folder (step 3) and start the server again."
  exit 1
fi
cd /data
exec "$OUT/AssettoServer"
