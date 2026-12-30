#!/bin/bash
# Sets up Pitwall, with a new game server or next to the one you have. It asks a few questions, shows what it is going to do,
# and changes nothing before you say yes.
#
#   bash -c "$(curl -fsSL https://raw.githubusercontent.com/OleksandrS23/ac-pitwall/main/install.sh)"
#
# Options: --dry-run shows the file and changes nothing, --yes takes every suggested answer.
# Any answer can also be given before, for example: PITWALL_ADDRESS=100.64.0.1 bash install.sh --yes
set -u -o pipefail

IMAGE="${PITWALL_IMAGE:-ghcr.io/oleksandrs23/ac-pitwall:latest}"
SERVER_IMAGE="${PITWALL_SERVER_IMAGE:-ghcr.io/oleksandrs23/ac-pitwall-server:latest}"
PULL="${PITWALL_PULL:-always}"  # the tests use images of their own
YES="" DRY="" DOCKER="docker" SUDO="" PT=""

t() { if [ -n "$PT" ]; then printf '%s' "$2"; else printf '%s' "$1"; fi; }
say() { printf '%s\n' "$(t "$1" "$2")"; }
head_() { printf '\n\033[1m%s\033[0m\n' "$(t "$1" "$2")"; }
warn() { printf '\033[33m! %s\033[0m\n' "$(t "$1" "$2")"; }
die() { printf '\n\033[31m%s\033[0m\n' "$(t "$1" "$2")" >&2; exit 1; }

# ask NAME "question" "pergunta" "suggestion" check: the answer goes to the variable with that name
ask() {
  local name="$1" given="PITWALL_$1" answer="" check="$5"
  while :; do
    if [ -n "${!given:-}" ]; then
      answer="${!given}"
    elif [ -n "$YES" ]; then
      answer="$4"
    else
      printf '%s%s: ' "$(t "$2" "$3")" "${4:+ [$4]}" >&3
      IFS= read -r answer <&3 || die "No answer." "Sem resposta."
      answer="${answer:-$4}"
    fi
    answer="${answer%/}"
    if "$check" "$answer"; then printf -v "$name" '%s' "$answer"; return; fi
    if [ -n "$YES" ] || [ -n "${!given:-}" ]; then die "This answer does not work: $1=$answer" "Esta resposta não serve: $1=$answer"; fi
  done
}
yes_no() {  # yes_no NAME "question" "pergunta" y|n
  local suggestion; suggestion="$(if [ "$4" = y ]; then t y s; else echo n; fi)"
  ask "$1" "$2 ($(t y/n s/n))" "$3 (s/n)" "$suggestion" is_yes_no
  case "${!1}" in [yYsS]*) printf -v "$1" y ;; *) printf -v "$1" '' ;; esac
}

is_yes_no() { case "$1" in [yYsSnN]|yes|Yes|no|No|sim|Sim|nao|não|Não) ;; *) warn "Answer y or n." "Responde s ou n."; return 1 ;; esac; }
is_path() {
  # these go into a YAML file as they are
  if [[ "$1" =~ ^/[A-Za-z0-9/_.-]+$ ]] && [[ "$1" != *..* ]]; then return; fi
  warn "Write the whole path, beginning with /, without spaces or accents." "Escreve o caminho completo, a começar por /, sem espaços nem acentos."; return 1
}
is_name() { [[ "$1" =~ ^[A-Za-z0-9][A-Za-z0-9_.-]*$ ]] || { warn "That is not the name of a container." "Isso não é o nome de um contentor."; return 1; }; }
is_zone() { [[ "$1" =~ ^[A-Za-z0-9/_+-]+$ ]] || { warn "For example Europe/Lisbon." "Por exemplo Europe/Lisbon."; return 1; }; }
is_url() { [[ "$1" =~ ^https?://[A-Za-z0-9.-]+(:[0-9]+)?$ ]] || { warn "For example http://192.168.1.10:8081." "Por exemplo http://192.168.1.10:8081."; return 1; }; }
is_here() {
  if [ "$1" = 0.0.0.0 ] || ! [[ "$1" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; then warn "Write one address of this machine, like 100.64.0.1." "Escreve um endereço desta máquina, como 100.64.0.1."; return 1; fi
  if [ -n "$ADDRESSES" ] && ! grep -qxF "$1" <<< "$ADDRESSES"; then warn "This machine does not have the address $1. It has: $(echo $ADDRESSES)" "Esta máquina não tem o endereço $1. Tem: $(echo $ADDRESSES)"; return 1; fi
}
is_server_folder() {
  is_path "$1" || return 1
  if $SUDO test -f "$1/cfg/server_cfg.ini"; then return; fi
  warn "There is no cfg/server_cfg.ini in that folder." "Não há nenhum cfg/server_cfg.ini nessa pasta."; return 1
}
is_container() { is_name "$1" || return 1; $DOCKER container inspect "$1" >/dev/null 2>&1 || { warn "Docker knows no container with that name." "O Docker não conhece nenhum contentor com esse nome."; return 1; }; }

busy() { grep -qE "(^|[:.])$1\$" <<< "$(ss -Hltnu 2>/dev/null | awk '{print $5}')"; }
free_port() { local p="$1"; while busy "$p"; do p=$((p + 1)); done; echo "$p"; }

make_folder() {  # a folder that is there already keeps its owner
  if $SUDO test -d "$1"; then
    [ "$($SUDO stat -c %u:%g "$1")" = "$OWNER" ] || warn "$1 belongs to another user. If Pitwall cannot write there: sudo chown $OWNER $1" "$1 é de outro utilizador. Se a Pitwall não conseguir escrever lá: sudo chown $OWNER $1"
    return
  fi
  $SUDO mkdir -p "$1" && $SUDO chown "$OWNER" "$1" || die "Could not make the folder $1" "Não consegui criar a pasta $1"
}

# kind_of container folder: race (AssettoServer-AI-Race), plain (the normal AssettoServer), original (acServer, of the game) or nothing.
# Like is_plain in plain_files.py and is_original in original.py, and what the container runs counts too.
kind_of() {
  local f
  case "$($DOCKER container inspect -f '{{.Config.Image}}' "$1" 2>/dev/null)" in *compujuckel/assettoserver*) echo plain; return ;; esac
  case "$($DOCKER container inspect -f '{{.Path}} {{join .Args " "}}' "$1" 2>/dev/null)" in *acServer*) echo original; return ;; esac
  if ! $SUDO test -f "$2/cfg/extra_cfg.yml"; then  # AssettoServer makes this file, the original server of the game does not
    for f in acServer acServer.exe; do if $SUDO test -f "$2/$f"; then echo original; return; fi; done
  fi
  if $SUDO test -f "$2/cfg/pitwall_base.ini"; then echo plain; return; fi
  for f in rotation.yml presets/tracks presets/classes cfg/plugin_bot_driver_cfg.yml cfg/plugin_server_tools_cfg.yml cfg/plugin_web_portal_cfg.yml; do
    if $SUDO test -e "$2/$f"; then echo race; return; fi
  done
  if $SUDO test -f "$2/cfg/extra_cfg.yml"; then echo plain; fi
}
name_of() {  # name_of kind
  case "$1" in race) echo AssettoServer-AI-Race ;; plain) echo AssettoServer ;; original) t "original server of the game (acServer)" "servidor original do jogo (acServer)" ;; esac
}

find_server() {  # the first container with the files of AssettoServer-AI-Race, or else of one of the others
  local c m kind
  for c in $($DOCKER ps -a --format '{{.Names}}'); do
    case "$c" in pitwall*) continue ;; esac
    for m in $($DOCKER container inspect -f '{{range .Mounts}}{{if eq .Type "bind"}}{{.Source}}{{"\n"}}{{end}}{{end}}' "$c" 2>/dev/null); do
      if [ "${m##*/}" = cfg ] && $SUDO test -d "${m%/cfg}/content"; then m="${m%/cfg}"; fi  # cfg and content given one by one
      $SUDO test -f "$m/cfg/server_cfg.ini" || continue
      kind="$(kind_of "$c" "$m")"
      if [ "$kind" = race ]; then FOUND_NAME="$c" FOUND_DATA="$m" FOUND_KIND=race; return; fi
      if [ -n "$kind" ] && [ -z "$FOUND_NAME" ]; then FOUND_NAME="$c" FOUND_DATA="$m" FOUND_KIND="$kind"; fi
    done
  done
}

# The normal AssettoServer and the original server send the positions of the cars straight to the container of Pitwall, so the two need a network in common:
# the one that the server has, or else a new one. JOIN says what is left to do: connect the server, or nothing for a server on the network of the machine.
find_network() {
  local n
  NET=pitwall-game JOIN=connect
  if [ "$($DOCKER container inspect -f '{{.HostConfig.NetworkMode}}' "$CONTAINER")" = host ]; then JOIN=host; return; fi
  while IFS= read -r n; do
    if [ -n "$n" ] && [ "$n" != bridge ] && [ "$($DOCKER network inspect -f '{{.Driver}}' "$n" 2>/dev/null)" = bridge ]; then
      NET="$n"
      [ "$n" = pitwall-game ] || JOIN=""
      return
    fi
  done < <($DOCKER container inspect -f '{{range $k, $v := .NetworkSettings.Networks}}{{$k}}{{"\n"}}{{end}}' "$CONTAINER")
}
make_network() {
  if [ -n "$JOIN" ]; then
    $DOCKER network inspect "$NET" >/dev/null 2>&1 || $DOCKER network create "$NET" >/dev/null || die "Could not make the network $NET" "Não consegui criar a rede $NET"
  fi
  if [ "$JOIN" = host ]; then
    URL="http://$($DOCKER network inspect -f '{{(index .IPAM.Config 0).Gateway}}' "$NET"):$WEB"
  elif [ "$JOIN" = connect ] && ! $DOCKER container inspect -f '{{range $k, $v := .NetworkSettings.Networks}}{{$k}}{{"\n"}}{{end}}' "$CONTAINER" | grep -qxF "$NET"; then
    $DOCKER network connect "$NET" "$CONTAINER" || die "Docker could not put $CONTAINER in the network $NET. By hand: https://github.com/OleksandrS23/ac-pitwall/blob/main/docs/assettoserver.md" "O Docker não conseguiu pôr $CONTAINER na rede $NET. À mão: https://github.com/OleksandrS23/ac-pitwall/blob/main/docs/assettoserver-pt.md"
  fi
}

can_write() {  # can the user in OWNER make files in this folder?
  local u g mode
  read -r u g mode <<< "$($SUDO stat -c '%u %g %a' "$1")"
  mode=$((8#$mode))
  if [ "$u" = "${OWNER%%:*}" ]; then [ $((mode & 0200)) != 0 ]
  elif [ "$g" = "${OWNER##*:}" ]; then [ $((mode & 0020)) != 0 ]
  else [ $((mode & 0002)) != 0 ]; fi
}

compose() {
  echo "# Made by install.sh of Pitwall. To change something, change it here and run: $DOCKER compose up -d"
  if [ -n "$NEW" ]; then echo "name: assetto-corsa"; else echo "name: pitwall"; fi
  echo "services:"
  [ -z "$NEW" ] || cat <<E
  assetto-corsa:
    image: $SERVER_IMAGE
    pull_policy: $PULL
    container_name: assetto-corsa
    user: "$OWNER"
    restart: "no"
    init: true
    environment:
      TZ: $ZONE
    ports:
      - "9600:9600/tcp"
      - "9600:9600/udp"
      - "8081:8081/tcp"
    volumes:
      - $DATA:/data
    networks: [web]
    cap_drop: [ALL]
    security_opt: ["no-new-privileges:true"]
    mem_limit: 4g

E
  cat <<E
  pitwall:
    image: $IMAGE
    pull_policy: $PULL
    container_name: pitwall
    user: "$OWNER"
    restart: unless-stopped
    init: true
    environment:
      TZ: $ZONE
      AC_URL: $URL
      GUARD_URL: http://pitwall-guard:8096
E
  [ -z "$PLAIN" ] || echo "      AC_SERVER: $PLAIN"
  [ -z "$FRIENDS" ] || echo '      FEED_PORT: "8098"'
  cat <<E
    ports:
      - "$ADDRESS:$PORT:8095"
    volumes:
      - $ROOT/pitwall/state:/state
      - $DATA:/data
E
  [ -z "$FRIENDS" ] || echo "      - $MODS:/share"
  cat <<E
    networks: [web, guard${FRIENDS:+, friends}${PLAIN:+, game}]
    depends_on: [pitwall-guard]
    read_only: true
    tmpfs: [/tmp]
    cap_drop: [ALL]
    security_opt: ["no-new-privileges:true"]
    mem_limit: 256m

  # The only container with access to Docker. It has no port and can only start, stop and restart AC_CONTAINER.
  pitwall-guard:
    image: $IMAGE
    pull_policy: $PULL
    container_name: pitwall-guard
    command: ["python", "-m", "pitwall.guard"]
    restart: unless-stopped
    init: true
    environment:
      AC_CONTAINER: $CONTAINER
    volumes:
      - /var/run/docker.sock:/var/run/docker.sock
    networks: [guard]
    read_only: true
    cap_drop: [ALL]
    security_opt: ["no-new-privileges:true"]
    mem_limit: 96m
E
  [ -z "$FRIENDS" ] || cat <<E

  # The Public Pitwall. It has no password and no file of the game: only the downloads, read only.
  pitwall-friends:
    image: $IMAGE
    pull_policy: $PULL
    container_name: pitwall-friends
    command: ["python", "-m", "pitwall.friends"]
    user: "$OWNER"
    restart: unless-stopped
    init: true
    environment:
      TZ: $ZONE
      FEED_URL: http://pitwall:8098
    ports:
      - "$FRIENDS_ADDRESS:$FRIENDS_PORT:8097"
    volumes:
      - $MODS:/share:ro
    networks: [friends]
    depends_on: [pitwall]
    read_only: true
    tmpfs: [/tmp]
    cap_drop: [ALL]
    security_opt: ["no-new-privileges:true"]
    mem_limit: 128m
E
  printf '\nnetworks:\n  web: {}\n  guard:\n    internal: true\n'
  [ -z "$FRIENDS" ] || echo "  friends: {}"
  [ -z "$PLAIN" ] || printf '  game:  # the one of the game server\n    name: %s\n    external: true\n' "$NET"
  [ -z "$CASA" ] || cat <<E

x-casaos:
  architectures: [amd64, arm64]
  main: pitwall
  category: Games
  developer: OleksandrS23
  icon: https://cdn.jsdelivr.net/npm/@mdi/svg@7.4.47/svg/view-dashboard.svg
  title:
    en_us: Pitwall
  tagline:
    en_us: Assetto Corsa server control
  scheme: http
  hostname: $ADDRESS
  port_map: "$PORT"
  index: /
E
}

main() {
  local a busy_ports="" line
  for a in "$@"; do
    case "$a" in
      --yes) YES=1 ;;
      --dry-run) DRY=1 ;;
      *) sed -n '2,9p' "$0" 2>/dev/null; exit 1 ;;
    esac
  done
  if [ -z "$YES" ]; then { exec 3<>/dev/tty; } 2>/dev/null || die "Run this in a terminal, or with --yes." "Corre isto num terminal, ou com --yes."; fi
  case "${LC_ALL:-${LANG:-}}" in pt*) PT=1 ;; esac
  ask LANGUAGE "Language / Idioma (en/pt)" "Language / Idioma (en/pt)" "$(t en pt)" is_language
  case "$LANGUAGE" in pt) PT=1 ;; *) PT="" ;; esac

  # ---- what is needed
  [ "$(uname -s)" = Linux ] || die "This is for the machine with the server, with Linux. Run it there." "Isto é para a máquina do servidor, com Linux. Corre-o lá."
  command -v docker >/dev/null || die "Docker is missing. Install it first: https://docs.docker.com/engine/install/" "Falta o Docker. Instala-o primeiro: https://docs.docker.com/engine/install/"
  if [ "$(id -u)" != 0 ] && command -v sudo >/dev/null; then SUDO="sudo"; fi
  if ! docker info >/dev/null 2>&1; then
    [ -n "$SUDO" ] && say "Docker needs the administrator here. It may ask for your password." "Aqui o Docker precisa do administrador. Pode pedir a tua password."
    DOCKER="$SUDO docker"
    $DOCKER info >/dev/null || die "Docker does not answer. Is it running?" "O Docker não responde. Está ligado?"
  fi
  $DOCKER compose version >/dev/null 2>&1 || die "Docker is too old: it has no 'docker compose'." "O Docker é demasiado antigo: não tem 'docker compose'."

  ADDRESSES="$(ip -4 -o addr show 2>/dev/null | awk '{sub("/.*", "", $4); print $4}')"
  local tail_ip home_ip zone base
  # Tailscale gives addresses from 100.64.0.0/10
  tail_ip="$(printf '%s\n' "$ADDRESSES" | awk -F. '$1 == 100 && $2 >= 64 && $2 < 128 {print; exit}')"
  home_ip="$(ip -4 route get 1.1.1.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p')"
  zone="$(readlink -f /etc/localtime 2>/dev/null | sed -n 's#.*/zoneinfo/##p')"
  if [ -d /etc/casaos ]; then CASA=1; else CASA=""; fi
  if [ -d /DATA/AppData ]; then base=/DATA/AppData; else base=/opt; fi

  # ---- the questions
  say "" ""
  say "Press Enter to take the answer between [ ]. Nothing changes before the end." "Carrega em Enter para aceitar a resposta entre [ ]. Nada muda antes do fim."

  head_ "1. The game server" "1. O servidor do jogo"
  FOUND_NAME="" FOUND_DATA="" FOUND_KIND="" PLAIN="" JOIN=""
  find_server
  if [ -n "$FOUND_NAME" ]; then
    line="$(name_of "$FOUND_KIND")"
    say "Found the $line here: $FOUND_NAME" "Encontrei aqui o $line: $FOUND_NAME"
  fi
  yes_no EXISTING "Do you already have an Assetto Corsa server in Docker on this machine?" "Já tens um servidor de Assetto Corsa em Docker nesta máquina?" "$(if [ -n "$FOUND_NAME" ]; then echo y; else echo n; fi)"
  if [ -n "$EXISTING" ]; then NEW=""; else NEW=1; fi

  if [ -n "$NEW" ]; then
    ask ROOT "Folder for the server and for Pitwall" "Pasta para o servidor e para a Pitwall" "$base" is_path
    DATA="$ROOT/assetto-corsa/data" CONTAINER=assetto-corsa URL=http://assetto-corsa:8081
    OWNER="${SUDO_UID:-$(id -u)}:${SUDO_GID:-$(id -g)}"
    [ "${OWNER%%:*}" != 0 ] || OWNER=1000:1000
    if $SUDO test -f "$DATA/cfg/server_cfg.ini"; then OWNER="$($SUDO stat -c %u:%g "$DATA/cfg/server_cfg.ini")"; fi
  else
    ask CONTAINER "Name of its container" "Nome do contentor dele" "$FOUND_NAME" is_container
    ask DATA "Its data folder, the one with cfg and content" "A pasta de dados dele, a que tem cfg e content" "$FOUND_DATA" is_server_folder
    OWNER="$($SUDO stat -c %u:%g "$DATA/cfg/server_cfg.ini")"
    WEB="$($SUDO sed -n 's/^HTTP_PORT *= *\([0-9]*\).*/\1/p' "$DATA/cfg/server_cfg.ini" | head -1)"; WEB="${WEB:-8081}"
    KIND="$(kind_of "$CONTAINER" "$DATA")"
    if [ -z "$KIND" ]; then
      yes_no ACSERVER "Is it the original server of the game, acServer?" "É o servidor original do jogo, o acServer?" n
      [ -z "$ACSERVER" ] || KIND=original
    fi
    case "$KIND" in
      race)
        ask URL "Address of the server, with its HTTP port" "Endereço do servidor, com a porta HTTP dele" "http://${home_ip:-127.0.0.1}:$WEB" is_url
        if ! curl -fsS -m 5 -o /dev/null "$URL/INFO" 2>/dev/null; then warn "Nothing answers there now. That is fine if the server is off." "Agora ninguém responde aí. Não faz mal se o servidor estiver desligado."; fi ;;
      plain|original)
        if [ "$KIND" = original ]; then PLAIN=acserver; else PLAIN=assettoserver; fi
        OWNER="$($SUDO stat -c %u:%g "$DATA/cfg")"  # it puts new files in the place of the old ones, so the folder is what counts
        find_network
        if [ "$JOIN" = host ]; then URL="http://$(t "address-of-$NET" "endereço-da-$NET"):$WEB"; else URL="http://$CONTAINER:$WEB"; fi ;;
      *) die "This does not look like AssettoServer. If it is new, start it once and try again." "Isto não parece ser o AssettoServer. Se é novo, liga-o uma vez e tenta outra vez." ;;
    esac
    ask ROOT "Folder for what Pitwall keeps (a folder 'pitwall' is made in it)" "Pasta para o que a Pitwall guarda (é criada lá uma pasta 'pitwall')" "$base" is_path
  fi

  head_ "2. Where Pitwall opens" "2. Onde a Pitwall abre"
  if [ -n "$tail_ip" ]; then
    say "This is the Tailscale address of this machine. Only your own devices reach it." "Este é o endereço Tailscale desta máquina. Só os teus aparelhos lá chegam."
  else
    warn "Tailscale was not found. Without it, use the address of your home network (${home_ip:-?}), or 127.0.0.1 for this machine only." "Não encontrei o Tailscale. Sem ele, usa o endereço da rede de casa (${home_ip:-?}), ou 127.0.0.1 só para esta máquina."
  fi
  ask ADDRESS "Address of this machine" "Endereço desta máquina" "${tail_ip:-127.0.0.1}" is_here
  PORT="$(free_port 8095)"

  head_ "3. The Public Pitwall (optional)" "3. A Pitwall pública (opcional)"
  say "A page where people watch the race, vote, and download the mods you let them. It cannot change your settings, and stays off until you turn it on in Pitwall." "Uma página onde se vê a corrida, se vota e se sacam os mods que deixares. Não muda as tuas definições, e fica desligada até a ligares na Pitwall."
  yes_no FRIENDS "Add it?" "Juntar?" n
  if [ -n "$FRIENDS" ]; then
    ask MODS "Folder with the mods they can download (any disk with space)" "Pasta dos mods que eles podem sacar (qualquer disco com espaço)" "$ROOT/mods-for-friends" is_path
    ask FRIENDS_ADDRESS "Address of this machine on your home network" "Endereço desta máquina na rede de casa" "${home_ip:-127.0.0.1}" is_here
    FRIENDS_PORT="$(free_port 8097)"
  fi

  head_ "4. Time zone" "4. Fuso horário"
  ask ZONE "Time zone" "Fuso horário" "${zone:-Etc/UTC}" is_zone

  # ---- what could go wrong
  FILE="$ROOT/pitwall/docker-compose.yml"
  if $SUDO test -f "$FILE"; then
    [ -n "$DRY" ] || die "Pitwall is already set up here: $FILE. To update it, run: cd $ROOT/pitwall && $DOCKER compose up -d" "A Pitwall já está montada aqui: $FILE. Para a atualizar, corre: cd $ROOT/pitwall && $DOCKER compose up -d"
  fi
  for a in pitwall pitwall-guard ${FRIENDS:+pitwall-friends} ${NEW:+assetto-corsa}; do
    if $DOCKER container inspect "$a" >/dev/null 2>&1; then
      [ -n "$DRY" ] || die "There is already a container called $a. Update that one, or remove it first." "Já existe um contentor chamado $a. Atualiza esse, ou apaga-o primeiro."
    fi
  done
  if [ -n "$NEW" ]; then
    for a in 9600 8081; do if busy "$a"; then busy_ports="$busy_ports $a"; fi; done
    [ -z "$busy_ports" ] || [ -n "$DRY" ] || die "Another program is using the port the game needs:$busy_ports" "Outro programa está a usar a porta de que o jogo precisa:$busy_ports"
  fi

  # ---- the summary
  head_ "This is what I am going to do" "É isto que vou fazer"
  if [ -n "$NEW" ]; then line="$(t "new, in" "novo, em") $DATA"; else line="$CONTAINER, $URL, $DATA"; fi
  printf '  %-16s %s\n' "$(t Server Servidor)" "$line" "$(t "Admin Pitwall" "Pitwall admin")" "http://$ADDRESS:$PORT"
  if [ -n "$FRIENDS" ]; then
    printf '  %-16s %s\n' "$(t "Public Pitwall" "Pitwall pública")" "http://$FRIENDS_ADDRESS:$FRIENDS_PORT" Mods "$MODS"
  else
    printf '  %-16s %s\n' "$(t "Public Pitwall" "Pitwall pública")" "$(t "left out" "fica de fora")"
  fi
  if [ -n "$PLAIN" ]; then
    case "$JOIN" in
      connect) line="$(t "$NET. I connect $CONTAINER to it" "$NET. Ligo-lhe o $CONTAINER")" ;;
      host) line="$(t "$NET, a new one between Pitwall and this machine" "$NET, uma nova entre a Pitwall e esta máquina")" ;;
      *) line="$(t "$NET, the one of the server" "$NET, a do servidor")" ;;
    esac
    printf '  %-16s %s\n' "$(t Network Rede)" "$line"
  fi
  printf '  %-16s %s\n' "$(t Files Ficheiros)" "$FILE" "$(t Owner Dono)" "$OWNER" "$(t "Time zone" "Fuso")" "$ZONE"
  if [ -n "$PLAIN" ] && ! can_write "$DATA"; then
    warn "Pitwall runs as $OWNER, the owner of cfg, and that user cannot write in $DATA. Before you go on: sudo chown $OWNER $DATA" "A Pitwall corre como $OWNER, o dono do cfg, e esse utilizador não pode escrever em $DATA. Antes de avançar: sudo chown $OWNER $DATA"
  fi
  if [ -n "$DRY" ]; then printf '\n'; compose; exit 0; fi
  printf '\n'
  yes_no GO "Go ahead?" "Avanço?" y
  [ -n "$GO" ] || die "Nothing was changed." "Não mudei nada."

  # ---- do it
  if [ -n "$PLAIN" ]; then make_network; elif [ -z "$NEW" ]; then existing_settings; fi
  make_folder "$ROOT/pitwall"; make_folder "$ROOT/pitwall/state"
  if [ -n "$NEW" ]; then
    for a in "$ROOT/assetto-corsa" "$DATA" "$DATA/content" "$DATA/content/cars" "$DATA/content/tracks" "$DATA/system" "$DATA/system/data"; do make_folder "$a"; done
  fi
  [ -z "$FRIENDS" ] || make_folder "$MODS"
  compose | $SUDO tee "$FILE" >/dev/null || die "Could not write $FILE" "Não consegui escrever $FILE"
  $SUDO chown "$OWNER" "$FILE"

  if [ -n "$CASA" ]; then
    head_ "The file is ready" "O ficheiro está pronto"
    say "In ZimaOS or CasaOS, press + and Install a customized app, and paste what is in this file. That way it shows up with your other apps:" "No ZimaOS ou no CasaOS, carrega em + e em Install a customized app, e cola o que está neste ficheiro. Assim aparece ao lado das outras apps:"
    printf '\n  %s\n' "$FILE"
  else
    head_ "Starting. The first time it downloads a few hundred MB" "A ligar. Da primeira vez descarrega umas centenas de MB"
    $DOCKER compose -f "$FILE" up -d || die "Docker could not start it. The file is ready: $FILE" "O Docker não conseguiu ligar. O ficheiro está pronto: $FILE"
    for a in $(seq 30); do curl -fsS -m 2 -o /dev/null "http://$ADDRESS:$PORT/" 2>/dev/null && break; sleep 1; done
    curl -fsS -m 2 -o /dev/null "http://$ADDRESS:$PORT/" 2>/dev/null || die "Pitwall did not answer. See why with: $DOCKER logs pitwall" "A Pitwall não respondeu. Vê porquê com: $DOCKER logs pitwall"
    head_ "Pitwall is running" "A Pitwall está ligada"
  fi

  head_ "What is left to do" "O que falta"
  a=1
  if [ -n "$NEW" ]; then
    say "  $a. Copy the cars and tracks of your game to: $DATA" "  $a. Copia os carros e as pistas do teu jogo para: $DATA"
    say "     How: https://github.com/OleksandrS23/ac-pitwall/blob/main/docs/private-server.md#2-copy-the-cars-and-tracks" "     Como: https://github.com/OleksandrS23/ac-pitwall/blob/main/docs/servidor-privado.md#2-copiar-os-carros-e-as-pistas"
    a=$((a + 1))
  fi
  say "  $a. Open http://$ADDRESS:$PORT within the first hour and create the password." "  $a. Abre http://$ADDRESS:$PORT na primeira hora e cria a password."
  a=$((a + 1))
  if [ -n "$NEW" ]; then say "  $a. Press Start there, once the cars and tracks are in place." "  $a. Carrega lá em Ligar, quando os carros e as pistas estiverem no sítio."; a=$((a + 1)); fi
  if [ -n "$PLAIN" ]; then
    if [ "$PLAIN" = acserver ]; then
      if ! $SUDO grep -qE '^ADMIN_PASSWORD *= *[^[:space:]]' "$DATA/cfg/server_cfg.ini"; then
        say "  $a. Set an admin password there, under Settings. Your server has none." "  $a. Cria lá uma password de administrador, em Definições. O teu servidor não tem nenhuma."; a=$((a + 1))
      fi
    elif ! $SUDO grep -qE '^ADMIN_PASSWORD *= *[^[:space:]]{8}' "$DATA/cfg/server_cfg.ini"; then
      say "  $a. Set an admin password there, under Settings, with 8 characters or more. Your server has none that works." "  $a. Cria lá uma password de administrador, em Definições, com 8 caracteres ou mais. O teu servidor não tem nenhuma que sirva."; a=$((a + 1))
    fi
    say "  $a. Press Restart there. Only then Pitwall sees the cars." "  $a. Carrega lá em Reiniciar. Só a partir daí a Pitwall vê os carros."; a=$((a + 1))
    say "     From then on it writes cfg/server_cfg.ini at every start. Your settings are kept in cfg/pitwall_base.ini." "     Daí em diante escreve o cfg/server_cfg.ini a cada arranque. As tuas definições ficam em cfg/pitwall_base.ini."
    if [ "$JOIN" = connect ]; then
      say "  $a. Add the network $NET to the settings of the server's container too. Without that, it is lost when you update the server." "  $a. Junta também a rede $NET às definições do contentor do servidor. Sem isso, perde-se quando atualizares o servidor."
      say "     How: https://github.com/OleksandrS23/ac-pitwall/blob/main/docs/assettoserver.md#keep-the-network" "     Como: https://github.com/OleksandrS23/ac-pitwall/blob/main/docs/assettoserver-pt.md#manter-a-rede"; a=$((a + 1))
    fi
  fi
  if [ -n "$FRIENDS" ]; then say "  $a. Turn it on in Pitwall, under Public Pitwall." "  $a. Liga-a na Pitwall, em Pitwall pública."; fi
}

is_language() { case "$1" in en|pt) ;; *) warn "en or pt" "en ou pt"; return 1 ;; esac; }

existing_settings() {  # Pitwall needs the admin page of the server, open to its container
  local portal="$DATA/cfg/plugin_web_portal_cfg.yml"
  if ! $SUDO grep -qE '^ADMIN_PASSWORD *= *[^ ]' "$DATA/cfg/server_cfg.ini"; then
    warn "Your server has no ADMIN_PASSWORD in cfg/server_cfg.ini. Pitwall needs one: write a long one there and restart the server." "O teu servidor não tem ADMIN_PASSWORD no cfg/server_cfg.ini. A Pitwall precisa: escreve lá uma comprida e reinicia o servidor."
  fi
  if ! $SUDO grep -qiE '^DashboardRemoteAccess: *true' "$portal" 2>/dev/null; then
    say "Pitwall needs 'DashboardRemoteAccess: true' in $portal" "A Pitwall precisa de 'DashboardRemoteAccess: true' em $portal"
    yes_no REMOTE "Write it there? A copy of the file is kept" "Escrevo lá? Fica uma cópia do ficheiro" y
    [ -n "$REMOTE" ] || return 0
    if $SUDO test -f "$portal"; then $SUDO cp -p "$portal" "$portal.before-pitwall"; fi
    { $SUDO cat "$portal" 2>/dev/null | grep -viE '^DashboardRemoteAccess:'; echo "DashboardRemoteAccess: true"; } > /tmp/pitwall-portal.$$
    $SUDO cp /tmp/pitwall-portal.$$ "$portal" && $SUDO chown "$OWNER" "$portal"; rm -f /tmp/pitwall-portal.$$
    say "Done. Restart the server for it to count." "Feito. Reinicia o servidor para contar."
  fi
}

main "$@"
