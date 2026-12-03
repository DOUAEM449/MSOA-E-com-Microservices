# Lab 5 · P1 5c — Transparence HTTP de la gateway (Youssef)

Vérification sur les vrais services, le 03/12/2026, avec le script [`verify_5c.py`](verify_5c.py).

**Mise en place :**
- Auth (8081), Catalog (8082) et la gateway sont lancés en local.
- La gateway tourne sur le port 8090, parce que le 8080 était déjà occupé sur la machine de test. Le code est le même, et seul `--port` change.
- `GATEWAY_UPSTREAM_TIMEOUT=4`.
- `orders-service` pointe vers un port qui accepte la connexion mais ne répond jamais. Cela simule un service bloqué.

## Requêtes en direct et via la gateway

| Cas | Requête | Direct | Via gateway | Corps |
|---|---|---|---|---|
| Liste produits | `GET /products` | 200 | 200 | identique |
| Produit + query string | `GET /products/3?lang=fr` | 200 | 200 | identique |
| Produit inconnu | `GET /products/999999` | 404 | 404 | identique |
| Login OK (body JSON) | `POST /api/auth/login` | 200 | 200 | identique (hors token, aléatoire à chaque login) |
| Login refusé | `POST /api/auth/login` | 401 | 401 | identique |
| Champ manquant | `POST /api/auth/register` | 400 | 400 | identique |
| En-tête Authorization | `GET /api/auth/me` (Bearer) | - | 200 | `demo@msoa.shop` |

Le code et le corps sont identiques octet par octet, y compris pour les erreurs métier (404, 401, 400). Le corps JSON d'une requête POST et l'en-tête `Authorization` arrivent bien au service.

## Erreurs produites par la gateway

| Situation | Réponse de la gateway |
|---|---|
| Service bloqué (connexion acceptée, aucune réponse) | **504** `{"error": "Upstream service at http://127.0.0.1:52652 timed out"}` |
| Catalog arrêté (port fermé) | **502** `{"error": "Upstream service at http://127.0.0.1:8082 is unreachable"}`, en 2,7 s |
| La gateway elle-même | `GET /health` → 200 `{"status": "UP", "service": "api-gateway"}` : elle reste disponible |

Sous Windows, une connexion vers un port fermé n'est refusée qu'après environ 2 s, à cause des retransmissions TCP. Le timeout de la gateway doit donc dépasser ce délai pour distinguer 502 et 504. La valeur par défaut est 5 s (`GATEWAY_UPSTREAM_TIMEOUT`).

## Tests automatisés

`services/api-gateway/tests/test_proxy.py` contient 20 tests : méthodes, query string, corps, en-têtes de bout en bout, en-têtes hop-by-hop retirés, `X-Forwarded-*`, codes et en-têtes de réponse, redirection non suivie, 502, 504 et port réellement fermé.

Toute la suite de la gateway passe : **68 passed**.
