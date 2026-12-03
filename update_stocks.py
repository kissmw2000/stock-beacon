from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
import json
import twstock
import yfinance as yf


def get_taiex():
    try:
        df = yf.Ticker("^TWII").history(period="2mo")
        if len(df) >= 25:
            c1, c0 = float(df["Close"].iloc[-1]), float(df["Close"].iloc[-2])
            h1, l0 = float(df["High"].iloc[-1]), float(df["Low"].iloc[-2])
            m5, m10, m24 = (
                float(df["Close"].tail(5).mean()),
                float(df["Close"].tail(10).mean()),
                float(df["Close"].tail(24).mean()),
            )
            return (
                round((c1 - c0) / c0 * 100, 2),
                round((c1 - m24) / m24 * 100, 2),
                c1 < m5,
                h1 < l0,
                m5 < m10,
            )
    except Exception:
        pass
    return 0.0, 0.0, False, False, False


import urllib.request


def get_stocks():
    res = []
    # 直接從證交所與櫃買中心官方 OpenAPI 抓取最新上市櫃股票清單（100% 包含 6789 等新上市股）
    urls = [
        ("https://twse.com.tw", "上市", ".TW"),
        ("https://tpex.org.tw", "上櫃", ".TWO"),
    ]
    for url, mkt, sfx in urls:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            data = json.loads(urllib.request.urlopen(req, timeout=15).read().decode("utf-8"))
            for row in data:
                c = row.get("Code") or row.get("SecuritiesCompanyCode") or ""
                n = row.get("Name") or row.get("CompanyName") or ""
                if len(c) == 4 and c.isdigit() and not c.startswith("00"):
                    res.append({"id": c, "tk": f"{c}{sfx}", "name": n, "sec": f"{mkt}•普通股", "grp": mkt})
        except Exception:
            pass
    # 若官方 API 暫時連線失敗，自動退回 twstock 備用清單
    if not res:
        for c, i in twstock.codes.items():
            if i.type == "股票" and len(c) == 4 and c.isdigit() and not c.startswith("00"):
                res.append({"id": c, "tk": f"{c}{'.TW' if i.market == '上市' else '.TWO'}", "name": i.name, "sec": f"{i.market}•{i.group}", "grp": i.group})
    return res



def calc(item, tp, mw):
    try:
        h = yf.Ticker(item["tk"]).history(period="1y")
        if len(h) < 25:
            return None
        c, p, p2 = h.iloc[-1], h.iloc[-2], h.iloc[-3]
        pr, op, hi, lo = (
            round(float(c["Close"]), 2),
            round(float(c["Open"]), 2),
            round(float(c["High"]), 2),
            round(float(c["Low"]), 2),
        )
        pc, po, ph, pl = (
            round(float(p["Close"]), 2),
            round(float(p["Open"]), 2),
            round(float(p["High"]), 2),
            round(float(p["Low"]), 2),
        )
        if pc == 0:
            return None
        chg, pct = round(pr - pc, 2), round((pr - pc) / pc * 100, 2)
        vol, pv, p2v = (
            int(c["Volume"] // 1000),
            int(p["Volume"] // 1000),
            int(p2["Volume"] // 1000),
        )
        vm5 = float(h["Volume"].tail(5).mean() // 1000)
        vr, vvp = (round(vol / vm5, 2) if vm5 > 0 else 1.0), (
            round(vol / pv, 2) if pv > 0 else 1.0
        )
        mv60 = float(h["Volume"].tail(60).max() // 1000)
        m5, m10, m24 = (
            round(float(h["Close"].tail(5).mean()), 2),
            round(float(h["Close"].tail(10).mean()), 2),
            round(float(h["Close"].tail(24).mean()), 2),
        )
        m72 = round(float(h["Close"].tail(72).mean()), 2) if len(h) >= 72 else 0
        m200 = (
            round(float(h["Close"].tail(200).mean()), 2) if len(h) >= 200 else 0
        )
        tb5, b5, b10, b24 = (
            round(float(h["Close"].iloc[-6]), 2),
            round(float(h["Close"].iloc[-5]), 2),
            round(float(h["Close"].iloc[-10]), 2),
            round(float(h["Close"].iloc[-24]), 2),
        )
        pb24 = round(float(h["Close"].iloc[-44]), 2) if len(h) >= 45 else b24
        f3m = round(float(h["Close"].iloc[-5:-2].max()), 2)
        pdiff = round((b5 - tb5) / tb5 * 100, 2) if tb5 > 0 else 0
        plbl = (
            f"🚨明日壓力極大(+{pdiff}%)"
            if pdiff >= 3
            else (f"⚠️明日壓力增(+{pdiff}%)" if pdiff > 0 else f"✅明日壓力小({pdiff}%)")
        )
        r20 = h.iloc[-21:-1]
        bk = r20.loc[r20["Volume"].idxmax()]
        bkh, bkl, bka = (
            round(float(bk["High"]), 2),
            round(float(bk["Low"]), 2),
            round(
                float((bk["Open"] + bk["High"] + bk["Low"] + bk["Close"]) / 4),
                2,
            ),
        )
        is_wk = pr > float(h["Close"].tail(25).mean()) and pr > float(
            h["High"].iloc[-10:-5].max()
        )
        flr = (
            sum(
                1
                for x in h["Low"].tail(5)
                if abs(float(x) - m10) / m10 <= 0.01
            )
            >= 3
        )
        bd, tr, us = abs(pr - op), hi - lo, hi - max(pr, op)
        red, gap_u, gap_dw = pr >= op, lo > ph, (op < pl) and (pr < op)
        doji = tr > 0 and (bd / tr <= 0.25) and vr >= 1.5 and vol >= 500
        ship = (pc > po) and (pv > p2v) and (chg < 0) and (vol > pv)
        rbf = (pc > po) and (pv < p2v) and (pr < pl) and (vol > pv)
        shk = (pr < m10) and (pr < m24) and (pr >= m24 * 0.94) and (chg > 0)
        s_ma, f_ma, b_ma = (
            (m5 > m10 > m24),
            (m5 > m10 > m24 > m72 > m200 > 0),
            (m5 < m10 < m24 and pr < m5),
        )
        ded, h20 = (pr > b5 and pr > b10 and pr > b24), float(r20["High"].max())
        brk = (pr > h20 or (pr > bkh and pr > bka)) and vol > pv and red
        swg = s_ma and is_wk and brk and (1.2 <= vr <= 2.8) and vol >= 800
        pbk = (
            s_ma
            and red
            and (
                abs(lo - m5) / m5 <= 0.015
                or abs(lo - m10) / m10 <= 0.015
                or abs(lo - m24) / m24 <= 0.02
            )
        )
        lte = s_ma and red and (0.5 <= pct <= 4.0) and (1.05 <= vvp <= 2.0) and vol >= 500
        vup = red and chg > 0 and vr >= 1.5 and vol >= 500
        stg = (mw and s_ma and pr >= m5) or (pct - tp >= 2.5 and pr >= m5)
        reb = (not s_ma) and pr > m5 and pc < m5 and (not shk)
        cyc = any(k in item.get("grp", "") for k in ["航運", "光電", "鋼鐵", "造紙"])
        w = []
        if doji:
            w.append("🚨爆量十字變盤K棒")
        if ship:
            w.append("🚨昨價漲量增今價跌量增(出貨警戒)")
        if shk:
            w.append("🦈上方雙均線反壓(慎防大白鯊)")
        if gap_dw:
            w.append("🚨跳空開低收黑轉弱")
        elif (not red) and vr >= 1.5 and vol >= 500:
            w.append("⚠️爆量跌破開盤價(形成套牢賣壓)")
        if rbf:
            w.append("🚨昨量縮反彈今破昨低(停損)")
        if vvp >= 3.5 and vol >= 1000:
            w.append(f"⚠️量暴增{vvp}倍(防開高走低)")
        if pct >= 5.0 or ((pr - m5) / m5 * 100 >= 8.0):
            w.append("⚠️漲逾5%/乖離過大勿追高")
        if pr < bkl:
            w.append(f"🚨破大量K低點({bkl})轉弱")
        elif pr < bka:
            w.append(f"⚠️位於大量K均價({bka})下方遇壓")
        if hi > h20 and pr < h20:
            w.append("⚠️盤中假突破遇壓拉回")
        if bd > 0 and us > bd * 2:
            w.append("⚠️上引線過長賣壓重")
        if vol >= mv60 * 0.95 and vol > 1000:
            w.append("⚠️爆3月天量留意整理")
        if flr:
            w.append("⚠️頻繁測試均線支撐(防破底)")
        if pr < m5:
            w.append("⚠️跌破5日線轉弱")
        if b24 > pb24 * 1.15 and pr < b24 * 1.1:
            w.append("⚠️月線基準跳高壓力大")
        if pr < f3m and s_ma:
            w.append(f"⏳未來3日扣抵高值({f3m})")
        bg = (
            "🏆波段起漲潛力股"
            if swg
            else (
                "🔥五線多頭+扣抵助漲"
                if (f_ma and ded)
                else (
                    "👑強於大盤領頭羊"
                    if (mw and s_ma and ded)
                    else (
                        "💎突破大量K高點"
                        if (pr > bkh and red and vol > pv)
                        else (
                            "🚀帶量突破前高"
                            if brk
                            else (
                                "🌇尾盤穩健進場"
                                if lte
                                else (
                                    "⚡量增價漲點火"
                                    if vup
                                    else (
                                        "🎯回測均線收紅"
                                        if pbk
                                        else (
                                            "🏮多頭+三線翻揚"
                                            if (s_ma and ded)
                                            else (
                                                "🌊週線轉強共振"
                                                if is_wk
                                                else (
                                                    "📈5>10>24多頭"
                                                    if s_ma
                                                    else (
                                                        "🦈反彈遇雙線反壓"
                                                        if shk
                                                        else (
                                                            "🩹跌深站回5MA(短打)"
                                                            if reb
                                                            else (
                                                                "⛔空頭避開"
                                                                if b_ma
                                                                else "⚡觀察"
                                                            )
                                                        )
                                                    )
                                                )
                                            )
                                        )
                                    )
                                )
                            )
                        )
                    )
                )
            )
        )
        dfn = min(lo, b5) if red else b5
        sm = (
            f"防守停損：{dfn}元 (今日低{lo}/5MA基準{b5}) | 量比:{vr}倍"
            + (f" | 向上缺口支撐:{ph}" if gap_u else "")
            + f"\n大量K三價：高{bkh} / 均價{bka} / 低{bkl} | {plbl}\n"
            + (" ".join(w) if w else "✅站穩開盤與均價，量價健康")
            + ("\nℹ️景氣循環股：請改看股價淨值比(PBR)，勿因低本益比無腦追高" if cyc else "")
        )
        return {
            "id": item["id"],
            "name": item["name"],
            "sector": item["sec"],
            "price": pr,
            "change": chg,
            "percent": pct,
            "vol": vol,
            "ma5": m5,
            "ma10": m10,
            "ma24": m24,
            "ma72": m72,
            "ma200": m200,
            "b5": b5,
            "b10": b10,
            "b24": b24,
            "is_short": int(s_ma),
            "is_full": int(f_ma),
            "is_deduct": int(ded),
            "is_buy": int(swg or brk or pbk or lte),
            "is_vol": int(vup),
            "is_week": int(is_wk),
            "is_strong": int(stg),
            "is_reb": int(reb),
            "is_bear": int(b_ma),
            "has_warn": int(len(w) > 0),
            "badge": bg,
            "summary": sm,
            "history": [round(float(x), 2) for x in h["Close"].tail(10)],
        }
    except Exception:
        return None


def main():
    tp, b24, bm5, hgp, chp = get_taiex()
    mw = bm5 or tp < 0
    mwarn = (
        "🚨大盤破5MA+缺口雙重反壓"
        if (bm5 and hgp)
        else (
            "🚨大盤破5MA謹慎"
            if bm5
            else (
                "⚖️震盪盤控資金"
                if chp
                else ("⚠️月乖離過熱" if b24 >= 5.0 else "多頭趨勢盤")
            )
        )
    )
    stks, res = get_stocks(), []
    with ThreadPoolExecutor(max_workers=15) as ex:
        for f in as_completed([ex.submit(calc, s, tp, mw) for s in stks]):
            r = f.result()
            if r:
                res.append(r)
    res.sort(key=lambda x: x["id"])
    t = datetime.now().strftime("%Y-%m-%d %H:%M")
    with open("stocks_data.js", "w", encoding="utf-8") as f:
        f.write(
            f"const LAST_UPDATE='{t} (大盤{tp}%|{mwarn})';const"
            f" stocksData={json.dumps(res, ensure_ascii=False, separators=(',', ':'))};"
        )
    print(f"✅ 完成！共 {len(res)} 檔")


main()
