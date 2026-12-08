"""Point-in-time feature engineering for the SYNTHETIC account-level dataset.

Leakage rule: a transaction's features may use only transactions with a
*strictly earlier* timestamp. Transactions are processed in time order, and
the rolling state is updated only after every transaction sharing the same
timestamp has been featurised, so even ties cannot see each other.

Labels, pattern ids and the generator's `is_mule` flag are never used as
features. Account age is used because a real bank would know it.

Complexity: one pass over N transactions. Each step touches the rolling
24-hour windows of two accounts, so the cost is O(N * w), where w is the
typical number of transactions in a 24-hour window (small).
"""

from __future__ import annotations

import math
from collections import defaultdict, deque
from dataclasses import dataclass

import numpy as np
import pandas as pd

from app.data.synthetic_generator import REPORTING_THRESHOLD
from app.utils.timeutil import to_epoch_seconds

DAY = 24 * 3600
WEEK = 7 * DAY

# feature name -> plain-language description (used in SHAP explanations)
FEATURE_DESCRIPTIONS: dict[str, str] = {
    "log_amount": "transaction amount (log scale)",
    "near_threshold": "amount is just below the 10,000 reporting threshold",
    "hour_of_day": "hour of day the transaction was made",
    "is_night": "made between midnight and 6 a.m.",
    "is_weekend": "made on a weekend",
    "type_transfer": "transaction type is a transfer",
    "type_merchant_payment": "transaction type is a merchant payment",
    "type_salary": "transaction type is a salary payment",
    "type_payment": "transaction type is a business payment",
    "sender_out_count_24h": "number of payments the sender made in the previous 24h",
    "sender_out_amount_24h_log": "total the sender paid out in the previous 24h (log)",
    "sender_distinct_receivers_24h": "distinct accounts the sender paid in the previous 24h",
    "sender_in_amount_24h_log": "total the sender received in the previous 24h (log)",
    "passthrough_ratio": "amount compared with what the sender received in the previous 24h",
    "hours_since_sender_inflow": "hours since the sender last received money",
    "receiver_in_count_24h": "payments the receiver got in the previous 24h",
    "receiver_distinct_senders_24h": "distinct accounts that paid the receiver in the previous 24h",
    "receiver_in_amount_24h_log": "total the receiver got in the previous 24h (log)",
    "sender_account_age_days": "age of the sender's account in days",
    "receiver_account_age_days": "age of the receiver's account in days",
    "pair_prior_count_log": "previous transactions from this sender to this receiver (log)",
    "sender_history_log": "sender's total previous transactions (log)",
    "amount_vs_sender_avg": "amount relative to the sender's usual outgoing amount",
    "reverse_pair_recent": "receiver paid the sender in the previous 7 days",
}
FEATURE_NAMES = list(FEATURE_DESCRIPTIONS)
TX_TYPES = ("transfer", "merchant_payment", "salary", "payment")
INFLOW_CAP_HOURS = 168.0


@dataclass
class _Entry:
    ts: float
    amount: float
    counterparty: str


def _prune(q: deque, now: float, horizon: float) -> deque:
    while q and q[0].ts < now - horizon:
        q.popleft()
    return q


def build_features(tx: pd.DataFrame, accounts: pd.DataFrame) -> pd.DataFrame:
    """Return a frame indexed like `tx` with columns FEATURE_NAMES."""
    if tx.empty:
        return pd.DataFrame(columns=FEATURE_NAMES, dtype=float)
    ts_dt = pd.to_datetime(tx["timestamp"], utc=True)
    if not ts_dt.is_monotonic_increasing:
        order = np.argsort(ts_dt.to_numpy(), kind="stable")
        return build_features(tx.iloc[order], accounts).loc[tx.index]

    ts = to_epoch_seconds(ts_dt).to_numpy(dtype=float)
    opened = pd.to_datetime(accounts.set_index("account_id")["opened_at"], utc=True)
    opened_s = to_epoch_seconds(opened).to_dict()

    out_q: dict[str, deque] = defaultdict(deque)
    in_q: dict[str, deque] = defaultdict(deque)
    last_inflow: dict[str, float] = {}
    pair_count: dict[tuple[str, str], int] = defaultdict(int)
    last_pair_time: dict[tuple[str, str], float] = {}
    history: dict[str, int] = defaultdict(int)
    out_sum: dict[str, float] = defaultdict(float)
    out_n: dict[str, int] = defaultdict(int)

    senders = tx["sender"].to_numpy()
    receivers = tx["receiver"].to_numpy()
    amounts = tx["amount"].to_numpy(dtype=float)
    types = tx["tx_type"].to_numpy() if "tx_type" in tx else np.array(["transfer"] * len(tx))
    hours = ts_dt.dt.hour.to_numpy()
    weekend = (ts_dt.dt.dayofweek >= 5).to_numpy()

    rows = np.zeros((len(tx), len(FEATURE_NAMES)), dtype=float)
    col = {n: i for i, n in enumerate(FEATURE_NAMES)}
    n = len(tx)
    i = 0
    while i < n:
        j = i
        while j < n and ts[j] == ts[i]:  # group of identical timestamps
            j += 1
        for k in range(i, j):
            s, r, a, t = senders[k], receivers[k], amounts[k], ts[k]
            so = _prune(out_q[s], t, DAY)
            si = _prune(in_q[s], t, DAY)
            ri = _prune(in_q[r], t, DAY)
            s_in_sum = sum(e.amount for e in si)
            row = rows[k]
            row[col["log_amount"]] = math.log1p(a)
            row[col["near_threshold"]] = float(0.9 * REPORTING_THRESHOLD <= a < REPORTING_THRESHOLD)
            row[col["hour_of_day"]] = hours[k]
            row[col["is_night"]] = float(hours[k] < 6)
            row[col["is_weekend"]] = float(weekend[k])
            for tt in TX_TYPES:
                row[col[f"type_{tt}"]] = float(types[k] == tt)
            row[col["sender_out_count_24h"]] = len(so)
            row[col["sender_out_amount_24h_log"]] = math.log1p(sum(e.amount for e in so))
            row[col["sender_distinct_receivers_24h"]] = len({e.counterparty for e in so})
            row[col["sender_in_amount_24h_log"]] = math.log1p(s_in_sum)
            row[col["passthrough_ratio"]] = min(a / s_in_sum, 5.0) if s_in_sum > 0 else 0.0
            li = last_inflow.get(s)
            row[col["hours_since_sender_inflow"]] = (
                INFLOW_CAP_HOURS if li is None else min((t - li) / 3600.0, INFLOW_CAP_HOURS)
            )
            row[col["receiver_in_count_24h"]] = len(ri)
            row[col["receiver_distinct_senders_24h"]] = len({e.counterparty for e in ri})
            row[col["receiver_in_amount_24h_log"]] = math.log1p(sum(e.amount for e in ri))
            row[col["sender_account_age_days"]] = max((t - opened_s.get(s, t)) / DAY, 0.0)
            row[col["receiver_account_age_days"]] = max((t - opened_s.get(r, t)) / DAY, 0.0)
            row[col["pair_prior_count_log"]] = math.log1p(pair_count[(s, r)])
            row[col["sender_history_log"]] = math.log1p(history[s])
            row[col["amount_vs_sender_avg"]] = min(a / (out_sum[s] / out_n[s]), 50.0) if out_n[s] else 1.0
            back = last_pair_time.get((r, s))
            row[col["reverse_pair_recent"]] = float(back is not None and t - back <= WEEK)
        # update state only after the whole timestamp group has been featurised
        for k in range(i, j):
            s, r, a, t = senders[k], receivers[k], amounts[k], ts[k]
            out_q[s].append(_Entry(t, a, r))
            in_q[r].append(_Entry(t, a, s))
            last_inflow[r] = t
            pair_count[(s, r)] += 1
            last_pair_time[(s, r)] = t
            history[s] += 1
            history[r] += 1
            out_sum[s] += a
            out_n[s] += 1
        i = j
    return pd.DataFrame(rows, columns=FEATURE_NAMES, index=tx.index)
