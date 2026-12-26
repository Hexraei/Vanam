-- Which file system an import read from (D-076), so another card at the same drive letter is not
-- taken for the first one. NULL means unknown: batches made before this migration are never filled
-- in, and are matched on their files alone.
ALTER TABLE import_batch ADD COLUMN source_volume TEXT;
