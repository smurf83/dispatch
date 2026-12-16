// Persistence for the normalised workspace tables (db/schema.ts).
//
// The domain layer (lib/domain.mjs) validates and applies each action to an
// in-memory workspace object. This module loads that object from the tables,
// and saves an action's result by writing only the rows that changed. All
// statements of a save run in one D1 batch, which is a single transaction:
// the first statement bumps the workspace revision and fails with a NOT NULL
// error when the revision no longer matches, rolling the whole save back.

/* eslint-disable @typescript-eslint/no-explicit-any */
type Row = Record<string, unknown>;
type State = any;
export const WORKSPACE_ID = 'main';

const bool = (v: unknown) => (v ? 1 : 0);
const flag = (row: Row) => (row.sample ? { sample: true } : {});

type Spec = {
 table: string;
 key: string; // property of the workspace object holding the records
 columns: string[]; // first column is the primary key
 order: string;
 toRow: (o: any) => unknown[];
 fromRow: (r: Row) => any;
};

// Tables in parent-before-child order; deletes run in reverse.
const specs: Spec[] = [
 {
  table: 'drivers', key: 'drivers', order: 'rowid',
  columns: ['id', 'workspace_id', 'name', 'email', 'phone', 'role', 'sample'],
  toRow: d => [d.id, WORKSPACE_ID, d.name, d.email, d.phone ?? '', d.role, bool(d.sample)],
  fromRow: r => ({ id: r.id, name: r.name, email: r.email, phone: r.phone, role: r.role, ...flag(r) }),
 },
 {
  table: 'availability', key: 'availability', order: 'rowid',
  columns: ['id', 'workspace_id', 'driver_id', 'date', 'start_time', 'end_time', 'sample'],
  toRow: a => [a.id, WORKSPACE_ID, a.driverId, a.date, a.start, a.end, bool(a.sample)],
  fromRow: r => ({ id: r.id, driverId: r.driver_id, date: r.date, start: r.start_time, end: r.end_time, locations: [], ...flag(r) }),
 },
 {
  table: 'shifts', key: 'shifts', order: 'rowid',
  columns: ['id', 'workspace_id', 'driver_id', 'date', 'start_time', 'end_time', 'location', 'status', 'sample'],
  toRow: s => [s.id, WORKSPACE_ID, s.driverId ?? null, s.date, s.start, s.end, s.location, s.status, bool(s.sample)],
  fromRow: r => ({ id: r.id, date: r.date, start: r.start_time, end: r.end_time, location: r.location, driverId: r.driver_id ?? null, status: r.status, ...flag(r) }),
 },
 {
  table: 'cover_requests', key: 'requests', order: 'rowid',
  columns: ['id', 'workspace_id', 'shift_id', 'driver_id', 'created_at'],
  toRow: q => [q.id, WORKSPACE_ID, q.shiftId, q.driverId, q.createdAt],
  fromRow: r => ({ id: r.id, shiftId: r.shift_id, driverId: r.driver_id, createdAt: r.created_at }),
 },
 {
  // Newest first, matching the order the domain layer keeps.
  table: 'deliveries', key: 'deliveries', order: 'rowid DESC',
  columns: ['id', 'workspace_id', 'driver_id', 'date', 'customer_name', 'address', 'eircode', 'phone', 'km', 'fee', 'paid', 'status', 'notes', 'created_at', 'sample'],
  toRow: d => [d.id, WORKSPACE_ID, d.driverId, d.date, d.name, d.address, d.eircode ?? '', d.phone ?? '', d.km, d.fee, bool(d.paid), d.status, d.notes ?? '', d.createdAt ?? null, bool(d.sample)],
  fromRow: r => ({
   id: r.id, driverId: r.driver_id, date: r.date, name: r.customer_name, address: r.address, eircode: r.eircode, phone: r.phone,
   km: r.km, fee: r.fee, paid: !!r.paid, status: r.status, notes: r.notes, ...(r.created_at ? { createdAt: r.created_at } : {}), ...flag(r),
  }),
 },
];

/** Loads the workspace, or returns null when it has not been created yet. */
export async function loadWorkspace(db: D1Database): Promise<{ state: State; revision: number } | null> {
 const head = await db.prepare('SELECT w.revision, w.sample, s.base_fee, s.per_km_fee FROM workspace w LEFT JOIN settings s ON s.workspace_id = w.id WHERE w.id = ?').bind(WORKSPACE_ID).first<Row>();
 if (!head) return null;
 const statements = specs.map(s => db.prepare(`SELECT ${s.columns.join(', ')} FROM ${s.table} WHERE workspace_id = ? ORDER BY ${s.order}`).bind(WORKSPACE_ID));
 statements.push(db.prepare('SELECT l.availability_id, l.location FROM availability_locations l JOIN availability a ON a.id = l.availability_id WHERE a.workspace_id = ? ORDER BY l.availability_id, l.position').bind(WORKSPACE_ID));
 const results = await db.batch<Row>(statements);
 const state: State = { settings: { base: head.base_fee ?? 3.5, perKm: head.per_km_fee ?? 0.65 }, sample: !!head.sample };
 specs.forEach((s, i) => { state[s.key] = results[i].results.map(s.fromRow); });
 const slots = new Map<string, any>(state.availability.map((a: any) => [a.id, a]));
 for (const l of results[specs.length].results) slots.get(l.availability_id as string)?.locations.push(l.location);
 return { state, revision: Number(head.revision) };
}

/** Creates the workspace with its first member. Returns false if another request created it first. */
export async function createWorkspace(db: D1Database, state: State): Promise<boolean> {
 try {
  await db.batch([
   db.prepare('INSERT INTO workspace (id, revision, sample) VALUES (?, 0, ?)').bind(WORKSPACE_ID, bool(state.sample)),
   ...writes(db, { drivers: [], availability: [], shifts: [], requests: [], deliveries: [], settings: {} }, state),
  ]);
  return true;
 } catch (e) {
  if (/UNIQUE constraint failed: workspace\.id/.test(String(e))) return false;
  throw e;
 }
}

/** Saves the changes from `before` to `after`. Returns false on a revision conflict (nothing is written). */
export async function saveWorkspace(db: D1Database, before: State, after: State, revision: number): Promise<boolean> {
 try {
  await db.batch([
   db.prepare('UPDATE workspace SET revision = CASE WHEN revision = ? THEN revision + 1 ELSE NULL END, sample = ? WHERE id = ?').bind(revision, bool(after.sample), WORKSPACE_ID),
   ...writes(db, before, after),
  ]);
  return true;
 } catch (e) {
  if (/NOT NULL constraint failed: workspace\.revision/.test(String(e))) return false;
  throw e;
 }
}

/** Deep copy, so a later mutation can be compared with what was loaded. */
export const snapshot = (state: State): State => structuredClone(state);

function writes(db: D1Database, before: State, after: State): D1PreparedStatement[] {
 const inserts: D1PreparedStatement[] = [], updates: D1PreparedStatement[] = [], deletes: D1PreparedStatement[] = [];
 const sameSettings = before.settings?.base === after.settings.base && before.settings?.perKm === after.settings.perKm;
 if (!sameSettings) inserts.push(db.prepare('INSERT INTO settings (workspace_id, base_fee, per_km_fee) VALUES (?, ?, ?) ON CONFLICT (workspace_id) DO UPDATE SET base_fee = excluded.base_fee, per_km_fee = excluded.per_km_fee').bind(WORKSPACE_ID, after.settings.base, after.settings.perKm));
 const childDeletes: D1PreparedStatement[][] = [];
 for (const s of specs) {
  const old = new Map<string, any>(before[s.key].map((o: any) => [o.id, o]));
  const now = new Map<string, any>(after[s.key].map((o: any) => [o.id, o]));
  const [pk, ...rest] = s.columns;
  const insertSql = `INSERT INTO ${s.table} (${s.columns.join(', ')}) VALUES (${s.columns.map(() => '?').join(', ')})`;
  const updateSql = `UPDATE ${s.table} SET ${rest.map(c => `${c} = ?`).join(', ')} WHERE ${pk} = ?`;
  // Insert in reverse array order for deliveries, so the newest has the highest rowid.
  const list = s.order.endsWith('DESC') ? [...after[s.key]].reverse() : after[s.key];
  for (const o of list) {
   const prev = old.get(o.id), row = s.toRow(o);
   if (!prev) inserts.push(db.prepare(insertSql).bind(...row));
   else if (JSON.stringify(s.toRow(prev)) !== JSON.stringify(row)) updates.push(db.prepare(updateSql).bind(...row.slice(1), row[0]));
  }
  childDeletes.push([...old.keys()].filter(id => !now.has(id)).map(id => db.prepare(`DELETE FROM ${s.table} WHERE ${pk} = ?`).bind(id)));
  if (s.key === 'availability') {
   for (const a of after.availability) {
    const prev = old.get(a.id);
    if (prev && JSON.stringify(prev.locations) === JSON.stringify(a.locations)) continue;
    if (prev) updates.push(db.prepare('DELETE FROM availability_locations WHERE availability_id = ?').bind(a.id));
    a.locations.forEach((l: string, i: number) => (prev ? updates : inserts).push(db.prepare('INSERT INTO availability_locations (availability_id, position, location) VALUES (?, ?, ?)').bind(a.id, i, l)));
   }
  }
 }
 // Children are deleted before their parents (cascades remove dependent locations and requests).
 for (const d of childDeletes.reverse()) deletes.push(...d);
 return [...inserts, ...updates, ...deletes];
}
