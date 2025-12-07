import io
import zipfile
import pandas as pd
from datetime import datetime
from dateutil.relativedelta import relativedelta
from flask import Flask, render_template, request, send_file
import pikepdf
import re
import os

app = Flask(__name__)

# --- Helper: expand page ranges like "1,3-5,8" ---
def expand_page_numbers(pages_str):
    pages = []
    for part in str(pages_str).split(","):
        part = part.strip()
        if "-" in part:
            try:
                start, end = part.split("-")
                pages.extend(range(int(start), int(end)+1))
            except ValueError:
                continue
        else:
            try:
                pages.append(int(part))
            except ValueError:
                continue
    return pages

# --- Helper: pretty ordinal dates ---
def format_date_with_suffix(dt):
    day = dt.day
    if 4 <= day <= 20 or 24 <= day <= 30:
        suffix = "th"
    else:
        suffix = ["st", "nd", "rd"][day % 10 - 1]
    return dt.strftime(f"%B {day}{suffix}, %Y")

# --- Helper: fill PDF fields in memory ---
def fill_pdf_form_memory(template_path, field_values):
    """Fill PDF form fields and return BytesIO buffer"""
    with pikepdf.Pdf.open(template_path) as pdf:
        # safer matching: exact (case-insensitive) -> whole-word -> unambiguous substring
        for page in pdf.pages:
            if "/Annots" in page:
                for annot in page["/Annots"]:
                    if "/T" in annot and "/FT" in annot:
                        field_name = str(annot["/T"]).strip("()")
                        fname_l = field_name.lower()

                        matched_value = None

                        # 1) exact match (case-insensitive)
                        for key, value in field_values.items():
                            if fname_l == key.lower():
                                matched_value = value
                                break

                        # 2) whole-word match
                        if matched_value is None:
                            for key, value in field_values.items():
                                pattern = r"\b" + re.escape(key.lower()) + r"\b"
                                if re.search(pattern, fname_l):
                                    matched_value = value
                                    break

                        # 3) unambiguous substring match
                        if matched_value is None:
                            candidates = [key for key in field_values.keys() if key.lower() in fname_l]
                            if len(candidates) == 1:
                                matched_value = field_values[candidates[0]]

                        if matched_value is not None:
                            print(f" ✏ Filling {field_name} with {matched_value}")
                            annot["/V"] = pikepdf.String(matched_value)
                            # Clear old appearance so viewer regenerates
                            if "/AP" in annot:
                                annot["/AP"] = pikepdf.Dictionary()

        # Ask viewer to regenerate appearances
        if "/AcroForm" in pdf.Root:
            pdf.Root.AcroForm.NeedAppearances = True

        buf = io.BytesIO()
        pdf.save(buf)
        buf.seek(0)
        return buf

@app.route("/", methods=["GET", "POST"])
def index():
    if request.method == "POST":
        # --- Read uploads to memory ---
        staking_bytes = request.files["staking_pdf"].read()
        csv_bytes = request.files["roads_csv"].read()

        df = pd.read_csv(io.BytesIO(csv_bytes))
        staking_pdf = pikepdf.Pdf.open(io.BytesIO(staking_bytes))

        # --- Jurisdiction templates ---
        template_map = {
            "Pickens County": "countyForms/PCEP.pdf",
            "Liberty City": "countyForms/LCityEP.pdf",
            "State": "countyForms/State.pdf",
            "Anderson County": "countyForms/ACEP.pdf",
            "Easley City": "countyForms/Easley_CityEP.pdf",
            "Pickens City": "countyForms/Pickens_CityEP.pdf",
        }

        # --- Dates ---
        today = datetime.today()
        date_created_str = format_date_with_suffix(today)  # "September 14th, 2025"
        start_date_str = (today + relativedelta(months=+2)).strftime("%m/%d/%Y")
        end_date_str   = (today + relativedelta(months=+8)).strftime("%m/%d/%Y")

        # --- Create ZIP in memory ---
        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zipf:
            for _, row in df.iterrows():
                road_name = row["road_name"]
                jurisdiction = row["jurisdiction"]
                page_numbers = row["page_numbers"]
                total_footage = row["total_footage"]
                project_name = row["Project"]

                template_path = template_map.get(jurisdiction, "countyForms/default.pdf")
                if not template_path or not os.path.exists(template_path):
                    print(f"⚠ Template not found for {jurisdiction}: {template_path}")
                    continue

                # --- Field values ---
                field_values = {
                    "RoadName": road_name,
                    "Footage": str(total_footage),
                    "Hello": date_created_str,   # NEW field name
                    "StartDate": start_date_str,
                    "EndDate": end_date_str,
                    "hello": today.strftime("%B %d, %Y"),
                    "ProjectName": project_name,
                }

                # --- Optional ROW and EOP logic ---
                # Try to get ROW and EOP from CSV, else default
                if "ROW" in df.columns and pd.notna(row.get("ROW")):
                    row_val = str(row["ROW"])
                else:
                    row_val = "50"
                if "EOP" in df.columns and pd.notna(row.get("EOP")):
                    eop_val = str(row["EOP"])
                else:
                    eop_val = "6"

                # Check if template PDF has ROW/EOP fields
                with pikepdf.Pdf.open(template_path) as pdf_check:
                    pdf_fields = set()
                    for page in pdf_check.pages:
                        if "/Annots" in page:
                            for annot in page["/Annots"]:
                                if "/T" in annot:
                                    fname = str(annot["/T"]).strip("()")
                                    pdf_fields.add(fname.lower())
                    if "row" in pdf_fields:
                        field_values["ROW"] = row_val
                    if "eop" in pdf_fields:
                        field_values["EOP"] = eop_val
                # Fill form
                filled_buffer = fill_pdf_form_memory(template_path, field_values)

                # Append staking pages
                with pikepdf.Pdf.open(filled_buffer) as main_pdf:
                    if pd.notna(page_numbers):
                        for page_num in expand_page_numbers(page_numbers):
                            page_idx = page_num - 1
                            if 0 <= page_idx < len(staking_pdf.pages):
                                main_pdf.pages.append(staking_pdf.pages[page_idx])

                    # Write to memory and add to ZIP
                    final_pdf = io.BytesIO()
                    main_pdf.save(final_pdf)
                    filename = f"{road_name.replace(' ', '_')}_{jurisdiction.replace(' ', '_')}_Application.pdf"
                    zipf.writestr(filename, final_pdf.getvalue())
                    print(f"✅ Added {filename} with Dates = {date_created_str}")

        zip_buffer.seek(0)
        return send_file(
            zip_buffer,
            as_attachment=True,
            download_name="permit_applications.zip",
            mimetype="application/zip"
        )

    return render_template("batch_index.html")

if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)