-- up
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    total_cents INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'PENDING'
);
CREATE INDEX IF NOT EXISTS idx_orders_user_id ON orders(user_id);

-- down
DROP INDEX IF EXISTS idx_orders_user_id;
DROP TABLE IF EXISTS orders;
