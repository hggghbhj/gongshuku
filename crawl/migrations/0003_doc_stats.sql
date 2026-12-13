-- 文档匿名热度：浏览/下载次数按 PDF 地址哈希聚合，不保存访客身份
CREATE TABLE IF NOT EXISTS doc_stats (
  doc_key TEXT PRIMARY KEY,
  pdf TEXT NOT NULL DEFAULT '',
  title TEXT NOT NULL DEFAULT '',
  brand TEXT NOT NULL DEFAULT '',
  views INTEGER NOT NULL DEFAULT 0,
  downloads INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_doc_stats_heat ON doc_stats(views, downloads);
CREATE INDEX IF NOT EXISTS idx_doc_stats_updated ON doc_stats(updated_at);
