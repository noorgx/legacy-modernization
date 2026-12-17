//! Debezium change events (SQL Server connector, JSON without schemas) -> Postgres read model.
//! Idempotent: each row keeps the position (commit_lsn|change_lsn) of the last change applied, and an
//! upsert only lands when the incoming position is newer. Replays, redeliveries after a crash and the
//! initial snapshot overlapping the stream all converge to the same rows. Deletes are soft, so a late
//! replay of an older insert cannot bring a deleted row back.
use anyhow::{Context, Result, anyhow};
use serde::Deserialize;
use serde_json::Value;
use sqlx::PgPool;

#[derive(Deserialize, Debug)]
pub struct Envelope {
    pub before: Option<Value>,
    pub after: Option<Value>,
    pub source: Source,
    pub op: String,
}

#[derive(Deserialize, Debug)]
pub struct Source {
    pub table: String,
    pub commit_lsn: Option<String>,
    pub change_lsn: Option<String>,
    pub ts_ms: i64,
}

impl Source {
    /// Fixed-width hex LSNs compare correctly as strings. Snapshot reads have no change_lsn and sort
    /// before any streamed change from the same commit.
    pub fn position(&self) -> String {
        format!(
            "{}|{}",
            self.commit_lsn.as_deref().unwrap_or(""),
            self.change_lsn.as_deref().unwrap_or("")
        )
    }
}

#[derive(Debug, PartialEq)]
pub enum Change {
    UpsertItem {
        id: i32,
        name: String,
        description: Option<String>,
        price: String,
        picture_uri: Option<String>,
        type_id: i32,
        brand_id: i32,
    },
    UpsertBrand {
        id: i32,
        name: String,
    },
    UpsertType {
        id: i32,
        name: String,
    },
    Delete {
        table: &'static str,
        id: i32,
    },
    Ignore,
}

fn int(v: &Value, k: &str) -> Result<i32> {
    v.get(k)
        .and_then(Value::as_i64)
        .map(|n| n as i32)
        .ok_or_else(|| anyhow!("missing int {k}"))
}
fn text(v: &Value, k: &str) -> Option<String> {
    v.get(k).and_then(Value::as_str).map(str::to_owned)
}

pub fn decode(env: &Envelope) -> Result<Change> {
    let table: &'static str = match env.source.table.as_str() {
        "Catalog" => "catalog_item",
        "CatalogBrands" => "catalog_brand",
        "CatalogTypes" => "catalog_type",
        _ => return Ok(Change::Ignore),
    };
    if env.op == "d" {
        let before = env.before.as_ref().context("delete without before")?;
        return Ok(Change::Delete {
            table,
            id: int(before, "Id")?,
        });
    }
    let a = env.after.as_ref().context("change without after")?;
    Ok(match table {
        "catalog_item" => Change::UpsertItem {
            id: int(a, "Id")?,
            name: text(a, "Name").context("Name")?,
            description: text(a, "Description"),
            // decimal.handling.mode=string keeps the exact value.
            price: text(a, "Price").context("Price")?,
            picture_uri: text(a, "PictureUri"),
            type_id: int(a, "CatalogTypeId")?,
            brand_id: int(a, "CatalogBrandId")?,
        },
        "catalog_brand" => Change::UpsertBrand {
            id: int(a, "Id")?,
            name: text(a, "Brand").context("Brand")?,
        },
        _ => Change::UpsertType {
            id: int(a, "Id")?,
            name: text(a, "Type").context("Type")?,
        },
    })
}

/// Applies one change; returns true when a row changed (false = stale or duplicate event).
pub async fn apply(pool: &PgPool, change: &Change, pos: &str) -> Result<bool> {
    let n = match change {
        Change::UpsertItem { id, name, description, price, picture_uri, type_id, brand_id } => sqlx::query(
            "INSERT INTO catalog_item (id, name, description, price, picture_uri, catalog_type_id, catalog_brand_id, lsn, deleted)
             VALUES ($1, $2, $3, $4::numeric, $5, $6, $7, $8, false)
             ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name, description = EXCLUDED.description, price = EXCLUDED.price,
               picture_uri = EXCLUDED.picture_uri, catalog_type_id = EXCLUDED.catalog_type_id,
               catalog_brand_id = EXCLUDED.catalog_brand_id, lsn = EXCLUDED.lsn, deleted = false
             WHERE catalog_item.lsn < EXCLUDED.lsn",
        )
        .bind(id).bind(name).bind(description).bind(price).bind(picture_uri).bind(type_id).bind(brand_id).bind(pos)
        .execute(pool).await?.rows_affected(),
        Change::UpsertBrand { id, name } | Change::UpsertType { id, name } => {
            let t = if matches!(change, Change::UpsertBrand { .. }) { "catalog_brand" } else { "catalog_type" };
            sqlx::query(&format!(
                "INSERT INTO {t} (id, name, lsn, deleted) VALUES ($1, $2, $3, false)
                 ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name, lsn = EXCLUDED.lsn, deleted = false WHERE {t}.lsn < EXCLUDED.lsn"
            ))
            .bind(id).bind(name).bind(pos).execute(pool).await?.rows_affected()
        }
        Change::Delete { table, id } => sqlx::query(&format!(
            // Tombstone even if the row was never seen, so an older insert replayed later stays deleted.
            "INSERT INTO {table} (id, name, {extra} lsn, deleted) VALUES ($1, '', {extra_vals} $2, true)
             ON CONFLICT (id) DO UPDATE SET deleted = true, lsn = EXCLUDED.lsn WHERE {table}.lsn < EXCLUDED.lsn",
            extra = if *table == "catalog_item" { "price, catalog_type_id, catalog_brand_id," } else { "" },
            extra_vals = if *table == "catalog_item" { "0, 0, 0," } else { "" },
        ))
        .bind(id).bind(pos).execute(pool).await?.rows_affected(),
        Change::Ignore => 0,
    };
    Ok(n > 0)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn env(json: &str) -> Envelope {
        serde_json::from_str(json).unwrap()
    }

    #[test]
    fn decodes_item_update_and_delete() {
        let e = env(
            r#"{"before":null,"after":{"Id":7,"Name":"Mug","Description":null,"Price":"8.50","PictureUri":"p","CatalogTypeId":1,"CatalogBrandId":2},
            "source":{"table":"Catalog","commit_lsn":"0000002b:00000a10:0003","change_lsn":"0000002b:00000a10:0002","ts_ms":1},"op":"u"}"#,
        );
        assert_eq!(
            decode(&e).unwrap(),
            Change::UpsertItem {
                id: 7,
                name: "Mug".into(),
                description: None,
                price: "8.50".into(),
                picture_uri: Some("p".into()),
                type_id: 1,
                brand_id: 2
            }
        );
        let d = env(
            r#"{"before":{"Id":7},"after":null,"source":{"table":"Catalog","commit_lsn":"a","change_lsn":"b","ts_ms":1},"op":"d"}"#,
        );
        assert_eq!(
            decode(&d).unwrap(),
            Change::Delete {
                table: "catalog_item",
                id: 7
            }
        );
    }

    #[test]
    fn other_tables_ignored_and_positions_order() {
        let e = env(
            r#"{"before":null,"after":{"Id":1},"source":{"table":"Baskets","commit_lsn":"a","change_lsn":null,"ts_ms":1},"op":"c"}"#,
        );
        assert_eq!(decode(&e).unwrap(), Change::Ignore);
        let snap = Source {
            table: "Catalog".into(),
            commit_lsn: Some("0000002b:00000a10:0003".into()),
            change_lsn: None,
            ts_ms: 0,
        };
        let stream = Source {
            change_lsn: Some("0000002b:00000a10:0002".into()),
            ..snap_clone(&snap)
        };
        let later = Source {
            commit_lsn: Some("0000002c:00000010:0001".into()),
            change_lsn: Some("0000002c:00000010:0001".into()),
            ..snap_clone(&snap)
        };
        assert!(snap.position() < stream.position());
        assert!(stream.position() < later.position());
    }

    fn snap_clone(s: &Source) -> Source {
        Source {
            table: s.table.clone(),
            commit_lsn: s.commit_lsn.clone(),
            change_lsn: s.change_lsn.clone(),
            ts_ms: s.ts_ms,
        }
    }
}
