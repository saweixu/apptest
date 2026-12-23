import streamlit as st
import sqlite3

from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo


# ============================================================
# PAGE CONFIGURATION
# ============================================================

st.set_page_config(
    page_title="Expenses",
    page_icon="💳",
    layout="wide"
)


# ============================================================
# DESIGN
# ============================================================

st.markdown("""
<style>

.stApp {
    background-color: #F7F9FC;
}

.block-container {
    padding-top: 2rem;
    padding-bottom: 3rem;
}

h1, h2, h3 {
    color: #172554;
}

div.stButton > button {
    border-radius: 7px;
    font-weight: 500;
}

div.stButton > button[kind="primary"] {
    background-color: #203F80;
    border-color: #203F80;
    color: white;
}

div.stButton > button[kind="primary"]:hover {
    background-color: #152E65;
    border-color: #152E65;
    color: white;
}

[data-testid="stDialog"] [role="dialog"] {
    border-radius: 16px;
}

[data-testid="stSidebar"] {
    background-color: #FFFFFF;
}

[data-testid="stVerticalBlockBorderWrapper"] {
    background-color: white;
    border-radius: 10px;
}

[data-testid="stMetric"] {
    background: white;
    border: 1px solid #E5E7EB;
    border-radius: 12px;
    padding: 18px;
}

.st-key-approve_button button {
    background-color: #16803C !important;
    border-color: #16803C !important;
    color: white !important;
}

.st-key-reject_button button {
    background-color: #DC2626 !important;
    border-color: #DC2626 !important;
    color: white !important;
}

</style>
""", unsafe_allow_html=True)


# ============================================================
# DEMO MODE
# ============================================================

USER = "demo"

ADMIN = "Demo Admin"

DATABASE = "expenses.db"

DEPARTMENTS = [
    "CEO",
    "CFO",
    "Compliance",
    "Customs Clearance",
    "IT"
]

CATEGORIES = [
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


# ============================================================
# DATE AND MONEY
# ============================================================

def today():

    return datetime.now(
        ZoneInfo("Europe/Brussels")
    ).date()


def now():

    return datetime.now(
        ZoneInfo("Europe/Brussels")
    ).isoformat()


def show_date(value):

    if not value:
        return "-"

    return datetime.fromisoformat(
        value
    ).strftime("%d/%m/%Y")


def cents(value):

    return int(
        Decimal(str(value)).quantize(
            Decimal("0.01")
        ) * 100
    )


def eur(value):

    return f"€{(value or 0) / 100:,.2f}"


# ============================================================
# DATABASE CONNECTION
# ============================================================

@contextmanager
def database():

    db = sqlite3.connect(
        DATABASE,
        timeout=30
    )

    db.row_factory = sqlite3.Row

    try:

        yield db
        db.commit()

    except Exception:

        db.rollback()
        raise

    finally:

        db.close()


# ============================================================
# INITIALIZE DATABASE
# ============================================================

def initialize_database():

    with database() as db:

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


initialize_database()


# ============================================================
# DATABASE FUNCTIONS
# ============================================================

def get_rows(sql, params=()):

    with database() as db:

        return db.execute(
            sql,
            params
        ).fetchall()


def get_request(request_id):

    with database() as db:

        return db.execute(
            """
            SELECT *
            FROM requests
            WHERE id=?
            """,
            (request_id,)
        ).fetchone()


def add_event(
    db,
    request_id,
    actor,
    action,
    comment=""
):

    db.execute(
        """
        INSERT INTO events
        (
            request_id,
            actor,
            action,
            comment,
            event_date
        )
        VALUES (?,?,?,?,?)
        """,
        (
            request_id,
            actor,
            action,
            comment,
            now()
        )
    )


def count_status(status):

    rows = get_rows(
        """
        SELECT COUNT(*) AS quantity
        FROM requests
        WHERE status=?
        """,
        (status,)
    )

    return rows[0]["quantity"]


# ============================================================
# FILE MANAGEMENT
# ============================================================

def save_files(
    db,
    request_id,
    stage,
    uploads
):

    for file in uploads:

        db.execute(
            """
            INSERT INTO files
            (
                request_id,
                stage,
                filename,
                content
            )
            VALUES (?,?,?,?)
            """,
            (
                request_id,
                stage,
                file.name,
                file.getvalue()
            )
        )


def show_files(request_id, stage):

    files = get_rows(
        """
        SELECT *
        FROM files
        WHERE request_id=?
        AND stage=?
        ORDER BY id
        """,
        (
            request_id,
            stage
        )
    )

    if not files:

        st.caption("No attachment")
        return

    for file in files:

        st.download_button(
            label=f"📎 {file['filename']}",
            data=file["content"],
            file_name=file["filename"],
            key=f"download_{stage}_{file['id']}",
            on_click="ignore"
        )


# ============================================================
# NOTIFICATION
# ============================================================

def finish(message):

    st.session_state["notice"] = message

    st.rerun()


# ============================================================
# PURCHASE INFORMATION
# ============================================================

def purchase_information(r):

    st.subheader(
        f"Purchase Request — PR-{r['id']:04d}"
    )

    c1, c2 = st.columns(2)

    with c1:

        st.write("**Employee Name**")
        st.write(r["employee"])

        st.write("**Purchase Date**")
        st.write(show_date(r["purchase_date"]))

    with c2:

        st.write("**Department**")
        st.write(r["department"])

        st.write("**Purchase Category**")
        st.write(r["category"])

    st.write("**Business Purpose**")

    st.text(r["purpose"])

    st.info(
        f"Advance requested: {eur(r['advance'])}"
    )

    st.write("**Supporting Documents**")

    show_files(
        r["id"],
        "purchase"
    )

    if r["purchase_approved"]:

        st.success(
            f"Purchase approved by "
            f"{r['purchase_admin']} on "
            f"{show_date(r['purchase_approved'])}"
        )

    if r["reason"]:

        st.warning(
            f"Admin comment: {r['reason']}"
        )


# ============================================================
# REIMBURSEMENT INFORMATION
# ============================================================

def reimbursement_information(r):

    st.divider()

    st.subheader("Reimbursement Summary")

    a, b, c = st.columns(3)

    a.metric(
        "Total amount",
        eur(r["total"])
    )

    b.metric(
        "Advance received",
        eur(r["received"])
    )

    c.metric(
        "Amount to reimburse",
        eur(r["reimbursement"])
    )

    st.write(
        "**Request Date**",
        show_date(r["reimbursement_date"])
    )

    balance = (
        (r["total"] or 0)
        - (r["received"] or 0)
    )

    if balance < 0:

        st.warning(
            f"Excess advance to return: "
            f"{eur(-balance)}"
        )

    if max(0, balance) != r["reimbursement"]:

        st.warning(
            "The reimbursement amount was "
            "manually adjusted."
        )

    st.write("**Receipts / Invoices**")

    show_files(
        r["id"],
        "receipt"
    )

    if r["reimbursement_approved"]:

        st.success(
            f"Reimbursement approved by "
            f"{r['reimbursement_admin']} on "
            f"{show_date(r['reimbursement_approved'])}"
        )


# ============================================================
# ACTIVITY HISTORY
# ============================================================

def activity_history(request_id):

    with st.expander("Activity History"):

        events = get_rows(
            """
            SELECT *
            FROM events
            WHERE request_id=?
            ORDER BY rowid
            """,
            (request_id,)
        )

        for event in events:

            st.write(
                f"**{show_date(event['event_date'])}**"
                f" · {event['actor']}"
                f" · {event['action']}"
            )

            if event["comment"]:

                st.caption(event["comment"])


# ============================================================
# PURCHASE REQUEST POPUP
# ============================================================

@st.dialog(
    "Request a purchase",
    width="large"
)
def purchase_dialog():

    st.subheader("1. Employee Information")

    a, b = st.columns(2)

    employee = a.text_input(
        "Employee Name",
        placeholder="Enter employee name"
    )

    department = b.selectbox(
        "Department",
        DEPARTMENTS,
        index=None,
        placeholder="Select department"
    )

    purchase_date = st.date_input(
        "Date",
        value=today(),
        format="DD/MM/YYYY"
    )

    st.divider()

    st.subheader("2. Purchase Category")

    selected = []

    columns = st.columns(2)

    for i, category in enumerate(CATEGORIES):

        checked = columns[i % 2].checkbox(
            category,
            key=f"purchase_category_{i}"
        )

        if checked:

            selected.append(category)

    other = ""

    if "Other" in selected:

        other = st.text_input(
            "Please specify",
            placeholder="Enter purchase category"
        )

    st.divider()

    st.subheader("3. Business Purpose")

    purpose = st.text_area(
        "Business Purpose",
        placeholder="Describe the reason for this purchase",
        height=120,
        label_visibility="collapsed"
    )

    st.divider()

    st.subheader("4. File Upload")

    uploads = st.file_uploader(
        "Upload quotation or supporting documents",
        type=[
            "pdf",
            "png",
            "jpg",
            "jpeg",
            "webp",
            "xlsx",
            "docx"
        ],
        accept_multiple_files=True
    )

    st.divider()

    st.subheader("5. Advance Request")

    advance = st.number_input(
        "Advance requested (EUR)",
        min_value=0.0,
        value=0.0,
        step=10.0,
        format="%.2f"
    )

    st.caption(
        "Enter 0 if no advance is required."
    )

    st.divider()

    submit_col, cancel_col = st.columns([3, 1])

    submit = submit_col.button(
        "Submit Purchase Request",
        type="primary",
        use_container_width=True
    )

    cancel = cancel_col.button(
        "Cancel",
        use_container_width=True
    )

    if cancel:

        st.rerun()

    if submit:

        if not employee.strip():

            st.error("Please enter your name.")
            return

        if not department:

            st.error("Please select a department.")
            return

        if not purchase_date:

            st.error("Please select a date.")
            return

        if not selected:

            st.error(
                "Please select a purchase category."
            )
            return

        if "Other" in selected:

            if not other.strip():

                st.error(
                    "Please specify the other category."
                )
                return

            selected[
                selected.index("Other")
            ] = other.strip()

        if not purpose.strip():

            st.error(
                "Please enter the business purpose."
            )
            return

        try:

            with database() as db:

                cursor = db.execute(
                    """
                    INSERT INTO requests
                    (
                        owner,
                        employee,
                        department,
                        purchase_date,
                        category,
                        purpose,
                        advance,
                        status,
                        created
                    )
                    VALUES (?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        USER,
                        employee.strip(),
                        department,
                        purchase_date.isoformat(),
                        ", ".join(selected),
                        purpose.strip(),
                        cents(advance),
                        "Purchase pending",
                        now()
                    )
                )

                request_id = cursor.lastrowid

                save_files(
                    db,
                    request_id,
                    "purchase",
                    uploads
                )

                add_event(
                    db,
                    request_id,
                    employee.strip(),
                    "Purchase submitted"
                )

        except sqlite3.Error as error:

            st.error(
                f"Unable to save purchase request: {error}"
            )
            return

        finish(
            f"PR-{request_id:04d} successfully "
            f"submitted for approval."
        )


# ============================================================
# REIMBURSEMENT POPUP
# ============================================================

@st.dialog(
    "Request Reimbursement",
    width="large"
)
def reimbursement_dialog(request_id):

    r = get_request(request_id)

    if not r or r["status"] != "Ready":

        st.warning(
            "This request is no longer available."
        )
        return

    purchase_information(r)

    st.divider()

    st.subheader("1. Receipt / Invoice Upload")

    uploads = st.file_uploader(
        "Upload receipts or invoices",
        type=[
            "pdf",
            "png",
            "jpg",
            "jpeg",
            "webp"
        ],
        accept_multiple_files=True,
        key=f"receipt_upload_{request_id}"
    )

    existing_files = get_rows(
        """
        SELECT id
        FROM files
        WHERE request_id=?
        AND stage='receipt'
        """,
        (request_id,)
    )

    if existing_files:

        st.write("**Previous documents**")

        show_files(
            request_id,
            "receipt"
        )

    st.divider()

    st.subheader("2. Summary")

    total = st.number_input(
        "Total amount (EUR)",
        min_value=0.0,
        value=(r["total"] or 0) / 100,
        step=1.0,
        format="%.2f",
        key=f"total_{request_id}"
    )

    received = st.number_input(
        "Advance received (EUR)",
        min_value=0.0,
        value=(r["received"] or 0) / 100,
        step=1.0,
        format="%.2f",
        key=f"received_{request_id}"
    )

    st.caption(
        f"Original advance requested: "
        f"{eur(r['advance'])}"
    )

    balance = cents(total) - cents(received)

    if balance >= 0:

        st.info(
            f"Calculated reimbursement: {eur(balance)}"
        )

    else:

        st.warning(
            f"Excess advance to return: "
            f"{eur(-balance)}"
        )

    amount = st.number_input(
        "Amount to reimburse (EUR)",
        min_value=0.0,
        value=max(0, balance) / 100,
        step=1.0,
        format="%.2f",
        key=f"amount_{request_id}_{balance}"
    )

    adjustment = ""

    if cents(amount) != max(0, balance):

        adjustment = st.text_input(
            "Reason for manual adjustment"
        )

    reimbursement_date = st.date_input(
        "Reimbursement request date",
        value=today(),
        format="DD/MM/YYYY"
    )

    st.divider()

    a, b = st.columns([3, 1])

    submit = a.button(
        "Submit Reimbursement Request",
        type="primary",
        use_container_width=True
    )

    cancel = b.button(
        "Cancel",
        use_container_width=True
    )

    if cancel:

        st.rerun()

    if submit:

        if total <= 0:

            st.error(
                "Please enter the total amount."
            )
            return

        if not reimbursement_date:

            st.error("Please select a date.")
            return

        if not uploads and not existing_files:

            st.error(
                "Please upload a receipt or invoice."
            )
            return

        if (
            cents(amount) != max(0, balance)
            and not adjustment.strip()
        ):

            st.error(
                "Please explain the manual adjustment."
            )
            return

        try:

            with database() as db:

                cursor = db.execute(
                    """
                    UPDATE requests SET

                        total=?,
                        received=?,
                        reimbursement=?,
                        reimbursement_date=?,
                        status=?,
                        reason=''

                    WHERE id=?
                    AND status='Ready'
                    """,
                    (
                        cents(total),
                        cents(received),
                        cents(amount),
                        reimbursement_date.isoformat(),
                        "Reimbursement pending",
                        request_id
                    )
                )

                if cursor.rowcount != 1:

                    st.error(
                        "This request was already processed."
                    )
                    return

                save_files(
                    db,
                    request_id,
                    "receipt",
                    uploads
                )

                add_event(
                    db,
                    request_id,
                    r["employee"],
                    "Reimbursement submitted",
                    adjustment.strip()
                )

        except sqlite3.Error as error:

            st.error(
                f"Unable to save reimbursement: {error}"
            )
            return

        finish(
            "Reimbursement successfully "
            "submitted for approval."
        )


# ============================================================
# ADMIN REVIEW AND APPROVAL POPUP
# ============================================================

@st.dialog(
    "Request Details",
    width="large"
)
def review_dialog(request_id, is_admin=False):

    r = get_request(request_id)

    if not r:

        st.error("Request not found.")
        return

    purchase_information(r)

    if r["reimbursement_date"]:

        reimbursement_information(r)

    activity_history(request_id)

    can_approve = (
        is_admin
        and r["status"] in [
            "Purchase pending",
            "Reimbursement pending"
        ]
    )

    if not can_approve:

        if st.button(
            "Close",
            use_container_width=True
        ):

            st.rerun()

        return

    is_purchase = (
        r["status"] == "Purchase pending"
    )

    st.divider()

    if is_purchase:

        st.subheader("Purchase Approval")

        st.info(
            "Once approved, this request will "
            "automatically move to Reimbursements."
        )

    else:

        st.subheader("Reimbursement Approval")

        st.info(
            "Once approved, this request will "
            "automatically move to History."
        )

    comment = st.text_area(
        "Comment / Reason for rejection",
        placeholder="Enter your comment here",
        height=100,
        key=f"comment_{request_id}"
    )

    st.caption(
        "A reason is required when rejecting a request."
    )

    a, b, c = st.columns(3)

    with a:

        approve = st.button(
            "✓ Approve",
            key="approve_button",
            use_container_width=True
        )

    with b:

        reject = st.button(
            "✕ Reject",
            key="reject_button",
            use_container_width=True
        )

    with c:

        cancel = st.button(
            "Cancel",
            use_container_width=True
        )

    if cancel:

        st.rerun()

    if reject and not comment.strip():

        st.error(
            "Please enter a reason for rejection."
        )
        return

    if approve or reject:

        try:

            with database() as db:

                # ============================================
                # APPROVE PURCHASE
                # ============================================

                if approve and is_purchase:

                    cursor = db.execute(
                        """
                        UPDATE requests SET

                            status='Ready',
                            purchase_admin=?,
                            purchase_approved=?,
                            reason=''

                        WHERE id=?
                        AND status='Purchase pending'
                        """,
                        (
                            ADMIN,
                            now(),
                            request_id
                        )
                    )

                    action = "Purchase approved"

                    message = (
                        f"PR-{request_id:04d} approved. "
                        f"The employee can now complete "
                        f"the reimbursement request."
                    )

                # ============================================
                # APPROVE REIMBURSEMENT
                # ============================================

                elif approve and not is_purchase:

                    cursor = db.execute(
                        """
                        UPDATE requests SET

                            status='Completed',
                            reimbursement_admin=?,
                            reimbursement_approved=?,
                            reason=''

                        WHERE id=?
                        AND status='Reimbursement pending'
                        """,
                        (
                            ADMIN,
                            now(),
                            request_id
                        )
                    )

                    action = "Reimbursement approved"

                    message = (
                        f"PR-{request_id:04d} approved "
                        f"and moved to History."
                    )

                # ============================================
                # REJECT PURCHASE
                # ============================================

                elif reject and is_purchase:

                    cursor = db.execute(
                        """
                        UPDATE requests SET

                            status='Refused',
                            reason=?

                        WHERE id=?
                        AND status='Purchase pending'
                        """,
                        (
                            comment.strip(),
                            request_id
                        )
                    )

                    action = "Purchase rejected"

                    message = (
                        f"PR-{request_id:04d} rejected."
                    )

                # ============================================
                # REJECT REIMBURSEMENT
                # ============================================

                else:

                    cursor = db.execute(
                        """
                        UPDATE requests SET

                            status='Ready',
                            reason=?

                        WHERE id=?
                        AND status='Reimbursement pending'
                        """,
                        (
                            comment.strip(),
                            request_id
                        )
                    )

                    action = "Reimbursement rejected"

                    message = (
                        f"PR-{request_id:04d} returned "
                        f"to the employee for correction."
                    )

                if cursor.rowcount != 1:

                    st.error(
                        "This request has already "
                        "been processed."
                    )
                    return

                add_event(
                    db,
                    request_id,
                    ADMIN,
                    action,
                    comment.strip()
                )

        except sqlite3.Error as error:

            st.error(
                f"Unable to save approval: {error}"
            )
            return

        finish(message)


# ============================================================
# SIDEBAR
# ============================================================

with st.sidebar:

    st.title("💳 Expenses")

    st.caption(
        "Purchase & Reimbursement Management"
    )

    st.divider()

    page = st.radio(
        "Navigation",
        [
            "👤 Employee",
            "👑 Admin",
            "📋 History"
        ]
    )

    st.divider()

    st.info(
        "Demo Mode\n\n"
        "No password required."
    )

    if st.button(
        "🔄 Refresh",
        use_container_width=True
    ):

        st.rerun()

    st.caption("SaW-X · Version 1.1")


# ============================================================
# DETECT ADMIN MODE
# ============================================================

is_admin = page == "👑 Admin"


# ============================================================
# NOTIFICATIONS
# ============================================================

if "notice" in st.session_state:

    st.success(
        st.session_state.pop("notice")
    )


# ============================================================
# REQUEST COUNTERS
# ============================================================

purchase_pending = count_status(
    "Purchase pending"
)

reimbursement_pending = count_status(
    "Reimbursement pending"
)

ready_count = count_status(
    "Ready"
)

completed_count = count_status(
    "Completed"
)


# ============================================================
# HISTORY PAGE
# ============================================================

if page == "📋 History":

    st.title("📋 History")

    section = "History"

    rows = get_rows(
        """
        SELECT *
        FROM requests
        WHERE status='Completed'
        ORDER BY reimbursement_approved DESC
        """
    )

    total_expenses = sum(
        r["total"] or 0
        for r in rows
    )

    total_advances = sum(
        r["received"] or 0
        for r in rows
    )

    total_reimbursements = sum(
        r["reimbursement"] or 0
        for r in rows
    )

    a, b, c, d = st.columns(4)

    a.metric(
        "Completed",
        completed_count
    )

    b.metric(
        "Total Expenses",
        eur(total_expenses)
    )

    c.metric(
        "Advance Received",
        eur(total_advances)
    )

    d.metric(
        "Approved Reimbursements",
        eur(total_reimbursements)
    )


# ============================================================
# EMPLOYEE AND ADMIN PAGES
# ============================================================

else:

    if is_admin:

        st.title("💳 Expenses — Admin")

        options = [
            "Expenses",
            "Reimbursements",
            "Purchase Approvals",
            "Reimbursement Approvals"
        ]

    else:

        st.title("💳 Expenses")

        options = [
            "Expenses",
            "Reimbursements"
        ]

    left, right = st.columns([5, 1])

    with left:

        section = st.segmented_control(
            "Section",
            options,
            default="Expenses",
            label_visibility="collapsed",
            key=f"navigation_{page}"
        )

    if not section:

        section = "Expenses"

    # ========================================================
    # EXPENSES
    # ========================================================

    if section == "Expenses":

        with right:

            if st.button(
                "＋ Request a purchase",
                type="primary",
                use_container_width=True
            ):

                purchase_dialog()

        rows = get_rows(
            """
            SELECT *
            FROM requests
            WHERE status IN
            (
                'Purchase pending',
                'Refused'
            )
            ORDER BY id DESC
            """
        )

    # ========================================================
    # REIMBURSEMENTS
    # ========================================================

    elif section == "Reimbursements":

        rows = get_rows(
            """
            SELECT *
            FROM requests
            WHERE status IN
            (
                'Ready',
                'Reimbursement pending'
            )
            ORDER BY id DESC
            """
        )

    # ========================================================
    # PURCHASE APPROVALS
    # ========================================================

    elif section == "Purchase Approvals":

        rows = get_rows(
            """
            SELECT *
            FROM requests
            WHERE status='Purchase pending'
            ORDER BY id DESC
            """
        )

    # ========================================================
    # REIMBURSEMENT APPROVALS
    # ========================================================

    elif section == "Reimbursement Approvals":

        rows = get_rows(
            """
            SELECT *
            FROM requests
            WHERE status='Reimbursement pending'
            ORDER BY id DESC
            """
        )

    else:

        rows = []


# ============================================================
# ADMIN DASHBOARD
# ============================================================

if is_admin:

    st.write("")

    a, b, c, d = st.columns(4)

    a.metric(
        "Purchase Approvals",
        purchase_pending
    )

    b.metric(
        "Ready for Reimbursement",
        ready_count
    )

    c.metric(
        "Reimbursement Approvals",
        reimbursement_pending
    )

    d.metric(
        "Completed",
        completed_count
    )


# ============================================================
# SEARCH
# ============================================================

st.divider()

a, b = st.columns([3, 1])

with a:

    st.subheader(
        f"{section} ({len(rows)})"
    )

with b:

    search = st.text_input(
        "Search",
        placeholder="Search request or employee",
        label_visibility="collapsed"
    )

if search.strip():

    keyword = search.strip().lower()

    rows = [
        r for r in rows
        if keyword in (
            f"PR-{r['id']:04d} "
            f"{r['employee']} "
            f"{r['department']} "
            f"{r['category']} "
            f"{r['purpose']}"
        ).lower()
    ]


# ============================================================
# STATUS DISPLAY
# ============================================================

STATUS_LABELS = {

    "Purchase pending":
        "🟠 Pending approval",

    "Ready":
        "🟢 Purchase approved",

    "Reimbursement pending":
        "🟠 Pending approval",

    "Refused":
        "🔴 Refused",

    "Completed":
        "🟢 Approved"

}


# ============================================================
# REQUEST TABLE
# ============================================================

if not rows:

    st.info(
        "No requests to display."
    )

else:

    widths = [
        1.1,
        1.5,
        2.0,
        1.3,
        1.3,
        1.7,
        1.2
    ]

    headings = [
        "Request ID",
        "Employee",
        "Category",
        "Date",
        "Amount (EUR)",
        "Status",
        "Action"
    ]

    headers = st.columns(widths)

    for col, heading in zip(
        headers,
        headings
    ):

        col.markdown(
            f"**{heading}**"
        )

    for r in rows:

        with st.container(border=True):

            cols = st.columns(widths)

            cols[0].markdown(
                f"**PR-{r['id']:04d}**"
            )

            cols[1].write(
                r["employee"]
            )

            cols[1].caption(
                r["department"]
            )

            cols[2].write(
                r["category"]
            )

            purpose_preview = r["purpose"]

            if len(purpose_preview) > 65:

                purpose_preview = (
                    purpose_preview[:65] + "..."
                )

            cols[2].caption(
                purpose_preview
            )

            display_date = (
                r["reimbursement_date"]
                or r["purchase_date"]
            )

            cols[3].write(
                show_date(display_date)
            )

            if r["reimbursement"] is not None:

                cols[4].markdown(
                    f"**{eur(r['reimbursement'])}**"
                )

                cols[4].caption(
                    "Reimbursement"
                )

            else:

                cols[4].markdown(
                    f"**{eur(r['advance'])}**"
                )

                cols[4].caption(
                    "Advance requested"
                )

            # ================================================
            # STATUS
            # ================================================

            if (
                r["status"] == "Ready"
                and r["reason"]
            ):

                cols[5].write(
                    "🔴 Correction required"
                )

            else:

                cols[5].write(
                    STATUS_LABELS.get(
                        r["status"],
                        r["status"]
                    )
                )

            if r["reason"]:

                cols[5].caption(
                    r["reason"]
                )

            # ================================================
            # APPROVED PURCHASE
            # COMPLETE REIMBURSEMENT
            # ================================================

            if (
                section == "Reimbursements"
                and r["status"] == "Ready"
            ):

                if cols[6].button(
                    "Complete",
                    key=f"claim_{r['id']}",
                    type="primary",
                    use_container_width=True
                ):

                    reimbursement_dialog(
                        r["id"]
                    )

            # ================================================
            # ADMIN APPROVAL
            # AVAILABLE IN ALL ADMIN TABS
            # ================================================

            elif (
                is_admin
                and r["status"] in [
                    "Purchase pending",
                    "Reimbursement pending"
                ]
            ):

                if cols[6].button(
                    "Review",
                    key=f"review_{r['id']}",
                    type="primary",
                    use_container_width=True
                ):

                    review_dialog(
                        r["id"],
                        is_admin=True
                    )

            # ================================================
            # EMPLOYEE OR HISTORY VIEW
            # ================================================

            else:

                if cols[6].button(
                    "View",
                    key=f"view_{r['id']}",
                    use_container_width=True
                ):

                    review_dialog(
                        r["id"],
                        is_admin=False
                    )
