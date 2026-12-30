# Lab 9 — Résilience et sécurité : service Payments (Taha)

Code : [`services/payments/`](../) · Kubernetes : [`k8s/`](../k8s/) · preuves : [`evidence/lab9/`](evidence/lab9/)

Tests :
- **24/12/2026, Kubernetes** (k3s v1.34.1, 1 nœud, 4 CPU) : autoscaling et mTLS.
- **28/12/2026, Docker Compose**, avec le vrai service Auth 3.0 de Youssef, l'API Gateway, Orders, Catalog, Inventory, Kafka et RabbitMQ : JWT, OAuth 2.0, et mTLS avec la CA de l'équipe.
- **30/12/2026, Docker Compose et Kubernetes**, avec Orders 3.0 (Douae) et Inventory du Lab 9 (Amal) : mTLS dans les deux sens et remboursement automatique.

| Questions | État |
|---|---|
| Q1 à Q3 (autoscaling) | fait et mesuré pour Payments |
| Q4, Q6, Q7 (JWT) | fait et testé pour Payments, en direct et à travers l'API Gateway |
| Q5 (Auth émet le JWT) | fait par Youssef ([PR 56](https://github.com/DOUAEM449/MSOA-E-com-Microservices/pull/56)) |
| Q8 à Q10 (mTLS) | fait et testé avec Orders : annuler une commande payée la rembourse |
| Q11, Q12 (OAuth 2.0) | scénario du comptable fait et testé avec Auth |

## Problem 1 — Variations de charge

### Q1

**a. HPA.** Le trafic varie, mais le coût d'une requête reste le même : il faut plus de Pods, pas des Pods plus gros. Payments s'y prête, car il ne garde aucun état : tout est dans PostgreSQL.

- **VPA** ajuste les `requests` d'un Pod. Il réagit lentement, redémarre souvent les Pods pour appliquer ses valeurs, et ne dépasse pas la taille d'un nœud. Il sert plutôt à trouver de bonnes `requests`.
- **Les deux sur le CPU** se gênent : le HPA calcule un pourcentage de la `request`, que le VPA modifie en même temps.

**b. Utilisation moyenne** = CPU utilisé / CPU demandé

| Période | Calcul | Utilisation |
|---|---|---|
| Heures normales | 40m / 200m | **20 %** |
| Vente flash | 180m / 200m | **90 %** |

**c. Réplicas désirés** = ⌈réplicas actuels × utilisation / cible⌉, borné entre 1 et 6

| Période | Calcul | Réplicas |
|---|---|---|
| Heures normales | ⌈3 × 20 / 70⌉ = ⌈0,86⌉ | **1** |
| Vente flash | ⌈3 × 90 / 70⌉ = ⌈3,86⌉ | **4** |

Le HPA ne fait rien si l'écart à la cible est inférieur à 10 % (tolérance par défaut). Ce n'est pas le cas ici : 20/70 = 0,29 et 90/70 = 1,29. Ensuite, 4 Pods se partagent 540m, soit 135m chacun (67,5 %) : le système reste à 4.

### Q2 — Manifests

| Fichier | Changement |
|---|---|
| [`hpa.yaml`](../k8s/hpa.yaml) | nouveau : cible 70 % de CPU, 1 à 6 réplicas |
| [`deployment.yaml`](../k8s/deployment.yaml) | `cpu: 200m` en `requests`, `startupProbe`, image 3.0 |
| [`postgres.yaml`](../k8s/postgres.yaml) | nouveau : une base commune à tous les Pods, à la place du volume SQLite du Lab 7 |

```bash
bash services/auth/make_secrets.sh && bash scripts/make_service_certs.sh   # une fois : clés JWT, CA et certificats
bash scripts/k8s_secrets.sh               # les met dans le cluster, avec le mot de passe de la base
cd services/payments
kubectl apply -f k8s/postgres.yaml -f k8s/deployment.yaml -f k8s/service.yaml -f k8s/hpa.yaml
```

> **Problème trouvé pendant les tests.** Sur un nœud chargé, un Pod met plus de 30 s à démarrer. La `livenessProbe` du Lab 7 le tuait avant la fin. Or le HPA crée justement des Pods quand le nœud est chargé. La `startupProbe` laisse maintenant jusqu'à 2 minutes au démarrage.

### Q3 — Mesures ([`q3-autoscaling.txt`](evidence/lab9/q3-autoscaling.txt))

```bash
kubectl top pods -l app=payments          # CPU réel de chaque Pod
kubectl get hpa payments-service          # utilisation / cible, réplicas
kubectl get deploy payments-service       # Pods prêts
kubectl describe hpa payments-service     # décisions et raisons
```

La charge vient de `fortio`, dans le cluster : `GET /api/payments` avec un JWT, à débit constant. Une requête coûte environ 16 ms de CPU. Avec 3 Pods, **2 requêtes/s** donnent environ 35m par Pod, et **28 requêtes/s** environ 170m : proche des 40m et 180m de l'énoncé.

| Scénario | CPU moyen avant le HPA | Théorie | Observé |
|---|---|---|---|
| A. Heures normales, 3 réplicas | 34m (17 %) | 20 % → **1** | **1**, après 5 min |
| C. Vente flash, 3 réplicas | 172m (86 %) | 90 % → **4** | **4** tout de suite, stable à 66-75 %, puis **5** après environ 1 min 40 |
| B. La vente commence avec 1 réplica | — | — | 1 → 5 en 1 min 30, 5 Pods prêts après 2 min |
| D. Fin de la vente | 10 % | **1** | 5 → **1**, après 5 min |

Pendant les ventes (B et C), **15 952 requêtes sur 15 952** ont reçu `200`.

**Pourquoi 5 et pas 4 ?** La première décision est celle du calcul. Mais avec 4 Pods, l'utilisation reste proche de la cible, et la tolérance s'arrête à 77 % : au-dessus, ⌈4 × 78 / 70⌉ = 5. Une pointe courte a suffi ; nos relevés, toutes les 15 s, ne montrent pas sa valeur exacte. Le calcul suppose un CPU constant, alors qu'il varie, et qu'un Pod qui démarre utilise jusqu'à 470m pendant quelques secondes. L'écart va dans le bon sens : un Pod de trop plutôt qu'un de moins.

**Pourquoi 5 minutes pour descendre ?** C'est la fenêtre de stabilisation par défaut. On la garde : une courte pause pendant la vente ne supprime pas de Pods.

**Limites**
- En B, le seul Pod actif est saturé (490m sur 500m) et la latence moyenne monte à 275 ms, contre 151 ms en C. La vente étant à heure fixe, on peut passer `minReplicas` à 4 un peu avant 20 h (CronJob ou KEDA).
- `minReplicas: 1` est imposé par l'énoncé. Avec un seul Pod, une panne arrête les paiements pendant le redémarrage : 2 serait plus sûr.
- Un client qui garde ses connexions ouvertes n'utilise pas les nouveaux Pods. Le `nginx.conf` du Lab 7, avec ses IP fixes, ne les voit pas non plus : avec un HPA, il faut passer par le nom du Service.

## Problem 2 — JWT

### Q4

**a. Endpoints** ([`main.py`](../main.py), règles dans [`security.py`](../security.py))

| Endpoint | Accès | Qui |
|---|---|---|
| `GET /`, `GET /health` | public | sondes de Kubernetes |
| `GET /api/payments` | protégé | administrateur, comptable externe |
| `GET /api/payments/order/{orderId}` | protégé | le client qui a payé, administrateur, comptable externe |
| `POST /api/payments` | protégé | le propriétaire de la commande |
| `POST /api/payments/order/{orderId}/refund` | protégé | **le service Orders seulement** (certificat, Problem 3) |

Un administrateur ne peut ni payer à la place d'un client, ni rembourser directement : il annule la commande dans Orders, qui demande le remboursement.

**b. Contrat du JWT**, défini par Auth et commun à toute l'équipe

| Claim | Valeur | Rôle |
|---|---|---|
| `iss` | `auth-service` | qui a émis le jeton |
| `aud` | `msoa-api` | à qui il est destiné |
| `sub` | id de l'utilisateur, ou du client OAuth | vérifier le propriétaire (`userId` de la commande) |
| `role` | `CUSTOMER` ou `ADMIN` | droits d'un utilisateur |
| `scope` | ex. `payments:read` | droits d'un partenaire externe (pas de `role`) |
| `iat`, `exp` | dates | durée de vie |
| `jti` | identifiant unique | suivre un jeton dans les logs |

Ni nom ni e-mail : le contenu d'un JWT est signé, pas chiffré, donc lisible par tous.

- **Signature : RS256.** Auth signe avec sa clé privée, les autres vérifient avec la clé publique. Avec HS256, chaque service aurait le secret, et un service compromis pourrait se fabriquer un jeton `ADMIN`.
- **Durée : 30 min** pour un utilisateur, **15 min** pour un partenaire. Personne ne demande à Auth si un jeton est encore valable : il reste accepté jusqu'à `exp`, même après un logout. Une durée courte limite ce risque. Un partenaire redemande un jeton automatiquement, il peut donc en avoir un plus court.

Vérifications, dans l'ordre : signature avec l'algorithme **fixé dans le code** (jamais lu dans le jeton) ; `exp` et `iat` (10 s de tolérance entre horloges) ; `iss` ; `aud` ; présence de tous les claims obligatoires ; puis les droits.

**c. Où valider ?** Dans **chaque microservice**, par lui-même. Le Gateway peut refuser plus tôt les jetons invalides, mais il ne suffit pas : un Pod compromis appelle `http://payments:8085` directement. La décision d'accès se prend aussi dans le service, car lui seul sait à qui appartient un paiement.

### Q5 — Auth (Youssef)

Auth signe les jetons avec sa clé privée ([`tokens.py`](../../auth/tokens.py)) et Payments ne reçoit que la clé publique. Un test de Payments fait signer des jetons par le code d'Auth et vérifie qu'ils sont acceptés ([`test_security.py`](../tests/test_security.py)). Il a une raison concrète : notre première version attendait `iss = msoa-auth`, et aurait répondu `401` à tous les clients.

### Q6 — Validation dans Payments

- La clé publique est lue une fois au démarrage. **Sans elle, le service refuse de démarrer** : il ne pourrait vérifier personne.
- Dans Compose, le job `jwt-public-key` copie seulement `public.pem` dans un volume. Payments n'a jamais accès au dossier qui contient aussi la clé privée.
- `401` : identité inconnue (jeton absent, invalide, expiré). `403` : identité connue, droits insuffisants.
- Nouvelle colonne `user_id` : on compare le `sub` du jeton au client qui a payé, sans rappeler Orders. Les paiements d'avant le Lab 9 n'ont pas de propriétaire : seuls l'administrateur et le comptable les voient.
- **Frontend et Gateway** : rien à changer pour la transmission. [`apiClient.js`](../../../src/services/apiClient.js) envoie déjà `Authorization: Bearer`, et le Gateway le transmet (vérifié en Q7).

### Q7 — Vérification ([`q7-jwt.txt`](evidence/lab9/q7-jwt.txt))

| Scénario | Requête | Résultat |
|---|---|---|
| a. Sans JWT | lister, payer, par le Gateway ou en direct | **401** `Authentication required` |
| b. Expiré | lister | **401** `Token has expired` |
| b. `CUSTOMER` modifié en `ADMIN` | lister | **401** `Invalid token` : la signature ne correspond plus |
| c. Client | lister tous les paiements | **403** |
| c. Autre client | payer ou lire la commande de `user-1` | **403** |
| c. Administrateur | rembourser sur le port 8085 | **403** |
| d. Propriétaire | payer, lire son paiement | **201**, **200** |
| d. Administrateur | lister | **200** |

Les jetons viennent de `POST /api/auth/login`. Les appels passent par l'API Gateway. L'appel direct au port 8085 sans jeton est aussi refusé : c'est le cas « contourner le Gateway » de la Q4c.

**Auth arrêté**, Payments accepte toujours un jeton valide : la vérification ne dépend pas de lui. C'est l'avantage du JWT, et aussi sa limite, vue en Q4b : un logout n'annule pas le jeton.

Les tests automatiques couvrent aussi `alg: none`, HS256 signé avec la clé publique, une autre clé, un autre `iss` ou `aud`, et l'absence de `exp` ([`test_security.py`](../tests/test_security.py)).

## Problem 3 — mTLS

### Q8

**a. Communications de Payments à protéger**

| Communication | Risque |
|---|---|
| **Orders → Payments** : remboursement | un service compromis se fait passer pour Orders et rembourse. **Choisie pour la Q9** |
| Payments → Orders : lire la commande, la passer à `PAID` | une fausse demande `PAID` fait livrer une commande non payée. **Protégée aussi**, sur le port 8444 d'Orders |
| Gateway → Payments | les JWT circulent en clair |
| Payments → PostgreSQL, RabbitMQ, Kafka | montants, adresses des clients, mots de passe |

**b. Certificats** ([`make_service_certs.sh`](../../../scripts/make_service_certs.sh), commun à l'équipe)

| Dossier | Pour qui | Noms DNS | Usage |
|---|---|---|---|
| `secrets/payments` | Payments | `payments`, `payments-mtls` | serveur pour Orders, client d'Orders |
| `secrets/orders` | Orders | `orders` | serveur pour Payments, client de Payments |

Chaque dossier contient `tls.crt`, sa clé `tls.key`, et `ca.crt` pour vérifier les autres. Un conteneur ne reçoit que le sien.

La confiance passe par une **autorité interne**, commune à l'équipe et créée par [`make_secrets.sh`](../../auth/make_secrets.sh) : chaque service accepte les certificats qu'elle signe, sans connaître les autres à l'avance. L'identité est le nom DNS du certificat (`subjectAltName`). La clé `ca.key` ne va jamais dans le cluster : celui qui l'a peut créer n'importe quelle identité. Les certificats durent 90 jours. En production, `cert-manager` ou un service mesh les renouvellerait automatiquement.

### Q9 — Orders → Payments ([`mtls_server.py`](../mtls_server.py), [`mtls.yaml`](../k8s/mtls.yaml))

La même application est lancée une deuxième fois, sur le port **8445**, avec `ssl.CERT_REQUIRED`. Elle a son propre Deployment, `payments-mtls` : les appels internes ne comptent pas dans le CPU du HPA.

Deux contrôles différents :

1. **Authentification**, par TLS : sans certificat signé par notre CA, la connexion est coupée avant toute requête HTTP.
2. **Autorisation**, par Payments : seul le nom `orders` peut rembourser. C'est ce qui répond au scénario de l'audit : **Shipping a lui aussi un certificat valide**. Avec le contrôle 1 seul, il pourrait encore rembourser.

Sur le port 8085, le remboursement répond toujours `403`, même à un administrateur.

```bash
docker compose up -d                 # Compose : payments-mtls démarre avec le reste
kubectl apply -f k8s/mtls.yaml       # Kubernetes, après scripts/k8s_secrets.sh (Q2)
```

**Côté Orders (Douae)** : [`refunds.py`](../../orders/refunds.py) appelle `https://payments-mtls:8445` avec le certificat `orders` après chaque annulation, et recommence jusqu'à la réponse.

**L'autre sens, Payments → Orders** : Payments présente son certificat lui-même (`_orders_tls` dans [`main.py`](../main.py)) quand `ORDERS_URL` commence par `https`. Orders lui permet seulement de lire une commande et de la passer à `PAID`.

> **Problème trouvé pendant les tests.** Au départ, un sidecar NGINX présentait ce certificat à la place de Payments, en partageant son réseau. Dans Compose, quand Payments plantait et que Docker le redémarrait, il recevait un nouveau réseau et le sidecar restait dans l'ancien : tous les paiements répondaient `503` jusqu'à une intervention manuelle. Sans sidecar, le même test passe.

### Q10 — Vérification ([`q10-mtls.txt`](evidence/lab9/q10-mtls.txt))

Mêmes résultats dans Kubernetes et dans Compose. Les raisons viennent du log de Kubernetes.

| Certificat client | Résultat | Raison dans le log du serveur |
|---|---|---|
| a. `orders`, signé par notre CA | **200**, paiement `REFUNDED` | — |
| b. Aucun | connexion coupée | `PEER_DID_NOT_RETURN_A_CERTIFICATE` |
| c. `orders`, signé par une autre CA | connexion coupée | `CERTIFICATE_VERIFY_FAILED` |
| `shipping`, signé par notre CA | **403** | `Refund refused to shipping` |

- **b et c** échouent pendant la négociation TLS : il n'y a pas de code HTTP. En c, le nom est le bon, mais n'importe qui peut écrire « orders » dans un certificat : c'est la signature de la CA qui compte.
- **La vérification est mutuelle** : sans `ca.crt`, le client refuse aussi le serveur.
- **Chiffrement** : TLS 1.3, `TLS_AES_256_GCM_SHA384`.

**Scénario complet avec Orders 3.0**, à travers l'API Gateway :

| Situation | Résultat |
|---|---|
| Le client paie, puis annule | paiement `REFUNDED` en 1 à 2 s, sans autre action |
| `payments-mtls` arrêté pendant l'annulation | l'annulation réussit, Orders réessaie, remboursé après le redémarrage |
| Payments plante, Docker le redémarre | le paiement suivant répond **201** |

## Problem 4 — Partenaires externes

### Q11

**a. Acteurs**

| | Client | Propriétaire des données | Ressources protégées |
|---|---|---|---|
| **Comptabilité** | logiciel du comptable | l'entreprise | paiements : `GET /api/payments`, `GET /api/payments/order/{orderId}` |
| **Stock** | système de gestion du partenaire | l'entreprise | quantités dans Inventory |
| **Fournisseurs** | portail des fournisseurs | chaque fournisseur, pour ses produits | produits dans Catalog |

**b. Scopes et restrictions**

| | Scopes | Restrictions | Flow |
|---|---|---|---|
| **Comptabilité** | `payments:read` | lecture seule, ni paiement ni remboursement ; aucune donnée personnelle du client dans les réponses | client credentials |
| **Stock** | `inventory:read`, `inventory:update` | quantités seulement ; pas `reserve` ni `release`, réservés à Orders | client credentials |
| **Fournisseurs** | `catalog:create`, `catalog:update` | seulement **ses** produits : le scope ne suffit pas, il faut comparer `sub` au fournisseur du produit | authorization code + PKCE |

Ces scopes sont ceux qu'Auth accepte ([`oauth.py`](../../auth/oauth.py)). Inventory a l'endpoint qui fixe une quantité ([PR 55](https://github.com/DOUAEM449/MSOA-E-com-Microservices/pull/55), Amal). Catalog n'a encore ni écriture ni notion de fournisseur (Salma).

### Q12 — Accès du comptable

**Flow choisi : client credentials.** Le logiciel lit les comptes de l'entreprise, sans utilisateur connecté, et l'accès est décidé à l'avance par l'entreprise. L'authorization code sert quand une personne donne accès à **ses propres** données, comme les fournisseurs. L'accès est durable : le logiciel redemande un jeton toutes les 15 minutes, et supprimer son compte dans Auth suffit pour y mettre fin, au plus tard 15 minutes après. Limite : le jeton identifie le cabinet, pas la personne qui a lu les données.

1. L'équipe crée son compte dans Auth : `python create_oauth_client.py accounting-partner "External accountant" payments:read`. Le comptable reçoit un `client_id` et un secret **à lui**, jamais un compte interne.
2. `POST /api/auth/oauth/token` avec `grant_type=client_credentials` renvoie un JWT de 15 min avec le scope `payments:read`.
3. Payments vérifie ce JWT comme les autres (Q4b), puis le scope.

Résultats ([`q12-oauth.txt`](evidence/lab9/q12-oauth.txt)) :

| Opération | Résultat |
|---|---|
| Demander un jeton, mauvais secret | **401** `invalid_client` |
| Demander aussi `inventory:update` | **400** `invalid_scope` |
| Demander un jeton, bon secret | **200**, scope `payments:read` |
| Lister les paiements, lire un paiement | **200** |
| Créer un paiement, rembourser, lister les utilisateurs d'Auth | **403** |
| Lire les paiements avec les scopes du stock | **403** |
| Jeton du comptable expiré | **401** |

## Tests automatiques

104 tests réussis sur PostgreSQL 16 ([`pytest.txt`](evidence/lab9/pytest.txt)), dont 47 pour le Lab 9. Ceux du mTLS ouvrent de vraies connexions TLS.

## Ce qu'il reste à faire en équipe

- **Shipping (Imane)** : il utilise encore le sidecar NGINX, avec le même problème après un redémarrage (Q9). La fonction `_orders_tls` de Payments peut être reprise.
- **Auth sur Kubernetes (Youssef)** : son Deployment utilise encore l'image 1.0, sans les clés JWT. Dans le cluster, Payments 3.0 refuse les jetons de cette version.
