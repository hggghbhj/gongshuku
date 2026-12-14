CREATE TABLE IF NOT EXISTS ft_docs (
  id INTEGER PRIMARY KEY,
  pdf TEXT NOT NULL UNIQUE,
  title TEXT,
  brand TEXT,
  ocr INTEGER DEFAULT 0,
  body TEXT NOT NULL,
  pages TEXT,
  chars INTEGER,
  updated_at TEXT
);
CREATE VIRTUAL TABLE IF NOT EXISTS ft_fts USING fts5(seg, content='', tokenize='unicode61');
CREATE TABLE IF NOT EXISTS ft_queue (
  pdf TEXT PRIMARY KEY,
  status TEXT NOT NULL,
  ts INTEGER NOT NULL,
  note TEXT
);
CREATE INDEX IF NOT EXISTS idx_ft_queue_status ON ft_queue(status);
