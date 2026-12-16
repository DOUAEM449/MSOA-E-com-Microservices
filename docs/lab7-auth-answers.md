# Lab 7 — Orchestration : service Auth (Youssef)

Manifests : [`services/auth/k8s/`](../services/auth/k8s/) · preuves : [`lab7-evidence/youssef/`](lab7-evidence/youssef/)

**Cluster de test :** Kubernetes local de Docker Desktop (kubeadm, 1 nœud `docker-desktop`, v1.36.1).
**Image :** `youssefelalem/auth-service:1.0`, publiée au Lab 6.
**Date des tests :** 10/12/2026.
**Captures d'écran :** [`lab7-evidence/youssef/screenshots/`](lab7-evidence/youssef/screenshots/). Le scénario Q6–Q7 a été exécuté deux fois avec le même comportement. Le texte ci-dessous suit la **deuxième exécution**, celle des captures. Les sorties de la première sont dans les fichiers `.txt`.

## Part II — Déploiement avec Kubernetes

### Q2 — Deployment ([`deployment.yaml`](../services/auth/k8s/deployment.yaml))

**a.** Une ressource **Deployment** : elle déclare l'état désiré (image, nombre de réplicas) et recrée les Pods manquants via son ReplicaSet. `apiVersion: apps/v1`, `kind: Deployment`.

**b.** `metadata.name: auth-service`.

**c.** `spec.replicas: 3`.

**d.** Les Pods portent le label `app: auth`. Le Deployment les retrouve avec `spec.selector.matchLabels: {app: auth}`. Le label du template doit être identique au sélecteur, sinon Kubernetes refuse le manifest.

**e.** Conteneur `auth`, image `youssefelalem/auth-service:1.0`, `containerPort: 8081`.

**f.** **Aucune variable d'environnement n'est nécessaire.** Le port est fixé dans la commande de l'image, et la base SQLite est créée dans le conteneur au démarrage (correction du Lab 6). Auth n'appelle aucun autre service.

**g.** Valeurs mesurées avec `docker stats` sur le conteneur :
- au repos : 0,2 % CPU et **41 Mio** ;
- sous charge (8 clients en parallèle sur `login`) : environ 770 % CPU, c'est-à-dire 7,7 cœurs, à cause du hachage bcrypt (coût 12), et **45 Mio**.

| | requests | limits | Justification |
|---|---|---|---|
| CPU | `100m` | `500m` | Au repos, Auth ne consomme presque rien : 0,1 cœur réservé suffit pour placer le Pod. bcrypt peut saturer un nœud entier ; la limite à 0,5 cœur l'empêche de priver les autres services de CPU. Pour absorber plus de logins, on ajoute des réplicas. |
| Mémoire | `64Mi` | `128Mi` | La mémoire mesurée est stable autour de 45 Mio. 64 Mio couvrent l'usage normal ; 128 Mio (environ 3 fois le pic) laissent de la marge, et une fuite mémoire n'atteindra pas le nœud (le Pod est tué puis recréé). |

J'ai aussi ajouté un **readinessProbe** et un **livenessProbe** sur `GET /`. Un Pod ne reçoit du trafic qu'une fois prêt, et il est redémarré s'il ne répond plus.

**h.** Voir [`deployment.yaml`](../services/auth/k8s/deployment.yaml).

![deployment.yaml](lab7-evidence/youssef/screenshots/01-deployment-yaml.jpg)

### Q3 — Service ([`service.yaml`](../services/auth/k8s/service.yaml))

**a.** Une ressource **Service** : un nom et une IP stables devant un groupe de Pods dont les IP changent. `apiVersion: v1`, `kind: Service`.

**b.** `metadata.name: auth`. Dans le cluster, les autres Pods (la gateway par exemple) l'appellent `http://auth:8081`, comme dans Compose au Lab 6.

**c.** `spec.selector: {app: auth}` : les mêmes Pods que le Deployment.

**d.** `port: 8081` (port du Service) et `targetPort: 8081` (port du conteneur).

**e.** **`ClusterIP`**. Le client ne doit pas appeler Auth directement : il passe par l'API Gateway (Lab 5), qui est dans le cluster. `ClusterIP` donne une adresse joignable seulement de l'intérieur, ce qui limite l'exposition. `NodePort` ou `LoadBalancer` exposeraient Auth à l'extérieur sans raison.

**f.** Voir [`service.yaml`](../services/auth/k8s/service.yaml).

![service.yaml](lab7-evidence/youssef/screenshots/02-service-yaml.jpg)

### Q4 — Déploiement et validation

**a.**
```bash
kubectl apply -f services/auth/k8s/deployment.yaml
kubectl apply -f services/auth/k8s/service.yaml
```

**b.**
```bash
kubectl get deployments
kubectl get pods -l app=auth -o wide
kubectl get services
```

**c.** `kubectl get deployment auth-service` affiche **`READY 3/3`**. Les 3 Pods sont `Running` (au moment de la capture : IP `10.1.0.10`, `.12` et `.14`). L'état réel est donc égal à l'état désiré. Sortie complète : [`q4-q6-etat-cluster.txt`](lab7-evidence/youssef/q4-q6-etat-cluster.txt).

![kubectl get](lab7-evidence/youssef/screenshots/05-q4-kubectl-get.jpg)

**d.**
```bash
kubectl port-forward service/auth 18081:8081
```

| Requête (via `localhost:18081`) | Résultat |
|---|---|
| `GET /` | 200 |
| `POST /api/auth/register` | 201, puis 409 pour le même e-mail |
| `POST /api/auth/login` (compte démo) / mauvais mot de passe | 200 / 401 |
| `GET /api/auth/me` (Bearer) | 200 |
| `POST /api/auth/logout`, puis `GET /api/auth/me` | 200, puis 401 |

Le service reste fonctionnel dans Kubernetes. Détails : [`q4-tests-port-forward.txt`](lab7-evidence/youssef/q4-tests-port-forward.txt).

![port-forward](lab7-evidence/youssef/screenshots/06-q4d-port-forward-tests.jpg)

## Part III — Tolérance aux pannes et répartition de charge

### Q5 — Stratégie ([`nginx.conf`](../services/auth/k8s/nginx.conf))

**a.** **Round robin pondéré (weighted round robin).** Les cinq serveurs vont de 4 à 24 cœurs. Un round robin simple enverrait autant de requêtes au plus faible qu'au plus puissant, et le serveur A retomberait en panne, comme dans la Part I. Avec des **poids proportionnels à la capacité**, chaque instance reçoit une part du trafic adaptée à ce qu'elle peut traiter.

Alternatives écartées :
- `least_conn` : adaptatif, mais ignore la capacité des machines ;
- `ip_hash` : affinité de session, mais pas de pondération par capacité.

**b.** Poids **6 / 4 / 3** pour les trois réplicas. Ce sont les cœurs des trois serveurs les plus puissants, E (24), D (16) et C (12), divisés par 4. Sur 13 requêtes, la première réplique en reçoit 6, la deuxième 4 et la troisième 3. Le serveur A (4 cœurs, celui qui tombait) ne reçoit pas de réplique Auth.

### Q6 — NGINX dans Kubernetes ([`nginx.yaml`](../services/auth/k8s/nginx.yaml))

**a.**
```bash
kubectl get pods -l app=auth -o custom-columns=NAME:.metadata.name,IP:.status.podIP
```
→ `10.1.0.10`, `10.1.0.14`, `10.1.0.12`, recopiées dans le bloc `upstream auth_backend` de `nginx.conf`.

![nginx.conf](lab7-evidence/youssef/screenshots/03-nginx-conf.jpg)

**b.**
- `nginx.conf` est stocké dans un **ConfigMap** : `kubectl create configmap auth-nginx-conf --from-file=nginx.conf`.
- Il est monté à la place de `/etc/nginx/nginx.conf` dans un **Deployment** utilisant l'image officielle `nginx:1.27-alpine`.

![nginx.yaml](lab7-evidence/youssef/screenshots/04-nginx-yaml.jpg)

**c.** Un Service **`NodePort`** `auth-nginx` (port 80, nodePort **30081**). Il permet de tester l'équilibreur depuis la machine hôte (`http://localhost:30081`). Dans le cluster, il reste joignable comme `auth-nginx:80`.

**d.** NGINX ajoute l'en-tête `X-Upstream` (l'IP du Pod qui a répondu). Résultat sur 130 requêtes :

| Pod | Poids | Attendu | Obtenu |
|---|---|---|---|
| 10.1.0.10 | 6 | 60 | **60** (46 %) |
| 10.1.0.14 | 4 | 40 | **40** (31 %) |
| 10.1.0.12 | 3 | 30 | **30** (23 %) |

La répartition suit exactement les poids (130 requêtes en 2,7 s). Détails : [`q6d-repartition-nginx.txt`](lab7-evidence/youssef/q6d-repartition-nginx.txt).

![répartition 60/40/30](lab7-evidence/youssef/screenshots/07-q6-nginx-repartition-60-40-30.jpg)

> **Limite observée : sessions en mémoire.** Auth garde les jetons de session dans la mémoire de chaque Pod, et sa base SQLite est propre à chaque Pod. Derrière NGINX, un jeton obtenu sur `10.1.0.10` est **refusé (401)** par les deux autres Pods : 7 appels `/me` sur 13 ont échoué. Ce n'était pas visible avec un seul conteneur (Lab 6).
>
> Pour qu'Auth soit réellement réplicable, il faut le rendre **sans état** :
> - jetons **JWT** signés, vérifiables par n'importe quelle réplique ;
> - ou sessions dans un stockage partagé (Redis) ;
> - et une base d'utilisateurs commune (PostgreSQL) au lieu d'un SQLite par Pod.
>
> L'affinité de session (`ip_hash`) masquerait le problème, mais elle casse la pondération et perd la session quand le Pod tombe.

### Q7 — Tolérance aux pannes et réconciliation ([`q7-reconciliation.txt`](lab7-evidence/youssef/q7-reconciliation.txt))

**a.** (capture 09, en haut)
- **État désiré** : `spec.replicas = 3`.
- **État réel** : `readyReplicas = 3`, `availableReplicas = 3` (`READY 3/3`).

**b.**
```bash
kubectl delete pod auth-service-84bcdd968c-hb8xm
```
C'est le Pod `10.1.0.14`, de poids 4 dans NGINX.

**c.** Juste après la suppression, l'état réel n'a plus que 2 Pods prêts pour 3 désirés. Le **contrôleur du ReplicaSet** détecte l'écart et crée immédiatement un nouveau Pod (événement `SuccessfulCreate … auth-service-84bcdd968c-xbj9q`). Le scheduler le place sur le nœud ; il démarre, passe le readinessProbe et devient prêt **en 7 secondes environ** : `READY 3/3` de nouveau. C'est la boucle de **réconciliation** : Kubernetes compare en continu l'état réel à l'état désiré et corrige l'écart, sans intervention humaine.

![suppression et réconciliation](lab7-evidence/youssef/screenshots/08-q7bc-suppression-et-reconciliation.jpg)

**d.**

| | Pod supprimé | Pod de remplacement |
|---|---|---|
| Nom | `auth-service-84bcdd968c-hb8xm` | `auth-service-84bcdd968c-xbj9q` |
| IP | `10.1.0.14` | `10.1.0.16` |

Le **nom** et l'**IP** changent. Seul le préfixe (Deployment et ReplicaSet `84bcdd968c`) et les labels (`app=auth`) restent. Un Pod est jetable : on ne doit jamais dépendre de son identité.

**e.** **Non.** Après le remplacement, NGINX ne répartit plus que sur **deux** réplicas ([`q7e-nginx-apres-remplacement.txt`](lab7-evidence/youssef/q7e-nginx-apres-remplacement.txt)) :

| Upstream | Requêtes (sur 130) |
|---|---|
| 10.1.0.10 | 87 |
| 10.1.0.12 | 42 |
| 10.1.0.14 (IP morte) → retry sur 10.1.0.12 | 1 |
| **10.1.0.16 (nouveau Pod)** | **0** |

**Explication :**
- `nginx.conf` contient des **IP de Pods écrites en dur**, lues une seule fois au démarrage.
- L'IP `10.1.0.14` n'existe plus. NGINX tente une connexion, attend le timeout, réessaie sur une autre IP (`proxy_next_upstream`), puis marque ce serveur indisponible. Le client ne voit pas d'erreur, mais les 130 requêtes ont pris **17,3 s**, contre 2,7 s avant la panne.
- Le nouveau Pod `10.1.0.16` n'est **pas connu** de NGINX : il ne reçoit rien. La capacité réelle passe de 3 à 2 répliques, et les poids ne correspondent plus.

![état et NGINX après la panne](lab7-evidence/youssef/screenshots/09-q7a-q7e-etat-et-nginx-apres-panne.jpg)

**Solutions proposées :**
1. **Ne plus viser les IP des Pods, mais des noms stables gérés par Kubernetes.**
   - Pointer NGINX vers le **Service** `auth` (`proxy_pass http://auth:8081`), dont l'IP ne change pas. On perd alors la pondération fine, car le Service répartit de façon égale.
   - Ou utiliser un **Service headless** (`clusterIP: None`) avec un `resolver` DNS et la résolution dynamique (`server … resolve`, disponible dans NGINX open source depuis la 1.27.3). NGINX suit alors les IP courantes.
2. **Garder la pondération sans IP** : un Deployment par « classe » de serveur (C, D, E), fixé par `nodeSelector`, chacun avec son propre Service. NGINX pondère ensuite les **trois noms de Service** (`weight=6/4/3`), qui restent stables quand Kubernetes remplace un Pod.
3. **En production** : un **Ingress Controller** (par exemple ingress-nginx). Il surveille les Endpoints via l'API Kubernetes et met à jour l'équilibreur automatiquement.
