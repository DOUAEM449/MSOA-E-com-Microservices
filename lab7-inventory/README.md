# LAB 7 â€” ORCHESTRATION OF MICROSERVICES

**Microservice:** Inventory
**Course:** Microservice-Oriented Architectures
**Kubernetes Environment:** Docker Desktop
**Docker Image:** `amalguerdani/inventory-service:lab6`

---

# PART I â€” ANALYSIS

## Question 1. What could explain the recurring failures of the original server? Why does the failure of this single machine affect the availability of the entire application?

**Answer:**

The recurring failures of the original server can be explained by several factors:

- **CPU saturation:** The four CPU cores may become insufficient when the number of incoming requests increases.
- **Memory shortage:** The 8 GB of RAM may not be sufficient to run all microservices and their dependencies simultaneously.
- **Resource overload:** Disk input/output operations and network traffic may cause performance degradation.
- **Lack of redundancy:** All application components depend on a single physical machine.

The failure of this server affects the entire application because it represents a **Single Point of Failure (SPOF)**. If this machine becomes unavailable, the microservices hosted on it can no longer respond to user requests.

Distributing microservices across multiple servers and using Kubernetes can improve availability and reduce the impact of individual server failures.

---

# PART II â€” DEPLOYMENT WITH KUBERNETES

## Question 2. Deployment configuration

### 2.a. Which Kubernetes resource should be used to deploy your microservice and maintain its desired number of replicas? Specify the corresponding apiVersion and kind.

**Answer:**

The appropriate Kubernetes resource is a **Deployment**.

- `apiVersion: apps/v1`
- `kind: Deployment`

A Deployment manages Pods and automatically maintains the desired number of replicas.

### 2.b. Assign a unique name to your Deployment using the metadata field.

**Answer:**

The chosen Deployment name is `inventory-deployment`.

This name makes it easy to identify and manage the Inventory microservice within the Kubernetes cluster.

### 2.c. Specify three replicas using spec.replicas.

**Answer:**

The desired number of replicas is set to **three**.

This means that Kubernetes must maintain three running instances of the Inventory microservice.

### 2.d. Define the labels identifying the Pods of your microservice and configure the corresponding selector.

**Answer:**

The selected label is:

`app: inventory`

This label identifies the Pods belonging to the Inventory microservice. The Deployment selector uses the same label to manage the three replicas correctly.

### 2.e. Define the container configuration by specifying its name, Docker Hub image and listening port.

**Answer:**

The container is named `inventory`.

It uses the Docker image published on Docker Hub during Lab 6:

`amalguerdani/inventory-service:lab6`

The microservice uses two communication ports:

- **8083:** REST communication.
- **50051:** gRPC communication.

Both ports are preserved to maintain the existing microservice functionalities.

### 2.f. If your microservice requires environment variables, include them in the container configuration.

**Answer:**

The Inventory microservice uses the environment variable `INVENTORY_DB_PATH` to define the location of its SQLite database.

This variable specifies the database file path inside the container:

`/data/inventory.db`

### 2.g. Identify the CPU and memory requirements of your containerized microservice and configure the corresponding resource requests and limits using the resources field. Justify the selected values.

**Answer:**

The following initial resource values are configured for the Inventory microservice:

- CPU Request: `100m`
- CPU Limit: `500m`
- Memory Request: `128Mi`
- Memory Limit: `512Mi`

These values represent an initial estimate for a lightweight microservice that handles stock consultation and reservation operations.

Requests define the resources requested by the container for scheduling, while limits specify the maximum resources it can use.

These values can be adjusted after monitoring the actual resource consumption during execution.

### 2.h. Assemble the previous configurations into a file named deployment.yaml.

**Answer:**

The `deployment.yaml` file is located at:

`services/inventory/k8s/deployment.yaml`

It combines all the previous configurations, including the Deployment identity, replica count, labels, Docker image, listening ports, environment variables, and CPU and memory resources.

It describes the desired state of the Inventory microservice within Kubernetes.

---

## Question 3. Service configuration

### 3.a. Which Kubernetes resource should be used to provide a stable network endpoint for your microservice? Specify the corresponding apiVersion and kind.

**Answer:**

The appropriate Kubernetes resource is a **Service**.

- `apiVersion: v1`
- `kind: Service`

A Service provides a stable network endpoint that allows other components to communicate with the microservice Pods.

### 3.b. Assign a unique name to your Service using the metadata field.

**Answer:**

The chosen Service name is `inventory`.

It identifies the Kubernetes Service associated with the Inventory microservice and provides a stable internal endpoint for accessing its Pods.

### 3.c. Define the selector that associates your Service with the Pods created in Question 2.

**Answer:**

The Service uses the following selector:

`app: inventory`

This selector automatically associates the Service with the three Pods created by the Inventory Deployment.

### 3.d. Specify the port through which the Service will be accessible (port) and the port on which your container listens (targetPort).

**Answer:**

The Service exposes the two communication ports used by the microservice:

- REST: `port: 8083`, `targetPort: 8083`.
- gRPC: `port: 50051`, `targetPort: 50051`.

This configuration preserves the existing REST and gRPC communication interfaces.

### 3.e. Which Service type is appropriate if your microservice should only be accessible from within the Kubernetes cluster? Justify your choice and specify the corresponding type.

**Answer:**

The appropriate Service type is **ClusterIP**.

It makes the microservice accessible only from within the Kubernetes cluster. It provides a stable internal network address without directly exposing the microservice outside the cluster.

### 3.f. Assemble the previous configurations into a file named service.yaml.

**Answer:**

The `service.yaml` file is located at:

`services/inventory/k8s/service.yaml`

It contains the Inventory Service configuration, including its name, selector, REST and gRPC ports, and ClusterIP type.

It provides a stable access point for communication with the Inventory microservice.

---

## Question 4. Deployment and validation

### 4.a. Write the commands required to apply the configurations defined in deployment.yaml and service.yaml.

**Answer:**

The following commands apply the Deployment and Service configurations to the Kubernetes cluster:

```powershell
kubectl apply -f .\services\inventory\k8s\deployment.yaml
kubectl apply -f .\services\inventory\k8s\service.yaml
```

The Deployment creates and manages the Inventory Pods, while the Service provides a stable network endpoint.

### 4.b. Write the commands required to list the Deployments, Pods and Services running within your Kubernetes cluster.

**Answer:**

The following commands display the Kubernetes resources:

```powershell
kubectl get deployments
kubectl get pods -o wide
kubectl get services
```

These commands make it possible to inspect the created resources and their current status.

### 4.c. Verify that the actual number of running Pods matches the desired number of replicas specified in your Deployment.

**Answer:**

The Inventory Deployment was configured with three replicas.

The verification confirmed that all three Pods were running and ready. The Deployment therefore reached its desired state:

- Desired replicas: 3
- Available replicas: 3
- Running Pods: 3

### 4.d. Test your existing REST endpoints and verify that your microservice remains functional. Use port forwarding to temporarily access your Service from the host machine.

**Answer:**

Port forwarding was used to access the Inventory Service temporarily from the local machine:

```powershell
kubectl port-forward service/inventory 8083:8083
```

The REST endpoint was tested using:

```powershell
Invoke-RestMethod http://localhost:8083/api/inventory/1
```

The test returned the following result:

- Product ID: `1`
- Stock: `12`

This confirms that the Inventory REST endpoint remained functional after deployment in Kubernetes.

---

# PART III â€” FAULT TOLERANCE AND LOAD BALANCING

## Question 5. Load balancing configuration

### 5.a. Considering that the company's five servers have different processing capacities, which load balancing strategy would be most appropriate? Justify your choice.

**Answer:**

The most appropriate strategy is **Weighted Round Robin**.

This strategy distributes incoming requests according to the processing capacity of each server.

According to the assignment, the five servers have different capacities:

- Server A: 4 CPUs and 8 GB RAM.
- Server B: 8 CPUs and 16 GB RAM.
- Server C: 12 CPUs and 24 GB RAM.
- Server D: 16 CPUs and 32 GB RAM.
- Server E: 24 CPUs and 48 GB RAM.

More powerful servers can receive a greater number of requests than servers with lower processing capacities.

Weighted Round Robin therefore helps use available resources more efficiently and prevents lower-capacity servers from becoming overloaded.

**Implementation note:** This is the proposed strategy for the five-server infrastructure described in the assignment. The practical Kubernetes environment used for this lab runs three Inventory replicas on the local Docker Desktop cluster.

### 5.b. Create a NGINX configuration file (nginx.conf) that distributes incoming requests among the three replicas of your microservice using the chosen balancing strategy. Assign different weights to the replicas and justify your choices.

**Answer:**

The Weighted Round Robin strategy can assign different weights to the three Inventory replicas.

For example, the following illustrative weights can be used:

- Replica 1: weight 1.
- Replica 2: weight 2.
- Replica 3: weight 3.

A replica with a higher weight is expected to receive a proportionally larger share of requests.

These weights are illustrative values for demonstrating weighted load balancing. In a real deployment, they should reflect the actual processing capacities of the servers hosting the replicas.

The initial configuration used individual Pod IP addresses and weights. However, this approach has a limitation: Pod IP addresses can change when Kubernetes replaces Pods.

For the final practical configuration, the upstream was changed to use the stable Kubernetes Service name `inventory`. Therefore, the final NGINX configuration does not apply individual weights to the three Pods.

---

## Question 6. Integration of NGINX into Kubernetes

### 6.a. Retrieve the IP addresses of the three running Pods and use them to configure the NGINX upstream servers.

**Answer:**

Each Kubernetes Pod has its own internal IP address.

The three Inventory Pod IP addresses can be retrieved using:

```powershell
kubectl get pods -l app=inventory -o wide
```

An initial NGINX upstream configuration used individual Pod IP addresses and illustrative weights.

However, this configuration is sensitive to Pod replacement because Kubernetes can assign a different IP address to a replacement Pod.

To avoid this problem, the final NGINX configuration uses the stable Kubernetes Service name `inventory`:

```nginx
upstream inventory_backend {
    server inventory:8083;
}
```

The Kubernetes Service provides access to the available Inventory Pods without requiring NGINX to store their individual IP addresses.

### 6.b. Create the Kubernetes resources required to deploy NGINX using its official Docker image and the nginx.conf file prepared in Question 5.

**Answer:**

The following Kubernetes resources were created to deploy NGINX:

- **ConfigMap:** Named `inventory-nginx-conf`. It stores the `nginx.conf` configuration file and makes it available to the NGINX container.
- **Deployment:** Named `nginx-lb`. It creates and manages the NGINX Pod using the official NGINX Docker image.
- **Service:** Named `nginx-lb-service`. It provides external access to NGINX through a NodePort.

The Kubernetes files are located in:

`services/inventory/k8s/nginx/`

The NGINX Deployment mounts the ConfigMap at:

`/etc/nginx/nginx.conf`

The resources can be applied using:

```powershell
kubectl apply -f .\services\inventory\k8s\nginx\nginx-configmap.yaml
kubectl apply -f .\services\inventory\k8s\nginx\nginx-deployment.yaml
kubectl apply -f .\services\inventory\k8s\nginx\nginx-service.yaml
```

This approach separates the NGINX configuration from the container execution environment.

### 6.c. Configure a Kubernetes Service providing access to NGINX.

**Answer:**

A Kubernetes Service named `nginx-lb-service` was created to provide a stable access point to NGINX.

The Service uses the **NodePort** type and exposes port `30083` on the Kubernetes node.

The NGINX Service configuration is located at:

`services/inventory/k8s/nginx/nginx-service.yaml`

For local testing, port forwarding can also be used:

```powershell
kubectl port-forward service/nginx-lb-service 8091:80
```

NGINX can then be accessed through:

`http://localhost:8091`

### 6.d. Deploy NGINX and verify that incoming requests are distributed according to the assigned weights.

**Answer:**

NGINX was deployed successfully in the Kubernetes cluster.

Its configuration was checked using:

```powershell
kubectl exec deployment/nginx-lb -- nginx -T
```

The configuration syntax was validated successfully.

The NGINX Service was accessed through port forwarding, and the Inventory REST endpoint returned the expected result:

- Product ID: `1`
- Stock: `12`

The HTTP requests were successful. However, the actual weighted distribution between individual Pods was not measured.

After the Pod recovery test, the NGINX configuration was changed to use the stable Kubernetes Service `inventory` as its backend.

Therefore, Kubernetes handles backend selection through the Service instead of NGINX applying individual Pod weights.

---

## Question 7. Fault tolerance and automatic recovery

### 7.a. Identify the desired state and actual state of your microservice's Deployment.

**Answer:**

The desired state of the Inventory Deployment is three replicas.

The actual state represents the number of Pods effectively running and available in the Kubernetes cluster.

During normal operation, both states match:

- Desired replicas: 3
- Actual available replicas: 3

### 7.b. Manually delete one of the three Pods associated with your microservice to simulate an instance failure.

**Answer:**

One Inventory Pod was manually deleted to simulate an instance failure.

The command used was:

```powershell
kubectl delete pod inventory-deployment-b94db685-dk6v7
```

Immediately after deletion, the number of available Pods temporarily decreased from three to two.

### 7.c. Observe Kubernetes' behavior and explain how reconciliation restores the desired state.

**Answer:**

Kubernetes uses a mechanism called the **Reconciliation Loop** to continuously compare the actual state with the desired state.

After the Pod was deleted, Kubernetes detected that only two Pods remained, while the Deployment required three replicas.

The Deployment controller automatically created a replacement Pod to restore the desired number of replicas.

This process restored the Inventory Deployment to three running Pods without requiring manual recreation.

### 7.d. Compare the name and IP address of the replacement Pod with those of the deleted Pod.

**Answer:**

The deleted Pod had the following IP address:

- Deleted Pod IP: `10.1.0.10`

Kubernetes automatically created a replacement Pod with a different name and IP address:

- Replacement Pod: `inventory-deployment-b94db685-zdwm2`
- Replacement Pod IP: `10.1.0.16`

The final verification showed that all three Inventory Pods were running and ready.

This demonstrates that a replacement Pod receives a new identity and network address.

### 7.e. Test the NGINX load balancer again. Does it distribute requests among all three replicas? Explain the observed behavior and propose a solution.

**Answer:**

Initially, NGINX used the individual IP addresses of the Inventory Pods in its upstream configuration.

After a Pod was deleted and replaced, the replacement received a new IP address. The old NGINX configuration still contained the deleted Pod's IP address, which could cause requests to be sent to an unavailable endpoint.

To solve this problem, the NGINX upstream configuration was updated to use the stable Kubernetes Service name:

```nginx
upstream inventory_backend {
    server inventory:8083;
}
```

The ConfigMap was renamed to `inventory-nginx-conf`, updated and mounted into the NGINX Deployment.

The new configuration was verified successfully using:

```powershell
kubectl exec deployment/nginx-lb -- nginx -T
```

The EndpointSlice was inspected using:

```powershell
kubectl get endpointslice -l kubernetes.io/service-name=inventory -o wide
```

The verification identified the three active Inventory endpoints:

- `10.1.0.11:8083`
- `10.1.0.12:8083`
- `10.1.0.16:8083`

Finally, 15 consecutive HTTP requests were sent through NGINX.

**Test results:**

- Successful requests: 15
- Failed requests: 0

All requests returned the expected Inventory response.

This confirms that the service remained accessible after the replacement of the Pod.

The selected solution uses the stable Kubernetes Service as the NGINX backend. Kubernetes manages the Service endpoints and selects available backend Pods.

However, the 15 successful requests do not independently prove an equal distribution of requests among the three individual Pods. Individual NGINX weights are not applied in the final configuration.

---

# PART IV â€” NEW VERSION DEPLOYMENT

## Question 8. Compare Rolling, Blue/Green and Canary deployments in terms of resource consumption during the transition from version 1.0 to version 2.0.

**Answer:**

The three deployment strategies have different resource requirements:

- **Rolling Deployment:** It requires moderate resources because version 1.0 and version 2.0 run simultaneously during the transition. Old instances are gradually replaced by new instances.
- **Blue/Green Deployment:** It requires more resources because two complete environments must run simultaneously. The Blue environment hosts version 1.0, while the Green environment hosts version 2.0.
- **Canary Deployment:** It requires additional resources depending on the number of instances running version 2.0. Initially, only a small number of instances run the new version, and their number increases progressively.

**Conclusion:** Rolling Deployment generally offers a good balance between resource consumption and application availability. Blue/Green requires more resources, while Canary allows a gradual introduction of the new version.

## Question 9. For each strategy, explain how incoming requests would be distributed between the two versions throughout the transition.

**Answer:**

Incoming requests are distributed differently depending on the deployment strategy:

- **Rolling Deployment:** During the transition, requests are handled by both version 1.0 and version 2.0 instances. As old instances are progressively replaced, more requests are handled by version 2.0. At the end, all requests are served by version 2.0.
- **Blue/Green Deployment:** Initially, all incoming requests are directed to the Blue environment (version 1.0). Once version 2.0 is tested and validated in the Green environment, traffic is switched from Blue to Green.
- **Canary Deployment:** Initially, a small percentage of incoming requests is directed to version 2.0, while most requests continue to use version 1.0. If the new version works correctly, the traffic percentage directed to version 2.0 is gradually increased.

**Conclusion:** Canary Deployment provides gradual traffic exposure, Blue/Green Deployment allows a complete traffic switch, and Rolling Deployment progressively replaces application instances.

## Question 10. Suppose version 2.0 introduces an unexpected defect. Compare the three strategies in terms of their impact on users and rollback mechanisms.

**Answer:**

If version 2.0 introduces an unexpected defect, each deployment strategy provides a different rollback approach:

- **Rolling Deployment:** Since version 2.0 is introduced progressively, only part of the application may initially be affected. Kubernetes allows the team to roll back to the previous Deployment revision using `kubectl rollout undo`.
- **Blue/Green Deployment:** If version 2.0 causes problems, traffic can be redirected immediately to the Blue environment, which still runs version 1.0. This makes rollback relatively simple and fast.
- **Canary Deployment:** Since only a small percentage of traffic initially reaches version 2.0, the impact of a defect can be limited. The team can stop the rollout and redirect traffic to version 1.0.

For a Kubernetes Rolling Deployment, the following commands can be used:

```powershell
# Display deployment history
kubectl rollout history deployment/inventory-deployment

# Check deployment status
kubectl rollout status deployment/inventory-deployment

# Roll back to the previous revision
kubectl rollout undo deployment/inventory-deployment
```

**Conclusion:** Blue/Green provides a fast traffic rollback, Canary limits the initial impact of defects, and Rolling Deployment provides a built-in Kubernetes rollback mechanism.

## Question 11. Based on your previous analysis and the company's infrastructure constraints, recommend the most appropriate deployment strategy. Justify your decision and illustrate the proposed transition from version 1.0 to version 2.0 with an architectural diagram.

**Answer:**

For the Inventory Microservice, the recommended strategy is **Rolling Deployment**.

This strategy is appropriate for the project for the following reasons:

- It is natively supported by Kubernetes Deployments.
- It progressively replaces old instances with new ones.
- It does not require maintaining two complete environments simultaneously.
- It can help maintain application availability during the transition when readiness checks, application compatibility and sufficient capacity are configured correctly.
- It provides deployment history and rollback capabilities.
- It is suitable for a local Kubernetes environment with limited resources.

### Proposed Rolling Deployment Architecture

The transition from version 1.0 to version 2.0 can be illustrated as follows:

**Initial State:**

All three replicas run version 1.0.

**Transition State:**

Kubernetes gradually creates version 2.0 Pods and terminates version 1.0 Pods according to the Deployment update strategy. During the transition, both versions may temporarily run simultaneously.

**Final State:**

All three replicas run version 2.0.

```text
                 CLIENT REQUESTS
                        |
                        v
               KUBERNETES SERVICE
                        |
                        v
              INVENTORY DEPLOYMENT
                        |
               ROLLING UPDATE
                        |
             +----------+----------+
             |                     |
             v                     v
       OLD VERSION            NEW VERSION
          v1.0                    v2.0
             |                     |
        +----+----+           +----+----+
        |    |    |           |         |
       Pod  Pod  Pod         Pod       Pod
        |    |    |           |         |
        +----+----+-----------+---------+
                        |
                        v
               FINAL STATE: v2.0
                   3 REPLICAS
```

**Conclusion:**

Rolling Deployment is the most suitable choice for the Inventory Microservice because it provides a progressive update, reduces additional resource requirements, and supports rollback through Kubernetes. It offers a practical balance between application availability, resource consumption, and deployment simplicity.

**Implementation Note:**

In this lab, the Inventory Deployment currently runs version 1.0 using the Docker image `amalguerdani/inventory-service:lab6`.

Version 2.0 is considered a hypothetical target for this analysis. A new version was not built or deployed as part of the practical implementation.

---

# PROJECT STRUCTURE

The Inventory Kubernetes configuration files are organized as follows:

```text
services/
â””â”€â”€ inventory/
    â”œâ”€â”€ .dockerignore
    â”œâ”€â”€ Dockerfile
    â””â”€â”€ k8s/
        â”œâ”€â”€ deployment.yaml
        â”œâ”€â”€ service.yaml
        â””â”€â”€ nginx/
            â”œâ”€â”€ nginx-configmap.yaml
            â”œâ”€â”€ nginx-deployment.yaml
            â”œâ”€â”€ nginx-service.yaml
            â””â”€â”€ nginx.conf
```

The Lab 7 documentation and screenshots are kept in:

```text
lab7-inventory/
â”œâ”€â”€ README.md
â””â”€â”€ screenshots/
```

# FINAL IMPLEMENTATION SUMMARY

| Component | Configuration |
|---|---|
| Inventory Deployment | `inventory-deployment` |
| Inventory replicas | 3 |
| Inventory Service | `inventory` |
| Inventory Service type | ClusterIP |
| REST port | 8083 |
| gRPC port | 50051 |
| Docker image | `amalguerdani/inventory-service:lab6` |
| NGINX Deployment | `nginx-lb` |
| NGINX ConfigMap | `inventory-nginx-conf` |
| NGINX Service | `nginx-lb-service` |
| NGINX Service type | NodePort |
| NGINX NodePort | 30083 |
| NGINX backend | `inventory:8083` |

**Final note:** The practical implementation covers Kubernetes deployment, internal service discovery, NGINX integration, Pod recovery and HTTP connectivity tests. The version 2.0 deployment strategies are analyzed theoretically and were not implemented.
