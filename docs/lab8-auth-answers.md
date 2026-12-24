# Lab 8 — Gestion des données : service Auth (Youssef)

**Base choisie :** PostgreSQL 17 · **Tests :** 23/12/2026, Docker Desktop
**Code :** [`database.py`](../services/auth/database.py), [`auth_service.py`](../services/auth/auth_service.py), [`compose.yaml`](../compose.yaml)
**Preuves :** [`lab8-evidence/youssef/`](lab8-evidence/youssef/)

> Les preuves viennent de mon [dépôt individuel](https://github.com/youssefelalem/msoa-labs-youssef), où Auth tourne seul avec 3 réplicas et le port 5436. Le code d'Auth est le même ; seul le port de la base change ici (5437), car 5436 est pris par Payments.

Auth gère deux types de données : les **comptes** (`users`) et les **sessions** (`sessions`).

## Problem 1 — Choisir et mettre en place la base

### Q1 — Stratégie de réplication : Single-Leader

Toutes les écritures passent par un seul nœud (le leader), et les followers recopient ses données.

- **Pourquoi ce choix :** un e-mail doit être unique. Avec un seul leader, un seul nœud vérifie cette règle.
- **Multi-Leader :** deux leaders pourraient accepter le même e-mail en même temps. Il faudrait ensuite supprimer un des deux comptes.
- **Leaderless :** même problème, car deux inscriptions simultanées peuvent réussir sur des nœuds différents.
- **Charge :** Auth lit beaucoup plus (`login`, `me`) qu'il n'inscrit de comptes. Un seul leader suffit pour les écritures.

### Q2 — Réplication synchrone

Le leader confirme une écriture après la réponse d'au moins un follower.

| | Synchrone (choisi) | Asynchrone |
|---|---|---|
| Performance | Écriture plus lente : un aller-retour réseau en plus. Acceptable, car bcrypt domine déjà le temps d'un `login`. | Écriture plus rapide |
| Cohérence | Un compte ou un logout confirmé existe sur deux nœuds | Une écriture confirmée peut être perdue si le leader tombe |
| Disponibilité | Si aucun follower synchrone ne répond, les écritures attendent. Deux followers réduisent ce risque. | Les écritures continuent sans follower |

Le mode synchrone garantit que la donnée est **enregistrée** sur le follower, pas qu'elle y est déjà visible en lecture. Les lectures critiques (Q3a) se font donc sur le leader.

> La réplication est ici un choix d'architecture. Dans ce lab, je lance **un seul** nœud PostgreSQL.

### Q3 — Niveau de cohérence

**a. Cohérence forte nécessaire**

| Opération | Risque avec une donnée ancienne |
|---|---|
| `register` | Deux comptes avec le même e-mail |
| `login` | Un compte qui vient d'être créé est refusé, ou un ancien mot de passe est accepté |
| `logout`, puis vérification du jeton par `me` | Un jeton déconnecté fonctionne encore |

**b. Cohérence à terme acceptable**

- Afficher le nom de l'utilisateur dans l'interface : un ancien nom pendant une seconde ne pose pas de problème.
- Compter les utilisateurs pour des statistiques.

### Q4 — CAP : CP

Pendant une coupure réseau, Auth choisit la **cohérence** plutôt que la disponibilité.

**Exemple :** le réseau est coupé entre les nœuds A et B. Deux personnes s'inscrivent avec `sara@test.com`, une sur A et l'autre sur B.
- **AP :** les deux inscriptions réussissent. Au retour du réseau, il y a deux comptes pour un seul e-mail.
- **CP :** seul le côté du leader accepte. L'autre répond une erreur, et la personne réessaie plus tard.

Une erreur temporaire est moins grave qu'un compte en double ou qu'un jeton révoqué encore accepté. Dans mon code, Auth répond `503 Database unavailable.` quand la base ne répond pas.

### Q5 — Choix de la base

**a. PostgreSQL**

| Besoin d'Auth | Réponse de PostgreSQL |
|---|---|
| E-mail unique | Contrainte `UNIQUE`, valable pour tous les réplicas |
| Opérations complètes ou annulées | Transactions ACID |
| Lien session → utilisateur | Clé étrangère : supprimer un compte supprime ses sessions |
| Q1 et Q2 | Réplication single-leader, synchrone ou asynchrone |

- **MongoDB** convient à des documents de structure variable. Ici, tous les comptes ont les mêmes champs.
- **Cassandra** (leaderless) convient à de très gros volumes d'écriture, ce qui n'est pas le cas d'Auth.
- **Redis** serait rapide pour les sessions, mais ajouterait une deuxième base à gérer.

**b. Limites**

- Un seul leader accepte les écritures : pour en absorber plus, il faut une machine plus puissante ou un sharding, qui n'est pas intégré.
- Le basculement automatique vers un follower demande un outil en plus, par exemple Patroni.
- C'est un serveur à administrer, alors que SQLite était un simple fichier.
- Si la base s'arrête, tous les réplicas d'Auth sont touchés.

### Q6 — Conteneur et volume persistant

```bash
docker compose up -d --wait auth-db
```

- Image : `postgres:17`, téléchargée depuis Docker Hub.
- Volume : `auth-pgdata`, monté sur `/var/lib/postgresql/data`.
- Port : `127.0.0.1:5437`, accessible seulement depuis ma machine.

**Test :** j'ai créé un compte, supprimé **tous** les conteneurs avec `docker compose down`, puis tout relancé. Le compte et la session existent toujours. `docker compose down -v` supprimerait aussi le volume, donc les données.

### Q7 — Migration depuis SQLite ([`migrate_sqlite_to_postgres.py`](../services/auth/migrate_sqlite_to_postgres.py))

```bash
python migrate_sqlite_to_postgres.py --sqlite db/auth.db
```

1. Lire les utilisateurs dans SQLite, en lecture seule.
2. Les insérer dans PostgreSQL dans **une seule transaction**.
3. Relire chaque ligne et la comparer à l'original. En cas de conflit, tout est annulé.

**Résultat :** 3 utilisateurs sur 3 copiés à l'identique. Une deuxième exécution ne crée aucun doublon ([sortie](lab8-evidence/youssef/q7-migration.txt)). Les hachages sont copiés tels quels, donc chacun garde son mot de passe. Les e-mails sont masqués dans la sortie, et `auth.db` n'est pas modifié.

Les sessions ne sont pas migrées : elles étaient en mémoire. Les utilisateurs doivent se reconnecter une fois.

### Q8 — Adaptation du code

| Avant | Après |
|---|---|
| Fichier SQLite dans chaque conteneur | Une base commune, choisie par `AUTH_DATABASE_URL` |
| Une connexion ouverte à chaque requête | Pool de connexions |
| `SELECT`, puis `INSERT` si l'e-mail est libre | `INSERT` direct ; la contrainte `UNIQUE` décide, sinon `409` |
| Sessions dans un dictionnaire Python | Table `sessions` ; seul le SHA-256 du jeton est stocké |
| Session sans date de fin | Expiration après 24 h (`AUTH_SESSION_TTL_HOURS`) |

**Les 4 endpoints n'ont pas changé.** J'ai envoyé les mêmes 8 appels à l'ancienne image (SQLite) et à la nouvelle : mêmes codes HTTP, mêmes champs et mêmes messages d'erreur. Il y a deux ajouts : `GET /health` et l'erreur `503` si la base est arrêtée.

**Problème du Lab 7 corrigé.** Avant, un jeton créé par un réplica était refusé (`401`) par les autres. Maintenant, les 3 réplicas partagent les sessions : 13 appels `me` répartis sur les trois donnent **13 fois 200**.

![3 réplicas d'Auth et PostgreSQL](lab8-evidence/youssef/q6-q8-postgres-3-replicas.jpg)

**Vérifications**

| Test | Résultat |
|---|---|
| Tests automatiques sur un vrai PostgreSQL | 22 réussis |
| 8 inscriptions simultanées avec le même e-mail | 1 acceptée, 7 refusées (`409`) |
| Suppression des conteneurs | Compte et session conservés |
| Base arrêtée | `503`, Auth reste actif |
| Base relancée | Auth se reconnecte sans redémarrage |

Sortie complète : [`q6-q8-verification.txt`](lab8-evidence/youssef/q6-q8-verification.txt). Script du test : [`verify_lab8.py`](https://github.com/youssefelalem/msoa-labs-youssef/blob/main/docs/lab8-evidence/verify_lab8.py).

**Limite :** les manifests Kubernetes du Lab 7 utilisent encore l'image `1.0` avec SQLite. Le Lab 8 est testé avec Docker Compose.

## Problems 2 et 3 — Saga et CQRS

- **Saga (Q9–Q11) :** Auth ne participe pas à la commande. Cette partie concerne Orders, Inventory, Payments et Shipping.
- **Q13 :** le dashboard de l'équipe affiche les commandes, le chiffre d'affaires, le stock et les expéditions. Il n'utilise aucune donnée d'Auth, donc Auth ne publie pas d'événement.
