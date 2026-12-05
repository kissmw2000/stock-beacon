import datetime, json, os, ssl, time, urllib.request
import pandas as pd
import yfinance as yf

ssl._create_default_https_context = ssl._create_unverified_context

def get_stocks():
    if os.path.exists("market_list.json"):
        with open("market_list.json", "r", encoding="utf-8") as f:
            return json.load(f)
    res, seen = [], set()
    s = chr(47)
    apis = [
        (f"https:{s}{s}://twse.com.tw{s}v1{s}exchangeReport{s}STOCK_DAY_ALL", "上市", ".TW"),
        (f"https:{s}{s}www.tpex.org.tw{s}openapi{s}v1{s}tpex_mainboard_quotes", "上櫃", ".TWO"),
    ]
    for url, mkt, sfx in apis:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            data = json.loads(urllib.request.urlopen(req, timeout=15).read().decode("utf-8"))
            for row in data:
                c = str(row.get("Code") or row.get("SecuritiesCompanyCode") or "").strip()
                n = str(row.get("Name") or row.get("CompanyName") or "").strip()
                if 4 <= len(c) <= 6 and (c.isdigit() or c.startswith("00")) and c not in seen:
                    seen.add(c)
                    res.append({"id": c, "tk": f"{c}{sfx}", "name": n, "sec": f"{mkt}•普通股"})
        except Exception:
            pass
    if not res and os.path.exists("stocks_data.js"):
        with open("stocks_data.js", "r", encoding="utf-8") as f:
            raw = f.read()
        for x in json.loads(raw[raw.find("["):raw.rfind("]") + 1]):
            c = str(x.get("id", ""))
            sfx = ".TWO" if "上櫃" in x.get("sector", "") else ".TW"
            if 4 <= len(c) <= 6 and (c.isdigit() or c.startswith("00")) and c not in seen:
                seen.add(c)
                res.append({"id": c, "tk": f"{c}{sfx}", "name": x.get("name", c), "sec": f"{x.get('sector','上市')}•普通股"})
    return res

def analyze_one(item, df):
    try:
        df = df.dropna(subset=["Close", "Volume"])
        if len(df) < 30:
            return None
        c, h, l, o = df["Close"].astype(float), df["High"].astype(float), df["Low"].astype(float), df["Open"].astype(float)
        v = (df["Volume"].astype(float) / 1000.0).round(0)
        cur_p, prev_p = round(float(c.iloc[-1]), 2), round(float(c.iloc[-2]), 2)
        chg = round(cur_p - prev_p, 2)
        pct = round((chg / prev_p) * 100, 2) if prev_p > 0 else 0.0
        cur_v = int(v.iloc[-1])
        ma5, ma10, ma24 = round(float(c.tail(5).mean()), 2), round(float(c.tail(10).mean()), 2), round(float(c.tail(24).mean()), 2)
        ma72 = round(float(c.tail(72).mean()), 2) if len(c) >= 72 else 0
        ma200 = round(float(c.tail(200).mean()), 2) if len(c) >= 200 else 0
        b5, b10, b24 = round(float(c.iloc[-5]), 2), round(float(c.iloc[-10]), 2), round(float(c.iloc[-24]), 2)
        r20 = df.tail(20)
        midx = r20["Volume"].idxmax()
        bk_h, bk_l = round(float(df.loc[midx, "High"]), 2), round(float(df.loc[midx, "Low"]), 2)
        bk_m = round((bk_h + bk_l) / 2, 2)
        stop_p = round(min(bk_l, ma24 * 0.985), 2)
        is_short = int(cur_p > ma5 > ma10 > ma24)
        is_full = int(is_short and ma72 > 0 and ma200 > 0 and ma24 > ma72 > ma200)
        is_deduct = int(cur_p > b5 and cur_p > b10 and cur_p > b24)
        avg_v5 = float(v.iloc[-6:-1].mean()) if len(v) >= 6 else cur_v
        is_vol = int(cur_v >= avg_v5 * 1.5 and pct > 0)
        is_buy = int((min(cur_p, float(o.iloc[-1])) >= bk_h and is_vol) or (is_short and abs(cur_p - ma10) / ma10 <= 0.02))
        is_week = int(len(c) >= 25 and cur_p > float(c.tail(25).mean()) and ma5 > ma10)
        is_strong = int(pct > 0 and cur_p >= ma5)
        is_reb = int(cur_p < ma24 * 0.9 and pct >= 2.0 and cur_p > ma5)
        is_bear = int(cur_p < ma5 < ma10 < ma24)
        has_warn = int((is_vol and (float(h.iloc[-1]) - max(cur_p, float(o.iloc[-1]))) > abs(cur_p - float(o.iloc[-1])) * 2 and pct < 2) or (cur_p < ma24 and cur_p < b24))
        tags = [t for cond, t in [(is_full, "🔥五線多頭"), (not is_full and is_short, "📈短中多頭"), (is_deduct, "🚀扣抵助漲"), (is_buy, "💎突破/回測"), (is_vol, "⚡量增點火"), (is_bear, "⛔空頭排列")] if cond] or ["⚖️區間整理"]

        # ★ 新增第 17~21 篇實戰精華：前波大黑K壓力線 & 爆量後量縮守5MA判定
        black_k = r20[r20["Close"] < r20["Open"]]
        res_p = round(float(black_k.loc[black_k["Volume"].idxmax(), "High"]), 2) if not black_k.empty else 0
        res_txt = f"【前波壓力線】大黑K高點 {res_p} 元（{'✅實體已站上壓力線' if min(cur_p, float(o.iloc[-1])) >= res_p > 0 else '⚠️上方留意此壓力位'}）\n" if res_p > 0 else ""
        # ★ 升級版：白話詳細實戰診斷報告（趨勢總評 + 壓力轉支撐 + 大量K三價攻防 + 風險幅度）
        risk_pct = round(((cur_p - stop_p) / cur_p) * 100, 1) if cur_p > 0 else 0
        prev_low = round(float(l.iloc[-2]), 2)
        if is_full:
            pos_desc = "🔥【趨勢總評】五線多頭順勢主升格局，均線全數向上發散，拉回5/10日線不破偏多操作，切勿隨意放空。"
        elif is_short:
            pos_desc = "📈【趨勢總評】短中期均線多頭排列，短線動能偏多，但上方仍需留意季線(72MA)或年線(200MA)解套壓力。"
        elif is_bear:
            pos_desc = "⛔【趨勢總評】均線呈空頭排列且反壓重重，弱勢格局切勿輕易摸底攤平，保守觀望為宜。"
        else:
            pos_desc = "⚖️【趨勢總評】均線糾結或反彈整理格局，等待帶量實體紅K突破關鍵壓力再行跟進。"

        res_line = f"🧱【前波壓力線】大黑K高點 {res_p} 元（{'✅實體已完整站上，原壓力轉為下方支撐' if min(cur_p, float(o.iloc[-1])) >= res_p > 0 else '⚠️尚未站穩，上攻至此價位易遇解套賣壓'}）" if res_p > 0 else "🧱【前波壓力線】近20日無明顯大黑K套牢壓力"
        bk_line = f"📊【大量K三價攻防】高 {bk_h} / 中 {bk_m} / 低 {bk_l} 元（站上高價為強勢攻擊；回測守穩中價 {bk_m} 元仍屬多方控盤）"
        stop_line = f"🛡️【停損與移動停利】波段防守停損 {stop_p} 元（距現價風險 {risk_pct}%，跌破應嚴守紀律）；短線移動停利觀察昨低 {prev_low} 元"
        warn_line = "🚨【籌碼排雷警示】出現高檔爆量留長上影線或跌破月線轉弱敗筆，宜減碼嚴控資金水位！" if has_warn else "✅【籌碼結構體檢】量價配合與K線型態正常，尚無明顯主力出貨敗筆"

        summary = "\n".join([pos_desc, res_line, bk_line, stop_line, warn_line])
        hist = [round(float(x), 2) for x in c.tail(10).tolist()]
        while len(hist) < 10: hist.insert(0, hist[0])
        return {"id": item["id"], "name": item["name"], "sector": item["sec"], "price": cur_p, "change": chg, "percent": pct, "vol": cur_v, "ma5": ma5, "ma10": ma10, "ma24": ma24, "ma72": ma72, "ma200": ma200, "b5": b5, "b10": b10, "b24": b24, "is_short": is_short, "is_full": is_full, "is_deduct": is_deduct, "is_buy": is_buy, "is_vol": is_vol, "is_week": is_week, "is_strong": is_strong, "is_reb": is_reb, "is_bear": is_bear, "has_warn": has_warn, "badge": "+".join(tags[:2]), "summary": summary, "history": hist}
    except Exception:
        return None

def main():
    t0 = time.time()
    stocks = get_stocks()
    print(f"📡 取得全市場清單共 {len(stocks)} 檔，開始下載歷史 K 線計算 98 篇戰法...")
    results = []
    for i in range(0, len(stocks), 150):
        batch = stocks[i:i + 150]
        try:
            data = yf.download([x["tk"] for x in batch], period="1y", interval="1d", group_by="ticker", progress=False, threads=True)
            for item in batch:
                tk = item["tk"]
                if tk in data and not data[tk].empty:
                    r = analyze_one(item, data[tk])
                    if r: results.append(r)
        except Exception:
            pass
        print(f"⏳ 進度：{min(i + 150, len(stocks))}/{len(stocks)} 檔 (成功解析 {len(results)} 檔)")
    results.sort(key=lambda x: x["id"])
    now_str = datetime.datetime.now().strftime("%Y/%m/%d %H:%M") + f" ({len(results)}檔)"
    with open("stocks_data.js", "w", encoding="utf-8") as f:
        f.write(f"const LAST_UPDATE='{now_str}';const stocksData={json.dumps(results, ensure_ascii=False)};")
    print(f"🎉 98 篇戰法全部解析完成！共 {len(results)} 檔，耗時 {round(time.time() - t0, 1)} 秒。")

if __name__ == "__main__":
    main()
