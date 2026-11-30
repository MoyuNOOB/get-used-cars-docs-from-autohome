import argparse
import hashlib
import json
import math
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

import numpy as np
from lxml import html
from PIL import Image, ImageDraw


def read_json(path, default=None):
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.replace(path)


def text(element):
    return re.sub(r'\s+', ' ', element.text_content()).strip()


def parse_html(path):
    raw = path.read_bytes()
    charset = re.search(br'charset\s*=\s*["\x27]?\s*([\w-]+)', raw[:8192], re.I)
    encoding = charset[1].decode('ascii') if charset else 'gb18030'
    return html.fromstring(raw.decode(encoding))


def local_resource(document, source):
    parsed = urlsplit(source)
    if parsed.scheme or parsed.netloc:
        raise ValueError('Page still references a remote resource: ' + source)
    resource = (document.parent / unquote(parsed.path)).resolve()
    if not resource.is_file():
        raise ValueError('Missing saved resource: ' + str(resource))
    return resource


def photo_sources(document):
    tree = parse_html(document)
    sources = []
    seen = set()
    for source in tree.xpath('//div[contains(concat(" ",normalize-space(@class)," ")," swiper-container2 ")]//img/@src'):
        resource = local_resource(document, source)
        digest = hashlib.sha256(resource.read_bytes()).hexdigest()
        if digest in seen:
            continue
        with Image.open(resource) as photo:
            photo.verify()
        seen.add(digest)
        sources.append(str(resource))
    if not sources:
        raise ValueError('No actual saved vehicle photographs found')
    return sources


def price_yuan(value):
    match = re.search(r'([\d,.]+)\s*(万|元)?', value)
    if not match:
        return None
    amount = float(match[1].replace(',', ''))
    return round(amount * (10000 if match[2] == '万' else 1))


def mileage_km(value):
    match = re.search(r'([\d.]+)\s*(万)?\s*公里', value or '')
    return round(float(match[1]) * (10000 if match[2] else 1)) if match else None


def extract_vehicle(record, detail, config):
    tree = parse_html(detail)
    title = next((text(element) for element in tree.xpath('//h3') if re.search(r'\d{4}款', text(element))), None)
    if not title:
        raise ValueError('Missing model title; check for blank or verification page')
    if record['series'] not in title:
        raise ValueError('Vehicle series does not match the listing')
    title = title[title.index(record['series']):]
    basic = {}
    for item in tree.xpath('//*[contains(concat(" ",normalize-space(@class)," ")," basic-item-ul ")]/li'):
        labels = item.xpath('./span')
        if labels:
            basic[re.sub(r'\s+', '', text(labels[0]))] = re.sub(r'\s+', ' ', ''.join(item.xpath('./text()'))).strip()
    for required in ['表显里程', '所在地']:
        if not basic.get(required):
            raise ValueError('Missing basic information: ' + required)
    params = []
    for table in parse_html(config).xpath('//table'):
        category = ''
        for row in table.xpath('.//tr'):
            cells = row.xpath('./th|./td')
            if len(cells) == 1:
                category = text(cells[0])
            elif len(cells) == 2:
                params.append([category, text(cells[0]), text(cells[1])])
    if not params:
        raise ValueError('No configuration parameters; verify the configuration page')
    config_title = next((row[2] for row in params if row[1] == '车型名称'), None)
    if config_title and re.sub(r'\s+', '', config_title) != re.sub(r'\s+', '', title):
        raise ValueError('Configuration model does not match detail page')
    tax_match = re.search(r'新车含税价\s*[:：]?\s*([\d.]+\s*万)', text(tree))
    msrp = next((price_yuan(row[2]) for row in params if row[1] == '厂商指导价(元)'), None)
    asking = None
    for element in tree.xpath('//*[contains(concat(" ",normalize-space(@class)," ")," price ")]'):
        if re.search(r'[\d.]+\s*万', text(element)):
            asking = price_yuan(text(element))
            break
    if asking is None:
        raise ValueError('Missing explicit dealer asking price; inspect the detail page')
    return dict(record, title=title, basic=basic, params=params, sources=photo_sources(detail),
                newPrice=price_yuan(tax_match[1]) if tax_match else msrp,
                newPriceKind='tax' if tax_match else 'msrp' if msrp is not None else 'missing',
                askingPrice=asking, mileageKm=mileage_km(basic['表显里程']))


def validate_review(review, photo_count):
    if review.get('mainDecision') != 'accept':
        raise ValueError('Main photograph must explicitly pass review')
    if not review.get('photosReviewed') or not review.get('platesReviewed'):
        raise ValueError('Photograph and plate reviews must be complete')
    discarded = review.get('discardPhotos', [])
    main_index = review.get('mainPhotoIndex')
    if not isinstance(main_index, int) or not 1 <= main_index <= photo_count:
        raise ValueError('Map the visually reviewed listing main photo to its gallery index')
    if main_index in discarded:
        raise ValueError('Cannot discard the main photograph to accept a vehicle')
    if len(discarded) != len(set(discarded)) or any(not isinstance(index, int) or index < 1 or index > photo_count for index in discarded):
        raise ValueError('Invalid discarded photograph indexes')
    for index, polygons in review.get('plates', {}).items():
        if not str(index).isdigit() or not 1 <= int(index) <= photo_count:
            raise ValueError('Invalid plate photograph index')
        for polygon in polygons:
            if len(polygon) != 4 or any(len(point) != 2 or any(not isinstance(value, (int, float)) or not math.isfinite(value) for value in point) for point in polygon):
                raise ValueError('Plate must contain four finite coordinate pairs')


def coordinate_size(review, index):
    return review.get('coordinateSizes', {}).get(str(index), review.get('coordinateSize', [720, 540]))


def overlay_plate(original, logo, polygon, coordinate_size):
    if len(coordinate_size) != 2 or min(coordinate_size) <= 0:
        raise ValueError('Invalid preview coordinate dimensions')
    quad = [(point[0] * original.width / coordinate_size[0], point[1] * original.height / coordinate_size[1]) for point in polygon]
    corners = [(0, 0), (logo.width, 0), (logo.width, logo.height), (0, logo.height)]
    matrix = []
    targets = []
    for (horizontal, vertical), (source_horizontal, source_vertical) in zip(quad, corners):
        matrix.extend([[horizontal, vertical, 1, 0, 0, 0, -source_horizontal * horizontal, -source_horizontal * vertical],
                       [0, 0, 0, horizontal, vertical, 1, -source_vertical * horizontal, -source_vertical * vertical]])
        targets.extend([source_horizontal, source_vertical])
    coefficients = np.linalg.solve(np.array(matrix, float), np.array(targets, float))
    warped = logo.convert('RGBA').transform(original.size, Image.Transform.PERSPECTIVE, coefficients, Image.Resampling.BICUBIC)
    return Image.alpha_composite(original.convert('RGBA'), warped).convert('RGB')


def safe_name(value):
    return re.sub(r'[/\\:*?"<>|\x00-\x1f]', '_', value).strip(' .')


def gallery(sources, destination):
    canvas = Image.new('RGB', (1440, ((len(sources) + 1) // 2) * 570), 'white')
    draw = ImageDraw.Draw(canvas)
    for position, source in enumerate(sources):
        with Image.open(source) as photo:
            photo = photo.convert('RGB')
            photo.thumbnail((720, 540))
            offset = (position % 2 * 720, position // 2 * 570)
            canvas.paste(photo, offset)
            draw.text((offset[0] + 4, offset[1] + 542), str(position + 1), fill='black')
    canvas.save(destination)


def prepare(args):
    records = read_json(args.listings or args.batch / 'listings.json')
    record = next(record for record in records if record['id'] == args.id)
    review = read_json(args.annotations or args.batch / 'annotations.json')[args.id]
    detail = args.batch / f'detail-{args.id}.html'
    config = args.batch / f'config-{args.id}.html'
    data = extract_vehicle(record, detail, config)
    validate_review(review, len(data['sources']))
    vehicles_path = args.batch / 'vehicles.json'
    vehicles = read_json(vehicles_path, [])
    if any(vehicle['id'] == args.id for vehicle in vehicles):
        raise ValueError('Vehicle already prepared; audit existing output before replacing it')
    folder_title = re.sub(r'^(.*?) (\d{4}款) ', r'\2 \1 ', data['title'])
    destination = args.output / safe_name(data['brand']) / safe_name(data['series']) / safe_name(f"{folder_title} {data['basic']['表显里程']} {data['basic']['所在地']}")
    if destination.exists() and any(destination.iterdir()):
        destination = destination.with_name(destination.name + ' ' + args.id)
    if destination.exists() and any(destination.iterdir()):
        raise ValueError('Existing vehicle files need reconciliation: ' + str(destination))
    destination.mkdir(parents=True, exist_ok=True)
    photos = []
    photo_sizes = []
    with Image.open(args.logo) as logo:
        for index, source in enumerate(data['sources'], 1):
            if index in review.get('discardPhotos', []):
                continue
            with Image.open(source) as original:
                processed = original.convert('RGB')
            for polygon in review.get('plates', {}).get(str(index), []):
                processed = overlay_plate(processed, logo, polygon, coordinate_size(review, index))
            target = destination / f'{len(photos) + 1:02d}.jpg'
            processed.save(target, quality=96, subsampling=0)
            photos.append(str(target.resolve()))
            photo_sizes.append(list(processed.size))
    data.update(brandEnglish=args.brand_english, folder=str(destination.resolve()), photos=photos, photoSizes=photo_sizes, **review)
    main_index = review['mainPhotoIndex']
    data['mainPhoto'] = photos[main_index - 1 - sum(index < main_index for index in review.get('discardPhotos', []))]
    vehicles.append(data)
    write_json(vehicles_path, vehicles)
    gallery(photos, args.batch / f'verify-{args.id}.jpg')
    print(json.dumps(dict(id=args.id, photos=len(photos), parameters=len(data['params']), folder=data['folder']), ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description='Offline che168 saved-page extraction and reviewed photograph processing')
    commands = parser.add_subparsers(dest='command', required=True)
    list_parser = commands.add_parser('list')
    list_parser.add_argument('--html', type=Path, required=True)
    list_parser.add_argument('--brand', required=True)
    list_parser.add_argument('--series', required=True)
    list_parser.add_argument('--batch', type=Path, required=True)
    gallery_parser = commands.add_parser('gallery')
    gallery_parser.add_argument('--html', type=Path, required=True)
    gallery_parser.add_argument('--id', required=True)
    gallery_parser.add_argument('--batch', type=Path, required=True)
    prepare_parser = commands.add_parser('prepare')
    prepare_parser.add_argument('--batch', type=Path, required=True)
    prepare_parser.add_argument('--id', required=True)
    prepare_parser.add_argument('--output', type=Path, required=True)
    prepare_parser.add_argument('--brand-english', required=True)
    prepare_parser.add_argument('--logo', type=Path, default=Path(__file__).resolve().parents[1] / 'assets/df-auto-logo.png')
    prepare_parser.add_argument('--listings', type=Path)
    prepare_parser.add_argument('--annotations', type=Path)
    args = parser.parse_args()
    args.batch = args.batch.resolve()
    args.batch.mkdir(parents=True, exist_ok=True)
    if args.command == 'prepare':
        prepare(args)
    elif args.command == 'gallery':
        sources = photo_sources(args.html)
        write_json(args.batch / f'sources-{args.id}.json', sources)
        gallery(sources, args.batch / f'photos-{args.id}.jpg')
        print(f'{args.id}: {len(sources)} actual photographs')
    else:
        records = []
        seen = set()
        for element in parse_html(args.html).xpath('//a[contains(concat(" ",normalize-space(@class)," ")," carinfo ")]'):
            url = element.get('href', '').split('?')[0].split('#')[0]
            match = re.search(r'/(\d+)\.html$', url)
            if not match or match[1] in seen:
                continue
            if url.startswith('//'):
                url = 'https:' + url
            elif url.startswith('/'):
                url = 'https://www.che168.com' + url
            if urlsplit(url).hostname not in ('www.che168.com', 'che168.com'):
                raise ValueError('Unexpected listing destination: ' + url)
            images = element.xpath('.//img/@src')
            records.append(dict(rank=len(records) + 1, id=match[1], url=url, listing=text(element), main=images[0] if images else None, brand=args.brand, series=args.series))
            seen.add(match[1])
        if not records:
            raise ValueError('No listings found; inspect page before declaring zero inventory')
        target = args.batch / 'listings.json'
        if target.exists():
            raise ValueError('Listing snapshot already exists; do not overwrite a review queue')
        write_json(target, records)
        print(f'{len(records)} listings saved; photographs still require visual review')


if __name__ == '__main__':
    main()
