# LAB 3 - Contrat API complet des six microservices

Ce document regroupe dans un seul livrable les contrats HTTP des services Auth,
Catalog, Inventory, Orders, Payments et Shipping. Les chemins ci-dessous sont
relatifs a l'URL de base de chaque service.

## Conventions generales

- Encodage et format des donnees : JSON UTF-8.
- Requetes avec un corps JSON : `Content-Type: application/json`.
- Reponses JSON : `Content-Type: application/json`.
- `Accept: application/json` est recommande.
- Depuis le Lab 9, Auth, Inventory, Orders et Payments verifient le header
  `Authorization: Bearer <token>` (voir ci-dessous). Catalog et Shipping 1.0 ne le
  verifient pas encore.
- Les noms de proprietes des corps et reponses sont en `camelCase`.
- Types d'identifiants : `integer` pour les produits; `string` pour utilisateurs,
  commandes, paiements et expeditions.
- Sauf indication contraire, un parametre de chemin ou de requete est obligatoire
  lorsqu'il apparait dans le chemin ou dans la definition de l'operation.

### Token JWT (Lab 9)

Auth signe le token avec RS256. Les autres services le verifient sans appeler Auth,
avec la cle publique et [`jwt_guard.py`](../services/auth/jwt_guard.py).

| Claim | Valeur |
|---|---|
| `iss` | `auth-service` |
| `aud` | `msoa-api` |
| `sub` | Identifiant de l'utilisateur ou du partenaire |
| `iat`, `exp` | Creation et expiration : 30 minutes (utilisateur), 15 minutes (partenaire) |
| `role` | `CUSTOMER` ou `ADMIN` (utilisateur) |
| `scope` | Droits d'un partenaire OAuth 2.0, ex. `inventory:read` |

- `401` : token absent, invalide ou expire.
- `403` : token valide, mais permission insuffisante.

### Erreurs generiques et routes inconnues

En plus des erreurs metier listees pour chaque operation, les frameworks retournent
les erreurs suivantes si le client utilise un chemin ou une methode non exposes.

| Service(s) | HTTP | Condition | Structure de reponse |
|---|---|---|---|
| Auth, Orders, Payments, Shipping | 404 | Chemin inconnu | `{"message":"Not Found"}` |
| Auth, Orders, Payments, Shipping | 405 | Methode HTTP non autorisee sur le chemin | `{"message":"Method Not Allowed"}` |
| Auth, Orders, Payments, Shipping | 500 | Erreur inattendue non geree | `{"message":"Internal server error"}` (le texte exact varie selon le service) |
| Catalog, Inventory | 404 | Chemin inconnu ou ressource absente; le detail distingue les cas quand defini | `{"detail":"Not Found"}` ou detail metier |
| Catalog, Inventory | 405 | Methode HTTP non autorisee sur le chemin | `{"detail":"Method Not Allowed"}` |
| Catalog, Inventory | 422 | Parametre ou corps incompatible avec le schema | `{"detail":[{"loc":[...],"msg":"...","type":"..."}]}` |

Auth convertit les erreurs de validation en HTTP 400 et en objet `message`.
Orders, Payments et Shipping font de meme pour les corps/parametres valides par FastAPI.
Catalog et Inventory conservent le schema de validation FastAPI en HTTP 422.

## 1. Auth Service

- Responsable : Youssef
- URL de base : `http://localhost:8081`
- Format : JSON UTF-8
- Documentation interactive : `http://localhost:8081/docs`
- Prefixe des operations : `/api/auth`
- Contrat source : [services/auth/API_CONTRACT.md](../services/auth/API_CONTRACT.md)

### Schema User

| Champ | Type | Obligatoire | Format / description |
|---|---|---|---|
| `id` | string | oui | Identifiant unique |
| `name` | string | oui | Nom complet |
| `email` | string | oui | E-mail en minuscules |
| `role` | string | oui | `CUSTOMER` ou `ADMIN` |

Le mot de passe n'est jamais retourne. Toutes les erreurs Auth utilisent :

```json
{"message":"Description de l'erreur"}
```

### `POST /api/auth/register`

Description : cree un compte client; le mot de passe est stocke sous forme hachee.

| Parametre | Emplacement | Type | Obligatoire | Format |
|---|---|---|---|---|
| Aucun | URL | - | - | - |

Headers : `Content-Type: application/json`.

Request body :

| Champ | Type | Obligatoire | Regle |
|---|---|---|---|
| `name` | string | oui | Non vide apres suppression des espaces |
| `email` | string | oui | Format e-mail valide, unique sans tenir compte de la casse |
| `password` | string | oui | Non vide, maximum 72 bytes |

```json
{"name":"Youssef","email":"youssef@example.com","password":"Secret123"}
```

Succes : `201 Created`, body de type **User** :

```json
{"id":"user-uuid","name":"Youssef","email":"youssef@example.com","role":"CUSTOMER"}
```

Erreurs :

| HTTP | Message / condition | Structure de reponse |
|---|---|---|
| 400 | Champ manquant, champ vide, e-mail invalide ou mot de passe > 72 bytes | `{"message":"..."}` |
| 409 | E-mail deja enregistre | `{"message":"Email already registered."}` |
| 500 | Erreur inattendue | `{"message":"Internal server error."}` |

### `POST /api/auth/login`

Description : verifie les identifiants et ouvre une session.

| Parametre | Emplacement | Type | Obligatoire | Format |
|---|---|---|---|---|
| Aucun | URL | - | - | - |

Headers : `Content-Type: application/json`.

Request body :

| Champ | Type | Obligatoire | Regle |
|---|---|---|---|
| `email` | string | oui | E-mail non vide; comparaison sans tenir compte de la casse |
| `password` | string | oui | Non vide |

```json
{"email":"demo@msoa.shop","password":"demo123"}
```

Succes : `200 OK`.

| Champ reponse | Type | Description |
|---|---|---|
| `user` | object **User** | Profil sans mot de passe |
| `token` | string | JWT signe RS256, valable 30 minutes |

```json
{
  "user":{"id":"user-1","name":"Demo Customer","email":"demo@msoa.shop","role":"CUSTOMER"},
  "token":"<JWT signe RS256, valable 30 minutes>"
}
```

Erreurs :

| HTTP | Message / condition | Structure de reponse |
|---|---|---|
| 400 | E-mail ou mot de passe manquant/vide | `{"message":"..."}` |
| 401 | Identifiants incorrects | `{"message":"Invalid email or password."}` |
| 500 | Erreur inattendue | `{"message":"Internal server error."}` |

### `GET /api/auth/me`

Description : retourne le profil correspondant au token.

| Parametre | Emplacement | Type | Obligatoire | Format |
|---|---|---|---|---|
| Aucun | URL | - | - | - |

Headers : `Authorization: Bearer <token>` obligatoire. Depuis le Lab 9,
`?token=<token>` n'est plus accepte. Aucun request body.

Succes : `200 OK`, body de type **User**.

Erreurs :

| HTTP | Message / condition | Structure de reponse |
|---|---|---|
| 401 | Token absent | `{"message":"Missing or invalid token."}` |
| 401 | Signature, emetteur, audience ou date incorrects | `{"message":"Invalid or expired token."}` |
| 401 | Token bien signe, mais session fermee | `{"message":"Session expired or invalid token."}` |
| 500 | Erreur inattendue | `{"message":"Internal server error."}` |

### `POST /api/auth/logout`

Description : ferme la session. L'operation est idempotente. `/me` refuse ensuite ce
token; les autres services l'acceptent jusqu'a son expiration.

| Parametre | Emplacement | Type | Obligatoire | Format |
|---|---|---|---|---|
| Aucun | URL | - | - | - |

Headers : `Authorization: Bearer <token>`. Depuis le Lab 9,
`?token=<token>` n'est plus accepte. Aucun request body.

Succes : `200 OK`.

```json
{"success":true}
```

Erreurs : aucune erreur metier attendue; les erreurs inattendues utilisent
`500 {"message":"Internal server error."}`.

### `GET /api/auth/users` (Lab 9)

Description : liste les comptes. Reserve au role `ADMIN`.

Headers : `Authorization: Bearer <token>` obligatoire. Aucun body.
Succes : `200 OK`, tableau de **User**. Erreurs : `401`, `403`, `500`.

### `POST /api/auth/oauth/token` (Lab 9)

Description : donne un token a un systeme externe (OAuth 2.0, Client Credentials).

Headers : `Content-Type: application/x-www-form-urlencoded` et `Authorization: Basic ...`
(`client_id:client_secret`; ces deux valeurs peuvent aussi etre dans le formulaire).

Request body : `grant_type=client_credentials` et `scope` (facultatif; par defaut, tous
les scopes du client).

Succes : `200 OK`.

```json
{"access_token":"<JWT>","token_type":"Bearer","expires_in":900,"scope":"inventory:read"}
```

Erreurs, sous la forme `{"error":"...","message":"..."}` : `400`
`unsupported_grant_type` ou `invalid_scope`; `401` `invalid_client`.

### Health check Auth

`GET /` retourne `200 OK` et `{"service":"Auth Service","status":"UP","port":8081}`.

## 2. Catalog Service

- Responsable : Salma
- URL de base : `http://localhost:8082`
- Format : JSON UTF-8
- Documentation interactive : `http://localhost:8082/docs`
- Contrat source : [services/catalog/API_CONTRACT.md](../services/catalog/API_CONTRACT.md)

Les operations de lecture n'ont ni request body ni parametre query. Aucun token n'est
requis. Headers : `Accept: application/json` recommande; pas de `Content-Type`
necessaire pour un GET sans corps.

### Schema Product v1

| Champ | Type | Obligatoire | Description |
|---|---|---|---|
| `id` | integer | oui | Identifiant du produit |
| `name` | string | oui | Nom du produit |
| `category` | string | oui | Categorie |
| `price` | number | oui | Prix numerique en MAD |
| `image` | string | oui | URL ou chemin d'image |
| `description` | string | oui | Description |

### `GET /products` et `GET /api/v1/products`

Description : retourne la liste des produits (contrat v1 retrocompatible).

| Operation | Methode | Endpoint | Succes |
|---|---|---|---|
| Lister les produits | GET | `/products` | `200 OK` |
| Lister les produits v1 | GET | `/api/v1/products` | `200 OK` |

Succes : tableau JSON de **Product v1**, vide si aucun produit.

### `GET /products/{product_id}` et `GET /api/v1/products/{product_id}`

Description : retourne un produit par identifiant.

| Parametre | Emplacement | Type | Obligatoire | Format |
|---|---|---|---|---|
| `product_id` | path | integer | oui | Identifiant du produit |

| Operation | Methode | Endpoint | Succes |
|---|---|---|---|
| Lire un produit legacy | GET | `/products/{product_id}` | `200 OK` |
| Lire un produit v1 | GET | `/api/v1/products/{product_id}` | `200 OK` |

Succes : un objet **Product v1**.

### Schema Product v2

Les champs hors prix sont identiques au schema v1. `price` devient un objet :

| Champ | Type | Obligatoire | Description |
|---|---|---|---|
| `price.amount` | number | oui | Montant |
| `price.currency` | string | oui | Code de devise; valeur actuelle `MAD` |

### `GET /api/v2/products`

Description : retourne la liste currency-aware.

| Parametre | Emplacement | Type | Obligatoire | Format |
|---|---|---|---|---|
| Aucun | - | - | - | - |

Headers : `Accept: application/json` recommande. Aucun body.
Succes : `200 OK`, tableau JSON de Product v2.

### `GET /api/v2/products/{product_id}`

Description : retourne un produit v2 par identifiant.

| Parametre | Emplacement | Type | Obligatoire | Format |
|---|---|---|---|---|
| `product_id` | path | integer | oui | Identifiant du produit |

Headers : `Accept: application/json` recommande. Aucun body.
Succes : `200 OK`, objet **Product v2**.

Exemple v1 :

```json
{"id":1,"name":"Lenovo ThinkPad E14","category":"Laptops","price":8499,"image":"","description":"Reliable 14-inch business laptop"}
```

Exemple v2 :

```json
{"id":1,"name":"Lenovo ThinkPad E14","category":"Laptops","price":{"amount":8499,"currency":"MAD"},"image":"","description":"Reliable 14-inch business laptop"}
```

Erreurs Catalog :

| HTTP | Message / condition | Structure de reponse |
|---|---|---|
| 404 | Produit inexistant | `{"detail":"Product not found"}` |
| 422 | Identifiant path absent ou non entier | `{"detail":[{"loc":[...],"msg":"...","type":"..."}]}` |
| 500 | Erreur inattendue (ex. base indisponible) | Reponse d'erreur FastAPI, generalement `{"detail":"Internal Server Error"}` |

### Evolution de contrat Catalog

`/products` et `/api/v1/products` conservent `price` comme nombre. `/api/v2/products`
utilise `price.amount` et `price.currency`. Cette version separee evite de casser les
clients qui font des calculs directement avec `price`.

## 3. Inventory Service

- Responsable : Amal
- URL de base : `http://localhost:8083`
- Format : JSON UTF-8
- Documentation interactive : `http://localhost:8083/docs`
- Contrat source : [services/inventory/API_CONTRACT.md](../services/inventory/API_CONTRACT.md)

Headers : pour les POST, `Content-Type: application/json`; `Accept: application/json`
recommande.

Acces depuis le Lab 9 :

| Operation | Acces |
|---|---|
| `GET /api/inventory/{productId}`, `POST /api/inventory/check` | Public |
| `GET /api/inventory` | `ADMIN` ou scope `inventory:read` |
| `PUT /api/inventory/{productId}` | `ADMIN` ou scope `inventory:update` |
| `POST /api/inventory/reserve`, `POST /api/inventory/release` | `ADMIN` |

Orders reserve et libere le stock en gRPC (port 50051), avec son certificat (mTLS).
Operations protegees : `401`, `403`, ou `503` si la cle publique d'Auth manque.

### Schema InventoryItem

| Champ | Type | Obligatoire | Format |
|---|---|---|---|
| `productId` | integer | oui | Strictement superieur a 0 |
| `quantity` | integer | oui | Strictement superieur a 0 |

### `GET /api/inventory/{productId}`

Description : retourne le stock courant d'un produit.

| Parametre | Emplacement | Type | Obligatoire | Format |
|---|---|---|---|---|
| `productId` | path | integer | oui | Doit etre > 0 |

Headers : `Accept: application/json` recommande. Aucun body.
Succes : `200 OK`.

```json
{"productId":1,"stock":12}
```

| Champ reponse | Type |
|---|---|
| `productId` | integer |
| `stock` | integer >= 0 |

Erreurs :

| HTTP | Message / condition | Structure de reponse |
|---|---|---|
| 400 | ID inferieur ou egal a zero | `{"detail":"Invalid product ID"}` |
| 404 | Produit sans entree de stock | `{"detail":"Product not found"}` |
| 422 | ID path non entier | `{"detail":[{"loc":[...],"msg":"...","type":"..."}]}` |
| 500 | Erreur interne | `{"detail":"Internal inventory error"}` |

### `GET /api/inventory` (Lab 9)

Description : retourne le stock de tous les produits.
Succes : `200 OK`, tableau de `{"productId":1,"stock":12}`.

### `PUT /api/inventory/{productId}` (Lab 9)

Description : fixe le stock d'un produit. Request body : `{"quantity":10}`.
Succes : `200 OK`, `{"productId":1,"stock":10}`. Erreurs : `404` produit absent; `422`.

### Corps commun des operations de stock

Utilise par `check`, `reserve` et `release`.

```json
{"items":[{"productId":1,"quantity":2},{"productId":2,"quantity":1}]}
```

| Champ | Type | Obligatoire | Format |
|---|---|---|---|
| `items` | array de InventoryItem | oui | Au moins un element |
| `items[].productId` | integer | oui | Strictement positif |
| `items[].quantity` | integer | oui | Strictement positif |

Des lignes dupliquees de meme `productId` sont additionnees par le service.

### `POST /api/inventory/check`

Description : verifie la disponibilite de toutes les quantites sans modifier le stock.
Parametres URL : aucun. Headers : `Content-Type: application/json`.

Succes : `200 OK`.

| Champ reponse | Type | Signification |
|---|---|---|
| `available` | boolean | `true` si tout est disponible, sinon `false` |

```json
{"available":true}
```

Erreur : `422` si le corps est absent/invalide, structure FastAPI
`{"detail":[{"loc":[...],"msg":"...","type":"..."}]}`; `500` si erreur interne,
`{"detail":"Internal inventory error"}`.

### `POST /api/inventory/reserve`

Description : reserve atomiquement tous les articles; si une ligne est indisponible,
aucune quantite n'est modifiee. Parametres URL : aucun. Header requis :
`Content-Type: application/json`.

Succes : `200 OK`, `{"success":true}` (`success`: boolean).

Erreurs :

| HTTP | Message / condition | Structure de reponse |
|---|---|---|
| 409 | Produit absent ou stock insuffisant | `{"detail":"Insufficient stock for product {productId}"}` |
| 422 | Corps invalide | `{"detail":[{"loc":[...],"msg":"...","type":"..."}]}` |
| 500 | Erreur interne | `{"detail":"Internal inventory error"}` |

### `POST /api/inventory/release`

Description : ajoute de nouveau au stock les quantites fournies, notamment lors d'une
annulation de commande autorisee. Parametres URL : aucun. Header requis :
`Content-Type: application/json`.

Succes : `200 OK`, `{"success":true}`.

Erreurs :

| HTTP | Message / condition | Structure de reponse |
|---|---|---|
| 404 | Produit sans entree de stock | `{"detail":"Product {productId} not found"}` |
| 422 | Corps invalide | `{"detail":[{"loc":[...],"msg":"...","type":"..."}]}` |
| 500 | Erreur interne | `{"detail":"Internal inventory error"}` |

### Health check Inventory

`GET /` sans parametre ni body retourne `200 OK` :
`{"message":"Inventory Microservice is running","service":"Inventory","port":8083}`.

## 4. Orders Service

- Responsable : Douae
- URL de base : `http://localhost:8084`
- Format : JSON UTF-8
- Documentation interactive : `http://localhost:8084/docs`
- Contrat source : [services/orders/API_CONTRACT.md](../services/orders/API_CONTRACT.md)

Les erreurs de toutes les operations Orders ont la forme
`{"message":"Description de l'erreur"}`. Request body sur POST/PATCH :
`Content-Type: application/json`.

Acces depuis le Lab 9 : `Authorization: Bearer <token>` obligatoire sur `/api/orders`.

- `CUSTOMER` : seulement ses propres commandes (`userId` = `sub` du token). `ADMIN` : toutes.
- `PATCH .../status` : `ADMIN`, ou un service avec son certificat sur `https://orders:8444`
  (Payments : `PAID`; Shipping : `SHIPPED` et `DELIVERED`).
- `401` token absent, invalide ou expire; `403` permission insuffisante.

### Schema Order

| Champ | Type | Obligatoire | Description |
|---|---|---|---|
| `id` | string | oui | UUID de commande |
| `userId` | string | oui | Identifiant du client |
| `customer` | object | oui | Coordonnees client |
| `customer.name` | string | oui | Nom, non vide, maximum 160 caracteres |
| `customer.address` | string | oui | Adresse, non vide, maximum 500 caracteres |
| `customer.city` | string | oui | Ville, non vide, maximum 160 caracteres |
| `items` | array | oui | Au moins une ligne |
| `items[].productId` | integer | oui | ID produit > 0 |
| `items[].name` | string | oui | Nom relu depuis Catalog |
| `items[].price` | number | oui | Prix unitaire relu depuis Catalog |
| `items[].quantity` | integer | oui | De 1 a 10000 |
| `total` | number | oui | Total calcule cote serveur, arrondi a 2 decimales |
| `status` | string | oui | Voir enum OrderStatus |
| `createdAt` | string | oui | Date ISO-8601 UTC |

Etats : `PENDING_PAYMENT`, `PAID`, `SHIPPED`, `DELIVERED`, `CANCELLED`.
`customer.email`, lorsqu'il est fourni a la creation, est un string optionnel
(maximum 320 caracteres); il n'est pas inclus dans la representation de commande actuelle.

### `GET /api/orders?userId={id}`

Description : liste les commandes d'un utilisateur par ordre chronologique decroissant.

| Parametre | Emplacement | Type | Obligatoire | Format |
|---|---|---|---|---|
| `userId` | query | string | oui | Minimum 1 caractere; le service retire les espaces avant la recherche |

Headers : `Accept: application/json` recommande. Aucun body.
Succes : `200 OK`, tableau de **Order** (vide si aucune commande).
Erreur : `400` si `userId` absent/vide, `{"message":"Validation error ... "}`.

### `GET /api/orders/{order_id}`

Description : retourne une commande et ses lignes.

| Parametre | Emplacement | Type | Obligatoire | Format |
|---|---|---|---|---|
| `order_id` | path | string | oui | Identifiant genere par Orders (format UUID); aucune validation de format dans le path |

Headers : `Accept: application/json` recommande. Aucun body.
Succes : `200 OK`, objet **Order**.
Erreur : `404 Not Found`, `{"message":"Order not found."}`.

### `POST /api/orders`

Description : cree une commande, relit les produits et prix chez Catalog, reserve
le stock chez Inventory, puis persiste la commande.

| Parametre | Emplacement | Type | Obligatoire | Format |
|---|---|---|---|---|
| Aucun | URL | - | - | - |

Headers : `Content-Type: application/json`.

Request body :

| Champ | Type | Obligatoire | Format |
|---|---|---|---|
| `userId` | string | oui | 1 a 200 caracteres |
| `customer` | object | oui | Contient les champs ci-dessous |
| `customer.name` | string | oui | Non vide, maximum 160 |
| `customer.address` | string | oui | Non vide, maximum 500 |
| `customer.city` | string | oui | Non vide, maximum 160 |
| `customer.email` | string | non | Maximum 320 |
| `items` | array | oui | 1 a 100 elements |
| `items[].productId` | integer strict | oui | > 0 |
| `items[].quantity` | integer strict | oui | 1 a 10000 |

Les champs client `price`, `name` de produit et `total` ne font pas partie de la
requete; leurs valeurs sont calculees/chargees par le backend.

```json
{
  "userId":"user-1",
  "customer":{"name":"Demo Customer","address":"123 Main Street","city":"Casablanca","email":"demo@example.com"},
  "items":[{"productId":1,"quantity":2}]
}
```

Succes : `201 Created`, body de type **Order**, initialement `PENDING_PAYMENT`.

Erreurs :

| HTTP | Condition | Structure de reponse |
|---|---|---|
| 400 | Corps invalide ou quantite cumulee > 10000 | `{"message":"Validation error ..."}` |
| 404 | Product ID absent du Catalog | `{"message":"Product {id} was not found in the catalog."}` |
| 409 | Stock insuffisant | `{"message":"..."}` |
| 502 | Catalog/Inventory renvoie erreur inattendue ou donnees invalides | `{"message":"..."}` |
| 503 | Catalog ou Inventory inaccessible | `{"message":"... service is unavailable."}` |
| 504 | Catalog ou Inventory timeout | `{"message":"... service timed out."}` |
| 500 | Echec de persistance ou compensation | `{"message":"..."}` |

### `PATCH /api/orders/{order_id}/status`

Description : change le statut si la transition est autorisee.

| Parametre | Emplacement | Type | Obligatoire | Format |
|---|---|---|---|---|
| `order_id` | path | string | oui | Identifiant genere par Orders (format UUID); aucune validation de format dans le path |

Headers : `Content-Type: application/json`.

Request body :

| Champ | Type | Obligatoire | Valeurs |
|---|---|---|---|
| `status` | string enum | oui | `PENDING_PAYMENT`, `PAID`, `SHIPPED`, `DELIVERED`, `CANCELLED` |

```json
{"status":"PAID"}
```

Transitions : `PENDING_PAYMENT -> PAID -> SHIPPED -> DELIVERED`.
`CANCELLED` declenche le workflow de cancellation.

Succes : `200 OK`, body **Order**. Renvoyer le statut courant est idempotent.
Erreurs : `400` statut invalide, `404` commande absente,
`409` transition interdite ou annulation non permise, toutes sous
`{"message":"..."}`.

### `POST /api/orders/{order_id}/cancel`

Description : annule une commande non expediee, libere ses stocks, puis demande son
remboursement a Payments.

| Parametre | Emplacement | Type | Obligatoire | Format |
|---|---|---|---|---|
| `order_id` | path | string | oui | UUID de commande |

Headers : `Accept: application/json` recommande. Aucun body.
Succes : `200 OK`, objet **Order** avec `status: "CANCELLED"`.

Erreurs : `404` commande absente; `409` si son statut n'est pas
`PENDING_PAYMENT` ou `PAID`; `503` Inventory indisponible; `504` Inventory timeout;
`502` Inventory renvoie une erreur; `500` compensation impossible.
Format de chaque erreur : `{"message":"..."}`.

### Health checks Orders

`GET /` retourne `200 OK` avec service, statut et port.
`GET /health` retourne `200 OK`, `{"status":"UP"}`.

## 5. Payments Service

- Responsable : Taha
- URL de base : `http://localhost:8085`
- Format : JSON UTF-8
- Documentation interactive : `http://localhost:8085/docs`
- Contrat source : [services/payments/API_CONTRACT.md](../services/payments/API_CONTRACT.md)

Les erreurs ont le format `{"message":"..."}`. Header `Content-Type: application/json`
requis pour POST; `Accept: application/json` recommande pour les GET.

Acces depuis le Lab 9 : `Authorization: Bearer <token>` obligatoire sur `/api/payments`,
sauf pour le remboursement.

- `GET /api/payments` : `ADMIN`, ou partenaire avec le scope `payments:read`.
- `GET /api/payments/order/{order_id}` : le client qui a paye, `ADMIN`, ou `payments:read`.
- `POST /api/payments` : le proprietaire de la commande (`userId` = `sub` du token).
- Remboursement : seulement Orders, avec son certificat, sur `https://payments-mtls:8445`.
- `401` token absent, invalide ou expire; `403` permission insuffisante.

### Schema Payment

| Champ | Type | Obligatoire | Description |
|---|---|---|---|
| `id` | string | oui | Identifiant payment-... |
| `orderId` | string | oui | Identifiant de commande |
| `amount` | number | oui | Total lu dans Orders |
| `method` | string | oui | Methode transmise, ex. `CARD` ou `CASH` |
| `status` | string | oui | `PENDING`, `SUCCESS`, `FAILED` ou `REFUNDED` |
| `createdAt` | string | oui | Date ISO-8601 UTC |

### `GET /api/payments`

Description : liste tous les paiements.

Parametres : aucun. Aucun body. Headers : `Accept: application/json` recommande.
Succes : `200 OK`, tableau de **Payment** (vide si aucun paiement).
Erreurs : `500` erreur inattendue, `{"message":"Internal server error"}`.

### `GET /api/payments/order/{order_id}`

Description : cherche le paiement lie a une commande.

| Parametre | Emplacement | Type | Obligatoire | Format |
|---|---|---|---|---|
| `order_id` | path | string | oui | Identifiant de commande; aucune validation de format dans le path |

Succes : `200 OK`, objet **Payment**.

Erreurs :

| HTTP | Condition | Structure de reponse |
|---|---|---|
| 404 | Pas de paiement pour cette commande | `{"message":"No payment found for order {orderId}"}` |
| 500 | Erreur inattendue | `{"message":"Internal server error"}` |

### `POST /api/payments`

Description : simule un paiement d'une commande en attente et demande a Orders de
passer la commande a `PAID`.

| Parametre | Emplacement | Type | Obligatoire | Format |
|---|---|---|---|---|
| Aucun | URL | - | - | - |

Headers : `Content-Type: application/json`.

Request body :

| Champ | Type | Obligatoire | Format |
|---|---|---|---|
| `orderId` | string | oui | Non vide |
| `method` | string | oui | Non vide; ex. `CARD`, `CASH` |

```json
{"orderId":"order-uuid","method":"CARD"}
```

Succes : `201 Created`, objet **Payment** avec `status: "SUCCESS"`.

Erreurs :

| HTTP | Condition | Structure de reponse |
|---|---|---|
| 400 | Champ manquant ou vide / validation invalide | `{"message":"..."}` |
| 404 | Commande inexistante | `{"message":"Order {orderId} not found"}` |
| 409 | Commande pas `PENDING_PAYMENT` ou paiement deja existant | `{"message":"..."}` |
| 502 | Orders repond de facon inattendue ou ne peut pas marquer `PAID` | `{"message":"..."}` |
| 503 | Orders inaccessible; paiement non enregistre/annule | `{"message":"..."}` |
| 500 | Erreur inattendue | `{"message":"Internal server error"}` |

### `POST /api/payments/order/{orderId}/refund` (Lab 8)

Description : rembourse le paiement d'une commande `CANCELLED`. Aucun corps. Idempotent.

| Parametre | Emplacement | Type | Obligatoire | Format |
|---|---|---|---|---|
| `orderId` | path | string | oui | Identifiant de commande |

Succes : `200 OK`, objet **Payment** avec `"status":"REFUNDED"`.

| HTTP | Condition | Structure de reponse |
|---|---|---|
| 404 | Aucun paiement | `{"message":"..."}` |
| 403 | Port 8085, ou certificat d'un autre service qu'Orders | `{"message":"Only the Orders service may refund a payment"}` |
| 409 | Commande non annulee ou paiement `PENDING` | `{"message":"..."}` |
| 503 | Orders ou base indisponible | `{"message":"..."}` |

### Health check Payments

`GET /health` retourne `200 OK`, `{"status":"UP"}`.

## 6. Shipping Service

- Responsable : Imane
- URL de base : `http://localhost:8086`
- Format : JSON UTF-8
- Documentation interactive : `http://localhost:8086/docs`
- Contrat source : [services/shipping/API_CONTRACT.md](../services/shipping/API_CONTRACT.md)

Les erreurs ont le format `{"message":"..."}`. Aucun token n'est valide par Shipping.
Header `Content-Type: application/json` requis pour POST/PATCH; `Accept:
application/json` recommande pour les GET.

### Schemas Shipment

**ShipmentAddress :**

| Champ | Type | Obligatoire | Format |
|---|---|---|---|
| `name` | string | oui | Non vide |
| `address` | string | oui | Non vide |
| `city` | string | oui | Non vide |

**Shipment :**

| Champ | Type | Obligatoire | Description |
|---|---|---|---|
| `id` | string | oui | Identifiant shipment-... |
| `orderId` | string | oui | Identifiant de commande |
| `address` | ShipmentAddress | oui | Adresse de livraison |
| `trackingNumber` | string | oui | Numero de suivi `MSOA-XXXXXX` |
| `status` | string | oui | Etat d'expedition |
| `createdAt` | string | oui | Date ISO-8601 UTC |
| `updatedAt` | string | oui | Date ISO-8601 UTC |

Etats : `PREPARING`, `SHIPPED`, `IN_TRANSIT`, `DELIVERED`.

### `GET /api/shipments`

Description : liste toutes les expeditions.

Parametres : aucun. Aucun body. Headers : `Accept: application/json` recommande.
Succes : `200 OK`, tableau de **Shipment**.
Erreur : `500`, `{"message":"Internal server error"}`.

### `GET /api/shipments/order/{order_id}`

Description : cherche l'expedition associee a une commande.

| Parametre | Emplacement | Type | Obligatoire | Format |
|---|---|---|---|---|
| `order_id` | path | string | oui | Identifiant de commande; aucune validation de format dans le path |

Succes : `200 OK`, objet **Shipment**.
Erreurs : `404` si aucune expedition (`{"message":"No shipment found for order {orderId}"}`);
`500` erreur inattendue (`{"message":"Internal server error"}`).

### `POST /api/shipments`

Description : cree une expedition si la commande existe et est `PAID`.

| Parametre | Emplacement | Type | Obligatoire | Format |
|---|---|---|---|---|
| Aucun | URL | - | - | - |

Headers : `Content-Type: application/json`.

Request body :

| Champ | Type | Obligatoire | Format |
|---|---|---|---|
| `orderId` | string | oui | Non vide |
| `address` | object | oui | Objet ShipmentAddress |
| `address.name` | string | oui | Non vide |
| `address.address` | string | oui | Non vide |
| `address.city` | string | oui | Non vide |

```json
{"orderId":"order-uuid","address":{"name":"Demo Customer","address":"123 Main Street","city":"Casablanca"}}
```

Succes : `201 Created`, objet **Shipment**, statut initial `PREPARING`.

Erreurs :

| HTTP | Condition | Structure de reponse |
|---|---|---|
| 400 | Champ manquant ou vide / validation invalide | `{"message":"..."}` |
| 404 | Commande absente | `{"message":"Order {orderId} not found"}` |
| 409 | Commande pas `PAID` ou expedition deja existante | `{"message":"..."}` |
| 502 | Reponse Orders inattendue | `{"message":"Unexpected response from Orders service"}` |
| 503 | Orders inaccessible | `{"message":"Orders service is unavailable"}` |
| 500 | Erreur inattendue | `{"message":"Internal server error"}` |

### `PATCH /api/shipments/{shipment_id}/status`

Description : avance l'expedition d'une seule etape et maintient le statut Order coherent.

| Parametre | Emplacement | Type | Obligatoire | Format |
|---|---|---|---|---|
| `shipment_id` | path | string | oui | Identifiant shipment-...; aucune validation de format dans le path |

Headers : `Content-Type: application/json`.

Request body :

| Champ | Type | Obligatoire | Format |
|---|---|---|---|
| `status` | string | oui | Prochain statut autorise |

Transitions autorisees : `PREPARING -> SHIPPED -> IN_TRANSIT -> DELIVERED`.
Les valeurs sont sensibles a la casse. Les statuts Order sont synchronises pour
`SHIPPED` et `DELIVERED`.

```json
{"status":"SHIPPED"}
```

Succes : `200 OK`, objet **Shipment** actualise.

Erreurs :

| HTTP | Condition | Structure de reponse |
|---|---|---|
| 400 | `status` manquant ou vide / body invalide | `{"message":"..."}` |
| 404 | Shipment ou commande source absente | `{"message":"..."}` |
| 409 | Mauvaise transition, commande annulee ou concurrence | `{"message":"..."}` |
| 502 | Orders repond de facon inattendue ou refuse une transition non-metier | `{"message":"..."}` |
| 503 | Orders inaccessible; statut shipment non change | `{"message":"..."}` |
| 500 | Erreur inattendue | `{"message":"Internal server error"}` |

### Health check Shipping

`GET /health` retourne `200 OK`, `{"status":"UP"}`.

## Interactions entre services

| Service appelant | Service appele | Operation | Donnees utilisees |
|---|---|---|---|
| Orders | Catalog | `GET /products/{product_id}` | Nom et prix de chaque produit |
| Orders | Inventory | gRPC `ReserveStock` (mTLS) | `productId`, `quantity` |
| Orders | Inventory | gRPC `ReleaseStock` (mTLS) | Quantites a restituer lors d'une annulation |
| Orders | Payments | `POST /api/payments/order/{orderId}/refund` | Commande annulee |
| Payments | Orders | `GET /api/orders/{order_id}` | Existence, statut et total de la commande |
| Payments | Orders | `PATCH /api/orders/{order_id}/status` | Passage au statut `PAID` |
| Shipping | Orders | `GET /api/orders/{order_id}` | Existence et statut de la commande |
| Shipping | Orders | `PATCH /api/orders/{order_id}/status` | Synchronisation `SHIPPED` et `DELIVERED` |

Payments et Shipping appellent Orders en mTLS, sur le port 8444 (Lab 9). Orders demande
le remboursement a Payments en mTLS, sur le port 8445.

## Strategie d'evolution Catalog

Changer `price` d'un nombre en objet sans version casserait les clients qui font
`price * quantity`. Le contrat conserve donc le nombre dans `/products` et
`/api/v1/products`, et expose la devise dans `/api/v2/products` sous
`price.amount` et `price.currency`. Les consommateurs peuvent migrer separement;
v1 ne doit etre retire qu'apres inventaire et migration de tous ses consommateurs.
