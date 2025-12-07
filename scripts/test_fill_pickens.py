import io
import sys
from pathlib import Path
# Ensure project root is on sys.path so we can import app
sys.path.append(str(Path(__file__).resolve().parents[1]))
from app import fill_pdf_form_memory
import pikepdf
from datetime import datetime
from dateutil.relativedelta import relativedelta

# Prepare dates
today = datetime.today()
date_created_str = today.strftime('%B %d, %Y')
start_date_str = (today + relativedelta(months=+2)).strftime('%m/%d/%Y')
end_date_str   = (today + relativedelta(months=+8)).strftime('%m/%d/%Y')

field_values = {
    'RoadName': 'Test Road',
    'Footage': '456',
    'Hello': date_created_str,
    'StartDate': start_date_str,
    'EndDate': end_date_str,
    'ProjectName': 'TestProject'
}

template = 'countyForms/Pickens_CityEP.pdf'
print('Running fill on', template)
buf = fill_pdf_form_memory(template, field_values)

# Open resulting PDF from buffer and print /V values
pdf = pikepdf.Pdf.open(buf)
for i, page in enumerate(pdf.pages, start=1):
    if '/Annots' in page:
        for a in page['/Annots']:
            if '/T' in a:
                name = str(a['/T']).strip('()')
                val = a.get('/V')
                print(f'Page {i} Field {repr(name)} ->', repr(str(val)) if val else val)

print('Done')
