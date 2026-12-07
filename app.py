import streamlit as st
import pandas as pd
import numpy as np
from PIL import Image
from supabase import create_client
import os
import io
import hmac
import uuid

st.set_page_config(
    page_title="CASEIN LAB",
    page_icon="🧪",
    layout="wide"
)

A = ["염산", "아세트산", "구연산"]
BUCKET = "casein-images"

@st.cache_resource
def connect_db():
    return create_client(
        st.secrets["SUPABASE_URL"],
        st.secrets["SUPABASE_KEY"]
    )

try:
    db = connect_db()
    db.table("samples").select("team").limit(1).execute()
except Exception:
    st.error("데이터베이스 연결 실패. Secrets 설정을 확인하세요.")
    st.stop()

def load():
    try:
        rows = db.table("samples").select("*").execute().data
        return {
            (r["team"], r["acid"]): {
                k: v for k, v in r["data"].items()
                if k != "conc"
            }
            for r in rows
        }
    except Exception:
        st.error("데이터를 불러오지 못했습니다.")
        st.stop()

def save(t, a, patch):
    try:
        db.rpc(
            "save_sample",
            {
                "p_team": t,
                "p_acid": a,
                "p_patch": patch
            }
        ).execute()
    except Exception:
        st.error("저장 실패. 데이터베이스 연결을 확인하세요.")
        st.stop()

def num(label, value=None, step=0.1, key=None):
    return st.number_input(
        label,
        min_value=0.0,
        value=float(value) if value is not None else None,
        step=step,
        format="%.3f",
        key=key
    )

def saved(t, a):
    st.session_state["notice"] = f"{t}팀 · {a} 저장 완료"
    st.rerun()

def upload_image(raw, t, a, kind):
    path = f"team{t}/{A.index(a)}/{kind}_{uuid.uuid4().hex}.png"
    db.storage.from_(BUCKET).upload(
        path,
        raw,
        file_options={"content-type": "image/png"}
    )
    return path

def download_image(path):
    return db.storage.from_(BUCKET).download(path)

def frame(data):
    rows = []

    for (t, a), d in data.items():
        r = {
            "팀": t,
            "산": a,
            **{
                k: v for k, v in d.items()
                if k not in [
                    "curve", "conc",
                    "sample_image", "reference_image",
                    "sample_roi", "reference_roi"
                ]
            }
        }

        curve = d.get("curve", [])

        if len(curve) > 1 and curve[-1][0] > 0:
            r["평균 여과 속도(mL/min)"] = (
                60 * curve[-1][1] / curve[-1][0]
            )
            r["여과 측정 시간(s)"] = curve[-1][0]

        if d.get("wet") and d.get("dry") is not None:
            r["질량 감소율(%)"] = (
                100 * (d["wet"] - d["dry"]) / d["wet"]
            )

        rows.append(r)

    return pd.DataFrame(rows).rename(columns={
        "milk": "우유(mL)",
        "initial": "초기 pH",
        "acidvol": "산 첨가량(mL)",
        "ph": "최종 pH",
        "wet": "젖은 질량(g)",
        "final": "최종 여과액(mL)",
        "clarity": "상대 투명도(%)",
        "dry": "건조 질량(g)",
        "temp": "온도(℃)",
        "notes": "관찰 및 특이사항"
    })

M = [
    "01 실험 데이터 입력",
    "02 여과 특성 분석",
    "03 여과액 이미지 분석",
    "04 통합 통계 분석",
    "05 상관관계 분석",
    "06 다기준 의사결정 분석",
    "07 건조 후속 분석"
]

st.sidebar.title("CASEIN LAB")
page = st.sidebar.radio("분석 메뉴", M)
st.sidebar.caption("01–05 당일 활동 · 06–07 후속 탐구")
st.sidebar.caption("☁️ Supabase 외부 데이터베이스 연결")

if st.sidebar.button("전체 데이터 새로고침"):
    for k in list(st.session_state):
        if k.startswith(("base_", "notes_", "curve", "dry_")):
            del st.session_state[k]
    st.rerun()

data = load()
df = frame(data)

st.title(page)
st.caption("산의 종류에 따른 카세인 등전점 침전 및 고액분리 특성 비교")

if page in [M[0], M[1], M[2], M[6]]:
    t = st.sidebar.selectbox("팀 번호", [1, 2, 3, 4])
    a = st.sidebar.selectbox("산 종류", A)
    d = data.get((t, a), {})
    st.subheader(f"{t}팀 · {a}")

if "notice" in st.session_state:
    st.success(st.session_state.pop("notice"))

# 01 실험 데이터 입력

if page == M[0]:
    with st.form(f"base{t}{a}"):
        fields = [
            ("milk", "초기 우유 부피(mL)"),
            ("initial", "초기 pH"),
            ("temp", "시료 온도(℃)"),
            ("acidvol", "산 첨가량(mL)"),
            ("ph", "최종 pH"),
            ("wet", "젖은 침전물 질량(g)"),
            ("final", "최종 여과액 부피(mL)")
        ]

        cols = st.columns(2)
        vals = {}

        for i, (k, label) in enumerate(fields):
            with cols[i % 2]:
                vals[k] = num(
                    label,
                    d.get(k),
                    key=f"base_{t}_{a}_{k}"
                )

        vals["notes"] = st.text_area(
            "관찰 및 특이사항",
            d.get("notes", ""),
            key=f"notes_{t}_{a}"
        )

        if st.form_submit_button("저장"):
            if any(
                vals[k] is not None and vals[k] > 14
                for k in ["initial", "ph"]
            ):
                st.error("pH 범위를 확인하세요.")
            else:
                save(t, a, vals)
                saved(t, a)

    st.metric(
        "기본 데이터 등록 시료",
        f"{sum(x.get('ph') is not None for x in data.values())}/12"
    )

# 02 여과 특성 분석

elif page == M[1]:
    st.info(
        "0~300초, 30초 간격으로 누적 부피를 입력하세요. "
        "미측정값은 빈칸으로 두세요. 비교 시 종료 시간을 통일하세요."
    )

    old = dict(d.get("curve", []))

    base = pd.DataFrame(
        [
            [i, old.get(i, 0 if i == 0 else None)]
            for i in range(0, 301, 30)
        ],
        columns=["시간(s)", "누적 부피(mL)"]
    )

    e = st.data_editor(
        base,
        num_rows="fixed",
        disabled=["시간(s)"],
        key=f"curve{t}{a}",
        use_container_width=True
    )

    if st.button("여과 데이터 저장"):
        q = e.dropna().sort_values("시간(s)").to_numpy(float)

        if (
            len(q) < 2
            or not np.all(q[0] == 0)
            or np.any(np.diff(q[:, 0]) <= 0)
            or np.any(np.diff(q[:, 1]) < 0)
            or not np.isfinite(q).all()
        ):
            st.error("0초 0mL 및 누적 부피를 확인하세요.")
        else:
            save(t, a, {"curve": q.tolist()})
            saved(t, a)

    curves = []

    for (tt, aa), v in data.items():
        for x, y in v.get("curve", []):
            curves.append({
                "시간(s)": x,
                "부피": y,
                "시료": f"{tt}팀 {aa}"
            })

    if curves:
        cdf = pd.DataFrame(curves)

        st.scatter_chart(
            cdf,
            x="시간(s)",
            y="부피",
            color="시료"
        )

        st.caption(
            "측정값이 누락된 구간의 여과 양상을 "
            "임의로 추정하지 않도록 실제 측정점을 표시합니다."
        )

        st.dataframe(cdf, use_container_width=True)

# 03 여과액 이미지 분석

elif page == M[2]:
    st.write(
        "여과액 및 기준 사진을 업로드하고 "
        "흰색·검은색 배경이 보이는 영역을 지정하세요."
    )

    selection = (t, a)

    if st.session_state.get("image_selection") != selection:
        st.session_state["image_selection"] = selection
        st.session_state["image_version"] = (
            st.session_state.get("image_version", 0) + 1
        )

    version = st.session_state["image_version"]

    if d.get("clarity") is not None:
        st.metric(
            "기존 저장값",
            f"{d['clarity']:.2f}%"
        )

    def contrast(label, kind):
        key = f"{kind}_{t}_{a}_{version}"

        f = st.file_uploader(
            label,
            type=["png", "jpg", "jpeg"],
            key=key
        )

        path = d.get(f"{kind}_image")
        new_image = f is not None

        try:
            if new_image:
                raw = f.getvalue()
            elif path:
                raw = download_image(path)
                st.caption("저장된 이미지 불러오기 완료")
            else:
                return None, None, None, None

            original = Image.open(io.BytesIO(raw)).convert("RGB")

            buf = io.BytesIO()
            original.save(buf, format="PNG")
            png = buf.getvalue()

            im = original.convert("L")
            im.thumbnail((900, 900))

            ar = np.asarray(im)
            h, w = ar.shape

            st.image(original, width=400)

        except Exception:
            st.error("이미지를 불러오지 못했습니다.")
            return None, None, None, None

        means = []
        roi = {}
        old_roi = d.get(f"{kind}_roi", {})

        for name, default in [
            ("흰색", (65, 85)),
            ("검은색", (15, 35))
        ]:
            x = st.slider(
                name + " 영역 가로(%)",
                0, 100,
                tuple(old_roi.get(name + "x", default)),
                key=key + name + "x"
            )

            y = st.slider(
                name + " 영역 세로(%)",
                0, 100,
                tuple(old_roi.get(name + "y", (40, 60))),
                key=key + name + "y"
            )

            roi[name + "x"] = list(x)
            roi[name + "y"] = list(y)

            crop = ar[
                int(y[0] * h / 100):int(y[1] * h / 100),
                int(x[0] * w / 100):int(x[1] * w / 100)
            ]

            mean = float(crop.mean()) if crop.size else np.nan
            means.append(mean)
            st.caption(f"{name} 평균 밝기: {mean:.2f}")

        score = (
            (means[0] - means[1]) / sum(means)
            if sum(means) > 0 else None
        )

        return score, png if new_image else None, path, roi

    c1, c2 = st.columns(2)

    with c1:
        s, sr, sp, sroi = contrast("여과액 사진", "sample")

    with c2:
        r, rr, rp, rroi = contrast("기준 사진", "reference")

    if (
        s is not None
        and r is not None
        and np.isfinite(s)
        and np.isfinite(r)
        and r > 0
        and s >= 0
    ):
        score = float(100 * s / r)

        st.metric("상대적 투명도 지수", f"{score:.2f}%")

        st.caption(
            "100% 초과 가능. 실제 탁도·광투과율·"
            "단백질 농도가 아닙니다."
        )

        if st.button("이미지 및 투명도 저장"):
            try:
                if sr is not None:
                    sp = upload_image(sr, t, a, "sample")

                if rr is not None:
                    rp = upload_image(rr, t, a, "reference")

            except Exception:
                st.error("이미지 저장 실패. Storage 설정을 확인하세요.")
                st.stop()

            save(t, a, {
                "clarity": score,
                "sample_image": sp,
                "reference_image": rp,
                "sample_roi": sroi,
                "reference_roi": rroi
            })

            saved(t, a)

    else:
        st.caption("유효한 흑백 대비가 확보되면 지수가 계산됩니다.")

# 04 통합 통계 분석

elif page == M[3]:
    if df.empty:
        st.info("먼저 데이터를 등록하세요.")

    else:
        st.dataframe(df, use_container_width=True)

        metrics = [
            c for c in df.select_dtypes("number").columns
            if c != "팀"
        ]

        m = st.selectbox("비교 지표", metrics) if metrics else None

        if m:
            g = df.groupby("산")[m].agg(
                ["count", "mean", "std", "min", "max"]
            ).reindex(A)

            st.dataframe(
                g.rename(columns={
                    "count": "표본 수",
                    "mean": "평균",
                    "std": "표준편차",
                    "min": "최소",
                    "max": "최대"
                }).round(2)
            )

            st.bar_chart(g["mean"])

            st.caption("표본 표준편차(n−1). 결측값 제외.")

            st.subheader("팀별 비교")

            pivot = df.pivot(
                index="산",
                columns="팀",
                values=m
            ).reindex(A)

            pivot.columns = [f"{c}팀" for c in pivot.columns]

            st.bar_chart(pivot, stack=False)
            st.dataframe(pivot)

# 05 상관관계 분석

elif page == M[4]:
    metrics = [
        c for c in df.select_dtypes("number").columns
        if c != "팀"
    ]

    if len(metrics) < 2:
        st.info("수치 지표 두 개 이상을 등록하세요.")

    else:
        x = st.selectbox("X축", metrics)
        y = st.selectbox("Y축", metrics, index=1)

        q = (
            df[["산", x, y]].dropna()
            if x != y else pd.DataFrame()
        )

        if len(q) >= 2:
            st.scatter_chart(q, x=x, y=y, color="산")

            corr = q[x].corr(q[y])

            st.metric(
                "Pearson r",
                f"{corr:.3f}" if np.isfinite(corr) else "계산 불가"
            )

            st.caption(
                f"n={len(q)} · 탐색적 분석이며 "
                "인과관계를 의미하지 않습니다."
            )

        else:
            st.info("서로 다른 지표와 짝지어진 데이터를 선택하세요.")

# 06 다기준 의사결정 분석

elif page == M[5]:
    st.warning("후속 탐구용. 건조 질량은 순수 카세인 회수량이 아닙니다.")

    metrics = [
        c for c in [
            "건조 질량(g)",
            "젖은 질량(g)",
            "평균 여과 속도(mL/min)",
            "상대 투명도(%)"
        ]
        if c in df.columns
    ]

    chosen = st.multiselect(
        "평가 지표",
        metrics,
        default=[c for c in metrics if c != "젖은 질량(g)"]
    )

    weights = [
        st.slider(c, 0, 100, 50, key=c)
        for c in chosen
    ]

    if chosen and sum(weights) > 0:
        paired = df.dropna(subset=chosen)
        g = paired.groupby("산")[chosen].mean().reindex(A)

        st.dataframe(g.round(2))

        st.caption(
            "선택한 모든 지표가 있는 시료만 사용 · 산별 표본 수: "
            + str(
                paired.groupby("산").size()
                .reindex(A, fill_value=0).to_dict()
            )
        )

        if g.notna().all().all():
            span = g.max() - g.min()

            norm = (
                (g - g.min()) / span.replace(0, np.nan)
            ).fillna(0.5)

            score = (
                norm * np.array(weights) / sum(weights)
            ).sum(axis=1) * 100

            st.dataframe(
                score.sort_values(ascending=False)
                .rename("종합 점수")
            )

            st.bar_chart(score)

            st.caption(
                "최소–최대 정규화, 동일값은 0.5, "
                "가중치 자동 정규화."
            )

        else:
            st.info("세 산 모두의 선택 지표가 필요합니다.")

# 07 건조 후속 분석

elif page == M[6]:
    v = num(
        "건조 침전물 질량(g)",
        d.get("dry"),
        key=f"dry_{t}_{a}"
    )

    if st.button("건조 질량 저장"):
        if v is None:
            st.error("질량을 입력하세요.")

        elif d.get("wet") is not None and v > d["wet"]:
            st.error("건조 질량이 젖은 질량보다 큽니다. 측정값을 확인하세요.")

        else:
            save(t, a, {"dry": v})
            saved(t, a)

    cols = [
        c for c in [
            "팀", "산",
            "젖은 질량(g)",
            "건조 질량(g)",
            "질량 감소율(%)"
        ]
        if c in df.columns
    ]

    st.dataframe(df[cols])

    st.caption("동일 건조 조건과 일정 질량 도달 여부를 확인하세요.")

    if "건조 질량(g)" in df and "젖은 질량(g)" in df:
        paired = df.dropna(
            subset=["젖은 질량(g)", "건조 질량(g)"]
        )

        st.caption(
            f"건조 전후 모두 측정된 시료 {len(paired)}개만 비교"
        )

        if not paired.empty:
            st.dataframe(
                paired.groupby("산")[
                    ["젖은 질량(g)", "건조 질량(g)"]
                ].mean().rank(ascending=False)
                .rename(columns=lambda c: c + " 순위")
            )

# CSV 백업

st.sidebar.download_button(
    "전체 데이터 CSV",
    df.to_csv(index=False).encode("utf-8-sig"),
    "casein_data.csv",
    "text/csv"
)

curve_rows = [
    {
        "팀": tt,
        "산": aa,
        "시간(s)": x,
        "누적 부피(mL)": y
    }
    for (tt, aa), v in data.items()
    for x, y in v.get("curve", [])
]

st.sidebar.download_button(
    "시간별 여과량 CSV",
    pd.DataFrame(
        curve_rows,
        columns=["팀", "산", "시간(s)", "누적 부피(mL)"]
    ).to_csv(index=False).encode("utf-8-sig"),
    "casein_curves.csv",
    "text/csv"
)

# 관리자 설정

with st.sidebar.expander("관리자 설정"):
    try:
        admin_password = str(st.secrets["ADMIN_PASSWORD"])
    except Exception:
        admin_password = os.getenv("ADMIN_PASSWORD", "")

    if not admin_password:
        st.caption("Secrets에 ADMIN_PASSWORD를 설정하세요.")

    else:
        password = st.text_input(
            "관리자 비밀번호",
            type="password",
            key="admin_password_input"
        )

        if hmac.compare_digest(
            password.encode(),
            admin_password.encode()
        ):
            st.warning(
                "모든 팀의 측정값과 분석 결과를 삭제합니다. "
                "먼저 CSV를 백업하세요. "
                "저장소의 이미지 파일은 별도로 관리됩니다."
            )

            confirm = st.text_input(
                "확인 문구: 전체 삭제",
                key="delete_confirm"
            )

            if st.button(
                "전체 데이터 삭제",
                disabled=confirm != "전체 삭제"
            ):
                try:
                    db.table("samples").delete().gte("team", 1).execute()
                except Exception:
                    st.error("데이터 삭제 실패")
                    st.stop()

                for k in list(st.session_state):
                    del st.session_state[k]

                st.session_state["notice"] = "전체 데이터 삭제 완료"
                st.rerun()

        elif password:
            st.error("비밀번호가 일치하지 않습니다.")
