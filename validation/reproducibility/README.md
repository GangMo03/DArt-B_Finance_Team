# 재현성 검증

`check_pipeline.py` — 정본 데이터 버전, 파싱 품질이 문서 수치와 맞는지, 2026-07 이후 잠금이 지켜지는지 점검한다.

```bash
python validation/reproducibility/check_pipeline.py
```

CI에 넣으려면 `.github/workflows/`의 테스트 목록에 추가한다 (드라이브 데이터가 없는 CI에서는 건너뛰도록 해야 한다).
