"""Isolated MariaDB two-connection reproduction of ERROR 1020.
No production data, no provider requests, no persistent fixture table.
"""
import frappe
import secrets
import pymysql
from check_isolated_security_site import SITE

def run():
    assert frappe.local.site==SITE
    assert set(frappe.get_installed_apps())=={"frappe","onechat"}
    cfg=frappe.conf
    # Require the disposable server socket, not a production fallback.
    socket=cfg.get("db_socket")
    assert socket=="/home/frappe/onechat-b112-isolated/db.sock"
    opts=dict(unix_socket=socket,
              user=cfg.get("db_user") or cfg.db_name,password=cfg.db_password,database=cfg.db_name,
              autocommit=False,connect_timeout=5,read_timeout=5,write_timeout=5)
    table="onechat_snapshot_test_"+secrets.token_hex(8)
    a=pymysql.connect(**opts);b=pymysql.connect(**opts)
    try:
        with a.cursor() as x,b.cursor() as y:
            x.execute("SET SESSION TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            x.execute("SET SESSION innodb_snapshot_isolation=ON")
            x.execute(f"CREATE TABLE {table} (id INT PRIMARY KEY, heartbeat INT NOT NULL) ENGINE=InnoDB")
            x.execute(f"INSERT INTO {table} VALUES (1,0)")
            a.commit()
            x.execute(f"SELECT heartbeat FROM {table} WHERE id=1")
            assert x.fetchone()[0]==0
            y.execute(f"UPDATE {table} SET heartbeat=1 WHERE id=1")
            b.commit()
            try:
                x.execute(f"SELECT heartbeat FROM {table} WHERE id=1 FOR UPDATE")
            except pymysql.Error as e:
                assert e.args[0]==1020, e.args[0]
                print("MariaDB stale snapshot locking read reproduced: 1020")
            else:
                raise AssertionError("Expected snapshot conflict")
            a.rollback()
            x.execute(f"SELECT heartbeat FROM {table} WHERE id=1 FOR UPDATE")
            assert x.fetchone()[0]==1
            a.rollback()
            print("Fresh transaction sees current record and locks successfully: PASS")
            # Exercise the same real MariaDB error through the actual
            # Frappe connection and production RPC retry boundary.
            from onechat.calling.internal_signal import retry_preflight
            frappe.db.rollback()
            frappe.db.sql("SET SESSION TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            frappe.db.sql("SET SESSION innodb_snapshot_isolation=ON")
            attempts=[]
            def preflight():
                attempts.append(1)
                value=frappe.db.sql(f"SELECT heartbeat FROM {table} WHERE id=1")[0][0]
                if len(attempts)==1:
                    assert value==1
                    y.execute(f"UPDATE {table} SET heartbeat=2 WHERE id=1")
                    b.commit()
                return frappe.db.sql(f"SELECT heartbeat FROM {table} WHERE id=1 FOR UPDATE")[0][0]
            assert retry_preflight(preflight)==2 and len(attempts)==2
            frappe.db.rollback()
            print("Production RPC preflight retries real Frappe snapshot error before any media effect: PASS")
    finally:
        frappe.db.rollback()
        a.rollback();b.rollback()
        with a.cursor() as x:x.execute(f"DROP TABLE IF EXISTS {table}")
        a.commit();a.close();b.close()
