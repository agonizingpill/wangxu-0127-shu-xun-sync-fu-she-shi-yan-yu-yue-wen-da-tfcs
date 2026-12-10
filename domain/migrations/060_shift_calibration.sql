-- 060 交班校准：光束站能量登记、当班校准单、预约暂停、晚到更正
-- 口径：标称读数 840 记 84 分（分 = 读数 / 10）；1 格 = 1 个读数单位，
-- 合格带为 |reading - 840| <= 5 格（“五格以内”含边界）。

CREATE TABLE IF NOT EXISTS energy_registrations (
    shift_id TEXT NOT NULL CHECK(length(shift_id) BETWEEN 1 AND 80),
    station_ref TEXT NOT NULL CHECK(length(station_ref) BETWEEN 1 AND 80),
    seq INTEGER NOT NULL CHECK(seq BETWEEN 1 AND 100000),
    experiment_ref TEXT NOT NULL CHECK(length(experiment_ref) BETWEEN 1 AND 120),
    reading INTEGER NOT NULL CHECK(reading BETWEEN 1 AND 10000),
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (shift_id, station_ref, seq),
    UNIQUE (shift_id, station_ref, experiment_ref)
);
CREATE INDEX IF NOT EXISTS energy_registrations_station_seq
    ON energy_registrations(shift_id, station_ref, seq);
CREATE INDEX IF NOT EXISTS energy_registrations_reading
    ON energy_registrations(shift_id, station_ref, reading);

CREATE TABLE IF NOT EXISTS calibration_orders (
    order_ref TEXT PRIMARY KEY CHECK(length(order_ref) BETWEEN 1 AND 80),
    shift_id TEXT NOT NULL UNIQUE CHECK(length(shift_id) BETWEEN 1 AND 80),
    next_shift_id TEXT NOT NULL CHECK(length(next_shift_id) BETWEEN 1 AND 80),
    kind TEXT NOT NULL CHECK(kind IN ('calibration', 'empty')),
    status TEXT NOT NULL CHECK(status IN ('issued', 'closed')),
    selected_station_ref TEXT,
    selected_station_name TEXT,
    decision_json TEXT NOT NULL,
    document_md TEXT NOT NULL,
    issued_by TEXT NOT NULL DEFAULT 'operator',
    issued_at TEXT NOT NULL,
    retry_count INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS station_booking_holds (
    id INTEGER PRIMARY KEY,
    station_ref TEXT NOT NULL CHECK(length(station_ref) BETWEEN 1 AND 80),
    order_ref TEXT NOT NULL REFERENCES calibration_orders(order_ref),
    shift_id TEXT NOT NULL CHECK(length(shift_id) BETWEEN 1 AND 80),
    status TEXT NOT NULL CHECK(status IN ('suspended', 'resumed')),
    reason TEXT NOT NULL CHECK(length(reason) BETWEEN 1 AND 400),
    resume_reason TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    resumed_at TEXT,
    UNIQUE (station_ref, order_ref)
);
CREATE INDEX IF NOT EXISTS booking_holds_station_status
    ON station_booking_holds(station_ref, status);
CREATE INDEX IF NOT EXISTS booking_holds_order
    ON station_booking_holds(order_ref);

CREATE TABLE IF NOT EXISTS energy_corrections (
    correction_ref TEXT PRIMARY KEY CHECK(length(correction_ref) BETWEEN 1 AND 80),
    shift_id TEXT NOT NULL CHECK(length(shift_id) BETWEEN 1 AND 80),
    station_ref TEXT NOT NULL CHECK(length(station_ref) BETWEEN 1 AND 80),
    experiment_ref TEXT NOT NULL CHECK(length(experiment_ref) BETWEEN 1 AND 120),
    original_reading INTEGER NOT NULL CHECK(original_reading BETWEEN 1 AND 10000),
    corrected_reading INTEGER NOT NULL CHECK(corrected_reading BETWEEN 1 AND 10000),
    reason TEXT NOT NULL CHECK(length(reason) BETWEEN 1 AND 400),
    status TEXT NOT NULL DEFAULT 'deferred' CHECK(status IN ('deferred', 'applied')),
    deferred_to_shift TEXT,
    order_ref TEXT REFERENCES calibration_orders(order_ref),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    applied_at TEXT
);
CREATE INDEX IF NOT EXISTS energy_corrections_queue
    ON energy_corrections(status, shift_id);
