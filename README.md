# CASEIN LAB
Python 3.10+ 환경에서 `pip install -r requirements.txt` 후 `streamlit run app.py` 실행.
같은 Wi-Fi에서 다른 기기로 접속하려면 `streamlit run app.py --server.address 0.0.0.0` 실행 후 호스트 PC의 내부 IP:8501로 접속. 방화벽 및 학교 네트워크 정책 확인. 모든 기기가 같은 서버를 사용해야 SQLite 데이터가 공유됨. 공개 배포 시 인증이 없으므로 누구나 데이터를 수정할 수 있음. SQLite 파일은 서버 재시작/재배포 시 보존되는 저장소에 두고 CSV 백업 권장. 이미지 원본은 저장하지 않고 계산 지수만 저장. 실험 전 실제 기기에서 입력 및 촬영 테스트 필요.
