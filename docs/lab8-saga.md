# Lab 8 - Problem 2 : transactions distribuées (passer une commande)

## Q9. a-b. Services et transactions locales
| Service | Transaction locale |
|---|---|
| Orders | enregistre la saga, puis la commande (PENDING_PAYMENT) |
| Inventory | réserve le stock et mémorise la réservation par orderId |
| Payments | enregistre le paiement, puis demande à Orders de passer à PAID |
| Shipping | crée l'expédition (message RabbitMQ après le paiement) |

Catalog participe en lecture seule (nom et prix).

## c. En cas d'échec
Sans compensation, les transactions déjà validées restent : par exemple, le stock est réservé
alors que la commande n'existe pas, ou un paiement existe pour une commande non payée.

## d. Compensations
| Échec | Compensation |
|---|---|
| Réservation refusée | rien à annuler |
| Réservation sans réponse (timeout) | libérer la réservation de cet orderId |
| Enregistrement de la commande | libérer le stock |
| Passage à PAID | supprimer le paiement (déjà dans Payments) |
| Annulation de la commande | libérer le stock |
| Expédition | pas d'annulation : le message est rejoué (service RabbitMQ ou Orders indisponible) |

## Q10. Choix : Orchestration
La création de commande est une suite d'appels synchrones dont le client attend le résultat, et
Orders la pilote déjà. L'orchestrateur rend l'ordre des étapes et les compensations visibles au
même endroit et facilite la reprise. Limite : Orders devient plus central. La chorégraphie
(événements Kafka) réduirait ce couplage, mais le suivi d'une commande serait plus difficile.

## Q11. Implémentation
- `services/orders/saga.py` : état de la saga (STARTED, COMPLETED, COMPENSATING, COMPENSATED),
  compensation et reprise toutes les 30 s.
- `services/inventory/stock_logic.py` : reserve et release idempotents par orderId ; un release
  arrivé avant le reserve bloque la réservation tardive.
- `proto/inventory.proto` : champ `orderId` ajouté à `StockRequest`.

Portée : l'orchestrateur couvre la création de la commande. Le paiement et l'expédition gardent
leur fonctionnement existant.
