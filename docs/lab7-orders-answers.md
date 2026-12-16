# Lab 7 — Orchestration : service Orders (Douae)

Fichiers : [`services/orders/k8s/`](../services/orders/k8s/) · preuves : [`lab7-evidence/douae/`](lab7-evidence/douae/)
Image : `douaemoussaoui1/orders-service:1.0` (publiée au Lab 6) · cluster : Kubernetes de Docker Desktop (1 nœud).

Infrastructure partagée utilisée par Orders (dossier [`k8s/infra/`](../k8s/infra/), voir [`k8s/README.md`](../k8s/README.md)) : `kafka`, `rabbitmq`.

## Part II — Déploiement avec Kubernetes

### Q2 — Deployment ([`deployment.yaml`](../services/orders/k8s/deployment.yaml))

**a.** Une ressource **Deployment** : elle déclare l'état désiré (image, nombre de réplicas) et, via son ReplicaSet, recrée les Pods manquants. `apiVersion: apps/v1`, `kind: Deployment`.

**b.** `metadata.name: orders-service`.

**c.** `spec.replicas: 3`.

**d.** Label `app: orders` sur les Pods (`spec.template.metadata.labels`) et le même dans `spec.selector.matchLabels` : le Deployment gère exactement les Pods qui portent ce label.

**e.** Conteneur `orders`, image `douaemoussaoui1/orders-service:1.0`, `containerPort: 8084` (port de la commande `uvicorn` du Dockerfile).

**f.** Orders appelle d'autres services, donc il a besoin de leurs adresses. Dans le cluster, ce sont les **noms des Services** (DNS de Kubernetes), pas `localhost` :

| Variable | Valeur | Rôle |
|---|---|---|
| `CATALOG_URL` | `http://catalog:8082` | nom et prix des produits (REST) |
| `INVENTORY_URL` | `http://inventory:8083` | réservation du stock, repli REST |
| `INVENTORY_GRPC_ADDR` | `inventory:50051` | réservation du stock (gRPC, Lab 3) |
| `GRPC_DNS_RESOLVER` | `native` | voir l'encadré ci-dessous |
| `KAFKA_BOOTSTRAP_SERVERS` | `kafka:9092` | événements `OrderCreated`, `OrderStatusChanged` (Lab 4) |
| `KAFKA_TOPIC` | `ecommerce-events` | topic commun |
| `ORDERS_DB_PATH` | `/data/orders.db` | base SQLite sur le volume partagé |

> **Problème rencontré : gRPC et DNS.** Au premier test, toute création de commande échouait avec `The inventory service timed out.`. Le port 50051 était pourtant ouvert. Le résolveur DNS propre à gRPC (c-ares) met **3 s** à résoudre `inventory` dans le cluster (il essaie les domaines de recherche de Kubernetes un par un). Le délai gRPC d'Orders est de 2 s, donc chaque appel expirait. Avec le résolveur du système (`GRPC_DNS_RESOLVER=native`), la résolution prend 0,00 s et la réservation fonctionne.

**g.** Mesures avec `docker stats` sur le conteneur du Lab 6 : **46 MiB** de mémoire, au repos comme sous 400 requêtes ; CPU 0,2 % au repos, environ 2,5 % sous charge.

| | requests | limits | Justification |
|---|---|---|---|
| CPU | `100m` | `500m` | 0,1 cœur suffit pour placer le Pod et couvrir le trafic normal. La limite à 0,5 cœur empêche un Pod très sollicité de priver les autres services du nœud. Pour plus de débit, on ajoute des réplicas. |
| Mémoire | `96Mi` | `256Mi` | La requête couvre les 46 MiB mesurés avec une marge. La limite (environ 5 fois la mesure) laisse de la place aux tampons gRPC et Kafka ; au-delà, une fuite mémoire fait redémarrer le Pod au lieu de saturer le nœud. |

**h.** Fichier assemblé : [`deployment.yaml`](../services/orders/k8s/deployment.yaml). Il ajoute aussi des sondes `readinessProbe` et `livenessProbe` sur `/health` : un Pod ne reçoit du trafic qu'une fois prêt, et il est redémarré s'il ne répond plus.

> **Trois réplicas et une base SQLite.** Avec une base par Pod, une commande créée sur un Pod serait introuvable sur les deux autres : `GET /api/orders/{id}` répondrait 404 deux fois sur trois. Les 3 Pods montent donc le **même volume** ([`pvc.yaml`](../services/orders/k8s/pvc.yaml)) et partagent `/data/orders.db` ; les verrous de fichier de SQLite gardent les écritures cohérentes. Cela fonctionne ici parce que le cluster n'a qu'un nœud. Sur cinq serveurs réels, il faudrait un serveur de base de données (PostgreSQL) commun aux réplicas.

### Q3 — Service ([`service.yaml`](../services/orders/k8s/service.yaml))

**a.** Une ressource **Service** : un nom DNS et une IP stables devant un groupe de Pods dont les IP changent. `apiVersion: v1`, `kind: Service`.

**b.** `metadata.name: orders`. C'est le nom qu'utilisent le gateway, Payments et Shipping (`http://orders:8084`), comme dans Docker Compose.

**c.** `selector: app: orders`, le label des Pods de la Q2.

**d.** `port: 8084` (port du Service) et `targetPort: 8084` (port du conteneur).

**e.** **`ClusterIP`**. Le client passe par l'API Gateway (Lab 5), qui est lui-même dans le cluster. Orders n'a donc pas besoin d'être joignable de l'extérieur. `ClusterIP` donne une adresse accessible seulement depuis le cluster, ce qui limite l'exposition.

**f.** Fichier assemblé : [`service.yaml`](../services/orders/k8s/service.yaml).

### Q4 — Déploiement et validation ([`q4-orders.txt`](lab7-evidence/douae/q4-orders.txt))

**a.**
```bash
kubectl apply -f k8s/infra/                    # kafka, kafka-init, rabbitmq (une fois pour l'équipe)
kubectl apply -f services/orders/k8s/pvc.yaml
kubectl apply -f services/orders/k8s/deployment.yaml
kubectl apply -f services/orders/k8s/service.yaml
```

**b.**
```bash
kubectl get deployments
kubectl get pods -o wide
kubectl get services
```

**c.** `kubectl get deploy orders-service` affiche `READY 3/3` : `spec.replicas = 3` et `status.readyReplicas = 3`.

**d.**
```bash
kubectl port-forward svc/orders 18084:8084
curl http://127.0.0.1:18084/health
curl -X POST http://127.0.0.1:18084/api/orders -H "Content-Type: application/json" \
  -d '{"userId":"user-1","customer":{"name":"Test K8s","address":"1 rue","city":"Casa"},"items":[{"productId":1,"quantity":1}]}'
```

Résultats :
- La commande est créée (201, `PENDING_PAYMENT`, total 8499).
- Le stock du produit 1 passe de 12 à 11 : la réservation par gRPC vers Inventory fonctionne.
- L'événement `OrderCreated` est bien dans le topic Kafka `ecommerce-events`.
- La même commande est lue 30 fois depuis un Pod du cluster, à travers le Service : **30 réponses 200**, réparties 12 / 10 / 8 entre les 3 Pods. La base partagée fonctionne.

> `kubectl port-forward svc/orders` choisit **un seul** Pod et lui envoie tout : 12 requêtes sur 12 au même Pod. Pour voir la répartition du Service, il faut appeler `orders:8084` depuis l'intérieur du cluster.

## Part III — Tolérance aux pannes et répartition de charge

### Q5 — Stratégie ([`nginx.conf`](../services/orders/k8s/nginx.conf))

**a.** **Round robin pondéré** (*weighted round robin*). Les serveurs n'ont pas la même capacité (de 4 à 24 cœurs). Un round robin simple donnerait autant de requêtes au plus faible qu'au plus puissant. Avec des poids, chaque réplica reçoit une part proportionnelle à la capacité de sa machine. `least_conn` réagit à la charge, mais ne tient pas compte de la capacité. `ip_hash` sert à garder un client sur le même serveur, ce dont Orders n'a pas besoin : sa base est partagée.

**b.** Poids **6 / 4 / 3**, soit le nombre de cœurs des serveurs E (24), D (16) et C (12), divisé par 4. Sur 13 requêtes : 6, 4 et 3. Le serveur A (4 cœurs), celui qui tombait sous la charge (Part I), ne reçoit pas de réplica d'Orders. Mêmes poids que pour Auth (Youssef), pour un placement cohérent dans l'équipe.

### Q6 — NGINX dans Kubernetes ([`nginx.yaml`](../services/orders/k8s/nginx.yaml))

**a.** `kubectl get pods -l app=orders -o custom-columns=NAME:.metadata.name,IP:.status.podIP` ; les trois IP sont écrites dans le bloc `upstream` de `nginx.conf`.

**b.** Un **ConfigMap** contient `nginx.conf`. Un **Deployment** lance l'image officielle `nginx:1.27-alpine` et monte ce fichier à la place de `/etc/nginx/nginx.conf`.
```bash
kubectl create configmap orders-nginx-conf --from-file=services/orders/k8s/nginx.conf
kubectl apply -f services/orders/k8s/nginx.yaml
```

**c.** Service `orders-nginx` de type `NodePort` (port 30084), pour un accès depuis l'extérieur du cluster. Docker Desktop (mode *kind*) ne publie pas les ports de nœud sur Windows ; on teste donc avec `kubectl port-forward svc/orders-nginx 18080:80`, qui passe bien par NGINX.

**d.** 130 requêtes, comptées grâce à l'en-tête `X-Upstream` ajouté par NGINX ([`q6d-nginx-weights.txt`](lab7-evidence/douae/q6d-nginx-weights.txt)) :

| Pod | Poids | Attendu | Obtenu |
|---|---|---|---|
| 10.244.0.16 | 6 | 60 | **60** |
| 10.244.0.17 | 4 | 40 | **40** |
| 10.244.0.20 | 3 | 30 | **30** |

La répartition correspond exactement aux poids.

### Q7 — Tolérance aux pannes ([`q7-reconciliation.txt`](lab7-evidence/douae/q7-reconciliation.txt))

**a.** État désiré : `spec.replicas = 3`. État réel : `status.readyReplicas = 3`, soit 3 Pods `Running`.

**b.** `kubectl delete pod orders-service-569dcd44c4-jrt5w` (le Pod de poids 6, IP 10.244.0.16).

**c.** Dès la suppression, l'état réel (2 Pods) ne correspond plus à l'état désiré (3). Le contrôleur du ReplicaSet observe cet écart dans sa boucle de réconciliation et crée un nouveau Pod à partir du modèle du Deployment (événement `SuccessfulCreate`). Le nouveau Pod est `Running` mais pas encore prêt pendant quelques secondes, le temps de la `readinessProbe`. Ensuite `READY` revient à 3/3, sans intervention humaine.

**d.**

| | Nom | IP |
|---|---|---|
| Pod supprimé | `orders-service-569dcd44c4-jrt5w` | 10.244.0.16 |
| Pod de remplacement | `orders-service-569dcd44c4-mlpxf` | 10.244.0.22 |

Le préfixe `orders-service-569dcd44c4` (Deployment + ReplicaSet) est le même, mais le suffixe et l'**IP** sont nouveaux. Un Pod est jetable : Kubernetes ne le répare pas, il en crée un autre.

**e.** Non ([`q7e-nginx-after-failure.txt`](lab7-evidence/douae/q7e-nginx-after-failure.txt)). Sur 40 requêtes, 21 réussissent sur les deux anciens Pods, mais **19 échouent** (aucune réponse avant le délai de 4 s). Le nouveau Pod ne reçoit rien.

`nginx.conf` contient des **IP fixes**, lues une seule fois au démarrage. NGINX continue d'envoyer la part de poids 6 vers 10.244.0.16, qui n'existe plus, et ignore 10.244.0.22. Kubernetes a bien rétabli 3 réplicas, mais NGINX n'en sait rien.

**Solution proposée** : ne plus écrire d'IP de Pods dans la configuration.
- Le plus simple : mettre le nom du Service (`server orders:8084;`) dans l'upstream. Le Service suit automatiquement les Pods présents, mais NGINX ne voit alors qu'une adresse : les poids par Pod disparaissent.
- Pour garder les poids : un Service *headless* (`clusterIP: None`) qui renvoie l'IP de chaque Pod prêt, et un upstream qui résout ce nom régulièrement (`resolver kube-dns.kube-system.svc.cluster.local valid=5s;` et `server orders-headless...:8084 resolve;`, disponible dans NGINX open source depuis la version 1.27.3).
- À l'échelle de la production : un contrôleur Ingress NGINX, qui met à jour l'upstream à chaque changement des Endpoints. On peut aussi activer `proxy_next_upstream` avec un `proxy_connect_timeout` court, pour qu'une requête vers un Pod disparu soit réessayée ailleurs au lieu d'attendre.
