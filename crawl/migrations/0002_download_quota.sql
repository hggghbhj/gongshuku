-- 匿名下载额度：按北京时间日期 + IP 哈希做原子计数
CREATE TABLE IF NOT EXISTS download_quota (
  day TEXT NOT NULL,
  ip_hash TEXT NOT NULL,
  used INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL DEFAULT (datetime('now')),
  PRIMARY KEY (day, ip_hash)
);
CREATE INDEX IF NOT EXISTS idx_download_quota_day ON download_quota(day);
