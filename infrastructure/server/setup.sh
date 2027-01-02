#!/usr/bin/env bash
# ./setup.sh check           looks whether DuriSense fits on this server; changes nothing
# ./setup.sh new NAME        makes .env with new passwords for the web address NAME, for example farm.example.ac.th
#                            or farm.example.ac.th/durisense
# ./setup.sh new NAME coolify   the same, on a server where Coolify has the ports 80 and 443
# ./setup.sh accounts        gives services without a database account of their own one in .env; the rest stays
# ./setup.sh google          asks for the client ID and secret of "sign in with Google", and puts them in .env
# ./setup.sh line            the same for "sign in with LINE"
# ./setup.sh tmd             asks for the token of the Thai Meteorological Department, and puts it in .env
set -euo pipefail
cd "$(dirname "$0")"

problems=0
good() { echo "  ok       $*"; }
bad() { echo "  PROBLEM  $*"; problems=$((problems + 1)); }
note() { echo "  note     $*"; }
setting() { [[ ! -f .env ]] || sed -n "s/^$1=//p" .env | tail -n 1; }

number() { echo $((10#$1 * 16777216 + 10#$2 * 65536 + 10#$3 * 256 + 10#$4)); }
# Do two networks, written like 10.0.0.0/8, share addresses?
overlap() {
  local a b bits
  IFS=./ read -r a1 a2 a3 a4 a <<< "$1"; IFS=./ read -r b1 b2 b3 b4 b <<< "$2"
  bits=$((a < b ? a : b))
  (( bits == 0 )) && return 0
  (( $(number "$a1" "$a2" "$a3" "$a4") >> (32 - bits) == $(number "$b1" "$b2" "$b3" "$b4") >> (32 - bits) ))
}

check() {
  echo "Docker"
  if docker info > /dev/null 2>&1; then good "$(docker --version)"; else bad "docker does not answer for the user $(id -un)"; return; fi
  local compose; compose=$(docker compose version --short 2> /dev/null || echo 0)
  if [[ $(printf '%s\n' 2.20.0 "${compose#v}" | sort -V | head -n 1) == 2.20.0 ]]; then good "compose $compose"; else bad "docker compose $compose is too old, 2.20 or later is needed"; fi
  [[ $(uname -m) == x86_64 || $(uname -m) == aarch64 ]] || bad "no images for the processor type $(uname -m)"

  local ours; ours=$(docker ps -aq --filter label=com.docker.compose.project=durisense)
  local place; place=$(docker compose ls -a --filter name=durisense --format json | sed -n 's/.*"ConfigFiles":"\([^"]*\)".*/\1/p')
  if [[ -z $ours ]]; then good "no other installation is called durisense"
  elif [[ $place == "$PWD/compose.yml"* ]]; then note "DuriSense is already installed from this folder"
  else bad "an installation called durisense already exists: $place"; fi

  echo "Room"
  local memory disk; memory=$(awk '/MemAvailable/ { print int($2 / 1048576) }' /proc/meminfo)
  if (( memory >= 6 )); then good "$memory GB of memory free"; else bad "only $memory GB of memory free, 6 GB is needed"; fi
  disk=$(df -Pk "$(docker info --format '{{.DockerRootDir}}')" 2> /dev/null | awk 'NR == 2 { print int($4 / 1048576) }' || true)
  if [[ -z $disk ]]; then note "could not read the free space of Docker's folder"
  elif (( disk >= 30 )); then good "$disk GB of disk free"; else bad "only $disk GB of disk free, 30 GB is needed"; fi
  if (( $(nproc) >= 2 )); then good "$(nproc) processors"; else bad "2 processors are needed"; fi

  echo "Ports"
  local name port listening; listening=$(ss -Htln | awk '{ print $4 }')
  local coolify; coolify=$(docker ps -q --filter name='^coolify-proxy$')
  local behind; behind=$(setting COMPOSE_FILE); [[ $behind == *coolify* ]] && behind=yes || behind=
  if [[ -n $behind && -z $coolify ]]; then bad "Coolify's proxy is not running, but COMPOSE_FILE in .env counts on it"
  elif [[ -n $behind ]]; then
    # compose.coolify.yml counts on these names.
    for name in --entrypoints.http.address=:80 --entrypoints.https.address=:443 --certificatesresolvers.letsencrypt. --providers.docker; do
      if docker inspect "$coolify" --format '{{join .Config.Cmd "\n"}}' | grep -i -e "^$name" > /dev/null; then good "Coolify: $name"; else bad "Coolify's proxy has no $name"; fi
    done
    [[ $(docker inspect "$coolify" --format '{{if index .NetworkSettings.Networks "coolify"}}yes{{end}}') == yes ]] || bad "Coolify's proxy is not on the network coolify"
    if [[ $(printf '%s\n' 2.24.4 "${compose#v}" | sort -V | head -n 1) != 2.24.4 ]]; then bad "behind Coolify, docker compose 2.24.4 or later is needed"; fi
  fi
  for name in HTTP:80 HTTPS:443 MQTT:8883; do
    [[ -n $behind && $name != MQTT:* ]] && continue
    port=$(setting "DURISENSE_${name%:*}_PORT"); port=${port:-${name#*:}}
    if ! grep -q ":$port\$" <<< "$listening"; then good "$port is free"
    elif [[ -n $ours ]] && { docker port durisense-nginx-1; docker port durisense-mosquitto-1; } 2> /dev/null | grep -q ":$port\$"; then good "$port is used by DuriSense itself"
    elif [[ -n $coolify && $name != MQTT:* ]]; then bad "$port is used by Coolify: use ./setup.sh new NAME coolify"
    else bad "$port is used by another program"; fi
  done

  echo "Addresses"
  local net used hit=; net=$(setting DURISENSE_NETWORK); net=${net:-10.213.64}.0/24
  while read -r used; do
    [[ $used == */* ]] || used=$used/32
    overlap "$net" "$used" && hit="$hit $used"
  done < <(
    # Also where the people come from who work on this server now, for example over a VPN.
    ip -4 route show table all | grep -v ' dev br-' | awk '{ print ($1 ~ /^(unicast|local|broadcast|blackhole|unreachable)$/ ? $2 : $1) }' | grep -E '^[0-9]+\.[0-9.]+(/[0-9]+)?$' | grep -v '^0\.0\.0\.0/0$' | sort -u
    ss -Htn state established | awk '{ print $4 }' | sed -nE 's/^(\[::ffff:)?([0-9]+\.[0-9]+\.[0-9]+\.[0-9]+)\]?:[0-9]+$/\2/p' | sort -u
    for id in $(docker network ls -q --filter driver=bridge); do
      docker network inspect "$id" --format '{{if ne (index .Labels "com.docker.compose.project") "durisense"}}{{range .IPAM.Config}}{{.Subnet}} {{end}}{{end}}'
    done | tr ' ' '\n' | grep -E '^[0-9]+\.' || true
  )
  if [[ -z $hit ]]; then good "$net is not in use"; else bad "$net is already used here:$hit. Choose other numbers for DURISENSE_NETWORK"; fi

  echo "Internet"
  local site
  for site in registry-1.docker.io/v2/ registry.npmjs.org/ pypi.org/simple/pip/; do
    if curl -s -o /dev/null --max-time 15 "https://$site"; then good "${site%%/*}"; else bad "${site%%/*} cannot be reached"; fi
  done

  echo
  if (( problems )); then echo "$problems problem(s) to solve first. Nothing was changed."; return 1; fi
  echo "DuriSense fits on this server. Nothing was changed."
}

secret() { od -An -N32 -tx1 /dev/urandom | tr -d ' \n'; }

# Written in place, so that .env keeps its owner and permissions.
put() {
  sed -i "/^$1=/d" .env
  [[ -z $(tail -c 1 .env) ]] || echo >> .env
  echo "$1=$2" >> .env
}

accounts() {
  [[ -f .env ]] || { echo "there is no .env yet: use ./setup.sh new NAME"; exit 1; }
  local service name made=
  for service in API INGESTOR MQTT_ACCESS SIMULATOR BACKUP; do
    name=DURISENSE_DB_${service}_LOGIN
    [[ -z $(setting "$name") ]] || continue
    put "$name" "durisense_${service,,}:$(secret)"
    made="$made ${service,,}"
  done
  echo "Database accounts added to .env:${made:- none, all were there}"
}

google() {
  [[ -f .env ]] || { echo "there is no .env yet: use ./setup.sh new NAME"; exit 1; }
  local back id password answer
  back=$(setting DURISENSE_PUBLIC_URL)$(setting DURISENSE_BASE_PATH)/api/v1/auth/social/google/callback
  echo "Authorized redirect URI to give to Google:"
  echo "  $back"
  read -rp "Client ID: " id
  # Not shown while typing, and never on a command line, where other users of this server could read it.
  read -rsp "Client secret (stays invisible): " password; echo
  id=${id//[[:space:]]/}; password=${password//[[:space:]]/}
  [[ $id =~ ^[0-9]+(-[a-z0-9]+)?\.apps\.googleusercontent\.com$ ]] || { echo "Nothing was changed: a client ID ends with .apps.googleusercontent.com"; exit 1; }
  [[ $password =~ ^[A-Za-z0-9_-]{20,}$ ]] || { echo "Nothing was changed: this is not a whole client secret"; exit 1; }
  # A made-up code is always refused, but the reason tells whether Google knows this client.
  answer=$(printf 'grant_type=authorization_code&code=check&redirect_uri=%s&client_id=%s&client_secret=%s' "$back" "$id" "$password" \
    | curl -s --max-time 15 --data @- https://oauth2.googleapis.com/token || true)
  case $answer in
    *'"invalid_client"'*) echo "Nothing was changed: Google does not know this client ID with this secret"; exit 1 ;;
    *'"invalid_grant"'*) echo "Google knows this client." ;;
    *'"redirect_uri_mismatch"'*) echo "Google knows this client, but not the redirect URI above. Add it; Google may need some minutes or hours for it." ;;
    *) echo "Could not ask Google whether this is right. Try the button after the restart." ;;
  esac
  put DURISENSE_GOOGLE_CLIENT_ID "$id"
  put DURISENSE_GOOGLE_CLIENT_SECRET "$password"
  echo "Saved in .env. Run docker compose up -d to show the button."
}

line() {
  [[ -f .env ]] || { echo "there is no .env yet: use ./setup.sh new NAME"; exit 1; }
  local id password
  echo "Callback URL to give to LINE:"
  echo "  $(setting DURISENSE_PUBLIC_URL)$(setting DURISENSE_BASE_PATH)/api/v1/auth/social/line/callback"
  read -rp "Channel ID: " id
  read -rsp "Channel secret (stays invisible): " password; echo
  id=${id//[[:space:]]/}; password=${password//[[:space:]]/}
  [[ $id =~ ^[0-9]{10}$ ]] || { echo "Nothing was changed: a channel ID has 10 digits"; exit 1; }
  [[ $password =~ ^[0-9a-f]{32}$ ]] || { echo "Nothing was changed: a channel secret has 32 digits and letters from a to f"; exit 1; }
  # LINE looks at the code of a sign-in before it looks at the secret, so there is no way to ask whether it is right.
  put DURISENSE_LINE_CHANNEL_ID "$id"
  put DURISENSE_LINE_CHANNEL_SECRET "$password"
  echo "Saved in .env. Run docker compose up -d to show the button, and try it: a wrong secret only shows there."
}

tmd() {
  [[ -f .env ]] || { echo "there is no .env yet: use ./setup.sh new NAME"; exit 1; }
  local token answer expires body
  # Not shown while typing, and never on a command line, where other users of this server could read it.
  read -rsp "Token (stays invisible): " token; echo
  token=${token//[[:space:]]/}; token=${token#[Bb]earer}
  [[ $token =~ ^[A-Za-z0-9._-]{40,}$ ]] || { echo "Nothing was changed: this is not a whole token"; exit 1; }
  # The weather of tomorrow in Bangkok.
  answer=$(printf 'header = "authorization: Bearer %s"\n' "$token" | curl -s -o /dev/null -w '%{http_code}' --max-time 20 -H 'accept: application/json' -K - \
    "https://data.tmd.go.th/nwpapi/v1/forecast/location/daily/at?lat=13.75&lon=100.5&fields=tc_max&duration=1" || true)
  case $answer in
    200) echo "TMD accepts this token." ;;
    401 | 403) echo "Nothing was changed: TMD refuses this token"; exit 1 ;;
    *) echo "Could not ask TMD whether this is right (answer $answer)." ;;
  esac
  # The middle part of the token tells until when it can be used.
  body=$(cut -d . -f 2 <<< "$token" | tr '_-' '/+'); while (( ${#body} % 4 )); do body+='='; done
  expires=$(base64 -d <<< "$body" 2> /dev/null | tr -d '\0' | sed -nE 's/.*"exp": *([0-9]{9,11})[^0-9].*/\1/p' || true)
  [[ -z $expires ]] || echo "It can be used until $(date -d "@$expires" +%F)."
  put DURISENSE_TMD_TOKEN "$token"
  echo "Saved in .env. Run docker compose up -d to use it."
}

new() {
  local domain=${1%%/*} path= port url
  [[ $1 != */* ]] || path=/${1#*/}
  [[ -z $path || $path =~ ^(/[a-z0-9][a-z0-9-]*)+$ ]] || { echo "the path may only have small letters, digits and -, and no / at the end"; exit 2; }
  [[ $domain =~ ^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$ ]] || { echo "usage: ./setup.sh new farm.example.ac.th"; exit 2; }
  [[ ${2:-} == coolify || -z ${2:-} ]] || { echo "only coolify is known, not $2"; exit 2; }
  [[ ! -e .env ]] || { echo ".env already exists and was not changed"; exit 1; }
  port=${HTTPS_PORT:-443}
  url=https://$domain; [[ $port == 443 ]] || url=$url:$port
  (umask 077 && sed -e "s|^DURISENSE_BASE_PATH=.*|DURISENSE_BASE_PATH=$path|" -e "s|^DURISENSE_DOMAIN=.*|DURISENSE_DOMAIN=${domain,,}|" -e "s|^DURISENSE_PUBLIC_URL=.*|DURISENSE_PUBLIC_URL=${url,,}|" \
    -e "s|^DURISENSE_HTTPS_PORT=.*|DURISENSE_HTTPS_PORT=$port|" -e "s|^DURISENSE_HTTP_PORT=.*|DURISENSE_HTTP_PORT=${HTTP_PORT:-80}|" \
    -e "s|^DURISENSE_SECRET_KEY=.*|DURISENSE_SECRET_KEY=$(secret)|" -e "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(secret)|" env.example > .env)
  accounts > /dev/null
  [[ -z ${2:-} ]] || sed -i 's/^COMPOSE_FILE=.*/COMPOSE_FILE=compose.yml:compose.coolify.yml/' .env
  mkdir -p certificates && (umask 077 && mkdir -p backups)
  echo "Made .env with new passwords. Fill in the mail account (DURISENSE_SMTP_...) next."
}

case ${1:-} in
  check) check ;;
  new) new "${2:-}" "${3:-}" ;;
  accounts) accounts ;;
  google) google ;;
  line) line ;;
  tmd) tmd ;;
  *) sed -n '2,9p' "$0"; exit 2 ;;
esac
