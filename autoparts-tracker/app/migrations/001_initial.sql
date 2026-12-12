CREATE TABLE users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    full_name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'manager' CHECK (role IN ('manager', 'admin')),
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    last_login_at TEXT
);

CREATE TABLE orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    client_phone TEXT NOT NULL,
    client_name TEXT,
    part_article TEXT NOT NULL DEFAULT '',
    part_name TEXT NOT NULL DEFAULT '',
    quantity INTEGER NOT NULL DEFAULT 1 CHECK (quantity >= 1),
    price REAL NOT NULL DEFAULT 0 CHECK (price >= 0),
    total_sum REAL NOT NULL DEFAULT 0 CHECK (total_sum >= 0),
    note TEXT,
    status TEXT NOT NULL DEFAULT 'created' CHECK (
        status IN ('created', 'ordered', 'in_transit', 'arrived', 'handed', 'cancelled')
    ),
    supplier TEXT,
    expected_date TEXT,
    status_changed_at TEXT NOT NULL,
    created_by INTEGER NOT NULL REFERENCES users(id),
    updated_at TEXT,
    updated_by INTEGER REFERENCES users(id),
    notified_at TEXT,
    notified_by INTEGER REFERENCES users(id),
    notification_channel TEXT,
    notification_status TEXT,
    notification_error TEXT
);

CREATE INDEX idx_orders_status ON orders(status);
CREATE INDEX idx_orders_created_at ON orders(created_at);
CREATE INDEX idx_orders_status_changed_at ON orders(status_changed_at);
CREATE INDEX idx_orders_notified_at ON orders(notified_at);

CREATE TABLE status_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    from_status TEXT,
    to_status TEXT NOT NULL,
    changed_by INTEGER NOT NULL REFERENCES users(id),
    changed_at TEXT NOT NULL,
    comment TEXT
);

CREATE INDEX idx_status_history_order ON status_history(order_id, changed_at);

CREATE TABLE notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    channel TEXT NOT NULL,
    recipient TEXT NOT NULL,
    message TEXT NOT NULL,
    status TEXT NOT NULL,
    error TEXT,
    provider_message_id TEXT,
    attempt INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    sent_by INTEGER REFERENCES users(id)
);

CREATE INDEX idx_notifications_order ON notifications(order_id, created_at);

CREATE TABLE settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT,
    updated_by INTEGER REFERENCES users(id)
);
