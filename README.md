# Voice AI for Hospitality

A single-hotel operations dashboard and multilingual voice-assistant backend with staff administration and a customer-facing guest portal. Existing reservation, hotel-knowledge, conversation-record, and escalation workflows are retained. The application supports exactly three roles—Guest, Staff, and Admin—and scopes hotel operations to its configured hotel.

The application does **not** create demo hotels, rooms, guests, or knowledge documents on startup. A newly migrated database contains schema only. Voice endpoints do not substitute simulated responses when provider credentials are missing.

## Contents

- [Product scope](#product-scope)
- [Architecture](#architecture)
- [Detailed architecture and flows](./docs/ARCHITECTURE.md)
- [Request and data flows](#request-and-data-flows)
- [Data model](#data-model)
- [Technology stack and repository layout](#technology-stack-and-repository-layout)
- [Quick start](#quick-start)
- [Environment configuration](#environment-configuration)
- [Authentication, tenancy, and roles](#authentication-tenancy-and-roles)
- [API reference](#api-reference)
- [Guest Document Management](#guest-document-management)
- [Database migrations](#database-migrations)
- [Testing](#testing)
- [Docker deployment](#docker-deployment)
- [Operations and security checklist](#operations-and-security-checklist)
- [Known limitations and external integrations](#known-limitations-and-external-integrations)
- [Troubleshooting](#troubleshooting)

## Product scope

The dashboard provides hotel-scoped operational metrics, reservations, calls, escalations, a Fish Audio hosted-agent playground, and guest-document workflows. The backend also exposes room-availability, reservation, knowledge, Fish Audio, and signed Twilio webhook endpoints.

| Area | Available now |
| --- | --- |
| Hotel staff access | JWT authentication, Guest/Staff/Admin roles, single-hotel API queries |
| Hotel bootstrap | One-time hotel setup; CLI provisions Admin and Staff accounts |
| User management | Admin-created accounts, roles, activation, archival, search, and account activity |
| Customer portal | Guest login, database-backed property information, profile, service requests, callbacks, and own call/request history |
| Reservations | Availability lookup and transactional reservation creation |
| Guest documents | Upload, validate, preview, download, metadata update, verify/reject, history, expiry, retention-aware delete |
| AI providers | Fish Audio hosted Voice Agents for conversation, with Fish Audio ASR/TTS configuration |
| Operations | Dashboard summary, calls, escalations, hotel knowledge |
| Telephony | Signed Twilio inbound forwarding to the hotel's verified Fish Audio phone agent, with local call status/duration |
| Deployment | Alembic migrations, development Compose, production Compose, PostgreSQL backup loop |

The application starts with an empty database. The hotel is provisioned once; room and guest data must be loaded by staff, an import, or an external hotel system. No fake room inventory, service completion, or reservation confirmations are generated. Public registration creates Guest accounts without accepting a hotel ID; the server associates them with the configured hotel.

### Architecture at a glance

```mermaid
flowchart LR
    Guest["Guest"] --> UI["React / TypeScript web app"]
    Staff["Staff"] --> UI
    Admin["Admin"] --> UI
    UI -->|HTTPS + bearer JWT| Edge["Nginx in production<br/>Vite proxy in development"]
    Edge --> API["FastAPI"]
    API --> Auth["Authentication<br/>role + hotel scope"]
    API --> Services["Application services"]
    Auth --> DB[("PostgreSQL")]
    Services --> DB
    Services --> Redis[("Redis<br/>production rate limits")]
    Services --> Storage["Private storage adapter"]
    Storage --> LocalFiles["Private local files"]
    Storage -. when selected .-> S3["Optional private S3 bucket"]
    API -->|server-side API key| Fish["Fish Audio Voice Agents"]
    UI -->|short-lived session token<br/>WebRTC audio| Fish
    Phone["Guest phone"] --> Twilio["Twilio-compatible provider"]
    Twilio -->|signed webhook| API
    API -->|verified phone routing| Fish
```

This is a single-hotel deployment, not a multi-tenant SaaS. The hotel is configured once; each account has exactly one of the supported roles: Guest, Staff, or Admin. The browser never receives the Fish Audio API key, database credentials, or direct document-storage URLs. See [docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md) for the detailed component, trust-boundary, and sequence diagrams.

### Customer request workflow

```mermaid
sequenceDiagram
    actor Guest
    participant Portal as Customer portal
    participant API as FastAPI
    participant Service as Request service
    participant DB as PostgreSQL
    participant Staff as Property staff inbox

    Guest->>Portal: Submit category, description, room, time, optional file
    Portal->>API: POST /api/customer/requests with bearer JWT
    API->>API: Derive guest and property from authenticated account
    API->>Service: Validate fields, property room, file size/type/signature
    Service->>DB: Save request and initial history entry
    Staff->>API: GET /api/service-requests
    API->>DB: Read only this staff property's requests
    Staff->>API: PATCH request status and assignment
    API->>DB: Update status and append history
    Guest->>API: GET /api/customer/requests
    API-->>Guest: Only this guest's property requests and history
```

New requests and callbacks appear in the property staff inbox and dashboard count. Email, SMS, and push notifications are not configured; the database inbox is the implemented notification mechanism.

## Architecture

The system boundary and request flows are summarized above and expanded in the [architecture guide](./docs/ARCHITECTURE.md).

### System context

```mermaid
flowchart LR
    Staff["Hotel staff"] -->|HTTPS + Bearer JWT| Web["React + TypeScript dashboard"]
    Web -->|same-origin /api| Proxy["Nginx in production"]
    Web -->|Vite proxy in development| API["FastAPI application"]
    Proxy --> API

    API --> Auth["JWT and role authorization"]
    API --> Ops["Hotel operations API"]
    API --> Docs["Guest document API"]
    API --> Voice["Fish Audio hosted agent sessions"]
    API --> Hooks["Signed Twilio inbound routing"]

    Auth --> DB[("PostgreSQL")]
    Ops --> DB
    Docs --> DB
    Voice --> DB
    Docs --> Store["Private storage adapter"]
    Store --> Local["Private local files (development or persistent production volume)"]
    Store --> S3["Optional private S3 bucket"]
    API --> Redis[("Redis: production rate limits")]
    Voice --> Fish["Fish Audio Voice Agents API"]
    Hooks --> Fish
    Hooks --> Twilio["Twilio-compatible provider"]
    Migrations["Alembic"] --> DB
```

PostgreSQL stores application records; Redis provides shared rate limiting in production. Uploaded documents are stored outside the frontend's served files in development, on a persistent protected volume, or in an optional configured private S3 bucket. The browser receives no public object URLs.

### Backend boundaries

| Module | Responsibility |
| --- | --- |
| `backend/app/api/routes.py` | Hotels, dashboard, guests, availability, reservations, calls, escalations, knowledge, hotel agent configuration, and hosted voice-session endpoints |
| `backend/app/api/auth_routes.py` | Public Guest registration, token login, and current-account endpoint |
| `backend/app/api/document_routes.py` | Document HTTP validation, role checks, hotel scoping, and response delivery |
| `backend/app/security.py` | Password hashing, JWT creation/validation, role dependencies, hotel scoping |
| `backend/app/services/document_service.py` | Upload validation, guest/reservation association, verification history, retention-aware deletion |
| `backend/app/services/document_storage.py` | Local/S3 private storage and encrypted document-number metadata |
| `backend/app/services/reservation_service.py` | Availability checks and reservation persistence |
| `backend/app/services/fish_audio_agents.py` | Fish Audio Voice Agents publishing, authenticated session creation, and session-history retrieval |
| `backend/app/services/voice_agent_configuration.py` | Hotel-scoped agent lookup and single-hotel environment fallback |
| `backend/app/services/fish_audio.py` | Fish Audio ASR and TTS APIs |
| `backend/app/telephony/twilio_webhook.py` | Twilio signature validation, hotel-specific Fish phone forwarding, and local call completion tracking |
| `backend/migrations/` | Alembic environment and explicit schema revisions |

The dashboard uses `frontend/src/api.ts` for authenticated requests and `frontend/src/GuestDocuments.tsx` for document management. `frontend/nginx.conf` proxies production API requests to the backend.

## Request and data flows

### Authenticated hotel request

```mermaid
sequenceDiagram
    actor Staff
    participant UI as React dashboard
    participant API as FastAPI
    participant Auth as JWT/role dependency
    participant DB as PostgreSQL

    Staff->>UI: Sign in
    UI->>API: POST /api/auth/token (OAuth2 form fields)
    API->>DB: Find active staff account
    API-->>UI: Short-lived bearer token
    UI->>API: Request with Authorization: Bearer ...
    API->>Auth: Verify signature, expiry, active user, and role
    Auth->>DB: Load staff account and assigned hotel
    API->>DB: Query using authorized hotel scope
    API-->>UI: Hotel-scoped response
```

The application has one hotel. Protected hotel operations derive scope from the authenticated account or the single configured hotel; client-provided hotel IDs never grant access to another hotel's data.

### Guest registration

```mermaid
sequenceDiagram
    actor Guest
    participant UI as Sign-in page
    participant API as FastAPI
    participant DB as PostgreSQL

    Guest->>UI: Choose Create account
    Guest->>UI: Submit name, email, phone, password
    UI->>API: POST /api/auth/register
    API->>API: Validate fields; fix role to guest and resolve the single hotel
    API->>DB: Create account, guest profile, and audit record
    API-->>UI: 201 Created
    UI-->>Guest: Return to sign-in with email populated
    Guest->>UI: Sign in
    UI->>API: POST /api/auth/token
    API-->>UI: Bearer token; guest portal loads
```

To register, open the sign-in page and choose **Create account**. Enter a name, email, phone number, and password (at least 12 characters), then submit. Registration creates an active Guest account associated server-side with the single configured hotel; public requests cannot assign Staff or Admin roles. After success, sign in with the registered email and password.

Public registration does not link an account to an existing guest profile, because the email address is not verified. If the hotel already has a guest profile with that email, registration returns `409`; ask an administrator to create/link that account. Email verification and verification-email delivery are not configured. Registration is unavailable until exactly one hotel is configured.

### Document upload and review

```mermaid
sequenceDiagram
    actor Staff
    participant UI as Guest Documents tab
    participant API as Document API
    participant Service as Document service
    participant Store as Private storage
    participant DB as PostgreSQL

    Staff->>UI: Select guest, category, file, optional expiry/reservation
    UI->>API: Multipart POST with bearer token
    API->>API: Authenticate, authorize role, derive hotel scope
    API->>Service: Validate guest and optional reservation belong to hotel
    Service->>Service: Enforce byte limit; check extension, MIME, and file signature
    Service->>Service: Encrypt optional document number
    Service->>Store: Save under random storage key
    Service->>DB: Insert GuestDocument and commit
    API-->>UI: Metadata only (no document number or public URL)
    Staff->>API: PATCH verify or reject
    API->>DB: Update status and append verification history in one transaction
```

Preview and download use separate authenticated endpoints. Each request resolves the document by both document ID and hotel ID, then streams the file with private/no-store and `nosniff` headers. Deletion checks role and the configured minimum retention period, removes the stored object, and soft-deletes the metadata row so verification history remains.

### Fish Audio hosted-agent flow

```mermaid
flowchart TD
    Client["Authenticated client"] --> Auth["JWT and derive hotel scope"]
    Auth --> Resolve["Resolve unique hotel Fish agent from PostgreSQL"]
    Resolve -->|agent missing| Error["HTTP 503 configuration error"]
    Resolve --> Session["POST /v1/agent/sessions with backend API key"]
    Session --> Token["Return short-lived LiveKit session token"]
    Token --> SDK["@fishaudio/agent-client"]
    SDK --> Hosted["Fish Audio hosted conversation, ASR and TTS"]

    Booking["POST /api/reservations"] --> BookingService["Reservation service"]
    BookingService --> Availability["Check hotel inventory and dates"]
    Availability --> DB[("Persisted reservation")]
```

Fish Audio runs the conversation; the application does not make separate LLM requests. The configured hotel's agent ID and execution mode are stored in PostgreSQL, and sessions are created only from an authenticated account's hotel scope. Configure the published agent with only this hotel's Fish Audio knowledge base. The legacy `knowledge_documents` table remains available to hotel operations but is not automatically copied into Fish Audio. Browser sessions are associated with local call-history records, and Fish session history is synced when a session ends. Reservation creation remains handled by the deterministic reservation service. The integration follows Fish Audio's [Voice Agents API quickstart](https://docs.fish.audio/agents/quickstart), [browser SDK guide](https://docs.fish.audio/agents/deploy/web-sdk), and [conversation history API](https://docs.fish.audio/agents/monitor/conversation-history).

### Voice and telephony flow

```mermaid
flowchart LR
    Browser["Authenticated browser"] --> API["FastAPI creates hosted session"]
    API --> Agent["Fish Audio published agent"]
    Browser --> SDK["@fishaudio/agent-client over WebRTC"]
    SDK <--> Agent
    Phone["Guest phone"] --> Twilio["Twilio inbound DID"]
    Twilio --> Hook["Signed webhook; resolve hotel by validated To"]
    Hook --> Dial["Forward to that hotel's Fish-bound number"]
    Dial --> Agent
```

Twilio's signed `To` value is the only phone-routing selector; caller-supplied hotel IDs are never accepted. Bind the single hotel's inbound Twilio number to its published Fish Audio agent and Fish Audio phone number. The API key stays on the backend; browser clients receive only Fish Audio's short-lived session token.

## Data model

```mermaid
erDiagram
    HOTEL ||--o{ GUEST : has
    HOTEL ||--o{ ROOM : contains
    HOTEL ||--o{ RESERVATION : owns
    HOTEL ||--o{ CALL : records
    HOTEL ||--o{ ESCALATION : tracks
    HOTEL ||--o{ KNOWLEDGE_DOCUMENT : configures
    HOTEL ||--o{ STAFF_USER : assigns
    GUEST ||--o{ RESERVATION : books
    ROOM ||--o{ RESERVATION : allocated_to
    GUEST ||--o{ GUEST_DOCUMENT : owns
    RESERVATION o|--o{ GUEST_DOCUMENT : optionally_attached
    STAFF_USER ||--o{ GUEST_DOCUMENT : uploads
    STAFF_USER o|--o{ GUEST_DOCUMENT : verifies
    GUEST_DOCUMENT ||--o{ DOCUMENT_VERIFICATION_HISTORY : records
    STAFF_USER ||--o{ DOCUMENT_VERIFICATION_HISTORY : acts
    CALL ||--o{ TRANSCRIPT : contains
    CALL o|--o{ ESCALATION : may_create
```

`GuestDocument` includes the hotel and guest IDs, optional reservation ID, category, original filename, random storage key, MIME type, byte size, encrypted document number, expiry date, verification status/notes, uploader/verifier/assigned-reviewer IDs, timestamps, and soft-delete timestamp. `DocumentVerificationHistory` stores each decision, actor, notes, and time. `DocumentReviewAssignmentHistory` records reviewer assignments and unassignments.

## Technology stack and repository layout

### Stack

- Python 3.12, FastAPI, Pydantic 2, SQLAlchemy 2, Alembic, Pytest
- PostgreSQL for durable state; Redis for production rate limits
- React, TypeScript, Vite, Lucide icons
- Fish Audio Voice Agents API and official `@fishaudio/agent-client` browser SDK
- Fish Audio REST ASR/TTS
- Private local document files by default; optional S3 object storage
- Docker Compose, Nginx, and a PostgreSQL backup service

### Repository layout

```text
voice-ai-hospitality/
├── backend/
│   ├── app/
│   │   ├── api/                 # HTTP routes, auth, guest document API
│   │   ├── services/            # reservations, AI providers, documents, storage
│   │   ├── telephony/           # signed inbound forwarding and provider callbacks
│   │   ├── models.py            # SQLAlchemy models
│   │   ├── schemas.py           # Pydantic request/response contracts
│   │   ├── security.py          # JWT, password hashing, role and tenant helpers
│   │   ├── config.py            # environment configuration and production guards
│   │   └── cli.py               # staff-account provisioning
│   ├── migrations/              # Alembic environment and revisions
│   ├── scripts/                 # PostgreSQL backup loop and backup image
│   ├── tests/
│   ├── Dockerfile
│   └── requirements.txt
├── frontend/
│   ├── src/                     # React dashboard and API client
│   ├── Dockerfile               # Vite development server
│   ├── Dockerfile.prod          # build stage + Nginx runtime
│   └── nginx.conf
├── docs/
│   ├── ARCHITECTURE.md
│   └── TEST_PLAN.md
├── docker-compose.yml           # local development
└── docker-compose.production.yml
```

## Quick start

### Local backend (Windows PowerShell)

From the repository root:

```powershell
Set-Location .\backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item ..\.env.example .env
$env:DATABASE_URL = "sqlite:///./voiceai.db"
alembic upgrade head
python -m app.cli create-hotel --name "Harbor Hotel" --timezone "Asia/Kolkata"
python -m app.cli create-user --username operator --role admin
uvicorn app.main:app --reload
```

Supply the hotel name and timezone to the hotel bootstrap command. The CLI prompts for account passwords (minimum 12 characters). Provision the one hotel before guest registration. Admin and Staff accounts are created through the CLI or the authenticated Admin-only user-management workflow.

The local Vite server proxies `/api` to `http://localhost:8000`. In another PowerShell window:

```powershell
Set-Location .\frontend
npm ci
npm run dev
```

Set Fish Audio variables in the project-root `.env` or `backend/.env` (or the process environment) for the hosted agent, ASR/TTS routes, and phone routing. Configure the hotel's published Fish Audio agent through `PUT /api/hotel/voice-agent`. Restart the backend after changing environment settings. Missing credentials/configuration return explicit errors; the app never fabricates AI responses.

### Full development stack with Docker

Copy the development environment template and run Compose from the repository root:

```powershell
Copy-Item .env.example .env
docker-compose up --build
```

This starts PostgreSQL, Redis, the backend, and the Vite frontend. The backend container first runs a read-only database connection preflight, then `alembic upgrade head`, and then FastAPI. Development documents live in a named private volume mounted only by the backend.

### Bootstrap the hotel and accounts

1. Migrate the database.
2. Create the one hotel with `python -m app.cli create-hotel --name "Harbor Hotel" --timezone "Asia/Kolkata"` or the one-time `POST /api/hotels` setup route.
3. Create Admin and Staff accounts through the CLI, for example:

```powershell
python -m app.cli create-user --username operator --role admin
python -m app.cli create-user --username frontdesk --role staff
```

An Admin can create and manage Staff accounts and grant document-review permission; Staff reviewers must also be assigned review tasks. There is no seeded hotel or initial password. Room inventory is modeled and queried but must be loaded from a controlled database import or external hotel/PMS integration; room CRUD/PMS synchronization is not included.

## Environment configuration

Configuration comes from process environment variables and the project-root `/.env` or `backend/.env` file. Both files are loaded when present; values in `backend/.env` override values in the project-root `.env`, and process environment variables override both. This lets local backend commands load the project-root file regardless of whether the command runs from the repository root or the backend directory. Docker Compose passes the project-root `.env` to the backend container. `.env.example` is for development. `.env.production.example` is a template only: replace placeholders and supply secrets from a secret manager before starting production.

For a Windows-host backend, set `DB_HOST=localhost`; Docker Compose overrides this with the service name `db` inside the backend container. Keep `POSTGRES_USER`, `POSTGRES_DB`, and the raw `POSTGRES_PASSWORD` identical for the database and backend. The backend constructs and safely escapes the SQLAlchemy URL from those values. If you set `DATABASE_URL` explicitly, URL-encode reserved password characters (for example, `@` as `%40`) and keep its user/database/password consistent with the corresponding PostgreSQL settings. In a Compose `.env` file, quote passwords containing `$` with single quotes so Compose treats them literally.

Docker runs `python -m app.database` before migrations. It reports only the database driver, host, port, database name, and safe error type/code—not credentials. `/ready` executes the same `SELECT 1` database check (and checks Redis in production). PostgreSQL's `POSTGRES_PASSWORD` initializes a new data volume only; changing it does not change the password stored in an existing volume. To avoid data loss, update the existing database role's password deliberately or restore the matching configuration; never delete the volume to resolve an authentication error.

### Application and security settings

| Variable | Description |
| --- | --- |
| `APP_NAME` | FastAPI service title |
| `ENVIRONMENT` | `development` or `production`; production enforces a strong JWT secret and explicit HTTPS CORS origins |
| `SECRET_KEY` | JWT signing key; production requires at least 32 non-placeholder characters |
| `JWT_EXPIRATION_MINUTES` | Bearer token lifetime |
| `CORS_ORIGINS` | Comma-separated allowed browser origins; production accepts explicit HTTPS origins only |
| `API_RATE_LIMIT_PER_MINUTE` | Requests per client per minute |
| `REDIS_URL` | Redis URL; production uses Redis for shared rate limiting and readiness |

### Database and operations

| Variable | Description |
| --- | --- |
| `DATABASE_URL` | Optional explicit SQLAlchemy URL. URL-encode reserved characters in URL credentials; otherwise leave blank and configure the fields below. |
| `DB_HOST` | PostgreSQL host for the Windows-host backend (`localhost`) or Docker backend (`db`) |
| `DB_PORT` | PostgreSQL port; default `5432` |
| `POSTGRES_DB` | PostgreSQL database name; Compose default `voiceai` |
| `POSTGRES_USER` | PostgreSQL username; Compose default `voiceai` |
| `POSTGRES_PASSWORD` | Raw PostgreSQL password shared by the database and backend; URL escaping is handled when the backend builds its SQLAlchemy URL |
| `POSTGRES_HOST_PORT` | Optional Windows-host port published by development Compose; default `5432` |
| `PUBLIC_BASE_URL` | Public HTTPS origin used for Twilio callback/signature validation |

### Fish Audio

| Variable | Description |
| --- | --- |
| `FISH_API_KEY` | Backend-only Fish Audio API key used for hosted-agent sessions, publishing, ASR, and TTS |
| `FISH_AGENT_ID` | Published Fish Audio agent ID used as the hotel's hosted conversation engine |
| `FISH_AGENT_MODE` | Execution mode, `pipeline` (default) or `realtime`; the published Fish agent must match it |
| `FISH_AGENT_TIMEOUT_SECONDS` | Fish Audio hosted-agent API timeout in seconds (default: `30`) |
| `FISH_ASR_MODEL` | Fish Audio ASR model, default `transcribe-2-pro` |
| `FISH_TTS_MODEL` | Fish Audio TTS model, default `s3-pro` |
| `FISH_VOICE_ID` | Optional Fish Audio voice/reference ID |
| `FISH_PHONE_NUMBER` | Fish phone number bound to the published agent before enabling Twilio forwarding |
| `TWILIO_PHONE_NUMBER` | The hotel's inbound Twilio number |

The hotel's configuration stores its `fish_agent_id`, `execution_mode`, ASR/TTS model and voice, Twilio inbound number, and Fish Audio `fish_phone_number_id`. `PUT /api/hotel/voice-agent` is restricted to Admin. The backend verifies the Fish phone ID is active and bound to that agent, then publishes the selected mode and ASR/TTS/voice configuration. Pipeline uses the published agent's conversation engine and ASR/TTS; Realtime uses Fish Audio's `realtime-1-mini` and does not use the agent knowledge base. Use Pipeline for hotel knowledge retrieval and attach only the hotel's documents to the published agent.

### Guest document storage

| Variable | Description |
| --- | --- |
| `MAX_DOCUMENT_SIZE_BYTES` | Maximum accepted document size; default 10 MiB |
| `DOCUMENT_STORAGE_BACKEND` | `local` by default; select `s3` to use the optional S3 backend |
| `DOCUMENT_STORAGE_PATH` | Local private-storage directory, relative to `backend/`; defaults to `backend/storage/documents` |
| `DOCUMENT_S3_BUCKET` | Required only when `DOCUMENT_STORAGE_BACKEND=s3`; private S3 bucket name |
| `DOCUMENT_S3_REGION` | AWS region when using S3 |
| `DOCUMENT_ENCRYPTION_KEY` | Optional dedicated secret for Fernet-encrypted document numbers; if blank, the JWT secret is used |
| `DOCUMENT_MIN_RETENTION_DAYS` | Minimum document age required before an administrator can delete it; `0` allows immediate authorized deletion |
| `USER_MIN_RETENTION_DAYS` | Minimum account age before it can be archived; archival deactivates login and retains user-linked history |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN` | Optional standard AWS SDK credentials; prefer workload IAM roles |

Local files are stored beneath `backend/storage/documents` (or `DOCUMENT_STORAGE_PATH`) with random names and private filesystem permissions where supported. The local adapter validates storage keys, rejects path traversal, enforces `MAX_DOCUMENT_SIZE_BYTES`, and does not create an AWS client. The Docker Compose development and production configurations mount persistent storage at `/app/storage/documents`.

S3 is an optional adapter selected with `DOCUMENT_STORAGE_BACKEND=s3`; only then is `DOCUMENT_S3_BUCKET` required and the AWS SDK/client used. S3 objects are written with server-side encryption. Configure S3 Block Public Access, least-privilege bucket/prefix access, lifecycle policy, object-version cleanup, audit logging, and backup/restore independently. Never configure an S3 public URL or expose the local document directory through Nginx.

### Twilio-compatible webhook

| Variable | Description |
| --- | --- |
| `TWILIO_AUTH_TOKEN` | Required to validate `X-Twilio-Signature`; missing token disables the webhook with HTTP 503 |
| `TWILIO_ACCOUNT_SID` | Provider account identifier; reserved for provider configuration |
| `TWILIO_PHONE_NUMBER` | Provider phone number; reserved for provider configuration |
| `PUBLIC_BASE_URL` | Exact externally visible HTTPS origin used to compute the signed callback URL |

The webhook uses the configured public origin plus request path/query for signature checking. A reverse proxy must preserve the intended host/callback path and forward client IP information safely.

## Authentication, tenancy, and roles

### Sign-in

`POST /api/auth/token` uses OAuth2 form encoding (`username`, `password`) and returns a short-lived bearer JWT. Staff can log in with their provisioned username; guests can use their email address. Guests can self-register without a hotel identifier; the backend associates the account with the single configured hotel. Public registration always assigns Guest and rejects role or hotel assignment fields. Passwords are PBKDF2-hashed; tokens are validated against the active account row on each protected request.

```powershell
curl.exe -X POST http://localhost:8000/api/auth/token `
  -H "Content-Type: application/x-www-form-urlencoded" `
  --data-urlencode "username=operator" `
  --data-urlencode "password=YOUR_PASSWORD"
```

Use the returned access token:

```text
Authorization: Bearer <access_token>
```

`GET /api/auth/me` returns the current user and assigned hotel. Admin and Staff accounts are assigned to the single hotel. Hotel-scoped operations do not allow callers to select a different hotel.

### Roles and permissions

| Capability | Admin | Staff | Guest |
| --- | :---: | :---: | :---: |
| Manage hotel operations and user accounts | Yes | No | No |
| Update hotel profile and Fish Audio configuration | Yes | No | No |
| Upload documents | Yes | Yes | Own documents |
| Read/preview/download documents | Yes | Uploaded or assigned documents | Own documents |
| Assign document review tasks | Yes | No | No |
| Verify/reject documents | Yes | With permission and assignment | No |
| Create guest service/callback requests | No | No | Own account |
| Review/update service requests and callbacks | Yes | Yes | No |
| View customer call/request history | No | No | Own account |

Roles are enforced by backend dependencies and user-scoped queries, not only by frontend navigation. Admins can review documents; Staff require the `can_review_documents` permission and an explicit assignment to each document, and can only access documents they uploaded or that are assigned to them. Guests can upload and view their own documents but cannot edit, delete, assign, or approve/reject them. Only Admin can create or assign Staff/Admin accounts; public registration cannot elevate roles. Deleting a user archives/deactivates the account and keeps its referenced history; it does not hard-delete records. Dashboard API routes require a bearer token except guest registration and `/api/auth/token`. Telephony webhooks use provider signatures rather than dashboard JWTs. `/health` and `/ready` are operational probes.

## API reference

OpenAPI/Swagger is available at `http://localhost:8000/docs` in development. Protected routes require `Authorization: Bearer <token>`. The hotel is resolved from authenticated account scope or the one-time hotel bootstrap; clients cannot select hotel scope.

### Authentication and hotel setup

| Method | Route | Description |
| --- | --- | --- |
| `POST` | `/api/auth/register` | Public Guest registration; body: `full_name`, `email`, `phone`, `password`; hotel and role are resolved/fixed server-side |
| `POST` | `/api/auth/token` | OAuth2 form login; returns bearer token |
| `GET` | `/api/auth/me` | Current account, role, and assigned hotel |
| `POST` | `/api/hotels` | One-time initial hotel setup; a second hotel is rejected |
| `GET` | `/api/hotel` | Current hotel details |
| `PATCH` | `/api/hotel` | Update hotel details (Admin only) |

Admin and Staff accounts are provisioned using the CLI or Admin-only User Management; public registration cannot create either role. A public registration that matches an existing guest profile is rejected rather than linking that profile without verification; an Admin must create/link such an account.

### User management and administration

| Method | Route | Description |
| --- | --- | --- |
| `GET` | `/api/users` | Admin search/filter by `role`, `active`, `search`; `offset` and `limit` (max 100) |
| `POST` | `/api/users` | Admin creates Guest, Staff, or Admin with `full_name`, `email`, `phone`, `password`, `role`, optional `is_active`, and Staff-only `can_review_documents` |
| `PATCH` | `/api/users/{user_id}` | Admin updates profile, password, role, active status, or Staff document-review permission |
| `DELETE` | `/api/users/{user_id}` | Archive/deactivate account; enforces `USER_MIN_RETENTION_DAYS` |
| `GET` | `/api/users/{user_id}/activity` | View sign-in and account-management audit events |
| `GET` | `/api/admin/system-summary` | Hotel operations summary (Admin only) |

The only account roles are `admin`, `staff`, and `guest`. Account email is unique; email and password values are never returned. Account deletion is a soft archive to preserve references and history.

### Operations

| Method | Route | Description |
| --- | --- | --- |
| `GET` | `/api/dashboard/summary` | Hotel-scoped counts for today's calls, reservations, guests, open escalations, requests, and callbacks |
| `POST` | `/api/guests` | Create a guest profile in the authorized hotel |
| `GET` | `/api/guests` | List guest profiles for the authorized hotel |
| `GET` | `/api/rooms/availability` | Query with `check_in`, `check_out`, optional `room_type`, `guests_count`, and `hotel_id` |
| `POST` | `/api/reservations` | Persist a reservation after guest and inventory validation |
| `GET` | `/api/reservations` | List reservations for the authorized hotel |
| `GET` | `/api/calls` | List the latest 100 call records for the authorized hotel |
| `POST` | `/api/escalations` | Create a hotel-scoped staff escalation |
| `GET` | `/api/escalations` | List hotel-scoped escalations |
| `PATCH` | `/api/escalations/{escalation_id}` | Change status to `open`, `in_progress`, or `resolved` |
| `POST` | `/api/knowledge` | Add a hotel knowledge document |
| `GET` | `/api/knowledge` | List hotel knowledge documents |
| `GET` | `/api/hotel/voice-agent` | Read this hotel's Fish Audio configuration |
| `PUT` | `/api/hotel/voice-agent` | Configure and publish this hotel's unique Fish agent and verified phone binding |
| `POST` | `/api/voice/session` | Create a hosted Fish Audio session for this hotel's authenticated staff |
| `POST` | `/api/voice/sessions/{session_id}/complete` | Persist the owned Fish session's final status and transcript |

The AI Playground sends text turns through the Fish Audio agent-client session. Configure each published agent with only its hotel's knowledge base in Fish Audio; the local `knowledge_documents` table is not automatically synchronized. The agent does not create reservations. Use the reservation endpoint and the reservation service for persisted bookings.

### Customer portal

Every customer endpoint derives the guest ID and property from the authenticated account. Customer-supplied property IDs are never trusted for access control.

| Method | Route | Description |
| --- | --- | --- |
| `GET` | `/api/customer/property` | Assigned property profile, images, location/contact, services, facilities, room categories, and times |
| `PATCH` | `/api/customer/profile` | Update own full name and phone |
| `POST` | `/api/customer/requests` | Multipart request form with category, title, description, optional room/time/file |
| `GET` | `/api/customer/requests` | List only the authenticated user's requests, status and history |
| `GET` | `/api/customer/requests/{request_id}` | Read an owned request |
| `POST` | `/api/customer/requests/{request_id}/cancel` | Cancel an owned request before work starts |
| `GET` | `/api/customer/requests/{request_id}/attachment` | Authenticated download for an owned request |
| `POST` | `/api/customer/callback-requests` | Request a callback; phone is taken from the account profile |
| `GET` | `/api/customer/callback-requests` | List own callback submissions |
| `GET` | `/api/customer/calls` | List only calls associated with the authenticated user |
| `GET` | `/api/customer/calls/{call_id}/transcript` | Read an owned call transcript |
| `GET` | `/api/customer/voice/availability` | Fish Audio key, hotel agent and execution-mode readiness |
| `POST` | `/api/customer/voice/session` | Create a hosted Fish Audio session for the authenticated guest's hotel |
| `POST` | `/api/customer/voice/sessions/{session_id}/complete` | Persist the guest's own Fish session status and transcript |
| `POST` | `/api/customer/voice/synthesize` | Return a synthesized MP3 response from Fish Audio |

Guest service request categories are `housekeeping`, `maintenance`, `room_service`, `food_beverages`, `laundry`, `transportation`, `general_enquiry`, `complaint`, and `other`. Request statuses are `submitted`, `acknowledged`, `in_progress`, `waiting_for_guest`, `resolved`, and `cancelled`. Every transition is recorded in `request_history`. Optional request attachments currently accept the same PDF/JPEG/PNG/WEBP signature-validated formats and size limit as guest documents.

### Property staff request inbox

| Method | Route | Description |
| --- | --- | --- |
| `GET` | `/api/property-staff` | Active Admin/Staff accounts for the hotel |
| `GET` | `/api/service-requests` | List requests for the authenticated staff property |
| `GET` | `/api/service-requests/{request_id}` | Read a property-scoped request and history |
| `PATCH` | `/api/service-requests/{request_id}` | Change status, append notes, or assign active property staff |
| `GET` | `/api/service-requests/{request_id}/attachment` | Authenticated property-staff download |
| `GET` | `/api/callback-requests` | Property-scoped callback inbox |
| `PATCH` | `/api/callback-requests/{callback_id}` | Update callback status |

### Voice, webhooks, and health

| Method | Route | Description |
| --- | --- | --- |
| `GET` | `/api/hotel/voice-agent` | Read the hotel's Fish Audio configuration (Admin) |
| `PUT` | `/api/hotel/voice-agent` | Set and publish a unique Fish Audio agent, mode, voice and phone routing |
| `POST` | `/api/voice/session` | Create a hosted Fish Audio session for the configured hotel |
| `POST` | `/api/voice/transcribe` | Multipart audio upload to Fish Audio ASR |
| `POST` | `/api/voice/synthesize` | JSON `{ "text": "..." }` to Fish Audio TTS; returns MP3 |
| `/api/customer/voice/*` | | Authenticated customer voice-turn endpoints listed above |
| `POST` | `/api/telephony/incoming` | Validate Twilio signature and forward to the Fish phone mapped to the signed `To` number |
| `POST` | `/api/telephony/dial-completed` | Validate Twilio callback and update the matching hotel's call status and duration |
| `POST` | `/api/telephony/gather` | Signature-validated legacy fallback message |
| `GET` | `/health` | Process liveness |
| `GET` | `/ready` | Database readiness; database plus Redis in production |

### Common error responses

| Status | Meaning |
| --- | --- |
| `401` | Missing, invalid, or expired bearer token; invalid login |
| `403` | Authenticated role is not allowed, or webhook signature is invalid |
| `404` | Resource does not exist in the authenticated hotel scope |
| `409` | Reservation/request transition conflict, duplicate account, or user/document retention policy prevents deletion |
| `413` | Document, request attachment, or voice upload exceeds configured size |
| `415` | Unsupported extension, signature, or MIME mismatch |
| `422` | Invalid request or unsupported document category/status |
| `502` | Configured upstream AI provider request failed |
| `503` | Provider credentials or production rate-limit dependency is not configured/available |

## Guest Document Management

Each guest can have multiple documents, optionally associated with that guest's reservation. Supported categories are:

| API value | Display name |
| --- | --- |
| `aadhaar_card` | Aadhaar Card |
| `passport` | Passport |
| `driving_licence` | Driving Licence |
| `pan_card` | PAN Card |
| `visa` | Visa |
| `booking_confirmation` | Booking Confirmation |
| `payment_receipt` | Payment Receipt |
| `other` | Other |

Accepted formats are PDF, JPG/JPEG, PNG, and WEBP. The backend reads at most the configured byte limit plus one byte, validates the filename extension, the declared MIME type, and the corresponding file signature, then stores content under a random key.

### Document endpoints

All endpoints below are authenticated and hotel-scoped.

Staff upload and manage documents under `/api/guests/{guest_id}/documents`. Signed-in guest accounts use `/api/customer/documents`, which resolves their linked guest profile on the server; they cannot supply another guest ID. Admins can review documents. Staff must have `can_review_documents=true` and be assigned to a document before they can access it for review. Admins assign an active, review-enabled Staff member with the assignment route below. Guests may only access their own linked documents.

| Method | Route | Description |
| --- | --- | --- |
| `POST` | `/api/guests/{guest_id}/documents` | Multipart upload: `file`, `document_type`, optional `reservation_id`, `expiry_date`, `document_number` |
| `GET` | `/api/guests/{guest_id}/documents` | Paginated list; `offset` (default 0), `limit` (1–100, default 50), `category`, `verification_status`, `search` |
| `POST` | `/api/customer/documents` | Customer multipart upload to the authenticated user's own guest profile |
| `GET` | `/api/customer/documents` | List documents for the authenticated user's own guest profile |
| `GET` | `/api/documents/{document_id}` | Document metadata and verification history |
| `GET` | `/api/documents/{document_id}/preview` | Authenticated inline file preview |
| `GET` | `/api/documents/{document_id}/download` | Authenticated file download |
| `PATCH` | `/api/documents/{document_id}` | Update category, expiry date, or encrypted document number |
| `PATCH` | `/api/documents/{document_id}/assign` | Admin-only assignment; JSON `{ "reviewer_id": 12 }` assigns Staff, `null` unassigns |
| `PATCH` | `/api/documents/{document_id}/verify` | Admin or assigned, review-enabled Staff sets status to verified; optional JSON `{ "notes": "..." }` |
| `PATCH` | `/api/documents/{document_id}/reject` | Admin or assigned, review-enabled Staff sets status to rejected; JSON `{ "notes": "reason" }` with a required non-empty reason |
| `DELETE` | `/api/documents/{document_id}` | Remove stored file and soft-delete metadata, subject to role/retention policy |

Verification decisions update the document and append a history entry in the same SQLAlchemy transaction. Assignment changes append assignment history. `document_number` is Fernet-encrypted at rest, omitted from API responses, and is not written to application logs. The frontend provides upload progress, drag/drop, filters, preview, download, metadata editing, assignment, status actions, and empty/error states.

No public or permanent file URLs are returned. Preview/download stream through the authenticated API with `Cache-Control: private, no-store` and `X-Content-Type-Options: nosniff`.

## Database migrations

Application startup does not call `Base.metadata.create_all()`. Alembic is the production schema mechanism.

### New database

```powershell
Set-Location .\backend
alembic upgrade head
alembic current
```

The revisions are:

1. `20261229_0001` — baseline hotel operations schema.
2. `20261229_0002` — staff authentication, guest documents, and verification history.
3. `20261229_0003` — customer account fields, property profiles, user activity, service requests/history, callback requests, and customer-linked calls.
4. `20261229_0004` — document review permissions, reviewer assignment, and assignment history. Legacy reviewer accounts are preserved as inactive Staff with document-review permission and must be explicitly activated and assigned by an Admin before review.
5. `20261230_0005` — Fish Audio agent configuration and verified phone routing.
6. `20261230_0006` — the single-hotel Guest/Staff/Admin role constraint, legacy-role mapping, and assignment of unassigned users when exactly one hotel exists.

### Existing database from the pre-Alembic starter

Back up the database first. Verify that the original hotel tables exist, then mark the legacy schema as the baseline and apply the additive account/document/portal revisions:

```powershell
Set-Location .\backend
alembic stamp 20261229_0001
alembic upgrade head
```

Do not stamp an empty or unrelated database. Do not run the baseline migration against an existing schema that already has those tables.

## Testing

Install backend dependencies and run the complete suite:

```powershell
Set-Location .\backend
pip install -r requirements.txt
python -m pytest -q
```

The tests cover reservations, explicit missing-provider configuration, document upload and content validation, size limits, preview/download authorization, verification and rejection history, metadata changes, retention/deletion, guest/reservation relationships, authentication, admin user creation and role restrictions, customer property scoping, request creation and history, callback creation, call/transcript ownership, configured/unconfigured voice turns, hotel isolation, signed Twilio webhooks, and Alembic schema creation.

Build/type-check the frontend:

```powershell
Set-Location .\frontend
npm ci
npm run build
```

See [docs/TEST_PLAN.md](./docs/TEST_PLAN.md) for the additional production integration and voice-quality test plan.

## Docker deployment

### Development Compose

```powershell
Copy-Item .env.example .env
docker-compose up --build
```

Services:

| Service | Purpose | Published locally |
| --- | --- | --- |
| `db` | PostgreSQL with persistent development volume | `5432` |
| `redis` | Rate-limit/session dependency | `6379` |
| `backend` | Alembic migration + FastAPI | `8000` |
| `frontend` | Vite development server | `5173` |

Development credentials in `.env.example` are placeholders for local use only; never reuse them in production.

### Production Compose

1. Copy `.env.production.example` to `.env.production`.
2. Replace all placeholder values. Set a unique JWT secret and PostgreSQL password, trusted HTTPS origin, storage backend, and provider credentials for features you intend to enable. The backend builds its PostgreSQL URL from `DB_HOST`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, and `POSTGRES_DB`; leave `DATABASE_URL` blank unless intentionally overriding those values.
3. The production template selects S3. If retaining that setting, configure the bucket/region, S3 Block Public Access, encryption, lifecycle/retention, and least-privilege IAM/workload identity. To use local files, select `DOCUMENT_STORAGE_BACKEND=local` and retain the persistent `document_storage` volume.
4. Start the stack:

```powershell
docker-compose --env-file .env.production -f docker-compose.production.yml up --build -d
```

5. Provision the single hotel and an Admin interactively:

```powershell
docker-compose --env-file .env.production -f docker-compose.production.yml exec backend `
  python -m app.cli create-hotel --name "Harbor Hotel" --timezone "Asia/Kolkata"
docker-compose --env-file .env.production -f docker-compose.production.yml exec backend `
  python -m app.cli create-user --username operator --role admin
```

6. Put a TLS-terminating reverse proxy in front of Nginx. Nginx is published only on `127.0.0.1:8080`; PostgreSQL, Redis, and the backend have no published ports.
7. Verify `/health`, `/ready`, login, document upload/preview/download, the selected storage backend's access controls, backup creation, and a restore rehearsal before onboarding guests.

Production Compose includes persistent PostgreSQL and Redis volumes, Redis-backed rate limiting, an Nginx static frontend, a persistent document volume for local storage (or S3 when selected), and a backup service that writes daily PostgreSQL custom-format dumps to a persistent volume and prunes local dumps older than approximately 14 days. The backup service receives only the PostgreSQL password. Copy backups off-host and test restores; a local Docker volume is not disaster recovery.

### Backup operations

List the current backup files:

```powershell
docker-compose --env-file .env.production -f docker-compose.production.yml exec backup ls -lh /backups
```

Copy the backup directory off the host:

```powershell
docker-compose --env-file .env.production -f docker-compose.production.yml cp backup:/backups .\backups
```

Store exported backups securely and test `pg_restore` against an isolated database before relying on the backup process.

## Operations and security checklist

- [ ] Use HTTPS, a secret manager, strong unique secrets, and a restrictive CORS allow-list.
- [ ] Keep PostgreSQL, Redis, backend, local storage, and backups off the public network.
- [ ] Run Alembic as a controlled pre-deployment step; back up before schema changes.
- [ ] For local document storage, retain the persistent `document_storage` volume (or an equivalent protected disk) and include it in backup/restore procedures. If using S3 instead, use a private bucket, Block Public Access, least-privilege IAM, encryption, lifecycle rules, and access audit logs.
- [ ] Back up `DOCUMENT_ENCRYPTION_KEY` securely if configured; losing it makes encrypted document numbers unrecoverable. If unset, the JWT `SECRET_KEY` is also used for document-number encryption.
- [ ] Define document retention, consent, access review, incident response, and jurisdiction-specific handling for identity documents.
- [ ] Confirm Redis rate-limit behavior, health checks, PostgreSQL backups, off-host copies, and restore procedures.
- [ ] Configure a trusted HTTPS public URL and validate provider signatures before enabling webhooks.
- [ ] Add monitoring/alerting and review structured logs; application logs do not include document bodies or document numbers.
- [ ] Connect a hotel PMS/channel manager for authoritative rates/inventory before accepting production reservations.
- [ ] Implement and test the selected provider's duplex audio stream and live call transfer before advertising production phone voice service.

## Known limitations and external integrations

These areas are intentionally not represented as completed:

1. **Telephony history:** Inbound Twilio calls are forwarded to the verified Fish Audio number for their hotel and local call status/duration are recorded. Phone transcripts remain in Fish Audio; raw media bridging and live transfer are not implemented by this application. Fish Audio recording is enabled by default, so review recording settings and caller notice/consent requirements before launch.
2. **Hotel PMS/channel manager:** No external inventory, rate, booking, or guest-profile synchronization is implemented. Room rows must be provisioned through a controlled import/database process; only availability and reservation endpoints are included.
3. **Provider credentials:** Fish Audio requests require a backend API key, a published agent, and Fish-side phone bindings for telephony. Missing credentials produce explicit HTTP errors; live provider behavior is covered by mocked API tests, not live account tests.
4. **Voice agent configuration:** The published Fish Audio agent must use only this hotel's knowledge base. Realtime mode is available but does not use Fish agent knowledge-base documents; use Pipeline mode when the agent needs that knowledge.
5. **Notifications:** Service requests and callback submissions appear in the authenticated property inbox and dashboard count. Email, SMS, and push delivery require a separately configured notification provider.
6. **Global configuration:** Secrets and provider settings remain environment/secret-manager managed. There is no web UI or database-backed editor for global secrets/configuration.
7. **Production object storage:** Configure the AWS account, private bucket, region, IAM/workload credentials, bucket policy, and lifecycle/backup rules. The local test suite does not validate a live AWS account.
8. **Production infrastructure:** Compose syntax/configuration is validated, but an actual deployment, container image build, external TLS proxy, off-host backup, and database restore rehearsal must be performed in the target environment.
9. **Hotel/room administration:** One-time hotel setup, hotel-profile management, and account management are included. Creating a second hotel is rejected. A general room CRUD/PMS integration and staff self-service account-management UI are not included. Hotel images must be supplied as configured image URLs; image upload/hosting is not included.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Database authentication fails | Check the sanitized startup target, then ensure `POSTGRES_PASSWORD` matches the password stored for `POSTGRES_USER` in the existing volume. Changing the Compose environment variable alone does not change an initialized PostgreSQL role password. |
| Backend cannot connect from Windows | Set `DB_HOST=localhost` and use the published PostgreSQL port; inside Compose the backend uses `DB_HOST=db` automatically. |
| `alembic upgrade head` cannot connect | Run `python -m app.database` from `backend/` to test connectivity before applying migrations; verify the target host, database, and credentials without deleting the database volume. |
| Login fails | Confirm the database is migrated, the account was created with `app.cli`, and the account is active |
| Guest registration returns `503` | Confirm exactly one hotel has been configured |
| Guest Documents list is empty | Confirm the hotel has guest profiles and the selected guest/filter is correct |
| Upload returns `413` | Increase `MAX_DOCUMENT_SIZE_BYTES` and the reverse proxy upload limit only if policy allows |
| Upload returns `415` | Ensure the filename extension, browser MIME type, and actual file signature match a supported PDF/JPEG/PNG/WEBP format |
| Voice session returns `503` | Configure `FISH_API_KEY` and a published Fish Audio agent for the authenticated hotel |
| Fish Audio rejects a session request | Verify the backend API key has agent-session permission and that the hotel agent has been published |
| Production `/ready` is unhealthy | Check PostgreSQL, Redis, production environment variables, and logs for structured readiness errors |
| Twilio webhook returns `403`/`503` | Check `TWILIO_AUTH_TOKEN`, `PUBLIC_BASE_URL`, externally visible callback URL, and `X-Twilio-Signature` forwarding |
| Local document is missing | Check `DOCUMENT_STORAGE_PATH` (relative paths resolve from the backend directory) and confirm the storage volume is mounted and persistent |
| S3 upload/download fails | Confirm `DOCUMENT_STORAGE_BACKEND=s3`, then verify bucket/region, workload IAM permissions, server-side encryption policy, and private bucket access |

