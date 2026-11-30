import argparse
import json
from pathlib import Path
from zipfile import BadZipFile

from openpyxl import load_workbook
from PIL import Image


def audit_vehicle(vehicle):
    errors = []
    pending = []
    folder = Path(vehicle['folder'])
    expected_photos = [Path(photo).resolve() for photo in vehicle['photos']]
    actual_photos = sorted(folder.glob('*.jpg'))
    if set(expected_photos) != {photo.resolve() for photo in actual_photos}:
        errors.append('Photo inventory differs from the manifest')
    for photo in expected_photos:
        try:
            with Image.open(photo) as image:
                if image.format != 'JPEG':
                    errors.append('Not a JPEG: ' + photo.name)
                image.verify()
        except (OSError, ValueError) as error:
            errors.append(f'Unreadable photograph {photo.name}: {error}')
    workbook_path = folder / f"DF_AUTO_Quotation_{vehicle['id']}.xlsx"
    allowed = {photo.name for photo in actual_photos} | {workbook_path.name}
    if folder.exists():
        extras = [item.name for item in folder.iterdir() if item.name not in allowed and item.name != '.DS_Store']
        if extras:
            errors.append('Extra delivery files: ' + ', '.join(extras))
    if not workbook_path.exists():
        errors.append('Quotation workbook is missing')
    else:
        try:
            workbook = load_workbook(workbook_path, read_only=True, data_only=True)
            try:
                sheet = workbook['Quotation Template']
                detail = workbook['详细技术参数']
                if sheet['G8'].value not in (None, ''):
                    errors.append('FOB must remain blank')
                for address, key in [('D35', 'newPrice'), ('D36', 'askingPrice'), ('D37', 'url')]:
                    expected = vehicle[key]
                    if expected is None:
                        expected = ''
                    actual = sheet[address].value
                    if (actual or '') != expected:
                        errors.append(address + ' differs from ' + key)
                if vehicle['newPriceKind'] == 'msrp' and '不含购置税' not in str(sheet['A35'].value):
                    errors.append('MSRP purchase-tax exclusion is missing')
                if vehicle['newPriceKind'] == 'tax' and '含税价' not in str(sheet['A35'].value):
                    errors.append('New-car tax-inclusive price label is missing')
                actual_params = [list(row) for row in detail.iter_rows(min_row=6, max_row=len(vehicle['params']) + 5, max_col=3, values_only=True)]
                if actual_params != vehicle['params']:
                    errors.append('Full parameter rows differ from saved source')
                trailing = [cell for row in detail.iter_rows(min_row=len(vehicle['params']) + 6, max_col=3, values_only=True) for cell in row if cell is not None]
                if trailing:
                    errors.append('Unexpected extra parameter rows')
                for worksheet in workbook:
                    if any(cell.data_type == 'e' for row in worksheet for cell in row):
                        errors.append('Spreadsheet error in ' + worksheet.title)
            finally:
                workbook.close()
        except (OSError, ValueError, KeyError, BadZipFile) as error:
            errors.append('Unreadable or incomplete workbook: ' + str(error))
    if vehicle.get('newPrice') is None:
        pending.append('Guidance price unavailable; disclose the blank value')
    if not vehicle.get('plateVisualVerified'):
        pending.append('Plate coverage and image quality need visual verification')
    return dict(id=vehicle['id'], photos=len(actual_photos), parameters=len(vehicle['params']),
                status='error' if errors else 'pending_visual' if not vehicle.get('plateVisualVerified') else 'verified',
                errors=errors, pending=pending)


def main():
    parser = argparse.ArgumentParser(description='Audit delivery files without modifying them; optionally save a work-directory report')
    parser.add_argument('--batch', type=Path, required=True)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    vehicles = json.loads((args.batch / 'vehicles.json').read_text(encoding='utf-8'))
    report = [audit_vehicle(vehicle) for vehicle in vehicles]
    if args.report:
        target = args.report.resolve()
        if not target.is_relative_to(args.batch.resolve()):
            raise ValueError('Audit report must stay in the batch working directory')
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(dict(preparedVehicles=len(report), preparedPhotos=sum(row['photos'] for row in report), verifiedVehicles=sum(row['status'] == 'verified' for row in report), verifiedPhotos=sum(row['photos'] for row in report if row['status'] == 'verified'), errors=[row for row in report if row['errors']], pending=[row for row in report if row['pending']]), ensure_ascii=False))
    raise SystemExit(1 if any(row['errors'] for row in report) else 0)


if __name__ == '__main__':
    main()
