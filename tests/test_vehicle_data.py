import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from PIL import Image

SCRIPT = Path(__file__).resolve().parents[1] / 'skills/che168-vehicle-quotes/scripts/vehicle_data.py'


class VehicleWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.detail = self.root / 'detail-123.html'
        self.config = self.root / 'config-123.html'
        Image.new('RGB', (1440, 1080), 'white').save(self.root / 'photo.jpg')
        self.detail.write_text('''<meta charset="utf-8"><h3>帝豪 2022款 1.5L CVT旗舰型</h3>
        <div class="swiper-container2"><img src="photo.jpg"><img src="photo.jpg"></div>
        <ul class="basic-item-ul"><li><span>表显里程</span>3.8万公里</li>
        <li><span>所在地</span>南宁</li><li><span>上牌时间</span>2022年10月</li></ul>
        <div class="price">3.88万</div>''', encoding='utf-8')
        self.config.write_text('''<meta charset="utf-8"><table><tr><th>基本参数</th></tr>
        <tr><td>厂商指导价(元)</td><td>8.39万</td></tr>
        <tr><td>主/副驾驶座安全气囊</td><td>主● / 副○</td></tr></table>''', encoding='utf-8')

    def tearDown(self):
        self.temporary.cleanup()

    def test_missing_module_is_a_real_baseline(self):
        self.assertTrue(SCRIPT.exists(), 'Reusable processing script is missing')

    def test_sources_are_deduplicated_and_prices_keep_tax_provenance(self):
        record = dict(id='123', series='帝豪', brand='吉利', url='https://www.che168.com/dealer/1/123.html')
        data = vehicle_data.extract_vehicle(record, self.detail, self.config)
        self.assertEqual(len(data['sources']), 1)
        self.assertEqual(data['newPrice'], 83900)
        self.assertEqual(data['newPriceKind'], 'msrp')
        self.assertEqual(data['askingPrice'], 38800)
        self.assertEqual(data['params'][1], ['基本参数', '主/副驾驶座安全气囊', '主● / 副○'])
        self.detail.write_text(self.detail.read_text() + '<p>新车含税价：9.65万</p>', encoding='utf-8')
        data = vehicle_data.extract_vehicle(record, self.detail, self.config)
        self.assertEqual((data['newPrice'], data['newPriceKind']), (96500, 'tax'))

    def test_main_rejection_and_incomplete_review_cannot_be_prepared(self):
        with self.assertRaises(ValueError):
            vehicle_data.validate_review({'mainDecision': 'reject', 'photosReviewed': True, 'platesReviewed': True}, 3)
        with self.assertRaises(ValueError):
            vehicle_data.validate_review({'mainDecision': 'accept', 'photosReviewed': False, 'platesReviewed': True}, 3)
        with self.assertRaises(ValueError):
            vehicle_data.validate_review({'mainDecision': 'accept', 'photosReviewed': True, 'platesReviewed': True, 'discardPhotos': [1]}, 3)

    def test_explicit_main_mapping_allows_unrelated_first_photo_to_be_excluded(self):
        vehicle_data.validate_review({'mainDecision': 'accept', 'mainPhotoIndex': 2, 'photosReviewed': True, 'platesReviewed': True, 'discardPhotos': [1]}, 3)
        with self.assertRaises(ValueError):
            vehicle_data.validate_review({'mainDecision': 'accept', 'mainPhotoIndex': 2, 'photosReviewed': True, 'platesReviewed': True, 'discardPhotos': [2]}, 3)

    def test_coordinate_base_can_be_set_per_photo(self):
        review = {'coordinateSize': [720, 540], 'coordinateSizes': {'2': [720, 480]}}
        self.assertEqual(vehicle_data.coordinate_size(review, 1), [720, 540])
        self.assertEqual(vehicle_data.coordinate_size(review, 2), [720, 480])

    def test_mileage_units_and_unknown_values(self):
        self.assertEqual(vehicle_data.mileage_km('0.001万公里'), 10)
        self.assertEqual(vehicle_data.mileage_km('800公里'), 800)
        self.assertIsNone(vehicle_data.mileage_km('未提供'))

    def test_plate_coordinates_scale_and_source_remains_unchanged(self):
        original = Image.new('RGB', (1440, 1080), 'white')
        logo = Image.new('RGBA', (80, 30), 'blue')
        result = vehicle_data.overlay_plate(original, logo, [[100, 100], [200, 100], [200, 140], [100, 140]], [720, 540])
        self.assertEqual(result.getpixel((300, 240)), (0, 0, 255))
        self.assertEqual(result.getpixel((30, 30)), (255, 255, 255))
        self.assertEqual(original.getpixel((300, 240)), (255, 255, 255))

    def test_prepare_preserves_originals_and_refuses_duplicate_id(self):
        batch = self.root
        listings = batch / 'listings.json'
        listings.write_text(json.dumps([dict(id='123', series='帝豪', brand='吉利', url='https://www.che168.com/dealer/1/123.html')]))
        review = dict(mainDecision='accept', mainPhotoIndex=1, photosReviewed=True, platesReviewed=True, plateVisualVerified=False, plates={})
        (batch / 'annotations.json').write_text(json.dumps({'123': review}))
        logo = batch / 'logo.png'
        Image.new('RGBA', (80, 30), 'blue').save(logo)
        args = SimpleNamespace(batch=batch, listings=None, annotations=None, id='123', output=batch / 'output', logo=logo, brand_english='GEELY / EMGRAND')
        vehicle_data.prepare(args)
        vehicle = json.loads((batch / 'vehicles.json').read_text())[0]
        self.assertEqual(vehicle['photoSizes'], [[1440, 1080]])
        self.assertEqual(vehicle['mainPhoto'], vehicle['photos'][0])
        self.assertFalse(vehicle['plateVisualVerified'])
        self.assertTrue(self.detail.exists())
        with self.assertRaises(ValueError):
            vehicle_data.prepare(args)


if __name__ == '__main__':
    if SCRIPT.exists():
        spec = importlib.util.spec_from_file_location('vehicle_data', SCRIPT)
        vehicle_data = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = vehicle_data
        spec.loader.exec_module(vehicle_data)
    unittest.main()
