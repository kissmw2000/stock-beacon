from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
import json
import twstock
import yfinance as yf


def get_taiex_change():
    try:
        twii = yf.Ticker("^TWII").history(period="5d")
        if len(twii) >= 2:
            c1 = float(twii["Close"].iloc[-1])
            c0 = float(twii["Close"].iloc[-2])
            return round(((c1 - c0) / c0) * 100, 2)
    except Exception:
        pass
    return 0.0


def get_all_tw_stocks():
    print("📋 正在讀取全台股上市櫃普通股清單...")
    stocks = []
    for code, info in twstock.codes.items():
        if (
            info.type == "股票"
            and len(code) == 4
            and code.isdigit()
            and not code.startswith("00")
        ):
            suffix = ".TW" if info.market == "上市" else ".TWO"
            stocks.append({
                "id": code,
                "ticker": f"{code}{suffix}",
                "name": info.name,
                "sector": f"{info.market} • {info.group}",
            })
    print(
        f"✅ 共取得 {len(stocks)} 檔股票，開始計算 39 篇實戰戰法指標..."
    )
    return stocks


def analyze_stock(item, taiex_pct):
    try:
        hist = yf.Ticker(item["ticker"]).history(period="1y")
        if len(hist) < 205:
            return None

        hist["MA5"] = hist["Close"].rolling(5).mean()
        hist["MA10"] = hist["Close"].rolling(10).mean()
        hist["MA24"] = hist["Close"].rolling(24).mean()
        hist["MA72"] = hist["Close"].rolling(72).mean()
        hist["MA200"] = hist["Close"].rolling(200).mean()
        hist["VOL5"] = hist["Volume"].rolling(5).mean()

        cur = hist.iloc[-1]
        prev = hist.iloc[-2]

        price = round(float(cur["Close"]), 2)
        open_p = round(float(cur["Open"]), 2)
        high_p = round(float(cur["High"]), 2)
        low_p = round(float(cur["Low"]), 2)
        prev_close = round(float(prev["Close"]), 2)
        if prev_close == 0:
            return None

        change = round(price - prev_close, 2)
        percent = round((change / prev_close) * 100, 2)
        vol = int(cur["Volume"] // 1000)
        prev_vol = int(prev["Volume"] // 1000)
        vol_ma5 = float(cur["VOL5"] // 1000)
        max_vol_60d = float(hist["Volume"].tail(60).max() // 1000)

        ma5 = round(float(cur["MA5"]), 2)
        ma10 = round(float(cur["MA10"]), 2)
        ma24 = round(float(cur["MA24"]), 2)
        ma72 = round(float(cur["MA72"]), 2)
        ma200 = round(float(cur["MA200"]), 2)

        # 明日扣抵基準價
        b5 = round(float(hist["Close"].iloc[-5]), 2)
        b10 = round(float(hist["Close"].iloc[-10]), 2)
        b24 = round(float(hist["Close"].iloc[-24]), 2)

        # K棒型態計算 (上引線、下引線、實體)
        body = abs(price - open_p)
        upper_shadow = high_p - max(price, open_p)
        lower_shadow = min(price, open_p) - low_p
        is_red_k = price >= open_p

        # 1. 均線排列
        is_short_ma = (ma5 > ma10) and (ma10 > ma24)
        is_full_ma = is_short_ma and (ma24 > ma72) and (ma72 > ma200)
        is_bear_ma = (ma5 < ma10) and (ma10 < ma24) and (price < ma5)

        # 2. 扣抵助漲
        is_deduct_bull = (price > b5) and (price > b10) and (price > b24)

        # 3. 進場買點：回測 5MA/24MA 量縮收紅 或 帶量突破20日高點
        high_20d = float(hist["High"].iloc[-21:-1].max())
        is_breakout = (price > high_20d) and (vol > prev_vol) and is_red_k
        is_pullback = (
            is_short_ma
            and is_red_k
            and (
                (abs(low_p - ma5) / ma5 <= 0.015)
                or (abs(low_p - ma24) / ma24 <= 0.02)
            )
        )

        # 4. 相對大盤抗跌強勢 (大盤跌時逆勢收紅，或大幅強於大盤2%以上且站穩5MA)
        is_strong_vs_mkt = (
            (taiex_pct < 0 and percent > 0) or (percent - taiex_pct >= 2.5)
        ) and (price >= ma5)

        # 5. 風險警示過濾
        warnings = []
        if body > 0 and upper_shadow > body * 2:
            warnings.append("⚠️ 上引線過長(>實體2倍)，上方賣壓套牢")
        elif body == 0 and upper_shadow > price * 0.02:
            warnings.append("⚠️ 高檔長上引線十字，留意轉折")
        if not is_red_k and vol > vol_ma5 * 1.5:
            warnings.append("🚨 價跌量增(爆量下殺)，避開接刀")
        if vol >= max_vol_60d * 0.95 and vol > 1000:
            warnings.append("⚠️ 爆出近3個月最大量，切勿過度追高")
        if price < ma5:
            warnings.append("⚠️ 股價跌破5日線，短線轉弱")

        # 標籤決定
        if is_full_ma and is_deduct_bull:
            badge = "🔥 完全多頭+扣抵助漲"
        elif is_breakout:
            badge = "🚀 帶量突破20日高"
        elif is_pullback:
            badge = "🎯 回測均線支撐收紅"
        elif is_short_ma and is_deduct_bull:
            badge = "🏮 多頭+三線翻揚"
        elif is_short_ma:
            badge = "📈 5>10>24多頭"
        elif is_bear_ma:
            badge = "⛔ 空頭反壓避開"
        else:
            badge = "⚡ 區間觀察"

        # 停損防守點計算
        defense_price = min(low_p, b5) if is_red_k else b5
        warn_text = (
            " | ".join(warnings)
            if warnings
            else "✅ 量價結構健康，無明顯敗筆訊號。"
        )
        summary = (
            f"【防守停損參考】{defense_price} 元 (K棒低點 {low_p} / 5MA基準價"
            f" {b5})。\n【診斷分析】{warn_text}"
        )

        return {
            "id": item["id"],
            "name": item["name"],
            "sector": item["sector"],
            "price": price,
            "change": change,
            "percent": percent,
            "vol": vol,
            "ma5": ma5,
            "ma10": ma10,
            "ma24": ma24,
            "ma72": ma72,
            "ma200": ma200,
            "b5": b5,
            "b10": b10,
            "b24": b24,
            "defense": defense_price,
            "is_short": is_short_ma,
            "is_full": is_full_ma,
            "is_deduct": is_deduct_bull,
            "is_buy": (is_breakout or is_pullback),
            "is_strong": is_strong_vs_mkt,
            "is_bear": is_bear_ma,
            "has_warn": len(warnings) > 0,
            "badge": badge,
            "summary": summary,
            "history": [round(float(x), 2) for x in hist["Close"].tail(10)],
        }
    except Exception:
        return None


def main():
    taiex_pct = get_taiex_change()
    print(f"📊 今日加權指數漲跌幅：{taiex_pct}%")
    all_stocks = get_all_tw_stocks()
    results = []
    total = len(all_stocks)
    done = 0

    with ThreadPoolExecutor(max_workers=15) as executor:
        futures = {
            executor.submit(analyze_stock, s, taiex_pct): s for s in all_stocks
        }
        for future in as_completed(futures):
            done += 1
            if done % 250 == 0 or done == total:
                print(f"⏳ 掃描進度: {done} / {total} 檔...")
            res = future.result()
            if res:
                results.append(res)

    results.sort(key=lambda x: x["id"])
    update_time = datetime.now().strftime("%Y-%m-%d %H:%M")
    js_content = (
        f"const LAST_UPDATE = '{update_time} (大盤 {taiex_pct}% | 收錄"
        f" {len(results)} 檔)';\nconst stocksData ="
        f" {json.dumps(results, ensure_ascii=False)};"
    )

    with open("stocks_data.js", "w", encoding="utf-8") as f:
        f.write(js_content)

    print("\n🎉 全台股 39 篇實戰戰法數據更新完成！")


if __name__ == "__main__":
    main()
