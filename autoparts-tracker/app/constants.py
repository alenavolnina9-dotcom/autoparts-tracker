from __future__ import annotations

# Статусы позиций заказа. В базе хранятся английские коды, в интерфейсе — русские подписи.
STATUS_TRANSIT = "in_transit"
STATUS_ARRIVED = "arrived"
STATUS_HANDED = "handed"
STATUS_CANCELLED = "cancelled"

# Устаревшие статусы заказа из первой версии. Нужны только для отображения истории.
STATUS_CREATED = "created"
STATUS_ORDERED = "ordered"

ITEM_STATUS_CHOICES = [
    (STATUS_TRANSIT, "В пути"),
    (STATUS_ARRIVED, "Поступило"),
    (STATUS_HANDED, "Выдано"),
    (STATUS_CANCELLED, "Отменено"),
]

ITEM_STATUS_LABELS = dict(ITEM_STATUS_CHOICES)
ITEM_STATUS_VALUES = {value for value, _ in ITEM_STATUS_CHOICES}

# Статус заказа вычисляется из статусов позиций, поэтому набор тот же.
ORDER_STATUS_CHOICES = ITEM_STATUS_CHOICES
ORDER_STATUS_LABELS = ITEM_STATUS_LABELS
ORDER_STATUS_VALUES = ITEM_STATUS_VALUES

# Обратная совместимость: многие модули и шаблоны используют короткие имена.
STATUS_CHOICES = ORDER_STATUS_CHOICES
STATUS_LABELS = {
    **ORDER_STATUS_LABELS,
    STATUS_CREATED: "Создан",
    STATUS_ORDERED: "Заказан у поставщика",
}
STATUS_VALUES = ORDER_STATUS_VALUES
STATUS_CLASSES = {
    STATUS_TRANSIT: "status-transit",
    STATUS_ARRIVED: "status-arrived",
    STATUS_HANDED: "status-handed",
    STATUS_CANCELLED: "status-cancelled",
    STATUS_CREATED: "status-created",
    STATUS_ORDERED: "status-ordered",
}

STATUS_HINTS = {
    STATUS_TRANSIT: "Запчасть едет в магазин",
    STATUS_ARRIVED: "Клиента нужно уведомить и пригласить за запчастью",
    STATUS_HANDED: "Позиция выдана клиенту",
    STATUS_CANCELLED: "Позиция отменена",
    STATUS_CREATED: "Заказ оформлен",
    STATUS_ORDERED: "Заказ передан поставщику",
}

# Приоритет при вычислении статуса всего заказа: чем раньше в списке, тем выше приоритет.
ORDER_STATUS_PRIORITY = [
    STATUS_TRANSIT,
    STATUS_ARRIVED,
    STATUS_HANDED,
    STATUS_CANCELLED,
]

ARCHIVE_DAYS = 90

ROLE_MANAGER = "manager"
ROLE_ADMIN = "admin"
ROLE_LABELS = {
    ROLE_MANAGER: "Менеджер",
    ROLE_ADMIN: "Администратор",
}
ROLE_VALUES = set(ROLE_LABELS)

NOTIFICATION_CHANNELS = [
    ("sms", "SMS"),
    ("max", "MAX (мессенджер)"),
]
NOTIFICATION_CHANNEL_LABELS = dict(NOTIFICATION_CHANNELS)

DEFAULT_NOTIFICATION_TEMPLATE = (
    "Здравствуйте, {client_name}! Ваша запчасть «{part_name}» "
    "(артикул {article}) прибыла в магазин. Заказ №{order_id}. "
    "Ждём вас за получением. {store_name}"
)

SETTING_DEFAULTS = {
    "notification_channel": "sms",
    "notification_template": DEFAULT_NOTIFICATION_TEMPLATE,
    "notification_reminder_hours": "2",
    "store_name": "АвтоДеталь",
    "store_phone": "+7 (495) 120-45-45",
}
