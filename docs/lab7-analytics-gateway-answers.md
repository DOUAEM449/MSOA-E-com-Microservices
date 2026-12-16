# Lab 7 — Orchestration : services Analytics et API Gateway

Déployés et testés sur le cluster local de Docker Desktop (kind, 1 nœud). Fichiers : [`services/analytics/k8s/`](../services/analytics/k8s/) et [`services/api-gateway/k8s/`](../services/api-gateway/k8s/). Preuves : [`docs/lab7-evidence/douae/`](lab7-evidence/douae/).

## Part II — Déploiement avec Kubernetes

### Q2 — Deployment

| | Analytics | API Gateway |
|---|---|---|
| **a.** Ressource | `apps/v1`, `Deployment` | `apps/v1`, `Deployment` |
| **b.** `metadata.name` | `analytics-service` | `api-gateway` |
| **c.** `spec.replicas` | 3 | 3 |
| **d.** Label et `selector` | `app: analytics` | `app: api-gateway` |
| **e.** Image | `douaemoussaoui1/analytics-service:1.0` | `douaemoussaoui1/api-gateway:1.0` |
| **e.** `containerPort` | 8087 | 8080 |

Un **Deployment** gère un ReplicaSet, qui maintient en permanence le nombre de Pods demandé.

**f.** Variables d'environnement :
- **Analytics** : `KAFKA_BOOTSTRAP_SERVERS=kafka:9092` et `KAFKA_TOPIC=ecommerce-events`, pour lire les événements du Lab 4.
- **API Gateway** : `SERVICES`, la liste « nom logique = adresse » à inscrire dans le Service Registry (Lab 5). Les adresses sont les noms des Services Kubernetes (`http://auth:8081`, `http://orders:8084`…).

**g.** Mesures dans les Pods (cgroup), pendant 300 requêtes envoyées en 9,7 s à travers le gateway ([`q4-analytics-gateway.txt`](lab7-evidence/douae/q4-analytics-gateway.txt)) :

| Par Pod | Analytics | API Gateway |
|---|---|---|
| Mémoire | 44 à 50 MiB | 45 MiB |
| CPU consommé | 56 à 652 ms (7 % d'un cœur au plus) | 527 à 580 ms (6 % d'un cœur) |

| | requests | limits | Justification |
|---|---|---|---|
| CPU | `100m` | `500m` | La requête couvre la charge mesurée. La limite empêche un Pod de priver les autres services du nœud. |
| Mémoire | `96Mi` | `256Mi` | La requête vaut environ le double de la mesure. La limite (5 fois la mesure) laisse une marge ; une fuite mémoire redémarre le Pod au lieu de saturer le nœud. |

**h.** Fichiers assemblés : [`analytics/k8s/deployment.yaml`](../services/analytics/k8s/deployment.yaml) et [`api-gateway/k8s/deployment.yaml`](../services/api-gateway/k8s/deployment.yaml). Ils contiennent aussi des sondes `readinessProbe` et `livenessProbe` sur `/health`.

> **Analytics : trois réplicas et une base SQLite.** Les 3 Pods sont dans le même groupe Kafka (`analytics-service`). Kafka donne donc à chacun **une des 3 partitions** du topic, et chaque événement n'est traité qu'une fois. Avec une base par Pod, `/api/analytics/summary` ne montrerait que les événements d'une partition, et le résultat changerait d'une requête à l'autre. Les 3 Pods partagent donc un volume ([`pvc.yaml`](../services/analytics/k8s/pvc.yaml)). Cela suffit sur un cluster à un nœud ; sur cinq serveurs, il faudrait une base commune comme PostgreSQL.
>
> Limite connue : `POST /api/analytics/replay` n'est reçu que par un Pod, qui ne relit que sa propre partition.

> **API Gateway : trois réplicas et un registre en mémoire.** Le Service Registry du Lab 5 est stocké dans la mémoire de chaque processus. Dans Docker Compose, un conteneur `registrar` le remplit une fois. Avec 3 Pods, ce job n'en remplirait qu'un seul, et un Pod recréé démarrerait vide : le gateway répondrait 503. Chaque Pod remplit donc **son propre registre** au démarrage, avec un hook `postStart`. Kubernetes ne déclare pas le Pod prêt avant la fin du hook. Le code du gateway n'a pas changé.
>
> Limite connue : un `POST /registry/register` envoyé à la main ne modifie qu'un seul Pod. Pour ajouter un service, on modifie `SERVICES` et on refait `kubectl apply`.

### Q3 — Service

| | Analytics | API Gateway |
|---|---|---|
| **a.** Ressource | `v1`, `Service` | `v1`, `Service` |
| **b.** `metadata.name` | `analytics` | `api-gateway` |
| **c.** `selector` | `app: analytics` | `app: api-gateway` |
| **d.** `port` → `targetPort` | 8087 → 8087 | 8080 → 8080 |

**e.** **`ClusterIP`** pour les deux. Analytics est appelé seulement par le gateway. Le gateway est le point d'entrée de l'application, mais le trafic extérieur passe d'abord par NGINX (Q6c) : c'est donc le Service de NGINX qui est exposé, pas celui du gateway.

**f.** Fichiers assemblés : [`analytics/k8s/service.yaml`](../services/analytics/k8s/service.yaml) et [`api-gateway/k8s/service.yaml`](../services/api-gateway/k8s/service.yaml).

### Q4 — Déploiement et validation ([`q4-analytics-gateway.txt`](lab7-evidence/douae/q4-analytics-gateway.txt))

**a.**
```bash
kubectl apply -f k8s/infra/
kubectl apply -f services/analytics/k8s/pvc.yaml -f services/analytics/k8s/deployment.yaml -f services/analytics/k8s/service.yaml
kubectl apply -f services/api-gateway/k8s/deployment.yaml -f services/api-gateway/k8s/service.yaml
```

**b.** `kubectl get deployments`, `kubectl get pods -o wide`, `kubectl get services`.

**c.** Les deux Deployments affichent `READY 3/3`.

**d.** Depuis la machine hôte :
```bash
kubectl port-forward svc/api-gateway 8080:8080
curl http://127.0.0.1:8080/products
curl http://127.0.0.1:8080/api/analytics/summary
```

Pour faire travailler les 3 Pods, les tests ci-dessous ont été lancés depuis un Pod du cluster (`port-forward` n'utilise qu'un seul Pod) :
- Les 3 Pods du gateway ont chacun les 7 services dans leur registre.
- 12 appels sur 12 réussissent (200) vers Catalog, Inventory et Analytics. Auth répond aussi (405 : `/api/auth/login` n'accepte que POST).
- 6 commandes créées à travers le gateway : 6 réponses 201.
- Analytics a reçu les 6 événements `OrderCreated`, et les 12 lectures du résumé donnent le **même résultat**.
- Payments et Shipping répondent 502 : ils n'étaient pas encore déployés au moment du test.

> **Problème rencontré : Kafka perdait ses données.** Au premier test, Analytics ne recevait rien. Après un redémarrage de Docker Desktop, le topic `ecommerce-events` avait disparu, car Kafka n'avait pas de volume et le job qui crée le topic ne s'exécute qu'une fois. [`k8s/infra/kafka.yaml`](../k8s/infra/kafka.yaml) a maintenant un volume (`kafka-data`). Vérifié : le topic est toujours là après la suppression du Pod Kafka.

## Part III — Tolérance aux pannes et répartition de charge

### Q5 — Stratégie

**a.** **Round robin pondéré** : les serveurs ont de 4 à 24 cœurs, et chaque réplica doit recevoir une part proportionnelle à la capacité de sa machine. `ip_hash` n'apporte rien ici : les 3 Pods d'Analytics partagent leurs données, et les registres du gateway ont le même contenu.

**b.** Poids **6 / 4 / 3**, soit les cœurs des serveurs E (24), D (16) et C (12) divisés par 4. Fichiers : [`analytics/k8s/nginx.conf`](../services/analytics/k8s/nginx.conf) et [`api-gateway/k8s/nginx.conf`](../services/api-gateway/k8s/nginx.conf).

### Q6 — NGINX dans Kubernetes

**a.** `kubectl get pods -l app=analytics -o custom-columns=NAME:.metadata.name,IP:.status.podIP` (et `app=api-gateway`). Les IP sont écrites dans le bloc `upstream`.

**b.** Un ConfigMap contient `nginx.conf` ; un Deployment lance l'image officielle `nginx:1.27-alpine` et monte ce fichier.
```bash
kubectl create configmap analytics-nginx-conf --from-file=services/analytics/k8s/nginx.conf
kubectl apply -f services/analytics/k8s/nginx.yaml
kubectl create configmap api-gateway-nginx-conf --from-file=services/api-gateway/k8s/nginx.conf
kubectl apply -f services/api-gateway/k8s/nginx.yaml
```

**c.** Services `analytics-nginx` (NodePort 30087) et `api-gateway-nginx` (NodePort 30080). Sur Docker Desktop, on y accède avec `kubectl port-forward svc/api-gateway-nginx 8080:80` : le frontend retrouve ainsi le gateway sur son adresse habituelle.

**d.** 130 requêtes à travers chaque NGINX ([`q6d-analytics-gateway.txt`](lab7-evidence/douae/q6d-analytics-gateway.txt)) :

| Poids | Attendu | Analytics | API Gateway |
|---|---|---|---|
| 6 | 60 | **60** | **60** |
| 4 | 40 | **40** | **40** |
| 3 | 30 | **30** | **30** |

### Q7 — Tolérance aux pannes ([`q7-analytics-gateway.txt`](lab7-evidence/douae/q7-analytics-gateway.txt))

**a.** État désiré : 3 réplicas. État réel : 3 Pods prêts (`3/3`).

**b.** `kubectl delete pod <nom>` sur le Pod de poids 6 de chaque Deployment.

**c.** L'état réel (2 Pods) ne correspond plus à l'état désiré (3). Le contrôleur du ReplicaSet détecte l'écart et crée un nouveau Pod (événement `SuccessfulCreate`). Le Deployment revient à 3/3 sans intervention.

**d.**

| | Pod supprimé | Pod de remplacement |
|---|---|---|
| Analytics | `analytics-service-6959b9df7d-wgvdf`, 10.244.0.20 | `analytics-service-6959b9df7d-5xpbt`, 10.244.0.30 |
| API Gateway | `api-gateway-5b8448767b-g9wqh`, 10.244.0.13 | `api-gateway-5b8448767b-cjxrl`, 10.244.0.31 |

Le nom et l'IP changent. Le nouveau Pod du gateway a bien les 7 services dans son registre, grâce au hook `postStart`.

**e.** Non. Sur 39 requêtes, pour chaque NGINX, 21 réussissent sur les deux anciens Pods et **18 expirent** (soit 6/13, la part du Pod supprimé). `nginx.conf` contient des IP fixes : NGINX continue d'appeler l'ancienne IP et ignore la nouvelle. Au même moment, 30 requêtes sur 30 réussissent à travers le **Service** Kubernetes, qui suit les Pods présents.

**Solution proposée** :
- Le plus simple : remplacer les IP par le nom du Service (`server api-gateway:8080;`). On perd alors les poids par Pod.
- Pour un seul point d'entrée en production : un contrôleur Ingress, qui suit les Pods automatiquement.
- En complément, `proxy_next_upstream` avec un `proxy_connect_timeout` court renvoie vers un autre Pod au lieu d'attendre.
