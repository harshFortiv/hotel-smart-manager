# Architecture

## Runtime boundaries

- `api/routes.py` exposes hotel operations and delegates reservation/chat work to services.
- `api/auth_routes.py` handles staff login and the authenticated account profile.
- `api/user_routes.py` handles Super Admin/Hotel Admin user management and audit history.
- `api/customer_routes.py` exposes guest-only property, profile, service request, callback, call history, and turn-based voice endpoints.
- `api/staff_request_routes.py` provides property-scoped request and callback inboxes for authorized staff.
- `api/document_routes.py` validates role and tenant access, parses request schemas, and delegates document storage/workflow operations.
- `security.py` owns password hashing, JWT validation, role checks, and hotel scoping.
- `services/document_service.py` validates upload signatures, associates files to hotel guests/reservations, and records verification history.
- `services/document_storage.py` is the private-storage boundary for local development and private S3 production objects. It never creates public URLs.
- `services/reservation_service.py` owns inventory checks and reservation writes.
- `services/customer_service.py` owns request/callback creation, state transitions, request history, and private request attachments.
- `services/user_service.py` creates/updates/archives accounts, links guest profiles, applies retention, and writes account audit events.
- `services/property_service.py` serializes hotel profile data and derives room categories from active database inventory when not explicitly configured.
- `services/orchestrator.py` coordinates retrieval, configured LLM response generation, call/transcript persistence, and escalation creation. Missing provider credentials are explicit errors, not a local AI simulation.
- `services/fish_audio.py` is the only Fish Audio integration boundary.
- `telephony/` validates Twilio signatures and contains the webhook starter. Full-duplex media streaming and live transfer are provider-specific and not implemented.
- Alembic migrations create/update persistent schema; application startup does not create tables.
- The React dashboard sends bearer tokens and displays server data/empty states; private files are fetched only through authenticated endpoints.

## Tenant and document workflow

JWTs carry account identity, but every protected request reloads the active account row and enforces the role. Hotel staff requests derive property scope from their assigned hotel; Super Admin requests select a property when the endpoint is property-scoped. Customer requests derive both account and property from the authenticated account and do not accept a trusted guest/property ID from the client. Request, call, and transcript lookups additionally scope records to the requesting customer account. User administration does not permit assigning a Super Admin role; account deletion archives/deactivates instead of breaking record references.

Files are size-limited during backend reads, signature/extension/MIME checked, stored under random keys, and never served by the frontend container. Document numbers are Fernet-encrypted before persistence. Preview/download stream from local private storage or S3 after authorization and set private cache and `nosniff` headers. Deletion removes the object and soft-deletes the metadata row, preserving verification history; configured minimum retention can prevent early deletion.

Customer request attachments use the same private storage adapter, configured size limit, and file signature checks. Request status changes and assignment are recorded in `request_history`. Callback and service requests are surfaced in a property-scoped staff inbox and operational dashboard counts; outbound notification delivery is not integrated.

## Conversation sequence

1. The customer browser requests voice capability; UI enables recording only when Fish Audio and LLM credentials are configured.
2. The browser records a single audio turn and uploads it to Fish Audio REST ASR.
3. The customer-scoped chat route derives the user's hotel/profile and calls the orchestrator with a configured OpenAI-compatible LLM.
4. The orchestrator persists a call linked to that user and transcript rows; sensitive intents create a hotel-scoped escalation.
5. Fish Audio TTS returns an MP3 for playback. This is turn-based interaction, not duplex streaming; live call duration and separate AI-generated summarization are not implemented.
6. Twilio webhooks validate signatures but do not connect phone audio into this customer voice flow.

## Deployment boundaries

- PostgreSQL is durable application state; Alembic is the only production schema mechanism.
- Redis backs shared production rate limiting and readiness.
- Production Compose keeps PostgreSQL/Redis/backend private and exposes only Nginx. A TLS-terminating reverse proxy is expected in front of Nginx.
- Production documents use private S3 storage and server-side encryption. The AWS bucket's Block Public Access, IAM, lifecycle, and backup policies are infrastructure responsibilities.
- Daily database dumps are written to a persistent backup volume and pruned locally; copy them off-host and test restores.
- `20261229_0003` adds account profile fields and the guest role to existing `staff_users`, extends hotel/call profiles, and adds request/history/callback/activity tables. It does not create a duplicate generic users table.
- Hotel/profile and global provider configuration remain managed through deployment environment/secret-manager settings; no admin UI edits global secrets.
