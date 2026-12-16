CREATE TABLE `availability` (
	`id` text PRIMARY KEY NOT NULL,
	`workspace_id` text NOT NULL,
	`driver_id` text NOT NULL,
	`date` text NOT NULL,
	`start_time` text NOT NULL,
	`end_time` text NOT NULL,
	`sample` integer DEFAULT false NOT NULL,
	FOREIGN KEY (`workspace_id`) REFERENCES `workspace`(`id`) ON UPDATE no action ON DELETE cascade,
	FOREIGN KEY (`driver_id`) REFERENCES `drivers`(`id`) ON UPDATE no action ON DELETE cascade,
	CONSTRAINT "availability_time_check" CHECK("availability"."start_time" < "availability"."end_time")
);
--> statement-breakpoint
CREATE INDEX `availability_driver_date_idx` ON `availability` (`driver_id`,`date`);--> statement-breakpoint
CREATE TABLE `availability_locations` (
	`availability_id` text NOT NULL,
	`position` integer NOT NULL,
	`location` text NOT NULL,
	PRIMARY KEY(`availability_id`, `position`),
	FOREIGN KEY (`availability_id`) REFERENCES `availability`(`id`) ON UPDATE no action ON DELETE cascade
);
--> statement-breakpoint
CREATE TABLE `cover_requests` (
	`id` text PRIMARY KEY NOT NULL,
	`workspace_id` text NOT NULL,
	`shift_id` text NOT NULL,
	`driver_id` text NOT NULL,
	`created_at` text NOT NULL,
	FOREIGN KEY (`workspace_id`) REFERENCES `workspace`(`id`) ON UPDATE no action ON DELETE cascade,
	FOREIGN KEY (`shift_id`) REFERENCES `shifts`(`id`) ON UPDATE no action ON DELETE cascade,
	FOREIGN KEY (`driver_id`) REFERENCES `drivers`(`id`) ON UPDATE no action ON DELETE cascade
);
--> statement-breakpoint
CREATE UNIQUE INDEX `cover_requests_shift_driver_unique` ON `cover_requests` (`shift_id`,`driver_id`);--> statement-breakpoint
CREATE TABLE `deliveries` (
	`id` text PRIMARY KEY NOT NULL,
	`workspace_id` text NOT NULL,
	`driver_id` text NOT NULL,
	`date` text NOT NULL,
	`customer_name` text NOT NULL,
	`address` text NOT NULL,
	`eircode` text DEFAULT '' NOT NULL,
	`phone` text DEFAULT '' NOT NULL,
	`km` real NOT NULL,
	`fee` real NOT NULL,
	`paid` integer DEFAULT false NOT NULL,
	`status` text NOT NULL,
	`notes` text DEFAULT '' NOT NULL,
	`created_at` text,
	`sample` integer DEFAULT false NOT NULL,
	FOREIGN KEY (`workspace_id`) REFERENCES `workspace`(`id`) ON UPDATE no action ON DELETE cascade,
	FOREIGN KEY (`driver_id`) REFERENCES `drivers`(`id`) ON UPDATE no action ON DELETE no action,
	CONSTRAINT "deliveries_status_check" CHECK("deliveries"."status" IN ('pending','enroute','delivered','failed'))
);
--> statement-breakpoint
CREATE INDEX `deliveries_driver_date_idx` ON `deliveries` (`driver_id`,`date`);--> statement-breakpoint
CREATE TABLE `drivers` (
	`id` text PRIMARY KEY NOT NULL,
	`workspace_id` text NOT NULL,
	`name` text NOT NULL,
	`email` text NOT NULL,
	`phone` text DEFAULT '' NOT NULL,
	`role` text NOT NULL,
	`sample` integer DEFAULT false NOT NULL,
	FOREIGN KEY (`workspace_id`) REFERENCES `workspace`(`id`) ON UPDATE no action ON DELETE cascade,
	CONSTRAINT "drivers_role_check" CHECK("drivers"."role" IN ('superuser','admin','manager','driver'))
);
--> statement-breakpoint
CREATE UNIQUE INDEX `drivers_workspace_email_unique` ON `drivers` (`workspace_id`,lower("email"));--> statement-breakpoint
CREATE TABLE `settings` (
	`workspace_id` text PRIMARY KEY NOT NULL,
	`base_fee` real DEFAULT 3.5 NOT NULL,
	`per_km_fee` real DEFAULT 0.65 NOT NULL,
	FOREIGN KEY (`workspace_id`) REFERENCES `workspace`(`id`) ON UPDATE no action ON DELETE cascade
);
--> statement-breakpoint
CREATE TABLE `shifts` (
	`id` text PRIMARY KEY NOT NULL,
	`workspace_id` text NOT NULL,
	`driver_id` text,
	`date` text NOT NULL,
	`start_time` text NOT NULL,
	`end_time` text NOT NULL,
	`location` text NOT NULL,
	`status` text NOT NULL,
	`sample` integer DEFAULT false NOT NULL,
	FOREIGN KEY (`workspace_id`) REFERENCES `workspace`(`id`) ON UPDATE no action ON DELETE cascade,
	FOREIGN KEY (`driver_id`) REFERENCES `drivers`(`id`) ON UPDATE no action ON DELETE set null,
	CONSTRAINT "shifts_status_check" CHECK("shifts"."status" IN ('open','assigned','declined')),
	CONSTRAINT "shifts_time_check" CHECK("shifts"."start_time" < "shifts"."end_time")
);
--> statement-breakpoint
CREATE INDEX `shifts_driver_date_idx` ON `shifts` (`driver_id`,`date`);--> statement-breakpoint
ALTER TABLE `workspace` ADD `sample` integer DEFAULT false NOT NULL;--> statement-breakpoint
-- Copy existing records out of the legacy JSON document (workspace.data).
UPDATE `workspace` SET `sample` = coalesce(json_extract(`data`, '$.sample'), 0);--> statement-breakpoint
INSERT INTO `settings` (`workspace_id`, `base_fee`, `per_km_fee`)
SELECT w.`id`, coalesce(json_extract(w.`data`, '$.settings.base'), 3.5), coalesce(json_extract(w.`data`, '$.settings.perKm'), 0.65)
FROM `workspace` w;--> statement-breakpoint
INSERT INTO `drivers` (`id`, `workspace_id`, `name`, `email`, `phone`, `role`, `sample`)
SELECT json_extract(j.value, '$.id'), w.`id`, json_extract(j.value, '$.name'), json_extract(j.value, '$.email'),
 coalesce(json_extract(j.value, '$.phone'), ''), json_extract(j.value, '$.role'), coalesce(json_extract(j.value, '$.sample'), 0)
FROM `workspace` w, json_each(w.`data`, '$.drivers') j
ORDER BY w.`id`, CAST(j.key AS INTEGER);--> statement-breakpoint
INSERT INTO `availability` (`id`, `workspace_id`, `driver_id`, `date`, `start_time`, `end_time`, `sample`)
SELECT json_extract(j.value, '$.id'), w.`id`, json_extract(j.value, '$.driverId'), json_extract(j.value, '$.date'),
 json_extract(j.value, '$.start'), json_extract(j.value, '$.end'), coalesce(json_extract(j.value, '$.sample'), 0)
FROM `workspace` w, json_each(w.`data`, '$.availability') j
ORDER BY w.`id`, CAST(j.key AS INTEGER);--> statement-breakpoint
INSERT INTO `availability_locations` (`availability_id`, `position`, `location`)
SELECT json_extract(a.value, '$.id'), CAST(l.key AS INTEGER), l.value
FROM `workspace` w, json_each(w.`data`, '$.availability') a, json_each(a.value, '$.locations') l;--> statement-breakpoint
INSERT INTO `shifts` (`id`, `workspace_id`, `driver_id`, `date`, `start_time`, `end_time`, `location`, `status`, `sample`)
SELECT json_extract(j.value, '$.id'), w.`id`, d.`id`, json_extract(j.value, '$.date'), json_extract(j.value, '$.start'),
 json_extract(j.value, '$.end'), json_extract(j.value, '$.location'),
 CASE WHEN d.`id` IS NULL THEN 'open' ELSE json_extract(j.value, '$.status') END, coalesce(json_extract(j.value, '$.sample'), 0)
FROM `workspace` w, json_each(w.`data`, '$.shifts') j
LEFT JOIN `drivers` d ON d.`id` = json_extract(j.value, '$.driverId')
ORDER BY w.`id`, CAST(j.key AS INTEGER);--> statement-breakpoint
INSERT INTO `cover_requests` (`id`, `workspace_id`, `shift_id`, `driver_id`, `created_at`)
SELECT json_extract(j.value, '$.id'), w.`id`, json_extract(j.value, '$.shiftId'), json_extract(j.value, '$.driverId'), json_extract(j.value, '$.createdAt')
FROM `workspace` w, json_each(w.`data`, '$.requests') j
WHERE EXISTS (SELECT 1 FROM `shifts` s WHERE s.`id` = json_extract(j.value, '$.shiftId'))
 AND EXISTS (SELECT 1 FROM `drivers` d WHERE d.`id` = json_extract(j.value, '$.driverId'))
ORDER BY w.`id`, CAST(j.key AS INTEGER);--> statement-breakpoint
-- The JSON array is newest first; insert oldest first so rowid order is chronological.
INSERT INTO `deliveries` (`id`, `workspace_id`, `driver_id`, `date`, `customer_name`, `address`, `eircode`, `phone`, `km`, `fee`, `paid`, `status`, `notes`, `created_at`, `sample`)
SELECT json_extract(j.value, '$.id'), w.`id`, json_extract(j.value, '$.driverId'), json_extract(j.value, '$.date'), json_extract(j.value, '$.name'),
 json_extract(j.value, '$.address'), coalesce(json_extract(j.value, '$.eircode'), ''), coalesce(json_extract(j.value, '$.phone'), ''),
 json_extract(j.value, '$.km'), json_extract(j.value, '$.fee'), coalesce(json_extract(j.value, '$.paid'), 0), json_extract(j.value, '$.status'),
 coalesce(json_extract(j.value, '$.notes'), ''), json_extract(j.value, '$.createdAt'), coalesce(json_extract(j.value, '$.sample'), 0)
FROM `workspace` w, json_each(w.`data`, '$.deliveries') j
ORDER BY w.`id`, CAST(j.key AS INTEGER) DESC;
