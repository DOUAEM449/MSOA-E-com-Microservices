# Contrat d'API — Service Auth

- **Responsable :** Youssef
- **URL de base :** `http://localhost:8081`
- **Préfixe :** `/api/auth`
- **Format :** JSON (UTF-8)
- **Version du contrat :** 2.0.0 (Lab 9 : le jeton est un JWT signé, et `?token=` est supprimé)
- **Spécification OpenAPI :** générée par FastAPI sur `GET /openapi.json` (copie dans [`openapi.json`](openapi.json)). Interface Swagger : `/docs`.
- **Collection Postman :** [`postman/auth.postman_collection.json`](postman/auth.postman_collection.json)

## a. Opérations exposées

| Opération | Méthode | Endpoint |
|---|---|---|
| Créer un compte client | `POST` | `/api/auth/register` |
| Se connecter et obtenir un jeton | `POST` | `/api/auth/login` |
| Obtenir l'utilisateur connecté | `GET` | `/api/auth/me` |
| Se déconnecter (invalider le jeton) | `POST` | `/api/auth/logout` |
| Lister les comptes (`ADMIN`) | `GET` | `/api/auth/users` |
| Obtenir un jeton OAuth 2.0 (partenaire externe) | `POST` | `/api/auth/oauth/token` |

## En-têtes HTTP communs (f)

| En-tête | Quand | Valeur |
|---|---|---|
| `Content-Type` | Requêtes avec corps (`register`, `login`) | `application/json` |
| `Authorization` | `me`, `logout`, `users` | `Bearer <token>` (le jeton reçu au `login`) |
| `Content-Type` (réponse) | Toujours | `application/json` |

Le jeton n'est accepté que dans l'en-tête `Authorization`. L'ancienne option `?token=<token>` est supprimée : une URL est écrite dans les journaux des serveurs.

## Schéma d'erreur commun (j)

Toutes les erreurs, quel que soit l'endpoint, ont la même structure :

```json
{ "message": "string" }
```

| Code | Signification |
|---|---|
| `400 Bad Request` | Champ manquant ou vide, format invalide, JSON mal formé |
| `401 Unauthorized` | Identifiants incorrects, ou jeton absent / invalide / expiré |
| `403 Forbidden` | Jeton valide, mais permission insuffisante |
| `404 Not Found` | Route inconnue |
| `409 Conflict` | E-mail déjà utilisé |
| `500 Internal Server Error` | Erreur inattendue du service |
| `503 Service Unavailable` | Base de données indisponible (`Database unavailable.`) |

## Schémas de données

**User** (réponse) :

| Champ | Type | Description |
|---|---|---|
| `id` | string | Identifiant unique (UUID, ou `user-1` pour le compte démo) |
| `name` | string | Nom complet |
| `email` | string | E-mail, en minuscules |
| `role` | string | `CUSTOMER` (ou `ADMIN`) |

Le mot de passe et son haché ne sont **jamais** renvoyés.

---

## 1. `POST /api/auth/register`

- **b.** `POST /api/auth/register`
- **c. But :** créer un compte client. Le mot de passe est stocké haché avec bcrypt.
- **d. Paramètres d'URL :** aucun.
- **e. Paramètres de données :** corps JSON.
- **f. En-têtes :** `Content-Type: application/json`.
- **g. Corps de la requête :**

| Champ | Type | Obligatoire | Règle |
|---|---|---|---|
| `name` | string | oui | non vide (espaces retirés) |
| `email` | string | oui | format `x@domaine.tld`, unique sans tenir compte de la casse, stocké en minuscules |
| `password` | string | oui | non vide, 72 octets au maximum (limite de bcrypt) |

```json
{ "name": "Youssef", "email": "youssef@example.com", "password": "Secret123" }
```

- **h. Succès :** `201 Created`
- **i. Réponse :** un objet **User**.

```json
{ "id": "5b0c…", "name": "Youssef", "email": "youssef@example.com", "role": "CUSTOMER" }
```

- **j. Erreurs :**

| Code | `message` |
|---|---|
| 400 | `name is required.` / `email is required.` / `password is required.` (champ absent) |
| 400 | `All fields are required.` (champ vide) |
| 400 | `Invalid email format.` |
| 400 | `Password must be at most 72 bytes.` |
| 409 | `Email already registered.` |

## 2. `POST /api/auth/login`

- **b.** `POST /api/auth/login`
- **c. But :** vérifier les identifiants et ouvrir une session. Renvoie l'utilisateur et un jeton.
- **d. Paramètres d'URL :** aucun.
- **e. Paramètres de données :** corps JSON.
- **f. En-têtes :** `Content-Type: application/json`.
- **g. Corps de la requête :**

| Champ | Type | Obligatoire |
|---|---|---|
| `email` | string | oui (non vide, sans tenir compte de la casse) |
| `password` | string | oui (non vide) |

```json
{ "email": "demo@msoa.shop", "password": "demo123" }
```

- **h. Succès :** `200 OK`
- **i. Réponse :**

| Champ | Type |
|---|---|
| `user` | **User** |
| `token` | string : JWT signé avec RS256, valable 30 minutes |

```json
{
  "user": { "id": "user-1", "name": "Demo Customer", "email": "demo@msoa.shop", "role": "CUSTOMER" },
  "token": "eyJhbGciOiJSUzI1NiIsInR5cCI6IkpXVCJ9.<claims>.<signature>"
}
```

- **j. Erreurs :**

| Code | `message` |
|---|---|
| 400 | `email is required.` / `password is required.` / `Email and password are required.` |
| 401 | `Invalid email or password.` (même message si l'e-mail n'existe pas, pour ne pas révéler quels comptes existent) |

## 3. `GET /api/auth/me`

- **b.** `GET /api/auth/me`
- **c. But :** retrouver l'utilisateur correspondant au jeton. Le frontend l'utilise pour restaurer la session.
- **d. Paramètres d'URL :** aucun.
- **e. Paramètres de données :** aucun corps.
- **f. En-têtes :** `Authorization: Bearer <token>`.
- **g. Corps de la requête :** aucun.
- **h. Succès :** `200 OK`
- **i. Réponse :** un objet **User**.
- **j. Erreurs :**

| Code | `message` |
|---|---|
| 401 | `Missing or invalid token.` (pas de jeton) |
| 401 | `Invalid or expired token.` (signature, émetteur, audience ou date incorrects) |
| 401 | `Session expired or invalid token.` (jeton bien signé, mais déconnecté) |

## 4. `POST /api/auth/logout`

- **b.** `POST /api/auth/logout`
- **c. But :** fermer la session. Après cet appel, `GET /me` avec ce jeton renvoie `401`. Les autres services ne connaissent pas les sessions : ils acceptent le JWT jusqu'à son expiration.
- **d. Paramètres d'URL :** aucun.
- **e. Paramètres de données :** aucun corps.
- **f. En-têtes :** `Authorization: Bearer <token>`.
- **g. Corps de la requête :** aucun.
- **h. Succès :** `200 OK`. L'opération est **idempotente** : la réponse est la même si le jeton est déjà invalide ou absent.
- **i. Réponse :**

```json
{ "success": true }
```

- **j. Erreurs :** aucune erreur métier.

## 5. `GET /api/auth/users`

- **c. But :** lister les comptes. Réservé au rôle `ADMIN`.
- **f. En-têtes :** `Authorization: Bearer <token>`.
- **h. Succès :** `200 OK`, avec une liste d'objets **User**.
- **j. Erreurs :** `401` sans jeton valide, `403` `Insufficient permissions.` si le rôle n'est pas `ADMIN`.

## 6. `POST /api/auth/oauth/token`

- **c. But :** donner un jeton d'accès à un système externe (OAuth 2.0, *Client Credentials*).
- **f. En-têtes :** `Content-Type: application/x-www-form-urlencoded` et `Authorization: Basic …` (`client_id:client_secret`). Les identifiants peuvent aussi être dans le formulaire.
- **g. Corps :** `grant_type=client_credentials`, et `scope` (facultatif, séparé par des espaces ; par défaut, tous les scopes du client).
- **h. Succès :** `200 OK`

```json
{ "access_token": "eyJ…", "token_type": "Bearer", "expires_in": 900, "scope": "inventory:read" }
```

- **j. Erreurs :** le champ `error` est celui de la norme OAuth 2.0, et `message` garde notre format commun.

| Code | `error` |
|---|---|
| 400 | `unsupported_grant_type`, `invalid_scope` |
| 401 | `invalid_client` |

---

## Vérification

- **Tests automatisés :** `python -m pytest -q tests` (49 tests). Ils vérifient les codes, la forme des réponses et le schéma d'erreur `{"message"}` pour chaque cas ci-dessus.
- **Postman :** importer `postman/auth.postman_collection.json`, lancer le service, puis exécuter la collection avec *Run collection*. Chaque requête contient des tests sur le code et la structure de la réponse.
