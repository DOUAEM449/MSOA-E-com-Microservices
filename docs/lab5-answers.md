# Lab 5 · API Gateway & Service Discovery · Réponses

Équipe : Douae (leader), Youssef, Taha, Imane, Amal, Salma.

Chacun complète **uniquement sa section** (ne pas modifier celles des autres, pour éviter les conflits).

| Partie | Responsable | Statut |

|---|---|---|

| P1 Part I · Q1, Q2, Q3 | Youssef | ✅ fait |

| P1 Q4, 5a, 5b | Douae | ✅ fait |

| P1 5c (transparence HTTP) | Youssef | ✅ fait |

| P1 5d (frontend) | Taha | ✅ fait |

| P1 5e (vérification direct vs gateway) | Youssef + Taha | ✅ fait |

| P2 Part I · Q1 | Imane | à faire |

| P2 Part I · Q2, Q3 | Amal | à faire |

| P2 Part II · 4a–4d (registry) | Imane | à faire |

| P2 Part III · 5a–5e (discovery dynamique) | Amal | à faire |

| P2 Q6 | Douae | ✅ fait |

| P3 a–d (Analytics + interception) | Salma | à faire |

| P3 e (accès desktop uniquement) | Imane | à faire |

| P3 f (vérification Edge) | Taha | en attente (P3 a–e) |

---

## Problem 1 · Too Many Entry Points

### PART I · Analyse

#### Q1. Communication directe vs intermédiaire commun (Youssef)

| Critère | Frontend → chaque microservice (direct) | Frontend → intermédiaire commun → microservices |

|---|---|---|

| **Couplage** | Fort. Le frontend connaît 6 adresses (`backend.js` : ports 8081 à 8086) et sait quel service porte chaque opération. Si un service est déplacé, scindé ou fusionné, il faut modifier et redéployer le client. | Faible. Le client ne connaît qu'**une** adresse (8080). La répartition en services, leurs ports et leur nombre deviennent un détail interne, que l'on peut faire évoluer sans toucher au client. |

| **Sécurité** | Six services exposés, donc six surfaces d'attaque. Chacun doit gérer lui-même CORS, TLS, limitation de débit, authentification et journalisation. Une configuration oubliée sur un seul service suffit à ouvrir une faille. | Un seul point exposé. Les services peuvent rester sur le réseau interne. Les règles transverses (CORS, TLS, contrôle du jeton, limitation de débit, journal des accès) sont appliquées au même endroit. |

| **Maintenabilité** | Une règle transverse doit être réécrite dans chaque service, et souvent dans des langages différents. Changer une adresse oblige à modifier le client. | Les règles transverses sont centralisées, et les tables de routage se changent sans toucher au client ni aux services. |

| **Limites** | Pas de composant en plus. Un appel réseau en moins, donc une latence légèrement plus faible. | Un composant de plus à déployer et à surveiller. Un saut réseau supplémentaire (quelques ms). La gateway devient un **point unique de défaillance** et un goulot potentiel : il faut pouvoir la répliquer, et elle doit rester légère. |

En résumé, la communication directe est plus simple au départ, mais elle expose l'architecture interne au client. L'intermédiaire ajoute un composant, en échange d'un client découplé et d'une sécurité centralisée.

#### Q2. L'intermédiaire doit-il porter la logique métier ? (Youssef)

**Non.** Il doit seulement **coordonner l'accès** aux microservices existants : router, transmettre la requête telle quelle, renvoyer la réponse, et appliquer des règles **transverses** qui ne dépendent d'aucun domaine (CORS, timeouts, `X-Forwarded-*`, journal des accès, et plus tard l'authentification ou la limitation de débit).

Justification :

- **Responsabilité des données.** Les règles métier (prix, stock, statut d'une commande, paiement) appartiennent au service qui possède les données correspondantes : Catalog, Inventory, Orders, Payments. Si la gateway calculait un total ou vérifiait un stock, deux composants porteraient la même règle et finiraient par diverger.

- **Autonomie des équipes.** Avec une gateway « intelligente », chaque évolution métier obligerait à modifier et redéployer la gateway, ce qui recrée un **monolithe** au centre de l'architecture et un couplage entre toutes les équipes.

- **Disponibilité et performance.** La gateway est sur le chemin de **toutes** les requêtes. Plus elle fait de travail, plus elle est lente et fragile, et une erreur métier dans la gateway bloquerait toute la plateforme.

- **Règle fondamentale du lab.** Les contrats REST existants ne changent pas : la gateway transmet `/api/orders/123` tel quel à `orders-service`, sans réécrire les chemins ni les corps.

Notre gateway suit cette règle : elle ne contient qu'une table de routage (`routes.py`), un registre d'adresses et un proxy transparent (`proxy.py`).

#### Q3. Pattern architectural retenu (Youssef)

Le pattern retenu est **API Gateway** : un **point d'entrée unique**, placé devant les microservices, qui reçoit toutes les requêtes des clients, choisit le service concerné selon des règles de routage, transmet la requête et renvoie la réponse.

Il est plus approprié que la communication directe parce qu'il répond aux trois besoins de l'énoncé :

1. **Simplifier l'intégration du client.** Le frontend n'a plus qu'une URL de base (`http://127.0.0.1:8080`) au lieu de six.

2. **Réduire la dépendance à l'architecture interne.** On peut déplacer, scinder ou répliquer un service, ou changer son port, sans modifier le client. Avec la Service Discovery du Problème 2, on n'a même plus besoin de modifier la gateway.

3. **Limiter l'exposition directe.** Seule la gateway est exposée. Les services peuvent rester sur le réseau interne, et les contrôles transverses sont faits une seule fois.

Variantes de ce pattern :

- **Backend for Frontend (BFF)** : une gateway par type de client (web, mobile). Elle n'est utile que si les clients ont des besoins différents, ce qui n'est pas le cas ici, puisque nous n'avons qu'un frontend web.

- **Agrégation** : la gateway combine plusieurs appels. Nous l'écartons, conformément à Q2, pour ne pas mettre de logique dans la gateway.

Pour limiter le risque de point unique de défaillance, la gateway reste **sans état métier**. On peut donc en lancer plusieurs instances derrière un répartiteur de charge.

### PART II · Implémentation

#### Q4. Mise en place de la solution retenue (Douae)

La solution retenue en Part I est le pattern **API Gateway** : un point d'entrée unique placé entre le

frontend et les six microservices. Nous l'avons ajouté sous la forme d'une **application indépendante**,

`services/api-gateway/`, sans modifier aucun microservice existant.

```

               ┌──────────────────────────────┐

 Frontend ───► │  API Gateway  :8080          │

 (5173)        │  1. routage (préfixe → nom)  │

               │  2. adresse du service       │

               │  3. forward transparent      │

               └──────┬───────────────────────┘

        ┌─────────┬───┴─────┬──────────┬───────────┬───────────┐

        ▼         ▼         ▼          ▼           ▼           ▼

     Auth      Catalog  Inventory   Orders     Payments    Shipping

     :8081     :8082    :8083       :8084      :8085       :8086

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

La gateway agit comme un **reverse proxy transparent** ([`services/api-gateway/proxy.py`](../services/api-gateway/proxy.py)).

**Ce qui est conservé dans la requête transmise :**

- la **méthode** (GET, POST, PUT, PATCH, DELETE, OPTIONS, HEAD) ;

- le **chemin**, sans réécriture : `/api/orders/123` est transmis tel quel ;

- la **query string**, à l'identique (`?userId=u-1&x=a%20b`) ;

- le **corps**, en octets bruts, quel que soit le `Content-Type` ;

- les **en-têtes de bout en bout** : `Authorization`, `Content-Type`, `Accept`, `Accept-Language`, en-têtes personnalisés, etc.

**Ce qui est volontairement modifié :**

- Les **en-têtes hop-by-hop** (RFC 9110 §7.6.1 : `Connection`, `Keep-Alive`, `TE`, `Trailer`, `Transfer-Encoding`, `Upgrade`, `Proxy-Authorization`, `Proxy-Authenticate`, ainsi que ceux cités dans `Connection: ...`) ne sont **pas** recopiés, dans les deux sens. Ils décrivent une connexion, pas le message.

- `Host` et `Content-Length` sont recalculés pour la nouvelle requête.

- La gateway **ajoute** `X-Forwarded-For` (IP du client, ajoutée à la chaîne existante), `X-Forwarded-Proto` (`http` / `https`) et `X-Forwarded-Host` (hôte demandé par le client). Le service sait ainsi qui est le vrai client, malgré l'intermédiaire.

**Réponse renvoyée au client :**

- **même code** (200, 201, 204, 3xx, 400, 401, 404, 409, 500...) ;

- **même corps** ;

- **mêmes en-têtes** (`Location`, `Set-Cookie`, en-têtes personnalisés), sauf les hop-by-hop ;

- une redirection 3xx est **renvoyée** au client, pas suivie par la gateway.

**Quand le service ne répond pas, la gateway répond à sa place**, avec le format `{"error": ...}` qu'elle utilise déjà pour 404 et 503 :

| Situation | Code | Pourquoi |

|---|---|---|

| Connexion refusée ou erreur réseau (service arrêté) | **502 Bad Gateway** | La gateway n'a pas obtenu de réponse valide du service. |

| Aucune réponse avant le timeout (`GATEWAY_UPSTREAM_TIMEOUT`, 5 s par défaut) | **504 Gateway Timeout** | Le service est joignable mais trop lent. La gateway n'attend pas indéfiniment. |

| Aucune adresse pour le service | 503 | Déjà en place (Douae, puis registry au Problème 2). |

**Vérification :**

- Tests automatisés `tests/test_proxy.py` (20 tests). Suite complète de la gateway : **68 passed**.

- Sur les vrais services, 6 requêtes vers Auth et Catalog donnent le **même code et le même corps** en direct et via la gateway, y compris les erreurs 404, 401 et 400. Un service bloqué donne **504**, Catalog arrêté donne **502**, et la gateway reste `UP`.

- Détails : [lab5-evidence/youssef/5c-transparence.md](lab5-evidence/youssef/5c-transparence.md).

#### 5d. Intégration frontend (Taha)

Seul `src/config/backend.js` change : les six entrées de `API_URLS` pointent maintenant vers une seule

adresse, celle de la gateway. Aucune page, aucun composant et aucun service frontend (`src/services/*`)

n'a été modifié : ils construisent toujours `API_URLS.<SERVICE> + chemin`, et la gateway reconnaît le

préfixe du chemin.

```js

const GATEWAY_URL = import.meta.env.VITE_GATEWAY_URL ?? "http://127.0.0.1:8080";

const API_URLS = {

  AUTH: GATEWAY_URL, CATALOG: GATEWAY_URL, INVENTORY: GATEWAY_URL,

  ORDERS: GATEWAY_URL, PAYMENTS: GATEWAY_URL, SHIPPING: GATEWAY_URL,

};

```

- L'adresse vient d'une variable Vite (`VITE_GATEWAY_URL`, par ex. dans `.env.local`), avec

  `http://127.0.0.1:8080` par défaut : c'est l'*Externalized Configuration* de la Q6, appliquée au

  frontend. Une seule adresse à connaître au lieu de six.

- Tous les chemins appelés par le frontend sont couverts par la table de routage :

  `/api/auth/*`, `/products*`, `/api/inventory/*`, `/api/orders*`, `/api/payments*`,

  `/api/shipments/*`.

**Parcours complet dans le navigateur, via la gateway** (frontend sur `localhost:5173`, services +

gateway lancés) :

| Étape | Requêtes (toutes vers `:8080`) | Résultat |

|---|---|---|

| Inscription + connexion | `POST /api/auth/register`, `POST /api/auth/login`, `GET /api/auth/me` | ✅ compte créé, utilisateur connecté |

| Catalogue + stock | `GET /products`, `GET /api/inventory/{id}` (×6) | ✅ 6 produits avec leur stock |

| Commande | `POST /api/inventory/check`, `POST /api/orders` | ✅ `201 Created` |

| Paiement | `POST /api/payments` | ✅ `PAID` (voir remarque ci-dessous) |

| Suivi | `GET /api/orders?userId=…`, `GET /api/shipments/order/{id}` | ✅ commande `PAID`, expédition `PREPARING` |

Dans l'onglet réseau, **toutes les requêtes du frontend partent vers le port 8080**, aucune vers

8081–8086. Chaque requête avec `Authorization` ou `Content-Type: application/json` est précédée d'un

preflight `OPTIONS`, qui passe par la gateway et reçoit les en-têtes CORS **du service**

(`access-control-allow-origin: http://localhost:5173`, une seule fois, pas de doublon).

Captures : [catalogue](lab5-evidence/taha/1-catalogue-via-gateway.jpg),

[commande confirmée](lab5-evidence/taha/2-order-confirmed-via-gateway.jpg),

[suivi](lab5-evidence/taha/3-orders-tracking-via-gateway.jpg).

**Remarque (constatée pendant le test).** Sans RabbitMQ ni Kafka lancés, `POST /api/payments` met plus

de 5 s (le service attend la connexion au broker avant de répondre ; le paiement est quand même

enregistré). La gateway coupe alors à 5 s (`GATEWAY_UPSTREAM_TIMEOUT`) et le navigateur affiche

« Cannot reach http://127.0.0.1:8080 » ([capture](lab5-evidence/taha/4-payment-timeout-5s.jpg)) :

la réponse d'erreur produite par la gateway elle-même ne porte pas d'en-têtes CORS, donc le navigateur

la bloque au lieu de montrer le code 504. Avec `GATEWAY_UPSTREAM_TIMEOUT=30`, le parcours passe.

Avec les brokers lancés (`docker compose up -d`), le paiement répond normalement.

#### 5e. Vérification (Youssef + Taha)

Partie Taha : comparaison **directe vs gateway** sur les 7 services, même requête envoyée deux fois

(code HTTP + corps comparés octet par octet) :

| Requête | Direct | Via gateway | Corps |

|---|---|---|---|

| `GET /products` (Catalog :8082) | 200 | 200 | identique |

| `GET /products/2` | 200 | 200 | identique |

| `GET /products/999` | 404 | 404 | identique |

| `GET /api/inventory/2` (Inventory :8083) | 200 | 200 | identique |

| `GET /api/orders?userId=nobody` (Orders :8084) | 200 | 200 | identique |

| `GET /api/payments/order/unknown` (Payments :8085) | 404 | 404 | identique |

| `GET /api/shipments/order/unknown` (Shipping :8086) | 404 | 404 | identique |

| `GET /api/auth/me` sans token (Auth :8081) | 401 | 401 | identique |

| `POST /api/auth/login` mauvais mot de passe | 401 | 401 | identique |

| `OPTIONS /api/orders` (preflight, origine `localhost:5173`) | — | 200 | en-têtes CORS du service |

| `GET /xyz` | — | 404 `{"error":"No route for /xyz"}` | erreur de la gateway |

La gateway est transparente : les réponses normales **et** les erreurs métier (401, 404) arrivent au

client sans modification.

Collection Postman : [`postman/lab5.postman_collection.json`](../postman/lab5.postman_collection.json),

dossier **P1 5e · Direct vs gateway**. Chaque paire « direct » puis « via gateway » enregistre la

réponse directe et vérifie que la réponse de la gateway a le même code et le même corps.

Partie Youssef : cas que la comparaison ci-dessus ne couvre pas. Il s'agit des requêtes **avec corps

et en-têtes**, et des **pannes** du service appelé. Mesures faites sur les vrais services (Auth :8081,

Catalog :8082) avec [`lab5-evidence/youssef/verify_5c.py`](lab5-evidence/youssef/verify_5c.py).

| Requête | Direct | Via gateway | Ce que ça vérifie |

|---|---|---|---|

| `GET /products/3?lang=fr` | 200 | 200, corps identique | la query string est transmise |

| `POST /api/auth/login` (corps JSON, bon mot de passe) | 200 | 200, même `user`* | le corps JSON du POST arrive au service |

| `POST /api/auth/register` (champ manquant) | 400 | 400, corps identique | une erreur de validation revient intacte |

| `GET /api/auth/me` avec `Authorization: Bearer <token>` | — | 200, `demo@msoa.shop` | l'en-tête `Authorization` est transmis |

| Service bloqué (accepte la connexion, ne répond pas) | — | **504** `{"error": "... timed out"}` | timeout géré par la gateway |

| Catalog arrêté | — | **502** `{"error": "... is unreachable"}` | service injoignable géré par la gateway |

| `GET /health` pendant ces pannes | — | 200 `{"status": "UP"}` | la gateway reste disponible |

\* Le `token` est aléatoire à chaque connexion, donc seul `user` est comparé.

Une panne d'un service ne bloque donc ni le client ni la gateway : le client reçoit une erreur claire

(502 ou 504) au lieu d'attendre sans fin. Détails :

[lab5-evidence/youssef/5c-transparence.md](lab5-evidence/youssef/5c-transparence.md).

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

**5c. Enregistrement et vérification de Catalog sur le port 8082**

Résultat observé au démarrage : `GET /registry/services` renvoie `{}` et `GET /products` renvoie

`503 {"error":"catalog-service is not registered"}`. [Capture 5b](lab5-evidence/amal/5b-catalog-unregistered.png).

Nous avons enregistré le service Catalog dans le Registry sous le nom logique `catalog-service`, avec l'adresse `http://127.0.0.1:8082`.

Nous avons vérifié son enregistrement à l'aide de `GET /registry/services`, puis testé l'accès direct au service et à travers l'API Gateway.

Résultat observé : le POST et la consultation du registre renvoient HTTP 200. La consultation

confirme le port 8082 et `GET /products` via la Gateway renvoie HTTP 200 avec la même liste qu'en

accès direct. [Capture 5c](lab5-evidence/amal/5c-catalog-8082.png).

**5d. Déplacement de Catalog vers le port 9192**

Nous avons arrêté Catalog sur le port 8082 et redémarré le même service sur le port 9192.

Ensuite, nous avons mis à jour son adresse dans le Registry à l'aide de `POST /registry/register`.

La vérification de `GET /registry/services` a confirmé que `catalog-service` était désormais associé à `http://127.0.0.1:9192`.

Résultat observé avant le réenregistrement : Catalog répond HTTP 200 en direct sur 9192.

Le registre conserve le port 8082 et `GET /products` via la Gateway renvoie

`502 {"error":"catalog-service is unreachable"}`. [Capture 5d](lab5-evidence/amal/5d-catalog-stale-address.png).

**5e. Vérification de la découverte dynamique**

Sans modifier le code de routage de la Gateway ni le frontend, nous avons envoyé une requête `GET /products` à travers la Gateway.

Résultats observés :

- La Gateway a retourné HTTP 200 OK avec les données produits.

- Les logs du service Catalog sur le port 9192 ont confirmé la réception de `GET /products` avec HTTP 200 OK.

Après ce test, nous avons rétabli l'adresse initiale `http://127.0.0.1:8082` dans le Registry.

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

_En attente : le service Analytics du professeur, l'intercepteur (Salma) et le contrôle desktop

(Imane) ne sont pas encore fusionnés. Les requêtes sont prêtes dans Postman, dossier

**P3 f · Desktop vs mobile**._

Procédure prévue :

1. Edge en mode desktop : ouvrir `http://localhost:8080/products` puis `http://localhost:8080/activity`

   → `200` et la liste des activités.

2. F12 → **Ctrl+Shift+M** → choisir iPhone ou Pixel → recharger :

   `/products` → `200`, `/activity` → `403 {"error": "Analytics reports are available on desktop only"}`.

3. Revenir en desktop, recharger `/activity` : les requêtes faites en mode mobile y apparaissent aussi

   (`device: "mobile"`), donc l'interception enregistre tous les clients, seul l'accès aux rapports est

   limité.

4. Captures de chaque étape dans `lab5-evidence/taha/`.