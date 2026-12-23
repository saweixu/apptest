import streamlit as st
import sqlite3
import hmac
from datetime import datetime
from zoneinfo import ZoneInfo
from decimal import Decimal

st.set_page_config(
    page_title="Expenses",
    page_icon="💳",
    layout="wide"
)

st.markdown("""
<style>
.stApp {background:#f8fafc;}
.block-container {padding-top:2rem;}
h1,h2,h3 {color:#172554;}
div.stButton > button[kind="primary"] {
    background:#203f80;
    border-color:#203f80;
    color:white;
    border-radius:7px;
}
[data-testid="stDialog"] [role="dialog"] {
    border-radius:16px;
}
[data-testid="stVerticalBlockBorderWrapper"] {
    background:white;
    border-radius:10px;
}
</style>
""", unsafe_allow_html=True)

def today():
    return datetime.now(ZoneInfo("Europe/Brussels")).date()

def now():
    return datetime.now(ZoneInfo("Europe/Brussels")).isoformat()

def cents(value):
    return int(Decimal(str(value)).quantize(Decimal("0.01")) * 100)

def eur(value):
    return f"€{(value or 0)/100:,.2f}"

def show_date(value):
    return datetime.fromisoformat(value).strftime("%d/%m/%Y")

def connect():
    db = sqlite3.connect("expenses.db", timeout=15)
    db.row_factory = sqlite3.Row
    return db

db = connect()

db.executescript("""
CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner TEXT NOT NULL,
    employee TEXT NOT NULL,
    department TEXT NOT NULL,
    purchase_date TEXT NOT NULL,
    category TEXT NOT NULL,
    purpose TEXT NOT NULL,
    advance INTEGER NOT NULL,
    status TEXT NOT NULL,
    total INTEGER,
    received INTEGER,
    reimbursement INTEGER,
    reimbursement_date TEXT,
    purchase_admin TEXT,
    purchase_approved TEXT,
    reimbursement_admin TEXT,
    reimbursement_approved TEXT,
    reason TEXT DEFAULT '',
    created TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id INTEGER NOT NULL,
    stage TEXT NOT NULL,
    filename TEXT NOT NULL,
    content BLOB NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    request_id INTEGER,
    actor TEXT,
    action TEXT,
    comment TEXT,
    event_date TEXT
);
""")

# DEMO MODE
user = "demo"
admin = True
account = {
    "name": "SAWEI",
    "role": "admin"
}

departments = [
    "CEO", "CFO", "Compliance",
    "Customs Clearance", "IT"
]

categories = [
    "Travel expense",
    "Hotel",
    "Gift purchase",
    "Duties prepayment",
    "Truck service fee",
    "Meal",
    "Office purchase",
    "Marketing expense",
    "Customs penalty",
    "Other"
]

def event(rid, action, comment=""):
    db.execute(
        "INSERT INTO events VALUES (?,?,?,?,?)",
        (rid, user, action, comment, now())
    )

def save_files(rid, stage, uploads):
    for file in uploads:
        db.execute(
            """INSERT INTO files
            (request_id,stage,filename,content)
            VALUES (?,?,?,?)""",
            (rid, stage, file.name, file.getvalue())
        )

def attachments(rid, stage):
    files = db.execute(
        """SELECT * FROM files
        WHERE request_id=? AND stage=?""",
        (rid, stage)
    ).fetchall()

    for file in files:
        st.download_button(
            "📎 " + file["filename"],
            data=file["content"],
            file_name=file["filename"],
            key=f'file_{file["id"]}',
            on_click="ignore"
        )

    if not files:
        st.caption("No attachment")

def finish(message):
    st.session_state.notice = message
    st.rerun()

def details(r):
    st.subheader(f'PR-{r["id"]:04d}')
    c1, c2 = st.columns(2)
    c1.write("**Employee**")
    c1.write(r["employee"])
    c2.write("**Department**")
    c2.write(r["department"])

    st.write("**Purchase date**", show_date(r["purchase_date"]))
    st.write("**Category**", r["category"])
    st.write("**Business purpose**")
    st.text(r["purpose"])
    st.write("**Advance requested**", eur(r["advance"]))
    st.write("**Quotation / Supporting documents**")
    attachments(r["id"], "purchase")

    if r["reason"]:
        st.warning(r["reason"])

    if r["purchase_approved"]:
        st.caption(
            f'Purchase approved by {r["purchase_admin"]} '
            f'on {show_date(r["purchase_approved"])}'
        )

def summary(r):
    st.divider()
    st.subheader("Reimbursement summary")
    st.write("**Total amount**", eur(r["total"]))
    st.write("**Advance received**", eur(r["received"]))
    st.write("**Amount to reimburse**", eur(r["reimbursement"]))
    st.write(
        "**Request date**",
        show_date(r["reimbursement_date"])
    )
    if r["total"] - r["received"] != r["reimbursement"]:
        st.warning("The entered amount differs from the calculated balance.")
    attachments(r["id"], "receipt")

@st.dialog("Request a purchase", width="large")
def purchase_dialog():
    st.subheader("1. Employee Information")

    a, b = st.columns(2)
    employee = a.text_input(
        "Employee Name",
        value=account.get("name", "")
    )
    department = b.selectbox(
        "Department", departments, index=None
    )

    date = st.date_input(
        "Date",
        value=today(),
        format="DD/MM/YYYY"
    )

    st.subheader("2. Purchase Category")
    selected = []
    cols = st.columns(2)

    for i, category in enumerate(categories):
        if cols[i % 2].checkbox(category, key=f"cat_{i}"):
            selected.append(category)

    other = ""
    if "Other" in selected:
        other = st.text_input("Please specify")

    st.subheader("3. Business Purpose")
    purpose = st.text_area("Business purpose", height=110)

    st.subheader("4. File Upload")
    files = st.file_uploader(
        "Upload quotation or supporting documents",
        type=["pdf", "jpg", "jpeg", "png", "webp", "xlsx"],
        accept_multiple_files=True
    )

    st.subheader("5. Advance Request")
    advance = st.number_input(
        "Advance requested (EUR)",
        min_value=0.0,
        step=1.0,
        format="%.2f"
    )

    a, b = st.columns([3, 1])

    if a.button("Submit Purchase Request", type="primary"):
        if not employee.strip() or not department or not date:
            st.error("Please complete employee information.")
            return

        if not selected or not purpose.strip():
            st.error("Please select a category and enter a purpose.")
            return

        if "Other" in selected:
            if not other.strip():
                st.error("Please specify the other category.")
                return
            selected[selected.index("Other")] = other.strip()

        with db:
            cursor = db.execute("""
                INSERT INTO requests
                (owner,employee,department,purchase_date,
                 category,purpose,advance,status,created)
                VALUES (?,?,?,?,?,?,?,?,?)
            """, (
                user, employee.strip(), department,
                date.isoformat(), ", ".join(selected),
                purpose.strip(), cents(advance),
                "Purchase pending", now()
            ))
            rid = cursor.lastrowid
            save_files(rid, "purchase", files)
            event(rid, "Purchase submitted")

        finish(f"PR-{rid:04d} submitted for approval.")

    if b.button("Cancel"):
        st.rerun()

@st.dialog("Request reimbursement", width="large")
def reimbursement_dialog(r):
    if r["owner"] != user or r["status"] != "Ready":
        st.error("This request is unavailable.")
        return

    details(r)
    st.divider()
    st.subheader("Receipt / Invoice Upload")

    files = st.file_uploader(
        "Upload receipts or invoices",
        type=["pdf", "jpg", "jpeg", "png", "webp"],
        accept_multiple_files=True,
        key=f'receipts_{r["id"]}'
    )

    if r["reimbursement_date"]:
        st.caption("Previous supporting documents")
        attachments(r["id"], "receipt")

    st.subheader("Summary")

    total = st.number_input(
        "Total amount (EUR)",
        value=(r["total"] or 0) / 100,
        min_value=0.0,
        format="%.2f"
    )

    received = st.number_input(
        "Advance received (EUR)",
        value=(r["received"] or 0) / 100,
        min_value=0.0,
        format="%.2f"
    )

    balance = cents(total) - cents(received)

    st.info(f"Calculated balance: {eur(balance)}")

    if balance < 0:
        st.warning(
            f"Excess advance to return: {eur(-balance)}"
        )

    amount = st.number_input(
        "Amount to reimburse (EUR)",
        min_value=0.0,
        value=max(0, balance) / 100,
        format="%.2f",
        key=f'amount_{r["id"]}_{balance}'
    )

    explanation = ""
    if cents(amount) != max(0, balance):
        explanation = st.text_input("Reason for adjustment")

    date = st.date_input(
        "Reimbursement request date",
        value=today(),
        format="DD/MM/YYYY"
    )

    if st.button("Submit Reimbursement Request", type="primary"):
        if total <= 0 or not date:
            st.error("Please enter a valid total and date.")
            return

        if not files and not r["reimbursement_date"]:
            st.error("Please upload a receipt or invoice.")
            return

        if cents(amount) != max(0, balance) and not explanation.strip():
            st.error("Please explain the adjustment.")
            return

        with db:
            cursor = db.execute("""
                UPDATE requests SET
                total=?,received=?,reimbursement=?,
                reimbursement_date=?,status=?,reason=''
                WHERE id=? AND owner=? AND status='Ready'
            """, (
                cents(total), cents(received), cents(amount),
                date.isoformat(), "Reimbursement pending",
                r["id"], user
            ))

            if cursor.rowcount != 1:
                st.error("Request already processed.")
                return

            save_files(r["id"], "receipt", files)
            event(r["id"], "Reimbursement submitted", explanation)

        finish("Reimbursement submitted for approval.")

@st.dialog("Request details", width="large")
def review_dialog(r, approval=False):
    if not admin and r["owner"] != user:
        st.error("Access denied.")
        return

    details(r)

    if r["reimbursement_date"]:
        summary(r)

    with st.expander("Activity history"):
        events = db.execute(
            """SELECT * FROM events
            WHERE request_id=? ORDER BY rowid""",
            (r["id"],)
        ).fetchall()
        for e in events:
            st.write(
                f'{show_date(e["event_date"])} · '
                f'{e["actor"]} · {e["action"]}'
            )
            if e["comment"]:
                st.text(e["comment"])

    if not approval or not admin:
        return

    purchase = r["status"] == "Purchase pending"

    if r["status"] not in (
        "Purchase pending", "Reimbursement pending"
    ):
        return

    st.divider()
    reason = st.text_area("Comment / Reason for rejection")

    a, b = st.columns(2)
    approve = a.button("Approve", type="primary")
    reject = b.button("Reject")

    if reject and not reason.strip():
        st.error("Please enter a reason for rejection.")
        return

    if approve or reject:
        with db:
            if approve:
                if purchase:
                    sql = """
                        UPDATE requests
                        SET status='Ready',purchase_admin=?,
                        purchase_approved=?,reason=''
                        WHERE id=? AND status=? AND owner<>?
                    """
                else:
                    sql = """
                        UPDATE requests
                        SET status='Completed',reimbursement_admin=?,
                        reimbursement_approved=?,reason=''
                        WHERE id=? AND status=? AND owner<>?
                    """

                cursor = db.execute(
                    sql, (user, now(), r["id"], r["status"], user)
                )
            else:
                status = "Refused" if purchase else "Ready"
                cursor = db.execute("""
                    UPDATE requests SET status=?,reason=?
                    WHERE id=? AND status=? AND owner<>?
                """, (
                    status, reason.strip(),
                    r["id"], r["status"], user
                ))

            if cursor.rowcount != 1:
                st.error("This request has already been processed.")
                return

            stage = "Purchase" if purchase else "Reimbursement"
            result = "approved" if approve else "rejected"
            event(r["id"], f"{stage} {result}", reason.strip())

        finish(f"{stage} {result}.")

with st.sidebar:
    st.header("💳 Expenses")
    st.write(account.get("name", user))
    st.caption("Administrator" if admin else "Employee")

    pages = ["Employee"]
    if admin:
        pages.append("Admin")
    pages.append("History")

    page = st.radio("Navigation", pages)

    if st.button("Sign out"):
        st.session_state.clear()
        st.rerun()

if "notice" in st.session_state:
    st.success(st.session_state.pop("notice"))

st.title("Expenses" if page != "History" else "History")

approval = False

if page == "History":
    if admin:
        rows = db.execute("""
            SELECT * FROM requests
            WHERE status='Completed'
            ORDER BY id DESC
        """).fetchall()
    else:
        rows = db.execute("""
            SELECT * FROM requests
            WHERE status='Completed' AND owner=?
            ORDER BY id DESC
        """, (user,)).fetchall()

    section = "History"

else:
    options = ["Expenses", "Reimbursements"]

    if page == "Admin" and admin:
        options += [
            "Purchase Approvals",
            "Reimbursement Approvals"
        ]

    left, right = st.columns([5, 1])

    section = left.segmented_control(
        "Section",
        options,
        default="Expenses",
        label_visibility="collapsed",
        key=f"section_{page}"
    ) or "Expenses"

    if section == "Expenses":
        if right.button("Request a purchase", type="primary"):
            purchase_dialog()

        rows = db.execute("""
            SELECT * FROM requests
            WHERE owner=? AND status IN
            ('Purchase pending','Refused')
            ORDER BY id DESC
        """, (user,)).fetchall()

    elif section == "Reimbursements":
        rows = db.execute("""
            SELECT * FROM requests
            WHERE owner=? AND status IN
            ('Ready','Reimbursement pending')
            ORDER BY id DESC
        """, (user,)).fetchall()

    elif admin:
        approval = True
        status = (
            "Purchase pending"
            if section == "Purchase Approvals"
            else "Reimbursement pending"
        )
        rows = db.execute("""
            SELECT * FROM requests
            WHERE status=? ORDER BY id DESC
        """, (status,)).fetchall()

    else:
        st.stop()

st.divider()

a, b = st.columns([5, 1])
a.subheader(f"{section} ({len(rows)})")
if b.button("↻ Refresh"):
    st.rerun()

if not rows:
    st.info("No requests to display.")

else:
    widths = [1.1, 1.5, 2, 1.3, 1.3, 1.8, 1.2]
    headings = [
        "Request ID", "Employee", "Category",
        "Date", "Amount (EUR)", "Status", "Action"
    ]

    header = st.columns(widths)
    for col, label in zip(header, headings):
        col.markdown(f"**{label}**")

    for r in rows:
        with st.container(border=True):
            cols = st.columns(widths)
            cols[0].write(f'PR-{r["id"]:04d}')
            cols[1].write(r["employee"])
            cols[1].caption(r["department"])
            cols[2].write(r["category"])
            cols[3].write(show_date(
                r["reimbursement_date"] or r["purchase_date"]
            ))

            value = (
                r["reimbursement"]
                if r["reimbursement"] is not None
                else r["advance"]
            )

            cols[4].write(eur(value))
            cols[4].caption(
                "Reimbursement"
                if r["reimbursement"] is not None
                else "Advance"
            )

            labels = {
                "Purchase pending": "🟠 Pending",
                "Ready": "🟢 Ready to claim",
                "Reimbursement pending": "🟠 Pending",
                "Refused": "🔴 Refused",
                "Completed": "🟢 Approved"
            }

            cols[5].write(labels[r["status"]])

            if r["reason"]:
                cols[5].caption(r["reason"])

            if section == "Reimbursements" and r["status"] == "Ready":
                if cols[6].button("Complete", key=f'claim_{r["id"]}'):
                    reimbursement_dialog(r)
            else:
                label = "Review" if approval else "View"
                if cols[6].button(label, key=f'view_{r["id"]}'):
                    review_dialog(r, approval)
