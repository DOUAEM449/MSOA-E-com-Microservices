# Changement à faire dans Orders (mTLS)

Sans ce changement, Orders ne peut plus appeler Inventory quand `GRPC_TLS_DIR` est défini.
Dans `services/orders/inventory_client.py`, remplacer la création du canal :

```python
tls_dir = os.getenv("GRPC_TLS_DIR")
if channel is None and tls_dir:
    read = lambda name: (Path(tls_dir) / name).read_bytes()
    channel = grpc.aio.secure_channel(address, grpc.ssl_channel_credentials(
        read("ca.crt"), read("tls.key"), read("tls.crt")))
self._channel = channel or grpc.aio.insecure_channel(address)
```

Ajouter `import os` et `from pathlib import Path`. Le certificat d'Orders doit avoir `CN=orders`
et être signé par la même autorité que celui d'Inventory.
