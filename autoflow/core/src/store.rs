use crate::model::{now, Flow, Run, Settings, Step};
use crate::Result;
use rusqlite::{params, Connection, OptionalExtension};
use serde::{de::DeserializeOwned, Serialize};
use std::{
    path::Path,
    sync::{Mutex, MutexGuard},
    time::Duration,
};

pub struct Store(Mutex<Connection>);

impl Store {
    pub fn open(path: &Path) -> Result<Self> {
        let db = Connection::open(path).map_err(db_error)?;
        db.busy_timeout(Duration::from_secs(5)).map_err(db_error)?;
        db.execute_batch("PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON;
            CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY CHECK(id=1), json TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS flows (id TEXT PRIMARY KEY, updated TEXT NOT NULL, json TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, flow_id TEXT NOT NULL, flow_name TEXT NOT NULL,
                simulation INTEGER NOT NULL, trigger TEXT NOT NULL, status TEXT NOT NULL,
                started TEXT NOT NULL, finished TEXT, detail TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS runs_started ON runs(started DESC);
            CREATE TABLE IF NOT EXISTS steps (seq INTEGER PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE, json TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS steps_run ON steps(run_id, seq);
            CREATE TABLE IF NOT EXISTS schedules (flow_id TEXT NOT NULL, node_id TEXT NOT NULL, date TEXT NOT NULL, PRIMARY KEY(flow_id,node_id));").map_err(db_error)?;
        db.execute("UPDATE runs SET status='interrupted', finished=?1, detail='O AutoFlow foi fechado durante a execução.' WHERE status='running'", [now()]).map_err(db_error)?;
        Ok(Self(Mutex::new(db)))
    }
    fn db(&self) -> Result<MutexGuard<'_, Connection>> {
        self.0
            .lock()
            .map_err(|_| "Banco de dados indisponível.".into())
    }
    pub fn settings(&self) -> Result<Settings> {
        let value: Option<String> = self
            .db()?
            .query_row("SELECT json FROM settings WHERE id=1", [], |row| row.get(0))
            .optional()
            .map_err(db_error)?;
        value.map_or_else(|| Ok(Settings::default()), |value| decode(&value))
    }
    pub fn save_settings(&self, settings: &Settings, invalidate: bool) -> Result<()> {
        let mut db = self.db()?;
        let tx = db.transaction().map_err(db_error)?;
        if invalidate {
            let flows = {
                let mut statement = tx.prepare("SELECT json FROM flows").map_err(db_error)?;
                let rows = statement
                    .query_map([], |r| r.get::<_, String>(0))
                    .map_err(db_error)?;
                rows.collect::<rusqlite::Result<Vec<_>>>()
                    .map_err(db_error)?
            };
            for json in flows {
                let mut flow: Flow = decode(&json)?;
                if flow.destructive() && flow.approved_revision.is_some() {
                    flow.enabled = false;
                    flow.approved_revision = None;
                    flow.updated_at = now();
                    write_flow(&tx, &flow)?;
                }
            }
        }
        tx.execute(
            "INSERT INTO settings VALUES(1,?1) ON CONFLICT(id) DO UPDATE SET json=excluded.json",
            [encode(settings)?],
        )
        .map_err(db_error)?;
        tx.commit().map_err(db_error)
    }
    pub fn flows(&self) -> Result<Vec<Flow>> {
        let db = self.db()?;
        let mut statement = db
            .prepare("SELECT json FROM flows ORDER BY updated DESC, id")
            .map_err(db_error)?;
        let rows = statement
            .query_map([], |r| r.get::<_, String>(0))
            .map_err(db_error)?;
        rows.map(|row| decode(&row.map_err(db_error)?)).collect()
    }
    pub fn flow(&self, id: &str) -> Result<Option<Flow>> {
        let value: Option<String> = self
            .db()?
            .query_row("SELECT json FROM flows WHERE id=?1", [id], |row| row.get(0))
            .optional()
            .map_err(db_error)?;
        value.map(|value| decode(&value)).transpose()
    }
    pub fn save_flow(&self, flow: &Flow) -> Result<()> {
        write_flow(&*self.db()?, flow)
    }
    pub fn delete_flow(&self, id: &str) -> Result<()> {
        let mut db = self.db()?;
        let tx = db.transaction().map_err(db_error)?;
        tx.execute("DELETE FROM flows WHERE id=?1", [id])
            .map_err(db_error)?;
        tx.execute("DELETE FROM schedules WHERE flow_id=?1", [id])
            .map_err(db_error)?;
        tx.commit().map_err(db_error)
    }
    pub fn create_run(&self, run: &Run, schedule: Option<(&str, &str)>) -> Result<bool> {
        let mut db = self.db()?;
        let tx = db.transaction().map_err(db_error)?;
        if let Some((node, date)) = schedule {
            let changed = tx.execute("INSERT INTO schedules VALUES(?1,?2,?3)
                ON CONFLICT(flow_id,node_id) DO UPDATE SET date=excluded.date WHERE schedules.date < excluded.date",
                params![run.flow_id, node, date]).map_err(db_error)?;
            if changed == 0 {
                return Ok(false);
            }
        }
        tx.execute(
            "INSERT INTO runs VALUES (?1,?2,?3,?4,?5,?6,?7,?8,?9)",
            params![
                run.id,
                run.flow_id,
                run.flow_name,
                run.simulation,
                run.trigger,
                run.status,
                run.started_at,
                run.finished_at,
                run.detail
            ],
        )
        .map_err(db_error)?;
        tx.commit().map_err(db_error)?;
        Ok(true)
    }
    pub fn finish(&self, id: &str, status: &str, detail: &str) -> Result<()> {
        self.db()?
            .execute(
                "UPDATE runs SET status=?1, detail=?2, finished=?3 WHERE id=?4",
                params![status, detail, now(), id],
            )
            .map_err(db_error)?;
        Ok(())
    }
    pub fn log(&self, run_id: &str, step: &Step) -> Result<()> {
        self.db()?
            .execute(
                "INSERT INTO steps (run_id,json) VALUES(?1,?2)",
                params![run_id, encode(step)?],
            )
            .map_err(db_error)?;
        Ok(())
    }
    pub fn steps(&self, run_id: &str) -> Result<Vec<Step>> {
        let db = self.db()?;
        let mut statement = db
            .prepare("SELECT json FROM steps WHERE run_id=?1 ORDER BY seq")
            .map_err(db_error)?;
        let rows = statement
            .query_map([run_id], |r| r.get::<_, String>(0))
            .map_err(db_error)?;
        rows.map(|row| decode(&row.map_err(db_error)?)).collect()
    }
    pub fn runs(&self, limit: u32, before: Option<&str>) -> Result<Vec<Run>> {
        let db = self.db()?;
        let mut statement = db.prepare("SELECT * FROM runs WHERE (?2 IS NULL OR started < ?2) ORDER BY started DESC LIMIT ?1").map_err(db_error)?;
        let rows = statement
            .query_map(params![limit.clamp(1, 100), before], |r| {
                Ok(Run {
                    id: r.get(0)?,
                    flow_id: r.get(1)?,
                    flow_name: r.get(2)?,
                    simulation: r.get(3)?,
                    trigger: r.get(4)?,
                    status: r.get(5)?,
                    started_at: r.get(6)?,
                    finished_at: r.get(7)?,
                    detail: r.get(8)?,
                })
            })
            .map_err(db_error)?;
        rows.collect::<rusqlite::Result<Vec<_>>>().map_err(db_error)
    }
    pub fn counts(&self, since: &str) -> Result<(i64, i64)> {
        self.db()?
            .query_row(
                "SELECT COUNT(*), COUNT(CASE status WHEN 'success' THEN 1 END) FROM runs
            WHERE simulation=0 AND started>=?1 AND status!='running'",
                [since],
                |r| Ok((r.get(0)?, r.get(1)?)),
            )
            .map_err(db_error)
    }
}
fn write_flow(db: &Connection, flow: &Flow) -> Result<()> {
    db.execute("INSERT INTO flows VALUES(?1,?2,?3) ON CONFLICT(id) DO UPDATE SET updated=excluded.updated,json=excluded.json",
        params![flow.id, flow.updated_at, encode(flow)?]).map_err(db_error)?;
    Ok(())
}
fn db_error(error: rusqlite::Error) -> String {
    format!("Banco de dados local: {error}")
}
fn encode(value: &impl Serialize) -> Result<String> {
    serde_json::to_string(value).map_err(|e| format!("JSON inválido: {e}"))
}
fn decode<T: DeserializeOwned>(value: &str) -> Result<T> {
    serde_json::from_str(value).map_err(|e| format!("JSON inválido: {e}"))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::model::Kind;

    #[test]
    fn daily_claim_and_history_survive_restart() {
        let tmp = tempfile::tempdir().unwrap();
        let path = tmp.path().join("test.db");
        let store = Store::open(&path).unwrap();
        let mut run = Run {
            id: "r".into(),
            flow_id: "f".into(),
            flow_name: "Exemplo".into(),
            simulation: false,
            trigger: "Horário".into(),
            status: "running".into(),
            started_at: now(),
            finished_at: None,
            detail: String::new(),
        };
        assert!(store.create_run(&run, Some(("n", "2026-01-01"))).unwrap());
        store
            .log(
                "r",
                &Step {
                    at: now(),
                    node_id: "n".into(),
                    kind: Kind::Schedule,
                    status: "success".into(),
                    message: "ok".into(),
                },
            )
            .unwrap();
        drop(store);
        let store = Store::open(&path).unwrap();
        assert_eq!(store.runs(10, None).unwrap()[0].status, "interrupted");
        assert_eq!(store.steps("r").unwrap().len(), 1);
        run.id = "r2".into();
        assert!(!store.create_run(&run, Some(("n", "2026-01-01"))).unwrap());
        assert!(store.create_run(&run, Some(("n", "2026-01-02"))).unwrap());
    }
}
