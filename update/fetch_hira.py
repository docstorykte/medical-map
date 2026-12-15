# -*- coding: utf-8 -*-
"""심평원 병원정보서비스 Open API에서 전국 의료기관을 받아 지도 데이터를 새로 만듭니다.

실행:  HIRA_KEY=<공공데이터포털 일반 인증키(Decoding)>  python update/fetch_hira.py data
- 기본 목록: getHospBasisList 전체 페이지
- 진료과목: 의과 진료과목코드(01~26)별로 같은 목록을 조회해 기관별 신고 과목을 모읍니다.
- 받은 건수가 전체 건수의 97% 미만이거나 기존 데이터보다 10% 넘게 줄면 기존 데이터를 그대로 둡니다.
표준 라이브러리만 사용합니다.
"""
import os, sys, json, time, datetime, tempfile
import urllib.parse, urllib.request
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_data  # noqa: E402

BASE = 'https://apis.data.go.kr/B551182/hospInfoServicev2/getHospBasisList'
MED_CODES = {'01': '내과', '02': '신경과', '03': '정신건강의학과', '04': '외과', '05': '정형외과', '06': '신경외과',
             '07': '심장혈관흉부외과', '08': '성형외과', '09': '마취통증의학과', '10': '산부인과', '11': '소아청소년과',
             '12': '안과', '13': '이비인후과', '14': '피부과', '15': '비뇨의학과', '16': '영상의학과', '17': '방사선종양학과',
             '18': '병리과', '19': '진단검사의학과', '20': '결핵과', '21': '재활의학과', '22': '핵의학과', '23': '가정의학과',
             '24': '응급의학과', '25': '직업환경의학과', '26': '예방의학과'}
KEY = os.environ.get('HIRA_KEY', '').strip()
CALLS = 0


def call(params, tries=5):
    global CALLS
    q = urllib.parse.urlencode({'serviceKey': KEY, **params})
    for t in range(tries):
        try:
            CALLS += 1
            with urllib.request.urlopen(BASE + '?' + q, timeout=90) as r:
                body = r.read()
            root = ET.fromstring(body)
            code = (root.findtext('.//resultCode') or '').strip()
            if code not in ('00', '0', '0000'):
                msg = root.findtext('.//resultMsg') or root.findtext('.//returnAuthMsg') or body[:200]
                raise RuntimeError(f'API 오류 코드 {code}: {msg}')
            items = [{c.tag: (c.text or '').strip() for c in it} for it in root.iter('item')]
            return items, int(root.findtext('.//totalCount') or 0)
        except Exception as e:  # 네트워크 일시 오류는 다시 시도
            if t == tries - 1 or 'SERVICE_KEY' in str(e) or '인증' in str(e):
                raise
            time.sleep(4 * (t + 1))


def fetch_all(extra, rows=1000):
    items, total = call({'pageNo': 1, 'numOfRows': rows, **extra})
    out = list(items)
    if items and len(items) < rows and len(items) < total:
        rows = len(items)  # 서버가 한 번에 주는 건수를 줄이면 그 크기로 이어 받기
    page = 1
    while len(out) < total:
        page += 1
        it, _ = call({'pageNo': page, 'numOfRows': rows, **extra})
        if not it:
            break
        out += it
        time.sleep(0.05)
    return out, total


def main(outdir):
    if not KEY:
        raise SystemExit('HIRA_KEY 환경변수(공공데이터포털 일반 인증키 Decoding)가 없습니다.')
    t0 = time.time()
    items, total = fetch_all({})
    print(f'기본 목록 {len(items):,}/{total:,}건')
    if not items or 'yadmNm' not in items[0] or 'XPos' not in items[0]:
        raise SystemExit('응답 형식이 예상과 다릅니다. 첫 항목: ' + json.dumps(items[:1], ensure_ascii=False)[:500])
    if len(items) < total * 0.97:
        raise SystemExit('전체 건수의 97%를 받지 못해 갱신을 중단합니다.')
    try:
        prev = json.load(open(os.path.join(outdir, 'meta.json'), encoding='utf-8'))['count']
        if len(items) < prev * 0.9:
            raise SystemExit(f'기존 {prev:,}건보다 10% 넘게 적어 갱신을 중단합니다.')
    except FileNotFoundError:
        pass
    subjects = {}
    for code, name in MED_CODES.items():
        lst, tot = fetch_all({'dgsbjtCd': code})
        for it in lst:
            subjects.setdefault(it.get('ykiho'), []).append(name)
        print(f'  {name}: {len(lst):,}/{tot:,}')
    dump = {'fetched': datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).isoformat(),
            'items': items, 'subjects': subjects}
    with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8') as f:
        json.dump(dump, f, ensure_ascii=False)
        path = f.name
    build_data.from_api(path, outdir)
    os.remove(path)
    print(f'API 호출 {CALLS:,}회, {time.time() - t0:.0f}초')


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'data')
