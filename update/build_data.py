# -*- coding: utf-8 -*-
"""전국 병의원 지도 데이터 생성기
사용법
  1) 분기 파일(CSV) 사용:  python build_data.py csv <병원정보서비스.csv> <진료과목정보.csv> <출력폴더> <기준일 YYYY-MM-DD>
  2) API 덤프(JSON) 사용:  python build_data.py api <hira_dump.json> <출력폴더>
출력: core.tsv(지도 표시용), detail.tsv(상세정보), meta.json(기준일·지역·건수)
"""
import sys, csv, json, re, datetime

TYPE_CODE = {  # 종별명 -> 1글자 코드 (지도 페이지와 공유)
 '상급종합':'A','종합병원':'B','병원':'C','요양병원':'D','정신병원':'E','치과병원':'F','한방병원':'G',
 '의원':'H','치과의원':'I','한의원':'J','보건소':'K','보건지소':'L','보건진료소':'M','보건의료원':'N','조산원':'O'}

# 의원명에서 전문과목을 찾는 규칙 (먼저 나온 긴 표현이 우선)
KW = [('정신건강의학과','정신건강의학과'),('신경정신과','정신건강의학과'),('정신과','정신건강의학과'),
 ('소아청소년과','소아청소년과'),('소아과','소아청소년과'),('이비인후과','이비인후과'),
 ('비뇨의학과','비뇨의학과'),('비뇨기과','비뇨의학과'),('비뇨','비뇨의학과'),('산부인과','산부인과'),
 ('가정의학과','가정의학과'),('재활의학과','재활의학과'),('마취통증의학과','마취통증의학과'),('통증의학과','마취통증의학과'),
 ('정형외과','정형외과'),('신경외과','신경외과'),('성형외과','성형외과'),('흉부외과','심장혈관흉부외과'),('외과','외과'),
 ('신경과','신경과'),('응급의학과','응급의학과'),('영상의학과','영상의학과'),('진단검사의학과','진단검사의학과'),
 ('직업환경의학과','직업환경의학과'),('예방의학과','예방의학과'),('핵의학과','핵의학과'),('병리과','병리과'),
 ('방사선종양학과','방사선종양학과'),('결핵과','결핵과'),('내과','내과'),('피부과','피부과'),('안과','안과'),('통증','통증(과목 미표기)')]
MED = {k for _,k in KW}  # 의과 과목명

def name_specs(n):
    rest, out = n, []
    for k, sub in KW:
        if k in rest:
            out.append((rest.index(k), sub)); rest = rest.replace(k, '\0' * len(k))
    out.sort(); seen = []
    for _, s in out:
        if s not in seen: seen.append(s)
    return seen

def clean(v): return (v or '').replace('\t', ' ').replace('\n', ' ').strip()

def build(rows, subj, outdir, base_date, source):
    regions, ridx = [], {}
    core, detail, cnt, skipped = [], [], {}, 0
    for r in rows:
        t = TYPE_CODE.get(r['type'])
        try: lng, lat = float(r['x']), float(r['y'])
        except (TypeError, ValueError): skipped += 1; continue
        if t is None or not (33 < lat < 39 and 124 < lng < 132): skipped += 1; continue
        rk = r['sggu_cd'] or '0'
        if rk not in ridx:
            ridx[rk] = len(regions); sido = r['sido_nm'] or ''; sg = r['sggu_nm'] or ''
            regions.append((sido + ' ' + sg[len(sido):]).strip() if sg.startswith(sido) else (sido + ' ' + sg).strip())
        subs = subj.get(r['id'], [])  # [(과목명, 전문의수)]
        spec, g = '', ''
        if t in 'ABCDEH':
            sp = name_specs(r['name'])
            if sp: spec, g = '|'.join(sp), '0' if t == 'H' else ''
            elif t == 'H':
                med = [s for s, _ in subs if s in MED]
                if len(med) == 1: spec, g = med[0], '1'
                else: g = '2'
        core.append('\t'.join([t, f"{lat:.6f}", f"{lng:.6f}", clean(r['name']), spec, g, str(ridx[rk]), clean(r['emd'])]))
        detail.append('\t'.join([clean(r['addr']), clean(r['tel']), clean(r['url']), clean(r['estb']).replace('-', ''),
                                 str(r['dr'] or ''), str(r['sdr'] or ''),
                                 '' if t in 'IJ' else ','.join(s + (f"*{c}" if c else '') for s, c in subs)]))
        cnt[t] = cnt.get(t, 0) + 1
    with open(f"{outdir}/core.tsv", 'w', encoding='utf-8') as f: f.write('\n'.join(core))
    with open(f"{outdir}/detail.tsv", 'w', encoding='utf-8') as f: f.write('\n'.join(detail))
    meta = {'baseDate': base_date, 'source': source, 'built': datetime.datetime.now().strftime('%Y-%m-%d %H:%M'),
            'count': len(core), 'byType': cnt, 'regions': regions, 'skipped': skipped}
    with open(f"{outdir}/meta.json", 'w', encoding='utf-8') as f: json.dump(meta, f, ensure_ascii=False)
    print(f"기관 {len(core):,}곳 생성, 좌표 없음 등 제외 {skipped}곳")

def from_csv(hosp, subjf, outdir, base_date):
    def rd(p):
        for enc in ('utf-8-sig', 'cp949'):
            try:
                with open(p, encoding=enc) as f: return list(csv.DictReader(f))
            except UnicodeDecodeError: continue
        raise SystemExit('인코딩을 알 수 없습니다: ' + p)
    subj = {}
    for s in rd(subjf):
        c = int(s['과목별 전문의수'] or 0)
        subj.setdefault(s['암호화요양기호'], []).append((s['진료과목코드명'], c))
    rows = [{'id': h['암호화요양기호'], 'name': h['요양기관명'], 'type': h['종별코드명'], 'sido_nm': h['시도코드명'],
             'sggu_cd': h['시군구코드'], 'sggu_nm': h['시군구코드명'], 'emd': h['읍면동'], 'addr': h['주소'],
             'tel': h['전화번호'], 'url': h['병원홈페이지'], 'estb': h['개설일자'], 'dr': h['총의사수'],
             'sdr': h['의과전문의 인원수'], 'x': h['좌표(X)'], 'y': h['좌표(Y)']} for h in rd(hosp)]
    build(rows, subj, outdir, base_date, '건강보험심사평가원 전국 병의원 및 약국 현황(분기 파일)')

def from_api(dump, outdir):
    d = json.load(open(dump, encoding='utf-8'))
    subj = {k: [(s, 0) for s in v] for k, v in d['subjects'].items()}
    rows = [{'id': h.get('ykiho'), 'name': h.get('yadmNm'), 'type': h.get('clCdNm'), 'sido_nm': h.get('sidoCdNm'),
             'sggu_cd': h.get('sgguCd'), 'sggu_nm': h.get('sgguCdNm'), 'emd': h.get('emdongNm'), 'addr': h.get('addr'),
             'tel': h.get('telno'), 'url': h.get('hospUrl'), 'estb': (h.get('estbDd') or '')[:8], 'dr': h.get('drTotCnt'),
             'sdr': h.get('mdeptSdrCnt'), 'x': h.get('XPos'), 'y': h.get('YPos')} for h in d['items']]
    build(rows, subj, outdir, d['fetched'][:10], '건강보험심사평가원 병원정보서비스 Open API')

if __name__ == '__main__':
    if sys.argv[1] == 'csv': from_csv(*sys.argv[2:6])
    else: from_api(*sys.argv[2:4])
