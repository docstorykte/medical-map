# -*- coding: utf-8 -*-
"""심평원 병원정보서비스 Open API에서 전국 의료기관을 받아 지도 데이터를 새로 만듭니다. (2026-12-15 수정판)

실행:  HIRA_KEY=<공공데이터포털 일반 인증키(Decoding)>  python update/fetch_hira.py data
- 먼저 1건만 요청해 접속이 되는지 확인합니다.
- 기본 목록과 의과 진료과목코드(01~26)별 목록을 한 번에 300건씩 받고, 응답 없이 끊기면 건수를 줄여 다시 받습니다.
- 받은 건수가 전체의 97% 미만이거나 기존 데이터보다 10% 넘게 줄면 기존 데이터를 그대로 둡니다.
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
UA = 'Mozilla/5.0 (compatible; medical-map-updater/1.1)'
CALLS = 0
STATE = {'rows': 300}  # 한 번에 받는 건수(줄어들면 이후 요청에도 그대로 적용)


class ApiError(Exception):
    """공공데이터포털이 오류 코드를 돌려준 경우(키·한도 문제 등) - 다시 시도하지 않음"""


class NetError(Exception):
    """응답을 받지 못한 경우(연결 끊김·시간 초과 등)"""


def log(*a):
    print(*a, flush=True)


def call(params, tries=3, timeout=45):
    global CALLS
    q = urllib.parse.urlencode({'serviceKey': KEY, **params})
    last = None
    for t in range(tries):
        t0 = time.time()
        try:
            CALLS += 1
            req = urllib.request.Request(BASE + '?' + q, headers={'User-Agent': UA, 'Accept': 'application/xml'})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body = r.read()
            try:
                root = ET.fromstring(body)
            except ET.ParseError:
                raise NetError('XML이 아닌 응답: ' + body[:200].decode('utf-8', 'replace'))
            code = (root.findtext('.//resultCode') or root.findtext('.//returnReasonCode') or '').strip()
            if code not in ('00', '0', '0000'):
                msg = root.findtext('.//resultMsg') or root.findtext('.//returnAuthMsg') or body[:200].decode('utf-8', 'replace')
                raise ApiError(f'공공데이터포털 오류 코드 {code}: {msg}')
            items = [{c.tag: (c.text or '').strip() for c in it} for it in root.iter('item')]
            return items, int(root.findtext('.//totalCount') or 0)
        except ApiError:
            raise
        except Exception as e:
            last = e
            log(f'    응답 실패 {t + 1}/{tries} ({time.time() - t0:.0f}초): {type(e).__name__}: {e}')
            if t < tries - 1:
                time.sleep(5 * (t + 1))
    raise NetError(f'{type(last).__name__}: {last}')


def fetch_all(extra, label):
    rows = STATE['rows']
    out, total, page = [], None, 1
    while True:
        try:
            items, tot = call({'pageNo': page, 'numOfRows': rows, **extra})
        except NetError:
            half = rows // 2
            if half >= 50 and len(out) % half == 0:
                rows = STATE['rows'] = half
                page = len(out) // rows + 1
                log(f'  [{label}] 응답이 없어 한 번에 받는 건수를 {rows}건으로 줄여 다시 받습니다')
                continue
            raise
        if total is None:
            total = tot
            if items and len(items) < rows and len(items) < total:
                rows = len(items)  # 서버가 한 번에 주는 건수를 줄이면 그 크기로 이어 받기
        if not items:
            break
        out += items
        if len(out) >= total:
            break
        if page % 20 == 0:
            log(f'  [{label}] {len(out):,}/{total:,}건')
        page = len(out) // rows + 1 if len(out) % rows == 0 else page + 1
        time.sleep(0.1)
    return out, total or 0


def main(outdir):
    if not KEY:
        raise SystemExit('HIRA_KEY(공공데이터포털 일반 인증키 Decoding)가 등록되어 있지 않습니다.')
    t0 = time.time()
    log('1) 접속 확인: 1건만 요청합니다')
    try:
        _, total = call({'pageNo': 1, 'numOfRows': 1}, tries=3, timeout=30)
    except NetError as e:
        raise SystemExit('[접속 실패] GitHub 서버에서 공공데이터포털 API 응답을 받지 못했습니다. '
                         '해외 서버 접속이 막혔을 가능성이 큽니다. 마지막 오류: ' + str(e))
    log(f'   접속 정상 - 전체 {total:,}건 ({time.time() - t0:.0f}초)')

    log('2) 전국 기본 목록 받기')
    items, total = fetch_all({}, '기본 목록')
    log(f'   기본 목록 {len(items):,}/{total:,}건')
    if not items or 'yadmNm' not in items[0] or 'XPos' not in items[0]:
        raise SystemExit('응답 형식이 예상과 다릅니다. 첫 항목: ' + json.dumps(items[:1], ensure_ascii=False)[:500])
    if len(items) < total * 0.97:
        raise SystemExit('전체 건수의 97%를 받지 못해 갱신을 중단합니다. 기존 데이터를 유지합니다.')
    try:
        prev = json.load(open(os.path.join(outdir, 'meta.json'), encoding='utf-8'))['count']
        if len(items) < prev * 0.9:
            raise SystemExit(f'기존 {prev:,}건보다 10% 넘게 적어 갱신을 중단합니다. 기존 데이터를 유지합니다.')
    except FileNotFoundError:
        pass

    log('3) 진료과목별 목록 받기')
    subjects = {}
    for code, name in MED_CODES.items():
        lst, tot = fetch_all({'dgsbjtCd': code}, name)
        for it in lst:
            subjects.setdefault(it.get('ykiho'), []).append(name)
        log(f'   {name}: {len(lst):,}/{tot:,}')

    dump = {'fetched': datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).isoformat(),
            'items': items, 'subjects': subjects}
    with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8') as f:
        json.dump(dump, f, ensure_ascii=False)
        path = f.name
    build_data.from_api(path, outdir)
    os.remove(path)
    log(f'완료: API 호출 {CALLS:,}회, {time.time() - t0:.0f}초')


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'data')
