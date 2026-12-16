# Lab 6 — Conteneurisation du service Payments (Taha)

Service : `services/payments` · port **8085** · fichiers : [`Dockerfile`](../services/payments/Dockerfile), [`.dockerignore`](../services/payments/.dockerignore)

## Q4 — Environnement d'exécution

**a. Langage, version, dépendances**

- Langage : **Python 3.12**.
- Dépendances ([`requirements.txt`](../services/payments/requirements.txt)) :
  - `fastapi`, `uvicorn`, `pydantic` : API REST, serveur ASGI, validation ;
  - `httpx` : appels HTTP vers Orders ;
  - `pika` : message `ShipmentRequested` vers RabbitMQ ;
  - `confluent-kafka` : événement `PaymentCompleted` vers Kafka ;
  - `pytest` : utile seulement pour les tests.
- Base de données : **SQLite**, incluse dans Python (`sqlite3`).
- Services externes : **Orders** est nécessaire pour payer (sinon 503). RabbitMQ et Kafka ne bloquent pas le paiement : s'ils sont arrêtés, il réussit quand même et l'échec est écrit dans les logs.

**b. Image de base : `python:3.12-slim`**

- **Compatibilité** : basée sur Debian (glibc), donc la *wheel* Linux précompilée de `confluent-kafka` s'installe sans compilateur. Avec Alpine (musl), il faudrait peut-être compiler `librdkafka`.
- **Taille** : beaucoup plus légère que `python:3.12`, qui contient les outils de compilation. Notre image finale fait **249 Mo** sur disque (59,8 Mo compressés).

**c.**

```dockerfile
FROM python:3.12-slim
```

## Q5 — Fichiers de l'application

**a. Fichiers nécessaires**

`main.py`, `payments_service.py`, `schemas.py`, `database.py`, `messaging.py` (RabbitMQ), `events.py` (Kafka) et `requirements.txt`. Au démarrage, `initialize_database()` crée la table `payments` si elle n'existe pas. La base d'un nouveau conteneur est donc vide : `seed.sql` n'est pas chargé.

**b. Exclusions (`.dockerignore`)**

| Exclu | Pourquoi |
|---|---|
| `.venv/`, `venv/` | Binaires Windows inutilisables sous Linux, et très lourds. |
| `__pycache__/`, `*.pyc`, `.pytest_cache/`, `.coverage`, `htmlcov/` | Fichiers générés, qui invalident le cache Docker pour rien. |
| `tests/`, `postman/`, `evidence/` | Inutiles à l'exécution. |
| `db/*.db`, `db/*.db-journal` | Les paiements locaux ne doivent pas être publiés dans une image publique. |
| `.env`, `.git/` | Secrets éventuels et historique Git. |

**c.**

```dockerfile
WORKDIR /app
```

## Q6 — Dépendances et cache

**a.** `pip install --no-cache-dir --retries 10 --timeout 60 -r requirements.txt` (les options `--retries` et `--timeout` servent aux connexions lentes).

**b. Avant le code.** Docker réutilise une couche tant que ses entrées n'ont pas changé. Ici `pip install` a pris **plus de 5 minutes**. En copiant d'abord `requirements.txt` seul, modifier le code ne refait que `COPY . .` (moins d'une seconde).

**c.**

```dockerfile
COPY requirements.txt .
RUN pip install --no-cache-dir --retries 10 --timeout 60 -r requirements.txt
COPY . .
```

## Q7 — Exécution

**a.** `EXPOSE 8085`

**b.**

```dockerfile
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8085"]
```

`0.0.0.0` est indispensable : avec `127.0.0.1`, le service ne serait joignable que depuis son propre conteneur. La forme JSON fait d'uvicorn le processus principal, qui reçoit donc le signal de `docker stop`.

**c. Non.** `EXPOSE` documente le port sans le publier. Il faut `-p 8085:8085` (ou `ports:` dans Compose). Les autres conteneurs du même réseau utilisent directement `http://payments:8085`.

## Q8 — Optimisation

**a. Non** : Python est interprété et les dépendances arrivent en *wheels* précompilées.

**b. Non** : un multi-stage sert à laisser les outils de compilation hors de l'image finale. Ici il n'y en a pas, donc le gain serait presque nul. On garde une seule étape.

## Q9 — Build et validation

**a.** Depuis la racine du projet :

```bash
docker build -t payments-service:1.0 services/payments
```

**b.**

```bash
docker run -d --name payments -p 8085:8085 -v payments-data:/app/db payments-service:1.0
```

Pour pouvoir payer, le conteneur doit aussi être sur le réseau d'Orders, avec `ORDERS_URL=http://orders:8084` : c'est ce que fait `compose.yaml`.

**c. Tests** (10/12/2026, Docker 29.1.3, port hôte 18095). Sortie complète : [`runtime.txt`](lab6-evidence/payments/runtime.txt).

| Test | Résultat |
|---|---|
| `GET /`, `GET /health`, `GET /api/payments` | **200** |
| `GET /api/payments/order/none` | **404** |
| `POST /api/payments` avec un corps vide | **400** |
| `POST /api/payments`, Orders arrêté | **503** |
| `POST /api/payments`, commande `PENDING_PAYMENT` | **201** |
| Même paiement une deuxième fois | **409** |
| Commande inexistante | **404** |
| Orders après paiement | commande `PAID` |
| Kafka | `PaymentCompleted` reçu |
| RabbitMQ → Shipping | expédition créée (`PREPARING`) |
| Conteneur supprimé puis recréé avec le même volume | paiement toujours présent (**200**) |

Les tests utilisent les vrais conteneurs Orders, Shipping, RabbitMQ et Kafka sur un réseau temporaire. La commande de test a été insérée directement dans la base temporaire d'Orders : le passage par le gateway, Catalog et Inventory n'est pas couvert ici.

Tests automatisés : **30 passed**.

## Q10a — Publication

```bash
docker login
docker tag payments-service:1.0 tahakachmar/payments-service:1.0
docker push tahakachmar/payments-service:1.0
```

Image publiée dans un dépôt **public** : [`tahakachmar/payments-service:1.0`](https://hub.docker.com/r/tahakachmar/payments-service). Le manifeste est lisible sans compte, avec le même digest que le push (voir [`publication.txt`](lab6-evidence/payments/publication.txt)).

Un coéquipier peut vérifier avec :

```bash
docker pull tahakachmar/payments-service:1.0
```

Dans `.env` : `PAYMENTS_IMAGE=tahakachmar/payments-service:1.0`.
