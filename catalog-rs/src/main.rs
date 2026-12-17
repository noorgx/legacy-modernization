//! Catalog service extracted from the eShopOnWeb monolith (strangler fig).
//! Serves the catalog read endpoints with the monolith's JSON contract from its own Postgres read model,
//! which a CDC projector keeps in sync with the monolith's SQL Server (Debezium -> Kafka).
mod model;
mod projector;

use std::sync::Arc;
use std::sync::atomic::{AtomicI64, AtomicU64, Ordering};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use anyhow::Result;
use axum::body::Bytes;
use axum::extract::{Path, Query, State};
use axum::http::{StatusCode, header};
use axum::response::{IntoResponse, Response};
use axum::routing::get;
use axum::{Json, Router};
use model::*;
use moka::future::Cache;
use rdkafka::Message;
use rdkafka::config::ClientConfig;
use rdkafka::consumer::{CommitMode, Consumer, StreamConsumer};
use serde::Deserialize;
use sqlx::PgPool;
use sqlx::postgres::PgPoolOptions;

/// A cached, already-serialized JSON body.
pub struct JsonBytes(Bytes);

impl IntoResponse for JsonBytes {
    fn into_response(self) -> Response {
        (
            [(header::CONTENT_TYPE, "application/json; charset=utf-8")],
            self.0,
        )
            .into_response()
    }
}

pub struct AppState {
    pool: PgPool,
    base_url: String,
    /// Bumped by the projector on every applied change: cached responses from older generations are never served.
    generation: AtomicU64,
    /// Serialized response bodies, weighed in bytes (a count cap let 10,000 parsed JSON values fill the
    /// 256 MiB container under load).
    cache: Cache<String, Bytes>,
    applied: AtomicU64,
    last_source_ms: AtomicI64,
    cache_hits: AtomicU64,
}

type St = State<Arc<AppState>>;

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct ListQuery {
    page_size: Option<i32>,
    page_index: Option<i32>,
    catalog_brand_id: Option<i32>,
    catalog_type_id: Option<i32>,
}

async fn cached<F, Fut>(s: &AppState, key: String, load: F) -> Result<Bytes, StatusCode>
where
    F: FnOnce() -> Fut,
    Fut: std::future::Future<Output = Result<Option<Vec<u8>>, sqlx::Error>>,
{
    let key = format!("{}:{key}", s.generation.load(Ordering::Acquire));
    if let Some(v) = s.cache.get(&key).await {
        s.cache_hits.fetch_add(1, Ordering::Relaxed);
        return Ok(v);
    }
    match load().await {
        Ok(Some(v)) => {
            let v = Bytes::from(v);
            s.cache.insert(key, v.clone()).await;
            Ok(v)
        }
        Ok(None) => Err(StatusCode::NOT_FOUND),
        Err(e) => {
            tracing::error!(error = %e, "query failed");
            Err(StatusCode::SERVICE_UNAVAILABLE)
        }
    }
}

const ITEM_COLS: &str =
    "id, name, description, price, picture_uri, catalog_type_id, catalog_brand_id";

async fn list_items(State(s): St, Query(q): Query<ListQuery>) -> Result<JsonBytes, StatusCode> {
    let size = q.page_size.unwrap_or(0).max(0) as i64;
    let index = q.page_index.unwrap_or(0).max(0) as i64;
    let key = format!(
        "list:{size}:{index}:{:?}:{:?}",
        q.catalog_brand_id, q.catalog_type_id
    );
    let st = s.clone();
    cached(&s, key, || async move {
        let filter = "NOT deleted AND ($1::int IS NULL OR catalog_brand_id = $1) AND ($2::int IS NULL OR catalog_type_id = $2)";
        let total: i64 = sqlx::query_scalar(&format!("SELECT count(*) FROM catalog_item WHERE {filter}"))
            .bind(q.catalog_brand_id).bind(q.catalog_type_id).fetch_one(&st.pool).await?;
        let limit = if size == 0 { i64::MAX } else { size };
        let mut items: Vec<CatalogItemDto> =
            sqlx::query_as(&format!("SELECT {ITEM_COLS} FROM catalog_item WHERE {filter} ORDER BY id LIMIT $3 OFFSET $4"))
                .bind(q.catalog_brand_id).bind(q.catalog_type_id).bind(limit).bind(index * size)
                .fetch_all(&st.pool).await?;
        for i in &mut items {
            i.picture_uri = compose_pic_uri(i.picture_uri.take(), &st.base_url);
        }
        Ok(Some(serde_json::to_vec(&ListPagedCatalogItemResponse { catalog_items: items, page_count: page_count(total, size) }).unwrap()))
    })
    .await
    .map(JsonBytes)
}

async fn get_item(State(s): St, Path(id): Path<i32>) -> Result<JsonBytes, StatusCode> {
    let st = s.clone();
    cached(&s, format!("item:{id}"), || async move {
        let row: Option<CatalogItemDto> = sqlx::query_as(&format!(
            "SELECT {ITEM_COLS} FROM catalog_item WHERE id = $1 AND NOT deleted"
        ))
        .bind(id)
        .fetch_optional(&st.pool)
        .await?;
        Ok(row.map(|mut i| {
            i.picture_uri = compose_pic_uri(i.picture_uri.take(), &st.base_url);
            serde_json::to_vec(&GetByIdCatalogItemResponse { catalog_item: i }).unwrap()
        }))
    })
    .await
    .map(JsonBytes)
}

async fn named(s: Arc<AppState>, table: &'static str) -> Result<Bytes, StatusCode> {
    let st = s.clone();
    cached(&s, table.to_string(), || async move {
        let rows: Vec<NamedDto> = sqlx::query_as(&format!(
            "SELECT id, name FROM {table} WHERE NOT deleted ORDER BY id"
        ))
        .fetch_all(&st.pool)
        .await?;
        Ok(Some(if table == "catalog_brand" {
            serde_json::to_vec(&ListCatalogBrandsResponse {
                catalog_brands: rows,
            })
            .unwrap()
        } else {
            serde_json::to_vec(&ListCatalogTypesResponse {
                catalog_types: rows,
            })
            .unwrap()
        }))
    })
    .await
}

async fn brands(State(s): St) -> Result<JsonBytes, StatusCode> {
    named(s, "catalog_brand").await.map(JsonBytes)
}
async fn types(State(s): St) -> Result<JsonBytes, StatusCode> {
    named(s, "catalog_type").await.map(JsonBytes)
}

fn lag_ms(s: &AppState) -> i64 {
    let last = s.last_source_ms.load(Ordering::Relaxed);
    if last == 0 { -1 } else { now_ms() - last }
}

async fn health(State(s): St) -> Response {
    match sqlx::query("SELECT 1").execute(&s.pool).await {
        Ok(_) => Json(serde_json::json!({"status": "ok", "cdc_applied": s.applied.load(Ordering::Relaxed), "last_change_age_ms": lag_ms(&s)})).into_response(),
        Err(_) => (StatusCode::SERVICE_UNAVAILABLE, "db down").into_response(),
    }
}

async fn metrics(State(s): St) -> impl IntoResponse {
    let body = format!(
        "# TYPE catalog_cdc_applied_total counter\ncatalog_cdc_applied_total {}\n# TYPE catalog_cdc_last_change_age_ms gauge\ncatalog_cdc_last_change_age_ms {}\n# TYPE catalog_cache_hits_total counter\ncatalog_cache_hits_total {}\n",
        s.applied.load(Ordering::Relaxed),
        lag_ms(&s),
        s.cache_hits.load(Ordering::Relaxed)
    );
    ([(header::CONTENT_TYPE, "text/plain; version=0.0.4")], body)
}

fn now_ms() -> i64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_millis() as i64
}

pub fn router(state: Arc<AppState>) -> Router {
    Router::new()
        .route("/api/catalog-items", get(list_items))
        .route("/api/catalog-items/{id}", get(get_item))
        .route("/api/catalog-brands", get(brands))
        .route("/api/catalog-types", get(types))
        .route("/health", get(health))
        .route("/metrics", get(metrics))
        .with_state(state)
}

/// At-least-once consumption (commit after apply) + idempotent apply = each change lands once.
/// Subscribes by pattern: Debezium creates a table's topic only when its first event arrives, and a
/// fixed topic list subscribed earlier would miss it until the next metadata refresh.
async fn run_projector(state: Arc<AppState>, brokers: String, pattern: String) -> Result<()> {
    let consumer: StreamConsumer = ClientConfig::new()
        .set("bootstrap.servers", &brokers)
        .set("group.id", "catalog-projector")
        .set("enable.auto.commit", "false")
        .set("auto.offset.reset", "earliest")
        .set("topic.metadata.refresh.interval.ms", "10000")
        .create()?;
    consumer.subscribe(&[pattern.as_str()])?;
    tracing::info!(%pattern, "projector subscribed");
    loop {
        let msg = match consumer.recv().await {
            Ok(m) => m,
            Err(e) => {
                tracing::warn!(error = %e, "kafka receive failed");
                tokio::time::sleep(Duration::from_secs(1)).await;
                continue;
            }
        };
        if let Some(payload) = msg.payload() {
            match serde_json::from_slice::<projector::Envelope>(payload) {
                Ok(env) => {
                    let change = projector::decode(&env)?;
                    let pos = env.source.position();
                    // Retry the database until it accepts: never commit an offset for a change not applied.
                    loop {
                        match projector::apply(&state.pool, &change, &pos).await {
                            Ok(changed) => {
                                if changed {
                                    state.generation.fetch_add(1, Ordering::AcqRel);
                                }
                                break;
                            }
                            Err(e) => {
                                tracing::warn!(error = %e, "apply failed, retrying");
                                tokio::time::sleep(Duration::from_millis(500)).await;
                            }
                        }
                    }
                    state.applied.fetch_add(1, Ordering::Relaxed);
                    state
                        .last_source_ms
                        .store(env.source.ts_ms, Ordering::Relaxed);
                }
                // A message that is not a change event (schema change, heartbeat) is skipped, not fatal.
                Err(e) => {
                    tracing::warn!(error = %e, offset = msg.offset(), "skipped non-change message")
                }
            }
        } // tombstones (no payload) follow deletes and need nothing
        consumer.commit_message(&msg, CommitMode::Async)?;
    }
}

#[tokio::main]
async fn main() -> Result<()> {
    tracing_subscriber::fmt()
        .with_env_filter(std::env::var("RUST_LOG").unwrap_or_else(|_| "info".into()))
        .init();
    let pool = PgPoolOptions::new()
        .max_connections(20)
        .connect(&std::env::var("DATABASE_URL")?)
        .await?;
    sqlx::migrate!().run(&pool).await?;
    let state = Arc::new(AppState {
        pool,
        base_url: std::env::var("CATALOG_BASE_URL")
            .unwrap_or_else(|_| "http://localhost:8000".into()),
        generation: AtomicU64::new(0),
        cache: Cache::builder()
            .weigher(|k: &String, v: &Bytes| (k.len() + v.len()).try_into().unwrap_or(u32::MAX))
            .max_capacity(32 * 1024 * 1024)
            .time_to_live(Duration::from_secs(300))
            .build(),
        applied: AtomicU64::new(0),
        last_source_ms: AtomicI64::new(0),
        cache_hits: AtomicU64::new(0),
    });
    if let Ok(brokers) = std::env::var("KAFKA_BROKERS") {
        let pattern = std::env::var("CDC_TOPIC_PATTERN")?;
        let st = state.clone();
        tokio::spawn(async move {
            if let Err(e) = run_projector(st, brokers, pattern).await {
                tracing::error!(error = %e, "projector stopped");
                std::process::exit(1);
            }
        });
    }
    let port = std::env::var("PORT").unwrap_or_else(|_| "8080".into());
    let listener = tokio::net::TcpListener::bind(format!("0.0.0.0:{port}")).await?;
    tracing::info!(%port, "catalog listening");
    axum::serve(listener, router(state))
        .with_graceful_shutdown(async {
            tokio::signal::ctrl_c().await.ok();
        })
        .await?;
    Ok(())
}
