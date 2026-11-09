PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS frames (
 id INTEGER PRIMARY KEY, stream TEXT NOT NULL, captured_at REAL NOT NULL,
 source_offset REAL, image BLOB NOT NULL, width INTEGER NOT NULL, height INTEGER NOT NULL,
 blur_score REAL NOT NULL, brightness REAL NOT NULL, enhanced INTEGER NOT NULL,
 detector TEXT NOT NULL, caption TEXT NOT NULL DEFAULT '', ocr_text TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS frames_time ON frames(captured_at);
CREATE INDEX IF NOT EXISTS frames_stream_time ON frames(stream,captured_at);
CREATE TABLE IF NOT EXISTS objects (
 id INTEGER PRIMARY KEY, frame_id INTEGER NOT NULL REFERENCES frames(id) ON DELETE CASCADE,
 label TEXT NOT NULL, confidence REAL NOT NULL CHECK(confidence BETWEEN 0 AND 1),
 x1 REAL NOT NULL,y1 REAL NOT NULL,x2 REAL NOT NULL,y2 REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS objects_label_frame ON objects(label,frame_id);
CREATE TABLE IF NOT EXISTS embeddings (
 frame_id INTEGER PRIMARY KEY REFERENCES frames(id) ON DELETE CASCADE,
 model TEXT NOT NULL, vector BLOB NOT NULL, dimensions INTEGER NOT NULL
);
