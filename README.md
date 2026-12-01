# Insurance Claims Management System

A RESTful API built with **FastAPI** for managing insurance policies, users, and insurance claims. The application provides authentication, role-based access control, claim management, background notifications, caching, and monitoring.

## Features

- User registration and authentication using JWT.
- Access and refresh token management.
- Role-based authorization for administrators and claimants.
- Insurance policy management and user-policy associations.
- Create, view, update, and manage insurance claims.
- Claim filtering, searching, and pagination.
- Redis-based caching and rate limiting.
- Celery background tasks for notifications.
- Structured application logging and request tracking.
- Prometheus metrics and Sentry error monitoring.
- PostgreSQL database with Alembic migrations.
- Docker-based deployment.

## Technology Stack

| Component | Technology |
|---|---|
| Backend Framework | FastAPI |
| Programming Language | Python 3.12 |
| Database | PostgreSQL |
| ORM | SQLAlchemy |
| Database Migrations | Alembic |
| Validation | Pydantic |
| Authentication | JWT |
| Cache and Message Broker | Redis |
| Background Tasks | Celery |
| Application Server | Gunicorn |
| Monitoring | Prometheus |
| Error Tracking | Sentry |
| Containerization | Docker and Docker Compose |
| Testing | Pytest |
| Code Quality | Ruff |

## Project Structure

```text
insurance-claims-training/
│
├── alembic/                 # Database migrations
├── models/
│   ├── db_models.py         # Database models
│   └── schemas.py           # Pydantic schemas
├── routers/
│   ├── auth.py              # Authentication endpoints
│   └── claims.py            # Claims endpoints
├── tests/                   # Automated tests
├── utils/                   # Shared utilities, caching and tasks
│
├── main.py                  # FastAPI application entry point
├── database.py              # Database configuration
├── config.py                # Application settings
├── Dockerfile               # Application Docker image
├── docker-compose.yml       # Full-stack services
├── requirements.txt         # Python dependencies
├── pytest.ini               # Pytest configuration
└── README.md
```

## Application Data Model

The application uses three primary entities:

### 1. User

Stores application user information, including:

- User ID
- Name
- Email
- Password hash
- Role
- Account creation timestamp

Users can have administrator or claimant roles.

### 2. Policy

Stores insurance policy information, including:

- Policy ID
- Policy number
- Insurance type
- Creation timestamp

Supported insurance categories:

- Motor
- Health
- Property

A policy can be associated with multiple users.

### 3. Claim

Stores insurance claim information, including:

- Claim ID
- User ID
- Policy ID
- Claim type
- Claim amount
- Claim status
- Priority
- Description
- Creation timestamp

A user can submit multiple claims, and a policy can have multiple claims.

### Entity Relationships

- Users and Policies have a many-to-many relationship through the `user_policies` association table.
- One User can submit multiple Claims.
- One Policy can be associated with multiple Claims.
- Each Claim belongs to one User and one Policy.

## Permission Model

The application uses role-based access control.

| Operation | Administrator | Claimant |
|---|---|---|
| View all claims | Yes | No |
| View own claims | Yes | Yes |
| Create claims | Yes | Yes |
| Update claim details | Yes | Yes |
| Approve or reject claims | Yes | No |
| Access protected admin operations | Yes | No |

Claimants can access only their own claims. Administrators can manage claims across users and perform approval or rejection operations.

## Local Setup

### Prerequisites

- Python 3.12+
- PostgreSQL
- Redis
- Git

### 1. Clone the repository

```bash
git clone https://github.com/harshalsharma-dev/insurance-claims-training.git
cd insurance-claims-training
```

### 2. Create a virtual environment

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment variables

Create a `.env` file using the project's environment variable configuration.

Configure the required database connection, JWT settings, Redis connection, and other application settings.

Do not commit `.env` or expose credentials in source control.

### 5. Run database migrations

```bash
alembic upgrade head
```

### 6. Start the application

```bash
uvicorn main:app --reload
```

The API will be available at:

```text
http://localhost:8000
```

## Docker Deployment

Docker Compose starts the complete application stack, including:

- FastAPI application
- PostgreSQL database
- Redis
- Celery worker

Configure the required environment variables in `.env`, then run:

```bash
docker compose up --build
```

To run the services in the background:

```bash
docker compose up -d --build
```

Check service status:

```bash
docker compose ps
```

View application logs:

```bash
docker compose logs -f app
```

Stop the application:

```bash
docker compose down
```

## API Documentation

FastAPI automatically generates interactive API documentation.

After starting the application, access:

| Documentation | URL |
|---|---|
| Swagger UI | http://localhost:8000/docs |
| ReDoc | http://localhost:8000/redoc |
| OpenAPI Schema | http://localhost:8000/openapi.json |

Use the authentication endpoint to obtain a JWT access token before accessing protected endpoints.

## Health and Monitoring

Health check:

```text
GET /health
```

Prometheus metrics:

```text
GET /metrics
```

The metrics endpoint is protected by API-key authentication.

The application also supports structured logging, request IDs, and Sentry error tracking.

## Running Tests

Run the complete test suite:

```bash
pytest -v
```

Run code quality checks:

```bash
ruff check .
```

## Database Migrations

Create a new migration:

```bash
alembic revision --autogenerate -m "migration description"
```

Apply migrations:

```bash
alembic upgrade head
```

Check the current migration:

```bash
alembic current
```

## Security

The application includes:

- Hashed user passwords.
- JWT-based authentication.
- Role-based access control.
- Refresh-token management and logout token blocklisting.
- API-key protection for monitoring endpoints.
- Rate limiting.
- Environment-based configuration.
- Non-root Docker application execution.
- Redis bound to localhost in the Docker Compose host configuration.

Keep all secrets and credentials in environment variables. Never commit production credentials.

## License

This project was developed as an insurance claims management training project.