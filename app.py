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

BASE_DIR = Path(__file__).parent

PDF_TEMPLATE = BASE_DIR / (
    "Athina_Logistics_Employee_Reimbursement.pdf"
)

if not PDF_TEMPLATE.exists():

    PDF_TEMPLATE = BASE_DIR / (
        "Athina_Logistics_Employee_Reimbursement(1).pdf"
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
# DATABASE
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
# PDF REFERENCE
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
# PDF EXPORT VERSION 1.4
# FIXED COORDINATES
# ============================================================

def generate_pdf(request):

    r = dict(request)

    if r["status"] != "Completed":

        raise ValueError(
            "Only approved requests can be exported."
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

    doc = fitz.open()

    try:

        page = doc.new_page(
            width=595,
            height=842
        )

        NAVY = (0.10, 0.21, 0.39)
        BLACK = (0.10, 0.12, 0.16)
        GREY = (0.36, 0.40, 0.46)
        BORDER = (0.76, 0.80, 0.85)
        LIGHT = (0.92, 0.95, 0.98)

        # ----------------------------------------------------
        # PDF HELPERS
        # ----------------------------------------------------

        def text(
            x,
            y,
            value,
            size=10,
            bold=False,
            color=BLACK
        ):

            page.insert_text(
                (x, y),
                str(value or ""),
                fontsize=size,
                fontname="hebo" if bold else "helv",
                color=color
            )

        def field(
            x1,
            y1,
            x2,
            y2,
            value,
            size=10,
            bold=False,
            align="left"
        ):

            content = escape(
                str(value or "")
            ).replace("\n", "<br>")

            weight = "bold" if bold else "normal"

            css = f"""
            body {{
                margin: 0;
                padding: 0;
                font-family: sans-serif;
                font-size: {size}pt;
                font-weight: {weight};
                color: #172033;
                text-align: {align};
                line-height: 1.15;
            }}
            """

            result = page.insert_htmlbox(
                fitz.Rect(x1, y1, x2, y2),
                content,
                css=css,
                scale_low=0
            )

            if result[0] < 0:

                raise ValueError(
                    "Unable to fit PDF field."
                )

        def line(x1, y1, x2, y2):

            page.draw_line(
                (x1, y1),
                (x2, y2),
                color=BORDER,
                width=0.6
            )

        def section(y, title):

            page.draw_rect(
                fitz.Rect(30, y, 565, y + 20),
                color=None,
                fill=LIGHT
            )

            text(
                36,
                y + 14,
                title,
                size=10.5,
                bold=True,
                color=NAVY
            )

        def checkbox(x, y, label, checked):

            page.draw_rect(
                fitz.Rect(
                    x,
                    y - 9,
                    x + 10,
                    y + 1
                ),
                color=GREY,
                width=0.8
            )

            if checked:

                page.draw_line(
                    (x + 2, y - 4),
                    (x + 4, y - 1),
                    color=NAVY,
                    width=1.5
                )

                page.draw_line(
                    (x + 4, y - 1),
                    (x + 9, y - 8),
                    color=NAVY,
                    width=1.5
                )

            text(
                x + 16,
                y,
                label,
                size=9.5
            )

        # ----------------------------------------------------
        # HEADER AND ORIGINAL LOGO
        # ----------------------------------------------------

        logo_inserted = False

        if PDF_TEMPLATE.exists():

            try:

                with fitz.open(
                    str(PDF_TEMPLATE)
                ) as template:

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
                            title_box.x0 - 5,
                            section_box.y0 - 8
                        )

                        if (
                            logo_rect.width > 30
                            and logo_rect.height > 15
                        ):

                            pix = source.get_pixmap(
                                matrix=fitz.Matrix(3, 3),
                                clip=logo_rect,
                                alpha=False,
                                annots=False
                            )

                            page.insert_image(
                                fitz.Rect(
                                    25,
                                    10,
                                    145,
                                    75
                                ),
                                stream=pix.tobytes("png"),
                                keep_proportion=True
                            )

                            logo_inserted = True

            except Exception:

                logo_inserted = False

        header_x = 150 if logo_inserted else 32

        text(
            header_x,
            35,
            "Athina Logistics",
            17,
            True,
            NAVY
        )

        text(
            header_x,
            54,
            "Employee Expense Reimbursement Form",
            10
        )

        text(
            435,
            29,
            "Reference No.",
            9,
            False,
            GREY
        )

        text(
            435,
            47,
            reference,
            11,
            True,
            NAVY
        )

        text(
            435,
            63,
            f"PR-{r['id']:04d}",
            8,
            False,
            GREY
        )

        page.draw_line(
            (30, 78),
            (565, 78),
            color=NAVY,
            width=1.2
        )

        # ----------------------------------------------------
        # 1. EMPLOYEE INFORMATION
        # FIXED LABEL AND VALUE COLUMNS
        # ----------------------------------------------------

        section(
            90,
            "1. Employee Information"
        )

        information = [
            ("Employee Name", r["employee"]),
            ("Department", r["department"]),
            ("Position", r.get("position") or ""),
            ("Claim Month", claim_month),
            ("Date", show_date(r["reimbursement_date"]))
        ]

        for i, (label, value) in enumerate(information):

            y = 128 + i * 22

            text(
                36,
                y,
                label,
                10,
                True
            )

            field(
                185,
                y - 11,
                555,
                y + 6,
                value,
                size=10
            )

            line(
                180,
                y + 5,
                560,
                y + 5
            )

        # ----------------------------------------------------
        # 2. REIMBURSEMENT CATEGORY
        # ----------------------------------------------------

        section(
            232,
            "2. Reimbursement Category"
        )

        left_categories = [
            ("Travel expense", "Travel Expense"),
            ("Hotel", "Hotel"),
            ("Gift purchase", "Gift Purchase"),
            ("Duties prepayment", "Duties Prepayment"),
            ("Truck service fee", "Truck Service Fee")
        ]

        right_categories = [
            ("Meal", "Meal / Hospitality"),
            ("Office purchase", "Office Purchase"),
            ("Marketing expense", "Marketing Expense"),
            ("Customs penalty", "Customs Penalty / Fine"),
            (
                "Customs Clearance Service Fee",
                "Customs Clearance Service Fee"
            )
        ]

        for i, (key, label) in enumerate(left_categories):

            checkbox(
                40,
                269 + i * 18,
                label,
                key.lower() in categories
            )

        for i, (key, label) in enumerate(right_categories):

            checkbox(
                305,
                269 + i * 18,
                label,
                key.lower() in categories
            )

        checkbox(
            40,
            359,
            "Other",
            bool(other_categories)
        )

        field(
            100,
            348,
            555,
            365,
            ", ".join(other_categories),
            size=9
        )

        # ----------------------------------------------------
        # 3. BUSINESS PURPOSE
        # ----------------------------------------------------

        section(
            376,
            "3. Business Purpose"
        )

        page.draw_rect(
            fitz.Rect(35, 405, 560, 470),
            color=BORDER,
            width=0.7
        )

        purpose = r["purpose"] or ""

        long_purpose = len(purpose) > 400

        if long_purpose:

            purpose_display = (
                purpose[:350]
                + " ... (continued on next page)"
            )

        else:

            purpose_display = purpose

        field(
            42,
            411,
            553,
            464,
            purpose_display,
            size=10
        )

        # ----------------------------------------------------
        # 4. ATTACHMENTS
        # ----------------------------------------------------

        section(
            482,
            "4. Attachments"
        )

        attachment_positions = [
            (40, "Receipts"),
            (145, "Invoices"),
            (245, "Tickets"),
            (335, "Hotel Bill"),
            (455, "Other")
        ]

        for x, label in attachment_positions:

            checkbox(
                x,
                522,
                label,
                label.lower() in attachments
            )

        # ----------------------------------------------------
        # 5. SUMMARY
        # ----------------------------------------------------

        section(
            540,
            "5. Summary"
        )

        summary_rows = [
            (
                "Total Amount (EUR)",
                money_pdf(r["total"])
            ),
            (
                "Advance Received (EUR)",
                money_pdf(r["received"])
            ),
            (
                "Amount to Reimburse (EUR)",
                money_pdf(r["reimbursement"])
            )
        ]

        for i, (label, value) in enumerate(summary_rows):

            y = 579 + i * 24

            if i == 2:

                page.draw_rect(
                    fitz.Rect(
                        34,
                        y - 15,
                        561,
                        y + 6
                    ),
                    color=None,
                    fill=LIGHT
                )

            text(
                40,
                y,
                label,
                10,
                i == 2,
                NAVY if i == 2 else BLACK
            )

            field(
                330,
                y - 12,
                550,
                y + 5,
                value,
                size=11,
                bold=True,
                align="right"
            )

            line(
                35,
                y + 7,
                560,
                y + 7
            )

        balance = (
            (r["total"] or 0)
            - (r["received"] or 0)
        )

        if balance < 0:

            text(
                40,
                647,
                "Excess advance to return: EUR "
                + money_pdf(-balance),
                8,
                False,
                GREY
            )

        elif max(0, balance) != r["reimbursement"]:

            text(
                40,
                647,
                "Reimbursement amount manually adjusted.",
                8,
                False,
                GREY
            )

        # ----------------------------------------------------
        # 6. APPROVAL
        # ----------------------------------------------------

        section(
            657,
            "6. Approval"
        )

        text(
            36,
            702,
            "Employee Signature:",
            9.5,
            True
        )

        line(
            140,
            704,
            315,
            704
        )

        text(
            350,
            702,
            "Date:",
            9.5,
            True
        )

        text(
            390,
            702,
            show_date(r["reimbursement_date"]),
            9.5
        )

        line(
            385,
            704,
            555,
            704
        )

        text(
            36,
            740,
            "CEO: QIAO Xuepeng",
            9,
            True
        )

        text(
            145,
            740,
            "Signature:",
            9
        )

        line(
            195,
            742,
            315,
            742
        )

        text(
            350,
            740,
            "Date:",
            9.5,
            True
        )

        line(
            385,
            742,
            555,
            742
        )

        # ----------------------------------------------------
        # APPROVAL RECORD
        # ----------------------------------------------------

        field(
            35,
            757,
            560,
            779,
            (
                f"Purchase date: "
                f"{show_date(r['purchase_date'])}"
                f"     |     Purchase approved: "
                f"{show_date(r['purchase_approved'])}"
                f"     |     Advance requested: EUR "
                f"{money_pdf(r['advance'])}"
            ),
            size=8
        )

        field(
            35,
            778,
            560,
            799,
            (
                f"Reimbursement approved by "
                f"{r['reimbursement_admin'] or ''}"
                f" on "
                f"{show_date(r['reimbursement_approved'])}"
            ),
            size=8
        )

        line(
            30,
            805,
            565,
            805
        )

        text(
            320,
            821,
            "Athina Logistics Internal Reimbursement Form",
            9,
            False,
            GREY
        )

        # ----------------------------------------------------
        # LONG BUSINESS PURPOSE APPENDIX
        # ----------------------------------------------------

        if long_purpose:

            for start in range(
                0,
                len(purpose),
                1800
            ):

                page = doc.new_page(
                    width=595,
                    height=842
                )

                text(
                    30,
                    40,
                    "Athina Logistics",
                    16,
                    True,
                    NAVY
                )

                text(
                    410,
                    40,
                    reference,
                    11,
                    True,
                    NAVY
                )

                section(
                    65,
                    "Business Purpose - Additional Information"
                )

                field(
                    40,
                    100,
                    555,
                    790,
                    purpose[start:start + 1800],
                    size=11
                )

        doc.set_metadata({
            "title": reference,
            "author": "Athina Logistics",
            "subject": "Employee Expense Reimbursement"
        })

        return doc.tobytes(
            garbage=4,
            deflate=True
        )

    finally:

        doc.close()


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


# ============================================================
# DEMO IDENTITIES
# ============================================================

IS_ADMIN = page == "👑 Admin"

CURRENT_USER = "admin" if IS_ADMIN else "demo"


# ============================================================
# RESET DEMO DATA
# ============================================================

if IS_ADMIN:

    with st.sidebar:

        st.divider()

        with st.expander("🗑️ Reset Demo Data"):

            st.warning(
                "All requests, uploaded documents "
                "and approval history will be deleted."
            )

            confirm_reset = st.checkbox(
                "I confirm the deletion",
                key="confirm_reset"
            )

            if st.button(
                "Delete all demo data",
                disabled=not confirm_reset,
                type="primary",
                use_container_width=True
            ):

                with database() as db:

                    db.execute(
                        "DELETE FROM files"
                    )

                    db.execute(
                        "DELETE FROM events"
                    )

                    db.execute(
                        "DELETE FROM requests"
                    )

                    db.execute(
                        """
                        DELETE FROM sqlite_sequence
                        WHERE name IN ('requests', 'files')
                        """
                    )

                st.session_state.clear()

                finish(
                    "All demo data has been deleted."
                )

with st.sidebar:

    st.caption("SaW-X · Version 1.4")


# ============================================================
# PURCHASE DETAILS
# ============================================================

def purchase_information(r):

    st.subheader(
        f"Purchase Request — PR-{r['id']:04d}"
    )

    a, b = st.columns(2)

    with a:

        st.write("**Employee Name**")
        st.write(r["employee"])

        st.write("**Position**")
        st.write(r["position"] or "-")

        st.write("**Purchase Date**")
        st.write(show_date(r["purchase_date"]))

    with b:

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
# REIMBURSEMENT DETAILS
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

        if columns[i % 2].checkbox(
            category,
            key=f"purchase_category_{i}"
        ):

            selected.append(category)

    other = ""

    if "Other" in selected:

        other = st.text_input(
            "Please specify"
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

    if b.button(
        "Cancel",
        use_container_width=True
    ):

        st.rerun()

    if submit:

        if not employee.strip() or not department:

            st.error(
                "Please complete employee information."
            )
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
                f"Unable to save request: {error}"
            )
            return

        finish(
            f"PR-{request_id:04d} submitted for approval."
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
            f"Excess advance to return: {eur(-balance)}"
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

    if b.button(
        "Cancel",
        use_container_width=True
    ):

        st.rerun()

    if submit:

        if not attachment_types:

            st.error(
                "Please select an attachment type."
            )
            return

        if total <= 0 or not reimbursement_date:

            st.error(
                "Please enter a valid total and date."
            )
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
            "Reimbursement submitted for approval."
        )


# ============================================================
# ADMIN REVIEW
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

    if c.button(
        "Cancel",
        use_container_width=True
    ):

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

                elif approve:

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

                else:

                    new_status = (
                        "Refused"
                        if is_purchase
                        else "Ready"
                    )

                    cursor = db.execute(
                        """
                        UPDATE requests SET
                            status=?,
                            reason=?
                        WHERE id=?
                        AND status=?
                        """,
                        (
                            new_status,
                            comment.strip(),
                            request_id,
                            r["status"]
                        )
                    )

                    action = (
                        "Purchase rejected"
                        if is_purchase
                        else "Reimbursement rejected"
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

        finish(
            f"PR-{request_id:04d} — {action}."
        )


# ============================================================
# NOTIFICATIONS
# ============================================================

if "notice" in st.session_state:

    st.success(
        st.session_state.pop("notice")
    )


# ============================================================
# MAIN NAVIGATION
# ============================================================

purchase_pending = count_status(
    "Purchase pending"
)

reimbursement_pending = count_status(
    "Reimbursement pending"
)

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
# APPROVAL QUEUES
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
# ADMIN HISTORY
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
# DASHBOARD
# ============================================================

if IS_ADMIN and section == "History":

    a, b, c, d = st.columns(4)

    a.metric(
        "Completed",
        len(rows)
    )

    b.metric(
        "Total Expenses",
        eur(sum(r["total"] or 0 for r in rows))
    )

    c.metric(
        "Advance Received",
        eur(sum(r["received"] or 0 for r in rows))
    )

    d.metric(
        "Approved Reimbursements",
        eur(sum(r["reimbursement"] or 0 for r in rows))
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
# STATUS
# ============================================================

STATUS_LABELS = {
    "Purchase pending": "🟠 Pending approval",
    "Ready": "🟢 Purchase approved",
    "Reimbursement pending": "🟠 Pending approval",
    "Refused": "🔴 Refused",
    "Completed": "🟢 Approved"
}


# ============================================================
# HISTORY TABLE AND PDF EXPORT
# ============================================================

if section == "History" and IS_ADMIN:

    if not PDF_TEMPLATE.exists():

        st.warning(
            "PDF template not found. "
            "Exports will be generated without the logo."
        )

    if not rows:

        st.info("No approved reimbursements.")

    else:

        widths = [
            1.1, 1.5, 1.6, 1.3,
            1.1, 1.1, 1.4, 0.9, 1.2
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

        for col, heading in zip(headers, headings):

            col.markdown(f"**{heading}**")

        for r in rows:

            with st.container(border=True):

                cols = st.columns(widths)

                cols[0].markdown(
                    f"**PR-{r['id']:04d}**"
                )

                cols[1].write(r["employee"])
                cols[1].caption(r["department"])

                cols[2].write(r["category"])

                cols[3].write(
                    show_date(
                        r["reimbursement_approved"]
                    )
                )

                cols[4].write(eur(r["total"]))

                cols[5].write(eur(r["received"]))

                cols[6].markdown(
                    f"**{eur(r['reimbursement'])}**"
                )

                if cols[7].button(
                    "View",
                    key=f"history_{r['id']}",
                    use_container_width=True
                ):

                    review_dialog(r["id"])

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


# ============================================================
# NORMAL REQUEST TABLE
# ============================================================

elif not rows:

    st.info("No requests to display.")

else:

    widths = [
        1.1, 1.5, 2.0, 1.3,
        1.3, 1.7, 1.2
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

    for col, heading in zip(headers, headings):

        col.markdown(f"**{heading}**")

    for r in rows:

        with st.container(border=True):

            cols = st.columns(widths)

            cols[0].markdown(
                f"**PR-{r['id']:04d}**"
            )

            cols[1].write(r["employee"])
            cols[1].caption(r["department"])

            cols[2].write(r["category"])

            purpose_preview = r["purpose"]

            if len(purpose_preview) > 65:

                purpose_preview = (
                    purpose_preview[:65] + "..."
                )

            cols[2].caption(purpose_preview)

            display_date = (
                r["reimbursement_date"]
                or r["purchase_date"]
            )

            cols[3].write(show_date(display_date))

            if r["reimbursement"] is not None:

                cols[4].markdown(
                    f"**{eur(r['reimbursement'])}**"
                )

                cols[4].caption("Reimbursement")

            else:

                cols[4].markdown(
                    f"**{eur(r['advance'])}**"
                )

                cols[4].caption("Advance requested")

            if (
                r["status"] == "Ready"
                and r["reason"]
            ):

                cols[5].write("🔴 Correction required")

            else:

                cols[5].write(
                    STATUS_LABELS.get(
                        r["status"],
                        r["status"]
                    )
                )

            if r["reason"]:

                cols[5].caption(r["reason"])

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

                    reimbursement_dialog(r["id"])

            # PURCHASE APPROVAL

            elif (
                IS_ADMIN
                and section == "Purchase Approvals"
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

                    review_dialog(r["id"])
