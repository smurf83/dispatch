import { sql } from 'drizzle-orm';
import { sqliteTable, text, integer, real, primaryKey, uniqueIndex, index, check } from 'drizzle-orm/sqlite-core';

// One row per deployed Site. `revision` is the optimistic-concurrency version
// that every write must match (see app/api/workspace/route.ts).
export const workspace = sqliteTable('workspace', {
 id: text('id').primaryKey(),
 revision: integer('revision').notNull().default(0),
 sample: integer('sample', { mode: 'boolean' }).notNull().default(false),
});

// Fee rates, one row per workspace.
export const settings = sqliteTable('settings', {
 workspaceId: text('workspace_id').primaryKey().references(() => workspace.id, { onDelete: 'cascade' }),
 baseFee: real('base_fee').notNull().default(3.5),
 perKmFee: real('per_km_fee').notNull().default(0.65),
});

// Every team member (Super User, Admin, legacy Manager or Driver).
export const drivers = sqliteTable('drivers', {
 id: text('id').primaryKey(),
 workspaceId: text('workspace_id').notNull().references(() => workspace.id, { onDelete: 'cascade' }),
 name: text('name').notNull(),
 email: text('email').notNull(),
 phone: text('phone').notNull().default(''),
 role: text('role', { enum: ['superuser', 'admin', 'manager', 'driver'] }).notNull(),
 sample: integer('sample', { mode: 'boolean' }).notNull().default(false),
}, t => [
 uniqueIndex('drivers_workspace_email_unique').on(t.workspaceId, sql`lower(${t.email})`),
 check('drivers_role_check', sql`${t.role} IN ('superuser','admin','manager','driver')`),
]);

export const availability = sqliteTable('availability', {
 id: text('id').primaryKey(),
 workspaceId: text('workspace_id').notNull().references(() => workspace.id, { onDelete: 'cascade' }),
 driverId: text('driver_id').notNull().references(() => drivers.id, { onDelete: 'cascade' }),
 date: text('date').notNull(),
 startTime: text('start_time').notNull(),
 endTime: text('end_time').notNull(),
 sample: integer('sample', { mode: 'boolean' }).notNull().default(false),
}, t => [
 index('availability_driver_date_idx').on(t.driverId, t.date),
 check('availability_time_check', sql`${t.startTime} < ${t.endTime}`),
]);

// Preferred locations of an availability slot (one row per location).
export const availabilityLocations = sqliteTable('availability_locations', {
 availabilityId: text('availability_id').notNull().references(() => availability.id, { onDelete: 'cascade' }),
 position: integer('position').notNull(),
 location: text('location').notNull(),
}, t => [primaryKey({ columns: [t.availabilityId, t.position] })]);

export const shifts = sqliteTable('shifts', {
 id: text('id').primaryKey(),
 workspaceId: text('workspace_id').notNull().references(() => workspace.id, { onDelete: 'cascade' }),
 driverId: text('driver_id').references(() => drivers.id, { onDelete: 'set null' }),
 date: text('date').notNull(),
 startTime: text('start_time').notNull(),
 endTime: text('end_time').notNull(),
 location: text('location').notNull(),
 status: text('status', { enum: ['open', 'assigned', 'declined'] }).notNull(),
 sample: integer('sample', { mode: 'boolean' }).notNull().default(false),
}, t => [
 index('shifts_driver_date_idx').on(t.driverId, t.date),
 check('shifts_status_check', sql`${t.status} IN ('open','assigned','declined')`),
 check('shifts_time_check', sql`${t.startTime} < ${t.endTime}`),
]);

// A driver's request to cover an open shift; approved by an Admin.
export const coverRequests = sqliteTable('cover_requests', {
 id: text('id').primaryKey(),
 workspaceId: text('workspace_id').notNull().references(() => workspace.id, { onDelete: 'cascade' }),
 shiftId: text('shift_id').notNull().references(() => shifts.id, { onDelete: 'cascade' }),
 driverId: text('driver_id').notNull().references(() => drivers.id, { onDelete: 'cascade' }),
 createdAt: text('created_at').notNull(),
}, t => [uniqueIndex('cover_requests_shift_driver_unique').on(t.shiftId, t.driverId)]);

export const deliveries = sqliteTable('deliveries', {
 id: text('id').primaryKey(),
 workspaceId: text('workspace_id').notNull().references(() => workspace.id, { onDelete: 'cascade' }),
 driverId: text('driver_id').notNull().references(() => drivers.id),
 date: text('date').notNull(),
 customerName: text('customer_name').notNull(),
 address: text('address').notNull(),
 eircode: text('eircode').notNull().default(''),
 phone: text('phone').notNull().default(''),
 km: real('km').notNull(),
 fee: real('fee').notNull(),
 paid: integer('paid', { mode: 'boolean' }).notNull().default(false),
 status: text('status', { enum: ['pending', 'enroute', 'delivered', 'failed'] }).notNull(),
 notes: text('notes').notNull().default(''),
 createdAt: text('created_at'),
 sample: integer('sample', { mode: 'boolean' }).notNull().default(false),
}, t => [
 index('deliveries_driver_date_idx').on(t.driverId, t.date),
 check('deliveries_status_check', sql`${t.status} IN ('pending','enroute','delivered','failed')`),
]);
