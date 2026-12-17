-- Read model owned by the catalog service. Filled only by CDC from the monolith's SQL Server.
-- lsn = Debezium change_lsn of the last applied change: replays and out-of-order events never move a row backwards.
CREATE TABLE catalog_brand (id int PRIMARY KEY, name text NOT NULL, lsn text NOT NULL, deleted boolean NOT NULL DEFAULT false);
CREATE TABLE catalog_type  (id int PRIMARY KEY, name text NOT NULL, lsn text NOT NULL, deleted boolean NOT NULL DEFAULT false);
CREATE TABLE catalog_item (
  id               int PRIMARY KEY,
  name             text NOT NULL,
  description      text,
  price            numeric(18, 2) NOT NULL CHECK (price >= 0),
  picture_uri      text,
  catalog_type_id  int NOT NULL,
  catalog_brand_id int NOT NULL,
  lsn              text NOT NULL,
  deleted          boolean NOT NULL DEFAULT false
);
-- Serves the filtered, paged list (brand and/or type, ordered by id).
CREATE INDEX catalog_item_brand_type ON catalog_item (catalog_brand_id, catalog_type_id, id) WHERE NOT deleted;
CREATE INDEX catalog_item_type ON catalog_item (catalog_type_id, id) WHERE NOT deleted;
-- Projector progress, for lag reporting.
CREATE TABLE projector_state (topic text PRIMARY KEY, last_lsn text NOT NULL, last_source_ms bigint NOT NULL, applied bigint NOT NULL DEFAULT 0);
