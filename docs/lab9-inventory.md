# Lab 9 — Résilience et sécurité : microservice Inventory

## 1. Autoscaling

**Q1a. HPA, VPA ou les deux ? → HPA seul.**
Le pic (vente flash) est temporaire et Inventory est sans état (le stock est dans PostgreSQL) : ajouter des Pods augmente la capacité sans coupure. VPA redimensionne les Pods, souvent en les recréant, et ne doit pas piloter le CPU en même temps que le HPA (les deux se contrediraient). Limites : PostgreSQL reste un point de contention, et la connexion gRPC d'Orders, longue durée, reste sur un seul Pod derrière un Service ClusterIP (le HPA répartit bien le trafic REST, pas ce trafic gRPC).

**Q1b. Utilisation CPU moyenne (request = 200m)**
- Période normale : 40m / 200m = **20 %**
- Vente flash : 180m / 200m = **90 %**

**Q1c. Réplicas désirés** : `ceil(réplicas actuels × utilisation actuelle / cible)`
- Normal : ceil(3 × 20 / 70) = ceil(0,86) = **1**
- Flash : ceil(3 × 90 / 70) = ceil(3,86) = **4** (entre min 1 et max 6)

**Q2.** `k8s/deployment.yaml` : 3 réplicas, request CPU 200m. `k8s/hpa.yaml` : min 1, max 6, cible 70 %. Charge : `lab9/load.py`. La charge totale visée est d'environ 3 × 40m = 120m en période normale et 3 × 180m = 540m en vente flash. Sur la machine de test (Docker Desktop), cela correspond à environ 3 et 15 requêtes/s.

**Q3. Observations**

| Scénario | CPU observé | Réplicas observés | Réplicas théoriques |
|---|---|---|---|
| Normal (3 req/s) | 39 % (79m sur 1 Pod) | 1 | 1 |
| Flash (15 req/s) | 168 % avec 1 Pod, puis 65 % avec 4 Pods (523m au total) | 1 → 3 → 4 | 4 |

Le HPA aboutit au nombre de réplicas calculé. Le test flash est parti d'un seul Pod, car le HPA avait déjà réduit le déploiement au repos : avec 1 Pod l'utilisation monte à 168 %, puis retombe sous la cible de 70 % avec 4 Pods. La répartition entre les Pods n'est pas parfaitement égale (30m à 217m), car certains venaient de démarrer. Après la charge, le déploiement revient à 1 Pod.

## 2. JWT

**Q4a. Endpoints**

| Endpoint | Accès | Pourquoi |
|---|---|---|
| `GET /` | public | sondes Kubernetes |
| `GET /api/inventory/{id}` | public | page produits, visible sans connexion |
| `POST /api/inventory/check` | public | lecture seule, ne modifie rien |
| `GET /api/inventory` | ADMIN ou scope `inventory:read` | vue complète du stock |
| `PUT /api/inventory/{id}` | ADMIN ou scope `inventory:update` | modification du stock |
| `POST /api/inventory/reserve`, `/release` | ADMIN | en fonctionnement normal, c'est Orders qui réserve (gRPC, mTLS) |

**Q4b. Claims et validation** (contrat du service Auth)
Claims : `iss` = auth-service, `aud` = msoa-api, `sub`, `iat`, `exp`, `jti`, puis `role` (utilisateur, 30 min) ou `scope` (client partenaire, 15 min).
Inventory vérifie : la signature RS256 avec la clé publique (algorithme fixé dans le code), `iss`, `aud`, `exp` (tolérance 10 s), la présence des claims obligatoires, puis le rôle ou le scope.

**Q4c. Où valider ?** Dans le service lui-même (`security.py`). Un appel direct sur le port 8083 contourne la Gateway : la validation ne doit donc pas dépendre d'elle. La Gateway transmet l'en-tête `Authorization`. Sans clé publique configurée, l'accès protégé est refusé (503).

**Q6.** Inventory valide lui-même chaque token ; il n'appelle pas Auth à chaque requête.

**Q7. Résultats** (`lab9/verify.py`)

| Cas | Code | Explication |
|---|---|---|
| Sans token | 401 | appelant non authentifié |
| Token expiré ou signature invalide | 401 | token rejeté |
| Token valide, rôle CUSTOMER | 403 | authentifié mais non autorisé |
| Token valide, rôle ADMIN | 200 | autorisé |

Testé aussi avec de vrais tokens émis par le service Auth : client partenaire → 200, utilisateur CUSTOMER → 403.

## 3. mTLS

**Q8a.** Orders → Inventory (gRPC, port 50051) : `ReserveStock` et `ReleaseStock` modifient le stock. Le trafic REST interne et la connexion à PostgreSQL seraient aussi à protéger en production.

**Q8b.** Une autorité de certification interne signe un certificat serveur (`CN=inventory`, SAN DNS) et un certificat par client (`CN=orders`). Durée : 90 jours. Les clés privées sont dans des Secrets Kubernetes, jamais dans Git ni dans l'image. Inventory exige un certificat client signé par la CA **et** un CN autorisé (`GRPC_ALLOWED_CLIENTS`, par défaut `orders`).

**Q9.** Implémenté côté serveur dans `grpc_server.py`. Côté client (Orders) : voir `lab9/orders_client.md`.

**Q10. Résultats**

| Client | Résultat | Explication |
|---|---|---|
| Certificat `orders` de la CA | OK | identité valide et autorisée |
| Aucun certificat | UNAVAILABLE | la négociation TLS échoue |
| Certificat d'une CA inconnue | UNAVAILABLE | la négociation TLS échoue |
| Certificat `shipping` de la CA | PERMISSION_DENIED | identité valide mais non autorisée |

## 4. OAuth 2.0 : système tiers de gestion des stocks

**Q11.** Client : le logiciel du partenaire. Propriétaire de la ressource : l'entreprise e-commerce. Ressource : le stock (`GET /api/inventory`, `GET/PUT /api/inventory/{id}`). Scopes : `inventory:read` (consulter), `inventory:update` (modifier). Restrictions : pas de réservation ni de libération, aucun accès aux commandes ou aux paiements, token de 15 minutes, secret conservé côté serveur chez le partenaire.

**Q12. Flux Client Credentials** (communication machine à machine, sans utilisateur) :
1. Le partenaire envoie `client_id` et `client_secret` à `POST /api/auth/oauth/token` (grant `client_credentials`).
2. Auth renvoie un access token contenant les scopes accordés.
3. Le partenaire appelle Inventory avec `Authorization: Bearer <token>`.
4. Inventory valide le token puis le scope.

| Test | Code |
|---|---|
| scope read → consulter | 200 |
| scope read → modifier | 403 |
| scope update → modifier | 200 |
| partenaire → réserver | 403 |
| scope d'un autre partenaire (`payments:read`) | 403 |

## Commandes (PowerShell, dans le dossier d'Inventory)

### Tests, JWT, mTLS (Docker)

```powershell
docker build -t amalguerdani/inventory-service:lab9 .
docker network create lab9
docker run -d --name pg9 --network lab9 -e POSTGRES_USER=u -e POSTGRES_PASSWORD=p -e POSTGRES_DB=inventory_db postgres:16
Start-Sleep 10
docker exec pg9 createdb -U u inventory_test_db

# tests automatiques
docker run --rm --network lab9 -v "${PWD}:/app" -e DATABASE_URL=postgresql://u:p@pg9/inventory_db amalguerdani/inventory-service:lab9 python -m pytest -q -p no:cacheprovider

# clés et certificats de test (dossier secrets/)
docker run --rm -v "${PWD}:/app" amalguerdani/inventory-service:lab9 python lab9/make_secrets.py

# Inventory sécurisé, puis vérification Q7, Q10, Q12
docker run -d --name inv9 --network lab9 -p 8083:8083 -p 50051:50051 -v "${PWD}/secrets:/app/secrets" -v "${PWD}/lab9:/app/lab9" -e DATABASE_URL=postgresql://u:p@pg9/inventory_db -e JWT_PUBLIC_KEY_FILE=secrets/jwt/public.pem -e GRPC_TLS_DIR=secrets/server amalguerdani/inventory-service:lab9
Start-Sleep 5
docker exec inv9 python lab9/verify.py
```

### Kubernetes (HPA)

```powershell
docker push amalguerdani/inventory-service:lab9
kubectl create configmap jwt-public-key --from-file=public.pem=secrets/jwt/public.pem
kubectl create secret generic inventory-tls --from-file=secrets/server
kubectl get secret inventory-db   # doit exister (Lab 8)
kubectl apply -f k8s/postgres.yaml -f k8s/deployment.yaml -f k8s/service.yaml -f k8s/nginx/nginx-configmap.yaml -f k8s/nginx/nginx-deployment.yaml -f k8s/nginx/nginx-service.yaml -f k8s/hpa.yaml
kubectl rollout status deployment/inventory-deployment

# terminal 2 : observation
kubectl get hpa inventory -w
# terminal 3
kubectl top pods -l app=inventory
kubectl describe hpa inventory

# terminal 1 : charge normale puis vente flash (attendre le retour à 1 Pod entre les deux)
docker run --rm -v "${PWD}/lab9:/app/lab9" amalguerdani/inventory-service:lab9 python lab9/load.py --url http://host.docker.internal:30083 --rate 3 --seconds 180
docker run --rm -v "${PWD}/lab9:/app/lab9" amalguerdani/inventory-service:lab9 python lab9/load.py --url http://host.docker.internal:30083 --rate 15 --seconds 180
```

## Intégration avec l'équipe
- Utiliser la clé publique du service Auth (ConfigMap `jwt-public-key`), pas celle de test.
- Les certificats d'Inventory et d'Orders doivent venir de la même autorité.
- Orders doit appliquer `lab9/orders_client.md` **avant** le déploiement avec `GRPC_TLS_DIR`.
