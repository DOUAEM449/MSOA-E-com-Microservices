# Lab 9 — Résilience et sécurité : Orders, API Gateway et Analytics (Douae)

Code : `services/orders/` (`security.py`, `serve.py`, `tls.py`, `refunds.py`), `services/analytics/security.py`, `services/api-gateway/registry.py`, les fichiers `k8s/hpa.yaml`, `scripts/make_service_certs.sh`. Preuves : `docs/lab9-evidence/douae/`.

## Problem 1 — Autoscaling

### Q1a — HPA, VPA ou les deux ? **HPA seul**

- Le pic d'une vente flash est **temporaire** et le service est **sans état** (les commandes sont dans PostgreSQL depuis le Lab 8). Ajouter des Pods augmente donc la capacité, sans coupure.
- **Pourquoi pas VPA ?** Il change la taille des Pods, souvent en les recréant : c'est mauvais pendant un pic. Il est limité par la taille du nœud, et un seul gros Pod reste un point de panne unique.
- **Pourquoi pas les deux ?** Avec la même métrique (le CPU), ils se contredisent : le HPA calcule un pourcentage de la *request*, et le VPA modifie cette *request*. Le VPA reste utile en mode recommandation, pour choisir la bonne *request*.

Limite acceptée : PostgreSQL n'est pas mis à l'échelle. 6 Pods × 5 connexions = 30, sous les 100 connexions permises.

### Q1b — Utilisation CPU moyenne (request = 200m)

- Période normale : 40m / 200m = **20 %**
- Vente flash : 180m / 200m = **90 %**

### Q1c — Réplicas désirés : `ceil(réplicas actuels × utilisation / cible)`

- Normal : ceil(3 × 20 / 70) = ceil(0,86) = **1**
- Vente flash : ceil(3 × 90 / 70) = ceil(3,86) = **4** (entre 1 et 6)

### Q2 — Manifests

`k8s/deployment.yaml` : 3 réplicas, request CPU 200m. `k8s/hpa.yaml` : min 1, max 6, cible 70 %.

| Choix | Justification |
|---|---|
| Cible 70 % | Il reste 30 % de marge pendant qu'un nouveau Pod démarre. |
| Minimum 1 | Demandé par le lab. En production nous mettrions 2, pour survivre à la perte d'un Pod. |
| Maximum 6 | Protège le nœud et PostgreSQL contre une charge anormale. |
| `stabilizationWindowSeconds: 60` | 300 par défaut. Plus court, pour observer la descente pendant le lab. |
| Le Gateway ouvre une connexion par requête | Un Service Kubernetes choisit un Pod **par connexion**. Avec des connexions réutilisées, les Pods ajoutés par le HPA ne recevraient rien. |
| Analytics : max 6 aussi | Seuls 3 Pods lisent Kafka (3 partitions) ; les autres servent les requêtes HTTP. |

### Q3 — Observations

Kubernetes de Docker Desktop, avec metrics-server. La charge vient d'un Pod du cluster (`scripts/hpa_load.py`). Le débit a été choisi pour viser 3 × 40m = 120m au total en période normale et 3 × 180m = 540m en vente flash. Chaque scénario commence avec 3 Pods. Relevé complet : [hpa.txt](lab9-evidence/douae/hpa.txt).

| Scénario | Service | Requêtes/s | CPU observé | Réplicas observés | Théorie |
|---|---|---|---|---|---|
| Normal | Orders | 12 | 14 à 25 % pendant 80 s, puis un pic à 101 % avec 1 Pod | 3 → 1 → 2 | 1 |
| Normal | Gateway | 4 | 15 à 33 %, puis un pic à 107 % | 3 → 1 → 2 | 1 |
| Normal | Analytics | 4 + 4 du Gateway | 15 à 25 %, puis un pic à 81 % | 3 → 1 → 2 | 1 |
| Vente flash | Orders | 55 | 84 %, puis 81 % avec 4 Pods (649m au total) | 3 → 5 → 2 → 4 | 4 |
| Vente flash | Gateway | 18 | 199 % avec 2 Pods, puis 79 % avec 6 Pods | 2 → 6 | 4 |
| Vente flash | Analytics | 16 + 18 du Gateway | 120 % avec 2 Pods, puis 81 % avec 5 Pods | 2 → 5 | 4 |
| Après la charge | les trois | 0 | 1 à 5 % | → 1 en 90 s environ | 1 |

**Comparaison avec la théorie**

- **Période normale : 1 Pod, comme calculé**, tant que la charge est restée autour de 20 %. Ensuite le CPU a augmenté sans que le débit change, et le HPA est passé à 2. Notre explication : le cluster partage un PC avec d'autres programmes, donc une même requête coûte plus ou moins de CPU selon le moment.
- **Vente flash : Orders finit à 4 Pods, comme calculé**, mais il est passé par 5 puis 2. Au début, le CPU mesuré est en retard sur la charge (relevé toutes les 15 s) et le démarrage des Pods consomme aussi du CPU.
- **Le Gateway et Analytics dépassent 4** : une requête leur a coûté plus que les 180m par Pod de l'énoncé. Le Gateway atteint le maximum de 6 et reste à 79 %, au-dessus de la cible : en production, il faudrait augmenter ce maximum.
- Avec 1 Pod, la charge normale représente déjà 120m / 200m = 60 %, tout près de la cible de 70 %. Un petit pic suffit donc pour créer un 2e Pod.

**Corrections trouvées grâce à ce test**

- Les Pods ajoutés pendant la charge démarraient lentement et étaient redémarrés par la `livenessProbe` → ajout d'une `startupProbe` (60 s).
- 7 requêtes ont échoué quand le HPA supprimait des Pods : ils s'arrêtaient avant que le cluster cesse de leur envoyer du trafic → `preStop` de 5 s. Au test suivant : **20 240 requêtes, aucune erreur**.

## Problem 2 — JWT

### Q4a — Endpoints

| Service | Endpoint | Accès | Pourquoi |
|---|---|---|---|
| Orders | `GET /`, `GET /health` | public | Sondes Kubernetes, aucune donnée. |
| Orders | `POST /api/orders` | CUSTOMER pour lui-même, ADMIN | On ne commande pas au nom d'un autre. |
| Orders | `GET /api/orders?userId=`, `GET /api/orders/{id}` | propriétaire, ADMIN | Contient le nom et l'adresse du client. |
| Orders | `POST /api/orders/{id}/cancel` | propriétaire, ADMIN | |
| Orders | `PATCH /api/orders/{id}/status` | ADMIN (ou Payments / Shipping en mTLS) | Sinon un client pourrait marquer sa commande « payée ». |
| Analytics | `/api/analytics/*`, `GET /activity` | ADMIN | Événements de tous les clients et adresses IP. |
| Analytics | `POST /activity` | interne | Appelé par le Gateway. Le Gateway refuse ce POST venant d'un client (405). |
| Gateway | `POST /registry/register` | jeton `X-Registry-Token` | Celui qui enregistre une adresse reçoit les JWT envoyés à ce service. |

### Q4b — Claims et validité

`iss` = `auth-service`, `aud` = `msoa-api`, `sub` (identifiant de l'utilisateur), `iat`, `exp`, et `role` (CUSTOMER ou ADMIN, 30 min) ou `scope` (partenaire, 15 min).

- **RS256** plutôt que HS256 : Auth signe avec sa clé privée, les autres n'ont que la clé publique. Un service compromis ne peut pas fabriquer de token. L'algorithme est fixé dans le code, jamais lu dans le token.
- **Durée courte** : un JWT ne se révoque pas facilement. 30 minutes limitent les dégâts d'un token volé.
- Pas de mot de passe ni d'adresse dans le token : son contenu est lisible par tous.

### Q4c — Où valider ? **Dans chaque service**

Une requête envoyée directement sur le port 8084 ne passe pas par le Gateway. Si lui seul vérifiait, elle serait acceptée. De plus, seul Orders sait à qui appartient une commande. Le Gateway transmet donc le token sans le modifier.

### Q6 — Transmission

Le frontend envoie `Authorization: Bearer <token>` (`apiClient.js`), le Gateway le transmet, Orders et Analytics le vérifient **localement** avec la clé publique (`JWT_PUBLIC_KEY_FILE`). Pas d'appel à Auth à chaque requête : pas de latence en plus, et Auth peut s'arrêter sans bloquer les commandes. Sans clé publique, le service **refuse de démarrer** : mieux vaut un arrêt visible qu'un service sans contrôle.

### Q7 — Tests

| Cas | Par le Gateway | Directement sur Orders | Explication |
|---|---|---|---|
| a) Sans JWT | 401 | 401 | On ne sait pas qui appelle. |
| b) JWT invalide ou expiré | 401 | 401 | Signature ou date refusée. |
| c) Permissions insuffisantes (commande d'un autre, client qui met « payée », client sur Analytics) | 403 | 403 | Appelant connu, mais non autorisé. |
| d) Permissions suffisantes | 201 / 200 | 200 | |

Le JWT expiré est testé par les tests automatiques (`tests/test_security.py`), les autres cas aussi sur le système complet.

## Problem 3 — mTLS

### Q8a — Communications à protéger

| Communication | Pourquoi | État |
|---|---|---|
| Orders → Inventory (gRPC) | Modifie le stock. | mTLS |
| Payments → Orders, Shipping → Orders | Changent le statut d'une commande. | mTLS |
| Orders → Payments (remboursement) | Déplace de l'argent. | Code prêt ; mTLS dès que l'image Payments 3.0 est publiée. |
| Orders → Catalog | Lecture de prix publics. | HTTP |
| Kafka, RabbitMQ, PostgreSQL | À chiffrer en production. | Non fait dans ce lab. |

### Q8b — Certificats et confiance

- Une **autorité de certification interne** (`services/auth/make_secrets.sh`) signe un certificat par service (`scripts/make_service_certs.sh`). Chaque conteneur reçoit seulement son dossier : `tls.crt`, `tls.key`, `ca.crt`.
- **Pourquoi une CA interne ?** Ces noms (`orders`, `inventory`) n'existent pas sur Internet, et nous ne voulons faire confiance qu'à nos propres services.
- L'identité est le nom DNS du certificat. Durée 90 jours. Les clés privées ne sont ni dans Git ni dans les images. Dans Kubernetes, ce sont des Secrets.

### Q9 — Implémentation

Orders écoute sur deux ports avec la même application :

- **8084 HTTP** : les utilisateurs, avec un JWT ;
- **8444 mTLS** : les services, avec un certificat (`CERT_REQUIRED`). `payments` peut seulement mettre `PAID`, `shipping` seulement `SHIPPED` et `DELIVERED`.

**Pourquoi deux ports ?** Un navigateur n'a pas de certificat client. L'exiger partout couperait le site ; le rendre facultatif ne protégerait rien.

**Pourquoi un sidecar NGINX pour Payments et Shipping ?** Leur code appelle Orders en HTTP. Le sidecar partage leur réseau, écoute seulement sur `127.0.0.1` et présente leur certificat. Le code de Taha et d'Imane ne change pas. Pour Kubernetes : `k8s/mtls/`.

### Q10 — Tests

| Client | Résultat | Explication |
|---|---|---|
| a) Certificat de Payments | 200 | Signé par notre CA et autorisé. |
| b) Aucun certificat | connexion coupée | Refusé pendant la négociation TLS : aucune requête n'arrive à l'application. |
| c) Certificat `payments` d'une autre CA | connexion coupée | Le bon nom ne suffit pas, il faut notre signature. |
| Certificat de notre CA, service non prévu (`catalog`) | 403 | Identité valide, mais aucun droit sur Orders. |

## Problem 4 — OAuth 2.0

### Q11 — Les trois scénarios

Le propriétaire des données est à chaque fois l'entreprise e-commerce.

| Client | Ressources | Scopes | Restrictions |
|---|---|---|---|
| Logiciel du comptable | Paiements, factures (Payments) | `payments:read` | Lecture seule, aucun remboursement. |
| Système de gestion de stock | Stock (Inventory) | `inventory:read`, `inventory:update` | Pas de réservation, aucune commande. |
| Fournisseurs | Leurs produits (Catalog) | un scope par action, par exemple `catalog:write` | Seulement leurs propres produits. |

### Q12 — Flux et tests

**Flux choisi : Client Credentials.** Le client est un logiciel, sans utilisateur devant un écran. Authorization Code demanderait une connexion humaine. Partager le mot de passe d'un ADMIN donnerait tous les droits.

1. Le partenaire envoie `client_id` et `client_secret` à `POST /api/auth/oauth/token`.
2. Auth répond avec un token de 15 minutes qui contient ses scopes.
3. Le partenaire appelle l'API par le Gateway avec ce token.
4. Le service vérifie la signature, puis le scope.

**Et Orders ?** Aucun des trois scénarios n'a besoin des commandes, qui contiennent le nom et l'adresse des clients. Orders et Analytics refusent donc tous les tokens de partenaires : c'est le principe du moindre privilège. Le test ci-dessous utilise le scénario du système de stock, à travers le Gateway.

| Opération avec `inventory:read` | Résultat |
|---|---|
| Lire le stock | 200 |
| Lire une commande | 403 |
| Lire les statistiques | 403 |
| Mauvais secret | 401 |

## En plus : remboursement d'une commande annulée

Annuler une commande payée demande maintenant le remboursement à Payments. La demande est écrite **dans la même transaction** que l'annulation, puis renvoyée jusqu'à la réponse : si Payments est arrêté, elle n'est pas perdue. Payments est idempotent, donc un double envoi ne rembourse qu'une fois. Testé : commande payée, annulée, stock rendu, paiement `REFUNDED`.

## Limites connues

- Un token volé reste valable jusqu'à 30 minutes.
- `POST /activity` n'a pas d'authentification à l'intérieur du réseau : seul le Gateway bloque les clients.
- Les secrets Kubernetes sont encodés, pas chiffrés, sans configuration supplémentaire du cluster.
- Les mots de passe par défaut de `compose.yaml` servent au développement ; `.env` permet de les changer.
- Payments et Shipping sur Kubernetes utilisent encore leurs manifests du Lab 7 ; les fichiers `k8s/mtls/` sont prêts, mais nous ne les avons testés qu'avec Docker Compose.
