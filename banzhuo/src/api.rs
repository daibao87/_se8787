//! Web API 與網頁檔案。這一層只負責 HTTP，規則都在 store、rules 與 split。

use crate::store::{Error, NewExpense, NewPayment, Store, Table};
use axum::{
    extract::{rejection::JsonRejection, DefaultBodyLimit, Path, Request, State},
    http::{header, HeaderValue, StatusCode},
    middleware::{self, Next},
    response::{IntoResponse, Response},
    routing::{delete, get, post},
    Json, Router,
};
use serde::Deserialize;
use serde_json::json;
use std::sync::{Arc, Mutex};

type Shared = State<Arc<Mutex<Store>>>;
type Body<T> = Result<Json<T>, JsonRejection>;

impl IntoResponse for Error {
    fn into_response(self) -> Response {
        let (status, message) = match self {
            Error::Invalid(message) => (StatusCode::UNPROCESSABLE_ENTITY, message),
            Error::NotFound(message) => (StatusCode::NOT_FOUND, message.to_string()),
            Error::Conflict(message) => (StatusCode::CONFLICT, message),
            Error::Database(detail) => {
                eprintln!("資料庫錯誤：{detail}"); // 細節只寫在紀錄，不傳給使用者
                (StatusCode::INTERNAL_SERVER_ERROR, "系統暫時無法處理，請稍後再試".to_string())
            }
        };
        (status, Json(json!({ "error": message }))).into_response()
    }
}

/// 取出 JSON 內容後執行動作，並回傳更新後的整桌資料。
fn run<T>(
    State(store): Shared,
    body: Body<T>,
    status: StatusCode,
    action: impl FnOnce(&mut Store, T) -> Result<Table, Error>,
) -> Response {
    let value = match body {
        Ok(Json(value)) => value,
        Err(error) => {
            let message =
                if error.status() == StatusCode::PAYLOAD_TOO_LARGE { "內容太大" } else { "內容格式不正確" };
            let status = if error.status().is_client_error() { error.status() } else { StatusCode::BAD_REQUEST };
            return (status, Json(json!({ "error": message }))).into_response();
        }
    };
    // 鎖住整個動作：檢查與寫入之間不會被其他請求插入
    let mut store = store.lock().unwrap_or_else(|poisoned| poisoned.into_inner());
    match action(&mut store, value) {
        Ok(table) => (status, Json(table)).into_response(),
        Err(error) => error.into_response(),
    }
}

#[derive(Deserialize)]
struct NewTable {
    name: String,
    members: Vec<String>,
}
#[derive(Deserialize)]
struct NewMember {
    name: String,
}

async fn create_table(state: Shared, body: Body<NewTable>) -> Response {
    run(state, body, StatusCode::CREATED, |store, new| store.create_table(&new.name, &new.members))
}
async fn read_table(state: Shared, Path(id): Path<String>) -> Response {
    run(state, Ok(Json(())), StatusCode::OK, |store, ()| store.table(&id))
}
async fn add_member(state: Shared, Path(id): Path<String>, body: Body<NewMember>) -> Response {
    run(state, body, StatusCode::CREATED, |store, new| store.add_member(&id, &new.name))
}
async fn add_expense(state: Shared, Path(id): Path<String>, body: Body<NewExpense>) -> Response {
    run(state, body, StatusCode::CREATED, |store, new| store.add_expense(&id, new))
}
async fn add_payment(state: Shared, Path(id): Path<String>, body: Body<NewPayment>) -> Response {
    run(state, body, StatusCode::CREATED, |store, new| store.add_payment(&id, new))
}
async fn delete_entry(state: Shared, Path((id, entry)): Path<(String, i64)>) -> Response {
    run(state, Ok(Json(())), StatusCode::OK, |store, ()| store.delete_entry(&id, entry))
}

fn file(kind: &'static str, content: &'static str) -> Response {
    ([(header::CONTENT_TYPE, kind)], content).into_response()
}
async fn page() -> Response {
    file("text/html; charset=utf-8", include_str!("../web/index.html"))
}

async fn headers(request: Request, next: Next) -> Response {
    let mut response = next.run(request).await;
    for (name, value) in [
        ("content-security-policy", "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"),
        ("x-content-type-options", "nosniff"),
        ("referrer-policy", "no-referrer"), // 網址就是鑰匙，不能透過 Referer 外洩
        ("cache-control", "no-store"),
    ] {
        response.headers_mut().insert(name, HeaderValue::from_static(value));
    }
    response
}

pub fn router(store: Store) -> Router {
    Router::new()
        .route("/", get(page))
        .route("/t/{id}", get(page))
        .route("/app.js", get(|| async { file("text/javascript; charset=utf-8", include_str!("../web/app.js")) }))
        .route("/style.css", get(|| async { file("text/css; charset=utf-8", include_str!("../web/style.css")) }))
        .route("/icon.svg", get(|| async { file("image/svg+xml", include_str!("../web/icon.svg")) }))
        .route("/api/health", get(|| async { Json(json!({ "ok": true })) }))
        .route("/api/tables", post(create_table))
        .route("/api/tables/{id}", get(read_table))
        .route("/api/tables/{id}/members", post(add_member))
        .route("/api/tables/{id}/expenses", post(add_expense))
        .route("/api/tables/{id}/payments", post(add_payment))
        .route("/api/tables/{id}/entries/{entry}", delete(delete_entry))
        .fallback(|| async { Error::NotFound("沒有這個網址") })
        .layer(DefaultBodyLimit::max(16 * 1024))
        .layer(middleware::from_fn(headers))
        .with_state(Arc::new(Mutex::new(store)))
}
