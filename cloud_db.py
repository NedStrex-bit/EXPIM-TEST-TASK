"""Small synchronous SQLite adapter for Turso/libSQL's documented Hrana HTTP API.

The local application still uses sqlite3. Cloud connections keep one remote stream
(baton) for the entire transaction, including business validation before commit.
"""
import json
import sqlite3
import http.client
import ssl
from collections.abc import Mapping
from urllib.parse import urlparse


class Row:
    def __init__(self, columns, values):
        self.columns = columns
        self.values = values
        self.indices = {name: index for index, name in enumerate(columns)}

    def keys(self):
        return self.columns

    def __getitem__(self, key):
        return self.values[self.indices[key]] if isinstance(key, str) else self.values[key]


class Cursor:
    def __init__(self, result=None):
        result = result or {}
        columns = [column['name'] for column in result.get('cols', [])]
        self.rows = [Row(columns, [decode(value) for value in row]) for row in result.get('rows', [])]
        self.position = 0
        value = result.get('last_insert_rowid')
        self.lastrowid = int(value) if value is not None else None
        self.rowcount = result.get('affected_row_count', 0)

    def fetchone(self):
        if self.position >= len(self.rows):
            return None
        row = self.rows[self.position]
        self.position += 1
        return row

    def fetchall(self):
        remaining = self.rows[self.position:]
        self.position = len(self.rows)
        return remaining

    def __iter__(self):
        while (row := self.fetchone()) is not None:
            yield row


def encode(value):
    if value is None:
        return {'type': 'null'}
    if isinstance(value, int):
        return {'type': 'integer', 'value': str(value)}
    if isinstance(value, float):
        return {'type': 'float', 'value': value}
    if isinstance(value, str):
        return {'type': 'text', 'value': value}
    raise TypeError('Неподдерживаемый тип SQL-параметра')


def decode(value):
    kind = value['type']
    if kind == 'null':
        return None
    if kind == 'integer':
        return int(value['value'])
    if kind == 'float':
        return float(value['value'])
    if kind == 'text':
        return value['value']
    raise sqlite3.OperationalError('Неподдерживаемый тип ответа облачной БД')


class CloudConnection:
    def __init__(self, url, token, transport=None):
        url = url.replace('libsql://', 'https://', 1).rstrip('/')
        if urlparse(url).scheme != 'https' or not token:
            raise sqlite3.OperationalError('Не настроено защищённое подключение к облачной БД')
        self.base_url = url
        self.token = token
        self.baton = None
        self.in_transaction = False
        self.closed = False
        self._https = None
        self.transport = transport or self._http

    def _http(self, body):
        endpoint=urlparse(self.base_url)
        # Reuse one TLS connection for the stream. Retry only connection setup,
        # before any SQL request is sent; never replay an ambiguous write.
        for attempt in range(3):
            if self._https is None:
                self._https=http.client.HTTPSConnection(endpoint.hostname,endpoint.port or 443,timeout=15,context=ssl.create_default_context())
            if self._https.sock is not None:
                break
            try:
                self._https.connect()
                break
            except (OSError,ssl.SSLError):
                self._https.close();self._https=None
                if attempt==2:
                    raise sqlite3.OperationalError('Не удалось установить соединение с облачной базой') from None
        path=endpoint.path.rstrip('/')+'/v3/pipeline'
        try:
            self._https.request('POST',path,body=json.dumps(body).encode(),headers={
                'Authorization':'Bearer '+self.token,'Content-Type':'application/json'})
            response=self._https.getresponse()
            payload=response.read()
            if response.status>=400:
                raise sqlite3.OperationalError('Облачная база отклонила запрос')
            return json.loads(payload)
        except (OSError,http.client.HTTPException,ValueError):
            self._https.close();self._https=None
            raise sqlite3.OperationalError('Облачная база временно недоступна') from None

    def _request(self, request):
        if self.closed:
            raise sqlite3.ProgrammingError('Соединение с БД закрыто')
        response = self.transport({'baton': self.baton, 'requests': [request]})
        self.baton = response.get('baton')
        if response.get('base_url'):
            new_base = response['base_url'].rstrip('/')
            # Do not forward the database token to a different host.
            if urlparse(new_base).scheme != 'https' or urlparse(new_base).hostname != urlparse(self.base_url).hostname:
                raise sqlite3.OperationalError('Неожиданный адрес облачной БД')
            self.base_url = new_base
        result = response['results'][0]
        if result['type'] == 'error':
            error = result['error']
            if error.get('code', '').startswith('SQLITE_CONSTRAINT'):
                raise sqlite3.IntegrityError(error.get('message', 'Нарушена целостность данных'))
            raise sqlite3.OperationalError('Ошибка выполнения операции в облачной БД')
        return result['response']

    def execute(self, sql, parameters=()):
        command = sql.lstrip().split(None, 1)[0].upper() if sql.strip() else ''
        if command in ['INSERT', 'UPDATE', 'DELETE', 'REPLACE'] and not self.in_transaction:
            self.execute('BEGIN')
        statement = {'sql': sql, 'want_rows': True}
        if isinstance(parameters, Mapping):
            statement['named_args'] = [{'name': key, 'value': encode(value)} for key, value in parameters.items()]
        else:
            statement['args'] = [encode(value) for value in parameters]
        result = self._request({'type': 'execute', 'stmt': statement})
        if command == 'BEGIN':
            self.in_transaction = True
        elif command in ['COMMIT', 'ROLLBACK', 'END']:
            self.in_transaction = False
        return Cursor(result['result'])

    def executemany(self, sql, rows):
        result = Cursor()
        for row in rows:
            result = self.execute(sql, row)
        return result

    def executescript(self, sql):
        self.commit()  # Match sqlite3.executescript's transaction boundary.
        self._request({'type': 'sequence', 'sql': sql})
        return Cursor()

    def commit(self):
        if self.in_transaction:
            self.execute('COMMIT')

    def rollback(self):
        if self.in_transaction:
            self.execute('ROLLBACK')

    def close(self):
        if not self.closed:
            try:
                if self.baton is not None:
                    try:
                        self._request({'type': 'close'})
                    except sqlite3.Error:
                        # Commit/rollback already determined the result. A failed
                        # cleanup request must not mask that result or the error.
                        pass
            finally:
                if self._https is not None:
                    self._https.close()
                self.closed = True

    def __enter__(self):
        return self

    def __exit__(self, error_type, error, traceback):
        try:
            if error_type is None:
                self.commit()
            else:
                try:
                    self.rollback()
                except sqlite3.Error:
                    pass  # Preserve the original validation failure.
        finally:
            self.close()
