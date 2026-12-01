import json
import sys

FAST_SPAN = 20
SLOW_SPAN = 90
TREND_SPAN = 180
TRAIL_BPS = 250
STOP_BPS = 200
COOLDOWN_BARS = 20
MIN_HOLD_BARS = 45
ENTRY_GAP_BPS = 6
MAX_SLIPPAGE_BPS = 80
MIN_NOTIONAL = 1000000


class Ema:
    def __init__(self, span):
        self.span = span
        self.warm = []
        self.value = None

    def step(self, close):
        if self.value is not None:
            self.value += (2.0 / (self.span + 1)) * (close - self.value)
            return
        self.warm.append(close)
        if len(self.warm) == self.span:
            self.value = sum(self.warm) / self.span


def main():
    fast = Ema(FAST_SPAN)
    slow = Ema(SLOW_SPAN)
    trend = Ema(TREND_SPAN)
    prev_gap = None
    peak = None
    entry_ref = None
    entry_seq = -1
    cooldown = 0
    symbol = None
    order_no = 0
    out = sys.stdout
    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue
        msg = json.loads(line)
        kind = msg.get("type")
        if kind == "hello":
            symbol = msg["symbols"][0]["symbol"]
            continue
        if kind == "done":
            return
        if kind != "batch":
            continue
        seq = msg["seq"]
        account = msg["account"]
        cash = int(account["cash_quote_units"])
        held_qty = 0
        for pos in account["positions"]:
            if pos["symbol"] == symbol:
                held_qty = int(pos["qty"])
        close = None
        for bar in msg["bars"]:
            if bar["symbol"] == symbol:
                close = float(int(bar["c"]))
        orders = []
        if close is not None and symbol is not None:
            fast.step(close)
            slow.step(close)
            trend.step(close)
            gap = None
            if fast.value is not None and slow.value is not None:
                gap = fast.value - slow.value
            if held_qty > 0:
                if peak is None or close > peak:
                    peak = close
                exit_now = False
                if gap is not None and prev_gap is not None and gap < 0 and prev_gap >= 0 and seq - entry_seq >= MIN_HOLD_BARS:
                    exit_now = True
                if peak is not None and close * 10000 <= peak * (10000 - TRAIL_BPS):
                    exit_now = True
                if entry_ref is not None and close * 10000 <= entry_ref * (10000 - STOP_BPS):
                    exit_now = True
                if exit_now:
                    order_no += 1
                    orders.append({
                        "side": "sell",
                        "client_id": "o%d" % order_no,
                        "symbol": symbol,
                        "qty": str(held_qty),
                        "max_slippage_bps": MAX_SLIPPAGE_BPS,
                    })
                    peak = None
                    entry_ref = None
                    cooldown = COOLDOWN_BARS
            else:
                if cooldown > 0:
                    cooldown -= 1
                elif gap is not None and gap > 0:
                    trend_ok = trend.value is None or close > trend.value
                    if slow.value is not None and gap * 10000 < slow.value * ENTRY_GAP_BPS:
                        trend_ok = False
                    if trend_ok:
                        spend = cash * 95 // 100
                        if spend >= MIN_NOTIONAL:
                            order_no += 1
                            orders.append({
                                "side": "buy",
                                "client_id": "o%d" % order_no,
                                "symbol": symbol,
                                "notional_quote_units": str(spend),
                                "max_slippage_bps": MAX_SLIPPAGE_BPS,
                            })
                            entry_ref = close
                            entry_seq = seq
                            peak = close
            if gap is not None:
                prev_gap = gap
        out.write(json.dumps({"type": "reply", "seq": seq, "orders": orders}, separators=(",", ":")) + "\n")
        out.flush()


main()
