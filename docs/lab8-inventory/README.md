# LAB 8 – DATA MANAGEMENT IN MICROSERVICES
## Problem 1 – Adopting a New Database Technology

**Module :** Microservice-oriented Architectures  
**Professor :** Zouheir BANOU  
**Program :** Master Big Data & Data Science  
**Microservice :** Inventory  
**Database selected :** PostgreSQL

---

# 1. Introduction

Dans les laboratoires précédents, le microservice Inventory utilisait SQLite pour gérer les informations relatives aux stocks des produits.

Cependant, l'utilisation de bases de données locales devient problématique lorsque plusieurs réplicas d'un même microservice sont déployés sur un cluster. Chaque instance peut posséder son propre fichier SQLite, ce qui complique la synchronisation des données.

L'objectif de ce travail est de migrer le microservice Inventory de SQLite vers PostgreSQL afin de centraliser la gestion des données, améliorer la gestion des transactions concurrentes et préparer le service à un déploiement distribué.

# PART I – TECHNOLOGY CHOICE

## Question 1 – Replication strategy

**Chosen strategy: Single-Leader Replication**

Pour le microservice Inventory, nous choisissons une stratégie de réplication Single-Leader.

Dans cette architecture, un nœud principal (Leader) reçoit les opérations d'écriture, tandis que les réplicas peuvent participer à la lecture selon la configuration choisie.

Cette stratégie est adaptée à Inventory car plusieurs commandes peuvent essayer de réserver simultanément les mêmes produits.

En centralisant les écritures, il devient plus facile de contrôler les modifications du stock et de limiter les conflits entre les différentes instances.

**Justification:**
- Centralisation des opérations d'écriture.
- Réduction des conflits entre les mises à jour concurrentes.
- Gestion plus simple des réservations de stock.
- Architecture relativement simple à administrer.

## Question 2 – Synchronous or asynchronous replication

**Chosen approach: Synchronous Replication**

Nous privilégions la réplication synchrone pour les données critiques du stock.

Lorsqu'une écriture est effectuée, sa confirmation peut attendre que les réplicas synchrones concernés confirment également la réception ou l'enregistrement de la transaction, selon la configuration PostgreSQL.

**Performance:** La réplication synchrone peut augmenter la latence des écritures à cause de l'attente des confirmations.

**Consistency:** Elle permet de renforcer la cohérence des données entre le nœud principal et les réplicas synchrones.

**Availability:** Si un réplica synchrone devient indisponible, certaines écritures peuvent être bloquées ou retardées.

Ce compromis est acceptable pour les opérations critiques de réservation, car la cohérence du stock est prioritaire.

*Remarque : cette décision représente une stratégie d'architecture cible. Le déploiement d'un seul conteneur PostgreSQL ne constitue pas, à lui seul, une configuration de réplication synchrone.*

## Question 3 – Consistency guarantees

### a. Operations requiring strong consistency

Les opérations suivantes nécessitent une cohérence forte :

- Consultation du stock disponible avant une réservation.
- Réservation d'une quantité de produits.
- Libération d'une quantité réservée.
- Mise à jour de la quantité disponible.

Ces opérations doivent garantir que les quantités restent correctes, même lorsque plusieurs commandes sont traitées simultanément.

Par exemple, si une seule unité est disponible, deux commandes ne doivent pas pouvoir réserver simultanément cette même unité.

### b. Operations accepting eventual consistency

Certaines opérations peuvent accepter une cohérence éventuelle :

- Production des statistiques de stock.
- Affichage des tableaux de bord analytiques.
- Génération des rapports historiques.
- Agrégation des événements de stock.

Un léger retard dans la mise à jour de ces informations n'affecte pas directement les opérations de réservation.

## Question 4 – CAP theorem

En cas de partition réseau, nous privilégions la **Consistency (C)** pour les opérations critiques du microservice Inventory.

Prenons l'exemple d'un produit dont le stock disponible est égal à une unité.

Deux commandes tentent de réserver cette dernière unité au même moment. Si deux réplicas acceptent indépendamment les réservations sans coordination, une incohérence peut apparaître.

Il est donc préférable de refuser temporairement une opération lorsque la cohérence ne peut pas être garantie, plutôt que de confirmer plusieurs réservations pour une seule unité disponible.

**Conclusion:** Pour les opérations critiques du stock, la cohérence est prioritaire sur la disponibilité pendant une partition réseau.

## Question 5 – Database technology selection

### a. Selected technology: PostgreSQL

Après comparaison des technologies proposées, nous avons choisi PostgreSQL pour le microservice Inventory.

Les principales raisons sont :

- **Relational model:** adapté à la gestion structurée des produits et des stocks.
- **SQL:** langage standard pour manipuler les données relationnelles.
- **ACID transactions:** garantit l'intégrité des opérations transactionnelles.
- **Strong consistency:** permet de gérer les opérations critiques de manière cohérente.
- **Joins:** facilite les requêtes relationnelles.
- **Replication:** prend en charge plusieurs stratégies de réplication.
- **Low resource requirements:** adapté à un environnement de développement et de test.

PostgreSQL constitue donc un choix pertinent pour assurer la fiabilité des opérations de gestion du stock.

### b. Limitations and trade-offs

Malgré ses avantages, PostgreSQL présente certaines limites :

- La réplication et la haute disponibilité nécessitent une configuration supplémentaire.
- La réplication synchrone peut augmenter la latence des écritures.
- Le sharding natif n'est pas disponible comme fonctionnalité intégrée.
- La gestion d'un cluster PostgreSQL nécessite une administration supplémentaire.

Le choix de PostgreSQL représente donc un compromis entre cohérence des données, fiabilité transactionnelle et complexité de déploiement.

---

# PART II – MIGRATION

## Question 6 – PostgreSQL deployment with Docker

L'objectif de cette étape est de déployer PostgreSQL dans un conteneur Docker et d'associer un volume persistant afin de conserver les données après le redémarrage ou la recréation du conteneur.

**Database selected:** PostgreSQL

**Container name:** `inventory-postgres`

**Host port:** `5433`

**Container port:** `5432`

**Persistent storage:** Docker volume

Le volume persistant permet de conserver les fichiers de la base de données indépendamment du cycle de vie du conteneur.

### Commands

```powershell
docker pull postgres:16
```

```powershell
docker volume create inventory-postgres-data
```

Exemple de commande de lancement :

```powershell
docker run -d `
  --name inventory-postgres `
  -e POSTGRES_USER=inventory_user `
  -e POSTGRES_PASSWORD=YOUR_PASSWORD `
  -e POSTGRES_DB=inventory_db `
  -p 5433:5432 `
  -v inventory-postgres-data:/var/lib/postgresql/data `
  postgres:16
```

*Note: conserver les paramètres de connexion réellement utilisés dans l'environnement du projet. Ne pas publier un véritable mot de passe dans le dépôt Git.*

### Verification

```powershell
docker ps --filter "name=inventory-postgres"
```

```powershell
docker inspect inventory-postgres --format '{{json .Mounts}}'
```

**Screenshot to include:**
- `Q6-PostgreSQL-Container.png`
- `Q6-Persistent-Volume.png`

## Question 7 – SQLite to PostgreSQL data migration

L'objectif de cette étape est de transférer les données de la base SQLite existante vers PostgreSQL.

Un script Python dédié a été ajouté :

`services/inventory/migrate_sqlite_to_postgres.py`

Le schéma PostgreSQL est défini dans :

`services/inventory/db/schema.postgres.sql`

La migration doit conserver les données existantes du stock, notamment les identifiants des produits et leurs quantités.

### Migration procedure

1. Vérifier que la base SQLite source contient les données.
2. Vérifier que le conteneur PostgreSQL fonctionne.
3. Exécuter le script de migration.
4. Vérifier que les données ont été transférées correctement.
5. Comparer les résultats entre SQLite et PostgreSQL.

### Verification

La migration est considérée comme validée lorsque les données présentes dans PostgreSQL correspondent aux données de la base SQLite source.

**Screenshots to include:**
- `Q7-SQLite-Source-Data.png`
- `Q7-Migration-Execution.png`
- `Q7-PostgreSQL-Data.png`

## Question 8 – Adaptation of the data access layer

Après la migration, la couche d'accès aux données du microservice Inventory a été adaptée pour communiquer avec PostgreSQL au lieu de SQLite.

Les principaux fichiers concernés sont :

| File | Role |
|---|---|
| `database.py` | Gestion de la connexion à PostgreSQL |
| `stock_logic.py` | Logique métier de gestion du stock |
| `grpc_server.py` | Gestion des opérations Inventory via gRPC |
| `requirements.txt` | Dépendances Python |
| `tests/conftest.py` | Configuration des tests |

L'objectif est de conserver les fonctionnalités existantes tout en modifiant le système de persistance.

### Functionalities preserved

- Consultation du stock d'un produit.
- Vérification de la disponibilité.
- Réservation du stock.
- Libération du stock.
- Communication REST.
- Communication gRPC.

### Tests

Les tests automatisés du microservice ont été exécutés pour vérifier le fonctionnement des endpoints REST et des opérations gRPC après l'adaptation de la couche d'accès aux données.

**Résultat observé : 19 tests réussis.**

Cette validation confirme le passage des tests exécutés. Elle doit être accompagnée des résultats de migration et de persistance pour démontrer l'ensemble du fonctionnement.

**Screenshots to include:**
- `Q8-PostgreSQL-Connection.png`
- `Q8-REST-Tests.png`
- `Q8-gRPC-Tests.png`

---

# 3. Conclusion

Dans ce premier problème du Lab 8, nous avons étudié les stratégies de réplication, les garanties de cohérence et les compromis liés au choix d'une technologie de gestion des données.

PostgreSQL a été sélectionné pour le microservice Inventory grâce à son modèle relationnel, ses transactions ACID et ses mécanismes de gestion de la concurrence.

La migration depuis SQLite et l'adaptation de la couche d'accès aux données permettent de préparer le microservice à une architecture distribuée reposant sur une base de données centralisée.

Les tests REST et gRPC exécutés permettent de vérifier la préservation des fonctionnalités existantes après cette adaptation.

**End of Problem 1 – Inventory Microservice**