# Test plan

The backend suite covers reservation validation, Fish Audio authentication/session creation/history/errors/timeouts, single-hotel agent and signed phone routing, call status/duration and transcript persistence, Guest registration without a hotel ID, role-escalation rejection, Admin/Staff login and authorized account management, Staff document-review permission management, customer hotel/profile access, request attachment validation and history, staff request status/assignment, callback inbox visibility, customer-owned calls/transcripts, provider-unavailable voice behavior, guest-document upload/signature/MIME validation, size limits, private preview/download, verification/rejection history, Admin reviewer assignment, guest ownership restrictions, deletion, guest/reservation relationships, legacy role migration/rollback, one-time hotel bootstrap, and Alembic schema checks.

The frontend is type-checked and production-built with `npm run build`. Browser-level acceptance testing is still recommended for customer login routing, microphone permission denial, recording on supported browsers, admin user forms, request attachment upload/download, responsive layouts, and provider errors.

Additional production integration tests should cover:

- PostgreSQL concurrency and reservation inventory constraints.
- S3 IAM/policy enforcement, encryption configuration, object failures, and object lifecycle.
- Redis rate limiting across application replicas and rate-limit outage behavior.
- Password/account lifecycle, role change and access revocation.
- Admin user search/filter, role restrictions, account archival retention, and user activity audit.
- Document review access for Admins, assigned review-enabled Staff, and Guests; verify/reject permissions, required rejection reasons, and assignment audit history.
- Migration of legacy accounts to the three supported roles, preservation of account/guest/reservation/document relationships, and downgrade restoration.
- Request status transition edge cases, invalid room/property association, attachment cleanup on database failure, and callback status transitions.
- Guest request/call/document object-ID tampering across accounts.
- Fish Audio Agent API authentication, session payloads/history, provider failures and timeouts; single-hotel browser sessions and signed Twilio routing/completion.
- Browser microphone permission failure, WebRTC connection behavior, and the Fish phone audio codec.
- Document retention, audit review, backup/restore, key rotation, and breach-response procedures.
- Telephony webhook signature behavior behind the production proxy.
- Fish Audio agent/ASR/TTS credentials, timeout behavior, multilingual quality and provider service outages.
- PMS inventory synchronization, human escalation delivery, consent, and legal retention requirements.

Voice-quality evaluation should include English, Hindi, Hinglish, regional accents, background noise, numeric dates and names, and the chosen telephone audio codec. Fish Audio hosts browser and phone sessions; exercise agent-bound phone forwarding and live call transfer in the target account.
