"""Fail-closed relay accounting. All changes run on the Windows event loop."""

import contextvars
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from aioice import turn

GB = 1_000_000_000
BLOCK = 4_000_000
MAX_GB = 300
ACTIVE = contextvars.ContextVar("relay_budget", default=None)


def today():
    return datetime.now(timezone.utc).date()


class Ledger:
    """Reserve chunks on disk before use. Never return unused credit after restart."""

    def __init__(self, path, day=today):
        self.path = Path(path)
        self.day = day
        self.path.parent.mkdir(parents=True, exist_ok=True)
        marker = self.path.with_suffix(".initialized")
        if marker.exists() and not self.path.is_file():
            raise ValueError("missing ledger")
        self.db = sqlite3.connect(self.path, timeout=0.25)
        self.db.execute("PRAGMA synchronous=FULL")
        if not marker.exists():
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS daily(day INTEGER PRIMARY KEY, reserved INTEGER NOT NULL CHECK(reserved>=0))"
            )
            marker.touch()
        if self.db.execute("PRAGMA quick_check").fetchone() != ("ok",):
            raise ValueError("corrupt ledger")
        self.credit = 0
        self.date = None
        self.roll()

    def roll(self):
        d = self.day()
        if self.date == d:
            return
        if self.date and d < self.date:
            raise ValueError("clock rollback")
        self.credit = 0
        self.month, self.rolling = self.totals(d)
        self.date = d

    def totals(self, d):
        if not self.path.is_file():
            raise ValueError("ledger removed")
        last, month, total = self.db.execute(
            """SELECT max(day),coalesce(sum(case when day>=? then reserved else 0 end),0),coalesce(sum(reserved),0)
            FROM daily WHERE day>=?""",
            (d.replace(day=1).toordinal(), d.toordinal() - 31),
        ).fetchone()
        if last and last > d.toordinal():
            raise ValueError("clock rollback")
        return month, total

    def charge(self, amount, limit, *, external=False):
        self.roll()
        if amount <= 0 or not 0 < limit <= (2**62 if external else MAX_GB * GB):
            return False
        if self.credit < amount:
            with self.db:
                self.db.execute("BEGIN IMMEDIATE")
                month, total = self.totals(self.date)
                add = min(max(BLOCK, amount - self.credit), limit - total)
                if add <= 0 or self.credit + add < amount:
                    return False
                self.db.execute(
                    """INSERT INTO daily VALUES(?,?) ON CONFLICT(day)
                    DO UPDATE SET reserved=reserved+excluded.reserved""",
                    (self.date.toordinal(), add),
                )
            self.credit += add
            self.month = month + add
            self.rolling = total + add
        if self.rolling - self.credit + amount > limit:
            return False
        self.credit -= amount
        return True


class Metered:
    """Gate TURN channel and TURN control frames, never direct ICE traffic."""

    def __init__(self, *args, **kwargs):
        self.lease = ACTIVE.get()
        if self.lease is None:
            raise RuntimeError("no relay budget")
        self.lease[0].protocols.add(self)
        super().__init__(*args, **kwargs)

    def permitted(self, data):
        guard, epoch = self.lease
        # Count both directions plus a conservative allowance for headers per frame.
        if guard.charge(epoch, len(data) + 160):
            return True
        self.transport.abort()
        return False

    def _send(self, data):
        if self.permitted(data):
            super()._send(data)

    def datagram_received(self, data, addr):
        if self.permitted(data):
            super().datagram_received(data, addr)


class MeteredUDP(Metered, turn.TurnClientUdpProtocol):
    pass


class MeteredTCP(Metered, turn.TurnClientTcpProtocol):
    pass


def install():
    # aioice 0.15.1 constructs these two protocol classes inside create_turn_endpoint.
    turn.TurnClientUdpProtocol = MeteredUDP
    turn.TurnClientTcpProtocol = MeteredTCP


def installed():
    return (
        turn.TurnClientUdpProtocol is MeteredUDP
        and turn.TurnClientTcpProtocol is MeteredTCP
    )
