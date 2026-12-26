mod api;
mod rules;
mod split;
mod store;

use std::env;

#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    let setting = |key: &str, default: &str| env::var(key).unwrap_or_else(|_| default.to_string());
    let path = setting("DATABASE", "banzhuo.db");
    let store = store::Store::open(&path).map_err(|error| format!("無法開啟資料庫 {path}：{error:?}"))?;

    // PORT=0 會由系統挑一個沒人用的埠，測試時不會互相衝突
    let address = format!("{}:{}", setting("HOST", "127.0.0.1"), setting("PORT", "3000"));
    let listener =
        tokio::net::TcpListener::bind(&address).await.map_err(|error| format!("無法使用 {address}：{error}"))?;
    println!("http://{}", listener.local_addr()?);

    axum::serve(listener, api::router(store))
        .with_graceful_shutdown(async {
            let _ = tokio::signal::ctrl_c().await;
        })
        .await?;
    Ok(())
}
