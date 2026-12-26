//! 資料存取（SQLite）。每一桌用隨機代碼識別，知道網址的人就能查看與修改。

use crate::{rules, split};
use rusqlite::{params, Connection, OptionalExtension};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, HashMap};

#[derive(Debug, PartialEq)]
pub enum Error {
    Invalid(String),
    NotFound(&'static str),
    Conflict(String),
    Database(String),
}

impl From<rusqlite::Error> for Error {
    fn from(error: rusqlite::Error) -> Self {
        Error::Database(error.to_string())
    }
}
impl From<String> for Error {
    fn from(message: String) -> Self {
        Error::Invalid(message)
    }
}
type Result<T> = std::result::Result<T, Error>;

#[derive(Debug, Serialize)]
pub struct Table {
    pub id: String,
    pub name: String,
    pub members: Vec<Member>,
    pub entries: Vec<Entry>,
    pub transfers: Vec<split::Transfer>,
    pub total: i64,
}

#[derive(Debug, Serialize)]
pub struct Member {
    pub id: i64,
    pub name: String,
    /// 正數：別人欠他；負數：他欠別人
    pub balance: i64,
}

/// 一筆帳。還款也是一筆帳：付款人代替收款人付了全額，餘額自然會抵銷。
#[derive(Debug, Serialize)]
pub struct Entry {
    pub id: i64,
    pub kind: String,
    pub title: String,
    pub amount: i64,
    pub payer: i64,
    pub shares: Vec<Share>,
}

#[derive(Debug, Serialize, PartialEq)]
pub struct Share {
    pub member: i64,
    pub amount: i64,
}

#[derive(Debug, Deserialize)]
pub struct NewExpense {
    pub title: String,
    pub amount: i64,
    pub payer: i64,
    /// 成員編號 -> 份數。沒有列出的人不用分攤
    pub weights: BTreeMap<i64, i64>,
}

#[derive(Debug, Deserialize)]
pub struct NewPayment {
    pub from: i64,
    pub to: i64,
    pub amount: i64,
}

pub struct Store {
    db: Connection,
}

impl Store {
    /// path 是 ":memory:" 時資料只存在記憶體，測試用。
    pub fn open(path: &str) -> Result<Self> {
        let db = Connection::open(path)?;
        db.execute_batch(
            "PRAGMA foreign_keys = ON;
             CREATE TABLE IF NOT EXISTS tables (
                 id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
             );
             CREATE TABLE IF NOT EXISTS members (
                 id INTEGER PRIMARY KEY, table_id TEXT NOT NULL REFERENCES tables(id) ON DELETE CASCADE,
                 name TEXT NOT NULL, UNIQUE (table_id, name)
             );
             CREATE TABLE IF NOT EXISTS entries (
                 id INTEGER PRIMARY KEY AUTOINCREMENT, table_id TEXT NOT NULL REFERENCES tables(id) ON DELETE CASCADE,
                 kind TEXT NOT NULL CHECK (kind IN ('expense', 'payment')), title TEXT NOT NULL,
                 amount INTEGER NOT NULL CHECK (amount > 0), payer INTEGER NOT NULL REFERENCES members(id)
             );
             CREATE INDEX IF NOT EXISTS entries_by_table ON entries(table_id);
             CREATE TABLE IF NOT EXISTS shares (
                 entry_id INTEGER NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
                 member_id INTEGER NOT NULL REFERENCES members(id), amount INTEGER NOT NULL CHECK (amount >= 0),
                 PRIMARY KEY (entry_id, member_id)
             );",
        )?;
        Ok(Self { db })
    }

    pub fn create_table(&mut self, name: &str, members: &[String]) -> Result<Table> {
        let name = rules::text(name, "這一桌的名稱", 40)?;
        let members = rules::members(members)?;
        let id = random_id()?;
        let tx = self.db.transaction()?;
        tx.execute("INSERT INTO tables (id, name) VALUES (?1, ?2)", [&id, &name])?;
        for member in members {
            tx.execute("INSERT INTO members (table_id, name) VALUES (?1, ?2)", [&id, &member])?;
        }
        tx.commit()?;
        self.table(&id)
    }

    pub fn table(&self, id: &str) -> Result<Table> {
        let name: String = self
            .db
            .query_row("SELECT name FROM tables WHERE id = ?1", [id], |row| row.get(0))
            .optional()?
            .ok_or(Error::NotFound("找不到這一桌，請確認網址是否完整"))?;

        let mut shares: HashMap<i64, Vec<Share>> = HashMap::new();
        let mut statement = self.db.prepare(
            "SELECT s.entry_id, s.member_id, s.amount FROM shares s JOIN entries e ON e.id = s.entry_id
             WHERE e.table_id = ?1 ORDER BY s.member_id",
        )?;
        let mut rows = statement.query([id])?;
        while let Some(row) = rows.next()? {
            let share = Share { member: row.get(1)?, amount: row.get(2)? };
            shares.entry(row.get(0)?).or_default().push(share);
        }

        let entries = self
            .db
            .prepare("SELECT id, kind, title, amount, payer FROM entries WHERE table_id = ?1 ORDER BY id DESC")?
            .query_map([id], |row| {
                let id = row.get(0)?;
                Ok(Entry {
                    id,
                    kind: row.get(1)?,
                    title: row.get(2)?,
                    amount: row.get(3)?,
                    payer: row.get(4)?,
                    shares: shares.remove(&id).unwrap_or_default(),
                })
            })?
            .collect::<rusqlite::Result<Vec<_>>>()?;

        let mut balances: HashMap<i64, i64> = HashMap::new();
        for entry in &entries {
            *balances.entry(entry.payer).or_default() += entry.amount;
            for share in &entry.shares {
                *balances.entry(share.member).or_default() -= share.amount;
            }
        }
        let members = self
            .db
            .prepare("SELECT id, name FROM members WHERE table_id = ?1 ORDER BY id")?
            .query_map([id], |row| {
                let id = row.get(0)?;
                Ok(Member { id, name: row.get(1)?, balance: balances.get(&id).copied().unwrap_or(0) })
            })?
            .collect::<rusqlite::Result<Vec<_>>>()?;

        let pairs: Vec<(i64, i64)> = members.iter().map(|m| (m.id, m.balance)).collect();
        Ok(Table {
            id: id.to_string(),
            name,
            transfers: split::settle(&pairs),
            total: entries.iter().filter(|e| e.kind == "expense").map(|e| e.amount).sum(),
            members,
            entries,
        })
    }

    pub fn add_member(&mut self, id: &str, name: &str) -> Result<Table> {
        let mut names: Vec<String> = self.table(id)?.members.into_iter().map(|m| m.name).collect();
        names.push(name.to_string());
        let names = rules::members(&names)?;
        self.db.execute("INSERT INTO members (table_id, name) VALUES (?1, ?2)", [id, names.last().unwrap()])?;
        self.table(id)
    }

    pub fn add_expense(&mut self, id: &str, new: NewExpense) -> Result<Table> {
        let table = self.table(id)?;
        let title = rules::text(&new.title, "項目", 40)?;
        let amount = rules::amount(new.amount)?;
        if new.weights.is_empty() {
            return Err(Error::Invalid("至少要有一個人分攤".into()));
        }
        if new.weights.values().any(|w| !(1..=rules::MAX_WEIGHT).contains(w)) {
            return Err(Error::Invalid(format!("份數要在 1 到 {} 之間", rules::MAX_WEIGHT)));
        }
        let known = |member: &i64| table.members.iter().any(|m| m.id == *member);
        if !known(&new.payer) || !new.weights.keys().all(known) {
            return Err(Error::Invalid("付款人或分攤的人不在這一桌".into()));
        }
        let weights: Vec<i64> = new.weights.values().copied().collect();
        let turn = table.entries.iter().filter(|e| e.kind == "expense").count();
        let amounts = split::split(amount, &weights, turn);
        let shares: Vec<(i64, i64)> = new.weights.keys().copied().zip(amounts).collect();
        self.insert_entry(id, "expense", &title, amount, new.payer, &shares)
    }

    pub fn add_payment(&mut self, id: &str, new: NewPayment) -> Result<Table> {
        let table = self.table(id)?;
        let amount = rules::amount(new.amount)?;
        // 只接受目前建議的還款。重複點擊或畫面過期時會被擋下，不會記成付了兩次
        let wanted = split::Transfer { from: new.from, to: new.to, amount };
        if !table.transfers.contains(&wanted) {
            return Err(Error::Conflict("帳目已經更新，請重新確認要付的金額".into()));
        }
        self.insert_entry(id, "payment", "還款", amount, new.from, &[(new.to, amount)])
    }

    fn insert_entry(
        &mut self,
        id: &str,
        kind: &str,
        title: &str,
        amount: i64,
        payer: i64,
        shares: &[(i64, i64)],
    ) -> Result<Table> {
        let tx = self.db.transaction()?;
        tx.execute(
            "INSERT INTO entries (table_id, kind, title, amount, payer) VALUES (?1, ?2, ?3, ?4, ?5)",
            params![id, kind, title, amount, payer],
        )?;
        let entry = tx.last_insert_rowid();
        for (member, share) in shares {
            tx.execute("INSERT INTO shares VALUES (?1, ?2, ?3)", [entry, *member, *share])?;
        }
        tx.commit()?;
        self.table(id)
    }

    pub fn delete_entry(&mut self, id: &str, entry: i64) -> Result<Table> {
        self.table(id)?;
        let deleted = self.db.execute("DELETE FROM entries WHERE id = ?1 AND table_id = ?2", params![entry, id])?;
        if deleted == 0 {
            return Err(Error::NotFound("找不到這筆帳，可能已經被刪除"));
        }
        self.table(id)
    }
}

/// 128 位元的隨機代碼，無法猜到別人的網址。
fn random_id() -> Result<String> {
    let mut bytes = [0u8; 16];
    getrandom::fill(&mut bytes).map_err(|error| Error::Database(error.to_string()))?;
    Ok(bytes.iter().map(|byte| format!("{byte:02x}")).collect())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn setup(names: &[&str]) -> (Store, String, Vec<i64>) {
        let mut store = Store::open(":memory:").unwrap();
        let names: Vec<String> = names.iter().map(|n| n.to_string()).collect();
        let table = store.create_table("海產店", &names).unwrap();
        let ids = table.members.iter().map(|m| m.id).collect();
        (store, table.id, ids)
    }

    fn expense(amount: i64, payer: i64, members: &[i64]) -> NewExpense {
        NewExpense { title: "晚餐".into(), amount, payer, weights: members.iter().map(|m| (*m, 1)).collect() }
    }

    fn balances(table: &Table) -> Vec<i64> {
        table.members.iter().map(|m| m.balance).collect()
    }

    #[test]
    fn expense_changes_balances() {
        let (mut store, id, m) = setup(&["甲", "乙", "丙"]);
        let table = store.add_expense(&id, expense(900, m[0], &m)).unwrap();
        assert_eq!(balances(&table), [600, -300, -300]);
        assert_eq!(table.total, 900);
        // 付款人自己不分攤
        let table = store.add_expense(&id, expense(100, m[1], &[m[2]])).unwrap();
        assert_eq!(balances(&table), [600, -200, -400]);
    }

    #[test]
    fn remainder_rotates_between_expenses() {
        let (mut store, id, m) = setup(&["甲", "乙", "丙"]);
        for _ in 0..3 {
            store.add_expense(&id, expense(100, m[0], &m)).unwrap();
        }
        // 每人各多付一次 1 元，所以三筆之後完全公平
        assert_eq!(balances(&store.table(&id).unwrap()), [200, -100, -100]);
    }

    #[test]
    fn payment_settles_and_cannot_be_repeated() {
        let (mut store, id, m) = setup(&["甲", "乙"]);
        store.add_expense(&id, expense(500, m[0], &m)).unwrap();
        let pay = || NewPayment { from: m[1], to: m[0], amount: 250 };
        let table = store.add_payment(&id, pay()).unwrap();
        assert_eq!(balances(&table), [0, 0]);
        assert!(table.transfers.is_empty());
        assert_eq!(table.total, 500); // 還款不算新的花費
        assert!(matches!(store.add_payment(&id, pay()), Err(Error::Conflict(_))));
    }

    #[test]
    fn deleting_restores_balances() {
        let (mut store, id, m) = setup(&["甲", "乙"]);
        let entry = store.add_expense(&id, expense(500, m[0], &m)).unwrap().entries[0].id;
        assert_eq!(balances(&store.delete_entry(&id, entry).unwrap()), [0, 0]);
        assert!(matches!(store.delete_entry(&id, entry), Err(Error::NotFound(_))));
    }

    #[test]
    fn tables_are_isolated() {
        let (mut store, first, m) = setup(&["甲", "乙"]);
        let second = store.create_table("另一桌", &["丙".into(), "丁".into()]).unwrap();
        let stranger = second.members[0].id;
        assert!(matches!(store.add_expense(&first, expense(10, stranger, &m)), Err(Error::Invalid(_))));
        assert!(matches!(store.add_expense(&first, expense(10, m[0], &[stranger])), Err(Error::Invalid(_))));
        let entry = store.add_expense(&first, expense(10, m[0], &m)).unwrap().entries[0].id;
        assert!(matches!(store.delete_entry(&second.id, entry), Err(Error::NotFound(_))));
        assert_eq!(store.table(&first).unwrap().entries.len(), 1);
    }

    #[test]
    fn rejects_bad_weights() {
        let (mut store, id, m) = setup(&["甲", "乙"]);
        for weights in [vec![], vec![(m[0], 0)], vec![(m[0], -1)], vec![(m[0], 101)]] {
            let new = NewExpense { weights: weights.into_iter().collect(), ..expense(10, m[0], &[]) };
            assert!(matches!(store.add_expense(&id, new), Err(Error::Invalid(_))));
        }
    }

    #[test]
    fn ids_are_long_and_unique() {
        let ids: std::collections::HashSet<String> = (0..100).map(|_| random_id().unwrap()).collect();
        assert_eq!(ids.len(), 100);
        assert!(ids.iter().all(|id| id.len() == 32));
    }
}
