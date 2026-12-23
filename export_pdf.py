import pymupdf as fitz

from pathlib import Path
from datetime import datetime


TEMPLATE = Path(__file__).with_name(
    "Athina_Logistics_Employee_Reimbursement.pdf"
)


def format_date(value):

    if not value:
        return ""

    return datetime.fromisoformat(
        value
    ).strftime("%d/%m/%Y")


def format_money(value):

    return f"{(value or 0) / 100:,.2f}"


def get_reference(r):

    date = datetime.fromisoformat(
        r["reimbursement_date"]
    )

    return f"ATH-ER-{date.year}-{r['id']:03d}"


def normalize(value):

    return "".join(
        char.lower()
        for char in str(value)
        if char.isalnum()
    )


def generate_pdf(request):

    r = dict(request)

    if not TEMPLATE.exists():

        raise FileNotFoundError(
            "PDF template not found."
        )

    if r["status"] != "Completed":

        raise ValueError(
            "Only approved reimbursements can be exported."
        )

    doc = fitz.open(str(TEMPLATE))

    try:

        page = doc[0]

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

        category_map = {

            "travel expense":
                "Travel Expense",

            "hotel":
                "Hotel",

            "gift purchase":
                "Gift Purchase",

            "duties prepayment":
                "Duties Prepayment",

            "truck service fee":
                "Truck Service Fee",

            "meal":
                "Meal / Hospitality",

            "office purchase":
                "Office Purchase",

            "marketing expense":
                "Marketing Expense",

            "customs penalty":
                "Customs Penalty / Fine",

            "customs clearance service fee":
                "Customs Clearance Service Fee"

        }

        selected = [
            item.strip()
            for item in r["category"].split(",")
            if item.strip()
        ]

        selected_labels = []

        other_categories = []

        for category in selected:

            label = category_map.get(
                category.lower()
            )

            if label:

                selected_labels.append(label)

            else:

                selected_labels.append("Other")
                other_categories.append(category)

        attachment_types = [
            item.strip()
            for item in (
                r.get("attachment_types") or ""
            ).split(",")
            if item.strip()
        ]

        purpose = r.get("purpose") or ""

        if other_categories:

            purpose += (
                "\nOther category: "
                + ", ".join(other_categories)
            )

        fields = {

            "refno": reference,
            "reference": reference,
            "referenceno": reference,

            "employeename": r["employee"],
            "employee": r["employee"],
            "name": r["employee"],

            "department": r["department"],
            "dept": r["department"],

            "position": r.get("position") or "",

            "claimmonth": claim_month,
            "month": claim_month,

            "date": format_date(
                r["reimbursement_date"]
            ),

            "purpose": purpose,
            "businesspurpose": purpose,

            "total": format_money(
                r["total"]
            ),

            "totalamount": format_money(
                r["total"]
            ),

            "advance": format_money(
                r["received"]
            ),

            "advancereceived": format_money(
                r["received"]
            ),

            "reimburse": format_money(
                r["reimbursement"]
            ),

            "reimbursement": format_money(
                r["reimbursement"]
            ),

            "amounttoreimburse": format_money(
                r["reimbursement"]
            ),

            "amount": format_money(
                r["reimbursement"]
            ),

            "employeedate": format_date(
                r["reimbursement_date"]
            ),

            "employeesigndate": format_date(
                r["reimbursement_date"]
            )

        }

        widgets = list(page.widgets() or [])

        if not widgets:

            raise ValueError(
                "The PDF template has no fillable fields."
            )

        category_labels = [
            "Travel Expense",
            "Hotel",
            "Gift Purchase",
            "Duties Prepayment",
            "Truck Service Fee",
            "Meal / Hospitality",
            "Office Purchase",
            "Marketing Expense",
            "Customs Penalty / Fine",
            "Customs Clearance Service Fee",
            "Other"
        ]

        category_positions = {}

        for label in category_labels:

            matches = page.search_for(label)

            if matches:

                category_positions[label] = matches[0]

        # Remove example annotations, including handwritten marks.
        # Form widgets are handled separately below.

        for annotation in list(page.annots() or []):

            page.delete_annot(annotation)

        for widget in widgets:

            original_name = widget.field_name or ""

            name = normalize(original_name)

            # ================================================
            # TEXT FIELDS
            # ================================================

            if widget.field_type == fitz.PDF_WIDGET_TYPE_TEXT:

                # Remove all sample field values first.

                widget.field_value = fields.get(
                    name,
                    ""
                )

                if name in [
                    "purpose",
                    "businesspurpose"
                ]:

                    widget.field_flags |= (
                        fitz.PDF_TX_FIELD_IS_MULTILINE
                    )

                    widget.text_fontsize = 9

                else:

                    widget.text_fontsize = 0

                widget.update()

            # ================================================
            # CHECKBOXES
            # ================================================

            elif (
                widget.field_type
                == fitz.PDF_WIDGET_TYPE_CHECKBOX
            ):

                checked = False

                if name.startswith("cat"):

                    candidates = []

                    rect = widget.rect

                    center_y = (
                        rect.y0 + rect.y1
                    ) / 2

                    for label, position in (
                        category_positions.items()
                    ):

                        label_y = (
                            position.y0 + position.y1
                        ) / 2

                        distance_y = abs(
                            label_y - center_y
                        )

                        distance_x = (
                            position.x0 - rect.x1
                        )

                        if (
                            distance_y < 15
                            and -5 <= distance_x < 100
                        ):

                            candidates.append(
                                (
                                    distance_y * 5
                                    + abs(distance_x),
                                    label
                                )
                            )

                    if candidates:

                        nearest_label = min(
                            candidates
                        )[1]

                        checked = (
                            nearest_label
                            in selected_labels
                        )

                elif name.startswith("att"):

                    attachment_name = name[3:]

                    checked = any(
                        normalize(item)
                        == attachment_name
                        for item in attachment_types
                    )

                widget.field_value = (
                    widget.on_state()
                    if checked
                    else "Off"
                )

                widget.update()

        pdf_bytes = doc.tobytes(
            garbage=4,
            deflate=True
        )

        return pdf_bytes

    finally:

        doc.close()
