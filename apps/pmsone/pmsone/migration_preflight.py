"""Offline XLSX mapping preflight; no imports, credentials, or database writes.

Usage: python -m pmsone.migration_preflight mappings.xlsx
The workbook contains a sheet 'Mappings' with exact HEADERS below. References
must be text (preserve leading zeros). A pass checks shape, duplicates and
hash syntax only, not the authenticity or existence of source/target records.
"""
import argparse, json, re
from pathlib import Path
from zipfile import ZipFile
from pmsone.evidence import digest_file

HEADERS=('property','legacy_doctype','legacy_reference','target_doctype','target_reference','source_sha256','review_evidence')
ALLOWED={'Room','Reservation','Rate Plan','Room Block','Check In','Check Out','Room Move'}

def inspect_workbook(path):
    from openpyxl import load_workbook
    path=Path(path)
    if path.suffix.lower()!='.xlsx':raise ValueError('Use an Excel .xlsx workbook.')
    # Bound decompressed data and number of ZIP members before parsing.
    with ZipFile(path) as z:
        if len(z.infolist())>500 or sum(x.file_size for x in z.infolist())>50*1024*1024:raise ValueError('Workbook is too large; split into reviewed batches.')
    book=load_workbook(path,read_only=True,data_only=False,keep_links=False)
    issues=[];sources=set();targets=set();count=0
    try:
        if 'Mappings' not in book.sheetnames:raise ValueError('Workbook must contain a Mappings sheet.')
        sheet=book['Mappings']
        if sheet.max_row and sheet.max_row>10001 or sheet.max_column and sheet.max_column>len(HEADERS):raise ValueError('Use at most 10,000 mappings and the seven specified columns.')
        iterator=sheet.iter_rows(max_col=len(HEADERS));header=next(iterator,())
        if tuple(c.value for c in header)!=HEADERS:raise ValueError('Mapping header does not match the required columns.')
        for number,cells in enumerate(iterator,2):
            if number>10001:raise ValueError('Maximum 10,000 mapping rows.')
            if all(c.value is None for c in cells):continue
            count+=1
            if any(c.data_type in ('f','e') or not isinstance(c.value,str) or not c.value.strip() for c in cells):
                issues.append({'row':number,'reason':'All fields must be nonempty literal text; formulas and errors are not accepted.'});continue
            p,ldt,lr,tdt,tr,digest,evidence=(c.value.strip() for c in cells)
            if ldt not in ALLOWED or ldt!=tdt:issues.append({'row':number,'reason':'Unsupported or non-equivalent document type.'})
            if not re.fullmatch('[0-9a-f]{64}',digest):issues.append({'row':number,'reason':'Invalid lowercase SHA-256 syntax.'})
            source=(p,ldt,lr);target=(p,tdt,tr)
            if source in sources:issues.append({'row':number,'reason':'Duplicate legacy mapping.'})
            if target in targets:issues.append({'row':number,'reason':'Duplicate target mapping.'})
            sources.add(source);targets.add(target)
        if not count:issues.append({'row':None,'reason':'No mappings supplied.'})
    finally:book.close()
    return {'workbook':digest_file(path),'rows':count,'issues':issues,'passed':not issues,'scope':'Offline structural review only; no import or source/target authentication.'}

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('workbook');args=parser.parse_args()
    result=inspect_workbook(args.workbook);print(json.dumps(result,indent=2));return 0 if result['passed'] else 1

if __name__=='__main__':raise SystemExit(main())
