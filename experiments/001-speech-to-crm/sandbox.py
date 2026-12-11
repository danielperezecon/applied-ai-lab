"""Small transactional SQLite write gate. Only the evaluator sees fixture truth."""
import hashlib
import json
import sqlite3
from datetime import date

COMMERCIAL = ('seats', 'budget_eur', 'commitment_date', 'commitment')
FIELDS = ('company', *COMMERCIAL)
ACTIONS = {'send proposal', 'hold demo', 'send contract', 'hold follow-up call'}


def strict_object(pairs):
    record = dict(pairs)
    if len(record) != len(pairs):
        raise ValueError('duplicate JSON key')
    return record


def parse(raw):
    try:
        record = json.loads(raw, object_pairs_hook=strict_object)
    except (ValueError, TypeError):
        return None, 'malformed JSON'
    if not isinstance(record, dict) or set(record) != set(FIELDS):
        return None, 'invalid five-field record'
    company = record['company']
    if company is not None and (not isinstance(company, str) or not company.strip()):
        return None, 'invalid company'
    for field in ('seats', 'budget_eur'):
        value = record[field]
        if value is not None and (type(value) is not int or not int(field == 'seats') <= value < 2**63):
            return None, f'invalid {field}'
    action, when = record['commitment'], record['commitment_date']
    if action is not None and (not isinstance(action, str) or action not in ACTIONS):
        return None, 'invalid commitment'
    if when is not None:
        try:
            if date.fromisoformat(when).isoformat() != when:
                raise ValueError
        except (ValueError, TypeError):
            return None, 'invalid commitment date'
        if action is None:
            return None, 'date requires a commitment'
    return record, None


def normalize(name):
    return ' '.join(name.casefold().split()) if name else None


class Sandbox:
    def __init__(self, path, accounts):
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.execute('PRAGMA foreign_keys = ON')
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS accounts (
                account_id TEXT PRIMARY KEY, name TEXT NOT NULL, match_key TEXT UNIQUE NOT NULL
            );
            CREATE TABLE IF NOT EXISTS events (
                event_id TEXT PRIMARY KEY, digest TEXT NOT NULL, disposition TEXT NOT NULL,
                reason TEXT NOT NULL, raw_reply TEXT NOT NULL, context TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS updates (
                event_id TEXT PRIMARY KEY REFERENCES events, account_id TEXT NOT NULL REFERENCES accounts,
                seats INTEGER, budget_eur INTEGER, commitment_date TEXT, commitment TEXT
            );
            CREATE TABLE IF NOT EXISTS attempts (
                attempt_id INTEGER PRIMARY KEY, event_id TEXT NOT NULL, disposition TEXT NOT NULL,
                reason TEXT NOT NULL, raw_reply TEXT NOT NULL, context TEXT NOT NULL
            );
        ''')
        with self.db:
            self.db.executemany('INSERT OR IGNORE INTO accounts VALUES (?, ?, ?)',
                                [(k, v, normalize(v)) for k, v in accounts.items()])
        stored = dict(self.db.execute('SELECT account_id, name FROM accounts'))
        if stored != accounts:
            raise ValueError('database account registry differs from supplied registry')

    def close(self):
        self.db.close()

    def resolve(self, record, context, mode):
        match = self.db.execute('SELECT account_id FROM accounts WHERE match_key = ?',
                                (normalize(record['company']),)).fetchone()
        exact = match[0] if match else None
        if mode == 'name_only':
            return (exact, 'exact registry name') if exact else (None, 'unresolved company name')
        if not context:
            return None, 'missing account context'
        if len(context) != 1:
            return None, 'ambiguous account context'
        target = context[0]
        if not self.db.execute('SELECT 1 FROM accounts WHERE account_id = ?', (target,)).fetchone():
            return None, 'unknown account context'
        if exact and exact != target:
            return None, 'conflicting registered account'
        return target, 'trusted booking account'

    def process(self, event_id, raw, context=(), mode='trusted_context'):
        if mode not in {'name_only', 'trusted_context'}:
            raise ValueError('unknown resolution mode')
        context = sorted(set(context)) if mode == 'trusted_context' else []
        fingerprint = json.dumps([mode, raw, context], ensure_ascii=False, separators=(',', ':'))
        digest = hashlib.sha256(fingerprint.encode()).hexdigest()
        encoded_context = json.dumps(context)
        self.db.execute('BEGIN IMMEDIATE')
        try:
            previous = self.db.execute('SELECT digest FROM events WHERE event_id = ?', (event_id,)).fetchone()
            target = None
            if previous:
                if previous[0] == digest:
                    disposition, reason = 'duplicate', 'same event and payload'
                else:
                    disposition, reason = 'review', 'event ID reused with different input'
            else:
                record, reason = parse(raw)
                if record is not None:
                    target, reason = self.resolve(record, context, mode)
                disposition = 'written' if target else 'review'
                self.db.execute('INSERT INTO events VALUES (?, ?, ?, ?, ?, ?)',
                                (event_id, digest, disposition, reason, raw, encoded_context))
                if target:
                    self.db.execute('INSERT INTO updates VALUES (?, ?, ?, ?, ?, ?)',
                                    (event_id, target, *(record[k] for k in COMMERCIAL)))
            self.db.execute('INSERT INTO attempts(event_id, disposition, reason, raw_reply, context) VALUES (?, ?, ?, ?, ?)',
                            (event_id, disposition, reason, raw, encoded_context))
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise
        return disposition, reason

    def read_write(self, event_id):
        row = self.db.execute('SELECT account_id, seats, budget_eur, commitment_date, commitment '
                              'FROM updates WHERE event_id = ?', (event_id,)).fetchone()
        return dict(zip(('account_id', *COMMERCIAL), row)) if row else None
