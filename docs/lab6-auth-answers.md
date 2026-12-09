# Lab 6 — Part II : conteneurisation du service Auth (Youssef)

Service : `services/auth` · port **8081** · fichiers : [`Dockerfile`](../services/auth/Dockerfile), [`.dockerignore`](../services/auth/.dockerignore)

## Q4 — Environnement d'exécution

**a. Langage, version, dépendances**
- Langage : **Python 3.12**, la même version que notre `.venv` de développement.
- Dépendances ([`requirements.txt`](../services/auth/requirements.txt)) :
  - `fastapi` : API REST ;
  - `uvicorn[standard]` : serveur ASGI ;
  - `pydantic` : validation des données ;
  - `bcrypt>=4.0` : hachage des mots de passe.
- Base de données : **SQLite**, intégrée à Python (`sqlite3`). Il n'y a donc pas de serveur de base de données à installer.
- Aucune dépendance système : `bcrypt` est installé depuis une *wheel* précompilée, sans compilateur C.

**b. Image de base : `python:3.12-slim`**
- **Compatibilité** : la même version de Python qu'en développement, ce qui évite les différences de comportement. L'image est basée sur Debian (glibc), donc les *wheels* précompilées de `bcrypt` (`manylinux`) s'installent directement.
- **Taille** : `slim` retire les compilateurs, la documentation et les outils inutiles en exécution. Elle est beaucoup plus légère que `python:3.12` (environ 1 Go). Notre image finale fait **236 Mo**, dont 45,6 Mo de dépendances.
- **Pourquoi pas `alpine`** : Alpine utilise musl au lieu de glibc. Les *wheels* `manylinux` ne s'y installent pas toujours, ce qui oblige à compiler `bcrypt` (et donc à ajouter gcc et Rust). Le gain de taille est faible, et l'image devient plus fragile.

**c.**
```dockerfile
FROM python:3.12-slim
```

## Q5 — Fichiers de l'application

**a. Fichiers nécessaires à l'exécution**
- Code : `main.py`, `routes.py`, `auth_service.py`, `schemas.py`, `database.py`.
- Dépendances : `requirements.txt`.
- Création de la base : `db/schema.sql` (table `users`) et `db/seed.sql` (compte démo, mot de passe déjà haché en bcrypt).

**b. Exclusions : [`.dockerignore`](../services/auth/.dockerignore)**

| Exclu | Pourquoi |
|---|---|
| `.venv/`, `venv/` | Environnement virtuel Windows : binaires inutilisables sous Linux, et très lourd. Les dépendances sont réinstallées dans l'image. |
| `__pycache__/`, `*.pyc`, `.pytest_cache/`, `.coverage` | Fichiers générés, propres à la machine. Ils invalideraient le cache Docker sans rien apporter. |
| `tests/`, `postman/`, `evidence/` | Utiles au développement, pas à l'exécution. Ils alourdiraient l'image et augmenteraient la surface d'attaque. |
| `db/*.db`, `db/*.db-journal` | Notre base **locale** contient des comptes de test et des hachés de mots de passe : elle ne doit pas être livrée dans une image publique. Le conteneur crée sa propre base à partir de `schema.sql` et `seed.sql`. |
| `.env`, `.git/` | Secrets éventuels et historique Git : jamais dans une image. |

> **Correction faite pour ce lab.** Jusqu'ici, Auth supposait que `db/auth.db` existait déjà. Il ne créait jamais sa table. Avec ce `.dockerignore`, un conteneur neuf répondait donc **500** à `login` et `register`. [`database.py`](../services/auth/database.py) contient maintenant `initialize_database()`, appelée au démarrage. Elle crée la table `users` si elle manque, et le compte démo si la table est vide. Une base existante n'est pas modifiée. Deux tests couvrent ce cas : base neuve, et redémarrage sans doublon.

**c.**
```dockerfile
WORKDIR /app
```

## Q6 — Dépendances et cache

**a.**
```bash
pip install --no-cache-dir -r requirements.txt
```
`--no-cache-dir` évite de garder le cache de pip dans l'image.

**b. Avant de copier le code.** Docker construit l'image couche par couche, et réutilise une couche tant que ses entrées ne changent pas. Si on copie d'abord **seulement** `requirements.txt` puis qu'on lance `pip install`, cette couche (45,6 Mo, la plus longue à construire) reste **en cache** tant que les dépendances ne changent pas. Modifier `routes.py` ne reconstruit alors que la petite couche `COPY . .` (82 ko). Avec `COPY . .` avant `pip install`, chaque modification du code relancerait toute l'installation.

**c.**
```dockerfile
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
```

## Q7 — Exécution

**a.**
```dockerfile
EXPOSE 8081
```

**b.**
```dockerfile
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8081"]
```
- `--host 0.0.0.0` est indispensable. Avec `127.0.0.1`, le service n'écouterait que dans le conteneur lui-même, et rien ne pourrait l'atteindre de l'extérieur.
- La forme JSON (*exec form*) fait d'uvicorn le processus principal : il reçoit directement le signal d'arrêt de `docker stop`.

**c. Non.** `EXPOSE` ne fait que **documenter** le port : il ne publie rien. Pour accéder au service depuis la machine hôte, il faut publier le port avec `docker run -p 8081:8081` (ou `ports:` dans Compose). À l'intérieur du réseau Compose, les autres conteneurs atteignent Auth par `http://auth:8081` sans publication.

## Q8 — Optimisation

**a.** Non. Python est interprété, et `bcrypt` arrive en *wheel* précompilée : il n'y a pas de phase de compilation.

**b.** Non, un build multi-stage ne réduirait presque rien. Il sert à garder les outils de build (compilateur, SDK) dans une étape intermédiaire et à ne copier que le résultat. Ici, il n'y a pas d'outil de build : l'étape finale contiendrait exactement les mêmes couches (Python + dépendances + code). L'image est déjà réduite par `-slim`, `--no-cache-dir` et le `.dockerignore`. Nous gardons donc un Dockerfile à une seule étape, plus simple.

## Q9 — Build et validation

**a.** Depuis `services/auth` :
```bash
docker build -t msoa/auth-service:1.0 .
```

**b.**
```bash
docker run -d --name auth -p 8081:8081 -v auth-data:/app/db msoa/auth-service:1.0
```
Le volume `auth-data` garde la base des utilisateurs quand le conteneur est supprimé (voir Q12).

**c. Tests sur le conteneur** (09/12/2026, Docker 29.7.2, image `msoa/auth-service:1.0`, 236 Mo, conteneur publié sur le port 18081 de l'hôte) :

| Requête | Résultat |
|---|---|
| `GET /` | **200** `{"service":"Auth Service","status":"UP","port":8081}` |
| `POST /api/auth/register` | **201** utilisateur créé |
| `POST /api/auth/register` (même e-mail) | **409** `Email already registered.` |
| `POST /api/auth/login` (compte démo) | **200** `user` + `token` |
| `POST /api/auth/login` (mauvais mot de passe) | **401** `Invalid email or password.` |
| `GET /api/auth/me` avec `Authorization: Bearer <token>` | **200** compte démo |
| `POST /api/auth/logout` | **200** `{"success":true}` |
| `GET /api/auth/me` après logout | **401** `Session expired or invalid token.` |
| **Conteneur supprimé puis recréé avec le même volume** → login de l'utilisateur créé plus haut | **200** : les données ont survécu |

Dans le conteneur, `/app` ne contient ni `.venv`, ni `tests/`, ni base locale. `db/auth.db` y est **créé au démarrage**.

Tests automatisés du service : `python -m pytest -q tests` → **16 passed**.

## Q10a — Publication sur Docker Hub

Image publiée : **[`youssefelalem/auth-service:1.0`](https://hub.docker.com/r/youssefelalem/auth-service)**, publique, donc accessible à toute l'équipe sans invitation. Le nom suit le format *utilisateur Docker Hub / service : version*.

```bash
docker login                                                   # fait par Youssef
docker tag msoa/auth-service:1.0 youssefelalem/auth-service:1.0
docker push youssefelalem/auth-service:1.0
```

Résultat du push : `1.0: digest: sha256:9f63920332a86f09d9485657c897ba55a6a70d701fa78226b313c53bb3b410c8`. Docker Hub indique 56 Mo compressés (236 Mo une fois décompressée).

**Vérification du `docker pull`**, faite comme le ferait un coéquipier :
1. suppression de l'image locale ;
2. `docker pull youssefelalem/auth-service:1.0` ;
3. `docker run -p 18081:8081 youssefelalem/auth-service:1.0`, puis login du compte démo → **200**.

Pour Compose, `.env.example` contient maintenant `AUTH_IMAGE=youssefelalem/auth-service:1.0`. Il reste à faire un `docker pull` depuis la machine d'un autre membre, pour la capture d'équipe (Q13c).
