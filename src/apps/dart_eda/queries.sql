-- 아래 예시는 SQLite의 filing_explorer 뷰에 실행한다.
-- 날짜 범위를 바꾸고 GROUP BY 기준을 자유롭게 조합한다.

-- 1. 회사별로 언제 어떤 공시가 많았는가?
SELECT corp_code, corp_name, strftime('%Y-%m', rcept_date) AS month,
       event_type, COUNT(*) AS n
FROM filing_explorer
GROUP BY corp_code, corp_name, month, event_type
ORDER BY corp_code, month, n DESC;

-- 2. 섹터별 구성. 건수 비교와 대상 기업 수를 함께 본다.
SELECT sector, event_type, COUNT(*) AS n, COUNT(DISTINCT corp_code) AS n_companies
FROM filing_explorer
GROUP BY sector, event_type
ORDER BY sector, n DESC;

-- 3. 날짜별 공시 유형
SELECT rcept_date, event_type, COUNT(*) AS n
FROM filing_explorer
WHERE rcept_date >= '2025-01-01' AND rcept_date < '2026-01-01'
GROUP BY rcept_date, event_type
ORDER BY rcept_date, event_type;

-- 4. 유형별 같은 분석 설정/구간의 CAR. CAR 테이블 적재 이후 사용한다.
SELECT f.event_type, COUNT(*) AS n, AVG(c.car) AS mean_car
FROM filings f JOIN car_results c USING(rcept_no)
WHERE c.analysis_id = 'YOUR_ANALYSIS_ID'
  AND c.window_start = -1 AND c.window_end = 1
GROUP BY f.event_type;
