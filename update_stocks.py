from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
import json
import twstock
import yfinance as yf


def get_taiex_info():
    try:
        twii = yf.Ticker("^TWII").history(period="2mo")
        if len(twii) >= 25:
            c1 = float(twii["Close"].iloc[-1])
            c0 = float(twii["Close"].iloc[-2])
            h1 = float(twii["High"].iloc[-1])
            l0 = float(twii["Low"].iloc[-2])
            ma5 = float(twii["Close"].tail(5).mean())
            ma10 = float(twii["Close"].tail(10).mean())
            ma24 = float(twii["Close"].tail(24).mean())
            pct = round(((c1 - c0) / c0) * 100, 2)
            bias24 = round(((c1 - ma24) / ma24) * 100, 2)
            below_ma5 = c1 < ma5
            has_gap_press = h1 < l0  # 大盤存在向下跳空缺口壓力
            is_chop = ma5 < ma10
            return pct, bias24, below_ma5, has_gap_press, is_chop
    except Exception:
        pass
    return 0.0, 0.0, False, False, False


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
                "group": info.group,
            })
    return stocks


def analyze_stock(item, taiex_pct, mkt_weak):
    try:
        hist = yf.Ticker(item["ticker"]).history(period="1y")
        if len(hist) < 25:
            return None

        cur = hist.iloc[-1]
        prev = hist.iloc[-2]
        prev2 = hist.iloc[-3]

        price = round(float(cur["Close"]), 2)
        open_p = round(float(cur["Open"]), 2)
        high_p = round(float(cur["High"]), 2)
        low_p = round(float(cur["Low"]), 2)

        prev_close = round(float(prev["Close"]), 2)
        prev_open = round(float(prev["Open"]), 2)
        prev_high = round(float(prev["High"]), 2)
        prev_low = round(float(prev["Low"]), 2)
        if prev_close == 0:
            return None

        change = round(price - prev_close, 2)
        percent = round((change / prev_close) * 100, 2)
        vol = int(cur["Volume"] // 1000)
        prev_vol = int(prev["Volume"] // 1000)
        prev2_vol = int(prev2["Volume"] // 1000)
        vol_ma5 = float(hist["Volume"].tail(5).mean() // 1000)
        vol_ratio = round(vol / vol_ma5, 2) if vol_ma5 > 0 else 1.0
        vol_vs_prev = round(vol / prev_vol, 2) if prev_vol > 0 else 1.0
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

        # 明日扣抵基準價 & 壓力等級差額
        today_base5 = round(float(hist["Close"].iloc[-6]), 2)
        b5 = round(float(hist["Close"].iloc[-5]), 2)
        b10 = round(float(hist["Close"].iloc[-10]), 2)
        b24 = round(float(hist["Close"].iloc[-24]), 2)
        prev_b24 = (
            round(float(hist["Close"].iloc[-44]), 2) if len(hist) >= 45 else b24
        )
        future3_max = round(float(hist["Close"].iloc[-5:-2].max()), 2)

        press_diff_pct = (
            round(((b5 - today_base5) / today_base5) * 100, 2)
            if today_base5 > 0
            else 0
        )
        if press_diff_pct >= 3.0:
            press_label = f"🚨明日壓力極大(+{press_diff_pct}%)"
        elif press_diff_pct > 0:
            press_label = f"⚠️明日壓力增(+{press_diff_pct}%)"
        else:
            press_label = f"✅明日壓力小({press_diff_pct}%)"

        # 近 20 日「大量 K 棒三價法則」
        recent20 = hist.iloc[-21:-1]
        max_v_idx = recent20["Volume"].idxmax()
        big_k = recent20.loc[max_v_idx]
        bk_high = round(float(big_k["High"]), 2)
        bk_low = round(float(big_k["Low"]), 2)
        bk_avg = round(
            float(
                (big_k["Open"] + big_k["High"] + big_k["Low"] + big_k["Close"])
                / 4
            ),
            2,
        )

        # 週線轉強共振 & 高點延續性
        ma25_w = float(hist["Close"].tail(25).mean())
        last_week_high = float(hist["High"].iloc[-10:-5].max())
        is_week_strong = (price > ma25_w) and (price > last_week_high)
        is_high_streak = (high_p > prev_high) and (
            prev_high > float(prev2["High"])
        )

        # 敲地板頻繁測試支撐
        touch_ma10 = sum(
            1
            for x in hist["Low"].tail(5)
            if abs(float(x) - ma10) / ma10 <= 0.01
        )
        is_floor_test = touch_ma10 >= 3

        body = abs(price - open_p)
        total_range = high_p - low_p
        upper_shadow = high_p - max(price, open_p)
        is_red_k = price >= open_p
        is_gap_up = low_p > prev_high
        is_gap_down_weak = (open_p < prev_low) and (not is_red_k)

        # 爆量跌破開盤價 (上方形成套牢賣壓)
        is_open_fail = (not is_red_k) and (vol_ratio >= 1.5) and (vol >= 500)

        # 大量十字變盤 K 棒
        is_doji_vol = (
            (total_range > 0)
            and (body / total_range <= 0.25)
            and (vol_ratio >= 1.5)
            and (vol >= 500)
        )

        # 前日價漲量增、今日價跌量增反轉出貨
        prev_bull_vol = (prev_close > prev_open) and (prev_vol > prev2_vol)
        is_ship_reversal = prev_bull_vol and (change < 0) and (vol > prev_vol)

        # 昨日量縮反彈今破昨低
        prev_weak_rebound = (prev_close > prev_open) and (prev_vol < prev2_vol)
        is_rebound_fail = (
            prev_weak_rebound and (price < prev_low) and (vol > prev_vol)
        )

        # 搶反彈雙均線反壓 (大白鯊警示)
        is_shark_trap = (
            (price < ma10)
            and (price < ma24)
            and (price >= ma24 * 0.94)
            and (change > 0)
        )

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

        high_20d = float(recent20["High"].max())
        is_breakout = (
            ((price > high_20d) or (price > bk_high and price > bk_avg))
            and (vol > prev_vol)
            and is_red_k
        )

        # 波段起漲潛力股 (日週線共振 + 多頭排列 + 突破前高 + 溫和放量1.2~2.8倍)
        is_swing_gem = (
            is_short_ma
            and is_week_strong
            and is_breakout
            and (1.2 <= vol_ratio <= 2.8)
            and (vol >= 800)
        )

        is_pullback = (
            is_short_ma
            and is_red_k
            and (
                (abs(low_p - ma5) / ma5 <= 0.015)
                or (abs(low_p - ma10) / ma10 <= 0.015)
                or (abs(low_p - ma24) / ma24 <= 0.02)
            )
        )
        is_late_entry = (
            is_short_ma
            and is_red_k
            and (0.5 <= percent <= 4.0)
            and (1.05 <= vol_vs_prev <= 2.0)
            and (vol >= 500)
        )
        is_vol_up = (
            is_red_k and (change > 0) and (vol_ratio >= 1.5) and (vol >= 500)
        )
        is_strong = (
            (mkt_weak and is_short_ma and price >= ma5)
            or (percent - taiex_pct >= 2.5 and price >= ma5)
        )
        is_rebound = (
            (not is_short_ma)
            and (price > ma5)
            and (prev_close < ma5)
            and (not is_shark_trap)
        )

        # 景氣循環股提醒
        grp = item.get("group", "")
        is_cyclical = any(k in grp for k in ["航運", "光電", "鋼鐵", "造紙"])

        warnings = []
        bias5 = ((price - ma5) / ma5) * 100 if ma5 > 0 else 0
        if is_doji_vol:
            warnings.append("🚨爆量十字變盤K棒(觀察明日能否站上高點)")
        if is_ship_reversal:
            warnings.append("🚨昨價漲量增今價跌量增(法人主力出貨警戒)")
        if is_shark_trap:
            warnings.append("🦈上方雙均線(MA10/MA24)反壓，慎防搶反彈變大白鯊")
        if is_gap_down_weak:
            warnings.append("🚨跳空開低收黑轉弱(開盤價已失守)")
        elif is_open_fail:
            warnings.append("⚠️爆量跌破開盤價(上方易形成套牢賣壓)")
        if is_rebound_fail:
            warnings.append("🚨昨量縮反彈今破昨低(停損訊號)")
        if vol_vs_prev >= 3.5 and vol >= 1000:
            warnings.append(
                f"⚠️量能暴增{vol_vs_prev}倍(危險量須緊盯均價線，防開高走低)"
            )
        if percent >= 5.0 or bias5 >= 8.0:
            warnings.append("⚠️漲逾5%/乖離過大勿追高")
        if price < bk_low:
            warnings.append(f"🚨跌破大量K棒低點({bk_low})轉弱")
        elif price < bk_avg:
            warnings.append(f"⚠️位於大量K棒均價({bk_avg})下方遇壓")
        if high_p > high_20d and price < high_20d:
            warnings.append("⚠️盤中假突破遇壓拉回")
        if body > 0 and upper_shadow > body * 2:
            warnings.append("⚠️上引線過長賣壓重")
        if vol >= max_vol_60d * 0.95 and vol > 1000:
            warnings.append("⚠️爆3月天量留意整理")
        if is_floor_test:
            warnings.append("⚠️頻繁測試均線支撐(慎防敲破地板)")
        if price < ma5:
            warnings.append("⚠️跌破5日線轉弱")
        if b24 > prev_b24 * 1.15 and price < b24 * 1.1:
            warnings.append("⚠️月線基準價大幅跳高壓力大")
        if price < future3_max and is_short_ma:
            warnings.append(f"⏳未來3日扣抵高值({future3_max})壓力增")

        badge = (
            "🏆波段起漲潛力股"
            if is_swing_gem
            else (
                "🔥五線多頭+扣抵助漲"
                if (is_full_ma and is_deduct_bull)
                else (
                    "👑強於大盤領頭羊"
                    if (mkt_weak and is_short_ma and is_deduct_bull)
                    else (
                        "💎突破大量K高點"
