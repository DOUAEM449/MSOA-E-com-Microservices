# Contrat d'API — Payments Service

- URL de base : `http://localhost:8085`
- Format : JSON UTF-8
- URL interne (mTLS, Lab 9) : `https://localhost:8445` ; dans Compose et Kubernetes `https://payments-mtls:8445`
- Version : `3.0.0` (Lab 9 : JWT obligatoire, remboursement réservé à Orders ; les corps des requêtes et des réponses sont inchangés)
- Documentation interactive : `/docs` (Swagger UI)

---

## En-têtes requis

| En-tête        | Valeur                                       |
|----------------|----------------------------------------------|
| `Content-Type` | `application/json` (pour `POST /api/payments`) |
| `Accept`       | `application/json` (recommandé)              |
| `Authorization` | `Bearer <JWT>` (tous les endpoints sauf `/`, `/health` et le remboursement) |

---

## Accès (Lab 9)

Le JWT est signé par Auth en `RS256` (`iss` = `auth-service`, `aud` = `msoa-api`). Payments le vérifie avec la clé publique, sans appeler Auth. Contrat du jeton : [`docs/lab9-payments-answers.md`](docs/lab9-payments-answers.md), Q4b.

| Endpoint | Qui peut l'appeler |
|---|---|
| `GET /`, `GET /health` | tout le monde |
| `GET /api/payments` | rôle `ADMIN`, ou scope `payments:read` |
| `GET /api/payments/order/{orderId}` | le client qui a payé, rôle `ADMIN`, ou scope `payments:read` |
| `POST /api/payments` | le propriétaire de la commande (`sub` du jeton = `userId` de la commande) |
| `POST /api/payments/order/{orderId}/refund` | le service Orders, avec son certificat TLS, sur le port `8445` |

| Code | Condition | Message |
|---|---|---|
| `401` | Pas de jeton | `Authentication required` |
| `401` | Jeton expiré | `Token has expired` |
| `401` | Signature, émetteur, audience ou format incorrect | `Invalid token` |
| `403` | Identité connue, droits insuffisants | selon l'endpoint |

Les réponses `401` portent l'en-tête `WWW-Authenticate: Bearer`.

---

## Schéma d'erreur uniforme

Toutes les erreurs retournent un objet JSON avec une seule clé :

```json
{"message": "Description lisible de l'erreur"}
```

---

## Endpoints

### 1. `GET /health`

**Objet** : Vérifier que le service est actif.

| Élément            | Valeur         |
|--------------------|----------------|
| **Méthode HTTP**   | `GET`          |
| **URL**            | `/health`      |
| **Paramètres URL** | Aucun          |
| **Corps requis**   | Aucun          |
| **En-têtes**       | Aucun          |

**Réponse succès** — `200 OK` :

```json
{"status": "UP"}
```

---

### 2. `GET /api/payments`

**Objet** : Lister tous les paiements enregistrés (du plus récent au plus ancien).

| Élément            | Valeur             |
|--------------------|--------------------|
| **Méthode HTTP**   | `GET`              |
| **URL**            | `/api/payments`    |
| **Paramètres URL** | Aucun              |
| **Corps requis**   | Aucun              |
| **En-têtes**       | Aucun              |

**Réponse succès** — `200 OK` :

```json
[
  {
    "id": "payment-a1b2c3d4",
    "orderId": "order-demo-001",
    "amount": 16998,
    "method": "CARD",
    "status": "SUCCESS",
    "createdAt": "2026-11-18T12:00:00Z"
  }
]
```

**Schéma de réponse** :

| Champ       | Type     | Description                                   |
|-------------|----------|-----------------------------------------------|
| `id`        | `string` | Identifiant unique du paiement                |
| `orderId`   | `string` | Identifiant de la commande associée           |
| `amount`    | `number` | Montant total payé (lu depuis Orders)         |
| `method`    | `string` | Méthode de paiement (`CARD`, `CASH`, etc.)    |
| `status`    | `string` | Statut : `SUCCESS`, `FAILED`, `PENDING`, `REFUNDED` |
| `createdAt` | `string` | Date de création (ISO 8601 UTC)               |

---

### 3. `GET /api/payments/order/{orderId}`

**Objet** : Récupérer le paiement associé à une commande spécifique.

| Élément            | Valeur                               |
|--------------------|--------------------------------------|
| **Méthode HTTP**   | `GET`                                |
| **URL**            | `/api/payments/order/{orderId}`      |
| **Paramètres URL** | `orderId` (string, obligatoire) — ID de la commande |
| **Corps requis**   | Aucun                                |
| **En-têtes**       | Aucun                                |

**Réponse succès** — `200 OK` :

```json
{
  "id": "payment-a1b2c3d4",
  "orderId": "order-demo-001",
  "amount": 16998,
  "method": "CARD",
  "status": "SUCCESS",
  "createdAt": "2026-11-18T12:00:00Z"
}
```

**Erreurs** :

| Code  | Condition                       | Message exemple                              |
|-------|---------------------------------|----------------------------------------------|
| `404` | Aucun paiement pour cet orderId | `No payment found for order {orderId}`       |

---

### 4. `POST /api/payments`

**Objet** : Créer un paiement pour une commande. Le service vérifie auprès du service Orders que la commande existe et est en statut `PENDING_PAYMENT`, puis enregistre le paiement et met à jour le statut de la commande à `PAID`.

| Élément            | Valeur                |
|--------------------|-----------------------|
| **Méthode HTTP**   | `POST`                |
| **URL**            | `/api/payments`       |
| **Paramètres URL** | Aucun                 |
| **En-têtes**       | `Content-Type: application/json` |

**Schéma du corps de la requête** :

```json
{
  "orderId": "order-demo-001",
  "method": "CARD"
}
```

| Champ     | Type     | Obligatoire | Contrainte                                    |
|-----------|----------|-------------|-----------------------------------------------|
| `orderId` | `string` | Oui         | Non vide, doit correspondre à une commande existante |
| `method`  | `string` | Oui         | Non vide. Exemples : `CARD`, `CASH`           |

**Réponse succès** — `201 Created` :

```json
{
  "id": "payment-a1b2c3d4",
  "orderId": "order-demo-001",
  "amount": 16998,
  "method": "CARD",
  "status": "SUCCESS",
  "createdAt": "2026-11-18T12:01:00Z"
}
```

**Logique métier** :

1. Le service interroge Orders (`GET /api/orders/{orderId}`) pour récupérer la commande.
2. Vérifie que le statut est `PENDING_PAYMENT`.
3. Enregistre le paiement `PENDING` avec le montant `total` de la commande (jamais depuis le frontend).
4. Envoie un `PATCH /api/orders/{orderId}/status` avec `{"status": "PAID"}`.
5. Si la commande est `PAID`, le paiement devient `SUCCESS`.
6. Si Orders refuse, le paiement `PENDING` est supprimé et une erreur est retournée.
7. Si la réponse d'Orders est perdue, le paiement reste `PENDING` (`503`). Une tâche périodique lui donne son état final.

**Erreurs** :

| Code  | Condition                                   | Message exemple                                                     |
|-------|---------------------------------------------|---------------------------------------------------------------------|
| `400` | Champ `orderId` ou `method` manquant/vide   | `orderId is required` / `method is required`                        |
| `404` | Commande introuvable dans Orders            | `Order {orderId} not found`                                         |
| `409` | Commande pas en `PENDING_PAYMENT`           | `Order {orderId} is not pending payment (current: PAID)`            |
| `409` | Paiement en double pour la même commande    | `Payment already exists for order {orderId}`                        |
| `409` | Commande annulée entre GET et PATCH         | `Order {orderId} can no longer be paid`                             |
| `502` | Réponse inattendue du service Orders        | `Unexpected response from Orders service` / `Orders service could not mark the order as PAID, payment was not recorded` |
| `503` | Service Orders indisponible                 | `Orders service is unavailable`                                     |
| `503` | Réponse d'Orders perdue, paiement `PENDING` | `Payment for order {orderId} is being verified, check its status in a moment` |
| `503` | Base PostgreSQL indisponible                | `Payments database is unavailable`                                  |
| `500` | Erreur interne                              | `Internal server error`                                             |

---

### 5. `POST /api/payments/order/{orderId}/refund`

**Objet** : Rembourser le paiement d'une commande annulée (transaction de compensation de la saga, Lab 8). L'appel est **idempotent** : il peut être répété sans risque.

Réservé à Orders : sur `https://…:8445`, avec un certificat client dont le nom DNS est `orders`. Sans certificat reconnu, la connexion TLS est refusée. Avec un autre certificat, ou sur le port `8085`, la réponse est `403`.

| Élément            | Valeur                                  |
|--------------------|-----------------------------------------|
| **Méthode HTTP**   | `POST`                                  |
| **URL**            | `/api/payments/order/{orderId}/refund`  |
| **Paramètres URL** | `orderId` (string, obligatoire)         |
| **Corps requis**   | Aucun                                   |

**Réponse succès** — `200 OK` : le paiement avec `"status": "REFUNDED"`.

**Erreurs** :

| Code  | Condition                              | Pour l'orchestrateur       |
|-------|----------------------------------------|----------------------------|
| `404` | Aucun paiement pour cette commande     | rien à compenser           |
| `409` | Commande pas encore `CANCELLED`        | annuler d'abord la commande |
| `409` | Paiement encore `PENDING`              | réessayer plus tard        |
| `503` | Orders ou PostgreSQL indisponible      | réessayer plus tard        |

---

## Événements Kafka publiés

Topic `ecommerce-events`, clé `orderId`, enveloppe de `docs/LAB4_CONTRACTS.md` §3.

L'événement est écrit dans `payments_outbox` par la transaction qui change le paiement, puis envoyé à Kafka (environ 1 s plus tard, ou dès que Kafka est de nouveau disponible). Un événement peut arriver deux fois avec le même `eventId` : le consommateur doit ignorer un `eventId` déjà traité.

| `eventType`        | Publié quand                           | `data`                                    |
|--------------------|----------------------------------------|-------------------------------------------|
| `PaymentCompleted` | paiement `SUCCESS`                     | `paymentId`, `amount`, `method`           |
| `PaymentRefunded`  | paiement `REFUNDED`                    | `paymentId`, `amount`, `method`           |
| `PaymentFailed`    | Orders a refusé, paiement abandonné    | `paymentId`, `amount`, `method`, `reason` |

---

## Interactions avec les autres microservices

### Dépendances (Payments → Orders)

| Interaction                     | Méthode HTTP | Endpoint côté Orders              | Données échangées              |
|---------------------------------|-------------|-----------------------------------|--------------------------------|
| Récupérer une commande (paiement, remboursement) | `GET` | `/api/orders/{orderId}` | Objet Order (total, status)    |
| Mettre à jour le statut à PAID  | `PATCH`     | `/api/orders/{orderId}/status`    | `{"status": "PAID"}`           |

### Services qui consomment Payments

| Service consommateur | Endpoint consommé                     | Usage                               |
|----------------------|---------------------------------------|--------------------------------------|
| Frontend (React)     | `GET /api/payments/order/{orderId}`   | Afficher le statut de paiement       |
| Frontend (React)     | `POST /api/payments`                  | Déclencher le paiement d'une commande |
| Frontend (React)     | `GET /api/payments`                   | Lister l'historique des paiements     |

---

## Schéma de la base de données

```sql
CREATE TABLE payments (
    id         TEXT PRIMARY KEY,
    order_id   TEXT NOT NULL UNIQUE,
    amount     NUMERIC(12,2) NOT NULL CHECK (amount >= 0),
    method     TEXT NOT NULL,
    status     TEXT NOT NULL CHECK (status IN ('SUCCESS','FAILED','PENDING','REFUNDED')),
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    user_id    TEXT              -- Lab 9 : client qui a payé (vide pour les anciens paiements)
);

-- Événements en attente d'envoi à Kafka
CREATE TABLE payments_outbox (
    id    BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    event JSONB NOT NULL
);
```

---

## Tests de contrat

Les tests automatisés se trouvent dans `tests/test_payments.py` et couvrent :

- ✅ Health check
- ✅ Liste vide des paiements
- ✅ Création d'un paiement avec succès (201)
- ✅ Récupération d'un paiement par orderId (200)
- ✅ Paiement introuvable (404)
- ✅ Paiement en double (409)
- ✅ Commande introuvable (404)
- ✅ Commande pas en PENDING_PAYMENT (409)
- ✅ Champs manquants (400)
- ✅ Service Orders indisponible (503)
- ✅ Compensation (rollback) si PATCH échoue (502)
- ✅ Compensation si PATCH retourne 409
- ✅ Format d'erreur uniforme `{"message": "..."}`
- ✅ CORS preflight

Les tests de la saga (réponses perdues, remboursement) sont dans `tests/test_saga.py`, ceux de l'envoi à Kafka dans `tests/test_events.py`, ceux de la migration dans `tests/test_migration.py`. Ceux du Lab 9 : `tests/test_security.py` (JWT), `tests/test_mtls.py` et `tests/test_oauth.py`.

La collection Postman est disponible dans `postman/payments.postman_collection.json`.
