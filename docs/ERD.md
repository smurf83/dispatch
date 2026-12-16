# Dispatch — Entity Relationship Diagram

## Data model

**Every delivery, shift and availability slot belongs to one driver.**

```mermaid
erDiagram
    WORKSPACE ||--|| SETTINGS : "is priced by"
    WORKSPACE ||--|{ DRIVERS : employs
    WORKSPACE ||--o{ AVAILABILITY : holds
    WORKSPACE ||--o{ SHIFTS : schedules
    WORKSPACE ||--o{ COVER_REQUESTS : holds
    WORKSPACE ||--o{ DELIVERIES : records
    DRIVERS ||--o{ AVAILABILITY : declares
    AVAILABILITY ||--|{ AVAILABILITY_LOCATIONS : "lists"
    DRIVERS |o--o{ SHIFTS : "is assigned to"
    DRIVERS ||--o{ COVER_REQUESTS : submits
    SHIFTS ||--o{ COVER_REQUESTS : receives
    DRIVERS ||--o{ DELIVERIES : makes

    WORKSPACE {
        text id PK
        integer revision "optimistic-lock version"
        boolean sample "example data loaded"
    }
    SETTINGS {
        text workspace_id PK, FK "to WORKSPACE"
        real base_fee "EUR, default 3.50"
        real per_km_fee "EUR per km, default 0.65"
    }
    DRIVERS {
        text id PK
        text workspace_id FK "to WORKSPACE"
        text name
        text email UK "unique per workspace, any case"
        text phone "optional"
        text role "superuser, admin, manager, driver"
        boolean sample
    }
    AVAILABILITY {
        text id PK
        text workspace_id FK "to WORKSPACE"
        text driver_id FK "to DRIVERS"
        text date "YYYY-MM-DD"
        text start_time "HH:MM"
        text end_time "HH:MM, after start"
        boolean sample
    }
    AVAILABILITY_LOCATIONS {
        text availability_id PK, FK "to AVAILABILITY"
        integer position PK
        text location
    }
    SHIFTS {
        text id PK
        text workspace_id FK "to WORKSPACE"
        text driver_id FK "to DRIVERS, null when open"
        text date "YYYY-MM-DD"
        text start_time "HH:MM"
        text end_time "HH:MM, after start"
        text location
        text status "open, assigned"
        boolean sample
    }
    COVER_REQUESTS {
        text id PK
        text workspace_id FK "to WORKSPACE"
        text shift_id FK "to SHIFTS"
        text driver_id FK "to DRIVERS"
        text created_at
    }
    DELIVERIES {
        text id PK
        text workspace_id FK "to WORKSPACE"
        text driver_id FK "to DRIVERS"
        text date
        text customer_name
        text address
        text eircode
        text phone
        real km
        real fee "frozen at creation"
        boolean paid
        text status "pending, enroute, delivered, failed"
        text notes
        text created_at
        boolean sample
    }
```

*Crow's-foot notation: the forked end of each line is the "many" side. PK = primary key, FK = foreign key, UK = unique key. A rendered copy is in [`erd.png`](erd.png).*

Dispatch · 8 tables, 12 foreign keys

**Drivers** is the central table. It holds every team member, and the role column decides whether they act as a Super User, Admin or Driver. A driver declares **availability** slots, each listing one or more preferred **locations**. An Admin schedules **shifts**, and `shifts.driver_id` stays empty while a shift is open. A driver can ask to cover an open shift through a **cover request**, which links one driver to one shift; an Admin approves it. **Deliveries** record who made each drop and what it earned. **Settings** holds the fee rates, and each delivery's fee is calculated from them and then kept unchanged. Every table except Settings and Availability Locations also carries `workspace_id`, so each record belongs to one Site's workspace.

The schema is defined in `db/schema.ts` and created by the migrations in `drizzle/`.

## Tables and keys

| Table | Primary key | Foreign keys | Other keys and checks |
|---|---|---|---|
| `workspace` | `id` | — | — |
| `settings` | `workspace_id` | `workspace_id` → `workspace.id` (one row per workspace) | — |
| `drivers` | `id` | `workspace_id` → `workspace.id` | Unique (`workspace_id`, `lower(email)`); `role` check |
| `availability` | `id` | `workspace_id` → `workspace.id`; `driver_id` → `drivers.id` | `start_time < end_time` |
| `availability_locations` | (`availability_id`, `position`) | `availability_id` → `availability.id` | — |
| `shifts` | `id` | `workspace_id` → `workspace.id`; `driver_id` → `drivers.id` (nullable) | `status` check; `start_time < end_time` |
| `cover_requests` | `id` | `workspace_id` → `workspace.id`; `shift_id` → `shifts.id`; `driver_id` → `drivers.id` | Unique (`shift_id`, `driver_id`) |
| `deliveries` | `id` | `workspace_id` → `workspace.id`; `driver_id` → `drivers.id` | `status` check |

## Relationships

| # | Parent (one) | Child (many) | Foreign key | Cardinality | On parent delete |
|---|---|---|---|---|---|
| R1 | workspace | settings | `settings.workspace_id` | 1 : 1 | cascade |
| R2 | workspace | drivers | `drivers.workspace_id` | 1 : 1..N | cascade |
| R3 | workspace | availability | `availability.workspace_id` | 1 : 0..N | cascade |
| R4 | workspace | shifts | `shifts.workspace_id` | 1 : 0..N | cascade |
| R5 | workspace | cover_requests | `cover_requests.workspace_id` | 1 : 0..N | cascade |
| R6 | workspace | deliveries | `deliveries.workspace_id` | 1 : 0..N | cascade |
| R7 | drivers | availability | `availability.driver_id` | 1 : 0..N | cascade |
| R8 | availability | availability_locations | `availability_locations.availability_id` | 1 : 1..N | cascade |
| R9 | drivers | shifts | `shifts.driver_id` | 0..1 : 0..N | set null (shift reopens) |
| R10 | drivers | cover_requests | `cover_requests.driver_id` | 1 : 0..N | cascade |
| R11 | shifts | cover_requests | `cover_requests.shift_id` | 1 : 0..N | cascade |
| R12 | drivers | deliveries | `deliveries.driver_id` | 1 : 0..N | blocked (delivery history is kept) |

Together, R10 and R11 make `cover_requests` the link table for the many-to-many relationship between drivers and the open shifts they ask to cover.

## Rules that are not foreign keys

The application code (`lib/domain.mjs`) enforces these. They have no foreign key, so the diagram doesn't show them as lines.

- **Shift eligibility.** A driver can be assigned a shift, or ask to cover it, only if one of their availability slots on the same date covers the whole shift and lists the shift's location. Location names are compared ignoring case.
- **No double booking.** A driver's shifts on the same date cannot overlap.
- **Fee snapshot.** `deliveries.fee = base_fee + km × per_km_fee` is calculated once, when the delivery is created. Later rate changes don't alter it.
- **Signed-in user.** The hosting platform supplies each user's identity, which is matched to `drivers.id`, then to `drivers.email`. That identity isn't stored as a table.
- **At least one Admin** must remain. Super User roles are set by system configuration and can't be changed from the Team screen.
- **Dates.** New availability and shifts must be for today or later (Europe/Dublin time).

## Lifecycles

```mermaid
stateDiagram-v2
    direction LR
    [*] --> open : Admin creates shift without a driver
    [*] --> assigned : Admin creates shift with an eligible driver
    open --> assigned : Admin assigns, or approves a cover request
    assigned --> open : assigned driver declines
```

```mermaid
stateDiagram-v2
    direction LR
    [*] --> pending
    pending --> enroute
    enroute --> delivered
    enroute --> failed
    pending --> delivered
    pending --> failed
```

A delivery's `paid` flag changes independently of its status. A cover request is deleted when it is approved or rejected, or when the shift is assigned or declined.

## Where roles are enforced

The API (`app/api/workspace/route.ts`) runs every read and write on the server through `lib/domain.mjs`, using the signed-in identity. Hiding screens in the UI is not what protects the data.

| Table | Super User / Admin | Driver |
|---|---|---|
| drivers | Create, read all, update role | Read names and roles only (no email or phone) |
| availability (+ locations) | Read all; create and delete own | Create, read and delete own only |
| shifts | Create, read, assign | Read all; decline own |
| cover_requests | Read all; approve or reject (deletes the request) | Create and read own |
| deliveries | Create for any driver, read and update all | Create, read and update own only |
| settings | Read, update | Read |

## Concurrency

Every save checks `workspace.revision`. All of an action's inserts, updates and deletes run in one D1 batch, which is a single transaction. The batch's first statement raises the revision, and fails if another user has changed the workspace since it was loaded. In that case nothing is written, and the user is asked to refresh and retry (`lib/workspace-store.ts`).
