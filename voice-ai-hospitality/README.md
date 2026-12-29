# Voice AI for Hospitality

A multi-tenant hotel operations dashboard and multilingual voice-assistant backend with staff administration and a customer-facing property portal. Existing reservation, hotel-knowledge, conversation-record, and escalation workflows are retained. Staff access is authenticated and hotel-scoped; guest service requests, callback requests, calls, and private documents are associated with the authenticated account and property.

The application does **not** create demo hotels, rooms, guests, or knowledge documents on startup. A newly migrated database contains schema only. Chat and voice endpoints do not substitute simulated responses when provider credentials are missing.

## Contents

- [Product scope](#product-scope)
- [Architecture](#architecture)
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

The dashboard provides hotel-scoped operational metrics, reservations, calls, escalations, an LLM-backed text playground, and guest-document workflows. The backend also exposes room-availability, reservation, knowledge, Fish Audio, and signed Twilio webhook endpoints.

| Area | Available now |
| --- | --- |
| Hotel staff access | JWT authentication, account roles, hotel-scoped API queries |
| Hotel bootstrap | Super Admin can create hotels; CLI provisions staff accounts |
| User management | Admin-created accounts, roles, property assignment, activation, archival, search, and account activity |
| Customer portal | Guest login, database-backed property information, profile, service requests, callbacks, and own call/request history |
| Reservations | Availability lookup and transactional reservation creation |
| Guest documents | Upload, validate, preview, download, metadata update, verify/reject, history, expiry, retention-aware delete |
| AI providers | OpenAI-compatible chat-completions adapter; Fish Audio REST ASR/TTS adapters and browser voice turns |
| Operations | Dashboard summary, calls, escalations, hotel knowledge |
| Telephony | Twilio signature validation and an inbound TwiML starter |
| Deployment | Alembic migrations, development Compose, production Compose, PostgreSQL backup loop |

The application starts with an empty database. Hotel, room, and guest data must be provisioned by staff, an import, or an external hotel system. No fake room inventory, service completion, or reservation confirmations are generated. Guest accounts are created by property administrators and linked to a hotel guest profile.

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
    API --> Voice["Voice provider adapters"]
    API --> Chat["Conversation orchestrator"]
    API --> Hooks["Signed Twilio webhook starter"]

    Auth --> DB[("PostgreSQL")]
    Ops --> DB
    Docs --> DB
    Chat --> DB
    Docs --> Store["Private storage adapter"]
    Store --> Local["Private local files (development)"]
    Store --> S3["Private S3 bucket (production)"]
    API --> Redis[("Redis: production rate limits")]
    Voice --> Fish["Fish Audio REST API"]
    Chat --> LLM["OpenAI-compatible chat-completions API"]
    Hooks --> Twilio["Twilio-compatible provider"]
    Migrations["Alembic"] --> DB
```

PostgreSQL stores application records; Redis provides shared rate limiting in production. Uploaded documents are stored outside the frontend's served files in development or in a configured private S3 bucket in production. The browser receives no public object URLs.

### Backend boundaries

| Module | Responsibility |
| --- | --- |
| `backend/app/api/routes.py` | Hotels, dashboard, guests, availability, reservations, calls, escalations, knowledge, chat, and voice HTTP endpoints |
| `backend/app/api/auth_routes.py` | Public guest registration/property listing, token login, and current-account endpoint |
| `backend/app/api/document_routes.py` | Document HTTP validation, role checks, hotel scoping, and response delivery |
| `backend/app/security.py` | Password hashing, JWT creation/validation, role dependencies, hotel scoping |
| `backend/app/services/document_service.py` | Upload validation, guest/reservation association, verification history, retention-aware deletion |
| `backend/app/services/document_storage.py` | Local/S3 private storage and encrypted document-number metadata |
| `backend/app/services/reservation_service.py` | Availability checks and reservation persistence |
| `backend/app/services/orchestrator.py` | Knowledge retrieval, LLM turn, call/transcript records, escalation |
| `backend/app/services/llm_service.py` | OpenAI-compatible chat-completions adapter; missing credentials raise a configuration error |
| `backend/app/services/fish_audio.py` | Fish Audio REST transcription and speech synthesis |
| `backend/app/telephony/twilio_webhook.py` | Twilio signature validation and limited TwiML webhook starter |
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

Hotel staff cannot select another hotel's data by changing a query or body `hotel_id`; those requests are rejected/not found. Super Admin accounts have no assigned hotel and must select an explicit hotel for hotel-scoped operations.

### Guest registration

```mermaid
sequenceDiagram
    actor Guest
    participant UI as Sign-in page
    participant API as FastAPI
    participant DB as PostgreSQL

    Guest->>UI: Choose Create account
    UI->>API: GET /api/auth/properties
    API->>DB: Read property IDs and names
    API-->>UI: Property choices
    Guest->>UI: Submit name, email, phone, property, password
    UI->>API: POST /api/auth/register
    API->>API: Validate fields; force role to guest
    API->>DB: Create account, guest profile, and audit record
    API-->>UI: 201 Created
    UI-->>Guest: Return to sign-in with email populated
    Guest->>UI: Sign in
    UI->>API: POST /api/auth/token
    API-->>UI: Bearer token; guest portal loads
```

To register, open the sign-in page and choose **Create account**. Select a property from the database-backed list, enter a name, email, phone number, and password (at least 12 characters), then submit. Registration creates an active guest account; it cannot assign staff or administrative roles. After success, sign in with the registered email and password. The guest is redirected to the customer portal for the selected property.

Public registration does not link an account to an existing guest profile, because the email address is not verified. If the selected property already has a guest profile with that email, registration returns `409`; ask a property administrator to create/link that account. Email verification and verification-email delivery are not configured. If no properties appear, a Super Admin must first add a property.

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

### Chat, reservation, and escalation flow

```mermaid
flowchart TD
    Request["POST /api/chat"] --> Auth["JWT and hotel scope"]
    Auth --> Retrieve["Retrieve matching hotel knowledge"]
    Retrieve --> Config["Configured LLM adapter"]
    Config -->|credentials missing| Error["HTTP 503 configuration error"]
    Config -->|provider error| ProviderError["HTTP 502 provider error"]
    Config -->|reply| Persist["Persist call and transcript"]
    Persist --> Sensitive{"Sensitive or human request?"}
    Sensitive -->|yes| Escalation["Create hotel-scoped escalation"]
    Sensitive -->|no| Response["Return assistant reply"]
    Escalation --> Response

    Booking["POST /api/reservations"] --> BookingService["Reservation service"]
    BookingService --> Availability["Check hotel inventory and dates"]
    Availability --> DB[("Persisted reservation")]
```

Reservation creation is handled by the deterministic reservation service, not by free-form LLM output. The chat orchestrator does not create reservations or connect to an inventory/PMS tool. The assistant prompt tells the model not to invent booking confirmations or hotel facts.

### Voice provider flow and current boundary

```mermaid
flowchart LR
    Client["Authenticated client"] --> ASRRoute["POST /api/voice/transcribe"]
    ASRRoute --> ASR["Fish Audio REST ASR"]
    TTSRoute["POST /api/voice/synthesize"] --> TTS["Fish Audio REST TTS"]
    TTS --> Audio["MP3 response"]

    Phone["Guest phone"] --> Provider["Telephony provider"]
    Provider --> Hook["Signed /api/telephony/incoming"]
    Hook --> TwiML["TwiML gather starter"]
    TwiML -. "full-duplex audio bridge and live transfer are not included" .-> Future["Provider-specific integration"]
```

The included phone webhook validates signatures but does not connect live call audio to ASR/LLM/TTS. The REST transcription and synthesis routes are provider adapters, not a complete phone media-stream gateway.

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

`GuestDocument` includes the hotel and guest IDs, optional reservation ID, category, original filename, random storage key, MIME type, byte size, encrypted document number, expiry date, verification status/notes, uploader/reviewer IDs, timestamps, and soft-delete timestamp. `DocumentVerificationHistory` stores each decision, actor, notes, and time.

## Technology stack and repository layout

### Stack

- Python 3.12, FastAPI, Pydantic 2, SQLAlchemy 2, Alembic, Pytest
- PostgreSQL for durable state; Redis for production rate limits
- React, TypeScript, Vite, Lucide icons
- Fish Audio REST ASR/TTS
- OpenAI-compatible chat-completions interface
- Private local document files in development; S3 object storage in production
- Docker Compose, Nginx, and a PostgreSQL backup service

### Repository layout

```text
voice-ai-hospitality/
├── backend/
│   ├── app/
│   │   ├── api/                 # HTTP routes, auth, guest document API
│   │   ├── services/            # reservations, AI providers, documents, storage
│   │   ├── telephony/           # signed provider webhook starter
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
python -m app.cli create-user --username operator --role super_admin
uvicorn app.main:app --reload
```

The CLI prompts for a password (minimum 12 characters). The first account is a hotel-less Super Admin. Open `http://localhost:5173` after starting the frontend, sign in, and create a hotel. Then create hotel staff accounts using the CLI and the hotel ID.

The local Vite server proxies `/api` to `http://localhost:8000`. In another PowerShell window:

```powershell
Set-Location .\frontend
npm ci
npm run dev
```

Set Fish Audio/LLM variables in `backend/.env` (or the process environment) when using those provider-backed routes. Without provider credentials, endpoints return explicit configuration errors instead of simulated AI responses.

### Full development stack with Docker

Copy the development environment template and run Compose from the repository root:

```powershell
Copy-Item .env.example .env
docker-compose up --build
```

This starts PostgreSQL, Redis, the backend, and the Vite frontend. The backend container runs `alembic upgrade head` before starting FastAPI. Development documents live in a named private volume mounted only by the backend.

### Bootstrap a hotel and hotel staff

1. Migrate the database.
2. Create a Super Admin with `python -m app.cli create-user --username operator --role super_admin`.
3. Sign in and create a hotel in the dashboard, or create it with `POST /api/hotels`.
4. Use the new hotel ID to create staff accounts:

```powershell
python -m app.cli create-user --username frontdesk --role receptionist --hotel-id 1
python -m app.cli create-user --username reviewer --role document_reviewer --hotel-id 1
```

Do not use the example hotel ID above in a real environment; use the ID returned by hotel creation. There is no seeded hotel or initial password. Room inventory is modeled and queried but must be loaded from a controlled database import or external hotel/PMS integration; room CRUD/PMS synchronization is not included.

## Environment configuration

Configuration comes from process environment variables and a `.env` file in the process working directory. `.env.example` is for development. `.env.production.example` is a template only: replace placeholders and supply secrets from a secret manager before starting production.

### Application and security settings

| Variable | Description |
| --- | --- |
| `APP_NAME` | FastAPI service title |
| `ENVIRONMENT` | `development` or `production`; production enforces a strong JWT secret, explicit HTTPS CORS origins, and S3 storage |
| `SECRET_KEY` | JWT signing key; production requires at least 32 non-placeholder characters |
| `JWT_EXPIRATION_MINUTES` | Bearer token lifetime |
| `CORS_ORIGINS` | Comma-separated allowed browser origins; production accepts explicit HTTPS origins only |
| `API_RATE_LIMIT_PER_MINUTE` | Requests per client per minute |
| `REDIS_URL` | Redis URL; production uses Redis for shared rate limiting and readiness |

### Database and operations

| Variable | Description |
| --- | --- |
| `DATABASE_URL` | SQLAlchemy URL, e.g. `postgresql+psycopg://user:password@host:5432/db` or local `sqlite:///./voiceai.db` |
| `POSTGRES_PASSWORD` | Development/Compose PostgreSQL password; use a strong production value |
| `PUBLIC_BASE_URL` | Public HTTPS origin used for Twilio callback/signature validation |

### Fish Audio and LLM

| Variable | Description |
| --- | --- |
| `FISH_API_KEY` | Fish Audio credential; missing key causes voice routes to return HTTP 503 |
| `FISH_ASR_MODEL` | Fish Audio ASR model, default `transcribe-2-pro` |
| `FISH_TTS_MODEL` | Fish Audio TTS model, default `s3-pro` |
| `FISH_VOICE_ID` | Optional Fish Audio voice/reference ID |
| `LLM_API_KEY` | OpenAI-compatible provider key; missing key causes chat to return HTTP 503 |
| `LLM_BASE_URL` | OpenAI-compatible API base URL |
| `LLM_MODEL` | Chat model name |

Provider failures return explicit HTTP 502 errors. The app does not fall back to local or deterministic simulated AI replies.

### Guest document storage

| Variable | Description |
| --- | --- |
| `MAX_DOCUMENT_SIZE_BYTES` | Maximum accepted document size; default 10 MiB |
| `DOCUMENT_STORAGE_BACKEND` | `local` for development, `s3` for production |
| `DOCUMENT_STORAGE_PATH` | Local private-storage directory; must remain outside frontend-served files |
| `DOCUMENT_S3_BUCKET` | Private S3 bucket name |
| `DOCUMENT_S3_REGION` | AWS region |
| `DOCUMENT_ENCRYPTION_KEY` | Optional dedicated secret for Fernet-encrypted document numbers; if blank, the JWT secret is used |
| `DOCUMENT_MIN_RETENTION_DAYS` | Minimum document age required before an administrator can delete it; `0` allows immediate authorized deletion |
| `USER_MIN_RETENTION_DAYS` | Minimum account age before it can be archived; archival deactivates login and retains user-linked history |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN` | Optional standard AWS SDK credentials; prefer workload IAM roles |

Production S3 objects are written with server-side encryption. Configure S3 Block Public Access, least-privilege bucket/prefix access, lifecycle policy, object-version cleanup, audit logging, and backup/restore independently. Never configure an S3 public URL or expose the local document directory through Nginx.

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

`POST /api/auth/token` uses OAuth2 form encoding (`username`, `password`) and returns a short-lived bearer JWT. Staff can log in with their provisioned username; customer accounts can use their email address. Guests can create accounts from the sign-in page; registration always assigns the `guest` role and requires a property selection. Passwords are PBKDF2-hashed; tokens are validated against the active account row on each protected request.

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

`GET /api/auth/me` returns the current user and assigned hotel. Super Admin has `hotel_id: null`, can list hotels, and must supply a hotel ID for hotel-scoped operations. Hotel staff are always restricted to their assigned hotel; attempting to use a different hotel ID does not grant access.

### Roles and permissions

| Capability | Super Admin | Hotel Admin | Staff / Receptionist | Document Reviewer | Regular User / Guest |
| --- | :---: | :---: | :---: | :---: | :---: |
| View/manage assigned property operations | Selected property | Assigned property | Assigned property | Assigned property | Own assigned property's public profile |
| Create/manage hotel administrators | Yes | No | No | No | No |
| Create/manage property users | All properties | Assigned property | No | No | No |
| System-wide analytics | Yes | No | No | No | No |
| Update property profile | Any property | Assigned property | No | No | No |
| Upload documents | Yes | Yes | Yes | No | No |
| Read/preview/download documents | Yes | Yes | Yes | Yes | No |
| Verify/reject documents | Yes | Yes | No | Yes | No |
| Create guest service/callback requests | No | No | No | No | Own account |
| Review/update service requests and callbacks | All properties | Assigned property | Assigned property | No | No |
| View customer call/request history | No | No | No | No | Own account |

Roles are enforced by backend dependencies and property/user-scoped queries, not only by frontend navigation. User Management does not permit assigning a Super Admin role; bootstrap Super Admin accounts are created by the CLI. Deleting a user archives/deactivates the account and keeps its referenced history; it does not hard-delete records. Dashboard API routes require a bearer token except public guest registration/property listing and `/api/auth/token`. Telephony webhooks use provider signatures rather than dashboard JWTs. `/health` and `/ready` are operational probes.

## API reference

OpenAPI/Swagger is available at `http://localhost:8000/docs` in development. Protected routes require `Authorization: Bearer <token>`. For Super Admin calls, provide an explicit `hotel_id` in the query or request body as appropriate.

### Authentication and hotel setup

| Method | Route | Description |
| --- | --- | --- |
| `GET` | `/api/auth/properties` | Public list of property IDs and names for guest registration |
| `POST` | `/api/auth/register` | Public guest registration; body: `full_name`, `email`, `phone`, `password`, `hotel_id`; role is fixed to `guest` |
| `POST` | `/api/auth/token` | OAuth2 form login; returns bearer token |
| `GET` | `/api/auth/me` | Current account, role, and assigned hotel |
| `POST` | `/api/hotels` | Create a hotel (Super Admin only); body: `name`, `timezone` |
| `GET` | `/api/hotels` | List hotels (Super Admin only) |
| `GET` | `/api/hotel` | Current/selected hotel details |
| `PATCH` | `/api/hotel` | Update property details (Super Admin or assigned Hotel Admin) |

Bootstrap staff accounts are provisioned using `python -m app.cli create-user`; public registration cannot create staff or administrative accounts. A public registration that matches an existing guest profile is rejected rather than linking that profile without verification; a property administrator must create/link such an account.

### User management and administration

| Method | Route | Description |
| --- | --- | --- |
| `GET` | `/api/users` | Search/filter users by `hotel_id`, `role`, `active`, `search`; `offset` and `limit` (max 100) |
| `POST` | `/api/users` | Create user with `full_name`, `email`, `phone`, `password`, `role`, `hotel_id`, optional `is_active` |
| `PATCH` | `/api/users/{user_id}` | Update profile, password, role, property, or active status |
| `DELETE` | `/api/users/{user_id}` | Archive/deactivate account; enforces `USER_MIN_RETENTION_DAYS` |
| `GET` | `/api/users/{user_id}/activity` | View sign-in and account-management audit events |
| `GET` | `/api/admin/system-summary` | System-wide property/user/guest/reservation/call/request metrics (Super Admin only) |

Allowed User Management roles are `hotel_admin`, `receptionist`, `document_reviewer`, and `guest`; Super Admin cannot be assigned through the UI/API. Hotel Admins cannot create or promote users to Hotel Admin. Account email is unique; email and password values are never returned. Account deletion is a soft archive to preserve references and history.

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
| `POST` | `/api/chat` | LLM-backed turn; requires `message`, `session_id`; optional `hotel_id`, `language`, `guest_name`, `phone` |

The chat endpoint uses retrieved hotel knowledge as context and writes call/transcript/escalation records. It does not create reservations. Use the reservation endpoint and the reservation service for persisted bookings.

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
| `GET` | `/api/customer/voice/availability` | Provider readiness; reports live streaming as unavailable |
| `POST` | `/api/customer/voice/transcribe` | Upload a recorded microphone turn to Fish Audio ASR |
| `POST` | `/api/customer/voice/chat` | LLM-backed turn associated with the signed-in user/property |
| `POST` | `/api/customer/voice/synthesize` | Return a synthesized MP3 response from Fish Audio |

Guest service request categories are `housekeeping`, `maintenance`, `room_service`, `food_beverages`, `laundry`, `transportation`, `general_enquiry`, `complaint`, and `other`. Request statuses are `submitted`, `acknowledged`, `in_progress`, `waiting_for_guest`, `resolved`, and `cancelled`. Every transition is recorded in `request_history`. Optional request attachments currently accept the same PDF/JPEG/PNG/WEBP signature-validated formats and size limit as guest documents.

### Property staff request inbox

| Method | Route | Description |
| --- | --- | --- |
| `GET` | `/api/property-staff` | Active Hotel Admin/Receptionist accounts for the selected property |
| `GET` | `/api/service-requests` | List requests for the authenticated staff property |
| `GET` | `/api/service-requests/{request_id}` | Read a property-scoped request and history |
| `PATCH` | `/api/service-requests/{request_id}` | Change status, append notes, or assign active property staff |
| `GET` | `/api/service-requests/{request_id}/attachment` | Authenticated property-staff download |
| `GET` | `/api/callback-requests` | Property-scoped callback inbox |
| `PATCH` | `/api/callback-requests/{callback_id}` | Update callback status |

### Voice, webhooks, and health

| Method | Route | Description |
| --- | --- | --- |
| `POST` | `/api/voice/transcribe` | Multipart audio upload to Fish Audio ASR |
| `POST` | `/api/voice/synthesize` | JSON `{ "text": "..." }` to Fish Audio TTS; returns MP3 |
| `/api/customer/voice/*` | | Authenticated customer voice-turn endpoints listed above |
| `POST` | `/api/telephony/incoming` | Signature-validated Twilio-compatible inbound webhook |
| `POST` | `/api/telephony/gather` | Signature-validated TwiML gather starter |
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

| Method | Route | Description |
| --- | --- | --- |
| `POST` | `/api/guests/{guest_id}/documents` | Multipart upload: `file`, `document_type`, optional `reservation_id`, `expiry_date`, `document_number` |
| `GET` | `/api/guests/{guest_id}/documents` | Paginated list; `offset` (default 0), `limit` (1–100, default 50), `category`, `verification_status`, `search` |
| `GET` | `/api/documents/{document_id}` | Document metadata and verification history |
| `GET` | `/api/documents/{document_id}/preview` | Authenticated inline file preview |
| `GET` | `/api/documents/{document_id}/download` | Authenticated file download |
| `PATCH` | `/api/documents/{document_id}` | Update category, expiry date, or encrypted document number |
| `PATCH` | `/api/documents/{document_id}/verify` | Set status to verified; optional JSON `{ "notes": "..." }` |
| `PATCH` | `/api/documents/{document_id}/reject` | Set status to rejected; optional JSON `{ "notes": "..." }` |
| `DELETE` | `/api/documents/{document_id}` | Remove stored file and soft-delete metadata, subject to role/retention policy |

Verification decisions update the document and append a history entry in the same SQLAlchemy transaction. `document_number` is Fernet-encrypted at rest, omitted from API responses, and is not written to application logs. The frontend provides upload progress, drag/drop, filters, preview, download, metadata editing, status actions, and empty/error states.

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
2. Replace all placeholder values. Set a unique JWT secret, PostgreSQL password and matching URL-encoded `DATABASE_URL`, trusted HTTPS origin, S3 bucket/region, and provider credentials for features you intend to enable.
3. Configure S3 Block Public Access, encryption, lifecycle/retention, and least-privilege IAM/workload identity.
4. Start the stack:

```powershell
docker-compose --env-file .env.production -f docker-compose.production.yml up --build -d
```

5. The first Super Admin can be provisioned interactively:

```powershell
docker-compose --env-file .env.production -f docker-compose.production.yml exec backend `
  python -m app.cli create-user --username operator --role super_admin
```

6. Put a TLS-terminating reverse proxy in front of Nginx. Nginx is published only on `127.0.0.1:8080`; PostgreSQL, Redis, and the backend have no published ports.
7. Verify `/health`, `/ready`, login, document upload/preview/download, S3 access controls, backup creation, and a restore rehearsal before onboarding guests.

Production Compose includes persistent PostgreSQL and Redis volumes, Redis-backed rate limiting, an Nginx static frontend, S3 document storage, and a backup service that writes daily PostgreSQL custom-format dumps to a persistent volume and prunes local dumps older than approximately 14 days. The backup service receives only the PostgreSQL password. Copy backups off-host and test restores; a local Docker volume is not disaster recovery.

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
- [ ] Use a private S3 bucket, Block Public Access, least-privilege IAM, encryption, lifecycle rules, and access audit logs.
- [ ] Back up `DOCUMENT_ENCRYPTION_KEY` securely if configured; losing it makes encrypted document numbers unrecoverable. If unset, the JWT `SECRET_KEY` is also used for document-number encryption.
- [ ] Define document retention, consent, access review, incident response, and jurisdiction-specific handling for identity documents.
- [ ] Confirm Redis rate-limit behavior, health checks, PostgreSQL backups, off-host copies, and restore procedures.
- [ ] Configure a trusted HTTPS public URL and validate provider signatures before enabling webhooks.
- [ ] Add monitoring/alerting and review structured logs; application logs do not include document bodies or document numbers.
- [ ] Connect a hotel PMS/channel manager for authoritative rates/inventory before accepting production reservations.
- [ ] Implement and test the selected provider's duplex audio stream and live call transfer before advertising production phone voice service.

## Known limitations and external integrations

These areas are intentionally not represented as completed:

1. **Live telephony AI:** Twilio-compatible incoming/gather webhooks validate signatures, but the project does not include a full-duplex phone audio bridge, media codec handling, interruption control, or live transfer.
2. **Hotel PMS/channel manager:** No external inventory, rate, booking, or guest-profile synchronization is implemented. Room rows must be provisioned through a controlled import/database process; only availability and reservation endpoints are included.
3. **Provider credentials:** Fish Audio and LLM requests require their respective credentials and provider-side model/account configuration. Missing credentials produce explicit HTTP 503 errors; live provider behavior was not exercised by the local test suite.
4. **Voice interaction scope:** The customer portal supports recorded, turn-by-turn browser voice only when both Fish Audio and LLM are configured. It is not a live duplex call. Duration is not measured by the current turn-based flow; generated call summaries are not implemented as a separate AI summarization pass.
5. **Notifications:** Service requests and callback submissions appear in the authenticated property inbox and dashboard count. Email, SMS, and push delivery require a separately configured notification provider.
6. **Global configuration:** Secrets and provider settings remain environment/secret-manager managed. There is no web UI or database-backed editor for global secrets/configuration.
7. **Production object storage:** Configure the AWS account, private bucket, region, IAM/workload credentials, bucket policy, and lifecycle/backup rules. The local test suite does not validate a live AWS account.
8. **Production infrastructure:** Compose syntax/configuration is validated, but an actual deployment, container image build, external TLS proxy, off-host backup, and database restore rehearsal must be performed in the target environment.
9. **Hotel/room administration:** Super Admin hotel creation, property-profile management, and account management are included. A general room CRUD/PMS integration and staff self-service account-management UI are not included. Property images must be supplied as configured image URLs; image upload/hosting is not included.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| `alembic upgrade head` cannot connect | Verify `DATABASE_URL`, database readiness, and that the command runs from `backend/` |
| Login fails | Confirm the database is migrated, the account was created with `app.cli`, and the account is active |
| Super Admin receives “hotel_id is required” | Create/select a hotel and include its ID in the hotel-scoped request |
| Guest Documents list is empty | Confirm the selected hotel has guest profiles and the selected guest/filter is correct |
| Upload returns `413` | Increase `MAX_DOCUMENT_SIZE_BYTES` and the reverse proxy upload limit only if policy allows |
| Upload returns `415` | Ensure the filename extension, browser MIME type, and actual file signature match a supported PDF/JPEG/PNG/WEBP format |
| Chat or voice endpoint returns `503` | Configure `LLM_API_KEY` or `FISH_API_KEY`; no simulated response fallback is used |
| Production `/ready` is unhealthy | Check PostgreSQL, Redis, production environment variables, and logs for structured readiness errors |
| Twilio webhook returns `403`/`503` | Check `TWILIO_AUTH_TOKEN`, `PUBLIC_BASE_URL`, externally visible callback URL, and `X-Twilio-Signature` forwarding |
| S3 upload/download fails | Verify bucket/region, workload IAM permissions, server-side encryption policy, and private bucket access |

