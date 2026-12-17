#!/usr/bin/env bash
# à lancer dans AWS CloudShell : bash aws_daar.sh [create|status|diag|graph|bench|gitlab|shrink|destroy]
set -uo pipefail

REGION="${REGION:-eu-west-3}"
NAME="${NAME:-daar-projet2}"
# t3.large le temps de construire la bibliothèque et de faire les bancs, ensuite shrink en t3.small
TYPE="${TYPE:-t3.large}"
SMALL_TYPE="${SMALL_TYPE:-t3.small}"
DISK_GB="${DISK_GB:-30}"
KEY="${KEY:-daar-aws}"
PEM="$HOME/$KEY.pem"
SG_NAME="daar-sg"
ZIP="${ZIP:-$HOME/daar-projet2-code.zip}"
TARGET_BOOKS="${TARGET_BOOKS:-1700}"
AMI_PARAM="/aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id"

log()  { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }
die()  { log "ERREUR : $*"; exit 1; }
awsr() { aws --region "$REGION" --output text "$@"; }
none() { [[ -z "${1:-}" || "$1" == "None" ]]; }
SSH_OPTS=(-i "$PEM" -o StrictHostKeyChecking=accept-new -o ConnectTimeout=10 -o BatchMode=yes)

command -v aws >/dev/null || die "commande aws introuvable : lancez ce script dans AWS CloudShell."
ACCOUNT=$(aws sts get-caller-identity --query Account --output text 2>/dev/null) \
  || die "CLI AWS non authentifiée : lancez ce script dans AWS CloudShell."

find_instance() {
  awsr ec2 describe-instances \
    --filters "Name=tag:Name,Values=$NAME" "Name=instance-state-name,Values=pending,running,stopping,stopped" \
    --query 'Reservations[].Instances[].InstanceId | [0]' 2>/dev/null
}
instance_state() { awsr ec2 describe-instances --instance-ids "$1" --query 'Reservations[0].Instances[0].State.Name'; }
find_eip() {
  awsr ec2 describe-addresses --filters "Name=tag:Name,Values=$NAME" --query 'Addresses[0].AllocationId' 2>/dev/null
}
eip_ip() { awsr ec2 describe-addresses --allocation-ids "$1" --query 'Addresses[0].PublicIp'; }

wait_ssh() {
  local ip=$1
  for _ in $(seq 1 40); do
    ssh "${SSH_OPTS[@]}" "ubuntu@$ip" true 2>/dev/null && return 0
    sleep 5
  done
  return 1
}

cmd_status() {
  local iid alloc ip
  iid=$(find_instance)
  if none "$iid"; then log "Aucune VM « $NAME » dans $REGION."; return; fi
  log "VM $iid : $(instance_state "$iid"), type $(awsr ec2 describe-instances --instance-ids "$iid" \
      --query 'Reservations[0].Instances[0].InstanceType')"
  alloc=$(find_eip)
  none "$alloc" || { ip=$(eip_ip "$alloc"); log "Adresse IP : $ip  ->  http://$ip"; }
  if [[ -n "${ip:-}" && -s "$PEM" ]]; then
    ssh "${SSH_OPTS[@]}" "ubuntu@$ip" '
      if [ -f /srv/daar/data/artifacts/graph_meta.json ]; then echo "Bibliothèque : construite";
      elif pgrep -f "[p]ipeline.build" >/dev/null; then echo "Bibliothèque : construction en cours"; tail -n 3 ~/build.log;
      else echo "Bibliothèque : pas construite. Fin de ~/build.log :"; tail -n 8 ~/build.log 2>/dev/null; fi
      curl -fsS http://localhost/api/health; echo' 2>/dev/null || log "(connexion SSH impossible pour l'instant)"
  fi
}

cmd_diag() {
  local alloc ip
  alloc=$(find_eip); none "$alloc" && die "aucune adresse IP : la VM existe-t-elle ?"
  ip=$(eip_ip "$alloc")
  log "Accès depuis la VM $ip (code HTTP ; 200/206 = accessible) :"
  ssh "${SSH_OPTS[@]}" "ubuntu@$ip" 'for u in \
      "https://www.gutenberg.org/robot/harvest?filetypes[]=txt&langs[]=en" \
      "https://www.gutenberg.org/cache/epub/11/pg11.txt" \
      "https://gutenberg.pglaf.org/1/11/11-0.txt" \
      "https://gutenberg.pglaf.org/cache/epub/feeds/pg_catalog.csv" \
      "http://aleph.gutenberg.org/1/11/11-0.txt" \
      "https://mirror.csclub.uwaterloo.ca/gutenberg/1/11/11-0.txt" \
      "http://mirrors.xmission.com/gutenberg/1/11/11-0.txt"; do
    printf "  %s  %s\n" "$(curl -g -s -o /dev/null -r 0-2000 -m 20 -w "%{http_code}" "$u")" "$u"; done
    echo; echo "Fin de ~/build.log :"; tail -n 5 ~/build.log 2>/dev/null' < /dev/null
}

vm_ip() {
  local alloc
  alloc=$(find_eip); none "$alloc" && die "aucune adresse IP : la VM existe-t-elle ?"
  eip_ip "$alloc"
}

cmd_graph() {
  local ip; ip=$(vm_ip)
  log "Recalcul du graphe et des centralités sur $ip ..."
  ssh "${SSH_OPTS[@]}" "ubuntu@$ip" 'cd ~/daar-projet2 \
    && sudo docker compose run --rm backend python -m pipeline.build_graph --reuse 2>&1 | grep -v "  ligne" \
    && sudo docker compose restart backend >/dev/null && sleep 5 && curl -fsS http://localhost/api/health; echo' < /dev/null \
    || die "échec du recalcul."
}

cmd_bench() {
  local ip which="${*:-all}"; ip=$(vm_ip)
  [[ "$which" =~ ^[a-z\ ]+$ ]] || die "expériences : all queries trie prefilter scaling weighting load corpus relevance"
  log "Benchmarks sur $ip (environ 20 minutes ; ne fermez pas CloudShell) ..."
  # à la fin on efface les recherches lancées par le banc de charge, sinon elles faussent les recherches populaires
  ssh "${SSH_OPTS[@]}" -o ServerAliveInterval=60 "ubuntu@$ip" 'cd ~/daar-projet2 && T0=$(date +%s) \
    && sudo docker run --rm --network daar_default -v /srv/daar/data:/data -v "$PWD/backend:/w" -w /w \
         -e DATA_DIR=/data -e MPLCONFIGDIR=/tmp -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim sh -c \
         "pip install -q --root-user-action=ignore -r requirements.txt -r requirements-dev.txt \
          && python -m bench.benchmark '"$which"' --repeat 20 --url http://web" \
    && sudo docker compose exec -T backend python -c "import sqlite3, sys; c = sqlite3.connect(\"/data/app.db\"); \
         c.execute(\"DELETE FROM searches WHERE ts >= ?\", (float(sys.argv[1]),)); c.commit()" "$T0" \
    && sudo chown -R ubuntu:ubuntu ~/daar-projet2 \
    && tar czf ~/bench-results.tgz -C backend/bench results' < /dev/null \
    || die "échec des benchmarks (voir ci-dessus)."
  [ -f "$HOME/bench-results.tgz" ] && mv "$HOME/bench-results.tgz" "$HOME/bench-results-precedent.tgz"
  scp "${SSH_OPTS[@]}" -q "ubuntu@$ip:bench-results.tgz" "$HOME/bench-results.tgz" || die "rapatriement impossible."
  log "Figures et CSV : $HOME/bench-results.tgz  >>> Actions > Download file > bench-results.tgz"
}

cmd_gitlab() {
  local ip url host path rtok ptok tmp rc force=${1:-}
  [[ -z "$force" || "$force" == "--force" ]] || die "usage : bash $0 gitlab [--force]"
  ip=$(vm_ip)
  [[ -s "$ZIP" ]] || die "Pas de $ZIP dans CloudShell : importez-le (Actions > Upload file)."
  command -v git >/dev/null || die "git introuvable dans CloudShell."
  read -r -p "URL du projet GitLab (ex. https://gitlab.com/votre-nom/daar-projet2) : " url
  url=${url%/}; url=${url%.git}
  [[ "$url" =~ ^https://([A-Za-z0-9.-]+)/([A-Za-z0-9._/-]+)$ ]] || die "URL invalide : $url"
  host=${BASH_REMATCH[1]}; path=${BASH_REMATCH[2]}
  read -r -s -p "Jeton du runner (glrt-...) : " rtok; echo
  [[ "$rtok" =~ ^glrt-[A-Za-z0-9_.-]+$ ]] || die "le jeton du runner doit commencer par glrt-"
  read -r -s -p "Jeton d'accès personnel (glpat-...) : " ptok; echo
  [[ "$ptok" =~ ^[A-Za-z0-9_.-]+$ ]] || die "jeton d'accès invalide."

  log "Enregistrement du runner sur la VM $ip ..."
  ssh "${SSH_OPTS[@]}" "ubuntu@$ip" "bash -s" <<REMOTE_GITLAB || die "enregistrement du runner impossible (jeton glrt- valide ?)."
set -e
if sudo grep -q 'name = "daar-aws-paris"' /etc/gitlab-runner/config.toml 2>/dev/null; then
  echo "Runner déjà enregistré sur la VM."
else
  sudo gitlab-runner register --non-interactive --url "https://$host" --token "$rtok" \
       --executor shell --name daar-aws-paris > /dev/null
  echo "Runner enregistré."
fi
sudo systemctl restart gitlab-runner
REMOTE_GITLAB

  log "Envoi du code vers $url ..."
  tmp=$(mktemp -d)
  unzip -q "$ZIP" -d "$tmp" || { rm -rf "$tmp"; die "archive $ZIP illisible."; }
  push_code "$tmp/daar-projet2" "https://oauth2:${ptok}@${host}/${path}.git" "$force" 2>&1 | sed "s/${ptok}/***/g"
  rc=${PIPESTATUS[0]}
  rm -rf "$tmp"
  (( rc == 0 )) || die "push refusé : vérifiez l'URL, le droit write_repository du jeton et, avec --force, que le push forcé est autorisé sur main."
  log "Code envoyé. Pipeline (test, build, deploy) : $url/-/pipelines"
}

push_code() {
  local repo=$1 remote=$2 force=${3:-} head name email
  head=$(git -C "$repo" rev-parse HEAD) || return 1
  if [[ "$force" == "--force" ]]; then
    log "Push forcé : l'historique de main sur GitLab est remplacé par celui de l'archive."
    git -C "$repo" -c credential.helper= push --quiet --force "$remote" "$head:refs/heads/main"
    return
  fi
  rm -f "$repo/.git/FETCH_HEAD"
  git -C "$repo" -c credential.helper= fetch --quiet "$remote" main 2>/dev/null
  if git -C "$repo" rev-parse -q --verify FETCH_HEAD >/dev/null \
     && git -C "$repo" merge-base --is-ancestor HEAD FETCH_HEAD; then
    log "Le code est déjà sur GitLab."
    return 0
  fi
  if git -C "$repo" rev-parse -q --verify FETCH_HEAD >/dev/null \
     && ! git -C "$repo" merge-base --is-ancestor FETCH_HEAD HEAD; then
    # commit de fusion : l'historique déjà sur GitLab reste, avec nos fichiers à nous
    log "Le projet GitLab contient déjà des commits : ils sont gardés dans l'historique, sans leurs fichiers."
    name=$(git -C "$repo" log -1 --format=%an FETCH_HEAD)
    email=$(git -C "$repo" log -1 --format=%ae FETCH_HEAD)
    head=$(GIT_AUTHOR_NAME="$name" GIT_AUTHOR_EMAIL="$email" GIT_COMMITTER_NAME="$name" \
           GIT_COMMITTER_EMAIL="$email" git -C "$repo" commit-tree "HEAD^{tree}" -p HEAD -p FETCH_HEAD \
           -m "Import du code du projet (historique GitLab conservé)") || return 1
  fi
  git -C "$repo" -c credential.helper= push --quiet "$remote" "$head:refs/heads/main"
}

cmd_shrink() {
  local iid
  iid=$(find_instance)
  none "$iid" && die "aucune VM à réduire."
  log "Arrêt de $iid ..."
  awsr ec2 stop-instances --instance-ids "$iid" >/dev/null
  awsr ec2 wait instance-stopped --instance-ids "$iid"
  awsr ec2 modify-instance-attribute --instance-id "$iid" --instance-type "{\"Value\": \"$SMALL_TYPE\"}" \
    || die "changement de type impossible."
  # en mode standard une t3 ne dépasse jamais ses crédits CPU, donc pas de surcoût possible
  if [[ "$SMALL_TYPE" == t* ]]; then
    awsr ec2 modify-instance-credit-specification \
      --instance-credit-specifications "InstanceId=$iid,CpuCredits=standard" >/dev/null
  fi
  awsr ec2 start-instances --instance-ids "$iid" >/dev/null
  awsr ec2 wait instance-running --instance-ids "$iid"
  log "VM redémarrée en $SMALL_TYPE (mode CPU standard). Les conteneurs redémarrent seuls."
  cmd_status
}

cmd_destroy() {
  local iid alloc sg
  read -r -p "Supprimer DÉFINITIVEMENT la VM, son disque, son IP et la clé « $KEY » ? (tapez oui) " ok
  [[ "$ok" == "oui" ]] || { log "Annulé."; return; }
  iid=$(find_instance)
  if ! none "$iid"; then
    awsr ec2 terminate-instances --instance-ids "$iid" >/dev/null
    log "Suppression de la VM $iid ..."
    awsr ec2 wait instance-terminated --instance-ids "$iid"
  fi
  alloc=$(find_eip)
  none "$alloc" || { awsr ec2 release-address --allocation-id "$alloc" && log "Adresse IP libérée."; }
  sg=$(awsr ec2 describe-security-groups --filters "Name=group-name,Values=$SG_NAME" \
       --query 'SecurityGroups[0].GroupId' 2>/dev/null)
  none "$sg" || { awsr ec2 delete-security-group --group-id "$sg" && log "Groupe de sécurité supprimé."; }
  awsr ec2 delete-key-pair --key-name "$KEY" >/dev/null 2>&1 && log "Clé $KEY supprimée côté AWS."
  local vols
  vols=$(awsr ec2 describe-volumes --filters "Name=tag:Name,Values=$NAME" --query 'Volumes[].VolumeId')
  none "$vols" || log "ATTENTION : disques restants à supprimer : $vols"
  log "Terminé. Vérifiez la page Facturation le mois suivant : 0 $."
}

cmd_create() {
  log "Compte $ACCOUNT, région $REGION"
  local iid
  iid=$(find_instance)

  if ! awsr ec2 describe-key-pairs --key-names "$KEY" >/dev/null 2>&1; then
    awsr ec2 create-key-pair --key-name "$KEY" --key-type ed25519 --key-format pem \
      --query KeyMaterial > "$PEM" || die "création de la clé impossible."
    chmod 400 "$PEM"
    log "Clé SSH créée : $PEM  >>> téléchargez-la (Actions > Download file) et gardez-la."
  elif [[ ! -s "$PEM" ]]; then
    die "la clé « $KEY » existe chez AWS mais pas $PEM dans ce CloudShell. Copiez-y votre $KEY.pem, ou supprimez la clé (aws ec2 delete-key-pair --region $REGION --key-name $KEY) si aucune VM ne l'utilise."
  fi

  if none "$iid"; then
    local vpc sg ami rootdev credit=()
    vpc=$(awsr ec2 describe-vpcs --filters Name=is-default,Values=true --query 'Vpcs[0].VpcId')
    none "$vpc" && die "pas de VPC par défaut : aws ec2 create-default-vpc --region $REGION, puis relancez."
    sg=$(awsr ec2 describe-security-groups --filters "Name=group-name,Values=$SG_NAME" "Name=vpc-id,Values=$vpc" \
         --query 'SecurityGroups[0].GroupId')
    if none "$sg"; then
      sg=$(awsr ec2 create-security-group --group-name "$SG_NAME" --vpc-id "$vpc" \
           --description "DAAR projet 2 : SSH, HTTP, HTTPS" --query GroupId) || die "création du groupe de sécurité impossible."
    fi
    for port in 22 80 443; do
      awsr ec2 authorize-security-group-ingress --group-id "$sg" --protocol tcp --port "$port" \
        --cidr 0.0.0.0/0 >/dev/null 2>&1 || true
    done
    log "Pare-feu $sg : ports 22, 80, 443 ouverts."

    ami=$(awsr ssm get-parameter --name "$AMI_PARAM" --query Parameter.Value) || die "AMI Ubuntu introuvable."
    rootdev=$(awsr ec2 describe-images --image-ids "$ami" --query 'Images[0].RootDeviceName')
    log "Image : $ami (Ubuntu 24.04 LTS), disque racine $rootdev"
    # unlimited pendant la construction, shrink repasse en standard
    [[ "$TYPE" == t* ]] && credit=(--credit-specification CpuCredits=unlimited)
    iid=$(awsr ec2 run-instances --image-id "$ami" --instance-type "$TYPE" --key-name "$KEY" \
          --security-group-ids "$sg" "${credit[@]}" \
          --metadata-options "HttpTokens=required,HttpEndpoint=enabled" \
          --block-device-mappings "[{\"DeviceName\":\"$rootdev\",\"Ebs\":{\"VolumeSize\":$DISK_GB,\"VolumeType\":\"gp3\",\"DeleteOnTermination\":true,\"Encrypted\":true}}]" \
          --tag-specifications "ResourceType=instance,Tags=[{Key=Name,Value=$NAME}]" \
                               "ResourceType=volume,Tags=[{Key=Name,Value=$NAME}]" \
          --query 'Instances[0].InstanceId') || die "lancement de l'instance impossible (voir message ci-dessus)."
    log "Instance $iid ($TYPE) lancée, attente du démarrage ..."
  else
    log "VM existante : $iid ($(instance_state "$iid"))"
    [[ "$(instance_state "$iid")" == "stopped" ]] && awsr ec2 start-instances --instance-ids "$iid" >/dev/null
  fi
  awsr ec2 wait instance-running --instance-ids "$iid" || die "la VM ne démarre pas."

  local alloc ip
  alloc=$(find_eip)
  if none "$alloc"; then
    alloc=$(awsr ec2 allocate-address --domain vpc \
            --tag-specifications "ResourceType=elastic-ip,Tags=[{Key=Name,Value=$NAME}]" \
            --query AllocationId) || die "allocation de l'adresse IP impossible."
  fi
  awsr ec2 associate-address --instance-id "$iid" --allocation-id "$alloc" --allow-reassociation >/dev/null \
    || die "association de l'adresse IP impossible."
  ip=$(eip_ip "$alloc")
  log "Adresse IP fixe : $ip"

  if [[ ! -s "$ZIP" ]]; then
    log "Pas de $ZIP dans CloudShell : importez-le (Actions > Upload file) puis relancez ce script."
  else
    log "Attente de SSH ..."
    wait_ssh "$ip" || die "SSH ne répond pas sur $ip (réessayez dans une minute : bash $0)."
    log "Copie du code et installation (Docker, gitlab-runner, swap) : 5 à 10 minutes ..."
    scp "${SSH_OPTS[@]}" -q "$ZIP" "ubuntu@$ip:daar-projet2-code.zip" || die "copie du code impossible."
    ssh "${SSH_OPTS[@]}" "ubuntu@$ip" "TARGET_BOOKS=$TARGET_BOOKS bash -s" <<'REMOTE' || die "installation interrompue (relancez le script)."
set -e
sudo apt-get update -qq
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq unzip >/dev/null
# les résultats des bancs survivent à la réinstallation du code
if [ -d ~/daar-projet2/backend/bench/results ]; then
  sudo rm -rf ~/bench-results-keep && sudo mv ~/daar-projet2/backend/bench/results ~/bench-results-keep
fi
sudo rm -rf ~/daar-projet2
unzip -q -o ~/daar-projet2-code.zip -d ~
cd ~/daar-projet2
if [ -d ~/bench-results-keep ]; then
  sudo mv ~/bench-results-keep backend/bench/results && sudo chown -R ubuntu:ubuntu backend/bench/results
fi
sudo bash deploy/setup_vps.sh > ~/setup.log 2>&1 || { tail -n 30 ~/setup.log; exit 1; }
# pour qu'un docker compose lancé à la main sur la VM utilise les mêmes données que la CI
echo "DATA_PATH=/srv/daar/data" > .env
sudo docker compose up -d --build > ~/compose.log 2>&1 || { tail -n 30 ~/compose.log; exit 1; }
if [ -f /srv/daar/data/artifacts/graph_meta.json ]; then
  echo "Bibliothèque déjà construite : mise à jour des titres et auteurs depuis le catalogue."
  sudo docker compose run --rm backend python -m pipeline.download --metadata-only \
    && sudo docker compose restart backend > /dev/null \
    || echo "Titres non mis à jour (voir ci-dessus) ; le site garde les anciens."
elif pgrep -f "[p]ipeline.build" >/dev/null; then
  echo "Construction de la bibliothèque déjà en cours."
else
  sudo setsid nohup bash -c "cd /home/ubuntu/daar-projet2 && docker compose run --rm backend \
      python -m pipeline.build --target $TARGET_BOOKS && docker compose restart backend" \
      > ~/build.log 2>&1 < /dev/null &
  echo "Construction de la bibliothèque lancée en arrière-plan (environ 1 h)."
fi
REMOTE
  fi

  cat <<EOF

================================================================
 Site        : http://$ip
 API         : http://$ip/api/docs
 SSH         : ssh -i $KEY.pem ubuntu@$ip
 Suivi       : bash $0 status      (ou, sur la VM : tail -f ~/build.log)
 Ensuite     : bash $0 shrink      (une fois la bibliothèque construite)
 Mai 2027    : bash $0 destroy     (avant l'expiration des crédits)
================================================================
EOF
}

case "${1:-create}" in
  create)  cmd_create ;;
  status)  cmd_status ;;
  diag)    cmd_diag ;;
  graph)   cmd_graph ;;
  bench)   shift; cmd_bench "$@" ;;
  gitlab)  shift; cmd_gitlab "$@" ;;
  shrink)  cmd_shrink ;;
  destroy) cmd_destroy ;;
  *) die "usage : bash $0 [create|status|diag|graph|bench|gitlab|shrink|destroy]" ;;
esac
