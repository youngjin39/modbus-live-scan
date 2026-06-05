CREATE TABLE IF NOT EXISTS schema_version (
    version INTEGER NOT NULL PRIMARY KEY,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS serial_profiles (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    baud_rate INTEGER NOT NULL,
    data_bits INTEGER NOT NULL,
    parity TEXT NOT NULL,
    stop_bits REAL NOT NULL,
    is_default INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0, 1))
);

CREATE TABLE IF NOT EXISTS capture_sessions (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    serial_profile_id INTEGER REFERENCES serial_profiles(id) ON DELETE SET NULL,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    status TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS frame_events (
    id INTEGER PRIMARY KEY,
    session_id INTEGER NOT NULL REFERENCES capture_sessions(id) ON DELETE CASCADE,
    timestamp_start TEXT NOT NULL,
    timestamp_end TEXT NOT NULL,
    raw_hex TEXT NOT NULL,
    length INTEGER NOT NULL,
    timing_status TEXT NOT NULL,
    crc_status TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS decoded_frames (
    id INTEGER PRIMARY KEY,
    frame_id INTEGER NOT NULL REFERENCES frame_events(id) ON DELETE CASCADE,
    slave_address INTEGER NOT NULL,
    function_code INTEGER NOT NULL,
    direction_inference TEXT NOT NULL,
    decode_status TEXT NOT NULL,
    fields_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY,
    session_id INTEGER NOT NULL REFERENCES capture_sessions(id) ON DELETE CASCADE,
    slave_address INTEGER NOT NULL,
    function_code INTEGER NOT NULL,
    request_frame_id INTEGER REFERENCES frame_events(id) ON DELETE SET NULL,
    response_frame_id INTEGER REFERENCES frame_events(id) ON DELETE SET NULL,
    status TEXT NOT NULL,
    confidence TEXT NOT NULL,
    table_name TEXT,
    start_address INTEGER,
    quantity INTEGER,
    exception_code INTEGER
);

CREATE TABLE IF NOT EXISTS slave_maps (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    slave_address INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (project_id, slave_address)
);

CREATE TABLE IF NOT EXISTS format_rules (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    scope_type TEXT NOT NULL,
    scope_ref TEXT NOT NULL,
    display_mode TEXT NOT NULL,
    width_bits INTEGER,
    byte_order TEXT,
    word_order TEXT,
    scale REAL,
    offset REAL,
    unit TEXT
);

CREATE TABLE IF NOT EXISTS map_cells (
    id INTEGER PRIMARY KEY,
    slave_map_id INTEGER NOT NULL REFERENCES slave_maps(id) ON DELETE CASCADE,
    table_name TEXT NOT NULL,
    address INTEGER NOT NULL,
    raw_value INTEGER,
    value_width_bits INTEGER NOT NULL,
    last_seen TEXT NOT NULL,
    source_frame_id INTEGER REFERENCES frame_events(id) ON DELETE SET NULL,
    confidence TEXT NOT NULL,
    format_rule_id INTEGER REFERENCES format_rules(id) ON DELETE SET NULL,
    UNIQUE (slave_map_id, table_name, address)
);

CREATE TABLE IF NOT EXISTS bit_labels (
    id INTEGER PRIMARY KEY,
    format_rule_id INTEGER NOT NULL REFERENCES format_rules(id) ON DELETE CASCADE,
    bit_index INTEGER NOT NULL,
    label TEXT NOT NULL,
    zero_text TEXT,
    one_text TEXT,
    UNIQUE (format_rule_id, bit_index)
);

CREATE TABLE IF NOT EXISTS annotations (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    target_type TEXT NOT NULL,
    target_ref TEXT NOT NULL,
    note TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS map_updates (
    id INTEGER PRIMARY KEY,
    session_id INTEGER NOT NULL REFERENCES capture_sessions(id) ON DELETE CASCADE,
    transaction_id INTEGER REFERENCES transactions(id) ON DELETE SET NULL,
    slave_address INTEGER NOT NULL,
    table_name TEXT NOT NULL,
    address INTEGER NOT NULL,
    raw_value INTEGER,
    value_width_bits INTEGER NOT NULL,
    confidence TEXT NOT NULL,
    source_frame_id INTEGER REFERENCES frame_events(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_frame_events_session_timestamp
    ON frame_events(session_id, timestamp_start);

CREATE INDEX IF NOT EXISTS idx_decoded_frames_frame
    ON decoded_frames(frame_id);

CREATE INDEX IF NOT EXISTS idx_transactions_session_slave_function
    ON transactions(session_id, slave_address, function_code);

CREATE INDEX IF NOT EXISTS idx_slave_maps_project_slave
    ON slave_maps(project_id, slave_address);

CREATE INDEX IF NOT EXISTS idx_map_cells_map_table_address
    ON map_cells(slave_map_id, table_name, address);

CREATE INDEX IF NOT EXISTS idx_map_updates_session_transaction
    ON map_updates(session_id, transaction_id);

INSERT INTO schema_version(version, applied_at)
SELECT 1, strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
WHERE NOT EXISTS (
    SELECT 1 FROM schema_version WHERE version = 1
);
