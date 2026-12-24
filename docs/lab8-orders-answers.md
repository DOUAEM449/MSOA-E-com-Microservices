# Lab 8 — Gestion des données : Orders, Analytics et API Gateway (Douae)

## Problem 1 — Adopter une nouvelle base de données

**Le problème de départ.** Orders tourne avec 3 réplicas (Lab 7), mais SQLite est un simple fichier. Avec un fichier par réplica, une commande créée sur le réplica 1 est introuvable (404) sur le réplica 2. Partager le fichier entre les Pods ne marche que sur un seul serveur.

## Part I — Choix de la technologie

### Q1 — Stratégie de réplication : **Single-Leader**

Un seul nœud (le leader) accepte les écritures ; les autres les recopient et peuvent servir des lectures.

- Une commande suit un ordre strict : `PENDING_PAYMENT → PAID → SHIPPED → DELIVERED`, ou `CANCELLED`. Avec un seul leader, toutes les modifications d'une commande passent par le même endroit, donc dans un ordre unique.
- **Pourquoi pas Multi-Leader ?** Un leader pourrait accepter « payée » et un autre « annulée » pour la même commande, au même moment. Il faudrait ensuite résoudre le conflit, alors que l'argent est déjà encaissé.
- **Pourquoi pas Leaderless ?** Même risque de conflit, et garder la « dernière écriture » peut effacer un paiement. Ce modèle est fait pour un très grand volume d'écritures, ce qui n'est pas notre cas.

Inconvénient accepté : si le leader tombe, les écritures s'arrêtent jusqu'à l'élection d'un nouveau leader.

### Q2 — Réplication : **synchrone vers un réplica, asynchrone vers les autres**

| Critère | Synchrone | Asynchrone |
|---|---|---|
| Performance | Plus lent : on attend la copie | Rapide |
| Cohérence | Une commande confirmée existe sur 2 nœuds | Les dernières commandes peuvent être perdues si le leader tombe |
| Disponibilité | Si tous les réplicas synchrones tombent, les écritures attendent | Le leader continue seul |

Une commande confirmée au client ne doit jamais disparaître : il faut donc au moins une copie synchrone. Quelques millisecondes de plus ne se remarquent pas, car la création appelle déjà Catalog et Inventory. Tout mettre en synchrone serait trop fragile : un seul réplica en panne bloquerait les ventes. Dans PostgreSQL, ce choix s'écrit `synchronous_standby_names = 'ANY 1 (r1, r2)'`.

> Ce choix décrit la cible en production. Dans ce lab, nous lançons **une seule** instance PostgreSQL : la réplication n'est pas déployée.

### Q3 — Garanties de cohérence

**a. Cohérence forte**

| Opération | Pourquoi |
|---|---|
| `POST /api/orders` | La commande et ses articles sont enregistrés ensemble, ou pas du tout. |
| `PATCH /api/orders/{id}/status` | Le nouveau statut dépend de l'ancien : il faut lire la vraie valeur actuelle. |
| `POST /api/orders/{id}/cancel` | Annuler deux fois libérerait le stock deux fois. |
| `GET /api/orders/{id}` appelé par Payments | Payments vérifie que la commande est `PENDING_PAYMENT` avant d'encaisser. |

**b. Cohérence à terme (eventual) acceptable**

| Opération | Pourquoi |
|---|---|
| `GET /api/orders?userId=…` (historique) | Un retard d'une seconde ne change aucune décision. |
| Suivi de la livraison par le client | Voir `SHIPPED` un peu plus tard n'est pas grave. |
| Statistiques d'Analytics (Kafka) | Elles sont déjà asynchrones depuis le Lab 4. |

### Q4 — CAP : priorité à la **cohérence (CP)**

Exemple : le réseau est coupé entre deux nœuds de la base. Le client paie sa commande via le nœud A, et l'annule au même moment via le nœud B.

- **Si on choisit la disponibilité**, les deux nœuds répondent « OK ». Au retour du réseau, la commande est à la fois payée et annulée : le client a payé, et le stock a été remis en vente.
- **Si on choisit la cohérence**, seul le côté qui a le leader accepte la modification. L'autre renvoie une erreur et le client réessaie.

Une erreur temporaire se corrige en réessayant ; une commande incohérente demande un remboursement et une correction à la main. Pour l'historique des commandes, on peut quand même lire un réplica un peu en retard.

### Q5 — Technologie : **PostgreSQL**

**a. Justification**

| Besoin d'Orders | PostgreSQL |
|---|---|
| Une commande et ses articles : deux tables liées | Modèle relationnel, clé étrangère, jointures |
| Tout enregistrer ou rien | Transactions ACID complètes |
| Single-leader (Q1), synchrone réglable (Q2) | Réplication native, configurable |
| Passer de SQLite sans tout réécrire | SQL aussi : les requêtes changent très peu |
| Un PC d'étudiant, une petite équipe | Déploiement simple, peu de ressources |

Pourquoi pas les autres :

- **CockroachDB** : le concurrent le plus proche (SQL, ACID, cohérence forte). Son avantage est de répartir les données sur beaucoup de serveurs. Nous n'en avons pas besoin, et il consomme plus de ressources.
- **MongoDB** : une commande pourrait être un document. Mais nos données sont déjà relationnelles et leur structure ne change pas : il faudrait réécrire toutes les requêtes sans rien gagner.
- **Cassandra** : orienté AP, transactions limitées, pas de jointures. C'est le contraire de Q3 et Q4.

**b. Limites et compromis**

- Pas de sharding natif : les écritures sont limitées à la puissance d'un seul serveur.
- Le leader est un point de panne : il faut un outil externe (Patroni, par exemple) pour basculer automatiquement.
- C'est un serveur de plus à surveiller et à sauvegarder, alors que SQLite n'était qu'un fichier.
- Orders ne peut plus travailler si PostgreSQL est arrêté (testé en Q8).

## Part II — Migration

### Q6 — Conteneur avec volume ([`compose.yaml`](../compose.yaml), service `orders-db`)

```bash
docker pull postgres:17
docker compose up -d --wait orders-db
```

| Décision | Pourquoi |
|---|---|
| Image `postgres:17`, pas `latest` | Une nouvelle version majeure ne sait pas lire les fichiers de l'ancienne : on ne veut pas de changement par surprise. |
| Volume nommé `orders-pgdata` sur `/var/lib/postgresql/data` | Les données restent quand le conteneur est supprimé. |
| Un serveur réservé à Orders | Une base par microservice : les autres services passent par l'API. |
| Port 5434, ouvert seulement sur `127.0.0.1` | Le 5432 est déjà pris sur le PC, le 5433 est celui d'Inventory, et la base ne doit pas être visible sur le réseau. |
| `healthcheck` avec `pg_isready` | Orders attend que la base soit prête avant de démarrer. |
| Mot de passe dans `ORDERS_DB_PASSWORD` | La valeur par défaut `orders` convient seulement au développement. |

**Test** : conteneur arrêté, supprimé puis recréé → toutes les commandes sont encore là.

### Q7 — Migration des données ([`migrate_sqlite_to_postgres.py`](../services/orders/migrate_sqlite_to_postgres.py))

```bash
cd services/orders
python migrate_sqlite_to_postgres.py
```

| | SQLite | PostgreSQL |
|---|---|---|
| Commandes | 3 | 3 |
| Articles | 5 | 5 |
| Somme des totaux | 33994.0 | 33994.0 |

Ces chiffres viennent de la base de mon PC : la commande de départ et deux commandes créées pendant les labs. Le fichier `orders.db` du dépôt contient seulement la commande de départ : le script affiche alors 1 commande, 1 article, total 199.0.

| Décision | Pourquoi |
|---|---|
| Un script Python, pas un export SQL | Les types changent : il faut convertir les valeurs. |
| `REAL` → `NUMERIC` | Un prix doit être exact ; `REAL` arrondit. |
| Texte → `TIMESTAMPTZ` | Une vraie date, avec son fuseau, que la base sait trier et vérifier. |
| Une seule transaction, avec vérification avant la fin | Si un nombre ou un total est différent, rien n'est enregistré. |
| `ON CONFLICT DO NOTHING` | On peut relancer le script : la 2e fois, 0 commande ajoutée. |
| SQLite ouvert en lecture seule | L'original reste intact si on veut revenir en arrière. |

### Q8 — Adapter l'accès aux données ([`database.py`](../services/orders/database.py), [`service.py`](../services/orders/service.py))

Les 7 endpoints, les codes HTTP et les champs JSON sont les mêmes. Le Gateway, Payments, Shipping et le frontend ne changent pas. Seul détail : `createdAt` contient toujours les millisecondes (`10:00:00.000Z` au lieu de `10:00:00Z` pour la commande de démonstration).

| Décision | Pourquoi |
|---|---|
| `psycopg` (SQL direct), pas un ORM | Le code utilisait déjà du SQL : on change peu de lignes, donc moins de risques. |
| Pool de 5 connexions par réplica | Ouvrir une connexion coûte cher. 3 réplicas × 5 = 15, loin de la limite de 100. |
| `SELECT … FOR UPDATE` à la place de `BEGIN IMMEDIATE` | SQLite bloquait toute la base. Ici on bloque seulement la commande modifiée. |
| `pg_advisory_xact_lock` à la création des tables | Les 3 réplicas démarrent ensemble : ils créent les tables chacun leur tour. |
| Adresse dans `ORDERS_DATABASE_URL` | La même image marche sur le PC et dans Docker. |
| Image en version `2.0` | La 1.0 utilise SQLite : elle reste disponible pour revenir en arrière. |

**Tests (17/12/2026), avec 2 réplicas sur la même base**

| Test | Résultat |
|---|---|
| Tests automatiques | 13 / 13 |
| Commande créée sur le réplica 1, lue sur le réplica 2 | 201, puis 200 avec le même contenu |
| Commande inconnue / corps vide / transition interdite | 404 / 400 / 409 |
| 8 annulations en même temps sur les 2 réplicas, 5 essais | Toujours un seul 200 et sept 409 |
| Stock avant et après ces tests | 25 et 25 : chaque réservation est libérée une seule fois |
| PostgreSQL arrêté, puis création d'une commande | 500, et le stock réservé est libéré |
| PostgreSQL recréé | Les 2 réplicas se reconnectent seuls |

Le parcours complet, avec Kafka, le Gateway et Payments, est testé à la fin du document.

### Analytics passe aussi à PostgreSQL ([`database.py`](../services/analytics/database.py))

Analytics avait le même problème que Orders : ses réplicas partageaient un fichier SQLite. Il a maintenant sa propre base (`analytics-db`), avec les mêmes endpoints.

| Décision | Pourquoi |
|---|---|
| PostgreSQL, et pas Cassandra | Cassandra convient à un énorme volume d'événements. Nous en avons peu, et nous avons besoin de `COUNT` et `GROUP BY`. |
| Colonne `event_data` en `JSONB` | Chaque type d'événement a un contenu différent. |
| Clé primaire `event_id` | Un événement reçu deux fois est compté une seule fois. |
| Cohérence à terme suffisante | Une statistique en retard d'une seconde ne gêne personne. |
| Base arrêtée : on réessaie le **même** événement | Avant, le consommateur passait au suivant et l'événement était perdu. |

## Problem 2 — Transactions distribuées

La Saga est un travail commun : Amal a fait la première version et la partie Inventory (PR #50). J'ai repris le même contrat pour écrire la partie Orders sur PostgreSQL.

### Q9 — Passer une commande

**a et b. Services et transactions locales**

| Ordre | Service | Transaction locale |
|---|---|---|
| 1 | Catalog | Aucune : lecture du nom et du prix |
| 2 | Orders | Enregistre la saga (`STARTED`) |
| 3 | Inventory | Réserve le stock pour cet `orderId` |
| 4 | Orders | Enregistre la commande, les articles et l'événement `OrderCreated` |
| 5 | Payments | Enregistre le paiement, puis demande à Orders de passer à `PAID` |
| 6 | Shipping | Crée l'expédition après le message RabbitMQ |

**c. Si une étape échoue après les autres.** Chaque base a déjà validé sa partie, et aucun `ROLLBACK` ne peut agir sur la base d'un autre service. Exemple : Inventory a retiré 2 articles, puis l'enregistrement de la commande échoue. Le stock est bloqué pour une commande qui n'existe pas.

**d. Transactions de compensation**

| Échec | Compensation |
|---|---|
| Stock insuffisant | Aucune : rien n'a été réservé |
| Inventory ne répond pas à temps | Libérer la réservation de cet `orderId`, car elle a peut-être été faite |
| La commande n'est pas enregistrée | Libérer le stock |
| Le passage à `PAID` échoue | Supprimer le paiement (déjà fait par Payments) |
| Le client annule | Passer à `CANCELLED` et libérer le stock |

> **Limite connue** : annuler une commande déjà `PAID` libère le stock, mais ne rembourse pas le paiement. Payments n'a pas encore d'opération de remboursement.

### Q10 — **Orchestration**

| | Orchestration (choisie) | Chorégraphie |
|---|---|---|
| Qui décide ? | Orders pilote les étapes | Chaque service réagit aux événements |
| Réponse au client | Immédiate : 201 ou une erreur | La commande reste « en cours », le résultat arrive plus tard |
| Suivi d'une commande | Une seule table, `order_sagas` | Il faut chercher dans plusieurs services |
| Couplage | Orders connaît Inventory | Plus faible |

Notre création de commande est courte, et le client attend la réponse. Orders appelle déjà Catalog et Inventory : c'est l'orchestrateur naturel. L'inconvénient est qu'Orders devient plus important ; s'il s'arrête, aucune commande ne passe.

### Q11 — Implémentation ([`saga.py`](../services/orders/saga.py))

```text
STARTED ──réserver le stock──> enregistrer la commande ──> COMPLETED
   │                                                          │
   └────── échec ──> COMPENSATING ──libérer le stock──> COMPENSATED
                          ▲ annulation par le client ─────────┘
```

| Décision | Pourquoi |
|---|---|
| L'état de la saga est dans PostgreSQL | Si un réplica tombe, un autre peut terminer le travail. |
| `COMPLETED` est écrit dans la même transaction que la commande | On ne peut pas avoir une commande sans saga terminée, ni l'inverse. |
| Réserver et libérer avec l'`orderId` | Répéter l'appel ne change rien : le stock n'est jamais rendu deux fois. |
| Reprise automatique toutes les 30 s | Si Inventory est arrêté, la compensation est refaite plus tard. |
| Une saga compensée refuse la commande | Une réponse très en retard ne peut pas créer une commande sans stock. |

## Problem 3 — Interroger plusieurs microservices

### Q12

**a. Pourquoi ne pas lire directement les bases des autres ?** Le dashboard dépendrait de leurs tables : si Inventory renomme une colonne, le dashboard casse. Il contournerait aussi leurs règles métier, et devrait connaître une technologie par service.

**b. CQRS** sépare l'écriture et la lecture. Chaque service écrit dans sa base et publie un événement. Le dashboard lit une base à part, le *Read Model*, déjà préparée pour l'affichage. Le compromis : les données ont un petit retard (environ 1 seconde dans nos tests).

**c. Informations affichées** : commandes par statut, chiffre d'affaires payé, stock par produit et stock faible, expéditions par statut.

### Q13 — Événements d'Orders ([`outbox.py`](../services/orders/outbox.py))

**a. Opérations qui modifient le dashboard**

| Opération | SQL | Événement |
|---|---|---|
| Créer une commande | `INSERT` | `OrderCreated` |
| Changer le statut | `UPDATE` | `OrderStatusChanged` |
| Annuler | `UPDATE` | `OrderStatusChanged` vers `CANCELLED` (manquait avant ce lab) |
| Supprimer | — | Aucun : une commande n'est jamais supprimée |

**b. Publication avec une *outbox*.** Avant, Orders enregistrait la commande puis envoyait l'événement ; si Kafka était arrêté, l'événement était perdu. Maintenant, l'événement est écrit dans la table `order_outbox`, dans la **même transaction** que la commande. Un thread l'envoie ensuite à Kafka.

| Décision | Pourquoi |
|---|---|
| Même transaction | La commande et son événement sont enregistrés ensemble, ou pas du tout. |
| Supprimer la ligne seulement après confirmation de Kafka | Aucun événement perdu. Il peut arriver deux fois ; le consommateur l'ignore grâce à `eventId`. |
| Un seul réplica publie à la fois | L'ordre des événements est gardé. |
| Clé Kafka = `orderId` | Les événements d'une commande restent dans la même partition, donc dans l'ordre. |

### Q14 — Dashboard

**a et b.** Le Read Model et son consommateur Kafka sont dans le service `dashboard` d'Amal (PR #51), commun à l'équipe.

**c.** J'ai ajouté la route `/api/dashboard` dans l'API Gateway ([`routes.py`](../services/api-gateway/routes.py)). Le frontend garde ainsi une seule adresse : `GET http://localhost:8080/api/dashboard`.

## Test final (23/12/2026)

Avec mes services, Inventory et Dashboard d'Amal, Catalog, Payments, Shipping, Kafka et RabbitMQ dans Docker Compose, et **2 réplicas d'Orders**. Tous les appels passent par le Gateway.

| Test | Résultat |
|---|---|
| Commande → paiement → livraison | `DELIVERED`, visible dans le dashboard en moins d'une seconde |
| Annulation | Stock rendu, `CANCELLED` dans le dashboard |
| Enregistrement de la commande bloqué exprès | 500, stock 25 → 25, saga `COMPENSATED`, aucune commande |
| Inventory bloqué pendant la réservation | 504, stock 25 → 25, saga `COMPENSATED` |
| Kafka arrêté | Commande acceptée (201) ; l'événement arrive au dashboard après le redémarrage de Kafka |
| Base d'Analytics arrêtée | Aucun événement perdu : 26 dans Analytics, 26 dans le dashboard |
| Tests automatiques | Orders 16, Analytics 4, Gateway 70 : tous réussis |

La reprise après la panne d'un réplica est vérifiée par les tests automatiques d'Orders, pas dans Docker.
Les fichiers Kubernetes du Lab 7 utilisent encore les images 1.0 (SQLite).
