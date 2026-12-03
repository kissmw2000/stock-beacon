from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
import json
import twstock
import yfinance as yf


def get_taiex_change():
    try:
        twii = yf.Ticker("^TWII").history(period="5d")
        if len(twii) >= 2:
            return round(
                (
                    (
                        float(twii["Close"].iloc[-1])
                        - float(twii["Close"].iloc[-2])
                    )
                    / float(twii["Close"].iloc[-2])
                )
                * 100,
                2,
            )
    except Exception:
        pass
    return 0.0


def get_all_tw_stocks():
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
                "sector": f"{info.market}•{info.group}",
            })
    return stocks


def analyze_stock(item, taiex_pct):
    try:
        hist = yf.Ticker(item["ticker"]).history(period="1y")
        if len(hist) < 25:
            return None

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
        vol_ma5 = float(hist["Volume"].tail(5).mean() // 1000)
        max_vol_60d = float(hist["Volume"].tail(60).max() // 1000)

        ma5 = round(float(hist["Close"].tail(5).mean()), 2)
        ma10 = round(float(hist["Close"].tail(10).mean()), 2)
        ma24 = round(float(hist["Close"].tail(24).mean()), 2)
        ma72 = (
            round(float(hist["Close"].tail(72).mean()), 2)
            if len(hist) >= 72
            else 0
        )
        ma200 = (
            round(float(hist["Close"].tail(200).mean()), 2)
            if len(hist) >= 200
            else 0
        )

        b5 = round(float(hist["Close"].iloc[-5]), 2)
        b10 = round(float(hist["Close"].iloc[-10]), 2)
        b24 = round(float(hist["Close"].iloc[-24]), 2)

        body = abs(price - open_p)
        upper_shadow = high_p - max(price, open_p)
        is_red_k = price >= open_p

        is_short_ma = (ma5 > ma10) and (ma10 > ma24)
        is_full_ma = (
            is_short_ma
            and (ma72 > 0)
            and (ma200 > 0)
            and (ma24 > ma72)
            and (ma72 > ma200)
        )
        is_bear_ma = (ma5 < ma10) and (ma10 < ma24) and (price < ma5)
        is_deduct_bull = (price > b5) and (price > b10) and (price > b24)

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
        is_strong = (
            (taiex_pct < 0 and percent > 0) or (percent - taiex_pct >= 2.5)
        ) and (price >= ma5)

        warnings = []
        if body > 0 and upper_shadow > body * 2:
            warnings.append("⚠️上引線過長")
        if not is_red_k and vol > vol_ma5 * 1.5:
            warnings.append("🚨價跌量增下殺")
        if vol >= max_vol_60d * 0.95 and vol > 1000:
            warnings.append("⚠️爆3月最大量勿追")
        if price < ma5:
            warnings.append("⚠️破5日線轉弱")

        badge = (
            "🔥完全多頭+扣抵助漲"
            if (is_full_ma and is_deduct_bull)
            else (
                "🚀帶量突破"
                if is_breakout
                else (
                    "🎯回測均線收紅"
                    if is_pullback
                    else (
                        "🏮多頭+三線翻揚"
                        if (is_short_ma and is_deduct_bull)
                        else (
                            "📈5>10>24"
                            if is_short_ma
                            else ("⛔空頭避開" if is_bear_ma else "⚡觀察")
                        )
                    )
                )
            )
        )
        defense = min(low_p, b5) if is_red_k else b5
        summary = (
            f"防守停損：{defense}元 (低點{low_p}/5MA基準{b5})。"
            + (" ".join(warnings) if warnings else "✅量價結構健康")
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
            "is_short": int(is_short_ma),
            "is_full": int(is_full_ma),
            "is_deduct": int(is_deduct_bull),
            "is_buy": int(is_breakout or is_pullback),
            "is_strong": int(is_strong),
            "is_bear": int(is_bear_ma),
            "has_warn": int(len(warnings) > 0),
            "badge": badge,
            "summary": summary,
            "history": [round(float(x), 2) for x in hist["Close"].tail(10)],
        }
    except Exception:
        return None


def main():
    taiex_pct = get_taiex_change()
    all_stocks = get_all_tw_stocks()
    results = []
    with ThreadPoolExecutor(max_workers=15) as executor:
        for f in as_completed(
            [executor.submit(analyze_stock, s, taiex_pct) for s in all_stocks]
        ):
            r = f.result()
            if r:
                results.append(r)
    results.sort(key=lambda x: x["id"])
    t = datetime.now().strftime("%Y-%m-%d %H:%M")
    js = (
        f"const LAST_UPDATE='{t} (大盤{taiex_pct}%|共{len(results)}檔)';const"
        f" stocksData={json.dumps(results, ensure_ascii=False, separators=(',', ':'))};"
    )
    with open("stocks_data.js", "w", encoding="utf-8") as f:
        f.write(js)
    print(f"✅ 全台股 {len(results)} 檔更新完成！")


if __name__ == "__main__":
    main()
