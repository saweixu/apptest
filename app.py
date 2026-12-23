import streamlit as st
import sqlite3
import pymupdf as fitz

from pathlib import Path
from datetime import datetime
from decimal import Decimal
from contextlib import contextmanager
from zoneinfo import ZoneInfo
from html import escape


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
# CONFIGURATION
# ============================================================

DATABASE = "expenses.db"

ADMIN_NAME = "Demo Admin"

PDF_TEMPLATE = Path(__file__).with_name(
    "Athina_Logistics_Employee_Reimbursement.pdf"
)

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
    "Customs Clearance Service Fee",
    "Other"
]

ATTACHMENT_TYPES = [
    "Receipts",
    "Invoices",
    "Tickets",
    "Hotel Bill",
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


def money_pdf(value):

    return f"{(value or 0) / 100:,.2f}"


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
            position TEXT DEFAULT '',
            purchase_date TEXT NOT NULL,
            category TEXT NOT NULL,
            purpose TEXT NOT NULL,
            advance INTEGER NOT NULL,
            status TEXT NOT NULL,
            total INTEGER,
            received INTEGER,
            reimbursement INTEGER,
            reimbursement_date TEXT,
            attachment_types TEXT DEFAULT '',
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

        CREATE INDEX IF NOT EXISTS idx_requests_owner
        ON requests(owner);

        CREATE INDEX IF NOT EXISTS idx_requests_status
        ON requests(status);

        CREATE INDEX IF NOT EXISTS idx_files_request
        ON files(request_id);

        """)

        # Upgrade previous database versions

        existing_columns = {
            row["name"]
            for row in db.execute(
                "PRAGMA table_info(requests)"
            ).fetchall()
        }

        if "position" not in existing_columns:

            db.execute(
                """
                ALTER TABLE requests
                ADD COLUMN position TEXT DEFAULT ''
                """
            )

        if "attachment_types" not in existing_columns:

            db.execute(
                """
                ALTER TABLE requests
                ADD COLUMN attachment_types TEXT DEFAULT ''
                """
            )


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
        (request_id, stage)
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
# PDF REFERENCE NUMBER
# ============================================================

def get_reference(r):

    claim_date = datetime.fromisoformat(
        r["reimbursement_date"]
    )

    return (
        f"ATH-ER-{claim_date.year}-"
        f"{r['id']:03d}"
    )


# ============================================================
# PDF EXPORT
# ============================================================

def pdf_text(value):

    if value is None:
        return ""

    return escape(str(value)).replace(
        "\n",
        "<br>"
    )


def generate_pdf(request):

    r = dict(request)

    if r["status"] != "Completed":

        raise ValueError(
            "Only approved requests can be exported."
        )

    if not PDF_TEMPLATE.exists():

        raise FileNotFoundError(
            "Athina_Logistics_Employee_Reimbursement.pdf "
            "is missing from the GitHub repository."
        )

    reference = get_reference(r)

    claim_date = datetime.fromisoformat(
        r["reimbursement_date"]
    )

    months = [
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December"
    ]

    claim_month = (
        f"{months[claim_date.month - 1]} "
        f"{claim_date.year}"
    )

    categories = [
        item.strip().lower()
        for item in r["category"].split(",")
    ]

    attachments = [
        item.strip().lower()
        for item in (
            r.get("attachment_types") or ""
        ).split(",")
        if item.strip()
    ]

    known_categories = [
        item.lower()
        for item in CATEGORIES
        if item != "Other"
    ]

    other_categories = [
        item.strip()
        for item in r["category"].split(",")
        if item.strip().lower() not in known_categories
    ]

    def category_mark(name):

        selected = name.lower() in categories

        if name == "Other":
            selected = bool(other_categories)

        if selected:

            return (
                '<span class="checked">[X]</span>'
            )

        return '<span class="unchecked">[ ]</span>'

    def attachment_mark(name):

        if name.lower() in attachments:

            return (
                '<span class="checked">[X]</span>'
            )

        return '<span class="unchecked">[ ]</span>'

    employee = pdf_text(r["employee"])
    department = pdf_text(r["department"])
    position = pdf_text(r.get("position") or "")
    purpose = pdf_text(r["purpose"])

    other_text = pdf_text(
        ", ".join(other_categories)
    )

    claim_day = show_date(
        r["reimbursement_date"]
    )

    approval_day = show_date(
        r["reimbursement_approved"]
    )

    purchase_day = show_date(
        r["purchase_date"]
    )

    purchase_approval_day = show_date(
        r["purchase_approved"]
    )

    total = money_pdf(r["total"])
    received = money_pdf(r["received"])
    reimbursement = money_pdf(r["reimbursement"])
    advance_requested = money_pdf(r["advance"])

    approver = pdf_text(
        r["reimbursement_admin"]
    )

    request_id = f"PR-{r['id']:04d}"

    return_amount = max(
        0,
        (r["received"] or 0) - (r["total"] or 0)
    )

    adjustment = (
        (r["reimbursement"] or 0)
        - max(
            0,
            (r["total"] or 0)
            - (r["received"] or 0)
        )
    )

    extra_summary = ""

    if return_amount:

        extra_summary += f"""
        <tr>
            <td>Excess advance to return (EUR)</td>
            <td class="amount">
                {money_pdf(return_amount)}
            </td>
        </tr>
        """

    if adjustment:

        extra_summary += f"""
        <tr>
            <td>Manual adjustment (EUR)</td>
            <td class="amount">
                {money_pdf(adjustment)}
            </td>
        </tr>
        """

    # Generate a clean, non-editable PDF.
    # Only the logo area is copied from the original template.
    # Sample values and existing signatures are not reused.

    output = fitz.open()

    try:

        page = output.new_page(
            width=595,
            height=842
        )

        # Extract the original header logo area when available

        logo_inserted = False

        with fitz.open(str(PDF_TEMPLATE)) as template:

            source = template[0]

            title_matches = source.search_for(
                "Athina Logistics"
            )

            section_matches = source.search_for(
                "1. Employee Information"
            )

            if title_matches and section_matches:

                title_box = min(
                    title_matches,
                    key=lambda box: box.y0
                )

                section_box = min(
                    section_matches,
                    key=lambda box: box.y0
                )

                logo_rect = fitz.Rect(
                    0,
                    0,
                    max(0, title_box.x0 - 5),
                    max(0, section_box.y0 - 8)
                )

                if (
                    logo_rect.width > 30
                    and logo_rect.height > 15
                ):

                    logo_pix = source.get_pixmap(
                        matrix=fitz.Matrix(2, 2),
                        clip=logo_rect,
                        alpha=False,
                        annots=False
                    )

                    page.insert_image(
                        fitz.Rect(26, 15, 145, 75),
                        stream=logo_pix.tobytes("png"),
                        keep_proportion=True
                    )

                    logo_inserted = True

        # PDF header

        header_x = 150 if logo_inserted else 32

        page.insert_text(
            (header_x, 35),
            "Athina Logistics",
            fontsize=17,
            fontname="hebo",
            color=(0.10, 0.19, 0.36)
        )

        page.insert_text(
            (header_x, 54),
            "Employee Expense Reimbursement Form",
            fontsize=10,
            fontname="helv",
            color=(0.15, 0.15, 0.15)
        )

        page.insert_text(
            (435, 29),
            "Reference No.",
            fontsize=9,
            fontname="helv",
            color=(0.3, 0.3, 0.3)
        )

        page.insert_text(
            (435, 47),
            reference,
            fontsize=11,
            fontname="hebo",
            color=(0.10, 0.19, 0.36)
        )

        page.insert_text(
            (435, 63),
            request_id,
            fontsize=8,
            color=(0.35, 0.35, 0.35)
        )

        page.draw_line(
            (30, 78),
            (565, 78),
            color=(0.13, 0.25, 0.47),
            width=1.2
        )

        # PDF body

        css = """
        body {
            font-family: sans-serif;
            font-size: 10pt;
            color: #172033;
            margin: 0;
            padding: 0;
        }

        h2 {
            font-size: 11pt;
            color: #17365D;
            margin-top: 9pt;
            margin-bottom: 5pt;
            padding: 4pt;
            background-color: #EDF2F8;
        }

        table {
            width: 100%;
            border-collapse: collapse;
            margin-bottom: 3pt;
        }

        td {
            padding: 4pt;
            vertical-align: middle;
        }

        .label {
            width: 34%;
            font-weight: bold;
        }

        .field {
            border-bottom: 0.6pt solid #C8D1DD;
        }

        .purpose {
            border: 0.7pt solid #CBD5E1;
            padding: 7pt;
            min-height: 36pt;
        }

        .checked {
            color: #163D75;
            font-weight: bold;
        }

        .unchecked {
            color: #555555;
        }

        .amount {
            width: 36%;
            text-align: right;
            font-weight: bold;
        }

        .summary td {
            border-bottom: 0.6pt solid #D7DEE8;
        }

        .final {
            background-color: #EDF2F8;
            color: #17365D;
            font-weight: bold;
        }

        .small {
            font-size: 8pt;
            color: #526174;
        }

        .signature {
            padding-top: 12pt;
            padding-bottom: 10pt;
        }
        """

        html = f"""

        <h2>1. Employee Information</h2>

        <table>

            <tr>
                <td class="label">Employee Name</td>
                <td class="field">{employee}</td>
            </tr>

            <tr>
                <td class="label">Department</td>
                <td class="field">{department}</td>
            </tr>

            <tr>
                <td class="label">Position</td>
                <td class="field">{position}</td>
            </tr>

            <tr>
                <td class="label">Claim Month</td>
                <td class="field">{claim_month}</td>
            </tr>

            <tr>
                <td class="label">Date</td>
                <td class="field">{claim_day}</td>
            </tr>

        </table>

        <h2>2. Reimbursement Category</h2>

        <table>

            <tr>
                <td>
                    {category_mark("Travel expense")}
                    Travel Expense
                </td>
                <td>
                    {category_mark("Meal")}
                    Meal / Hospitality
                </td>
            </tr>

            <tr>
                <td>
                    {category_mark("Hotel")}
                    Hotel
                </td>
                <td>
                    {category_mark("Office purchase")}
                    Office Purchase
                </td>
            </tr>

            <tr>
                <td>
                    {category_mark("Gift purchase")}
                    Gift Purchase
                </td>
                <td>
                    {category_mark("Marketing expense")}
                    Marketing Expense
                </td>
            </tr>

            <tr>
                <td>
                    {category_mark("Duties prepayment")}
                    Duties Prepayment
                </td>
                <td>
                    {category_mark("Customs penalty")}
                    Customs Penalty / Fine
                </td>
            </tr>

            <tr>
                <td>
                    {category_mark("Truck service fee")}
                    Truck Service Fee
                </td>
                <td>
                    {category_mark("Customs Clearance Service Fee")}
                    Customs Clearance Service Fee
                </td>
            </tr>

            <tr>
                <td colspan="2">
                    {category_mark("Other")}
                    Other {other_text}
                </td>
            </tr>

        </table>

        <h2>3. Business Purpose</h2>

        <div class="purpose">
            {purpose}
        </div>

        <h2>4. Attachments</h2>

        <table>
            <tr>
                <td>{attachment_mark("Receipts")} Receipts</td>
                <td>{attachment_mark("Invoices")} Invoices</td>
                <td>{attachment_mark("Tickets")} Tickets</td>
                <td>{attachment_mark("Hotel Bill")} Hotel Bill</td>
                <td>{attachment_mark("Other")} Other</td>
            </tr>
        </table>

        <h2>5. Summary</h2>

        <table class="summary">

            <tr>
                <td>Total Amount (EUR)</td>
                <td class="amount">{total}</td>
            </tr>

            <tr>
                <td>Advance Received (EUR)</td>
                <td class="amount">{received}</td>
            </tr>

            {extra_summary}

            <tr class="final">
                <td>Amount to Reimburse (EUR)</td>
                <td class="amount">{reimbursement}</td>
            </tr>

        </table>

        <h2>6. Approval</h2>

        <table>

            <tr>
                <td class="signature">
                    Employee Signature: __________________
                </td>
                <td>
                    Date: {claim_day}
                </td>
            </tr>

            <tr>
                <td class="signature">
                    CEO: QIAO Xuepeng
                    &nbsp; Signature: ______________
                </td>
                <td>
                    Date: ______________
                </td>
            </tr>

        </table>

        <div class="small">
            Purchase request: {purchase_day}
            &nbsp; | &nbsp;
            Purchase approved: {purchase_approval_day}
            &nbsp; | &nbsp;
            Advance requested: EUR {advance_requested}
            <br>
            Reimbursement approved by {approver}
            on {approval_day}.
        </div>

        """

        result = page.insert_htmlbox(
            fitz.Rect(30, 83, 565, 793),
            html,
            css=css,
            scale_low=0
        )

        if result[0] < 0:

            raise ValueError(
                "Unable to fit PDF content."
            )

        page.draw_line(
            (30, 804),
            (565, 804),
            color=(0.75, 0.78, 0.82),
            width=0.6
        )

        page.insert_text(
            (320, 820),
            "Athina Logistics Internal Reimbursement Form",
            fontsize=9,
            color=(0.35, 0.35, 0.35)
        )

        output.set_metadata({
            "title": reference,
            "author": "Athina Logistics",
            "subject": "Employee Expense Reimbursement"
        })

        return output.tobytes(
            garbage=4,
            deflate=True
        )

    finally:

        output.close()


# ============================================================
# NOTIFICATION
# ============================================================

def finish(message):

    st.session_state["notice"] = message

    st.rerun()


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
            "👑 Admin"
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

    st.caption("SaW-X · Version 1.3")


# ============================================================
# DEMO IDENTITIES
# ============================================================

IS_ADMIN = page == "👑 Admin"

if IS_ADMIN:

    CURRENT_USER = "admin"

else:

    CURRENT_USER = "demo"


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

        st.write("**Position**")
        st.write(r["position"] or "-")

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
        "**Reimbursement request date**",
        show_date(r["reimbursement_date"])
    )

    st.write(
        "**Attachment Type**",
        r["attachment_types"] or "-"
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

            event_time = datetime.fromisoformat(
                event["event_date"]
            ).strftime("%d/%m/%Y %H:%M")

            st.write(
                f"**{event_time}**"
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

    a, b = st.columns(2)

    position = a.text_input(
        "Position",
        placeholder="Enter job title"
    )

    purchase_date = b.date_input(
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

    a, b = st.columns([3, 1])

    submit = a.button(
        "Submit Purchase Request",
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
                        position,
                        purchase_date,
                        category,
                        purpose,
                        advance,
                        status,
                        created
                    )
                    VALUES (?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        CURRENT_USER,
                        employee.strip(),
                        department,
                        position.strip(),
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

    if (
        not r
        or r["status"] != "Ready"
        or r["owner"] != CURRENT_USER
    ):

        st.warning(
            "This request is no longer available."
        )
        return

    purchase_information(r)

    st.divider()

    st.subheader("1. Receipt / Invoice Upload")

    previous_types = [
        item.strip()
        for item in (
            r["attachment_types"] or ""
        ).split(",")
        if item.strip() in ATTACHMENT_TYPES
    ]

    attachment_types = st.multiselect(
        "Attachment Type",
        ATTACHMENT_TYPES,
        default=previous_types,
        key=f"attachment_types_{request_id}"
    )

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

    original_balance = (
        (r["total"] or 0)
        - (r["received"] or 0)
    )

    if (
        r["reimbursement"] is not None
        and balance == original_balance
    ):

        default_amount = r["reimbursement"] / 100

    else:

        default_amount = max(0, balance) / 100

    amount = st.number_input(
        "Amount to reimburse (EUR)",
        min_value=0.0,
        value=default_amount,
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

        if not attachment_types:

            st.error(
                "Please select an attachment type."
            )
            return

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
                        attachment_types=?,
                        status=?,
                        reason=''

                    WHERE id=?
                    AND owner=?
                    AND status='Ready'
                    """,
                    (
                        cents(total),
                        cents(received),
                        cents(amount),
                        reimbursement_date.isoformat(),
                        ", ".join(attachment_types),
                        "Reimbursement pending",
                        request_id,
                        CURRENT_USER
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
# ADMIN REVIEW POPUP
# ============================================================

@st.dialog(
    "Request Details",
    width="large"
)
def review_dialog(
    request_id,
    approval=False,
    expected_status=None
):

    r = get_request(request_id)

    if not r:

        st.error("Request not found.")
        return

    if not IS_ADMIN and r["owner"] != CURRENT_USER:

        st.error("Access denied.")
        return

    purchase_information(r)

    if r["reimbursement_date"]:

        reimbursement_information(r)

    activity_history(request_id)

    can_approve = (
        IS_ADMIN
        and approval
        and r["status"] == expected_status
        and r["status"] in [
            "Purchase pending",
            "Reimbursement pending"
        ]
    )

    if not can_approve:

        if approval:

            st.warning(
                "This request has already been processed."
            )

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
            "appear in the applicant's Reimbursements."
        )

    else:

        st.subheader("Reimbursement Approval")

        st.info(
            "Once approved, this request will remain "
            "visible to the applicant and will also "
            "appear in Admin History."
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

    approve = a.button(
        "✓ Approve",
        key="approve_button",
        use_container_width=True
    )

    reject = b.button(
        "✕ Reject",
        key="reject_button",
        use_container_width=True
    )

    cancel = c.button(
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
                            ADMIN_NAME,
                            now(),
                            request_id
                        )
                    )

                    action = "Purchase approved"

                    message = (
                        f"PR-{request_id:04d} approved. "
                        f"The applicant can now complete "
                        f"the reimbursement request."
                    )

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
                            ADMIN_NAME,
                            now(),
                            request_id
                        )
                    )

                    action = "Reimbursement approved"

                    message = (
                        f"PR-{request_id:04d} approved "
                        f"and recorded in History."
                    )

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
                        f"to the applicant for correction."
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
                    ADMIN_NAME,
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
# NOTIFICATIONS
# ============================================================

if "notice" in st.session_state:

    st.success(
        st.session_state.pop("notice")
    )


# ============================================================
# COUNTERS
# ============================================================

purchase_pending = count_status(
    "Purchase pending"
)

reimbursement_pending = count_status(
    "Reimbursement pending"
)

completed_count = count_status(
    "Completed"
)


# ============================================================
# MAIN NAVIGATION
# ============================================================

if IS_ADMIN:

    st.title("💳 Expenses — Admin")

    options = [
        "Expenses",
        "Reimbursements",
        "Purchase Approvals",
        "Reimbursement Approvals",
        "History"
    ]

else:

    st.title("💳 Expenses")

    options = [
        "Expenses",
        "Reimbursements"
    ]


def section_label(option):

    if option == "Purchase Approvals":

        return f"Purchase Approvals ({purchase_pending})"

    if option == "Reimbursement Approvals":

        return (
            f"Reimbursement Approvals "
            f"({reimbursement_pending})"
        )

    return option


left, right = st.columns([5, 1])

with left:

    section = st.segmented_control(
        "Section",
        options,
        default="Expenses",
        format_func=section_label,
        label_visibility="collapsed",
        key=f"navigation_{CURRENT_USER}"
    )

if not section:

    section = "Expenses"


# ============================================================
# PERSONAL EXPENSES
# ============================================================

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

        WHERE owner=?

        AND status IN
        (
            'Purchase pending',
            'Refused'
        )

        ORDER BY id DESC
        """,
        (CURRENT_USER,)
    )


# ============================================================
# PERSONAL REIMBURSEMENTS
# ============================================================

elif section == "Reimbursements":

    rows = get_rows(
        """
        SELECT *
        FROM requests

        WHERE owner=?

        AND status IN
        (
            'Ready',
            'Reimbursement pending',
            'Completed'
        )

        ORDER BY

            CASE status
                WHEN 'Ready' THEN 1
                WHEN 'Reimbursement pending' THEN 2
                WHEN 'Completed' THEN 3
            END,

            id DESC
        """,
        (CURRENT_USER,)
    )


# ============================================================
# PURCHASE APPROVALS
# ============================================================

elif IS_ADMIN and section == "Purchase Approvals":

    rows = get_rows(
        """
        SELECT *
        FROM requests

        WHERE status='Purchase pending'

        ORDER BY id DESC
        """
    )


# ============================================================
# REIMBURSEMENT APPROVALS
# ============================================================

elif IS_ADMIN and section == "Reimbursement Approvals":

    rows = get_rows(
        """
        SELECT *
        FROM requests

        WHERE status='Reimbursement pending'

        ORDER BY id DESC
        """
    )


# ============================================================
# HISTORY
# ============================================================

elif IS_ADMIN and section == "History":

    rows = get_rows(
        """
        SELECT *
        FROM requests

        WHERE status='Completed'

        ORDER BY reimbursement_approved DESC
        """
    )

else:

    rows = []


# ============================================================
# HISTORY DASHBOARD
# ============================================================

if IS_ADMIN and section == "History":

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

    st.write("")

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
# SEARCH
# ============================================================

st.divider()

a, b = st.columns([3, 1])

with b:

    search = st.text_input(
        "Search",
        placeholder="Search request or employee",
        label_visibility="collapsed",
        key=f"search_{CURRENT_USER}_{section}"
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

with a:

    st.subheader(
        f"{section} ({len(rows)})"
    )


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
# HISTORY TABLE WITH PDF EXPORT
# ============================================================

if section == "History" and IS_ADMIN:

    if not PDF_TEMPLATE.exists():

        st.warning(
            "PDF template missing. Upload "
            "Athina_Logistics_Employee_Reimbursement.pdf "
            "to the same folder as app.py."
        )

    if not rows:

        st.info(
            "No approved reimbursements."
        )

    else:

        widths = [
            1.1,
            1.5,
            1.6,
            1.3,
            1.1,
            1.1,
            1.4,
            0.9,
            1.2
        ]

        headings = [
            "Request ID",
            "Employee",
            "Category",
            "Approval Date",
            "Total",
            "Advance",
            "Reimbursement",
            "Action",
            "Export"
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

                cols[3].write(
                    show_date(
                        r["reimbursement_approved"]
                    )
                )

                cols[4].write(
                    eur(r["total"])
                )

                cols[5].write(
                    eur(r["received"])
                )

                cols[6].markdown(
                    f"**{eur(r['reimbursement'])}**"
                )

                # VIEW BUTTON

                if cols[7].button(
                    "View",
                    key=f"history_{r['id']}",
                    use_container_width=True
                ):

                    review_dialog(
                        r["id"],
                        approval=False
                    )

                # EXPORT PDF BUTTON

                if PDF_TEMPLATE.exists():

                    try:

                        pdf_data = generate_pdf(r)

                        reference = get_reference(r)

                        employee_filename = "".join(
                            char if char.isalnum()
                            else "_"
                            for char in r["employee"]
                        )

                        filename = (
                            f"{reference}_"
                            f"{employee_filename}.pdf"
                        )

                        cols[8].download_button(
                            label="📄 Export PDF",
                            data=pdf_data,
                            file_name=filename,
                            mime="application/pdf",
                            key=f"export_pdf_{r['id']}",
                            use_container_width=True,
                            on_click="ignore",
                            type="primary"
                        )

                    except Exception as error:

                        cols[8].error(
                            f"PDF error: {error}"
                        )

                else:

                    cols[8].button(
                        "Export PDF",
                        key=f"missing_pdf_{r['id']}",
                        disabled=True,
                        use_container_width=True
                    )


# ============================================================
# NORMAL REQUEST TABLE
# ============================================================

elif not rows:

    if section == "Purchase Approvals":

        st.info(
            "No purchase requests awaiting approval."
        )

    elif section == "Reimbursement Approvals":

        st.info(
            "No reimbursements awaiting approval."
        )

    elif section == "Reimbursements":

        st.info(
            "Your approved purchases and reimbursement "
            "requests will appear here."
        )

    else:

        st.info(
            "No purchase requests to display."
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

            if r["status"] == "Completed":

                cols[5].caption(
                    show_date(
                        r["reimbursement_approved"]
                    )
                )

            # COMPLETE REIMBURSEMENT

            if (
                section == "Reimbursements"
                and r["status"] == "Ready"
                and r["owner"] == CURRENT_USER
            ):

                action_label = (
                    "Edit"
                    if r["reason"]
                    else "Complete"
                )

                if cols[6].button(
                    action_label,
                    key=f"claim_{r['id']}",
                    type="primary",
                    use_container_width=True
                ):

                    reimbursement_dialog(
                        r["id"]
                    )

            # PURCHASE APPROVAL

            elif (
                IS_ADMIN
                and section == "Purchase Approvals"
                and r["status"] == "Purchase pending"
            ):

                if cols[6].button(
                    "Review",
                    key=f"purchase_review_{r['id']}",
                    type="primary",
                    use_container_width=True
                ):

                    review_dialog(
                        r["id"],
                        approval=True,
                        expected_status="Purchase pending"
                    )

            # REIMBURSEMENT APPROVAL

            elif (
                IS_ADMIN
                and section == "Reimbursement Approvals"
                and r["status"] == "Reimbursement pending"
            ):

                if cols[6].button(
                    "Review",
                    key=f"reimbursement_review_{r['id']}",
                    type="primary",
                    use_container_width=True
                ):

                    review_dialog(
                        r["id"],
                        approval=True,
                        expected_status="Reimbursement pending"
                    )

            # VIEW ONLY

            else:

                if cols[6].button(
                    "View",
                    key=f"view_{r['id']}",
                    use_container_width=True
                ):

                    review_dialog(
                        r["id"],
                        approval=False
                    )

# ============================================================
# RESET DEMO DATA
# ============================================================

if IS_ADMIN:

    with st.sidebar:

        st.divider()

        with st.expander("🗑️ Reset Demo Data"):

            st.warning(
                "All requests, attachments and "
                "approval history will be deleted."
            )

            confirm = st.checkbox(
                "I confirm the deletion"
            )

            if st.button(
                "Delete all demo data",
                type="primary",
                disabled=not confirm,
                use_container_width=True
            ):

                with database() as db:

                    db.execute("DELETE FROM files")

                    db.execute("DELETE FROM events")

                    db.execute("DELETE FROM requests")

                    db.execute("""
                        DELETE FROM sqlite_sequence
                        WHERE name IN ('requests', 'files')
                    """)

                st.session_state.clear()

                st.session_state["notice"] = (
                    "All demo data has been deleted."
                )

                st.rerun()
