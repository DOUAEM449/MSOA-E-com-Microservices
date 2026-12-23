# Lab 8 — Gestion des données : service Payments (Taha)

Code : [`services/payments/`](../) · base : service `payments-db` de [`compose.yaml`](../../../compose.yaml) · preuves : [`evidence/lab8/`](evidence/lab8/)

Tests dans Docker avec PostgreSQL 16, RabbitMQ, Kafka et les vrais services : le 17/12/2026 (Q6 à Q11), puis le 23/12/2026 avec la Saga et le dashboard de l'équipe (Q13, Q14).

| Questions | État |
|---|---|
| Q1 à Q8 (choix et migration) | fait pour Payments |
| Q9, Q10 | point de vue de Payments ; réponses de l'équipe : `docs/lab8-saga.md` (PR 50), `docs/lab8-orders-answers.md` (PR 52) |
| Q11 (Saga) | fait côté Payments ; orchestrateur dans Orders : PR 50 et 52. **Il n'appelle pas encore le remboursement** |
| Q12 | point de vue de Payments ; réponse de l'équipe : `docs/lab8-cqrs.md` (PR 51) |
| Q13 (événements Kafka) | fait pour Payments |
| Q14 (Read Model et endpoint du dashboard) | service `dashboard` de l'équipe (PR 51), testé avec Payments |

## Problem 1 — Part I : choix de la technologie

### Q1 — Stratégie de réplication : **Single-Leader**

La règle la plus importante de Payments est : *une commande n'est payée qu'une fois*. Elle repose sur la contrainte `UNIQUE(order_id)`, qui n'est fiable que si **un seul nœud** décide de l'ordre des écritures.

- **Multi-Leader** : deux leaders peuvent accepter en même temps un paiement pour la même commande. Le conflit n'est découvert qu'après, quand le client a déjà été débité deux fois.
- **Leaderless** : même risque, sauf à utiliser des écritures conditionnelles coûteuses. Son avantage, un très grand débit d'écriture, est inutile ici : une commande produit un paiement et au plus un remboursement.

### Q2 — Réplication **synchrone**

| Critère | Synchrone (choisi) | Asynchrone |
|---|---|---|
| Cohérence | un paiement confirmé existe déjà sur un second nœud | si le leader tombe, les derniers paiements confirmés peuvent disparaître |
| Performance | chaque écriture attend un aller-retour réseau de plus | écriture plus rapide |
| Disponibilité | les écritures se bloquent si aucun réplica synchrone ne répond | le leader continue seul |

Perdre un paiement confirmé est plus grave qu'attendre quelques millisecondes. Avec deux réplicas et `synchronous_standby_names = 'ANY 1 (r1, r2)'`, une seule confirmation suffit : la panne d'un réplica ne bloque pas les paiements.

> Dans ce lab, `payments-db` est une **instance unique** : la réplication est un choix d'architecture, elle n'est pas déployée.

### Q3 — Garanties de cohérence

**a. Cohérence forte**
- Enregistrer un paiement (unicité par commande).
- Passer un paiement de `PENDING` à `SUCCESS`, puis à `REFUNDED` : une seule requête doit réussir chaque transition.
- Lire le paiement juste avant un remboursement.

**b. Cohérence à terme acceptable**
- `GET /api/payments` (historique).
- Les chiffres du dashboard.
- L'affichage du paiement dans « Mes commandes » : un retard d'une seconde ne fausse aucune décision.

### Q4 — CAP : **cohérence** avant disponibilité (CP)

Exemple : le réseau se coupe entre deux groupes de nœuds. Le client paie la commande `C1`, la réponse se perd, il clique encore et sa seconde requête arrive dans l'autre groupe.

- **Choix AP** : le second groupe ne connaît pas le premier paiement, il accepte. Le client paie deux fois.
- **Choix CP** : le groupe sans leader refuse (`503`). Le client réessaie plus tard et n'est débité qu'une fois.

Une vente retardée se rattrape, un double débit non. Le service applique ce choix : base arrêtée, `POST /api/payments` répond `503` et la commande reste `PENDING_PAYMENT` ([scénario G](evidence/lab8/q11-saga.txt)).

### Q5 — Technologie : **PostgreSQL**

**a. Justification**

| Besoin de Payments | PostgreSQL |
|---|---|
| Single-leader, synchrone (Q1, Q2) | réplication native, synchrone si on la configure |
| `UNIQUE`, `CHECK`, changements d'état atomiques | ACID complet |
| Montants exacts | type `NUMERIC` (SQLite stockait un `REAL`) |
| Données relationnelles simples, déjà en SQL | migration directe |
| Peu de ressources sur le cluster | complexité et ressources faibles |

- **Cassandra** : orientée AP, transactions limitées. Contraire à Q4.
- **MongoDB** : possible (CP, index unique), mais le modèle document n'apporte rien à une table de 6 colonnes fixes.
- **CockroachDB** : très bonne cohérence et sharding natif, mais plus lourde. Elle deviendrait intéressante avec un volume qu'un seul leader ne peut plus écrire.

**b. Limites et compromis**
- Pas de sharding natif : toutes les écritures passent par un seul leader.
- Le basculement automatique demande un outil externe (Patroni, par exemple). Sans lui, les paiements s'arrêtent pendant la panne du leader.
- La réplication synchrone ralentit chaque écriture.
- Un serveur de plus à exploiter (sauvegardes, mot de passe, mises à jour), alors que SQLite était un simple fichier.

## Problem 1 — Part II : migration

Preuves : [`q6-q8-postgresql.txt`](evidence/lab8/q6-q8-postgresql.txt)

### Q6 — Conteneur et volume persistant

```bash
docker pull postgres:16-alpine
docker compose up -d --wait payments-db
```

Le volume nommé `payments-pgdata` est monté sur `/var/lib/postgresql/data`. Vérifié : conteneur détruit (`docker rm -f`) puis recréé, les données sont toujours là, et Payments se reconnecte sans redémarrage.

Le port n'est publié que sur la machine locale (`127.0.0.1:5436`), pour les tests et la migration. Le mot de passe se change avec `PAYMENTS_DB_PASSWORD` dans `.env`.

### Q7 — Migration des données : [`migrate_sqlite.py`](../migrate_sqlite.py)

```bash
# base SQLite fournie
docker compose run --rm --no-deps -v "./services/payments/db:/sqlite:ro" payments python migrate_sqlite.py /sqlite/payments.db
```

Dans Git Bash, lancer d'abord `export MSYS_NO_PATHCONV=1`.

Pour reprendre les paiements faits pendant le Lab 6, on remplace `./services/payments/db` par l'ancien volume Docker (`<projet>_payments-data`).

| SQLite | PostgreSQL | Raison |
|---|---|---|
| `amount REAL` | `NUMERIC(12,2)` | montants exacts : `0.1 + 0.2` donne `0.30` |
| `created_at TEXT` | `TIMESTAMPTZ` | vraie date en UTC, comparable et triable |
| — | `updated_at TIMESTAMPTZ` | depuis quand un paiement est `PENDING` (Q11) |

- Le fichier SQLite est ouvert en lecture seule.
- Tout est copié dans **une transaction** : toutes les lignes ou aucune.
- Relancer le script est sans danger : il ne touche pas aux lignes déjà copiées.

Résultat : 1 paiement lu, 1 copié ; au second lancement, 0 copié et 1 déjà présent.

### Q8 — Couche d'accès aux données

- [`database.py`](../database.py) : pool de connexions `psycopg` 3, adresse dans `DATABASE_URL`, création de la table au démarrage.
- [`payments_service.py`](../payments_service.py) : une fonction par transaction locale.
- Les endpoints existants, leur JSON et leurs codes d'erreur sont conservés : les 16 tests de `test_payments.py` n'ont changé que par l'adresse de la base. S'ajoutent le statut `PENDING` (visible quelques instants), deux messages `503` et l'endpoint de remboursement.

Plusieurs réplicas partagent maintenant la base sans partager de fichier. Vérifié avec 2 réplicas : 6 paiements simultanés de la même commande donnent toujours **un `201` et cinq `409`** (5 commandes sur 5, scénario F).

> L'image `1.0` ignore `DATABASE_URL` et écrirait dans un fichier SQLite perdu avec le conteneur. `compose.yaml` demande donc l'image **`2.0`**.
>
> Le déploiement Kubernetes du Lab 7 utilise encore l'image `1.0` et SQLite. Il n'est pas modifié dans ce lab.

## Problem 2 — Transactions distribuées

### Q9 — Passer une commande

**a et b. Microservices et transactions locales**

| Ordre | Service | Transaction locale | Compensation (d) |
|---|---|---|---|
| 1 | Catalog | aucune (lecture des prix) | — |
| 2 | Inventory | réserver le stock | libérer le stock |
| 3 | Orders | créer la commande `PENDING_PAYMENT` | passer la commande à `CANCELLED` |
| 4 | **Payments** | enregistrer le paiement | **passer le paiement à `REFUNDED`** |
| 5 | Orders | passer la commande à `PAID` | passer la commande à `CANCELLED` |
| 6 | Shipping | créer l'expédition | annuler l'expédition |

**c. Si une transaction échoue après les autres.** Les transactions déjà validées restent en place, car aucun `ROLLBACK` ne traverse les services. Deux cas réels trouvés dans notre code :

1. **Annulation d'une commande payée.** Orders passe la commande à `CANCELLED` et libère le stock, mais le paiement restait `SUCCESS` : le client avait payé une commande annulée.
2. **Réponse perdue.** Orders passe la commande à `PAID`, mais sa réponse n'arrive pas. Payments 1.0 croyait à un échec et **supprimait** le paiement : la commande était payée, sans aucun paiement.

### Q10 — **Orchestration**, dans Orders

- Orders pilote déjà le début du processus (Catalog, puis Inventory) et possède l'état de la commande.
- Les étapes se suivent dans un ordre fixe. Avec la chorégraphie, cet ordre serait dispersé dans cinq services et difficile à suivre en cas de panne.
- Les compensations sont décidées à un seul endroit.

Compromis : Orders devient un point central. Il doit enregistrer l'avancement de la saga pour la reprendre après un redémarrage.

L'équipe a fait le même choix (PR 50 et 52). Il ne change rien pour Payments : le remboursement serait le même s'il était déclenché par un événement.

### Q11 — Implémentation côté Payments

Preuves avec les vrais services : [`q11-saga.txt`](evidence/lab8/q11-saga.txt) · tests : [`test_saga.py`](../tests/test_saga.py)

```
            Orders a passé la commande à PAID          commande annulée
PENDING ──────────────────────────────────▶ SUCCESS ──────────────────▶ REFUNDED
   │
   └── Orders a refusé ──▶ ligne supprimée (rien n'a été payé, le client peut réessayer)
```

**1. Transaction locale sans perte.** Le paiement est enregistré `PENDING` **avant** l'appel à Orders. Si la réponse se perd, Payments relit la commande :

- elle est `PAID` : le paiement devient `SUCCESS` ;
- Orders ne répond plus du tout : le paiement reste `PENDING` et le client reçoit `503`. Une tâche périodique (toutes les 15 s) reprend les paiements `PENDING` depuis plus de 30 s. Un seul réplica prend chaque paiement.

| Réponse d'Orders perdue (scénario D) | Commande | Paiement |
|---|---|---|
| Payments 1.0 | `PAID` | **supprimé** (`404`) |
| Payments 2.0 | `PAID` | `SUCCESS` |

Scénario E : Orders muet pendant 20 s, le paiement passe de `PENDING` à `SUCCESS` tout seul, environ 26 s après la réponse `503`.

Pour D et E, un petit proxy placé entre Payments et Orders supprime les réponses.

**2. Compensation** : `POST /api/payments/order/{orderId}/refund`

| Situation | Réponse | Que fait l'orchestrateur |
|---|---|---|
| paiement `SUCCESS`, commande `CANCELLED` | `200`, paiement `REFUNDED` | terminé |
| déjà remboursé | `200`, même réponse (idempotent) | terminé |
| aucun paiement | `404` | terminé, rien à compenser |
| commande non annulée | `409` | annuler d'abord la commande |
| paiement `PENDING` | `409` | réessayer plus tard |
| Orders ou la base indisponible | `503` | réessayer plus tard |

- La ligne est conservée (`REFUNDED`) et non supprimée : l'argent a circulé, l'historique doit le montrer.
- Payments vérifie que la commande est bien `CANCELLED`, car l'endpoint est accessible par la gateway.

**Reste à faire dans Orders** : l'orchestrateur (PR 50 et 52) couvre la commande et le stock, pas le paiement. La PR 52 le note comme limite connue. Dans `cancel_order`, après la libération du stock, il faut appeler cet endpoint et le réessayer jusqu'à `200` ou `404`. Tant que ce n'est pas fait, le remboursement n'est pas automatique : dans nos tests, l'appel est fait à la main.

## Problem 3 — CQRS et événements

### Q12 — Dashboard

**a. Pourquoi ne pas lire les bases des autres services**
- Le dashboard dépendrait de leurs tables : renommer une colonne de `payments` le casserait.
- Il contournerait les règles et la sécurité de chaque API.
- Les bases sont de technologies différentes : aucune jointure possible entre elles.
- Ses grosses requêtes ralentiraient les paiements.

**b. Apport de CQRS.** Les écritures restent dans chaque service (*commands*). Chaque changement est publié dans Kafka, et une base séparée (*Read Model*), déjà agrégée pour l'affichage, répond aux lectures (*queries*). Compromis : le dashboard a un léger retard.

**c. Informations à afficher**

| Information | Source |
|---|---|
| nombre de commandes par statut | Orders |
| **chiffre d'affaires encaissé, montant remboursé, paiements échoués, répartition par méthode** | **Payments** |
| produits les plus vendus | Orders |
| expéditions par statut | Shipping |

### Q13 — Événements publiés par Payments

Preuves : [`q13-kafka.txt`](evidence/lab8/q13-kafka.txt), [`q13-q14-outbox-dashboard.txt`](evidence/lab8/q13-q14-outbox-dashboard.txt) · tests : [`test_events.py`](../tests/test_events.py)

**a. Opérations concernées.** Topic `ecommerce-events`, clé `orderId`, même enveloppe qu'au Lab 4.

| Opération | Événement | `data` |
|---|---|---|
| `UPDATE` `PENDING` → `SUCCESS` | `PaymentCompleted` (Lab 4, inchangé) | `paymentId`, `amount`, `method` |
| `UPDATE` `SUCCESS` → `REFUNDED` | `PaymentRefunded` (nouveau) | `paymentId`, `amount`, `method` |
| `DELETE` d'un `PENDING` refusé | `PaymentFailed` (nouveau) | `paymentId`, `amount`, `method`, `reason` |

L'`INSERT` en `PENDING` ne publie rien : il ne change aucun chiffre du dashboard.

`PaymentCompleted` et `PaymentRefunded` ont été observés dans Kafka et reçus par Analytics sans modification de ce service. `PaymentFailed` est vérifié par les tests automatisés seulement.

**b. Publication : table *outbox*** ([`events.py`](../events.py)). Écrire dans PostgreSQL puis envoyer à Kafka sont deux opérations séparées : si Kafka ou le service s'arrête entre les deux, le paiement existe mais l'événement est perdu, et le chiffre d'affaires du dashboard reste faux.

1. La transaction qui change le paiement écrit aussi l'événement dans `payments_outbox` : les deux sont enregistrés, ou aucun.
2. Un thread lit cette table chaque seconde, envoie les événements dans l'ordre et supprime une ligne **seulement après** la confirmation de Kafka.
3. Avec plusieurs réplicas, `FOR UPDATE` fait attendre les autres : l'ordre des événements d'une commande est conservé.

Vérifié : Kafka arrêté, le paiement répond toujours `201` et l'événement attend dans la table. Payments est ensuite tué, puis tout redémarre : l'événement arrive au dashboard.

**Compromis.** L'événement arrive environ une seconde plus tard, et il peut être envoyé deux fois (*at least once*). Il garde alors le même `eventId`, que les consommateurs ignorent.

Le message RabbitMQ `ShipmentRequested` (Lab 4) n'utilise pas l'outbox : si RabbitMQ est arrêté, il est toujours perdu, comme prévu par le contrat du Lab 4.

### Q14 — Payments dans le dashboard de l'équipe

Le service `dashboard` (PR 51) lit les événements et répond sur `GET /api/dashboard`. Testé avec Payments, dans une fusion locale des deux branches :

| Action | Chiffre d'affaires du dashboard |
|---|---|
| paiement réussi (`PaymentCompleted`) | `+ amount` |
| commande annulée | `- amount` (le dashboard exclut les commandes `CANCELLED`) |
| `PaymentRefunded`, `PaymentFailed` | reçus, mais pas encore affichés |

Pour afficher le montant remboursé et les paiements échoués, il faut ajouter ces deux événements dans `services/dashboard/read_model.py`.

Les paiements migrés de SQLite (Q7) n'ont pas d'événement : ils n'apparaissent pas dans le dashboard.

## Lancer les tests

```bash
docker compose up -d --wait payments-db
cd services/payments
python -m pytest tests/ -v
```

57 tests réussis ([`pytest.txt`](evidence/lab8/pytest.txt)). Chaque test utilise son propre schéma PostgreSQL : les données de `public` ne sont pas touchées. Sans PostgreSQL, les tests qui en ont besoin sont ignorés.
