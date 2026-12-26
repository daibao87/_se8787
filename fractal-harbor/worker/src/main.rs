//! 反覆從資料庫領取一塊圖，算完寫回去。沒有對外的網路埠，要加開幾個容器都可以。

use postgres::{Client, Config, NoTls};
use std::time::{Duration, Instant};
use std::{env, error::Error, fs, process, thread};

const GRID: i32 = 8; // 每邊 8 塊
const SIZE: usize = 96; // 每塊 96 x 96 像素

/// SKIP LOCKED 讓多個容器同時領取時不會互相等待，也不會領到同一塊。
/// 領走超過 8 秒還沒交件的，視為那個容器已經掛掉，由別人重做。
const CLAIM: &str = "
    WITH next AS (
        SELECT render_id, n FROM tiles
        WHERE done_at IS NULL AND (claimed_at IS NULL OR claimed_at < now() - interval '8 seconds')
        ORDER BY render_id, n LIMIT 1 FOR UPDATE SKIP LOCKED
    )
    UPDATE tiles t SET worker = $1, claimed_at = now(), attempts = attempts + 1
    FROM next, renders r
    WHERE t.render_id = next.render_id AND t.n = next.n AND r.id = t.render_id
    RETURNING t.render_id, t.n, r.cx, r.cy, r.width, r.max_iter";

/// 每個像素 1 個位元組：0 代表屬於集合，1 到 255 是跳脫速度，由網頁決定顏色。
fn draw(n: i32, cx: f64, cy: f64, width: f64, max_iter: i32) -> Vec<u8> {
    let step = width / (GRID as usize * SIZE) as f64;
    let left = cx - width / 2.0 + (n % GRID) as f64 * SIZE as f64 * step;
    let top = cy - width / 2.0 + (n / GRID) as f64 * SIZE as f64 * step;
    let mut pixels = Vec::with_capacity(SIZE * SIZE);
    for y in 0..SIZE {
        for x in 0..SIZE {
            pixels.push(escape(
                left + (x as f64 + 0.5) * step,
                top + (y as f64 + 0.5) * step,
                max_iter,
            ));
        }
    }
    pixels
}

fn escape(a: f64, b: f64, max_iter: i32) -> u8 {
    let (mut x, mut y) = (0.0_f64, 0.0_f64);
    for i in 0..max_iter {
        let (xx, yy) = (x * x, y * y);
        if xx + yy > 256.0 {
            let smooth = i as f64 + 1.0 - ((xx + yy).ln() / 2.0).log2();
            return 1 + ((smooth.max(0.0).sqrt() * 18.0) as u32 % 255) as u8;
        }
        y = 2.0 * x * y + b;
        x = xx - yy + a;
    }
    0
}

fn connect() -> Result<Client, Box<dyn Error>> {
    let need = |key: &str| env::var(key).map_err(|_| format!("缺少環境變數 {key}"));
    Ok(Config::new()
        .host(&need("PGHOST")?)
        .user(&need("PGUSER")?)
        .password(need("PGPASSWORD")?)
        .dbname(&need("PGDATABASE")?)
        .connect_timeout(Duration::from_secs(3))
        .connect(NoTls)?)
}

fn run(name: &str) -> Result<(), Box<dyn Error>> {
    let mut db = connect()?;
    let claim = db.prepare(CLAIM)?;
    println!("worker {name} 開始工作");
    let mut last_seen: Option<Instant> = None;
    loop {
        if last_seen.is_none_or(|at| at.elapsed() > Duration::from_secs(1)) {
            db.execute(
                "INSERT INTO workers (name) VALUES ($1) ON CONFLICT (name) DO UPDATE SET seen_at = now()",
                &[&name],
            )?;
            last_seen = Some(Instant::now());
        }

        let Some(tile) = db.query_opt(&claim, &[&name])? else {
            thread::sleep(Duration::from_millis(200));
            continue;
        };
        let (render_id, n): (i64, i32) = (tile.get(0), tile.get(1));
        let start = Instant::now();
        let pixels = draw(n, tile.get(2), tile.get(3), tile.get(4), tile.get(5));
        let ms = start.elapsed().as_secs_f64() * 1000.0;

        // 條件包含 worker：如果逾時後已被別人領走，這裡就不會蓋掉對方的結果
        db.execute(
            "UPDATE tiles SET pixels = $3, ms = $4, done_at = now()
             WHERE render_id = $1 AND n = $2 AND worker = $5 AND done_at IS NULL",
            &[&render_id, &n, &pixels, &ms, &name],
        )?;
        db.execute(
            "UPDATE renders SET finished_at = now() WHERE id = $1 AND finished_at IS NULL
             AND NOT EXISTS (SELECT 1 FROM tiles WHERE render_id = $1 AND done_at IS NULL)",
            &[&render_id],
        )?;
    }
}

fn main() {
    let name = fs::read_to_string("/etc/hostname").unwrap_or_default().trim().to_string();
    // 出錯就直接結束，由 docker compose 的 restart: unless-stopped 重新啟動
    if let Err(error) = run(&name) {
        eprintln!("worker {name} 結束：{error}");
        thread::sleep(Duration::from_secs(1));
        process::exit(1);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn origin_is_inside_and_far_away_is_outside() {
        assert_eq!(escape(0.0, 0.0, 1000), 0);
        assert_eq!(escape(-1.0, 0.0, 1000), 0);
        assert_ne!(escape(2.0, 2.0, 1000), 0);
    }

    #[test]
    fn tile_has_expected_size() {
        assert_eq!(draw(63, -0.75, 0.0, 3.0, 50).len(), SIZE * SIZE);
    }
}
