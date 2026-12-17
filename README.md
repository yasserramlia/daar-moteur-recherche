# Bibliothèque DAAR : moteur de recherche d'une bibliothèque de livres

Projet 2 de l'UE DAAR (Développement des algorithmes d'application réticulaire), Sorbonne
Université, année 2026-2027. Binôme : **Abdelwaheb SEBA** et **Yasser RAMLIA**.

Une application web et mobile pour chercher dans une bibliothèque de **1 704 livres** de
[Project Gutenberg](https://www.gutenberg.org) : recherche par mot-clef, recherche par expression
régulière, classement des résultats par centralité dans un graphe de similarité, et suggestions de
lectures.

| | |
|---|---|
| Site en ligne | http://13.39.166.219 |
| Documentation de l'API | http://13.39.166.219/api/docs |
| Rapport (14 pages) | [report/rapport.pdf](report/rapport.pdf) |
| Guide de déploiement | [deploy/DEPLOY.md](deploy/DEPLOY.md) |

![Résultats de la recherche « whale » sur le site en ligne](report/figures/captures/site_results.jpg)

## En chiffres

| Mesure | Valeur |
|---|---|
| Livres indexés | 1 704 (au moins 10 000 mots chacun, 1 664 exigés) |
| Mots indexés / mots distincts | 108 millions / 493 000 |
| Recherche par mot-clef | 0,04 à 0,25 ms |
| RegEx sur l'index : parcours élagué contre test de chaque mot | 130 à 770 fois plus rapide |
| RegEx sur le texte intégral : préfiltre littéral | 17 à 28 fois plus rapide (de 47 s à 2 s) |
| Graphe de Jaccard | 1,45 million de distances en 140 s, 0 livre isolé |
| Débit du serveur (2 vCPU) | environ 308 requêtes par seconde |
| Test de pertinence (19 requêtes) | livre attendu en tête 14 fois sur 19 (16 en triant par occurrences) |
| Tests automatisés | 127 |
| Pipeline CI/CD (tests, images, déploiement) | moins de 2 minutes |

Les mesures de performance ont été faites sur la VM AWS du projet quand elle était en t3.large
(2 vCPU, 8 Go), avant son passage en t3.small. Sur la t3.small de production, la RegEx sur le texte
intégral prend environ 6,5 s au lieu de 2 s. Les données brutes sont dans `report/figures/data/`.

## Fonctionnalités

| Fonctionnalité demandée | Ce que fait l'application |
|---|---|
| **Recherche** | Livres dont la table d'indexage contient le mot. Avec plusieurs mots, les livres qui les contiennent tous. |
| **Recherche avancée** | Expression régulière (lettres, `.`, `\|`, `*`, `+`, `?`, parenthèses), sur les mots de l'index ou sur le texte intégral des livres. Le texte intégral permet de chercher plusieurs mots consécutifs, comme `white whale`. |
| **Classement** | Par pertinence (fréquence du mot et PageRank), par occurrences, ou par PageRank, closeness ou betweenness. |
| **Suggestion** | Voisins des trois premiers résultats dans le graphe de Jaccard, en commençant par ceux que les autres lecteurs ont le plus ouverts. |

L'interface, en React, fonctionne sur ordinateur et sur téléphone, et peut s'installer comme une
application. Pour chaque recherche, elle affiche le détail de l'exécution : mots de l'index
reconnus, nombre d'états de l'automate, préfiltre utilisé, temps de calcul. La fiche d'un livre
montre ses quatre indices de centralité, ses mots caractéristiques (tf-idf), les passages qui
contiennent la requête, ses voisins dans le graphe et un lecteur paginé.

## Architecture

![Architecture de l'application](docs/architecture.png)

L'idée directrice : **tout ce qui coûte cher est calculé une seule fois, hors ligne**.

- **Hors ligne.** Le pipeline (`backend/pipeline/`) télécharge les livres, construit l'index
  inversé, calcule toutes les distances de Jaccard et les centralités. Il écrit des tableaux
  numpy (`.npy`) dans `/srv/daar/data`.
- **En ligne.** Le serveur FastAPI ouvre ces tableaux en *mmap* : ses deux processus partagent les
  mêmes pages en mémoire. Il ne fait plus que des lectures, et il démarre en 0,17 s. Caddy sert
  l'application React et relaie `/api/*` vers FastAPI. SQLite enregistre les clics et le journal
  des recherches.
- **CI/CD.** Chaque push sur `main` déclenche un pipeline GitLab. Il est exécuté par un runner
  installé sur la VM : tests, construction des images Docker, redéploiement, puis vérification
  de `/api/health`.

Nous avons choisi un **monolithe modulaire** plutôt que des microservices. L'index (environ
100 Mo) doit rester dans la mémoire du processus qui répond. Le découper en services obligerait
à le dupliquer, ou à ajouter un aller-retour réseau à chaque requête.

| Couche | Technologie | Pourquoi |
|---|---|---|
| Client | React 19, TypeScript, Vite | Interface responsive, installable sur téléphone |
| Serveur | FastAPI (Python 3.12), uvicorn | Réutilise tel quel le moteur RegEx du projet 1 ; documentation OpenAPI générée |
| Calcul | numpy, scipy.sparse | Index inversé CSR et distances de Jaccard vectorisées |
| Données | Fichiers `.npy` en mmap, SQLite | Index en lecture seule partagé entre processus ; SQLite pour les clics |
| Web | Caddy | Fichiers statiques, proxy `/api`, HTTPS automatique avec un nom de domaine |
| Hébergement | AWS EC2 (Paris), Docker Compose | Une VM Ubuntu 24.04 ; t3.large pour construire, t3.small ensuite |
| CI/CD | GitLab, runner shell sur la VM | Aucune minute de calcul GitLab consommée ; images construites sur place |

## Algorithmes

### Index inversé

Un livre est découpé en mots selon `[^A-Za-z]`. Les mots sont mis en minuscules, et ceux d'une ou
deux lettres sont retirés (définition du cours). La **table d'indexage** d'un livre est l'ensemble
des couples (mot, nombre d'occurrences). L'index inversé est stocké au format CSR :
`books[ptr[t]:ptr[t+1]]` donne les livres qui contiennent le mot `t`. Une recherche coûte
O(log V) pour trouver le mot dans le vocabulaire trié, plus O(df) pour lire sa liste.

### Expressions régulières

La RegEx est compilée par la chaîne du projet 1 : arbre syntaxique, AFN avec ε-transitions
(Aho-Ullman), AFD par sous-ensembles, puis AFD minimal (Moore). Le résultat est mis en cache.

- **Sur l'index : un AFD parcouru sur un trie.** Le vocabulaire trié est un trie implicite : deux
  mots consécutifs partagent leur plus long préfixe commun, précalculé dans `vocab_lcp.npy`.
  - L'AFD ancré parcourt les mots dans l'ordre et réutilise les états déjà calculés pour ce
    préfixe.
  - Les états *vivants*, ceux depuis lesquels un état acceptant est accessible, sont calculés à
    l'avance.
  - Dès qu'un préfixe mène à un état mort, tous les mots qui commencent par ce préfixe sont
    sautés d'un coup, par dichotomie.
  - Quand l'automate n'élague rien dès la racine (`.*tion`), le test direct de chaque mot est
    plus rapide : la stratégie est choisie automatiquement.
- **Sur le texte intégral : un préfiltre littéral.** On extrait de l'arbre syntaxique un
  *facteur obligatoire*, présent dans tout mot reconnu (`on` pour `s(a|g|r)+on`).
  - `bytes.find`, implémenté en C, écarte d'abord les livres puis les lignes qui ne le
    contiennent pas.
  - L'AFD non ancré, ou KMP si le motif est un mot simple, ne tourne que sur les lignes restantes.
  - Au-delà de 20 s, la recherche s'arrête et renvoie des résultats partiels, signalés comme tels.

### Graphe de Jaccard

Pour deux tables d'indexage, où un mot absent compte 0 occurrence :

`d(D1, D2) = Σ (max(k1, k2) − min(k1, k2)) / Σ max(k1, k2)`, sommé sur l'union des mots.

- **Calcul.** Le terme `Σ min` n'est pas un produit matriciel. Pour chaque livre, numpy calcule
  donc en une seule opération le minimum avec tous les livres suivants, en se limitant aux mots
  présents dans au moins deux livres.
- **Pondération.** Avec les occurrences brutes, la formule du cours mesure surtout l'écart de
  longueur : deux livres de même style, de longueurs a < b, sont à distance 1 − a/b (corrélation
  de −0,71 avec le rapport des longueurs). Nous utilisons les **fréquences relatives** :
  corrélation de −0,22. Les mots vides sont retirés pour ce calcul.
- **Graphe.** Une arête relie deux livres si `d < θ`, avec θ = 0,647, choisi pour un degré moyen
  de 20. Ce seuil global laissait 510 livres isolés (30 %). Nous y ajoutons les **5 plus proches
  voisins** de chaque livre : plus aucun livre isolé, et toutes les arêtes du cours sont
  conservées.

### Centralités et classement

- **PageRank** : itération de la puissance (α = 0,85), 124 itérations, 36 ms.
- **Closeness et betweenness** : algorithme de Brandes en O(nm), les deux en 14 s. La closeness
  est corrigée selon Wasserman et Faust, qui redonne la formule du cours sur un graphe connexe.
- Les trois indices sont vérifiés contre networkx.
- **Pertinence** = fréquence du mot pour 10 000 mots × (1 + PageRank / PageRank max).
  - La fréquence reste le critère principal : avec les occurrences brutes, le dictionnaire
    Webster remonte en tête.
  - PageRank sert de bonus borné : il double le score au plus.
- **Test de pertinence.** Pour 19 requêtes, nous avons fixé le livre attendu (`whale` pour
  *Moby-Dick*, `darcy` pour *Pride and Prejudice*…). Notre score le place en tête 14 fois sur 19,
  le tri par occurrences 16 fois, et les centralités seules 4 fois au plus. Le rapport analyse les
  échecs (`gulliver`, `crusoe`).

Sur la bibliothèque :
- les *Œuvres complètes* de Shakespeare dominent PageRank et betweenness : elles servent de pivot
  aux livres atypiques ;
- la closeness met en tête cinq romans de Dickens ;
- le graphe repère aussi les doublons de Gutenberg : deux éditions d'*Alice* sont à distance 0,01.

## Démarrage en local

Prérequis : Python 3.12, Node.js 22.

Serveur, avec un corpus synthétique (sans réseau, quelques secondes) :

```bash
cd backend
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
python -m pipeline.synthetic --n 300
python -m pipeline.build --skip-download
uvicorn app.main:app --reload
```

L'API répond sur http://localhost:8000, avec sa documentation sur `/api/docs`. Pour construire la
vraie bibliothèque à la place du corpus synthétique (environ une heure de téléchargement) :

```bash
python -m pipeline.build --target 1700
```

Client, dans un autre terminal. Vite relaie `/api` vers le port 8000 :

```bash
cd frontend
npm install
npm run dev
```

L'application est sur http://localhost:5173.

Avec Docker, tout le projet se lance avec :

```bash
docker compose up -d --build
docker compose run --rm backend python -m pipeline.build --target 1700
docker compose restart backend
```

## Pipeline de données

| Étape | Commande | Produit (dans `DATA_DIR`) |
|---|---|---|
| Téléchargement | `python -m pipeline.download --target 1700` | `books/<id>.txt` sans en-tête ni licence Gutenberg, `books.csv` |
| Indexage | `python -m pipeline.build_index` | Vocabulaire trié, index inversé CSR, matrice livres × mots, mots caractéristiques |
| Graphe | `python -m pipeline.build_graph` | Distances `raw` et `freq`, graphe, PageRank, closeness, betweenness |
| Tout | `python -m pipeline.build --target 1700` | Les trois étapes à la suite |

Options utiles :

| Option | Effet |
|---|---|
| `build_graph --theta 0.6` | Fixe le seuil θ au lieu de viser un degré moyen |
| `build_graph --avg-degree 20` | Choisit θ pour obtenir ce degré moyen (valeur par défaut) |
| `build_graph --knn 5` | Nombre de plus proches voisins ajoutés (0 = graphe du cours seul) |
| `build_graph --reuse` | Recalcule le graphe sans recalculer les distances |
| `build_graph --weighting raw` | Pondération du cours (occurrences brutes) |
| `download --metadata-only` | Réécrit seulement les titres et auteurs depuis le catalogue |

## API REST

| Méthode | Route | Rôle |
|---|---|---|
| GET | `/api/search?q=whale&sort=relevance` | Recherche par mot-clef |
| GET | `/api/regex?q=wom(a\|e)n&scope=index&match=word` | Recherche par RegEx (`scope=content` pour le texte intégral) |
| GET | `/api/books/top?by=pagerank` | Livres les plus centraux |
| GET | `/api/books/popular` | Livres les plus ouverts |
| GET | `/api/books/{id}` | Fiche d'un livre |
| POST | `/api/books/{id}/click` | Enregistre l'ouverture d'un livre |
| GET | `/api/books/{id}/neighbors` | Voisins dans le graphe de Jaccard |
| GET | `/api/books/{id}/graph` | Sous-graphe autour du livre |
| GET | `/api/books/{id}/text` | Texte du livre, par pages de lignes |
| GET | `/api/books/{id}/excerpts?q=whale` | Passages qui contiennent la requête |
| GET | `/api/stats` | Statistiques de l'index et du graphe |
| GET | `/api/health` | État du serveur |

Tris disponibles : `relevance`, `occurrences`, `pagerank`, `closeness`, `betweenness`.

## Tests et mesures

```bash
cd backend
python -m pytest -q
```

Les 127 tests vérifient :
- la RegEx sur l'index, avec les trois stratégies (trie, test direct, choix automatique), dans
  les deux modes, contre le module `re` ;
- que le préfiltre ne perd aucun résultat ;
- le calcul matriciel de Jaccard contre la formule directe ;
- les centralités contre networkx ;
- l'API de bout en bout sur un corpus synthétique ;
- le téléchargement, avec un serveur Gutenberg simulé (pages *harvest*, archives, erreurs 503).

Les benchmarks produisent les CSV et les figures du rapport. Avec `--url`, ils mesurent aussi la
montée en charge et le test de pertinence sur le serveur indiqué :

```bash
python -m bench.benchmark all --url http://localhost:8000
cd ../report
python3 figures/make_figures.py ../backend/bench/results
pdflatex rapport.tex
pdflatex rapport.tex
```

Expériences disponibles : `queries`, `trie`, `prefilter`, `scaling`, `weighting`, `corpus`, et
avec `--url` : `load` et `relevance`.

## Déploiement

La production tourne sur une VM AWS EC2 à Paris. Elle est gérée depuis AWS CloudShell par un seul
script, [deploy/aws_daar.sh](deploy/aws_daar.sh) :

| Commande | Effet |
|---|---|
| `bash aws_daar.sh` | Crée ou retrouve la VM, installe Docker et le runner, déploie, construit la bibliothèque |
| `bash aws_daar.sh status` | État de la VM et de la construction |
| `bash aws_daar.sh diag` | Teste l'accès à Gutenberg et aux miroirs depuis la VM |
| `bash aws_daar.sh graph` | Recalcule le graphe et les centralités sans retélécharger |
| `bash aws_daar.sh gitlab` | Enregistre le runner GitLab sur la VM et pousse le code (`--force` remplace l'historique) |
| `bash aws_daar.sh bench` | Lance les benchmarks sur la VM et rapatrie les résultats |
| `bash aws_daar.sh shrink` | Passe la VM en t3.small une fois la bibliothèque construite |
| `bash aws_daar.sh destroy` | Supprime toutes les ressources AWS du projet |

Le pipeline GitLab ([.gitlab-ci.yml](.gitlab-ci.yml)) comporte quatre étapes :

1. `test` : pytest et compilation TypeScript, dans des conteneurs ;
2. `build` : construction des images Docker ;
3. `deploy` : `docker compose up -d`, puis contrôle de `/api/health` ;
4. `data` : reconstruction complète de la bibliothèque, à lancer à la main.

Les données restent dans `/srv/daar/data`, hors du dépôt : un déploiement ne les recalcule pas. Le
détail, y compris l'installation sur une autre VM, est dans [deploy/DEPLOY.md](deploy/DEPLOY.md).

## Organisation du dépôt

```
backend/
  app/
    regex_engine/     automates du projet 1 : parseur, AFN, AFD, minimisation, KMP
    regex_search.py   RegEx sur l'index (AFD × trie) et sur le texte (préfiltre)
    engine.py         chargement de l'index, recherche, classement, suggestions
    store.py          SQLite : clics et journal des recherches
    main.py           API REST
  pipeline/           téléchargement, indexage, Jaccard, centralités, corpus synthétique
  tests/              tests pytest
  bench/              benchmarks
frontend/
  src/                application React (pages, composants, client de l'API)
  Caddyfile           serveur web et proxy
deploy/               script AWS, installation de la VM, guide de déploiement
docs/                 schéma d'architecture (source TikZ, PDF et PNG)
report/               rapport LaTeX, figures, tableaux et données des mesures
docker-compose.yml    services backend et web
.gitlab-ci.yml        pipeline test, build, deploy, data
```

## Provenance des données

Les livres viennent de Project Gutenberg, dans le respect de sa
[politique d'accès des robots](https://www.gutenberg.org/policy/robot_access.html) : le site web
est réservé aux humains.

- **Accès.** Le pipeline passe par l'interface `/robot/harvest` ou par un miroir officiel, avec
  2 s entre deux requêtes. Pendant la construction, le site principal était en maintenance : le
  pipeline a basculé automatiquement sur le miroir `gutenberg.pglaf.org`.
- **Sélection.** Seuls les livres en anglais sont gardés, puisque l'index ne connaît que
  `[A-Za-z]`, et seulement s'ils comptent au moins 10 000 mots.
- **Métadonnées.** Le titre, l'auteur et les sujets viennent du catalogue `pg_catalog.csv`.
  L'en-tête du fichier sert de secours, car les textes anciens n'ont pas toujours de ligne
  `Title:`.

Les livres ne sont pas versionnés : le pipeline les retélécharge.
