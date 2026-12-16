"""Initialize an EMPTY Turso database with a fresh demo, never with local data."""
import argparse
import json
import os
import sqlite3
import tempfile
from pathlib import Path
from unittest.mock import patch
import app
from cloud_db import CloudConnection


def load_environment(path):
    for line in Path(path).read_text().splitlines():
        line=line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key,value=line.split('=',1)
        if key not in ['TURSO_DATABASE_URL','TURSO_AUTH_TOKEN']:
            continue
        if value.startswith('"'):
            value=json.loads(value)
        elif value.startswith("'") and value.endswith("'"):
            value=value[1:-1]
        os.environ[key]=value


def initialize_demo():
    url=os.environ.get('TURSO_DATABASE_URL');token=os.environ.get('TURSO_AUTH_TOKEN')
    if not url or not token:
        raise ValueError('Укажите TURSO_DATABASE_URL и TURSO_AUTH_TOKEN в окружении')
    # Generate the seed locally; this path never opens the user's data.sqlite3.
    with tempfile.TemporaryDirectory(prefix='expim-cloud-seed-') as directory:
        seed=Path(directory)/'seed.sqlite3'
        def local():
            c=sqlite3.connect(seed,factory=app.DatabaseConnection)
            c.row_factory=sqlite3.Row;c.execute('PRAGMA foreign_keys=ON');return c
        with patch.object(app,'connect',local):
            app.init()
        with local() as c:
            script='\n'.join(c.iterdump())
        with CloudConnection(url,token) as c:
            count=c.execute("SELECT count(*) FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchone()[0]
            if count:
                raise ValueError('В облачной базе уже есть таблицы. Инициализация остановлена без изменения данных')
            # iterdump creates tables in alphabetic order; dependencies are checked
            # once every table is present. The dump has an explicit transaction.
            c.execute('PRAGMA foreign_keys=OFF')
            c.executescript(script)
            c.execute('PRAGMA foreign_keys=ON')
            if c.execute('PRAGMA foreign_key_check').fetchall():
                raise ValueError('Проверка внешних ключей не пройдена')
            result=app.report(c)
            if result['totals']['profit']!=161000 or sum(i['value'] for i in result['inventory'])!=280000:
                raise ValueError('Контрольные финансовые итоги не совпали')
    print('Облачная демонстрация инициализирована: прибыль 1 610 ₽, остатки 2 800 ₽. Локальная база не изменена.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env-file',help='Файл переменных, полученный через vercel env pull')
    args=parser.parse_args()
    if args.env_file:load_environment(args.env_file)
    initialize_demo()
