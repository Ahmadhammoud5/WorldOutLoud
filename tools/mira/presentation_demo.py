"""One-photo OpenCV -> YOLO26n -> isolated PostgreSQL presentation demo."""

import argparse
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import cv2
import numpy as np
import psycopg
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from backend.mira.detectors import Detector
from backend.mira.processing import FrameSelector
from backend.mira.testing import test_databases, test_dsn


def presentation_dsn():
    """Reuse local endpoint/credentials, explicitly target only worldoutloud_test."""
    explicit = os.environ.get('MIRA_TEST_DSN')
    if explicit:
        if conninfo_to_dict(explicit).get('dbname') != 'worldoutloud_test':
            raise ValueError('MIRA_TEST_DSN must explicitly target worldoutloud_test')
        return explicit
    settings = {}
    env_file = ROOT / '.env'
    if env_file.exists():
        for line in env_file.read_text(encoding='utf-8').splitlines():
            if line.strip() and not line.lstrip().startswith('#') and '=' in line:
                key, value = line.split('=', 1)
                settings[key.strip()] = value.strip()
    def setting(key, default=None):
        return os.environ.get(key, settings.get(key, default))
    return make_conninfo(host=setting('POSTGRES_HOST', '127.0.0.1'),
                         port=setting('POSTGRES_PORT', '5433'),
                         dbname='worldoutloud_test',
                         user=setting('POSTGRES_USER', 'worldoutloud'),
                         password=setting('POSTGRES_PASSWORD'))


@contextmanager
def demo_storage():
    previous = os.environ.get('MIRA_TEST_DSN')
    dsn = presentation_dsn()
    os.environ['MIRA_TEST_DSN'] = dsn
    try:
        test_dsn()  # Reject configured observation DB even if named *_test.
        with test_databases() as factory:
            yield factory, dsn
    finally:
        if previous is None:
            os.environ.pop('MIRA_TEST_DSN', None)
        else:
            os.environ['MIRA_TEST_DSN'] = previous


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def run(output):
    source = ROOT / 'data/detection-pilot-subset/images/bathroom.jpg'
    require(source.is_file(), 'Bathroom photo missing: data/detection-pilot-subset/images/bathroom.jpg')
    require((ROOT / 'yolo26n.pt').is_file(), 'Local yolo26n.pt missing; this demo does not download weights')
    require(Path.cwd().resolve() == ROOT, 'Run the command from the WorldOutLoud repository root')
    print('WORLDOUTLOUD | Computer Vision & PostgreSQL standalone demo', flush=True)
    print('CPU | real YOLO26n detections | no OCR or caption generation', flush=True)
    start_all = time.perf_counter()
    report = {'status': 'RUNNING', 'database': 'worldoutloud_test',
              'source': str(source.relative_to(ROOT)), 'device': 'cpu',
              'confidence_threshold': .50, 'ocr_used': False, 'caption_generation_used': False}
    schema = None
    try:
        # The storage context owns schema cleanup, also when loading/inference fails.
        with demo_storage() as (factory, dsn):
            db = factory()
            scope = db.connection.execute('SELECT current_database() AS db, current_schema() AS schema').fetchone()
            schema = scope['schema']
            require(scope['db'] == 'worldoutloud_test' and schema.startswith('mira_test_'), 'Unexpected database scope')
            report['temporary_schema'] = schema
            print(f'\nTest storage: {scope["db"]} / {schema} (removed at exit)', flush=True)

            print('\n[1/7] Load the original bathroom photograph', flush=True)
            image = cv2.imread(str(source))
            require(image is not None, 'Cannot decode bathroom image')
            print(f'      Original: {image.shape[1]} x {image.shape[0]} pixels', flush=True)

            print('[2/7] Prepare frame with the existing OpenCV FrameSelector', flush=True)
            # This is the presentation ingestion time, NOT claimed photo capture time.
            ingested_at = datetime.now(timezone.utc)
            stamp = ingested_at.timestamp()
            selector = FrameSelector()
            prepared, meta = selector.prepare(image, stamp)
            require(prepared is not None, f'Frame rejected: {meta["reason"]}')
            print(f'      Prepared: {prepared.shape[1]} x {prepared.shape[0]}; '
                  f'blur={meta["blur_score"]:.1f}; brightness={meta["brightness"]:.1f}; '
                  f'enhanced={meta["enhanced"]}', flush=True)

            print('[3/7] Load local YOLO26n and detect real objects on CPU', flush=True)
            started = time.perf_counter()
            detector = Detector('yolo26n', device='cpu', confidence=.50)
            loading = time.perf_counter() - started
            started = time.perf_counter()
            detections = detector.predict(prepared)
            inference = time.perf_counter() - started
            require(bool(detections), 'No detections above 0.50; object retrieval cannot be demonstrated')
            for detection in detections:
                print(f'      {detection.label}: confidence={detection.confidence:.3f}, '
                      f'box={[round(v, 1) for v in detection.box]}', flush=True)

            print('[4/7] Save processed JPEG, timestamp and detections to PostgreSQL', flush=True)
            fid = db.add(prepared, stamp, 'presentation-demo', meta, detections,
                         detector.name, ocr_text='', caption='')
            selector.commit(stamp, meta)
            print(f'      Frame ID: {fid}; demo ingestion time: {ingested_at.isoformat()}', flush=True)
            print('      OCR and caption fields are empty; neither feature was run.', flush=True)

            print('[5/7] Search by a detected object label and the exact timestamp', flush=True)
            label = max(detections, key=lambda d: d.confidence).label
            rows = db.search(objects=[label], stream='presentation-demo', start=stamp, end=stamp)
            require([row['id'] for row in rows] == [fid], 'Object/timestamp search mismatch')
            row = rows[0]
            print(f'      Search label={label!r}: found saved frame {fid}', flush=True)

            print('[6/7] Verify pixels, metadata and persistence through a second connection', flush=True)
            second = factory()
            db.close()
            saved = second.image(fid)
            ok, encoded = cv2.imencode('.jpg', prepared)
            require(ok and np.array_equal(saved, cv2.imdecode(encoded, cv2.IMREAD_COLOR)), 'JPEG content mismatch')
            require(saved.shape == prepared.shape and row['width'] == prepared.shape[1]
                    and row['height'] == prepared.shape[0] and row['captured_at'] == stamp
                    and row['detector'] == 'yolo26n' and row['ocr_text'] == ''
                    and row['caption'] == '', 'Stored metadata mismatch')
            expected_objects = sorted((d.label.casefold(), d.confidence, *d.box) for d in detections)
            actual_objects = sorted((d['label'], d['confidence'], d['x1'], d['y1'], d['x2'], d['y2'])
                                    for d in row['objects'])
            require(actual_objects == expected_objects, 'Stored detections mismatch')
            require(second.search(objects=[label])[0]['id'] == fid, 'Persistence check failed')
            print('      PASS: saved JPEG content, dimensions, timestamp, detections and persistence', flush=True)

            print('[7/7] Save the annotated retrieved image', flush=True)
            annotated = saved.copy()
            for detection in detections:
                x1, y1, x2, y2 = (int(round(v)) for v in detection.box)
                cv2.rectangle(annotated, (x1, y1), (x2 - 1, y2 - 1), (0, 180, 0), 3)
                cv2.putText(annotated, f'{detection.label} {detection.confidence:.2f}',
                            (max(0, x1), max(24, y1 - 8)), cv2.FONT_HERSHEY_SIMPLEX,
                            .7, (0, 100, 0), 2, cv2.LINE_AA)
            require(cv2.imwrite(str(output / 'bathroom_annotated.jpg'), annotated), 'Cannot save annotated image')
            require(cv2.imwrite(str(output / 'bathroom_retrieved.jpg'), saved), 'Cannot save retrieved image')
            report.update(frame_id=fid, timestamp=stamp, timestamp_meaning='demo ingestion time, not original capture time',
                          original_dimensions=[image.shape[1], image.shape[0]],
                          stored_dimensions=[saved.shape[1], saved.shape[0]],
                          detections=[asdict(d) for d in detections], search_label=label,
                          metadata_verified=True, jpeg_content_verified=True, persistence_verified=True,
                          loading_seconds=loading, first_prediction_seconds=inference,
                          timing_note='Single cold model API call, includes lazy initialization; not a benchmark.')
        # Context has closed all fixture connections and dropped only its own schema.
        with psycopg.connect(dsn, autocommit=True, connect_timeout=5) as connection:
            exists = connection.execute('SELECT EXISTS (SELECT 1 FROM pg_namespace WHERE nspname=%s)', (schema,)).fetchone()[0]
        require(not exists, 'Temporary schema cleanup could not be verified')
        report.update(status='PASS', temporary_schema_removed=True,
                      total_seconds=time.perf_counter() - start_all)
        print('\nCleanup: PASS - only this demo temporary schema was removed.', flush=True)
        print('DEMO PASS - this verifies one-image workflow, not general detection accuracy.', flush=True)
        print(f'Annotated image: {output / "bathroom_annotated.jpg"}', flush=True)
        print(f'Run summary:     {output / "summary.json"}', flush=True)
        return report
    except BaseException as error:
        report.update(status='FAIL', error_type=type(error).__name__, temporary_schema=schema,
                      note='Storage context attempted cleanup on exit. No observation database was used.')
        raise
    finally:
        (output / 'summary.json').write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-root', type=Path, default=ROOT / 'results/presentation-demo')
    args = parser.parse_args()
    # Unique directories prevent repeated presentation runs overwriting artifacts.
    output = args.output_root.resolve() / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid4().hex[:8])
    output.mkdir(parents=True, exist_ok=False)
    try:
        run(output)
    except (Exception, KeyboardInterrupt) as error:
        # Do not echo raw database errors/credentials. Expected validation errors
        # from this script are safe and useful, database diagnostics are not printed.
        message = str(error) if isinstance(error, (ValueError, RuntimeError)) else type(error).__name__
        print(f'\nDEMO FAILED: {message}', file=sys.stderr)
        print('Check PostgreSQL availability, worldoutloud_test permissions, local photo/weights and summary.json.', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
