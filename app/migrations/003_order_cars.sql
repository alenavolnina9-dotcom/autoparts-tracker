-- Выбор автомобиля из «гаража» клиента при оформлении заказа.
-- Старые заказы сохраняют VIN/кузов в собственных полях orders.

ALTER TABLE orders
    ADD COLUMN client_car_id INTEGER REFERENCES client_cars(id) ON DELETE SET NULL;

CREATE INDEX idx_orders_client_car ON orders(client_car_id);
