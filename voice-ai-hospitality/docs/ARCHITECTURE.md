# Architecture

## System overview

This is a **single-hotel** application. The database may contain the hotel's operational records, but the runtime does not support hotel selection or cross-hotel administration. The only account roles are Guest, Staff, and Admin.

```mermaid
flowchart TB
    subgraph People["People and clients"]
        Guest["Guest"]
        Staff["Staff"]
        Admin["Admin"]
        Browser["React + TypeScript browser app"]
    end

    subgraph App["Application boundary"]
        Edge["Nginx in production<br/>Vite proxy in development"]
        API["FastAPI routes"]
        Auth["JWT authentication<br/>role authorization<br/>single-hotel scope"]
        Services["Domain services"]
        Migrations["Alembic migrations"]
    end

    subgraph Data["Persistent application data"]
        PG[("PostgreSQL")]
        Redis[("Redis<br/>shared production rate limits")]
        LocalFiles["Private local file storage"]
        S3["Optional private S3 bucket"]
    end

    subgraph Providers["Hosted providers"]
        Fish["Fish Audio Voice Agents<br/>conversation + ASR/TTS"]
        Twilio["Twilio-compatible telephony"]
    end

    Guest --> Browser
    Staff --> Browser
    Admin --> Browser
    Browser -->|HTTPS + bearer JWT| Edge
    Edge --> API
    API --> Auth
    Auth --> PG
    Auth --> Services
    Services --> PG
    Services --> Redis
    Services --> Storage["Private storage adapter"]
    Storage --> LocalFiles
    Storage -. when selected .-> S3
    API -->|server-side API key| Fish
    Browser -->|short-lived session token + WebRTC| Fish
    Twilio -->|signed HTTP webhooks| API
    API -->|verified phone forwarding| Twilio
    API -->|published agent and bound number| Fish
    Migrations --> PG
```

The Fish API key, PostgreSQL credentials, and document-storage credentials remain on the server. For browser voice, the backend requests a short-lived Fish session, then the browser connects directly to Fish using the returned session credentials. Reservation writes remain application/database operations; Fish does not create bookings.

## Request authorization and hotel scope

```mermaid
flowchart TD
    Request["HTTP request"] --> Public{"Public endpoint?"}
    Public -->|Registration| Register["Validate GuestRegistration<br/>reject extra role/hotel fields"]
    Register --> OneHotel{"Exactly one hotel configured?"}
    OneHotel -->|No| ConfigError["503 configuration error"]
    OneHotel -->|Yes| CreateGuest["Create Guest account + linked guest profile"]
    Public -->|Login| Login["Verify username/email + password"]
    Login --> Active{"Account active?"}
    Active -->|No| Unauthorized["401"]
    Active -->|Yes| Token["Issue bearer JWT"]
    Public -->|No| Authenticate["Verify JWT signature and expiry"]
    Authenticate --> Reload["Reload active account from PostgreSQL"]
    Reload --> Role["Enforce route role / permission"]
    Role --> Scope["Derive the single hotel from the account"]
    Scope --> Handler["Run route and domain service"]
    Handler --> Owned{"Resource belongs to this account / hotel?"}
    Owned -->|No| NotFound["404 / deny access"]
    Owned -->|Yes| Data["Read or write authorized records"]
```

The public registration contract contains full name, email, phone, and password only. Server-side validation fixes its role to Guest and resolves the hotel's ID. Staff and Admin accounts are created by the CLI bootstrap or the authenticated Admin-only user-management routes. A client-supplied hotel ID never widens access.

## Guest registration and sign-in

```mermaid
sequenceDiagram
    actor Guest
    participant UI as React sign-in page
    participant API as FastAPI authentication routes
    participant Users as User service
    participant DB as PostgreSQL

    Guest->>UI: Enter name, email, phone, password
    UI->>API: POST /api/auth/register
    API->>API: Validate request; reject role/hotel extras
    API->>Users: register_guest(fields)
    Users->>DB: Resolve exactly one hotel
    Users->>DB: Check duplicate email and guest profile
    Users->>DB: Insert Guest account, guest profile, audit event
    API-->>UI: 201 with account identity (no token)
    Guest->>UI: Sign in with email and password
    UI->>API: POST /api/auth/token
    API->>DB: Verify active account and password hash
    API-->>UI: Bearer token
    UI->>API: GET /api/auth/me
    API-->>UI: Role and assigned hotel profile
```

The guest profile association is performed server-side. Existing unlinked booking/guest profiles are not claimed during public registration because email ownership has not been verified.

## Guest requests and staff inbox

```mermaid
sequenceDiagram
    actor Guest
    participant Portal as Guest portal
    participant API as Customer API
    participant Service as Customer service
    participant DB as PostgreSQL
    participant Staff as Staff dashboard

    Guest->>Portal: Submit service request or callback
    Portal->>API: POST with bearer JWT
    API->>API: Resolve account, guest, and hotel from JWT
    API->>Service: Validate fields, room, and optional attachment
    Service->>DB: Insert request and initial history
    API-->>Portal: Created request
    Staff->>API: GET /api/service-requests
    API->>DB: Query single-hotel inbox
    API-->>Staff: Requests and callback queue
    Staff->>API: PATCH status, notes, or assignment
    API->>DB: Persist update and append history
    Guest->>API: GET /api/customer/requests
    API->>DB: Query requests owned by authenticated user
    API-->>Guest: Own requests and history only
```

Email, SMS, and push notifications are not currently sent; the database-backed inbox and dashboard counts are the implemented staff notification path.

## Reservations

```mermaid
flowchart LR
    Client["Authenticated Staff/Admin client"] --> Availability["GET /api/rooms/availability"]
    Availability --> ValidateDates["Validate date range and guest count"]
    ValidateDates --> Inventory["Query active room inventory"]
    Inventory --> Available["Return matching available rooms"]
    Client --> Create["POST /api/reservations"]
    Create --> Scope["Derive hotel scope from account"]
    Scope --> BookingService["Reservation service"]
    BookingService --> CheckGuest["Validate guest belongs to hotel"]
    CheckGuest --> CheckRoom["Validate room belongs to hotel and is active"]
    CheckRoom --> CheckOverlap["Check date overlap / inventory"]
    CheckOverlap -->|Valid| Save["Insert reservation transactionally"]
    CheckOverlap -->|Conflict| Reject["Return validation/conflict response"]
    Save --> DB[("PostgreSQL")]
```

Availability checks and reservation persistence are deterministic application logic. The UI/voice agent must use these routes for saved bookings; a conversational response by itself is not a reservation.

## Guest document lifecycle

```mermaid
flowchart TD
    Upload["Guest or Staff uploads file"] --> Authz["Authenticate and authorize role"]
    Authz --> Owner["Resolve guest ownership and single-hotel scope"]
    Owner --> Validate["Enforce size, extension, MIME, and file signature"]
    Validate --> Encrypt["Encrypt optional document number"]
    Encrypt --> Store["Write private file under random storage key"]
    Store --> Metadata["Persist metadata and uploader in PostgreSQL"]
    Metadata --> Review{"Needs verification?"}
    Review -->|Admin| AdminReview["Admin verifies/rejects"]
    Review -->|Staff| Assign["Admin assigns review-enabled Staff"]
    Assign --> StaffReview["Assigned Staff verifies/rejects"]
    AdminReview --> History["Append immutable verification history"]
    StaffReview --> History
    Owner --> Access["Preview/download request"]
    Access --> Recheck["Recheck hotel and guest ownership"]
    Recheck --> Stream["Stream private file; no public URL"]
```

Upload validates content before persisting metadata. Downloads and previews pass through authenticated endpoints. Document-number values are encrypted at rest and excluded from API responses and logs. Deletion is retention-checked and soft-deletes metadata to preserve audit relationships.

## Fish Audio browser conversation

```mermaid
sequenceDiagram
    actor User as Authenticated Guest or Staff
    participant UI as React voice UI
    participant API as FastAPI
    participant Config as Voice configuration service
    participant DB as PostgreSQL
    participant FishAPI as Fish Audio Agent API
    participant SDK as Official Fish browser SDK
    participant Agent as Published Fish agent

    User->>UI: Start voice session
    UI->>API: POST session endpoint + bearer JWT
    API->>API: Verify account and hotel scope
    API->>Config: Resolve published agent and execution mode
    Config->>DB: Load hotel's Fish agent configuration
    DB-->>Config: Agent ID, Pipeline/Realtime, ASR/TTS settings
    API->>FishAPI: POST agent session (backend FISH_API_KEY)
    FishAPI-->>API: Short-lived token, LiveKit URL, session ID
    API->>DB: Create local call-history record
    API-->>UI: Session details; no backend API key
    UI->>SDK: Initialize official client
    SDK<->>Agent: WebRTC audio and hosted conversation
    User->>UI: End conversation
    UI->>API: POST session completion
    API->>FishAPI: Fetch final session/history
    FishAPI-->>API: Session status and transcript
    API->>DB: Update owned call and persist transcript
```

Fish Audio supplies the hosted conversation engine, ASR, TTS, and session context; the backend does not issue a separate Gemini or other LLM request. Pipeline mode uses the published agent configuration and knowledge base. Realtime mode is available but does not use the published agent's knowledge base. The local `knowledge_documents` table is not automatically synchronized to Fish Audio.

Staff/Admin sessions use `POST /api/voice/session` and `/api/voice/sessions/{session_id}/complete`. Guest sessions use the corresponding `/api/customer/voice/session` and `/api/customer/voice/sessions/{session_id}/complete` routes. Both paths scope the Fish session and local call record to the authenticated account and configured hotel.

## Inbound telephony

```mermaid
sequenceDiagram
    actor Caller as Guest caller
    participant Carrier as Twilio-compatible provider
    participant Hook as FastAPI telephony webhook
    participant DB as PostgreSQL
    participant FishPhone as Verified Fish-bound phone
    participant Agent as Published Fish agent

    Caller->>Carrier: Dial hotel's inbound number
    Carrier->>Hook: POST /api/telephony/incoming + signature
    Hook->>Hook: Validate signature against configured public URL
    Hook->>Hook: Resolve routing from signed To number
    Hook->>DB: Load matching hotel agent and phone binding
    Hook->>DB: Record call as in progress
    Hook-->>Carrier: TwiML Dial to verified Fish phone
    Carrier->>FishPhone: Forward call
    FishPhone->>Agent: Start hosted phone conversation
    Agent-->>Caller: Conversational audio
    Carrier->>Hook: POST /api/telephony/dial-completed + signature
    Hook->>DB: Mark call completed/failed and persist duration
```

The signed `To` number is trusted routing information. A caller-supplied hotel identifier is not used. If the inbound number has no valid Fish binding, the webhook returns a fallback message rather than routing to another agent.

## Database startup and health

```mermaid
flowchart TD
    Env["Process environment / backend .env / project .env"] --> Settings["Validate DB settings"]
    Settings --> Explicit{"DATABASE_URL supplied?"}
    Explicit -->|Yes| Parse["Parse URL; verify required components<br/>compare configured credentials"]
    Explicit -->|No| Parts["Build SQLAlchemy URL from<br/>DB_HOST, DB_PORT, POSTGRES_*"]
    Parts --> Escape["SQLAlchemy URL.create safely escapes password"]
    Parse --> Engine["Create SQLAlchemy engine"]
    Escape --> Engine
    Engine --> Probe["python -m app.database<br/>SELECT 1 preflight"]
    Probe -->|Success| Migration["alembic upgrade head"]
    Probe -->|Failure| SafeLog["Log host, port, database,<br/>error category/code only"]
    Migration --> API["Start FastAPI"]
    API --> Ready["GET /ready runs SELECT 1<br/>and Redis ping in production"]
```

For a Windows-host backend, PostgreSQL is addressed using `DB_HOST=localhost`; inside Compose, the backend uses `DB_HOST=db`. The Compose database and backend receive the same `POSTGRES_USER`, `POSTGRES_DB`, and raw `POSTGRES_PASSWORD`. The backend builds the SQLAlchemy URL through SQLAlchemy's URL API, so special characters do not need manual URL escaping unless an explicit `DATABASE_URL` is supplied. PostgreSQL environment variables initialize a new data volume; they do not reset an existing role password.

## Runtime boundaries

- `api/routes.py` exposes single-hotel operations, Admin-managed Fish agent configuration, and authenticated hosted-agent sessions.
- `api/auth_routes.py` handles public Guest registration, account login, and the account profile.
- `api/user_routes.py` handles Admin-only user management and audit history.
- `api/customer_routes.py` exposes Guest-only hotel profile, account profile, service request, callback, call history, and hosted-agent voice sessions.
- `api/staff_request_routes.py` provides property-scoped request and callback inboxes for authorized staff.
- `api/document_routes.py` validates role and tenant access, parses request schemas, and delegates document storage/workflow operations.
- `security.py` owns password hashing, JWT validation, role checks, and hotel scoping.
- `services/document_service.py` validates upload signatures, associates files to hotel guests/reservations, and records verification history.
- Document review is performed by Admins or by Staff granted `can_review_documents` and assigned to a specific document. The API enforces this before listing or accessing document content; the frontend permission controls are not the security boundary.
- `services/document_storage.py` selects private local storage or optional private S3 without initializing AWS clients for local operations. It never creates public URLs.
- `services/reservation_service.py` owns inventory checks and reservation writes.
- `services/customer_service.py` owns request/callback creation, state transitions, request history, and private request attachments.
- `services/user_service.py` creates/updates/archives accounts, links guest profiles, applies retention, and writes account audit events.
- `services/property_service.py` serializes hotel profile data and derives room categories from active database inventory when not explicitly configured.
- `services/fish_audio_agents.py` publishes the configured Fish agent, creates authenticated sessions, and retrieves Fish session history for local call records.
- `services/voice_agent_configuration.py` resolves the configured hotel's Fish agent and optional environment fallback.
- `services/fish_audio.py` provides the standalone Fish Audio ASR/TTS endpoints.
- `telephony/` validates Twilio signatures, resolves inbound calls from the signed `To` number, forwards to the hotel's verified Fish-bound phone, and records the signed completion callback.
- Alembic migrations create/update persistent schema; application startup does not create tables.
- The React dashboard sends bearer tokens and displays server data/empty states; private files are fetched only through authenticated endpoints.

## Tenant and document workflow

The supported roles are Guest, Staff, and Admin. Public registration accepts no hotel or role selector, always creates a Guest, and resolves the one configured hotel on the server. Admin and Staff accounts are created by the CLI or Admin-only account-management routes. Hotel creation is a one-time bootstrap operation and rejects a second hotel. Every protected request reloads the active account row and enforces its role; hotel scope is resolved from the account or the single hotel. Customer requests derive the linked guest and hotel from the authenticated account. Request, call, transcript, and document access is scoped to the requesting guest where applicable. Account archival deactivates login without breaking record references.

Document review follows the same hotel boundary: Admins can review; permissioned Staff only see documents they uploaded or that are explicitly assigned to them. Only Admins may assign reviewers. Guests use `/api/customer/documents` to upload/list documents linked to their own guest profile; metadata, preview, and download endpoints verify ownership. Guests cannot alter review status or access documents by changing an object ID.

Files are size-limited during backend reads and storage writes, signature/extension/MIME checked, stored under random keys in `backend/storage/documents` by default, and never served by the frontend container. Local storage rejects traversal keys and applies private filesystem permissions where supported. Document numbers are Fernet-encrypted before persistence. Preview/download stream from local private storage or S3 after authorization and set private cache and `nosniff` headers. Deletion removes the object and soft-deletes the metadata row, preserving verification history; configured minimum retention can prevent early deletion.

Admins assign a review-enabled Staff member with `PATCH /api/documents/{document_id}/assign`. Verification and rejection append immutable decision history; rejection requires a non-empty reason. Assignment and unassignment are also tracked in document assignment history. Alembic revision `20261229_0004` converts legacy reviewer accounts to inactive Staff with review permission; revision `20261230_0006` maps legacy account roles to Guest, Staff, or Admin and retains hotel, guest, document, and reservation records.

Customer request attachments use the same private storage adapter, configured size limit, and file signature checks. Request status changes and assignment are recorded in `request_history`. Callback and service requests are surfaced in a property-scoped staff inbox and operational dashboard counts; outbound notification delivery is not integrated.

## Conversation sequence

1. The customer browser requests voice capability; the API derives the hotel from the authenticated guest.
2. The backend resolves the configured hotel's Fish agent ID and creates a hosted session using its server-side API key.
3. The browser receives only the short-lived session token and runs Fish's official `@fishaudio/agent-client` over WebRTC.
4. Fish Audio handles the published agent's conversation, ASR, TTS, and session context. No separate LLM request is made.
5. The backend associates the session with the authenticated hotel/user and retrieves its final Fish transcript into that hotel's call history.
6. Signed Twilio inbound requests are routed by the validated `To` number to a Fish phone verified as bound to the same hotel's agent; signed call-completion callbacks update local status and duration.
7. The published Fish agent must have only this hotel's knowledge base; the local `knowledge_documents` table is not automatically synchronized.

## Deployment boundaries

- PostgreSQL is durable application state; Alembic is the only production schema mechanism.
- Redis backs shared production rate limiting and readiness.
- Production Compose keeps PostgreSQL/Redis/backend private and exposes only Nginx. A TLS-terminating reverse proxy is expected in front of Nginx.
- Production documents can use the persistent protected local volume or optional private S3 storage. When S3 is selected, server-side encryption, Block Public Access, IAM, lifecycle, and backup policies are infrastructure responsibilities.
- Daily database dumps are written to a persistent backup volume and pruned locally; copy them off-host and test restores.
- `20261229_0003` adds account profile fields and the guest role to existing `staff_users`, extends hotel/call profiles, and adds request/history/callback/activity tables. It does not create a duplicate generic users table.
- `20261229_0004` adds Staff document-review permission and document assignment/history fields; it safely migrates legacy reviewer accounts to inactive Staff, requiring explicit Admin activation.
- `20261230_0005` adds Fish agent configuration, execution mode, ASR/TTS settings, verified phone-number routing, and hosted call agent IDs.
- `20261230_0006` limits runtime roles to Guest, Staff, and Admin, maps legacy roles, and associates unassigned users with the hotel when exactly one exists.
- Hotel/profile and global provider configuration remain managed through deployment environment/secret-manager settings; no admin UI edits global secrets.
