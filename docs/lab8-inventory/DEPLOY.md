# Inventory - déploiement PostgreSQL (PowerShell, depuis la racine du dépôt)

## Docker Compose
Mot de passe local par défaut : `inventory`. Pour en choisir un autre, ajouter
`INVENTORY_DB_PASSWORD=<mot de passe>` dans `.env` (lettres et chiffres).

```powershell
docker compose -f compose.yaml -f compose.build.yaml up -d --build inventory
```

Au premier démarrage, une base vide reçoit le stock initial (`db/seed.postgres.sql`). La migration
le remplace par les données SQLite, sauf si ce stock a déjà été modifié : dans ce cas elle s'arrête.

Migration (une seule fois, depuis la machine hôte) :

```powershell
pip install "psycopg[binary]"
$env:DATABASE_URL = "postgresql://inventory_user:<mot de passe>@127.0.0.1:5433/inventory_db"
python services/inventory/migrate_sqlite_to_postgres.py
```

Preuve de persistance :

```powershell
docker compose rm -sf inventory-postgres
docker compose up -d inventory-postgres
docker compose exec inventory-postgres psql -U inventory_user -d inventory_db -c "SELECT * FROM stock ORDER BY 1"
```

Le script migre `services/inventory/db/inventory.db` du dépôt. Si le stock à jour est dans un
ancien volume Docker, copier d'abord ce fichier depuis l'ancien conteneur.

## Kubernetes
```powershell
docker build -t amalguerdani/inventory-service:lab8 services/inventory
docker push amalguerdani/inventory-service:lab8

$pw = "<mot de passe>"
kubectl create secret generic inventory-db --from-literal=password=$pw --from-literal=url="postgresql://inventory_user:$pw@inventory-postgres:5432/inventory_db"
kubectl apply -f services/inventory/k8s/postgres.yaml
kubectl rollout status deployment/inventory-postgres

# dans un 2e terminal : kubectl port-forward service/inventory-postgres 5434:5432
$env:DATABASE_URL = "postgresql://inventory_user:$pw@127.0.0.1:5434/inventory_db"
python services/inventory/migrate_sqlite_to_postgres.py

kubectl apply -f services/inventory/k8s/deployment.yaml -f services/inventory/k8s/service.yaml
kubectl rollout status deployment/inventory-deployment
```
