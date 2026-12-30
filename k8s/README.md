# Lab 7 — Kubernetes : conventions de l'équipe

Chaque membre met ses fichiers dans **`services/<son-service>/k8s/`** : `deployment.yaml`, `service.yaml`, `nginx.conf`, `nginx.yaml`. Les réponses vont dans `docs/lab7-<service>-answers.md`, les preuves dans `docs/lab7-evidence/<prénom>/`. Exemples complets : `services/auth/k8s/` (Youssef) et `services/orders/k8s/` (Douae).

Ce dossier `k8s/` contient seulement l'**infrastructure commune** : Kafka et RabbitMQ.

## Noms à respecter

Les services s'appellent entre eux par le **nom de leur Service Kubernetes**. Ces noms sont les mêmes que dans `compose.yaml` : il ne faut pas les changer.

| Service | `metadata.name` du Service | Port(s) | Image (Lab 6) |
|---|---|---|---|
| auth | `auth` | 8081 | `youssefelalem/auth-service:1.0` |
| catalog | `catalog` | 8082 | `salmaelouarrate/catalog-service:...` |
| inventory | `inventory` | 8083 + 50051 (gRPC) | `amalguerdani/inventory-service:...` |
| orders | `orders` | 8084 | `douaemoussaoui1/orders-service:3.0` |
| payments | `payments` | 8085 | `tahakachmar/payments-service:3.0` |
| payments, remboursements (mTLS) | `payments-mtls` | 8445 | même image |
| shipping | `shipping` | 8086 | `imaneibnchakroune9/shipping-service:1.0` |
| analytics | `analytics` | 8087 | `douaemoussaoui1/analytics-service:3.0` |
| gateway | `api-gateway` | 8080 | `douaemoussaoui1/api-gateway:3.0` |
| Kafka | `kafka` | 9092 | `k8s/infra/kafka.yaml` |
| RabbitMQ | `rabbitmq` | 5672 (UI 15672) | `k8s/infra/rabbitmq.yaml` |

Variables d'environnement utiles :
- `KAFKA_BOOTSTRAP_SERVERS=kafka:9092` (orders, payments, shipping, analytics). Attention, ce n'est **pas** `kafka:19092` comme dans Compose.
- `RABBITMQ_URL=amqp://guest:guest@rabbitmq:5672/%2F` (payments, shipping).
- `ORDERS_URL=https://orders:8444` (payments, avec son certificat) ; shipping passe par son sidecar (voir Lab 9).
- Pour un client gRPC (orders → inventory) : `GRPC_DNS_RESOLVER=native`. Sans lui, la résolution DNS prend 3 s dans le cluster et les appels expirent.

Ports NodePort des NGINX, pour ne pas se marcher dessus : gateway `30080`, auth `30081`, orders `30084`, analytics `30087`. Prenez `300` + les deux derniers chiffres de votre port (catalog `30082`, payments `30085`…).

## Lab 9 : secrets et autoscaling

```bash
bash services/auth/make_secrets.sh && bash scripts/make_service_certs.sh   # une seule fois
bash scripts/k8s_secrets.sh                                                # clés, certificats, mots de passe
kubectl apply -f services/orders/k8s/postgres.yaml -f services/orders/k8s/hpa.yaml   # idem analytics, payments ; gateway : hpa.yaml
kubectl apply -f services/payments/k8s/mtls.yaml                                     # remboursements demandés par Orders
kubectl patch deployment shipping-service --patch-file k8s/mtls/shipping-patch.yaml  # sidecar mTLS
```

Le HPA a besoin de **metrics-server** (`kubectl top nodes` doit répondre) : `kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml`, puis, sur Docker Desktop, ajouter l'argument `--kubelet-insecure-tls` à son Deployment.

## Lancer

```bash
kubectl apply -f k8s/infra/                 # Kafka (+ création du topic) et RabbitMQ
kubectl apply -f services/<service>/k8s/deployment.yaml -f services/<service>/k8s/service.yaml
kubectl get deployments,pods,services
```

## Pièges rencontrés

- **`kubectl port-forward svc/...` envoie tout à un seul Pod.** Pour voir la répartition du Service, appelez-le depuis un Pod du cluster :
  `kubectl run curl-test --image=curlimages/curl --restart=Never --command -- sleep 600`, puis `kubectl exec curl-test -- curl -s http://<service>:<port>/...`.
- **NodePort sur Docker Desktop.** En mode *kind*, le port 300xx n'est pas ouvert sur Windows. Testez NGINX avec `kubectl port-forward svc/<service>-nginx 18080:80`.
- **SQLite et 3 réplicas.** Chaque Pod a sa propre base. Si votre service écrit des données, une écriture faite sur un Pod est invisible sur les autres. Depuis le Lab 8, Orders et Analytics utilisent PostgreSQL (`k8s/postgres.yaml`). Sinon, expliquez la limite dans vos réponses, comme Youssef pour Auth.
- **Git Bash** transforme `/opt/...` en chemin Windows dans `kubectl exec`. Lancez d'abord `export MSYS_NO_PATHCONV=1`.
- **Registre du gateway.** Il est en mémoire dans chaque Pod. Chaque Pod le remplit au démarrage avec la variable `SERVICES` de `services/api-gateway/k8s/deployment.yaml` : rien à enregistrer à la main si votre Service porte le nom du tableau.
- **Kafka déjà lancé sans volume ?** La première version de `kafka.yaml` perdait le topic après un redémarrage. Faites `git pull`, puis `kubectl delete job kafka-init` et `kubectl apply -f k8s/infra/kafka.yaml`.
