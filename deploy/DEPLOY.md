# Déploiement

L'application tourne sur une VM AWS EC2 à Paris, dans deux conteneurs Docker (FastAPI et Caddy).
Chaque push sur `main` la redéploie par GitLab CI/CD, grâce à un runner installé sur la VM. Les
données (livres, index, graphe) vivent dans `/srv/daar/data`, hors du dépôt.

![Architecture](../docs/architecture.png)

## 1. Créer la VM sur AWS

Tout se fait depuis **AWS CloudShell** (icône `>_` de la console AWS), où la CLI est déjà
authentifiée.

1. *Actions > Upload file* : envoyer `deploy/aws_daar.sh` et une archive du dépôt nommée
   `daar-projet2-code.zip`, qui contient le dossier `daar-projet2/`.
2. Lancer le script :

   ```bash
   bash aws_daar.sh
   ```

   Le script effectue, dans l'ordre :
   - la création d'une clé SSH `daar-aws.pem`, à télécharger et à garder ;
   - l'ouverture des ports 22, 80 et 443 dans un groupe de sécurité ;
   - le lancement d'une VM Ubuntu 24.04 en `t3.large`, avec une adresse IP fixe (Elastic IP) ;
   - l'installation de Docker, du runner GitLab et de 4 Go de swap (`deploy/setup_vps.sh`) ;
   - le démarrage du site et la construction de la bibliothèque en arrière-plan, en une heure
     environ.
3. Suivre la construction :

   ```bash
   bash aws_daar.sh status
   ```

4. Une fois la bibliothèque construite, réduire la VM. L'adresse IP ne change pas :

   ```bash
   bash aws_daar.sh shrink
   ```

Toutes les ressources portent l'étiquette `daar-projet2`. `bash aws_daar.sh destroy` les supprime
toutes, à faire avant l'expiration des crédits AWS.

## 2. Brancher GitLab CI/CD

Sur GitLab :

1. Créer un projet vide `daar-projet2`, sans README.
2. *Paramètres > CI/CD > Runners > Nouveau runner de projet* : ajouter le tag `daar-vps`, puis
   copier le jeton `glrt-…`.
3. *Profil > Jetons d'accès > Ancien jeton* : cocher uniquement `write_repository`, puis copier le
   jeton `glpat-…`.

Dans CloudShell, lancer la commande suivante. Elle demande l'URL du projet et les deux jetons,
enregistre le runner sur la VM, puis pousse le code :

```bash
bash aws_daar.sh gitlab
```

Pour remplacer tout l'historique du dépôt GitLab par celui de l'archive, il faut d'abord autoriser
le push forcé sur `main` (*Paramètres > Dépôt > Branches protégées*), puis lancer :

```bash
bash aws_daar.sh gitlab --force
```

Le pipeline enchaîne alors :

| Étape | Ce qu'elle fait |
|---|---|
| `test` | pytest dans `python:3.12-slim`, compilation TypeScript dans `node:22-alpine` |
| `build` | `docker compose build --pull` |
| `deploy` | `docker compose up -d`, puis attente de la réponse de `/api/health` |
| `data` | Job manuel : reconstruit toute la bibliothèque (une heure environ) |

Le job `data:build` ne sert que sur une VM vide. Les déploiements ordinaires réutilisent les données
de `/srv/daar/data`.

Variables facultatives, dans *Paramètres > CI/CD > Variables* :

| Variable | Exemple | Rôle |
|---|---|---|
| `SITE_ADDRESS` | `daar-bibliotheque.duckdns.org` | Active le HTTPS automatique de Caddy ; par défaut `:80` |
| `APP_URL` | `https://daar-bibliotheque.duckdns.org` | Lien de l'environnement dans GitLab |
| `TARGET_BOOKS` | `1700` | Nombre de livres téléchargés par `data:build` |

## 3. Opérations courantes

| Besoin | Commande (dans CloudShell) |
|---|---|
| État de la VM et du site | `bash aws_daar.sh status` |
| Accès à Gutenberg depuis la VM | `bash aws_daar.sh diag` |
| Recalcul du graphe et des centralités | `bash aws_daar.sh graph` |
| Benchmarks du rapport | `bash aws_daar.sh bench` (tout) ou `bash aws_daar.sh bench trie relevance` |
| Connexion SSH | `ssh -i daar-aws.pem ubuntu@<IP>` |

Sur la VM, la bibliothèque se reconstruit aussi sans GitLab :

```bash
cd ~/daar-projet2
DATA_PATH=/srv/daar/data docker compose run --rm backend python -m pipeline.build --target 1700
docker compose restart backend
```

## 4. Démonstration sur plusieurs appareils

Ouvrir `http://<IP>` en même temps sur un ordinateur et sur un téléphone. Pour montrer que les
suggestions tiennent compte des clics :

1. Ouvrir sur le téléphone un livre suggéré.
2. Relancer la même recherche sur l'ordinateur.

Le livre ouvert remonte alors dans les suggestions. L'application peut aussi être ajoutée à
l'écran d'accueil du téléphone, depuis le menu du navigateur.

## 5. Sur une autre VM Ubuntu

Le site tourne en production sur une t3.small (2 cœurs, 2 Go), mais nous avons construit la
bibliothèque sur une t3.large (8 Go). Une VM ARM Oracle Cloud Always Free convient aussi quand la
région a de la capacité. Il faut ouvrir les ports 22, 80 et 443, puis :

```bash
ssh ubuntu@<IP>
git clone https://gitlab.com/<groupe>/daar-projet2.git
cd daar-projet2
sudo bash deploy/setup_vps.sh
sudo gitlab-runner register --non-interactive --url https://gitlab.com --token glrt-XXXX --executor shell
```

Sur Oracle, `setup_vps.sh` ouvre aussi les ports 80 et 443 dans iptables : les images Ubuntu
d'Oracle rejettent tout le reste par défaut.

## Dépannage

| Symptôme | Cause probable |
|---|---|
| Job bloqué « en attente » | Runner hors ligne (`sudo gitlab-runner status`) ou tag `daar-vps` absent |
| `permission denied ... docker.sock` | `sudo usermod -aG docker gitlab-runner && sudo systemctl restart gitlab-runner` |
| Job en échec sur « prepare environment » | Supprimer `/home/gitlab-runner/.bash_logout` (le script d'installation le fait) |
| Pipeline refusé, compte non vérifié | Vérifier son compte GitLab, puis lancer un nouveau pipeline |
| `/api/health` renvoie `no-index` | Bibliothèque pas encore construite : `bash aws_daar.sh status` |
| Site injoignable sur Oracle | Port fermé dans la *security list* ou dans iptables |
| HTTPS en échec | Le domaine doit pointer vers l'IP, et le port 80 doit être ouvert pour Let's Encrypt |
