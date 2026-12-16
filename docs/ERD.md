# Dispatch — Entity Relationship Diagram

This document describes the data model of Dispatch (Driver Desk) as it exists in the code today.

**Sources:** `db/schema.ts`, `drizzle/0000_quiet_jetstream.sql`, `lib/domain.mjs` (`fresh`, `mutate`, `view`), `app/api/workspace/route.ts`, `app/chatgpt-auth.ts`, `lib/system-access.mjs`.

## 1. Two layers: physical and logical

Dispatch stores **all** of its business data in **one D1 (SQLite) row**. The relational structure lives *inside* that row's JSON document and is enforced by application code, not by the database.

| Layer | What it is | Enforced by |
|---|---|---|
| Physical | Table `workspace` with a single row, `id = 'main'` | SQLite (primary key, `NOT NULL`) |
| Logical | Seven entities nested in `workspace.data` (JSON) | `lib/domain.mjs` validation and the `revision` compare-and-swap in the API route |

```mermaid
erDiagram
    WORKSPACE_TABLE {
        text id PK "always 'main'"
        integer revision "NOT NULL, DEFAULT 0; incremented on every write"
        text data "NOT NULL; JSON document (logical model below)"
    }
```

Every write reads the row, applies one `mutate()` action in memory, and runs
`UPDATE workspace SET data = ?, revision = revision + 1 WHERE id = 'main' AND revision = ?`.
If no row changes, the client receives `409 Conflict` and must refresh. This optimistic lock is the only concurrency control. It also gives every action all-or-nothing behaviour across entities.

## 2. Logical ERD

```mermaid
erDiagram
    AUTH_IDENTITY |o--o| DRIVER : "signs in as (match on id, then email)"
    WORKSPACE ||--|| SETTINGS : "has fee rates"
    WORKSPACE ||--|{ DRIVER : "team (>= 1 admin)"
    WORKSPACE ||--o{ AVAILABILITY : contains
    WORKSPACE ||--o{ SHIFT : contains
    WORKSPACE ||--o{ COVER_REQUEST : contains
    WORKSPACE ||--o{ DELIVERY : contains

    DRIVER ||--o{ AVAILABILITY : declares
    DRIVER |o--o{ SHIFT : "is assigned to"
    DRIVER ||--o{ COVER_REQUEST : submits
    SHIFT ||--o{ COVER_REQUEST : receives
    DRIVER ||--o{ DELIVERY : performs
    AVAILABILITY }o..o{ SHIFT : "qualifies driver for (date, time, location match)"
    SETTINGS ||..o{ DELIVERY : "fee snapshot at creation"

    AUTH_IDENTITY {
        string userId "oai-authenticated-user-id header"
        string email "oai-authenticated-user-email header"
        string fullName "nullable; display name"
    }
    WORKSPACE {
        string id PK "'main'"
        int revision "optimistic-lock version"
        boolean sample "example data loaded?"
    }
    SETTINGS {
        decimal base "EUR, 0-10000, default 3.50"
        decimal perKm "EUR per km, 0-10000, default 0.65"
    }
    DRIVER {
        string id PK "auth userId for self-enrolled admins; UUID otherwise"
        string name "required, max 80"
        string email UK "lower-cased, case-insensitive unique, max 160"
        string phone "optional mobile, 7-25 chars"
        enum role "superuser | admin | manager (legacy) | driver"
        boolean sample "example record flag"
    }
    AVAILABILITY {
        string id PK "UUID"
        string driverId FK "DRIVER.id (always the creator)"
        date date "YYYY-MM-DD, today or later (Europe/Dublin)"
        time start "HH:MM"
        time end "HH:MM, after start (same day)"
        string_list locations "preferred location names"
        boolean sample
    }
    SHIFT {
        string id PK "UUID"
        date date "YYYY-MM-DD, today or later"
        time start "HH:MM"
        time end "HH:MM, after start"
        string location "max 80"
        string driverId FK "DRIVER.id, NULL when open"
        enum status "open | assigned"
        boolean sample
    }
    COVER_REQUEST {
        string id PK "UUID"
        string shiftId FK "SHIFT.id"
        string driverId FK "DRIVER.id"
        datetime createdAt "ISO-8601 UTC"
    }
    DELIVERY {
        string id PK "UUID"
        string driverId FK "DRIVER.id"
        date date "defaults to today"
        string name "customer name, max 80"
        string address "max 400"
        string eircode "optional, normalised e.g. D02X285"
        string phone "optional customer phone"
        decimal km "manually entered road distance"
        decimal fee "base + km x perKm, frozen at creation"
        boolean paid "independent of status"
        enum status "pending | enroute | delivered | failed"
        string notes "max 500"
        datetime createdAt "ISO-8601 UTC; absent on sample rows"
        boolean sample
    }
```

A rendered copy is in [`erd.png`](erd.png).

**How to read it:** solid lines are stored references (an id held in another record). Dotted lines are relationships the code *computes* rather than stores:

- **AVAILABILITY ↔ SHIFT.** A driver qualifies for a shift when one of their availability slots on the same date covers the whole shift (`start <= shift.start` and `end >= shift.end`) and lists the shift's location (case-insensitive exact name).
- **SETTINGS → DELIVERY.** The fee is copied into the delivery when it is created. Later rate changes do not alter it.
- **AUTH_IDENTITY → DRIVER.** Sign-in identities are not stored. They are looked up against `DRIVER.id` first, then `DRIVER.email`.

## 3. Entity dictionary

### WORKSPACE (root document)
JSON shape: `{ drivers[], shifts[], availability[], requests[], deliveries[], settings{}, sample }`, plus the physical `revision` column. One per deployed Site. Separate Sites have separate databases, and nothing links them.

### SETTINGS (embedded 1:1)
| Field | Type | Rules |
|---|---|---|
| `base` | number (EUR) | 0–10,000, rounded to cents. Default 3.50 |
| `perKm` | number (EUR/km) | 0–10,000, rounded to cents. Default 0.65 |

Admin-only (`settings` action).

### DRIVER (team member, stored in `drivers[]`)
| Field | Type | Rules |
|---|---|---|
| `id` | string PK | The workspace creator and Super Users get their auth `userId`. Members added by an admin get `crypto.randomUUID()` |
| `name` | string | Required, ≤ 80 chars |
| `email` | string UK | Required, valid format, stored lower-case, unique (case-insensitive) |
| `phone` | string | Optional. Format `[+\d\s()-]{7,25}`. Hidden from non-admins |
| `role` | enum | `superuser`, `admin`, `manager` (legacy, treated as admin), `driver` |
| `sample` | boolean? | Present only on example records |

The name covers every team member, admins included. Drivers are never deleted except by `clearSample`, which removes sample drivers only.

### AVAILABILITY (`availability[]`)
| Field | Type | Rules |
|---|---|---|
| `id` | UUID PK | |
| `driverId` | FK → DRIVER | Always the signed-in user. Nobody can create availability for someone else |
| `date` | `YYYY-MM-DD` | Today or later (Europe/Dublin) |
| `start`, `end` | `HH:MM` | `start < end`. Overnight slots must be split |
| `locations` | string[] | Parsed from a comma-separated input |

Only the owner can remove it (`removeAvailability`).

### SHIFT (`shifts[]`)
| Field | Type | Rules |
|---|---|---|
| `id` | UUID PK | |
| `date` | `YYYY-MM-DD` | Today or later |
| `start`, `end` | `HH:MM` | `start < end`, single day |
| `location` | string | ≤ 80 chars |
| `driverId` | FK → DRIVER, nullable | `null` ⇔ `status = 'open'` |
| `status` | enum | `open` or `assigned` |

Admins create it. There is no delete action.

### COVER_REQUEST (`requests[]`)
| Field | Type | Rules |
|---|---|---|
| `id` | UUID PK | |
| `shiftId` | FK → SHIFT | The shift must be open and in the future |
| `driverId` | FK → DRIVER | The requesting driver |
| `createdAt` | ISO timestamp | |

Composite uniqueness: **(shiftId, driverId)**. A driver can request a given shift only once. This is an associative entity that resolves the many-to-many between DRIVER and open SHIFTs.

### DELIVERY (`deliveries[]`, newest first)
| Field | Type | Rules |
|---|---|---|
| `id` | UUID PK | |
| `driverId` | FK → DRIVER | Drivers get themselves. Admins may choose any driver |
| `date` | `YYYY-MM-DD` | Defaults to today |
| `name` | string | Customer name, ≤ 80 chars |
| `address` | string | ≤ 400 chars |
| `eircode` | string | Optional, upper-cased, spaces removed, validated against the Eircode pattern |
| `phone` | string | Optional customer phone |
| `km` | number | 0–10,000 |
| `fee` | number | `round2(base + km × perKm)`, frozen |
| `paid` | boolean | Tracked separately from status |
| `status` | enum | `pending`, `enroute`, `delivered`, `failed` |
| `notes` | string | ≤ 500 chars |
| `createdAt` | ISO timestamp | |

There is no delete action. OCR docket images are never stored. Only the extracted fields are saved.

## 4. Relationships and cardinality

| From | To | Cardinality | Stored as | Notes |
|---|---|---|---|---|
| WORKSPACE | DRIVER | 1 : 1..N | `drivers[]` | At least one admin-level member must remain |
| WORKSPACE | SETTINGS | 1 : 1 | `settings` | |
| DRIVER | AVAILABILITY | 1 : 0..N | `availability.driverId` | |
| DRIVER | SHIFT | 0..1 : 0..N | `shifts.driverId` (nullable) | A driver's assigned shifts cannot overlap |
| DRIVER | COVER_REQUEST | 1 : 0..N | `requests.driverId` | |
| SHIFT | COVER_REQUEST | 1 : 0..N | `requests.shiftId` | All of a shift's requests are cleared when it is assigned or declined |
| DRIVER | DELIVERY | 1 : 0..N | `deliveries.driverId` | |
| AVAILABILITY | SHIFT | M : N (derived) | not stored | Eligibility rule in `eligible()` |
| AUTH_IDENTITY | DRIVER | 0..1 : 0..1 | not stored | Match on `id`, then `email` |

## 5. Lifecycles

```mermaid
stateDiagram-v2
    direction LR
    state "Shift" as S {
        [*] --> open : shift (no driver)
        [*] --> assigned : shift (with eligible driver)
        open --> assigned : assign (admin) / review approve (admin)
        assigned --> assigned : assign to another driver (admin)
        assigned --> open : decline (assigned driver)
    }
```

```mermaid
stateDiagram-v2
    direction LR
    state "Delivery status (paid flag changes independently)" as D {
        [*] --> pending
        pending --> enroute
        enroute --> delivered
        enroute --> failed
        pending --> delivered
        pending --> failed
    }
```

The code does not restrict delivery transitions. Any of the four statuses can be set at any time with `updateDelivery`. The diagram shows the intended flow.

**Cover request lifecycle:** created (`cover`) → removed when approved (the shift is assigned and every request for it is deleted), rejected (that one request is deleted), or overtaken by an `assign` or `decline` on the shift. Requests are deleted, never given a status.

## 6. Integrity rules enforced in code

1. **Referential integrity.** No foreign-key constraints exist. `driver()` and `getShift()` check that references exist when records are created. `clearSample` repairs dangling references: shifts lose their driver and reopen, deliveries move to the admin who cleared them, and orphaned requests are dropped.
2. **No overlapping shifts per driver.** Two shifts overlap when they share a date and `a.start < b.end && b.start < a.end`.
3. **Assignment needs full availability coverage** at the shift's location. This applies to `shift`, `assign`, `cover` and approving a request.
4. **Past dates are read-only for scheduling.** Availability and shifts must be today or later. Past shifts cannot be assigned, declined or covered.
5. **At least one admin.** An admin cannot be demoted to driver if no other admin-level member would remain. Super User roles cannot be changed from the Team screen.
6. **Unique email.** Enforced case-insensitively when a member is added.
7. **Fee immutability.** `fee` is computed once and never recalculated.

## 7. Visibility by role (`view()`)

| Entity | Super User / Admin / Manager | Driver |
|---|---|---|
| DRIVER | All fields for everyone | Only `id`, `name`, `role` of each member |
| AVAILABILITY | All | Own only |
| SHIFT | All | All (needed to see open shifts) |
| COVER_REQUEST | All | Own only |
| DELIVERY | All | Own only |
| SETTINGS | Read/write | Read |

## 8. Observations and gaps

- **`declined` shift status is unreachable.** `eligible()` excludes shifts with `status !== 'declined'` from the overlap check, but `decline` sets the shift back to `open`, so `declined` is never written.
- **Sample deliveries have no `createdAt`.** Real deliveries always do.
- **`manager` role** is accepted for older records but can no longer be assigned.
- **Location is not an entity.** Availability and shifts match on free-text names, so a typo ("Rathmines " vs "Rathmine") silently breaks eligibility. A `LOCATION` table would make this reliable.
- **No history or audit.** Rejected or superseded cover requests are deleted, and status changes are not timestamped.
- **Scaling.** The README notes that a larger fleet should move to normalised tables. The logical ERD above maps directly onto that: one table per entity, with real foreign keys, a unique index on `drivers(lower(email))` and `requests(shiftId, driverId)`, and a check constraint linking `shifts.driverId` to `status`.
- `examples/d1/db/schema.ts` (`notes` table) is template sample code and is not part of Dispatch's model.
