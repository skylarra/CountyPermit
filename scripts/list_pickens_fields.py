import pikepdf
from pathlib import Path
p = Path('countyForms/Pickens_CityEP.pdf')
print('\nListing fields for', p)
if not p.exists():
    print(' MISSING file:', p)
    raise SystemExit(1)

pdf = pikepdf.Pdf.open(str(p))
for i, page in enumerate(pdf.pages, start=1):
    if '/Annots' in page:
        for a in page['/Annots']:
            try:
                name = a['/T']
            except Exception:
                continue
            print('Page', i, '->', repr(str(name)))
