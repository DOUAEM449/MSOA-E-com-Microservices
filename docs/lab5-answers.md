# Lab 5 · API Gateway & Service Discovery · Réponses

Équipe : Douae (leader), Youssef, Taha, Imane, Amal, Salma.
Chacun complète **uniquement sa section** (ne pas modifier celles des autres, pour éviter les conflits).

| Partie | Responsable | Statut |
|---|---|---|
| P1 Part I · Q1, Q2, Q3 | Youssef | à faire |
| P1 Q4, 5a, 5b | Douae | ✅ fait |
| P1 5c (transparence HTTP) | Youssef | à faire |
| P1 5d (frontend) | Taha | à faire |
| P1 5e (vérification direct vs gateway) | Youssef + Taha | à faire |
| P2 Part I · Q1 | Imane | à faire |
| P2 Part I · Q2, Q3 | Amal | à faire |
| P2 Part II · 4a–4d (registry) | Imane | à faire |
| P2 Part III · 5a–5e (discovery dynamique) | Amal | à faire |
| P2 Q6 | Douae | ✅ fait |
| P3 a–d (Analytics + interception) | Salma | à faire |
| P3 e (accès desktop uniquement) | Imane | à faire |
| P3 f (vérification Edge) | Taha | à faire |

---

## Problem 1 · Too Many Entry Points

### PART I · Analyse

#### Q1. Communication directe vs intermédiaire commun (Youssef)

_À compléter._

#### Q2. L'intermédiaire doit-il porter la logique métier ? (Youssef)

_À compléter._

#### Q3. Pattern architectural retenu (Youssef)

_À compléter._

### PART II · Implémentation

#### Q4. Mise en place de la solution retenue (Douae)

La solution retenue en Part I est le pattern **API Gateway** : un point d'entrée unique placé entre le
frontend et les six microservices. Nous l'avons ajouté sous la forme d'une **application indépendante**,
`services/api-gateway/`, sans modifier aucun microservice existant.

```
               ┌──────────────────────────────┐
 Frontend ───► │  API Gateway  :8080          │
 (5173)        │  1. routage (préfixe → nom)  │
               │  2. adresse du service       │
               │  3. forward transparent      │
               └──────┬───────────────────────┘
        ┌─────────┬───┴─────┬──────────┬───────────┬───────────┐
        ▼         ▼         ▼          ▼           ▼           ▼
     Auth      Catalog  Inventory   Orders     Payments    Shipping
     :8081     :8082    :8083       :8084      :8085       :8086

  gRPC (Orders → Inventory), RabbitMQ (Payments → Shipping) et Kafka (→ Analytics :8087)
  restent des communications internes : elles ne passent pas par la gateway.
```

Choix de conception :

- **Rôle limité à la coordination de l'accès.** La gateway ne contient aucune règle métier
  (pas de calcul de prix, pas de vérification de stock) : elle reçoit, choisit le service, transmet,
  et renvoie la réponse telle quelle. La logique métier reste dans chaque microservice, qui garde
  son indépendance (règle fondamentale du lab).
- **Technologie : Python + FastAPI** (et non Express.js). Toute la plateforme est déjà en
  FastAPI : même langage, mêmes outils de test (`pytest`, `httpx.MockTransport`), même script de
  lancement. FastAPI est asynchrone (ASGI) : une requête qui attend un service ne bloque pas les
  autres. Les appels sortants passent par **un seul `httpx.AsyncClient`** créé au démarrage
  (`lifespan`), qui réutilise les connexions (pool) au lieu d'en ouvrir une par requête.
- **Contrats REST inchangés.** La gateway ne réécrit pas les chemins : `/api/orders/123` est transmis
  tel quel au service Orders. Les endpoints existants n'ont donc pas eu à changer.
- **Noms logiques dès le départ.** Le routage associe un préfixe à un **nom logique**
  (`catalog-service`), puis le nom à une adresse. En Problem 1 l'adresse vient d'une table statique ;
  en Problem 2 seule cette étape est remplacée par le registry, sans toucher au routage.
- **Points d'extension prévus** dans `main.py` pour le registry (`/registry/*`), la découverte
  dynamique, le middleware d'activité et le contrôle desktop (Problem 3).

Fichiers : `main.py` (application), `config.py` (configuration), `routes.py` (table de routage),
`proxy.py` (transmission), `tests/test_gateway.py` (26 tests).

#### 5a. Initialisation de la gateway (Douae)

- Application dédiée : `services/api-gateway/`, avec son propre environnement Python (`.venv`) et
  son `requirements.txt` (`fastapi`, `uvicorn[standard]`, `httpx`, `user-agents`, `pytest`).
- Serveur HTTP **uvicorn** sur le port **8080** :

  ```powershell
  cd services\api-gateway
  .\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8080
  ```

  Le script `scripts/start-services.ps1` la lance automatiquement **en dernier**, après les services
  vers lesquels elle route, et vérifie `GET /health`.
- Route propre à la gateway : `GET /health` → `200 {"status": "UP", "service": "api-gateway"}`.
  Elle est déclarée avant la route « attrape-tout », donc elle n'est jamais transmise à un service.
- Configuration externalisée (`config.py`) : port (`GATEWAY_PORT`), délai d'attente vers les
  services (`GATEWAY_UPSTREAM_TIMEOUT`, 5 s par défaut) et adresses (`<NOM>_URL`) se changent par
  variables d'environnement, sans modifier le code.

Preuve : [lab5-evidence/p1-gateway-douae.md §1](lab5-evidence/p1-gateway-douae.md).

#### 5b. Routage des requêtes, adresses statiques (Douae)

Une route « attrape-tout » (`/{path:path}`, toutes méthodes) reçoit chaque requête, puis :

1. **Choix du service** (`routes.match`) selon le préfixe du chemin :

   | Préfixe | Nom logique | Adresse statique |
   |---|---|---|
   | `/api/auth` | `auth-service` | `http://127.0.0.1:8081` |
   | `/products`, `/api/v1/products`, `/api/v2/products` | `catalog-service` | `http://127.0.0.1:8082` |
   | `/api/inventory` | `inventory-service` | `http://127.0.0.1:8083` |
   | `/api/orders` | `orders-service` | `http://127.0.0.1:8084` |
   | `/api/payments` | `payments-service` | `http://127.0.0.1:8085` |
   | `/api/shipments` | `shipping-service` | `http://127.0.0.1:8086` |
   | `/api/analytics` | `events-analytics-service` (Kafka, Lab 4) | `http://127.0.0.1:8087` |
   | `/activity` | `analytics-service` (Problem 3) | `ANALYTICS_SERVICE_URL` |

   Le préfixe le plus long est testé en premier, et il doit correspondre à un segment complet :
   `/products/3` va vers Catalog, `/productsX` ne correspond à rien.
2. **Adresse du service** : lue dans la table statique (`config.static_services()`), surchargeable
   par variable d'environnement (ex. `CATALOG_SERVICE_URL=http://127.0.0.1:9192`).
3. **Transmission** (`proxy.forward`) : même méthode, même chemin, mêmes paramètres de requête,
   mêmes en-têtes utiles et même corps ; la réponse du service (code, corps, en-têtes dont CORS) est
   renvoyée au client.

Erreurs propres à la gateway :

| Cas | Réponse |
|---|---|
| Aucun préfixe ne correspond | `404 {"error": "No route for /xyz"}` |
| Le service n'a pas d'adresse | `503 {"error": "<nom> is not registered"}` |
| Toute réponse d'un service (201, 400, 401, 404, 409…) | renvoyée sans modification |

Vérification (services + gateway lancés) : 10 requêtes vers les 7 services donnent **exactement la
même réponse** (code et corps) en direct et via la gateway, y compris les erreurs métier (401 Auth,
400 Orders, 404 Payments/Shipping) et le preflight CORS du frontend.
Détails : [lab5-evidence/p1-gateway-douae.md §2–§4](lab5-evidence/p1-gateway-douae.md).
Tests automatisés : `26 passed`.

#### 5c. Transparence HTTP (Youssef)

_À compléter._

#### 5d. Intégration frontend (Taha)

_À compléter._

#### 5e. Vérification (Youssef + Taha)

_À compléter._

---

## Problem 2 · When Services Change Addresses

### PART I · Analyse

#### Q1. Liste statique vs registry (Imane)

Une **liste statique** associe chaque nom logique à une adresse fournie au démarrage. Elle est
simple à configurer et à diagnostiquer, sans étape d’enregistrement. Elle convient aux services
dont les adresses sont stables. Si Catalog passe du port 8082 au port 9192, il faut mettre à jour
la configuration et la recharger dans chaque Gateway concernée. Une Gateway qui conserve
l’ancienne configuration continue d’appeler le port 8082.

Un **registre dynamique** permet de publier la nouvelle adresse sous le même nom logique. Dès que
la Gateway utilise le registre pour résoudre chaque requête, elle peut appeler Catalog sur le
port 9192 sans redémarrage ni changement côté frontend. Dans ce LAB, le registre en mémoire est
propre à chaque processus et se vide au redémarrage. Il faut alors réenregistrer les services.
Il conserve une seule adresse par nom, et une adresse obsolète peut rester enregistrée puisqu’il
n’effectue aucun contrôle de disponibilité.

#### Q2. Découverte côté client ou côté intermédiaire (Amal)

Il existe deux approches principales pour effectuer la découverte des services :

**Client-side Discovery :** le client consulte directement le Service Registry afin d'obtenir l'adresse du service demandé. Il choisit ensuite une instance et lui envoie sa requête. Cette approche donne au client la responsabilité de la découverte et du choix de l'instance, mais elle augmente sa complexité et son couplage avec l'infrastructure.

**Server-side Discovery :** le client envoie sa requête à un intermédiaire, comme l'API Gateway. La Gateway consulte le Service Registry, récupère l'adresse du service demandé et lui transmet la requête. Le client n'a donc pas besoin de connaître les adresses des microservices ni de gérer leur découverte.

**Choix retenu : Server-side Discovery.**

Nous avons retenu cette approche parce que notre frontend communique déjà avec un point d'entrée unique : l'API Gateway sur le port 8080. La découverte dynamique est ainsi centralisée dans la Gateway. Le frontend et les microservices clients n'ont pas besoin d'implémenter leur propre mécanisme de découverte.

#### Q3. Conception du mécanisme d'enregistrement et de découverte (Amal)

Notre conception repose sur un Service Registry en mémoire qui associe un nom logique à l'adresse réseau actuelle d'un microservice.

Le mécanisme fonctionne en plusieurs étapes :

1. **Enregistrement :** chaque service ou script d'enregistrement transmet son nom logique et son adresse au Registry, à l'aide de l'endpoint `POST /registry/register`.
2. **Stockage :** le Registry conserve les correspondances entre les noms logiques et les adresses réseau. L'endpoint `GET /registry/services` permet de consulter les services enregistrés.
3. **Découverte :** lorsqu'une requête arrive, l'API Gateway identifie le nom logique correspondant à la route, puis consulte le Registry pour obtenir l'adresse actuelle du service.
4. **Transmission :** si le service est enregistré, la Gateway transmet la requête à son adresse.
5. **Gestion des erreurs :** si le service n'est pas enregistré, la Gateway retourne HTTP 503 Service Unavailable.

Cette conception permet de déplacer un microservice ou de modifier son adresse sans modifier les règles de routage ni le code du frontend.

**Améliorations possibles :**

- Ajouter un mécanisme de heartbeat et de TTL pour détecter les instances indisponibles.
- Ajouter une persistance pour conserver les enregistrements après un redémarrage.
- Prendre en charge plusieurs instances d'un même service avec un mécanisme de load balancing.
- Pour une architecture plus importante, utiliser une solution dédiée comme Consul ou Eureka.

### PART II · Registry (Imane)

#### 4a–4d

_À compléter._

### PART III · Découverte dynamique (Amal)

#### 5a–5e

5a. Résolution dynamique des adresses

Nous avons ajouté un mécanisme de découverte dynamique dans le module services/api-gateway/discovery.py.

La fonction resolve() reçoit le nom logique du service ainsi que les informations du Registry. Elle retourne l'adresse actuellement enregistrée, sans dépendre d'une adresse IP ou d'un port codé directement dans la logique de résolution.

La Gateway utilise cette résolution à chaque requête, avant de transmettre la demande au service concerné.

Fichier concerné : services/api-gateway/discovery.py.

5b. Gestion d'un service non enregistré

Lorsqu'un client demande un service qui ne figure pas dans le Registry, la fonction de résolution ne retourne aucune adresse (None).

Dans ce cas, la Gateway doit arrêter le traitement et retourner :

Code HTTP : 503 Service Unavailable

Message : <nom-du-service> is not registered

Aucune requête ne doit être transmise à un service non enregistré.

Résultat observé au démarrage : `GET /registry/services` renvoie `{}` et `GET /products` renvoie
`503 {"error":"catalog-service is not registered"}`. [Capture 5b](lab5-evidence/amal/5b-catalog-unregistered.png).

5c. Enregistrement et vérification de Catalog sur le port 8082

Nous enregistrons le service Catalog dans le Registry avec le nom logique catalog-service et l'adresse http://127.0.0.1:8082.

Nous vérifions ensuite l'enregistrement avec GET /registry/services, puis nous envoyons une requête à Catalog à travers la Gateway.

Résultat observé : le POST et la consultation du registre renvoient HTTP 200. La consultation
confirme le port 8082 et `GET /products` via la Gateway renvoie HTTP 200 avec la même liste qu'en
accès direct. [Capture 5c](lab5-evidence/amal/5c-catalog-8082.png).

5d. Déplacement de Catalog vers le port 9192

Nous relançons le service Catalog sur le port 9192, puis nous mettons à jour son adresse dans le Registry avec une nouvelle requête POST /registry/register.

La nouvelle adresse enregistrée est http://127.0.0.1:9192.

L'ancienne adresse ne doit plus être utilisée par la Gateway après la mise à jour du Registry.

Résultat observé avant le réenregistrement : Catalog répond HTTP 200 en direct sur 9192.
Le registre conserve le port 8082 et `GET /products` via la Gateway renvoie
`502 {"error":"catalog-service is unreachable"}`. [Capture 5d](lab5-evidence/amal/5d-catalog-stale-address.png).

5e. Vérification de la découverte dynamique

Après la mise à jour du Registry, nous envoyons à nouveau la même requête à travers l'API Gateway.

La Gateway doit récupérer la nouvelle adresse de Catalog et transmettre la requête vers le port 9192, sans modification du frontend ni des règles de routage.

Résultat observé : le POST remplace l'adresse enregistrée par celle du port 9192.
La même requête `GET /products` renvoie HTTP 200 et la même liste qu'en accès direct sur 9192.
Le processus Uvicorn de la Gateway a gardé le même PID pendant les quatre étapes.
[Capture 5e](lab5-evidence/amal/5e-catalog-reregistered-9192.png).

Cette vérification démontre l'intérêt de la découverte dynamique : le changement d'adresse d'un microservice est pris en compte à partir du Registry, sans modifier les clients.

### Q6. Le pattern qui aurait évité les valeurs codées en dur (Douae)

**Pattern : Externalized Configuration** (facteur III « Config » de la méthode *12-Factor App*).
Le principe : **tout ce qui change d'un environnement à l'autre** (adresses, ports, URL des brokers,
chemins de base de données, origines CORS, délais, secrets) **ne doit pas être écrit dans le code**,
mais fourni au service au démarrage, par variables d'environnement ou par un serveur de
configuration. Le même code (le même artefact) tourne alors en local, en test et en production ;
seule la configuration change.

**Ce que nous avons vécu sans ce pattern :**

- Le frontend contient six adresses (`src/config/backend.js`, ports 8081 à 8086) : passer par la
  gateway oblige à modifier ce fichier, et chaque déplacement d'un service aussi.
- La même liste d'origines CORS (`localhost:5173`, `5174`, `5175`, puis la même chose en
  `127.0.0.1`) est recopiée dans le `main.py` de chacun des six services : ajouter une origine
  impose six modifications.
- Les ports sont figés dans `scripts/start-services.ps1`, et Catalog lit un chemin de base fixe.
  Le scénario du Problem 2 (Catalog déplacé de 8082 vers 9192) casse alors tout client qui connaît
  l'ancienne adresse.

Les Labs 3 et 4 montrent déjà la bonne direction : `ORDERS_URL`, `CATALOG_URL`, `INVENTORY_URL`,
`INVENTORY_GRPC_ADDR`, `RABBITMQ_URL`, `KAFKA_BOOTSTRAP_SERVERS` se lisent avec `os.getenv(...)` et
une valeur par défaut pour le développement. La gateway suit la même règle (`config.py`). Le problème
vient de ce qui est resté codé en dur à côté.

**Comment l'appliquer dès le début :**

1. **Un module de configuration par service** (`config.py`), seul endroit qui lit l'environnement,
   avec des valeurs par défaut pour le développement local et une validation au démarrage (par
   exemple `pydantic-settings`) : le service refuse de démarrer si une valeur obligatoire manque,
   au lieu d'échouer plus tard.
2. **Externaliser chaque valeur dépendante de l'environnement** : `PORT`, URL des services appelés,
   `RABBITMQ_URL`, `KAFKA_BOOTSTRAP_SERVERS`, chemin de la base, `CORS_ORIGINS` (une liste), délais.
3. **Documenter sans divulguer** : un `.env.example` versionné par service, le vrai `.env` ignoré
   par Git ; les secrets (mots de passe des brokers, clés JWT) ne sont jamais dans le dépôt.
4. **Frontend** : une seule variable (`VITE_API_URL`, l'adresse de la gateway) au lieu d'une adresse
   par service.
5. **Par environnement** : `docker-compose` (`environment:` / `env_file:`), puis, à plus grande
   échelle, un serveur de configuration centralisé (Spring Cloud Config, Consul KV, Kubernetes
   ConfigMaps et Secrets).

Externalized Configuration et Service Discovery se complètent : la configuration indique à chaque
composant **où trouver le registry ou la gateway** ; la découverte fournit ensuite, à chaque
requête, **l'adresse actuelle** des instances, qui peut changer sans redémarrer personne.

---

## Problem 3 · Client-Aware Analytics (Bonus)

#### a–d. Déploiement, enregistrement, interception, journalisation (Salma)

_À compléter._

#### e. Accès desktop uniquement à `GET /activity` (Imane)

_À compléter._

#### f. Vérification avec Microsoft Edge (Taha)

_À compléter._
