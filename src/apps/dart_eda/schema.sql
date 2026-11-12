PRAGMA foreign_keys = ON;

-- 기업 / 섹터 / 날짜 / 공시 유형은 조회 차원이다. 공시 원본을 네 번 복제하지 않는다.
CREATE TABLE sectors (
    sector_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    classification_source TEXT NOT NULL DEFAULT '미지정',
    as_of_date TEXT
);
CREATE TABLE companies (
    corp_code TEXT PRIMARY KEY,
    corp_name TEXT NOT NULL,
    stock_code TEXT,
    sector_id INTEGER NOT NULL REFERENCES sectors(sector_id)
);
CREATE TABLE event_types (
    name TEXT PRIMARY KEY,
    definition TEXT,
    classification_version TEXT NOT NULL DEFAULT 'provisional'
);
CREATE TABLE filings (
    rcept_no TEXT PRIMARY KEY,
    corp_code TEXT NOT NULL REFERENCES companies(corp_code),
    rcept_date TEXT NOT NULL, -- 한국 달력 날짜. 거래일로 자동 변환하지 않는다.
    disclosed_at TEXT,       -- 정확한 시각이 확보되었을 때만 채운다.
    event_type TEXT NOT NULL REFERENCES event_types(name), -- 임시 대표 분류 1개
    report_name TEXT NOT NULL,
    raw_json TEXT NOT NULL,
    source_file TEXT NOT NULL,
    original_rcept_no TEXT REFERENCES filings(rcept_no), -- 정정 관계. 추후 연결
    parser_version TEXT
);
CREATE INDEX filings_company_date ON filings(corp_code, rcept_date);
CREATE INDEX filings_type_date ON filings(event_type, rcept_date);

-- 향후 유형별 필드는 원본을 보존하면서 추가한다.
CREATE TABLE filing_features (
    rcept_no TEXT NOT NULL REFERENCES filings(rcept_no),
    feature_name TEXT NOT NULL,
    value_json TEXT NOT NULL,
    unit TEXT,
    extractor_version TEXT NOT NULL,
    PRIMARY KEY(rcept_no, feature_name, extractor_version)
);
CREATE TABLE analysis_runs (
    analysis_id TEXT PRIMARY KEY,
    model TEXT NOT NULL,
    config_json TEXT NOT NULL, -- 시장지수, 추정구간, 거래일 조정 규칙, 가격 버전 등
    created_at TEXT NOT NULL
);
CREATE TABLE car_results (
    rcept_no TEXT NOT NULL REFERENCES filings(rcept_no),
    analysis_id TEXT NOT NULL REFERENCES analysis_runs(analysis_id),
    window_start INTEGER NOT NULL,
    window_end INTEGER NOT NULL,
    event_date TEXT NOT NULL,
    car REAL NOT NULL, -- 0.03 = 3%. 화면 표시 직전에만 100을 곱한다.
    overlap_flag INTEGER CHECK(overlap_flag IN (0,1)),
    CHECK(window_start <= window_end),
    PRIMARY KEY(rcept_no, analysis_id, window_start, window_end)
);
CREATE TABLE daily_prices (
    corp_code TEXT NOT NULL REFERENCES companies(corp_code),
    trade_date TEXT NOT NULL,
    adjusted_close REAL NOT NULL,
    volume REAL,
    PRIMARY KEY(corp_code, trade_date)
);
CREATE VIEW filing_explorer AS
SELECT f.*, c.corp_name, c.stock_code, s.name AS sector
FROM filings f
JOIN companies c USING(corp_code)
JOIN sectors s USING(sector_id);
