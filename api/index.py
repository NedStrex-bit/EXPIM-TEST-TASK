"""Vercel Function. The database is external and persists across cold starts."""
import os
import sqlite3
from app import Handler


class handler(Handler):
    def _configured(self):
        if os.environ.get('TURSO_DATABASE_URL') and os.environ.get('TURSO_AUTH_TOKEN'):
            return True
        self.respond(503, {'error': 'Демонстрационная база ещё не подключена'})
        return False

    def do_GET(self):
        if self._configured():
            try:
                super().do_GET()
            except sqlite3.OperationalError:
                self.respond(503, {'error': 'База временно недоступна. Повторите запрос позже.'})

    def do_POST(self):
        if self._configured():
            try:
                super().do_POST()
            except sqlite3.OperationalError:
                self.respond(503, {'error': 'Операцию не удалось подтвердить. Обновите отчёт перед повторной отправкой.'})
