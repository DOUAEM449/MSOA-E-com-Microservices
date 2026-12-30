# Lab 8 - Problem 3 : interroger les données de plusieurs microservices

## Q12
**a.** Lire directement la base d'un autre service crée un couplage à son schéma, contourne ses
règles métier et empêche de changer de technologie de base de données.

**b.** CQRS sépare l'écriture et la lecture. Chaque service reste propriétaire de ses écritures et
publie des événements ; le dashboard lit un Read Model construit à partir de ces événements. Les
données affichées sont donc cohérentes à terme (léger retard possible).

**c.** Stock par produit et stock faible (< 10), commandes par statut, chiffre d'affaires payé,
expéditions par statut.

## Q13. Opérations d'Inventory qui modifient le dashboard
| Opération | SQL |
|---|---|
| Migration / ajout d'un produit | INSERT |
| Réservation et libération | UPDATE |
| Suppression (aucun endpoint aujourd'hui) | DELETE |

Un trigger écrit chaque changement dans `stock_outbox` dans la même transaction. `outbox.py`
publie `StockChanged` dans Kafka et ne supprime la ligne qu'après confirmation : un événement
n'est pas perdu si Kafka est arrêté. Il peut arriver deux fois ; le consommateur l'ignore.

## Q14
Service `services/dashboard` (port 8088), base PostgreSQL dédiée, consommateur Kafka
(groupe `dashboard-service`), endpoint `GET /api/dashboard`.

Pour publier l'état actuel du stock une première fois :
`UPDATE stock SET quantity = quantity;`
