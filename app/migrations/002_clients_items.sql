-- Многопозиционные заказы, клиенты, оплата и архив.
-- Миграция сохраняет ранее созданные однопозиционные заказы.

CREATE TABLE clients (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL,
    phone TEXT NOT NULL UNIQUE,
    vin TEXT NOT NULL DEFAULT '',
    car_body TEXT NOT NULL DEFAULT '',
    note TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX idx_clients_name ON clients(full_name);
CREATE INDEX idx_clients_phone ON clients(phone);

CREATE TABLE client_cars (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    client_id INTEGER NOT NULL REFERENCES clients(id) ON DELETE CASCADE,
    vin TEXT NOT NULL DEFAULT '',
    car_body TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE INDEX idx_client_cars_client ON client_cars(client_id);

CREATE TABLE order_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    position INTEGER NOT NULL DEFAULT 0,
    part_article TEXT NOT NULL DEFAULT '',
    part_name TEXT NOT NULL DEFAULT '',
    quantity INTEGER NOT NULL DEFAULT 1 CHECK (quantity >= 1),
    price REAL NOT NULL DEFAULT 0 CHECK (price >= 0),
    line_total REAL NOT NULL DEFAULT 0 CHECK (line_total >= 0),
    status TEXT NOT NULL DEFAULT 'in_transit' CHECK (
        status IN ('in_transit', 'arrived', 'handed', 'cancelled')
    ),
    status_changed_at TEXT NOT NULL,
    note TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT,
    notified_at TEXT,
    notified_by INTEGER REFERENCES users(id),
    notification_channel TEXT,
    notification_status TEXT,
    notification_error TEXT
);

CREATE INDEX idx_order_items_order ON order_items(order_id, position);
CREATE INDEX idx_order_items_status ON order_items(status);

ALTER TABLE notifications ADD COLUMN item_id INTEGER REFERENCES order_items(id);

ALTER TABLE orders ADD COLUMN client_id INTEGER REFERENCES clients(id);
ALTER TABLE orders ADD COLUMN vehicle_vin TEXT NOT NULL DEFAULT '';
ALTER TABLE orders ADD COLUMN vehicle_body TEXT NOT NULL DEFAULT '';
ALTER TABLE orders ADD COLUMN paid_amount REAL NOT NULL DEFAULT 0 CHECK (paid_amount >= 0);
ALTER TABLE orders ADD COLUMN is_fully_paid INTEGER NOT NULL DEFAULT 0;
ALTER TABLE orders ADD COLUMN debt REAL NOT NULL DEFAULT 0;
ALTER TABLE orders ADD COLUMN archived_at TEXT;

CREATE INDEX idx_orders_client ON orders(client_id);

-- Переносим старые заказы в клиентскую базу.
INSERT INTO clients (full_name, phone, vin, car_body, note, created_at)
SELECT
    COALESCE(NULLIF(TRIM(client_name), ''), 'Клиент ' || client_phone),
    client_phone,
    '',
    '',
    '',
    MIN(created_at)
FROM orders
GROUP BY client_phone;

UPDATE orders
SET client_id = (
    SELECT c.id FROM clients c WHERE c.phone = orders.client_phone
)
WHERE client_id IS NULL;

-- Каждый старый заказ превращается в одну позицию.
INSERT INTO order_items (
    order_id, position, part_article, part_name, quantity, price, line_total,
    status, status_changed_at, note, created_at,
    notified_at, notified_by, notification_channel, notification_status, notification_error
)
SELECT
    o.id,
    0,
    COALESCE(o.part_article, ''),
    COALESCE(o.part_name, ''),
    o.quantity,
    o.price,
    ROUND(o.price * o.quantity, 2),
    CASE o.status
        WHEN 'handed' THEN 'handed'
        WHEN 'cancelled' THEN 'cancelled'
        WHEN 'arrived' THEN 'arrived'
        ELSE 'in_transit'
    END,
    o.status_changed_at,
    '',
    o.created_at,
    CASE WHEN o.status = 'arrived' THEN o.notified_at END,
    CASE WHEN o.status = 'arrived' THEN o.notified_by END,
    CASE WHEN o.status = 'arrived' THEN o.notification_channel END,
    CASE WHEN o.status = 'arrived' THEN o.notification_status END,
    CASE WHEN o.status = 'arrived' THEN o.notification_error END
FROM orders o
WHERE NOT EXISTS (
    SELECT 1 FROM order_items i WHERE i.order_id = o.id
);

-- Новая история статусов: и заказ, и отдельные позиции.
ALTER TABLE status_history RENAME TO status_history_legacy;
DROP INDEX IF EXISTS idx_status_history_order;

CREATE TABLE status_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entity_type TEXT NOT NULL CHECK (entity_type IN ('order', 'item')),
    entity_id INTEGER NOT NULL,
    from_status TEXT,
    to_status TEXT NOT NULL,
    changed_by INTEGER NOT NULL REFERENCES users(id),
    changed_at TEXT NOT NULL,
    comment TEXT
);

INSERT INTO status_history (
    id, entity_type, entity_id, from_status, to_status, changed_by, changed_at, comment
)
SELECT
    id, 'order', order_id, from_status, to_status, changed_by, changed_at, comment
FROM status_history_legacy;

DROP TABLE status_history_legacy;

CREATE INDEX idx_status_history_entity
    ON status_history(entity_type, entity_id, changed_at);

-- Пересчитываем суммы и общий статус по позициям.
UPDATE orders
SET total_sum = COALESCE((
    SELECT ROUND(SUM(i.line_total), 2)
    FROM order_items i
    WHERE i.order_id = orders.id
), 0);

UPDATE orders
SET status = CASE
    WHEN NOT EXISTS (
        SELECT 1 FROM order_items i
        WHERE i.order_id = orders.id AND i.status != 'cancelled'
    ) THEN 'cancelled'
    WHEN EXISTS (
        SELECT 1 FROM order_items i
        WHERE i.order_id = orders.id AND i.status = 'in_transit'
    ) THEN 'in_transit'
    WHEN EXISTS (
        SELECT 1 FROM order_items i
        WHERE i.order_id = orders.id AND i.status = 'arrived'
    ) THEN 'arrived'
    ELSE 'handed'
END;

UPDATE orders
SET debt = ROUND(total_sum - paid_amount, 2),
    is_fully_paid = CASE WHEN paid_amount + 0.005 >= total_sum THEN 1 ELSE 0 END;
