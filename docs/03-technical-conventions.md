# 3. Technical conventions

The key words **MUST**, **SHOULD** and **MAY** are to be interpreted as described in RFC 2119.

## Synchronous APIs

- The contract **MUST** be OpenAPI 3.1, stored in the repository as `api/openapi.yaml`.
- Resources use JSON with `camelCase` field names; paths are plural and kebab-case (`/v1/notification-templates`).
- The major version is part of the path (`/v1`). A breaking change leads to `/v2`; `v1` remains available for at least 6 months after deprecation.
- Errors **MUST** follow *Problem Details* (RFC 9457), `Content-Type: application/problem+json`:

  ```json
  {
    "type": "https://necsora.com/problems/validation-error",
    "title": "Invalid data",
    "status": 422,
    "detail": "The 'to' field is required",
    "instance": "/v1/notifications",
    "correlationId": "01JF3Q…"
  }
  ```

- Pagination is cursor-based: `?limit=50&cursor=…`, response `{ "items": [...], "nextCursor": "…" }`.
- `POST` operations that create resources or cause external side effects **MUST** accept the `Idempotency-Key` header.
- Dates and times in ISO 8601 UTC (`2026-12-03T08:00:00Z`); identifiers as ULIDs or UUIDv7 (time-sortable).

## Events

- The envelope **MUST** be **CloudEvents 1.0** in structured JSON mode ([schema](../schemas/event-envelope.schema.json)).
- The `type` follows the pattern `com.necsora.<component>.<entity>.<past-tense-action>`, e.g. `com.necsora.identity.user.created`.
- `source` is `/<component>` (e.g. `/identity`); `id` is a ULID.
- Required extensions: `tenantid` (when multi-tenant) and `correlationid`. Tracing context goes in `traceparent` (Distributed Tracing extension).
- The event contract **SHOULD** be described in AsyncAPI (`events/asyncapi.yaml`) with a JSON Schema for each `data` payload.
- Delivery is **at-least-once**: consumers **MUST** be idempotent (deduplicate by `id`).
- Producers **MUST** use the *transactional outbox* pattern: the event is stored in the same transaction as the state change and published afterwards.
- An event describes a fact that has happened and is never modified. To change the shape of `data`, add an optional field; for incompatible changes publish a new `type` with a `.v2` suffix.
- The reference broker is NATS JetStream; the abstraction in components **MUST** allow replacing it. On NATS: all events go to the stream `NECSORA`; the subject is the event type without the `com.` prefix (`necsora.identity.user.created`); the message id (`Nats-Msg-Id`) is the event `id`, so JetStream drops duplicates; each consumer is a durable consumer named `<component>__<handler>`.
- Single-tenant components **MUST NOT** set `tenantid`.

## Identity and authorization

- Authentication via **OIDC**; calls carry `Authorization: Bearer <JWT>`.
- Claims used by components: `sub` (user or agent), `tid` (tenant), `scope` (space-separated list), `act` (when an agent acts on behalf of a user, RFC 8693).
- Scopes have the form `<component>:<action>` (e.g. `notifications:send`).
- Agents authenticate as their own OIDC clients (client credentials) and receive only the scopes they need. Every agent action remains traceable through `sub` and `act`.
- Components do not handle passwords: that is the job of the `identity` component or an external OIDC-compatible provider.

## Multi-tenancy

- A `multi`-tenant component **MUST** filter every read and write by `tid`, taken from the token and never from client-supplied parameters.
- Events carry `tenantid`; consumers propagate it.

## Configuration

- Environment variables only (12-factor). No mandatory configuration files.
- Component-specific variables: `<COMPONENT_NAME>_` prefix.
- Standard variables provided by the composer:

| Variable | Meaning |
|---|---|
| `PORT` | HTTP port |
| `LOG_LEVEL` | `debug` · `info` · `warn` · `error` |
| `AUTH_MODE` | `oidc` (default) or `none`; `none` is for local development only |
| `OIDC_ISSUER_URL` | Issuer used to validate tokens |
| `OIDC_AUDIENCE` | Expected audience |
| `<RESOURCE>_URL` | URL of a required resource, from its `name` in `requires.resources` (e.g. `DB_URL`, `BUS_URL`) |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | OpenTelemetry collector |
| `OTEL_SERVICE_NAME` | Component name |
| `GIT_COMMIT` | Commit the image was built from, reported by `/version` |

- Secrets never appear in logs or error responses.

## Health

- `GET /health` (liveness): `200` if the process is alive. Does not check dependencies.
- `GET /ready` (readiness): `200` if the component can serve requests (database reachable, migrations applied), otherwise `503`.
- `GET /version`: `{ "name": "...", "version": "...", "commit": "..." }`.

## Observability

- Tracing, metrics and logs via **OpenTelemetry** (OTLP).
- JSON logs on stdout, one object per line, with at least: `timestamp`, `level`, `message`, `component`, `traceId`, `spanId`, `correlationId`, `tenantId` (when present).
- The `correlationId` arrives in the `X-Correlation-Id` header (generated if missing) and is propagated to outgoing calls and events.
- Minimum metrics: requests per endpoint and status code, latency (histogram), events published and consumed, errors.

## Data

- Each component owns its own schema or database; migrations are versioned in the repository and applied at startup or by a dedicated command.
- With a shared Postgres (e.g. Supabase), each component uses a dedicated **schema** named after the component, and a database user with access to that schema only.

## MCP (agents)

- If `provides.mcp.enabled`, the component exposes an MCP server via Streamable HTTP at `/mcp`.
- Each tool maps to an OpenAPI operation (`operationId` → tool name) and enforces the same scopes.
- Tool descriptions are written for an agent: what it does, when to use it, side effects.
- Operations with external side effects (sending email, payments) **SHOULD** be annotated accordingly (`destructiveHint` / `openWorldHint`).

## Versioning and releases

- Semantic Versioning for components, APIs and SDKs. In `0.x` any minor release may break compatibility.
- Changelog in *Keep a Changelog* format; commits follow *Conventional Commits*.
- Each release publishes: a git tag, the image `ghcr.io/necsora/<name>:<version>`, SDK packages and the updated manifest.
- A component becomes `1.0.0` / `stable` only after being used by at least two applications.
