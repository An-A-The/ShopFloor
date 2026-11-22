# Kubernetes Deployment Guide — FactoryPulse

This guide covers deploying the FactoryPulse platform to a local Kubernetes cluster using Minikube. It is written for academic submission and targets a single-node development environment.

---

## Prerequisites

Install the following tools before proceeding.

| Tool | Purpose | Install |
|---|---|---|
| [minikube](https://minikube.sigs.k8s.io/docs/start/) | Local single-node Kubernetes cluster | `brew install minikube` |
| [kubectl](https://kubernetes.io/docs/tasks/tools/) | Kubernetes CLI | `brew install kubectl` |
| [Docker](https://www.docker.com/products/docker-desktop/) | Container runtime (also used as the Minikube driver) | Docker Desktop |

Verify installations:

```bash
minikube version
kubectl version --client
docker version
```

---

## 1. Start Minikube

Start a cluster with enough resources to run all five services plus PostgreSQL and RabbitMQ:

```bash
minikube start --driver=docker --memory=4096 --cpus=4
```

Confirm the cluster is up:

```bash
kubectl cluster-info
minikube status
```

---

## 2. Build Images Inside Minikube's Docker Daemon

Minikube runs its own Docker daemon, isolated from your host. Building images inside it means they are immediately available to Kubernetes without any push or load step.

Point your shell's Docker client at Minikube's daemon:

```bash
eval $(minikube docker-env)
```

This exports `DOCKER_HOST`, `DOCKER_TLS_VERIFY`, and related variables into the current shell. Every `docker` command in this shell now targets Minikube, not Docker Desktop.

Build all services using Docker Compose (Compose respects the redirected daemon):

```bash
docker compose build
```

This produces the following images inside Minikube:

```
shopfloor-production-service:latest
shopfloor-quality-service:latest
shopfloor-intelligence-service:latest
shopfloor-incident-service:latest
shopfloor-frontend:latest
```

Verify they exist in Minikube's registry:

```bash
docker images | grep shopfloor
```

---

## 3. Load Images Into Minikube (Alternative Method)

If you built images on your host Docker daemon rather than inside Minikube's, load them manually:

```bash
minikube image load shopfloor-production-service:latest
minikube image load shopfloor-quality-service:latest
minikube image load shopfloor-intelligence-service:latest
minikube image load shopfloor-incident-service:latest
minikube image load shopfloor-frontend:latest
```

This copies each image from the host into Minikube's internal registry. It is slower than the `eval $(minikube docker-env)` approach and not required if you used that method.

---

## 4. Apply Kubernetes Manifests

Create the namespace first, then apply all remaining manifests:

```bash
kubectl apply -f k8s/namespace.yaml
kubectl apply -f k8s/ --recursive
```

The `--recursive` flag walks every subdirectory under `k8s/` and applies all `.yaml` files. The namespace must exist before anything else because all other resources reference it.

Apply order if you need fine-grained control:

```bash
kubectl apply -f k8s/namespace.yaml
kubectl apply -f k8s/configmap.yaml
kubectl apply -f k8s/secret.yaml
kubectl apply -f k8s/postgresql/
kubectl apply -f k8s/rabbitmq/
kubectl apply -f k8s/production-service/
kubectl apply -f k8s/quality-service/
kubectl apply -f k8s/intelligence-service/
kubectl apply -f k8s/incident-service/
kubectl apply -f k8s/gateway/
kubectl apply -f k8s/frontend/
```

---

## 5. Check Deployment Status

Watch pods come up:

```bash
kubectl get pods -n factorypulse
kubectl get pods -n factorypulse --watch
```

Expected output once fully running:

```
NAME                                      READY   STATUS    RESTARTS   AGE
frontend-xxxxxxxx-xxxxx                   1/1     Running   0          2m
gateway-xxxxxxxx-xxxxx                    1/1     Running   0          2m
incident-service-xxxxxxxx-xxxxx           1/1     Running   0          2m
intelligence-service-xxxxxxxx-xxxxx       1/1     Running   0          2m
postgres-0                                1/1     Running   0          3m
production-service-xxxxxxxx-xxxxx         1/1     Running   0          2m
quality-service-xxxxxxxx-xxxxx            1/1     Running   0          2m
rabbitmq-0                                1/1     Running   0          3m
```

Inspect a specific pod:

```bash
kubectl describe pod <pod-name> -n factorypulse
```

The `describe` output includes the pod's events section at the bottom, which is the first place to look when a pod is not reaching `Running` state.

Check all resources at once:

```bash
kubectl get all -n factorypulse
```

---

## 6. Access the Application

### Option A: Minikube Service URL (NodePort)

```bash
minikube service gateway -n factorypulse --url
```

Minikube creates a tunnel and prints a URL such as `http://127.0.0.1:XXXXX`. The gateway's NodePort is 30080, so on a standard Minikube network you can also try:

```bash
minikube ip  # prints the cluster IP, e.g. 192.168.49.2
# then open http://192.168.49.2:30080 in your browser
```

The difference between the two approaches:

| Method | How it works | When to use |
|---|---|---|
| `minikube service --url` | Minikube opens a tunnel from localhost to the NodePort | macOS/Windows where the Minikube network is not directly routable |
| Direct NodePort (`minikube ip`:30080) | Direct connection to the cluster IP | Linux where the Minikube network is routable from the host |

On macOS with the Docker driver the cluster IP is not directly reachable from the host, so `minikube service --url` is the reliable method.

### Option B: kubectl Port-Forward

```bash
kubectl port-forward svc/gateway 8080:80 -n factorypulse
```

This binds `localhost:8080` to port 80 on the gateway service. Open `http://localhost:8080` in your browser. Port-forward is not tied to NodePort configuration and works regardless of network topology, making it a reliable fallback.

---

## 7. View Logs

Stream logs from a deployment:

```bash
kubectl logs -f deployment/production-service -n factorypulse
kubectl logs -f deployment/quality-service -n factorypulse
kubectl logs -f deployment/intelligence-service -n factorypulse
kubectl logs -f deployment/incident-service -n factorypulse
kubectl logs -f deployment/gateway -n factorypulse
```

View logs from a specific pod:

```bash
kubectl logs -f <pod-name> -n factorypulse
```

View previous container logs (useful after a crash):

```bash
kubectl logs --previous <pod-name> -n factorypulse
```

---

## 8. Test Pod Recovery

Kubernetes restarts pods automatically when they fail. Verify this behaviour by deleting a pod manually and observing the ReplicaSet create a replacement.

```bash
# Find a running pod
kubectl get pods -n factorypulse

# Delete it
kubectl delete pod <pod-name> -n factorypulse

# Watch the new pod appear (usually within a few seconds)
kubectl get pods -n factorypulse --watch
```

The old pod transitions to `Terminating` and a new pod is created immediately. The service endpoint is updated once the new pod passes its readiness probe.

---

## 9. Single-Replica Limitations

All stateful components (PostgreSQL, RabbitMQ) are deployed with a single replica. This is an intentional trade-off for an academic project.

**Why no high availability:**

- **PostgreSQL** runs as a single `StatefulSet` pod with a single `PersistentVolumeClaim`. A primary-replica streaming setup (e.g. with Patroni or a CloudNativePG operator) requires additional operator installation, storage classes, and failover configuration that are out of scope for a Scalable Services coursework submission.
- **RabbitMQ** runs as a single node. A mirrored or quorum queue cluster requires at minimum three nodes to maintain quorum, which exceeds the memory budget of a Minikube instance on a development laptop.
- **Stateless services** (production, quality, intelligence, incident, gateway, frontend) each have a replica count that can be scaled horizontally with `kubectl scale`, but doing so is not demonstrated here because it adds no functional value in a single-developer, offline context.

In a production deployment these would be replaced with managed services (Amazon RDS, Amazon MQ / CloudAMQP) or multi-replica StatefulSets managed by purpose-built operators.

---

## 10. Troubleshooting

### ImagePullBackOff

**Symptom:** Pod status shows `ImagePullBackOff` or `ErrImagePull`.

**Cause:** Kubernetes tried to pull the image from a remote registry (Docker Hub) instead of using the locally built image.

**Fix:** Ensure `imagePullPolicy: Never` is set in the deployment manifest.

```yaml
containers:
  - name: production-service
    image: shopfloor-production-service:latest
    imagePullPolicy: Never
```

Also confirm you built the image inside Minikube's daemon (`eval $(minikube docker-env)` before building) or loaded it with `minikube image load`.

---

### CrashLoopBackOff

**Symptom:** Pod repeatedly restarts; `RESTARTS` counter climbs.

**Cause:** The container starts and exits immediately — usually a missing environment variable, a failed database connection at startup, or an application-level panic.

**Diagnosis steps:**

```bash
# Check current logs
kubectl logs <pod-name> -n factorypulse

# Check logs from the previous (crashed) container
kubectl logs --previous <pod-name> -n factorypulse

# Inspect environment variables and config
kubectl describe pod <pod-name> -n factorypulse
```

Look for connection refused errors pointing at PostgreSQL or RabbitMQ — the application may have started before the database was ready. If the services have no readiness-gate or init-container, delete and re-create the pod after the dependency is confirmed `Running`.

---

### Database Not Ready

**Symptom:** Application pods crash with connection errors; `kubectl get pods` shows postgres pod still in `ContainerCreating` or `Pending`.

**Diagnosis:**

```bash
kubectl get pods -n factorypulse
kubectl describe pod postgres-0 -n factorypulse
kubectl logs postgres-0 -n factorypulse
```

**Common causes and fixes:**

| Cause | Fix |
|---|---|
| PersistentVolumeClaim pending | `kubectl get pvc -n factorypulse` — Minikube's default StorageClass should provision it automatically; if not, check `minikube addons enable storage-provisioner` |
| Postgres not finished initialising | Wait for the log line `database system is ready to accept connections`, then delete and re-create the application pods |
| Wrong `POSTGRES_PASSWORD` in Secret | Verify the Secret value matches what the application expects: `kubectl get secret -n factorypulse -o yaml` |

---

## 11. Cleanup

Remove all FactoryPulse resources from the cluster:

```bash
kubectl delete namespace factorypulse
```

Deleting the namespace removes every resource inside it (Deployments, Services, ConfigMaps, Secrets, PersistentVolumeClaims, Pods). This is non-reversible.

Stop Minikube (preserves cluster state on disk):

```bash
minikube stop
```

Delete the Minikube cluster entirely (frees disk space):

```bash
minikube delete
```
