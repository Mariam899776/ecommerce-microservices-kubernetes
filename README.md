# E-Commerce Microservices Platform

A cloud-native, production-ready e-commerce backend built with microservices architecture, containerized with Docker, deployed on Kubernetes using KinD, and managed with ArgoCD for GitOps automation.

## 📋 Project Overview

This project demonstrates a complete microservices ecosystem for e-commerce operations. The system is designed with independent, scalable services that communicate via REST APIs, enabling teams to develop, deploy, and scale services independently while maintaining system cohesion through well-defined contracts.

### Key Features

**Microservices Architecture** - Four independently deployable services handle distinct business domains: product catalog management, shopping cart operations, order processing, and payment handling.

**Container Orchestration** - All services are containerized with Docker and orchestrated using Kubernetes, providing automated deployment, scaling, and management capabilities.

**GitOps Deployment** - ArgoCD enables declarative, Git-driven deployment automation, ensuring infrastructure state matches the desired configuration in version control.

**Real-time Monitoring** - A comprehensive Order Tracking Dashboard provides real-time visibility into order status, payment processing, and system health.

**Production-Ready Design** - Health checks, resource limits, liveness/readiness probes, and proper error handling ensure reliability and observability.

## 🏗️ System Architecture

### Microservices Overview

| Service | Port | Purpose | Database |
|---------|------|---------|----------|
| **Catalog Service** | 8001 | Product CRUD operations, inventory management | SQLite |
| **Cart Service** | 8002 | Shopping cart management, item operations | In-Memory |
| **Order Service** | 8003 | Order creation, tracking, status updates | SQLite |
| **Payment Service** | 8004 | Payment processing, transaction tracking | In-Memory |
| **Dashboard** | 3000 | Real-time order monitoring, analytics | N/A |

### Service Communication

Services communicate via HTTP REST APIs with CORS enabled for cross-origin requests. The Cart Service aggregates product information from the Catalog Service, while the Order Service coordinates with both Cart and Payment services to complete transactions.

### Data Storage Strategy

**Persistent Data** - Catalog and Order services use SQLite databases for durable storage of products and orders, with data persisted in Kubernetes volumes.

**Ephemeral Data** - Cart and Payment services use in-memory storage, suitable for session-based data that doesn't require persistence across pod restarts.

## 🚀 Getting Started

### Prerequisites

Before deploying the system, ensure the following tools are installed on your machine:

- **Docker** - For building and running container images
- **kubectl** - Kubernetes command-line tool for cluster management
- **KinD** - Kubernetes in Docker for local cluster creation
- **curl** - For testing API endpoints
- **jq** - For JSON processing (optional, for pretty-printing responses)

### Quick Start

The deployment process is automated through shell scripts. Follow these steps to get the system running:

**1. Clone the repository and navigate to the project directory:**

```bash
cd ecommerce-microservices
```

**2. Create the KinD cluster:**

```bash
./scripts/setup-cluster.sh
```

This script checks prerequisites, creates a KinD cluster named `ecommerce-cluster`, installs ArgoCD, and prepares the environment.

**3. Build Docker images for all services:**

```bash
./scripts/build-images.sh
```

This builds Docker images for the Catalog, Cart, Order, and Payment services, as well as the Dashboard.

**4. Load images into the KinD cluster:**

```bash
./scripts/load-images.sh
```

This makes the built images available to the Kubernetes cluster.

**5. Deploy all services:**

```bash
./scripts/deploy.sh
```

This applies all Kubernetes manifests and waits for deployments to be ready.

**6. Access the services:**

After deployment, services are accessible via NodePort:

- **Catalog Service:** http://localhost:30001
- **Cart Service:** http://localhost:30002
- **Order Service:** http://localhost:30003
- **Payment Service:** http://localhost:30004
- **Dashboard:** http://localhost:30005

## 📡 API Endpoints

### Catalog Service (Port 8001)

**Product Management:**

- `GET /products` - List all products with pagination and filtering
- `GET /products/{id}` - Get specific product details
- `POST /products` - Create new product
- `PUT /products/{id}` - Update product information
- `DELETE /products/{id}` - Delete product
- `GET /products/{id}/stock` - Check product stock availability
- `POST /products/{id}/reserve` - Reserve product stock for orders

**Health Check:**

- `GET /health` - Service health status

### Cart Service (Port 8002)

**Cart Operations:**

- `GET /carts/{user_id}` - Retrieve user's shopping cart
- `POST /carts/{user_id}/items` - Add item to cart
- `PUT /carts/{user_id}/items/{product_id}` - Update item quantity
- `DELETE /carts/{user_id}/items/{product_id}` - Remove item from cart
- `DELETE /carts/{user_id}` - Clear entire cart
- `POST /carts/{user_id}/checkout` - Checkout cart and prepare for order
- `GET /carts/{user_id}/summary` - Get cart summary with totals

**Health Check:**

- `GET /health` - Service health status

### Order Service (Port 8003)

**Order Management:**

- `POST /orders` - Create new order from cart items
- `GET /orders/{id}` - Get order details
- `GET /orders` - List orders with filtering and pagination
- `GET /orders/user/{user_id}` - Get all orders for specific user
- `GET /orders/{id}/status` - Get current order status
- `PUT /orders/{id}/status` - Update order status
- `DELETE /orders/{id}` - Cancel order

**Health Check:**

- `GET /health` - Service health status

### Payment Service (Port 8004)

**Payment Processing:**

- `POST /payments` - Process payment for order
- `GET /payments/{id}` - Get payment details
- `GET /payments` - List payments with filtering
- `GET /payments/order/{order_id}` - Get payment for specific order
- `GET /payments/user/{user_id}` - Get all payments for user
- `GET /payments/{id}/status` - Get payment status
- `PUT /payments/{id}/status` - Update payment status
- `POST /payments/{id}/refund` - Refund completed payment

**Health Check:**

- `GET /health` - Service health status

### Dashboard (Port 3000)

**Dashboard UI and APIs:**

- `GET /` - Main dashboard interface
- `GET /api/orders` - Fetch orders for display
- `GET /api/orders/{id}` - Get order details
- `GET /api/stats` - Get dashboard statistics
- `GET /api/services/status` - Check all services health
- `GET /api/payments` - Fetch payments data
- `GET /api/products` - Fetch products from catalog

## 🐳 Docker Images

Each microservice is containerized with optimized Docker images:

**Base Image:** Python 3.11-slim for microservices, Node.js 18-alpine for Dashboard

**Image Sizes:** Approximately 200-300MB per service image

**Registry:** Images are built and loaded into the local KinD cluster registry

**Health Checks:** All containers include health check endpoints for Kubernetes probes

## ☸️ Kubernetes Deployment

### Namespace

All services are deployed in the `ecommerce` namespace for logical isolation and resource organization.

### Deployments

Each service has a Kubernetes Deployment with:

- **Replicas:** 2 replicas for high availability (Dashboard has 1 replica)
- **Resource Limits:** Memory limits of 256MB and CPU limits of 500m
- **Resource Requests:** Memory requests of 128MB and CPU requests of 100m
- **Liveness Probes:** Check service health every 10 seconds
- **Readiness Probes:** Verify service readiness every 5 seconds

### Services

Two types of Kubernetes Services expose each microservice:

**ClusterIP Services** - Internal communication within the cluster (e.g., `catalog-service:8001`)

**NodePort Services** - External access from the host machine (e.g., `localhost:30001`)

### ConfigMaps

A ConfigMap stores shared configuration including service URLs and environment variables, enabling consistent configuration across all services.

## 🔄 GitOps with ArgoCD

### ArgoCD Installation

ArgoCD is automatically installed during cluster setup in the `argocd` namespace. It provides:

- **Declarative Application Management** - Define desired state in Git
- **Automated Synchronization** - Automatically sync cluster state with Git repository
- **Health Monitoring** - Real-time visibility into application health
- **Rollback Capabilities** - Easy rollback to previous versions

### Application Configuration

An ArgoCD Application manifest (`kubernetes/argocd/application.yaml`) defines:

- **Source Repository** - Git repository containing Kubernetes manifests
- **Target Cluster** - Kubernetes cluster for deployment
- **Sync Policy** - Automated sync with pruning and self-healing enabled
- **Retry Logic** - Automatic retry with exponential backoff

### Accessing ArgoCD UI

To access the ArgoCD web interface:

```bash
kubectl port-forward svc/argocd-server -n argocd 8080:443
```

Then visit `https://localhost:8080` with username `admin` and the password displayed during cluster setup.

## 📊 Order Tracking Dashboard

The Order Tracking Dashboard provides real-time visibility into e-commerce operations:

### Dashboard Features

**Service Health Monitoring** - Visual indicators show the health status of all microservices, with color-coded badges (healthy/unhealthy).

**Key Metrics Display** - Real-time statistics including total orders, pending orders, completed orders, and total revenue.

**Order Management** - Comprehensive order listing with filtering by user ID and order status, with auto-refresh every 10 seconds.

**Order Details** - Click on any order to view detailed information including items, total price, status, and timestamps.

**Payment Tracking** - View payment status and details associated with orders.

### Auto-Refresh Mechanism

The dashboard automatically refreshes data every 10 seconds, providing near real-time updates without requiring manual refresh. Statistics update every 15 seconds, and service status checks occur every 20 seconds.

### Responsive Design

The dashboard is fully responsive and works on desktop, tablet, and mobile devices with an intuitive, modern interface.

## 🧪 Testing

### API Testing Script

A comprehensive testing script validates all service endpoints:

```bash
./scripts/test-api.sh
```

This script tests:

- Health check endpoints for all services
- Product CRUD operations
- Cart operations
- Order creation and tracking
- Payment processing
- Dashboard API endpoints

### Manual Testing

Test individual endpoints using curl:

```bash
# Get all products
curl http://localhost:30001/products

# Create a new product
curl -X POST http://localhost:30001/products \
  -H "Content-Type: application/json" \
  -d '{"name":"Laptop","description":"High-performance","price":999.99,"stock":10,"category":"Electronics"}'

# Get user cart
curl http://localhost:30002/carts/user123

# Create an order
curl -X POST http://localhost:30003/orders \
  -H "Content-Type: application/json" \
  -d '{"user_id":"user123","items":[{"product_id":1,"quantity":2,"price":99.99}],"total_price":199.98,"shipping_address":"123 Main St"}'
```

## 📁 Project Structure

```
ecommerce-microservices/
├── services/
│   ├── catalog-service/
│   │   ├── app.py              # FastAPI application
│   │   ├── requirements.txt    # Python dependencies
│   │   └── Dockerfile          # Container image definition
│   ├── cart-service/
│   ├── order-service/
│   └── payment-service/
├── dashboard/
│   ├── server.js               # Express.js server
│   ├── package.json            # Node.js dependencies
│   ├── Dockerfile              # Container image definition
│   └── views/
│       └── dashboard.ejs       # Dashboard UI template
├── kubernetes/
│   ├── kind-config.yaml        # KinD cluster configuration
│   ├── manifests/
│   │   ├── namespace.yaml      # Kubernetes namespace
│   │   ├── configmap.yaml      # Configuration management
│   │   ├── catalog-service.yaml
│   │   ├── cart-service.yaml
│   │   ├── order-service.yaml
│   │   ├── payment-service.yaml
│   │   └── dashboard.yaml
│   └── argocd/
│       ├── application.yaml    # ArgoCD application definition
│       └── appproject.yaml     # ArgoCD project definition
├── scripts/
│   ├── setup-cluster.sh        # KinD cluster setup
│   ├── build-images.sh         # Docker image building
│   ├── load-images.sh          # Load images to KinD
│   ├── deploy.sh               # Complete deployment
│   └── test-api.sh             # API endpoint testing
└── README.md                   # This file
```

## 🔧 Troubleshooting

### Services Not Starting

If services fail to start, check the logs:

```bash
# View deployment logs
kubectl logs -f deployment/catalog-service -n ecommerce

# Describe deployment for events
kubectl describe deployment catalog-service -n ecommerce

# Check pod status
kubectl get pods -n ecommerce
```

### Image Pull Errors

If images fail to pull, ensure they are loaded into the KinD cluster:

```bash
# List loaded images
docker exec ecommerce-cluster-control-plane crictl images

# Reload images if necessary
./scripts/load-images.sh
```

### Service Communication Issues

Test service-to-service communication:

```bash
# Access a pod and test connectivity
kubectl exec -it deployment/catalog-service -n ecommerce -- /bin/bash
curl http://order-service:8003/health
```

### Port Forwarding

If NodePort services are not accessible, use port forwarding:

```bash
kubectl port-forward svc/catalog-service -n ecommerce 8001:8001
```

## 📚 API Documentation

Detailed API documentation for each service is available through Swagger/OpenAPI endpoints:

- **Catalog Service:** http://localhost:30001/docs
- **Cart Service:** http://localhost:30002/docs
- **Order Service:** http://localhost:30003/docs
- **Payment Service:** http://localhost:30004/docs

## 🔐 Security Considerations

### Current Implementation

This project is designed for development and demonstration purposes. For production deployment, implement:

- **Authentication & Authorization** - Add OAuth2/JWT-based authentication
- **API Gateway** - Implement API gateway for centralized security policies
- **TLS/HTTPS** - Enable encrypted communication between services
- **Secrets Management** - Use Kubernetes Secrets for sensitive data
- **Network Policies** - Implement Kubernetes Network Policies for traffic control
- **RBAC** - Configure Role-Based Access Control for Kubernetes resources

### Database Security

- **SQLite in Production** - Replace SQLite with production-grade databases (PostgreSQL, MySQL)
- **Connection Pooling** - Implement connection pooling for database efficiency
- **Backup Strategy** - Implement automated backup and recovery procedures

## 📈 Scaling Considerations

### Horizontal Scaling

Increase replica counts in Kubernetes Deployments to handle increased load:

```bash
kubectl scale deployment catalog-service --replicas=5 -n ecommerce
```

### Vertical Scaling

Adjust resource requests and limits in Kubernetes manifests:

```yaml
resources:
  requests:
    memory: "256Mi"
    cpu: "200m"
  limits:
    memory: "512Mi"
    cpu: "1000m"
```

### Load Balancing

Implement a load balancer service or Ingress controller for traffic distribution across replicas.

## 🤝 Contributing

To extend this project:

1. Add new microservices following the existing pattern
2. Update Kubernetes manifests for new services
3. Modify ArgoCD Application to include new services
4. Update the Dashboard to monitor new services
5. Add integration tests for new functionality

## 📝 License

This project is provided as-is for educational and demonstration purposes.

## 🎯 Next Steps

To further enhance this platform:

- Implement event-driven communication using Kafka or RabbitMQ
- Add comprehensive logging and monitoring with ELK Stack or Prometheus/Grafana
- Implement service mesh with Istio for advanced traffic management
- Add CI/CD pipeline with GitHub Actions or GitLab CI
- Implement distributed tracing with Jaeger
- Add API rate limiting and throttling
- Implement caching layer with Redis
- Add comprehensive test coverage with integration tests
- Implement API versioning strategy
- Add API documentation with OpenAPI/Swagger

---

**Author:** Manus AI  
**Last Updated:** December 2024  
**Version:** 1.0.0

## Dashboard login

The dashboard shows orders, payments and customer ids, so it is no longer open to anyone who can reach the port.

- Set `ADMIN_PASSWORD` in the dashboard's environment. Without it, a random password is generated at start-up and printed once in the log.
- `/login` takes the password; the session cookie is HttpOnly, SameSite=Strict, signed with HMAC, and lasts 8 hours.
- Every page and every `/api/*` route needs the session; `/health` stays open for probes.
- Ten wrong passwords from one address in 15 minutes and login stops answering for that address.

## Tests

```bash
bash scripts/test-api.sh
```

A shell script that starts the services and walks the main flow: create a product, add it to a cart, place an order, pay for it.

## Service authentication

The dashboard has a password and a signed session cookie, so its pages are not open to anyone
who finds the port. The four services behind it are meant to be reached only by the dashboard,
so they now ask for a shared key: set `PAYMENTS_API_KEY` in the payment service and in the
dashboard, and the payment routes refuse a request without the `X-API-Key` header. With the
variable empty the services run open, which is only for a local demo. Each service also takes
`ALLOWED_ORIGINS`, which is empty by default because nothing calls them from a browser.

## Architecture

![Architecture](docs/architecture.png)

## How this was built

I chose the idea, wrote the requirements and decided what shipped.
An AI assistant wrote a large part of the code with me, including most of the first drafts.
I reviewed every file, ran the app and the tests, and fixed what broke.
When something did not match what I wanted, I changed it or had it redone.
The limits above are things I ran into while testing, not guesses.
