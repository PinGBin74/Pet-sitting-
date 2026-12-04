CREATE TABLE users (
    id VARCHAR(36) NOT NULL PRIMARY KEY,
    email VARCHAR(320) NOT NULL UNIQUE,
    display_name VARCHAR(100) NOT NULL,
    password_hash TEXT NOT NULL,
    role VARCHAR(20) NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'moderator')),
    created_at TIMESTAMP NOT NULL
);
CREATE TABLE refresh_tokens (
    token_hash VARCHAR(64) NOT NULL PRIMARY KEY,
    user_id VARCHAR(36) NOT NULL REFERENCES users(id),
    expires_at TIMESTAMP NOT NULL,
    revoked BOOLEAN NOT NULL DEFAULT false
);
CREATE INDEX ix_refresh_tokens_user_id ON refresh_tokens(user_id);
CREATE TABLE hosts (
    id VARCHAR(36) NOT NULL PRIMARY KEY,
    user_id VARCHAR(36) NOT NULL UNIQUE REFERENCES users(id),
    district VARCHAR(100) NOT NULL,
    price_per_night INTEGER NOT NULL CHECK (price_per_night > 0),
    capacity INTEGER NOT NULL CHECK (capacity >= 1),
    status VARCHAR(20) NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'approved', 'rejected')),
    rejection_reason TEXT,
    created_at TIMESTAMP NOT NULL
);
CREATE TABLE pets (
    id VARCHAR(36) NOT NULL PRIMARY KEY,
    owner_id VARCHAR(36) NOT NULL REFERENCES users(id),
    species VARCHAR(10) NOT NULL CHECK (species IN ('cat', 'dog')),
    breed VARCHAR(100) NOT NULL,
    weight_kg NUMERIC(8,3) NOT NULL CHECK (weight_kg > 0),
    vaccinated_on DATE,
    notes TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMP NOT NULL
);
CREATE INDEX ix_pets_owner_id ON pets(owner_id);
CREATE TABLE bookings (
    id VARCHAR(36) NOT NULL PRIMARY KEY,
    owner_id VARCHAR(36) NOT NULL REFERENCES users(id),
    host_id VARCHAR(36) NOT NULL REFERENCES hosts(id),
    pet_snapshot JSON NOT NULL,
    check_in DATE NOT NULL,
    check_out DATE NOT NULL CHECK (check_out > check_in),
    status VARCHAR(20) NOT NULL DEFAULT 'requested'
        CHECK (status IN ('requested', 'confirmed', 'declined', 'cancelled', 'expired')),
    requested_at TIMESTAMP NOT NULL,
    decided_at TIMESTAMP,
    cancelled_by VARCHAR(36) REFERENCES users(id),
    cancelled_at TIMESTAMP,
    cancel_reason TEXT
);
CREATE INDEX ix_bookings_owner_id ON bookings(owner_id);
CREATE INDEX ix_bookings_host_id ON bookings(host_id);
CREATE TABLE idempotency_keys (
    user_id VARCHAR(36) NOT NULL REFERENCES users(id),
    key VARCHAR(200) NOT NULL,
    request_hash VARCHAR(64) NOT NULL,
    response JSON NOT NULL,
    location VARCHAR(300) NOT NULL,
    PRIMARY KEY (user_id, key)
);
CREATE TABLE rate_limits (
    key VARCHAR(300) NOT NULL PRIMARY KEY,
    window_start TIMESTAMP NOT NULL,
    count INTEGER NOT NULL
);
