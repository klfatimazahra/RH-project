"""Read live leave balances and pending reservations from SQLite."""


def get_leave_balance(conn, emp_id: str):
    employee = conn.execute("SELECT * FROM employees WHERE id=?", (emp_id,)).fetchone()
    if employee is None:
        raise ValueError("Employé introuvable.")
    pending = conn.execute(
        "SELECT count(*), coalesce(sum(days),0) FROM req WHERE emp=? AND kind=1 AND status='En attente'",
        (emp_id,),
    ).fetchone()
    return {**dict(employee), "active": bool(employee["active"]),
            "pending_count": pending[0], "pending_days": pending[1],
            "available_days": employee["balance"] - pending[1]}

