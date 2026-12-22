import os, math, json, requests
import yfinance as yf
from datetime import datetime, timezone, timedelta

NTFY_TOPIC = "sullyoon_stock"
BUDGET_PER_STOCK = 6000
STATE_FILE = "alert_state.json"

# 2026/12/22 盤後重算：最新 8 檔攻守兼備監控清單
WATCHLIST = [
    {"code": "2454.TW", "name": "聯發科", "weight": "6%",  "status": "續抱中(16股)", "buy": 3740.0, "stop": 3553.0, "tp1": 4050.0},
    {"code": "2330.TW", "name": "台積電", "weight": "4%",  "status": "續抱中(18股)", "buy": 2160.0, "stop": 2052.0, "tp1": 2310.0},
    {"code": "2618.TW", "name": "長榮航", "weight": "25%", "status": "掛單低接",   "buy": 45.85,  "stop": 43.56,  "tp1": 49.95},
    {"code": "6285.TW", "name": "啟碁",   "weight": "22%", "status": "掛單低接",   "buy": 274.50, "stop": 260.77, "tp1": 308.00},
    {"code": "6214.TW", "name": "精誠",   "weight": "16%", "status": "掛單低接",   "buy": 198.00, "stop": 188.10, "tp1": 218.00},
    {"code": "2382.TW", "name": "廣達",   "weight": "14%", "status": "掛單低接",   "buy": 279.50, "stop": 265.52, "tp1": 305.00},
    {"code": "8033.TW", "name": "雷虎",   "weight": "8%",  "status": "新納入低接", "buy": 136.50, "stop": 129.67, "tp1": 155.00},
    {"code": "2313.TW", "name": "華通",   "weight": "5%",  "status": "新納入低接", "buy": 178.00, "stop": 169.10, "tp1": 195.00},
]

def send_ntfy(title, message, priority=4):
    resp = requests.post(
        "https://ntfy.sh",
        json={
            "topic": NTFY_TOPIC,
            "title": title,
            "message": message,
            "priority": priority,
            "tags": ["chart_with_upwards_trend", "bell"]
        },
        timeout=15
    )
    print("ntfy 回傳狀態:", resp.status_code, resp.text)
    resp.raise_for_status()

def load_state():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"date": "", "sent": []}

def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)

def main():
    tw_now = datetime.now(timezone(timedelta(hours=8)))
    today_str = tw_now.strftime("%Y-%m-%d")
    time_str = tw_now.strftime("%H:%M")

    state = load_state()
    if state.get("date") != today_str:
        state = {"date": today_str, "sent": []}

    sent_set = set(state["sent"])
    is_manual_test = os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch"

    # 若為手動點擊 Run workflow 測試，立刻發送一則啟動確認通知
    if is_manual_test:
        send_ntfy(
            "GitHub 8 檔動態量化監控測試成功",
            f"頻道：{NTFY_TOPIC}\n時間：{today_str} {time_str}\n已載入最新 8 檔配置（含雷虎 8033、華通 2313）。\n台股交易時段將自動偵測觸價並推播！",
            priority=3
        )

    for item in WATCHLIST:
        code = item["code"]
        name = item["name"]
        shares = max(1, math.floor(BUDGET_PER_STOCK / item["buy"]))
        try:
            tk = yf.Ticker(code)
            hist = tk.history(period="1d", interval="5m")
            if hist.empty:
                hist = tk.history(period="5d")
            if hist.empty:
                continue
            p_now = float(hist["Close"].iloc[-1])
            print(f"{name}({code[:4]}) 現價: {p_now:.2f} | 買點: {item['buy']} | 停損: {item['stop']} | 停利: {item['tp1']}")

            # 條件 1：觸及限價買進區
            if "掛單" in item["status"] or "新納入" in item["status"]:
                key_buy = f"{code}_BUY"
                if p_now <= item["buy"] and key_buy not in sent_set:
                    sent_set.add(key_buy)
                    msg = (
                        f"標的：{name} ({code[:4]}) [權重 {item['weight']}]\n"
                        f"即時價格：{p_now:.2f} 元（已觸及買點 {item['buy']} 元）\n"
                        f"6,000元零股建議：買進 {shares} 股（約 {round(shares*p_now):,} 元）\n"
                        f"風控設定：5%停損 {item['stop']} 元 / 第一停利 {item['tp1']} 元"
                    )
                    send_ntfy(f"【觸及買點】{name} {p_now:.2f}元", msg, priority=4)

            # 條件 2：跌破 5% 硬性停損線
            key_stop = f"{code}_STOP"
            if p_now <= item["stop"] and key_stop not in sent_set:
                sent_set.add(key_stop)
                msg = (
                    f"標的：{name} ({code[:4]}) [{item['status']}]\n"
                    f"即時價格：{p_now:.2f} 元（已跌破 5% 停損線 {item['stop']} 元）\n"
                    f"執行紀律：建議嚴格執行停損出場，保護本金！"
                )
                send_ntfy(f"【觸發停損警報】{name} {p_now:.2f}元", msg, priority=5)

            # 條件 3：突破第一停利目標 TP1
            key_tp = f"{code}_TP1"
            if p_now >= item["tp1"] and key_tp not in sent_set:
                sent_set.add(key_tp)
                msg = (
                    f"標的：{name} ({code[:4]}) [{item['status']}]\n"
                    f"即時價格：{p_now:.2f} 元（已達第一停利目標 {item['tp1']} 元）\n"
                    f"操作建議：可分批入袋為安，剩餘部位移動停損至成本價！"
                )
                send_ntfy(f"【達標停利】{name} {p_now:.2f}元", msg, priority=4)

        except Exception as e:
            print(f"{name} 抓價異常:", e)

    state["sent"] = list(sent_set)
    save_state(state)

if __name__ == "__main__":
    main()
