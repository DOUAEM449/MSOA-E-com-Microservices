# Lab 7 — Orchestration : service Payments (Taha)

Fichiers : [`services/payments/k8s/`](../k8s/) · preuves : [`evidence/lab7/`](evidence/lab7/)
Image : `tahakachmar/payments-service:1.0` (publiée au Lab 6) · cluster : **k3s v1.34.1** dans un conteneur Docker (1 nœud), tests du 16/12/2026.

> Ces réponses décrivent les fichiers **du Lab 7** ([version de l'époque](https://github.com/DOUAEM449/MSOA-E-com-Microservices/tree/30453a9/services/payments/k8s)). Depuis, `deployment.yaml` a changé et `pvc.yaml` est remplacé par `postgres.yaml` : voir le [Lab 9](lab9-payments-answers.md).

Payments a besoin d'Orders, de RabbitMQ et de Kafka. On utilise les fichiers de Douae : [`services/orders/k8s/`](../../orders/k8s/) et [`k8s/infra/`](../../../k8s/infra/).

## Part II — Déploiement avec Kubernetes

### Q2 — Deployment ([`deployment.yaml`](../k8s/deployment.yaml))

**a.** Un **Deployment** : on y déclare l'état désiré, et son ReplicaSet recrée les Pods manquants. `apiVersion: apps/v1`, `kind: Deployment`.

**b.** `metadata.name: payments-service`.

**c.** `spec.replicas: 3`.

**d.** Label `app: payments` sur les Pods (`spec.template.metadata.labels`) et le même dans `spec.selector.matchLabels`.

**e.** Conteneur `payments`, image `tahakachmar/payments-service:1.0`, `containerPort: 8085` (port de la commande `uvicorn` du Dockerfile).

**f.** Les adresses utilisent les **noms des Services** Kubernetes, pas `localhost` :

| Variable | Valeur | Rôle |
|---|---|---|
| `ORDERS_URL` | `http://orders:8084` | lire la commande, puis la passer à `PAID` (REST) |
| `RABBITMQ_URL` | `amqp://guest:guest@rabbitmq:5672/%2F` | message `ShipmentRequested` (Lab 4) |
| `KAFKA_BOOTSTRAP_SERVERS` | `kafka:9092` | événement `PaymentCompleted` (Lab 4) |
| `KAFKA_TOPIC` | `ecommerce-events` | topic commun |

**g.** Mesures avec `docker stats` sur l'image du Lab 6 : **42 MiB** de mémoire, au repos comme sous charge ; CPU 0,3 % au repos, et **un cœur entier à 113 requêtes/s** (4000 `GET /api/payments`, 10 clients en parallèle).

| | requests | limits | Justification |
|---|---|---|---|
| CPU | `100m` | `500m` | 0,1 cœur couvre le repos et environ 11 requêtes/s par Pod. Sans limite, un seul Pod peut occuper un cœur complet ; à 0,5 cœur, il ne prive pas ses voisins. Pour plus de débit, on ajoute des réplicas. |
| Mémoire | `96Mi` | `256Mi` | La requête vaut environ 2 fois la mesure. La limite (environ 6 fois) laisse de la place aux tampons Kafka et RabbitMQ ; au-delà, une fuite mémoire fait redémarrer ce Pod au lieu de saturer le nœud. |

**h.** Fichier assemblé : [`deployment.yaml`](../k8s/deployment.yaml), avec en plus `readinessProbe` et `livenessProbe` sur `/health`.

> **Trois réplicas, une seule base.** C'est la contrainte `UNIQUE(order_id)` qui interdit deux paiements pour la même commande. Elle ne protège que les écritures faites dans **la même base**. Avec une base par Pod, un paiement serait aussi introuvable (404) sur les deux autres Pods. Les 3 Pods montent donc le même volume sur `/app/db` ([`pvc.yaml`](https://github.com/DOUAEM449/MSOA-E-com-Microservices/blob/30453a9/services/payments/k8s/pvc.yaml)).
>
> Vérifié : 6 paiements de la même commande envoyés en parallèle aux 3 Pods donnent toujours **un seul 201 et cinq 409** (5 essais sur 5).
>
> Limite : cela fonctionne parce que le cluster n'a qu'un nœud. Sur cinq serveurs réels, il faudrait un serveur de base de données (PostgreSQL).

### Q3 — Service ([`service.yaml`](../k8s/service.yaml))

**a.** Un **Service** : un nom DNS et une IP stables devant des Pods dont les IP changent. `apiVersion: v1`, `kind: Service`.

**b.** `metadata.name: payments`, le même nom que dans Docker Compose (`http://payments:8085`).

**c.** `selector: app: payments`, le label des Pods de la Q2.

**d.** `port: 8085` (Service) et `targetPort: 8085` (conteneur).

**e.** **`ClusterIP`**. Le frontend passe par l'API Gateway, qui est dans le cluster. Payments traite des paiements : il ne doit pas être joignable directement de l'extérieur.

**f.** Fichier assemblé : [`service.yaml`](../k8s/service.yaml).

### Q4 — Déploiement et validation ([`q4-payments.txt`](evidence/lab7/q4-payments.txt))

**a.**
```bash
kubectl apply -f k8s/infra/                      # Kafka et RabbitMQ (une fois pour l'équipe)
kubectl apply -f services/payments/k8s/pvc.yaml
kubectl apply -f services/payments/k8s/deployment.yaml
kubectl apply -f services/payments/k8s/service.yaml
```

**b.**
```bash
kubectl get deployments
kubectl get pods -o wide
kubectl get services
```

**c.** `kubectl get deploy payments-service` affiche `READY 3/3` : `spec.replicas = 3` et `status.readyReplicas = 3`.

**d.**
```bash
kubectl port-forward svc/payments 18085:8085
curl http://127.0.0.1:18085/health
```

| Test | Résultat |
|---|---|
| `GET /`, `GET /health`, `GET /api/payments` | **200** |
| `GET /api/payments/order/none` | **404** |
| `POST /api/payments` avec un corps vide | **400** |
| `POST /api/payments`, commande inexistante | **404** |
| `POST /api/payments`, vraie commande créée par Orders | **201**, 199 MAD |
| Même paiement une deuxième fois | **409** |
| `GET /api/payments/order/{id}` | **200** |
| La commande vue par Orders | `PAID` |
| Kafka | `PaymentCompleted` reçu |
| RabbitMQ | `ShipmentRequested` en attente dans `shipping_requests` |
| 30 lectures du même paiement à travers le Service | **30 × 200**, réparties 6 / 10 / 14 entre les 3 Pods |

Catalog et Inventory tournaient avec 1 réplica chacun, à partir de leurs images Docker Hub. Shipping et l'API Gateway n'étaient pas déployés : le parcours complet reste à vérifier lors du test final de l'équipe.

> **Observation : RabbitMQ lent à démarrer.** Au premier paiement, RabbitMQ démarrait encore (150 s sur cette machine, avec sa limite de 500m entièrement utilisée). Le paiement a quand même réussi (201), comme prévu au Lab 4, mais le message d'expédition a été perdu et seulement écrit dans les logs. Il faut donc attendre que `rabbitmq` soit `1/1` avant de tester. Pour ne perdre aucun message, Payments devrait l'enregistrer dans sa base et le renvoyer plus tard (*transactional outbox*).

## Part III — Tolérance aux pannes et répartition de charge

### Q5 — Stratégie ([`nginx.conf`](../k8s/nginx.conf))

**a.** **Round robin pondéré**. Les serveurs ont de 4 à 24 cœurs : un round robin simple enverrait autant de requêtes au plus faible qu'au plus puissant. Avec des poids, chaque réplica reçoit une part proportionnelle à la capacité de sa machine. `least_conn` seul ignore la capacité. `ip_hash` garde un client sur le même Pod, ce qui est inutile ici puisque la base est partagée.

**b.** Poids **6 / 4 / 3** : les cœurs des serveurs E (24), D (16) et C (12), divisés par 4. Le serveur A (4 cœurs), celui qui tombait sous la charge, ne reçoit pas de réplica. Ce sont les poids d'Auth et d'Orders. Notre cluster n'a qu'un nœud : l'association Pod / serveur est simulée.

### Q6 — NGINX dans Kubernetes ([`nginx.yaml`](../k8s/nginx.yaml))

**a.** `kubectl get pods -l app=payments -o custom-columns=NAME:.metadata.name,IP:.status.podIP` ; les trois IP vont dans le bloc `upstream` de `nginx.conf`. Elles changent à chaque déploiement : il faut les remplacer avant de refaire le test.

**b.** Un **ConfigMap** contient `nginx.conf`, et un **Deployment** lance l'image officielle `nginx:1.27-alpine` avec ce fichier.
```bash
kubectl create configmap payments-nginx-conf --from-file=services/payments/k8s/nginx.conf
kubectl apply -f services/payments/k8s/nginx.yaml
```

**c.** Service `payments-nginx`, type `NodePort`, port **30085**. Si le cluster ne publie pas ce port sur Windows : `kubectl port-forward svc/payments-nginx 18080:80`.

**d.** 130 requêtes, comptées avec l'en-tête `X-Upstream` ([`q6d-nginx-weights.txt`](evidence/lab7/q6d-nginx-weights.txt)) :

| Pod | Poids | Attendu | Obtenu |
|---|---|---|---|
| 10.42.0.16 | 6 | 60 | **60** |
| 10.42.0.12 | 4 | 40 | **40** |
| 10.42.0.14 | 3 | 30 | **30** |

Un paiement à travers NGINX répond aussi 201, puis 409 la deuxième fois, depuis un **autre** Pod.

### Q7 — Tolérance aux pannes ([`q7-reconciliation.txt`](evidence/lab7/q7-reconciliation.txt))

**a.** État désiré : `spec.replicas = 3`. État réel : `status.readyReplicas = 3`.

**b.** `kubectl delete pod payments-service-5688b47c4b-8bmwv` (le Pod de poids 6).

**c.** L'état réel passe à 2 Pods prêts. Le contrôleur du ReplicaSet compare en continu l'état réel à l'état désiré ; il voit l'écart et crée aussitôt un Pod à partir du modèle (événement `SuccessfulCreate`). Ce Pod ne reçoit du trafic qu'après sa `readinessProbe`. Retour à **3/3 en 10 s environ**, sans intervention.

**d.**

| | Nom | IP |
|---|---|---|
| Pod supprimé | `payments-service-5688b47c4b-8bmwv` | 10.42.0.16 |
| Pod de remplacement | `payments-service-5688b47c4b-dvqq9` | 10.42.0.21 |

Le préfixe (Deployment + ReplicaSet) est le même, le suffixe et l'IP sont nouveaux. Le nouveau Pod lit bien un paiement fait avant sa création, grâce au volume partagé.

**e.** **Non** ([`q7e-nginx-after-failure.txt`](evidence/lab7/q7e-nginx-after-failure.txt)). Sur 40 requêtes : 34 réussissent sur les deux anciens Pods, **6 échouent** (délai de 4 s dépassé) et le nouveau Pod n'en reçoit **aucune**.

`nginx.conf` contient des IP fixes, lues au démarrage : NGINX essaie encore 10.42.0.16, qui n'existe plus, et ne connaît pas 10.42.0.21. Les échecs ne durent pas, car après une erreur de connexion NGINX écarte cette adresse pendant 10 s (`max_fails=1`, `fail_timeout=10s` par défaut), puis la réessaie. On tourne donc avec 2 réplicas sur 3, alors que Kubernetes en a rétabli 3.

**Solution, testée** : mettre le nom du Service à la place des IP.

```nginx
upstream payments_backend {
    server payments:8085;
}
```

| Avec le nom du Service | Réponses 200 | Répartition entre les 3 Pods |
|---|---|---|
| Avant la suppression d'un Pod | 60 / 60 | 20 / 17 / 23 |
| Après, sans toucher à NGINX | 60 / 60 | 24 / 17 / 19 (le nouveau Pod en reçoit 19) |

L'inconvénient : NGINX ne voit plus qu'une adresse, donc les **poids par Pod disparaissent**. Pour les garder (non testé), il faut un nom stable par réplica : un StatefulSet avec un Service *headless*, et une ligne `server payments-0.payments-headless…:8085 weight=6 resolve;` par Pod (`resolve` existe dans NGINX open source depuis la version 1.27.3, avec les directives `resolver` et `zone`).

## Q1 et Q8–Q11

Réponses communes de l'équipe : voir celles d'Amal dans la [PR #39](https://github.com/DOUAEM449/MSOA-E-com-Microservices/pull/39).
