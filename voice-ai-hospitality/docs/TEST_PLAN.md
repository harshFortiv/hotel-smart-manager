# Test plan

The backend suite covers reservation validation, explicit missing-provider configuration, authentication and hotel isolation, admin user creation and privilege restrictions, customer property/profile access, request attachment validation and history, staff request status/assignment, callback inbox visibility, customer-owned calls/transcripts, provider-unavailable voice behavior, configured voice-turn routing, guest-document upload/signature/MIME validation, size limits, private preview/download, verification/rejection history, deletion, guest relationships, and Alembic schema creation.

The frontend is type-checked and production-built with `npm run build`. Browser-level acceptance testing is still recommended for customer login routing, microphone permission denial, recording on supported browsers, admin user forms, request attachment upload/download, responsive layouts, and provider errors.

Additional production integration tests should cover:

- PostgreSQL concurrency and reservation inventory constraints.
- S3 IAM/policy enforcement, encryption configuration, object failures, and object lifecycle.
- Redis rate limiting across application replicas and rate-limit outage behavior.
- Password/account lifecycle, role change and access revocation.
- Admin user search/filter, property assignment, role restrictions, account archival retention, and user activity audit.
- Request status transition edge cases, invalid room/property association, attachment cleanup on database failure, and callback status transitions.
- Guest request/call/document object-ID tampering across accounts and properties.
- Customer voice flow with Fish Audio/LLM provider mocks, microphone permission failure in browsers, and audio codec compatibility.
- Document retention, audit review, backup/restore, key rotation, and breach-response procedures.
- Telephony webhook signature behavior behind the production proxy.
- Fish Audio and LLM credentials, timeout/retry behavior, multilingual quality and provider service outages.
- PMS inventory synchronization, human escalation delivery, consent, and legal retention requirements.

Voice-quality evaluation should include English, Hindi, Hinglish, regional accents, background noise, numeric dates and names, and the chosen telephone audio codec. A full-duplex telephony bridge and live call transfer are not part of this starter and must be exercised after implementation.
