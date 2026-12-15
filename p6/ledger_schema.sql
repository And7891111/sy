CREATE TABLE IF NOT EXISTS categories (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS budgets (
    month TEXT NOT NULL,
    category TEXT NOT NULL REFERENCES categories(code),
    limit_cents INTEGER NOT NULL CHECK (limit_cents > 0),
    PRIMARY KEY (month, category)
);
CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY,
    amount INTEGER NOT NULL,
    category TEXT NOT NULL REFERENCES categories(code),
    occurred_on TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    state TEXT NOT NULL CHECK (state IN ('draft', 'posted', 'void'))
);
CREATE INDEX IF NOT EXISTS transactions_month_state
    ON transactions(occurred_on, state, category);
CREATE TABLE IF NOT EXISTS ledger_meta (
    name TEXT PRIMARY KEY
);
