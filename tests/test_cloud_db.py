import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import app
from cloud_db import CloudConnection, encode, decode


class ProtocolEmulator:
    """Run actual SQLite behind the same JSON protocol used by the cloud adapter."""
    def __init__(self,path):
        self.db=sqlite3.connect(path,isolation_level=None)
        self.baton=None;self.counter=0
    def __call__(self,body):
        assert body['baton']==self.baton
        req=body['requests'][0];kind=req['type']
        try:
            if kind=='close':
                self.db.close();self.baton=None;response={'type':'close'}
            elif kind=='sequence':
                self.db.executescript(req['sql']);response={'type':'sequence'}
            else:
                stmt=req['stmt']
                args={a['name']:decode(a['value']) for a in stmt['named_args']} if 'named_args' in stmt else [decode(a) for a in stmt.get('args',[])]
                cursor=self.db.execute(stmt['sql'],args)
                response={'type':'execute','result':{'cols':[{'name':column[0]} for column in (cursor.description or [])],
                    'rows':[[encode(v) for v in row] for row in cursor.fetchall()],
                    'last_insert_rowid':str(cursor.lastrowid) if cursor.lastrowid is not None else None,
                    'affected_row_count':cursor.rowcount}}
            result={'type':'ok','response':response}
        except sqlite3.IntegrityError as e:result={'type':'error','error':{'code':'SQLITE_CONSTRAINT','message':str(e)}}
        except sqlite3.Error as e:result={'type':'error','error':{'code':'SQLITE_ERROR','message':str(e)}}
        if kind!='close':self.counter+=1;self.baton=str(self.counter)
        return {'baton':self.baton,'base_url':None,'results':[result]}


class CloudAdapterTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.path=str(Path(self.temp.name)/'remote.sqlite3')
    def tearDown(self):self.temp.cleanup()
    def connection(self):
        c=CloudConnection('libsql://db.example','test-only',transport=ProtocolEmulator(self.path))
        c.execute('PRAGMA foreign_keys=ON');return c
    def test_existing_business_logic_runs_with_remote_rows_and_transactions(self):
        with patch.object(app,'connect',self.connection):
            app.init()
            with self.connection() as c:
                report=app.report(c,'2026-12-01','2026-12-31','Ozon','1')
                self.assertEqual(report['totals']['profit'],65000)
                self.assertEqual(sum(r['revenue_kopecks'] for r in report['sql_reconciliation']),300000)
            with self.connection() as c:
                c.execute('BEGIN IMMEDIATE')
                entity=app.add_operation(c,'returns',dict(date='2026-12-08',sale_id=1,quantity=1))
                app.register_local(c,'returns',entity)
            with self.connection() as c:
                self.assertEqual(app.report(c)['totals']['profit'],91000)
                self.assertEqual(len(app.source_history(c)),7)
    def test_invalid_operation_rolls_back_across_connections(self):
        with patch.object(app,'connect',self.connection):app.init()
        with self.assertRaises(ValueError):
            with self.connection() as c:
                c.execute('BEGIN IMMEDIATE')
                app.add_operation(c,'returns',dict(date='2026-12-08',sale_id=1,quantity=99))
        with self.connection() as c:self.assertEqual(c.execute('SELECT count(*) FROM returns').fetchone()[0],0)
    def test_constraint_errors_and_named_bindings(self):
        with self.connection() as c:c.executescript('CREATE TABLE t(id INTEGER PRIMARY KEY,name TEXT UNIQUE);')
        with self.connection() as c:
            c.execute('INSERT INTO t(name) VALUES(:name)',{'name':'value'})
            row=c.execute('SELECT * FROM t').fetchone()
            self.assertEqual(row[1],'value');self.assertEqual(dict(row),{'id':1,'name':'value'})
        with self.assertRaises(sqlite3.IntegrityError):
            with self.connection() as c:c.execute('INSERT INTO t(name) VALUES(?)',('value',))
    def test_token_is_not_sent_to_redirected_host(self):
        def transport(_):return {'baton':'one','base_url':'https://other.example','results':[]}
        c=CloudConnection('https://db.example','test-only',transport=transport)
        with self.assertRaises(sqlite3.OperationalError):c.execute('SELECT 1')

    def test_cloud_seed_is_fresh_and_never_overwrites_existing_database(self):
        import manage_cloud
        with patch.dict('os.environ',{'TURSO_DATABASE_URL':'https://db.example','TURSO_AUTH_TOKEN':'test-only'}):
            with patch.object(manage_cloud,'CloudConnection',lambda url,token:self.connection()):
                manage_cloud.initialize_demo()
                with self.assertRaises(ValueError):manage_cloud.initialize_demo()
        with self.connection() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM sales').fetchone()[0],3)
            self.assertEqual(app.report(c)['totals']['profit'],161000)

    def test_connection_setup_retries_without_replaying_request(self):
        from unittest.mock import Mock
        first=Mock();first.sock=None;first.connect.side_effect=BrokenPipeError()
        second=Mock();second.sock=None
        response=Mock();response.status=200
        response.read.return_value=b'{"baton":null,"base_url":null,"results":[]}'
        second.getresponse.return_value=response
        with patch('cloud_db.http.client.HTTPSConnection',side_effect=[first,second]):
            c=CloudConnection('https://db.example','test-only')
            c._http({'baton':None,'requests':[]})
            first.request.assert_not_called()
            self.assertEqual(second.request.call_count,1)

    def test_request_failure_is_not_replayed(self):
        from unittest.mock import Mock
        connection=Mock();connection.sock=object();connection.request.side_effect=BrokenPipeError()
        with patch('cloud_db.http.client.HTTPSConnection',return_value=connection):
            c=CloudConnection('https://db.example','test-only')
            with self.assertRaises(sqlite3.OperationalError):c._http({'baton':None,'requests':[]})
            self.assertEqual(connection.request.call_count,1)

    def test_cleanup_failure_does_not_mask_validation_error(self):
        def transport(_):raise sqlite3.OperationalError('cleanup failed')
        c=CloudConnection('https://db.example','test-only',transport=transport);c.baton='test-baton'
        with self.assertRaisesRegex(ValueError,'original validation'):
            with c:raise ValueError('original validation')
        self.assertTrue(c.closed)
