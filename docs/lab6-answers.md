# Lab 6 — Containerization of Microservices (réponses de l'équipe)

| Partie | Responsable | Statut |
|---|---|---|
| Part I — Analyse (Q1–Q3) | à répartir | À compléter |
| Part II — Dockerfile de chaque service (Q4–Q9) | chaque membre, pour son service | Dockerfiles présents ; réponses : voir ci-dessous |
| Part III — Docker Hub + Compose (Q10–Q13) | Douae (leader) + chaque membre pour `docker push` | Compose prêt et testé ; images publiées (voir `.env.example`) |

## Part II — un Dockerfile par service

Tous les services sont en **Python 3.12 + FastAPI/uvicorn**, donc les Dockerfiles suivent le même modèle :

```dockerfile
FROM python:3.12-slim                 # Q4c : même version que notre .venv, image Debian légère
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app                          # Q5c
COPY requirements.txt .               # Q6b/c : dépendances AVANT le code -> couche en cache
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE <port>                         # Q7a
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "<port>"]   # Q7b
```

| Service | Dossier | Port (EXPOSE) | Réponses détaillées |
|---|---|---|---|
| auth | `services/auth` | 8081 | Youssef ([`lab6-auth-answers.md`](lab6-auth-answers.md)) |
| catalog | `services/catalog` | 8082 | À compléter par le responsable |
| inventory | `services/inventory` | 8083 + 50051 (gRPC) | Amal (`docs/lab6-inventory-answers.md`, PR #31) |
| orders | `services/orders` | 8084 | À compléter par le responsable |
| payments | `services/payments` | 8085 | Taha ([`lab6-payments-answers.md`](../services/payments/docs/lab6-payments-answers.md)) · [`tahakachmar/payments-service:1.0`](https://hub.docker.com/r/tahakachmar/payments-service) |
| shipping | `services/shipping` | 8086 | Imane ([`lab6-shipping-answers.md`](lab6-shipping-answers.md)) · [`imaneibnchakroune9/shipping-service:1.0`](https://hub.docker.com/r/imaneibnchakroune9/shipping-service) · publication et téléchargement public vérifiés |
| analytics | `services/analytics` | 8087 | À compléter par le responsable |
| api-gateway | `services/api-gateway` | 8080 | À compléter par le responsable |

Points communs, utiles pour toutes les réponses :

- **Q5b `.dockerignore`** : chaque service exclut `.venv/` (binaires Windows, inutiles et lourds dans une image Linux), les caches Python, `tests/`, `postman/` et les fichiers `db/*.db` (le conteneur recrée sa base à partir de `db/schema.sql` + `db/seed.sql`).
- **Q7c** : non. `EXPOSE` documente seulement le port. Pour y accéder depuis l'hôte, il faut le publier avec `-p hôte:conteneur` (ou `ports:` dans Compose).
- **Q8** : pas de phase de compilation (Python interprété, wheels précompilés) donc un multi-stage build ne réduirait presque rien. `python:3.12-slim` + `--no-cache-dir` + `.dockerignore` suffisent.
- **Q9a/b** (exemple catalog) :
  ```bash
  docker build -t catalog-service:1.0 services/catalog
  docker run -d --name catalog -p 8082:8082 catalog-service:1.0
  curl http://localhost:8082/products
  ```

## Part III — Déploiement avec Docker Compose (Douae)

### Q10a — Publication

Chaque membre publie **son** image :

```bash
docker login
docker build -t <dockerhub-user>/<service>-service:1.0 services/<service>
docker push <dockerhub-user>/<service>-service:1.0
# un autre membre vérifie :
docker pull <dockerhub-user>/<service>-service:1.0
```

Le dépôt Docker Hub doit être **public** pour que les coéquipiers puissent faire `docker pull`.

### Q10b — Services et `compose.yaml`

`compose.yaml` (à la racine) contient :

- **Infrastructure** : `rabbitmq` (Lab 4, payments → shipping), `kafka` + `kafka-init` (topic `ecommerce-events`) + `kafka-ui`.
- **Microservices** : auth, catalog, inventory, orders, payments, shipping, analytics.
- **Point d'entrée** : `api-gateway`, plus `registrar`, un job ponctuel qui enregistre chaque service dans le registre du gateway (Lab 5, Problem 2).

Chaque microservice utilise `image:` (pas `build:`) ; les noms d'images viennent du fichier `.env` (modèle : `.env.example`). Le fichier `compose.build.yaml` sert seulement à construire les images localement à partir du code.

### Q11a — Réseau

Non : dans un conteneur, `localhost` désigne le conteneur lui-même. Compose crée un réseau commun où chaque service est joignable par **son nom** (DNS Docker). Nos services lisaient déjà leurs adresses dans des variables d'environnement ; Compose leur donne les adresses des conteneurs :

| Variable | Valeur dans Compose |
|---|---|
| `CATALOG_URL`, `INVENTORY_URL` (orders) | `http://catalog:8082`, `http://inventory:8083` |
| `INVENTORY_GRPC_ADDR` (orders) | `inventory:50051` |
| `ORDERS_URL` (payments, shipping) | `http://orders:8084` |
| `KAFKA_BOOTSTRAP_SERVERS` | `kafka:19092` (listener interne) |
| `RABBITMQ_URL` | `amqp://guest:guest@rabbitmq:5672/%2F` |
| registre du gateway | `catalog-service → http://catalog:8082`, etc. |

### Q11b — Ports publiés

- **8080 (gateway)** : obligatoire, c'est l'unique point d'entrée du frontend.
- 8081–8087 : gardés pour le débogage et la comparaison « direct vs gateway » du Lab 5.
- 15672 (RabbitMQ UI) et 8090 (Kafka UI) : outils d'observation ; 5672/9092 pour pouvoir lancer un service hors Docker.
- **50051 (gRPC) n'est pas publié** : seul orders l'utilise, à l'intérieur du réseau.

### Q12 — Persistance

Les bases SQLite (une par service, *database per service*) et les données RabbitMQ doivent survivre à la suppression des conteneurs. Chaque service monte un **volume nommé** sur `/app/db` (`auth-data`, `catalog-data`, …, `rabbitmq-data`). Au premier démarrage Docker copie `schema.sql` + `seed.sql` de l'image dans le volume. Kafka n'a pas de volume : comme au Lab 4, c'est un flux d'événements avec rétention de 7 jours, pas des données métier.

### Q13 — Déploiement

```bash
docker compose config                    # a. valider la configuration
docker compose up -d --pull missing      # b. récupérer les images manquantes + tout lancer
docker compose ps                        # c. vérifier
```

Résultats des tests : voir `docs/lab6-evidence/compose-test.md`.
